"""Servicio de Stock: el único punto por el que el stock cambia de valor.

En el Sistema Maestro corre "oculto" dentro de un hilo del proceso de
servicio de Windows (ver services/stock_daemon_windows.py) y escucha el
evento "ticket cerrado" emitido por la Caja. En los USBs, estas mismas
funciones se llaman directamente desde el hilo principal de Tkinter
porque no hace falta separar procesos (uso mono-usuario).

Cada función es una transacción atómica: si algo falla a mitad de camino,
no queda stock "descontado a medias".
"""

import uuid
from datetime import datetime

from pos_core.db import transaction


class StockInsuficienteError(Exception):
    pass


class ProductoNoEncontradoError(Exception):
    pass


def _now() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def _get_producto_for_update(conn, codigo: str):
    row = conn.execute(
        "SELECT id, codigo, nombre, stock, version FROM Productos WHERE codigo = ? AND activo = 1",
        (codigo,),
    ).fetchone()
    if row is None:
        raise ProductoNoEncontradoError(f"Producto con código '{codigo}' no existe o está inactivo")
    return row


def _registrar_movimiento(conn, *, producto_codigo, tipo, cantidad, stock_resultante,
                           motivo, ticket_uuid, usuario, origen, mov_uuid=None, fecha_hora=None):
    # Igual criterio que en Ventas: en el Maestro se considera ya "al día";
    # en un USB queda pendiente de exportar/conciliar.
    sincronizado = 1 if origen == "MAESTRO" else 0
    conn.execute(
        """INSERT INTO Movimientos_Stock
           (uuid_unico, producto_codigo, tipo, cantidad, stock_resultante,
            motivo, ticket_uuid, usuario, origen, fecha_hora, sincronizado)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (mov_uuid or str(uuid.uuid4()), producto_codigo, tipo, cantidad, stock_resultante,
         motivo, ticket_uuid, usuario, origen, fecha_hora or _now(), sincronizado),
    )


def _aplicar_delta_con_version(conn, producto_row, delta: int):
    """UPDATE optimista: solo aplica si la 'version' no cambió desde el
    SELECT (nadie más la tocó en el medio). Si otro proceso concurrente
    ganó la carrera, se reintenta automáticamente (hasta 5 veces) en vez
    de corromper el conteo. Esto reemplaza a `SELECT ... FOR UPDATE`
    (que SQLite no soporta) manteniendo la misma garantía práctica:
    ninguna venta pisa el resultado de otra."""
    nuevo_stock = producto_row["stock"] + delta
    cur = conn.execute(
        "UPDATE Productos SET stock = ?, version = version + 1, "
        "actualizado_en = ? WHERE id = ? AND version = ?",
        (nuevo_stock, _now(), producto_row["id"], producto_row["version"]),
    )
    return cur.rowcount == 1, nuevo_stock


def salida_de_venta_ya_aplicada(conn, ticket_uuid: str, codigo: str) -> bool:
    """¿Ya se descontó del stock ESTA línea de ESTA venta?

    Un ticket lleva una sola línea por producto (escanear dos veces el mismo
    suma cantidad en la misma línea), así que venta + producto identifican
    el descuento. Es la misma pregunta que se hace el servicio de stock para
    decidir qué ventas tienen el descuento pendiente.
    """
    if not ticket_uuid:
        return False
    return conn.execute(
        "SELECT 1 FROM Movimientos_Stock WHERE producto_codigo = ? AND ticket_uuid = ? "
        "AND tipo = 'SALIDA_VENTA' LIMIT 1", (codigo, ticket_uuid)).fetchone() is not None


def _con_reintento_optimista(codigo: str, delta: int, aplicar_movimiento, max_intentos=5,
                              ya_aplicado=None):
    """Reintenta la transacción completa si el versionado optimista
    detecta una escritura concurrente. Cada intento es su propia
    transacción SQL (BEGIN IMMEDIATE ... COMMIT/ROLLBACK).

    `ya_aplicado(conn)`, si se pasa, se pregunta ADENTRO de la transacción,
    antes de tocar nada: si devuelve True no se aplica nada y se devuelve
    None. Tiene que ser adentro porque BEGIN IMMEDIATE es lo único que pone
    en fila a dos programas que quieren escribir lo mismo (el servicio de
    stock y una conciliación): preguntando afuera, los dos ven "falta" y
    los dos descuentan.
    """
    ultimo_error = None
    for _ in range(max_intentos):
        try:
            with transaction() as conn:
                if ya_aplicado is not None and ya_aplicado(conn):
                    return None
                producto = _get_producto_for_update(conn, codigo)
                if producto["stock"] + delta < 0:
                    raise StockInsuficienteError(
                        f"Stock insuficiente para '{codigo}': disponible {producto['stock']}, "
                        f"se pidió descontar {-delta}")
                ok, nuevo_stock = _aplicar_delta_con_version(conn, producto, delta)
                if not ok:
                    raise _ConcurrenciaError()
                aplicar_movimiento(conn, producto, nuevo_stock)
                return nuevo_stock
        except _ConcurrenciaError as e:
            ultimo_error = e
            continue
    raise RuntimeError(f"No se pudo aplicar el movimiento de stock tras {max_intentos} "
                        f"reintentos por escritura concurrente") from ultimo_error


class _ConcurrenciaError(Exception):
    pass


# --------------------------------------------------------------------- #
# API pública
# --------------------------------------------------------------------- #

def descontar_por_venta(codigo: str, cantidad: int, *, ticket_uuid: str, usuario: str,
                         origen: str = "MAESTRO", solo_si_falta: bool = False):
    """Descuenta stock dentro de LA MISMA transacción que registra el
    movimiento. Se llama desde el evento 'ticket cerrado' de la Caja,
    nunca deja stock a medio actualizar.

    Con solo_si_falta=True (lo usa el servicio de stock cuando reintenta un
    descuento que quedó pendiente) no hace nada y devuelve None si esa línea
    de esa venta ya tiene su salida: entre que el servicio la vio pendiente
    y este momento, otro pudo haberla aplicado (una conciliación en curso).
    """
    if cantidad <= 0:
        raise ValueError(f"Cantidad inválida para descontar: {cantidad} (tiene que ser mayor a 0)")

    def _mov(conn, producto, nuevo_stock):
        _registrar_movimiento(
            conn, producto_codigo=codigo, tipo="SALIDA_VENTA", cantidad=cantidad,
            stock_resultante=nuevo_stock, motivo=f"Venta ticket {ticket_uuid}",
            ticket_uuid=ticket_uuid, usuario=usuario, origen=origen)

    ya_aplicado = None
    if solo_si_falta:
        ya_aplicado = lambda conn: salida_de_venta_ya_aplicada(conn, ticket_uuid, codigo)
    return _con_reintento_optimista(codigo, -cantidad, _mov, ya_aplicado=ya_aplicado)


def sumar_stock_manual(codigo: str, cantidad: int, *, usuario: str, motivo: str = "Alta manual",
                        origen: str = "MAESTRO") -> int:
    if cantidad <= 0:
        raise ValueError(f"Cantidad inválida para sumar: {cantidad} (tiene que ser mayor a 0)")

    def _mov(conn, producto, nuevo_stock):
        _registrar_movimiento(
            conn, producto_codigo=codigo, tipo="ENTRADA_MANUAL", cantidad=cantidad,
            stock_resultante=nuevo_stock, motivo=motivo, ticket_uuid=None,
            usuario=usuario, origen=origen)
    return _con_reintento_optimista(codigo, cantidad, _mov)


def restar_stock_manual(codigo: str, cantidad: int, *, usuario: str, motivo: str = "Baja manual",
                         origen: str = "MAESTRO") -> int:
    if cantidad <= 0:
        raise ValueError(f"Cantidad inválida para restar: {cantidad} (tiene que ser mayor a 0)")

    def _mov(conn, producto, nuevo_stock):
        _registrar_movimiento(
            conn, producto_codigo=codigo, tipo="SALIDA_MANUAL", cantidad=cantidad,
            stock_resultante=nuevo_stock, motivo=motivo, ticket_uuid=None,
            usuario=usuario, origen=origen)
    return _con_reintento_optimista(codigo, -cantidad, _mov)


def restar_stock_por_lector(codigo: str, *, usuario: str, cantidad: int = 1,
                             origen: str = "MAESTRO") -> int:
    """Atajo para el flujo 'enfocar input oculto -> leer EAN -> descontar
    N unidades', usado en el panel del dueño para salidas por lector."""
    return restar_stock_manual(codigo, cantidad, usuario=usuario,
                                motivo="Lector de código de barras", origen=origen)


def _guardar_costo_de_factura(codigo: str, costo: float) -> None:
    """El costo que trae la factura, con la cadena de la hoja de Precios
    coherente: el costo sin IVA se mueve en la misma proporción (o sale del
    IVA general si no había) y el % de ganancia pasa a ser el real con el
    precio de venta, que NO se toca (lo decide el dueño, no la factura).

    Antes solo se pisaba el Precio Costo: el costo sin IVA y el % quedaban
    los de antes, la hoja mostraba una ganancia que ya no era, y el ajuste
    masivo "sobre el costo" partía de esos números."""
    from pos_core import precios
    with transaction() as conn:
        actual = conn.execute(
            "SELECT precio_compra, costo_sin_iva FROM Productos WHERE codigo = ?", (codigo,)
        ).fetchone()
        if actual is None:
            return
        anterior = float(actual["precio_compra"] or 0)
        sin_iva = float(actual["costo_sin_iva"] or 0)
        if anterior > 0 and sin_iva > 0:
            sin_iva = round(sin_iva * costo / anterior, 2)
        else:
            sin_iva = round(costo / (1 + precios.IVA_POR_DEFECTO / 100.0), 2)
        conn.execute(
            "UPDATE Productos SET precio_compra = ?, costo_sin_iva = ?, actualizado_en = ?, "
            "version = version + 1 WHERE codigo = ?",
            (costo, sin_iva, _now(), codigo),
        )
        precios.sincronizar_margen(conn, codigo)


def sumar_stock_por_factura_pdf(items: list, *, usuario: str, factura_nombre: str,
                                 origen: str = "MAESTRO") -> list:
    """items: lista de dicts {codigo, cantidad, precio_compra}. Aplica
    todo el remito en una única corrida de transacciones (una por línea,
    para no bloquear el resto del stock por una línea con error) y
    devuelve el detalle de qué se aplicó y qué falló."""
    resultados = []
    for item in items:
        try:
            # Una entrada de mercadería es siempre un entero positivo. Con un
            # negativo esto RESTABA stock dejando un movimiento "ENTRADA_PDF"
            # de cantidad negativa, y con una fracción dejaba stock con coma.
            cantidad = item["cantidad"]
            if isinstance(cantidad, bool) or not isinstance(cantidad, int) or cantidad <= 0:
                raise ValueError(f"Cantidad inválida para sumar: {cantidad!r} (tiene que ser un "
                                 f"entero mayor a 0)")
            nuevo_stock = _con_reintento_optimista(
                item["codigo"], item["cantidad"],
                lambda conn, producto, ns, it=item: _registrar_movimiento(
                    conn, producto_codigo=it["codigo"], tipo="ENTRADA_PDF",
                    cantidad=it["cantidad"], stock_resultante=ns,
                    motivo=f"Factura PDF: {factura_nombre}", ticket_uuid=None,
                    usuario=usuario, origen=origen),
            )
            if item.get("precio_compra"):
                _guardar_costo_de_factura(item["codigo"], float(item["precio_compra"]))
            resultados.append({"codigo": item["codigo"], "ok": True, "stock_nuevo": nuevo_stock})
        except Exception as e:
            # Cualquier falla en esta línea (producto inexistente, sin
            # stock suficiente, o incluso el RuntimeError de
            # _con_reintento_optimista si se agotan los reintentos por
            # concurrencia) se aísla acá: una línea con problemas no debe
            # frenar el resto del remito, tal como dice el docstring.
            resultados.append({"codigo": item["codigo"], "ok": False, "error": str(e)})
    return resultados

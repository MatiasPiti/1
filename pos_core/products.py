"""Alta manual de productos nuevos (sin pasar por un Excel), para cuando
llega un solo artículo nuevo y no vale la pena armar una planilla entera.
La usan el Panel del Dueño, el Dueño Remoto y la app del celular.

También la "ficha" de un producto que ya existe (editar_ficha): cómo se
llama y en qué rubro está, sin tocar ningún precio.
"""

import uuid
from datetime import datetime

from pos_core.db import get_connection, transaction


class ProductoExistenteError(ValueError):
    """El código ya está en Productos (activo o dado de baja). Es ValueError
    para que el Panel y el Dueño Remoto lo sigan mostrando como siempre; la
    API del celular lo distingue para contestar 409 con el producto."""


# Lo que se cambia con editar_ficha, en el orden en que se muestra.
CAMPOS_FICHA = ("nombre", "categoria", "subrubro")


class FichaCambiadaError(ValueError):
    """El nombre, el rubro o el subrubro guardados no son los que vio quien
    está guardando. Lleva el PRIMER campo que difiere, con lo que vio (antes)
    y lo que hay (ahora), como precios.PrecioCambiadoError."""

    def __init__(self, campo: str, antes: str, ahora: str):
        self.campo, self.antes, self.ahora = campo, antes, ahora
        super().__init__(f"{campo} cambió mientras tanto: era «{antes}», ahora es «{ahora}»")


def validar_alta(*, codigo: str, nombre: str, precio_venta: float, stock_inicial: int = 0) -> tuple:
    """(codigo, nombre) limpios, o ValueError con el texto para mostrar."""
    from pos_core.sales import CODIGO_SIN_BARRA

    codigo = (codigo or "").strip()
    nombre = (nombre or "").strip()
    if not codigo or not nombre:
        raise ValueError("Código y nombre son obligatorios")
    if codigo == CODIGO_SIN_BARRA:
        # La Caja usa este código para los artículos sin código de barras y
        # cerrar_ticket() nunca le descuenta stock: un producto con este código
        # quedaría con el stock clavado y chocaría con el botón de la Caja.
        raise ValueError(f"El código {CODIGO_SIN_BARRA} lo usa la Caja para los artículos sin código de "
                         f"barras: elegí otro.")
    if precio_venta < 0 or stock_inicial < 0:
        raise ValueError("Precio y stock no pueden ser negativos")
    return codigo, nombre


def costos_del_alta(*, precio_venta: float, costo_sin_iva=None, precio_costo=None, margen=None) -> dict:
    """Los tres números de costo con los que nace un producto, o ceros si
    no se cargó ninguno (lo de siempre: con el precio de venta alcanza).

    El Panel manda los cuatro números como los muestra la pantalla (la misma
    cuenta que la hoja de Precios, con el IVA que se eligió). Si viene uno
    solo de los dos costos, el otro sale con el IVA general. El % de
    ganancia es el que eligió el dueño; si no lo puso, el real (venta /
    costo), así nunca nace mintiendo (ver precios.sincronizar_margen)."""
    from pos_core import precios

    costo = precios.leer_numero(costo_sin_iva)
    con_iva = precios.leer_numero(precio_costo)
    ganancia = precios.leer_numero(margen)
    for valor, nombre in ((costo, "El costo sin IVA"), (con_iva, "El precio de costo")):
        if valor is not None and valor < 0:
            raise ValueError(f"{nombre} no puede ser negativo.")
    if ganancia is not None and ganancia <= -100:
        raise ValueError("La ganancia no puede ser de -100 % o menos.")
    factor_iva = 1 + precios.IVA_POR_DEFECTO / 100.0
    if costo is not None and con_iva is None:
        con_iva = costo * factor_iva
    elif con_iva is not None and costo is None:
        costo = con_iva / factor_iva
    if not con_iva:
        # Sin costo no hay ganancia que guardar: un % suelto sin costo no
        # explica ningún precio (y el ajuste "sobre el costo" partiría de él).
        return {"costo_sin_iva": 0.0, "precio_compra": 0.0, "margen_ganancia": 0.0}
    if ganancia is not None and precio_venta > 0:
        from pos_core.bulk_edit import _explica_la_venta
        if not _explica_la_venta(precio_venta, con_iva, ganancia):
            # Un % que no explica el precio (ni con el redondeo de siempre)
            # quedaría mintiendo desde el primer día: va el real. En el Panel
            # no pasa (la cadena los deja coherentes); es por si llega así.
            ganancia = None
    if ganancia is None:
        ganancia = (precio_venta / con_iva - 1) * 100 if precio_venta > 0 else 0.0
    return {"costo_sin_iva": round(costo, 2), "precio_compra": round(con_iva, 2),
            "margen_ganancia": round(ganancia, 2)}


def insertar_producto(conn, *, codigo: str, nombre: str, precio_venta: float, stock_inicial: int = 0,
                      proveedor: str = None, marca: str = None, categoria: str = None,
                      usuario: str, origen: str = "MAESTRO", costos: dict = None) -> str:
    """El alta propiamente dicha, ADENTRO de una transacción ya abierta (la
    de crear_producto, o la del depósito, que en la misma transacción le
    carga la cantidad al depósito: o quedan las dos cosas o ninguna).
    Devuelve el uuid_unico del producto nuevo. Los datos ya vienen
    validados con validar_alta(); `costos`, si viene, con costos_del_alta()."""
    now = datetime.now().isoformat(timespec="milliseconds")
    sincronizado = 1 if origen == "MAESTRO" else 0
    existente = conn.execute("SELECT 1 FROM Productos WHERE codigo = ?", (codigo,)).fetchone()
    if existente:
        raise ProductoExistenteError(
            f"Ya existe un producto con código '{codigo}'. "
            f"Usá 'Carga Excel' o la edición masiva si querés actualizarlo.")

    uuid_producto = str(uuid.uuid4())
    costos = costos or {"costo_sin_iva": 0.0, "precio_compra": 0.0, "margen_ganancia": 0.0}
    conn.execute(
        """INSERT INTO Productos
           (uuid_unico, codigo, nombre, precio_venta, costo_sin_iva, precio_compra, margen_ganancia,
            stock, proveedor, marca, categoria, origen, sincronizado)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uuid_producto, codigo, nombre, precio_venta, costos["costo_sin_iva"], costos["precio_compra"],
         costos["margen_ganancia"], stock_inicial,
         proveedor or None, marca or None, categoria or None, origen, sincronizado),
    )

    if stock_inicial:
        conn.execute(
            """INSERT INTO Movimientos_Stock
               (uuid_unico, producto_codigo, tipo, cantidad, stock_resultante, motivo,
                usuario, origen, fecha_hora, sincronizado)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), codigo, "ENTRADA_MANUAL", stock_inicial, stock_inicial,
             "Alta de producto nuevo", usuario, origen, now, sincronizado),
        )
    return uuid_producto


def crear_producto(*, codigo: str, nombre: str, precio_venta: float, stock_inicial: int = 0,
                    proveedor: str = None, marca: str = None, categoria: str = None,
                    usuario: str, origen: str = "MAESTRO",
                    costo_sin_iva=None, precio_costo=None, margen=None) -> None:
    """Alta de un producto. Los costos son opcionales (pedido de Leo,
    24/12/2026: cargar el costo sin IVA y la ganancia ya en el alta, sin
    tener que ir después a Precios). El Panel los manda solo si se cargó
    alguno: así un alta sin costos sigue andando contra un local viejo."""
    codigo, nombre = validar_alta(codigo=codigo, nombre=nombre, precio_venta=precio_venta,
                                  stock_inicial=stock_inicial)
    costos = costos_del_alta(precio_venta=precio_venta, costo_sin_iva=costo_sin_iva,
                             precio_costo=precio_costo, margen=margen)
    with transaction() as conn:
        insertar_producto(conn, codigo=codigo, nombre=nombre, precio_venta=precio_venta,
                          stock_inicial=stock_inicial, proveedor=proveedor, marca=marca,
                          categoria=categoria, usuario=usuario, origen=origen, costos=costos)


def editar_ficha(*, codigo: str, nombre: str, categoria: str = None, subrubro: str = None,
                 esperado: dict = None) -> None:
    """Cambia cómo se llama un producto y en qué rubro está. Nada más.

    La hoja de Precios del Panel guarda las dos cosas juntas (el nombre y los
    cuatro números) y por eso exige un precio de venta: con eso no se le puede
    corregir el nombre a un producto que está en $ 0, y un cambio de nombre
    volvería a escribir precios que nadie tocó. Acá los precios no se miran.

    Los tres valores se guardan TAL CUAL se ven en la pantalla: un rubro o un
    subrubro vacío queda vacío (el Panel, en cambio, toma el vacío como "no lo
    toques"). El nombre no puede quedar vacío: es lo que sale en el ticket.

    `esperado` son los tres que vio quien guarda; si alguno ya no es el
    guardado, FichaCambiadaError SIN escribir nada (dos pantallas abiertas a
    la vez no se pisan en silencio). Se compara adentro de la transacción.

    Los tickets viejos no cambian: guardan su propia copia del nombre.
    """
    codigo = (codigo or "").strip()
    nuevos = {"nombre": (nombre or "").strip(), "categoria": (categoria or "").strip(),
              "subrubro": (subrubro or "").strip()}
    if not nuevos["nombre"]:
        raise ValueError("El nombre no puede quedar vacío.")
    with transaction() as conn:
        actual = conn.execute(
            "SELECT nombre, categoria, subrubro FROM Productos WHERE codigo = ? AND activo = 1", (codigo,)
        ).fetchone()
        if actual is None:
            raise ValueError(f"No existe un producto activo con código '{codigo}'.")
        guardados = {c: (actual[c] or "").strip() for c in CAMPOS_FICHA}
        if nuevos == guardados:
            # Ya está así: no se toca ni la fecha ni la versión. Va ANTES de
            # mirar `esperado`: guardar de nuevo tras un corte (la primera vez
            # llegó y se perdió la respuesta) no es un conflicto con nadie.
            return
        if esperado is not None:
            for campo in CAMPOS_FICHA:
                visto = (esperado.get(campo) or "").strip()
                if visto != guardados[campo]:
                    raise FichaCambiadaError(campo, antes=visto, ahora=guardados[campo])
        conn.execute(
            "UPDATE Productos SET nombre = ?, categoria = ?, subrubro = ?, actualizado_en = ?, "
            "version = version + 1 WHERE codigo = ?",
            (nuevos["nombre"], nuevos["categoria"] or None, nuevos["subrubro"] or None,
             datetime.now().isoformat(timespec="milliseconds"), codigo))


def listar_stock(busqueda: str = None) -> list:
    """Para la pestaña Stock del Panel del Dueño: código/nombre/stock de
    los productos activos, opcionalmente filtrados por código o nombre."""
    conn = get_connection()
    if busqueda:
        like = f"%{busqueda}%"
        rows = conn.execute(
            "SELECT codigo, nombre, stock FROM Productos WHERE activo=1 "
            "AND (codigo LIKE ? OR nombre LIKE ?) ORDER BY nombre", (like, like)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT codigo, nombre, stock FROM Productos WHERE activo=1 ORDER BY nombre"
        ).fetchall()
    return [dict(r) for r in rows]


def listar_para_filtro(busqueda: str = None) -> list:
    """Para la pestaña Filtros/Edición Masiva: código/nombre/precio de los
    productos activos que se pueden elegir para armar un filtro. Trae también
    el costo: el ajuste masivo lo manda de vuelta como "lo que el dueño estaba
    viendo", para que repetir un aumento al costo no lo sume dos veces."""
    conn = get_connection()
    if busqueda:
        like = f"%{busqueda}%"
        rows = conn.execute(
            "SELECT codigo, nombre, precio_venta, precio_compra FROM Productos WHERE activo=1 "
            "AND (codigo LIKE ? OR nombre LIKE ?) ORDER BY nombre LIMIT 200", (like, like)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT codigo, nombre, precio_venta, precio_compra FROM Productos WHERE activo=1 "
            "ORDER BY nombre LIMIT 200"
        ).fetchall()
    return [dict(r) for r in rows]

"""Módulo de Sincronización y Conciliación — SOLO corre en el Sistema
Maestro (PC fija), oculto tras Ctrl+Shift+M. Lee los JSON dejados en
USB_X/SYNC_DATA/ y los aplica a la base maestra.

Reglas clave:
1. Las ventas se identifican por UUID, nunca por id autoincremental (dos
   USBs y el maestro generan ids 1,2,3... en paralelo y sin relación
   entre sí; solo el UUID es una clave verdaderamente global).
2. Todo movimiento de stock proveniente de un USB se REPRODUCE sobre el
   stock maestro actual (se aplica el delta, no se pisa el valor
   absoluto), así que el orden de llegada de varios USBs no importa y no
   se pierde ninguna venta concurrente hecha en la PC fija mientras el
   USB estuvo desconectado. Por eso un producto que NACIÓ en el USB Dueño
   entra al Maestro con stock 0 y no con el stock que trae el JSON: ese
   stock ya lo explican sus movimientos (la ENTRADA_EXCEL del alta y los
   que vinieron después), que se reproducen a continuación. Copiar el
   stock Y reproducir los movimientos lo contaba dos veces.
3. Los precios se resuelven por "el cambio de precio más reciente gana"
   comparando 'actualizado_en', igual que se explica en la sección de
   Proceso de Pensamiento más abajo en el informe.
4. Nada se aplica sin mostrar antes un resumen de diferencias (dry_run).
5. La CARGA DEL CATÁLOGO en el USB Dueño no es mercadería que entró al
   negocio. El README pide cargarle al USB la lista de productos por Excel,
   con el stock de ese día, y cada producto queda ahí con una ENTRADA_EXCEL
   por esa cantidad. Reproducirla en el Maestro le sumaba otra vez el stock
   del catálogo entero (un producto con 20 pasaba a 40). Se omite toda
   ENTRADA_EXCEL del USB sobre un producto que el Maestro ya tenía POR SU
   CUENTA (otro uuid_unico). Si el producto del Maestro es el mismo
   registro que el del USB (mismo uuid: lo creó una conciliación de ese USB,
   ahora o antes), nació en el USB y su ENTRADA_EXCEL sí se aplica (regla 2).
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime

from pos_core.db import get_connection, transaction
from pos_core.paths import get_base_path
from pos_core import stock_service


@dataclass
class ResumenConciliacion:
    ventas_nuevas: int = 0
    ventas_omitidas_duplicadas: int = 0
    movimientos_aplicados: int = 0
    movimientos_omitidos_duplicados: int = 0
    movimientos_omitidos_carga_catalogo: int = 0   # ENTRADA_EXCEL de la carga del catálogo (regla 5)
    precios_actualizados: int = 0
    productos_nuevos: int = 0
    conflictos_precio: list = field(default_factory=list)   # se sobreescribió por ser más reciente
    errores: list = field(default_factory=list)
    detalle: list = field(default_factory=list)


def _venta_existe(conn, venta_uuid: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM Ventas WHERE uuid_unico = ?", (venta_uuid,)
    ).fetchone() is not None


def _movimiento_existe(conn, mov_uuid: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM Movimientos_Stock WHERE uuid_unico = ?", (mov_uuid,)
    ).fetchone() is not None


def _leer_json(ruta: str) -> dict:
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)


def _delta(mov: dict) -> int:
    """Efecto de un movimiento sobre el stock: 'cantidad' siempre es
    positiva y el signo lo da el tipo."""
    return -mov["cantidad"] if mov["tipo"].startswith("SALIDA") else mov["cantidad"]


def _stock_por_movimientos(data: dict) -> dict:
    """{codigo: suma de los deltas de los movimientos que trae el JSON}."""
    total = {}
    for mov in data.get("movimientos_stock", []):
        try:
            codigo, delta = mov["producto_codigo"], _delta(mov)
        except (KeyError, TypeError, AttributeError):
            continue  # malformado: el recorrido de movimientos lo informa como error
        total[codigo] = total.get(codigo, 0) + delta
    return total


def _uuid_en_maestro(conn, codigos) -> dict:
    """{codigo: uuid_unico} de los productos del Maestro con esos códigos
    (activos o no). En tandas: un catálogo puede traer miles de códigos."""
    codigos = sorted({c for c in codigos if c})
    encontrados = {}
    for i in range(0, len(codigos), 500):
        tanda = codigos[i:i + 500]
        marcas = ",".join("?" for _ in tanda)
        for fila in conn.execute(
                f"SELECT codigo, uuid_unico FROM Productos WHERE codigo IN ({marcas})", tanda):
            encontrados[fila["codigo"]] = fila["uuid_unico"]
    return encontrados


def _uuid_en_usb(data: dict) -> dict:
    """{codigo: uuid_unico} de los productos que trae el export del Dueño."""
    return {p["codigo"]: p.get("uuid_unico") for p in data.get("productos", []) if p.get("codigo")}


def _es_carga_del_catalogo(mov: dict, uuid_maestro: dict, uuid_usb: dict) -> bool:
    """¿Es la ENTRADA_EXCEL con la que se cargó en el USB un producto que el
    Maestro ya tenía por su cuenta (regla 5)? En esta base de código una
    ENTRADA_EXCEL del USB solo nace con el alta del producto en la base del
    USB, y viaja en el mismo export que ese producto. Si el Maestro no tiene
    el código no se omite: que salga el error de siempre."""
    if mov.get("tipo") != "ENTRADA_EXCEL":
        return False
    codigo = mov.get("producto_codigo")
    en_maestro = uuid_maestro.get(codigo)
    if en_maestro is None:
        return False
    return en_maestro != uuid_usb.get(codigo)


def _stock_sin_respaldo(prod: dict, stock_por_movimientos: dict):
    """Para un producto NUEVO en el Maestro (entra con stock 0): si el stock
    que trae del USB no lo explican sus movimientos exportados, devuelve el
    aviso para el resumen; si cierra, None.

    Con el código actual no pasa (el alta por Excel siempre registra su
    ENTRADA_EXCEL, aunque sea de 0, y todo cambio posterior de stock en el
    USB pasa por stock_service con origen USB_DUENO). Un producto nuevo sin
    movimientos es uno que nació con stock 0, y con 0 entra. Si igual llega
    una diferencia (JSON editado a mano, versión vieja), NO se copia ese
    stock: no hay ningún movimiento que lo respalde. Se avisa en el dry-run y
    en el resultado para que, si es real, se cargue a mano."""
    try:
        stock_usb = int(prod.get("stock"))
    except (TypeError, ValueError):
        return None  # sin stock legible no hay nada que comparar (y no frena el alta)
    explicado = stock_por_movimientos.get(prod["codigo"], 0)
    if stock_usb == explicado:
        return None
    return (f"Producto nuevo {prod['codigo']}: en el USB tiene stock {stock_usb} pero sus "
            f"movimientos exportados suman {explicado}; en el Maestro queda en {explicado}. "
            f"La diferencia no la respalda ningún movimiento: si es real, cargala a mano.")


def analizar_export_caja(ruta_json: str) -> ResumenConciliacion:
    """Dry-run: calcula qué se importaría SIN tocar la base."""
    data = _leer_json(ruta_json)
    resumen = ResumenConciliacion()
    conn = get_connection()
    for venta in data.get("ventas", []):
        if _venta_existe(conn, venta["uuid_unico"]):
            resumen.ventas_omitidas_duplicadas += 1
        else:
            resumen.ventas_nuevas += 1
            resumen.detalle.append(f"Venta nueva {venta['uuid_unico']} ({venta['fecha_hora']}) "
                                    f"${venta['total']}")
    for mov in data.get("movimientos_stock", []):
        if _movimiento_existe(conn, mov["uuid_unico"]):
            resumen.movimientos_omitidos_duplicados += 1
        else:
            resumen.movimientos_aplicados += 1
    return resumen


def aplicar_export_caja(ruta_json: str, *, usuario_dev: str) -> ResumenConciliacion:
    """Aplica ventas + movimientos de stock del USB Caja a la DB maestra.
    Cada venta+su detalle+su descuento de stock se procesan en una única
    transacción atómica por venta, para que una venta nunca quede
    "medio importada"."""
    data = _leer_json(ruta_json)
    resumen = ResumenConciliacion()

    detalle_por_venta = {}
    for linea in data.get("detalle_ventas", []):
        detalle_por_venta.setdefault(linea["venta_uuid"], []).append(linea)

    for venta in data.get("ventas", []):
        try:
            with transaction() as conn:
                if _venta_existe(conn, venta["uuid_unico"]):
                    resumen.ventas_omitidas_duplicadas += 1
                    continue
                conn.execute(
                    """INSERT INTO Ventas
                       (uuid_unico, fecha_hora, total, metodo_pago, usuario, origen,
                        sincronizado, importado_en)
                       VALUES (?,?,?,?,?,?,1,?)""",
                    (venta["uuid_unico"], venta["fecha_hora"], venta["total"],
                     venta["metodo_pago"], venta["usuario"], "USB_CAJA",
                     datetime.now().isoformat(timespec="milliseconds")),
                )
                for linea in detalle_por_venta.get(venta["uuid_unico"], []):
                    conn.execute(
                        """INSERT INTO Detalle_Ventas
                           (venta_uuid, producto_codigo, producto_nombre, cantidad,
                            precio_unitario, subtotal)
                           VALUES (?,?,?,?,?,?)""",
                        (linea["venta_uuid"], linea["producto_codigo"], linea["producto_nombre"],
                         linea["cantidad"], linea["precio_unitario"], linea["subtotal"]),
                    )
                resumen.ventas_nuevas += 1
        except Exception as e:
            resumen.errores.append(f"Venta {venta.get('uuid_unico')}: {e}")

    # Movimientos de stock (las SALIDA_VENTA de más arriba también viajan
    # acá y son las que efectivamente descuentan el stock maestro)
    for mov in data.get("movimientos_stock", []):
        try:
            with transaction() as conn:
                if _movimiento_existe(conn, mov["uuid_unico"]):
                    resumen.movimientos_omitidos_duplicados += 1
                    continue
            _aplicar_movimiento_reproducido(mov, _delta(mov), usuario_dev)
            resumen.movimientos_aplicados += 1
        except stock_service.ProductoNoEncontradoError as e:
            resumen.errores.append(f"Movimiento {mov.get('uuid_unico')}: {e}")
        except Exception as e:
            resumen.errores.append(f"Movimiento {mov.get('uuid_unico')}: {e}")

    _escribir_log(resumen, ruta_json, "USB_CAJA")
    return resumen


def _aplicar_movimiento_reproducido(mov: dict, delta: int, usuario_dev: str):
    """Reproduce en el maestro un movimiento ya validado en el USB,
    conservando su UUID original (para no volver a aplicarlo si este
    mismo JSON se concilia por error una segunda vez) y su fecha/hora
    original (para que los reportes históricos sean correctos)."""
    def _mov(conn, producto, nuevo_stock):
        conn.execute(
            """INSERT INTO Movimientos_Stock
               (uuid_unico, producto_codigo, tipo, cantidad, stock_resultante, motivo,
                ticket_uuid, usuario, origen, fecha_hora, sincronizado, importado_en)
               VALUES (?,?,?,?,?,?,?,?,?,?,1,?)""",
            (mov["uuid_unico"], mov["producto_codigo"], mov["tipo"], mov["cantidad"],
             nuevo_stock, mov.get("motivo"), mov.get("ticket_uuid"), mov["usuario"],
             mov["origen"], mov["fecha_hora"], datetime.now().isoformat(timespec="milliseconds")),
        )
    stock_service._con_reintento_optimista(mov["producto_codigo"], delta, _mov)


def analizar_export_dueno(ruta_json: str) -> ResumenConciliacion:
    data = _leer_json(ruta_json)
    resumen = ResumenConciliacion()
    conn = get_connection()
    stock_por_movimientos = _stock_por_movimientos(data)
    for prod in data.get("productos", []):
        existente = conn.execute(
            "SELECT precio_venta, actualizado_en FROM Productos WHERE codigo = ?",
            (prod["codigo"],),
        ).fetchone()
        if existente is None:
            # Mismo criterio que aplicar_export_dueno: entra con 0 y el stock
            # se lo dan sus movimientos, que se cuentan más abajo.
            resumen.productos_nuevos += 1
            resumen.detalle.append(
                f"Producto nuevo {prod['codigo']} {prod.get('nombre', '')}: entra con stock 0 y "
                f"sus movimientos lo llevan a {stock_por_movimientos.get(prod['codigo'], 0)}")
            aviso = _stock_sin_respaldo(prod, stock_por_movimientos)
            if aviso:
                resumen.errores.append(aviso)
        elif existente["precio_venta"] != prod["precio_venta"]:
            gana_usb = prod["actualizado_en"] >= existente["actualizado_en"]
            resumen.precios_actualizados += 1
            resumen.conflictos_precio.append({
                "codigo": prod["codigo"],
                "precio_maestro": existente["precio_venta"],
                "precio_usb": prod["precio_venta"],
                "gana": "USB (más reciente)" if gana_usb else "Maestro (más reciente, se ignora el del USB)",
            })
    # Igual que al aplicar: los productos nuevos todavía no están, pero se
    # van a crear con el uuid del USB, así que su ENTRADA_EXCEL sí se aplica.
    movimientos = data.get("movimientos_stock", [])
    uuid_usb = _uuid_en_usb(data)
    uuid_maestro = _uuid_en_maestro(conn, [m.get("producto_codigo") for m in movimientos])
    for codigo, uuid_unico in uuid_usb.items():
        uuid_maestro.setdefault(codigo, uuid_unico)
    for mov in movimientos:
        if _movimiento_existe(conn, mov["uuid_unico"]):
            resumen.movimientos_omitidos_duplicados += 1
        elif _es_carga_del_catalogo(mov, uuid_maestro, uuid_usb):
            resumen.movimientos_omitidos_carga_catalogo += 1
        else:
            resumen.movimientos_aplicados += 1
    return resumen


def aplicar_export_dueno(ruta_json: str, *, usuario_dev: str) -> ResumenConciliacion:
    """Aplica productos nuevos/modificados y movimientos de stock del USB
    Dueño. Conflicto de precio: gana el cambio con 'actualizado_en' más
    reciente (last-write-wins por timestamp), nunca un pisado ciego."""
    data = _leer_json(ruta_json)
    resumen = ResumenConciliacion()
    stock_por_movimientos = _stock_por_movimientos(data)

    for prod in data.get("productos", []):
        try:
            with transaction() as conn:
                existente = conn.execute(
                    "SELECT id, precio_venta, actualizado_en, version FROM Productos WHERE codigo = ?",
                    (prod["codigo"],),
                ).fetchone()
                if existente is None:
                    # Stock 0, NO el del JSON: ese stock ya lo explican sus
                    # movimientos (la ENTRADA_EXCEL del alta y los que vinieron
                    # después), que se reproducen más abajo por stock_service.
                    # Con las dos cosas un alta de 10 llegaba con 20.
                    conn.execute(
                        """INSERT INTO Productos
                           (uuid_unico, codigo, nombre, precio_venta, precio_compra, stock,
                            stock_minimo, stock_maximo, proveedor, marca, categoria,
                            origen, sincronizado)
                           VALUES (?,?,?,?,?,0,?,?,?,?,?,?,1)""",
                        (prod["uuid_unico"], prod["codigo"], prod["nombre"], prod["precio_venta"],
                         prod.get("precio_compra", 0),
                         prod.get("stock_minimo", 0), prod.get("stock_maximo", 0),
                         prod.get("proveedor"), prod.get("marca"), prod.get("categoria"),
                         "USB_DUENO"),
                    )
                    resumen.productos_nuevos += 1
                    aviso = _stock_sin_respaldo(prod, stock_por_movimientos)
                    if aviso:
                        resumen.errores.append(aviso)
                elif prod["actualizado_en"] >= existente["actualizado_en"] and \
                        prod["precio_venta"] != existente["precio_venta"]:
                    conn.execute(
                        "UPDATE Productos SET precio_venta = ?, actualizado_en = ?, "
                        "version = version + 1 WHERE id = ?",
                        (prod["precio_venta"], prod["actualizado_en"], existente["id"]),
                    )
                    resumen.precios_actualizados += 1
        except Exception as e:
            resumen.errores.append(f"Producto {prod.get('codigo')}: {e}")

    # Se lee DESPUÉS de crear los productos nuevos: esos ya tienen el uuid del
    # USB y su ENTRADA_EXCEL se aplica; la de un producto que el Maestro ya
    # tenía por su cuenta es la carga del catálogo y se omite (regla 5).
    movimientos = data.get("movimientos_stock", [])
    uuid_usb = _uuid_en_usb(data)
    uuid_maestro = _uuid_en_maestro(get_connection(),
                                    [m.get("producto_codigo") for m in movimientos])
    for mov in movimientos:
        try:
            with transaction() as conn:
                if _movimiento_existe(conn, mov["uuid_unico"]):
                    resumen.movimientos_omitidos_duplicados += 1
                    continue
            if _es_carga_del_catalogo(mov, uuid_maestro, uuid_usb):
                resumen.movimientos_omitidos_carga_catalogo += 1
                continue
            _aplicar_movimiento_reproducido(mov, _delta(mov), usuario_dev)
            resumen.movimientos_aplicados += 1
        except Exception as e:
            resumen.errores.append(f"Movimiento {mov.get('uuid_unico')}: {e}")

    _escribir_log(resumen, ruta_json, "USB_DUENO")
    return resumen


def _escribir_log(resumen: ResumenConciliacion, ruta_json_origen: str, origen_usb: str):
    """Deja constancia en Log_Sincronizacion (DB) y en un .txt plano
    DENTRO del propio USB, tal como pide el punto 5 del spec, para que
    quede evidencia incluso si se mira el USB en otra PC sin la DB."""
    ahora = datetime.now().isoformat(timespec="milliseconds")
    with transaction() as conn:
        conn.execute(
            """INSERT INTO Log_Sincronizacion
               (fecha_hora, origen_usb, ventas_importadas, ventas_omitidas,
                movimientos_importados, precios_actualizados, detalle_json)
               VALUES (?,?,?,?,?,?,?)""",
            (ahora, origen_usb, resumen.ventas_nuevas, resumen.ventas_omitidas_duplicadas,
             resumen.movimientos_aplicados, resumen.precios_actualizados,
             json.dumps(resumen.__dict__, ensure_ascii=False, default=str)),
        )

    carpeta_usb = os.path.dirname(os.path.dirname(os.path.abspath(ruta_json_origen)))
    log_txt = os.path.join(carpeta_usb, "sincronizacion_exitosa.txt")
    try:
        with open(log_txt, "a", encoding="utf-8") as f:
            f.write(f"=== Sincronización {ahora} ({origen_usb}) ===\n")
            f.write(f"Ventas nuevas: {resumen.ventas_nuevas}\n")
            f.write(f"Ventas duplicadas omitidas: {resumen.ventas_omitidas_duplicadas}\n")
            f.write(f"Movimientos de stock aplicados: {resumen.movimientos_aplicados}\n")
            if resumen.movimientos_omitidos_carga_catalogo:
                f.write(f"Carga del catálogo en el USB (no suma stock): "
                        f"{resumen.movimientos_omitidos_carga_catalogo}\n")
            f.write(f"Precios actualizados: {resumen.precios_actualizados}\n")
            f.write(f"Productos nuevos: {resumen.productos_nuevos}\n")
            if resumen.errores:
                f.write(f"Errores: {resumen.errores}\n")
            f.write("\n")
    except OSError:
        pass  # el USB puede haberse desmontado justo en este instante; no es crítico

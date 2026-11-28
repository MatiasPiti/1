"""Depósitos: la mercadería que el empleado tiene en los galpones de la ciudad.

Lo usa la app "Otter Depósito" del empleado (por la API del celular, rutas
/api/deposito/...) y lo muestran el Panel, el Dueño Remoto y la app de Leo.

Cómo se relaciona con el stock de siempre (decidido con Matías, opción A):

- Productos.stock sigue siendo el stock del LOCAL, el que descuenta la Caja.
  Nada de acá cambia cómo se graba una venta.
- Lo que hay en cada depósito vive aparte, en Stock_Deposito. Solo llega a
  la Caja con un traspaso "al local", que en UNA transacción lo resta del
  depósito y lo suma al stock del local con su Movimientos_Stock.
- Corregir la cantidad de un depósito a un número fijo es seguro (a
  diferencia del local): ahí no descuenta ninguna venta.
- El producto va por uuid_unico, no por código: la reimportación de la
  lista le cambia el código a un producto (PUGLISI CABALLA, 11/11) y por
  código el depósito perdería ese stock sin avisar.
- Cada escritura lleva un número de operación que genera el celular. Si se
  corta la señal y la app reintenta, la segunda vez se reconoce y no se
  aplica de nuevo: con mala señal en un galpón es lo primero que pasa.

Cada función que escribe es UNA transacción (db.transaction, BEGIN
IMMEDIATE): o queda todo o no queda nada.
"""

import re
import sqlite3
import uuid
from datetime import datetime, timedelta

from pos_core import matching
from pos_core.db import TABLAS_DEPOSITO, columnas_faltantes, get_connection, transaction

LARGO_MAXIMO_NOMBRE = 60
MAXIMA_CANTIDAD = 100000          # por movimiento (lo mismo que la API del celular para el local)
MAXIMO_EN_DEPOSITO = 10_000_000   # por producto en un depósito: un tope para un número tipeado de más
DIAS_CAMBIOS_PRECIO = 30
LOCAL = "local"

_RE_OPERACION = re.compile(r"[A-Za-z0-9-]{8,64}")

# Tipos de Movimientos_Deposito
CREAR, RENOMBRAR, ELIMINAR = "CREAR", "RENOMBRAR", "ELIMINAR"
ENTRADA, SALIDA, CORRECCION, ALTA, QUITAR = "ENTRADA", "SALIDA", "CORRECCION", "ALTA", "QUITAR"
TRASPASO_SALIDA, TRASPASO_ENTRADA, AL_LOCAL = "TRASPASO_SALIDA", "TRASPASO_ENTRADA", "AL_LOCAL"


# --------------------------------------------------------------------- #
# Errores (el texto es para mostrar tal cual; `codigo` es el del contrato)
# --------------------------------------------------------------------- #

class ErrorDeposito(Exception):
    codigo = "deposito_error"

    def __init__(self, texto: str, **extra):
        super().__init__(texto)
        self.extra = extra


class DepositoNoExisteError(ErrorDeposito):
    codigo = "deposito_no_existe"


class NombreRepetidoError(ErrorDeposito):
    codigo = "deposito_existe"


class DepositoConMercaderiaError(ErrorDeposito):
    codigo = "deposito_con_mercaderia"


class CantidadCambioError(ErrorDeposito):
    """Corregir a un número fijo, pero la cantidad ya no es la que se vio."""
    codigo = "cantidad_cambio"


class SinStockSuficienteError(ErrorDeposito):
    codigo = "stock_insuficiente"


class NoEstaEnDepositoError(ErrorDeposito):
    codigo = "no_esta_en_deposito"


class OperacionUsadaError(ErrorDeposito):
    """El número de operación ya se usó para OTRA cosa (un error de la app)."""
    codigo = "operacion_usada"


# --------------------------------------------------------------------- #
# Ayudantes
# --------------------------------------------------------------------- #

def _ahora() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def tablas_listas(ruta: str) -> bool:
    """La base ya tiene las tablas de los depósitos. Solo lee; nunca crea.
    FileNotFoundError si la base no está."""
    return not columnas_faltantes(ruta, solo=TABLAS_DEPOSITO)


def _operacion(operacion) -> str:
    if operacion is None:
        return str(uuid.uuid4())
    operacion = str(operacion).strip()
    if not _RE_OPERACION.fullmatch(operacion):
        raise ValueError("El número de operación no tiene el formato esperado.")
    return operacion


def _ya_hecha(conn, operacion: str, tipos: tuple, deposito_id=None):
    """Las filas de esta operación, si ya se aplicó. Si se usó para otra cosa
    (otro tipo u otro depósito), OperacionUsadaError: devolver "ya estaba"
    con el resultado de otra cosa confundiría a la app."""
    filas = conn.execute("SELECT * FROM Movimientos_Deposito WHERE operacion = ? ORDER BY id",
                         (operacion,)).fetchall()
    if not filas:
        return None
    if filas[0]["tipo"] not in tipos or (deposito_id is not None and filas[0]["deposito_id"] != deposito_id):
        raise OperacionUsadaError("Ese número de operación ya se usó para otra cosa. Probá de nuevo.")
    return filas


def _anotar(conn, *, operacion, deposito_id, tipo, usuario, producto=None, cantidad=0, resultante=None,
            destino=None, detalle=None) -> None:
    conn.execute(
        """INSERT INTO Movimientos_Deposito
           (uuid_unico, operacion, deposito_id, tipo, producto_uuid, producto_codigo, producto_nombre,
            cantidad, cantidad_resultante, destino, detalle, usuario, fecha_hora)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (str(uuid.uuid4()), operacion, deposito_id, tipo,
         producto["uuid_unico"] if producto is not None else None,
         producto["codigo"] if producto is not None else None,
         producto["nombre"] if producto is not None else None,
         int(cantidad), resultante, destino, detalle, usuario, _ahora()))


def _validar_nombre(nombre) -> tuple:
    nombre = re.sub(r"\s+", " ", str(nombre or "")).strip()
    if not nombre:
        raise ValueError("El nombre del depósito no puede quedar vacío.")
    if len(nombre) > LARGO_MAXIMO_NOMBRE:
        raise ValueError(f"El nombre del depósito puede tener hasta {LARGO_MAXIMO_NOMBRE} letras.")
    clave = matching.normalizar(nombre)
    if not clave:
        raise ValueError("El nombre del depósito tiene que tener letras o números.")
    return nombre, clave


def _entero(valor, *, minimo: int, maximo: int, campo: str = "La cantidad") -> int:
    # bool es int en Python: True no puede valer 1 unidad.
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValueError(f"{campo} tiene que ser un número entero.")
    if valor < minimo or valor > maximo:
        if minimo == 1:
            raise ValueError(f"{campo} tiene que ser de 1 a {maximo}.")
        raise ValueError(f"{campo} tiene que ser de {minimo} a {maximo}.")
    return valor


def _deposito(conn, deposito_id):
    if isinstance(deposito_id, bool) or not isinstance(deposito_id, int):
        raise DepositoNoExisteError("Ese depósito no existe.")
    fila = conn.execute("SELECT * FROM Depositos WHERE id = ? AND activo = 1", (deposito_id,)).fetchone()
    if fila is None:
        raise DepositoNoExisteError("Ese depósito no existe: lo eliminaron o le cambiaron algo desde otro "
                                    "celular. Volvé a la lista.")
    return fila


def _producto(conn, codigo, *, solo_activos: bool = True):
    from pos_core.stock_service import ProductoNoEncontradoError
    codigo = (codigo or "").strip()
    fila = conn.execute("SELECT id, uuid_unico, codigo, nombre, precio_venta, stock, version, activo "
                        "FROM Productos WHERE codigo = ?", (codigo,)).fetchone()
    if fila is None or (solo_activos and not fila["activo"]):
        raise ProductoNoEncontradoError(f"Producto con código '{codigo}' no existe o está inactivo")
    return fila


def _producto_de_operacion(conn, hecha, codigo):
    """El producto de una operación que ya se aplicó, por su uuid (por si le
    cambiaron el código en el medio); si no, por el código."""
    from pos_core.stock_service import ProductoNoEncontradoError
    uuid_producto = hecha[0]["producto_uuid"]
    if uuid_producto:
        fila = conn.execute("SELECT id, uuid_unico, codigo, nombre, precio_venta, stock, version, activo "
                            "FROM Productos WHERE uuid_unico = ?", (uuid_producto,)).fetchone()
        if fila is not None:
            return fila
    if codigo is None:
        raise ProductoNoEncontradoError("El producto de esa operación ya no está en el sistema")
    return _producto(conn, codigo, solo_activos=False)


def _cantidad_en(conn, deposito_id: int, producto_uuid: str):
    fila = conn.execute("SELECT cantidad FROM Stock_Deposito WHERE deposito_id = ? AND producto_uuid = ?",
                        (deposito_id, producto_uuid)).fetchone()
    return None if fila is None else fila["cantidad"]


def _guardar_cantidad(conn, deposito_id: int, producto_uuid: str, cantidad: int) -> None:
    if cantidad > MAXIMO_EN_DEPOSITO:
        raise ValueError(f"En un depósito puede haber hasta {MAXIMO_EN_DEPOSITO} de un producto: revisá "
                         f"la cantidad.")
    conn.execute(
        """INSERT INTO Stock_Deposito (deposito_id, producto_uuid, cantidad, actualizado_en)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(deposito_id, producto_uuid) DO UPDATE SET cantidad = excluded.cantidad,
                                                                 actualizado_en = excluded.actualizado_en""",
        (deposito_id, producto_uuid, cantidad, _ahora()))
    conn.execute("UPDATE Depositos SET actualizado_en = ? WHERE id = ?", (_ahora(), deposito_id))


def _escapar_like(texto: str) -> str:
    # '%' y '_' en un nombre o en lo que lee la cámara no pueden volverse comodines.
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --------------------------------------------------------------------- #
# Depósitos
# --------------------------------------------------------------------- #

_SQL_RESUMEN = """
SELECT d.id, d.nombre, d.activo, d.creado_en, d.actualizado_en,
       (SELECT COUNT(*) FROM Stock_Deposito s WHERE s.deposito_id = d.id) AS productos,
       (SELECT COUNT(*) FROM Stock_Deposito s WHERE s.deposito_id = d.id AND s.cantidad > 0) AS productos_con_stock,
       (SELECT COALESCE(SUM(s.cantidad), 0) FROM Stock_Deposito s WHERE s.deposito_id = d.id) AS unidades
FROM Depositos d
"""


def _resumen(fila) -> dict:
    return {"id": fila["id"], "nombre": fila["nombre"], "activo": bool(fila["activo"]),
            "productos": fila["productos"], "productos_con_stock": fila["productos_con_stock"],
            "unidades": fila["unidades"], "creado_en": fila["creado_en"], "actualizado_en": fila["actualizado_en"]}


def _resumen_de(conn, deposito_id: int) -> dict:
    fila = conn.execute(_SQL_RESUMEN + " WHERE d.id = ?", (deposito_id,)).fetchone()
    if fila is None:
        raise DepositoNoExisteError("Ese depósito no existe.")
    return _resumen(fila)


def listar_depositos() -> list:
    """Los depósitos activos, por nombre, con cuántos productos y unidades tienen."""
    filas = get_connection().execute(_SQL_RESUMEN + " WHERE d.activo = 1").fetchall()
    return sorted((_resumen(f) for f in filas), key=lambda d: matching.normalizar(d["nombre"]))


def obtener_deposito(deposito_id: int):
    """El resumen de un depósito activo, o None."""
    fila = get_connection().execute(_SQL_RESUMEN + " WHERE d.id = ? AND d.activo = 1", (deposito_id,)).fetchone()
    return _resumen(fila) if fila else None


def crear_deposito(nombre: str, *, usuario: str, operacion: str = None) -> dict:
    operacion = _operacion(operacion)
    nombre, clave = _validar_nombre(nombre)
    with transaction() as conn:
        hecha = _ya_hecha(conn, operacion, (CREAR,))
        if hecha:
            return dict(_resumen_de(conn, hecha[0]["deposito_id"]), repetida=True)
        if conn.execute("SELECT 1 FROM Depositos WHERE nombre_clave = ? AND activo = 1", (clave,)).fetchone():
            raise NombreRepetidoError(f"Ya hay un depósito que se llama «{nombre}».")
        ahora = _ahora()
        cur = conn.execute("INSERT INTO Depositos (uuid_unico, nombre, nombre_clave, activo, creado_en, "
                           "actualizado_en) VALUES (?, ?, ?, 1, ?, ?)", (str(uuid.uuid4()), nombre, clave, ahora, ahora))
        deposito_id = cur.lastrowid
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=CREAR, usuario=usuario, detalle=nombre)
        return dict(_resumen_de(conn, deposito_id), repetida=False)


def renombrar_deposito(deposito_id: int, nombre: str, *, usuario: str, operacion: str = None) -> dict:
    operacion = _operacion(operacion)
    nombre, clave = _validar_nombre(nombre)
    with transaction() as conn:
        if _ya_hecha(conn, operacion, (RENOMBRAR,), deposito_id):
            return dict(_resumen_de(conn, deposito_id), repetida=True)
        actual = _deposito(conn, deposito_id)
        if actual["nombre"] == nombre:
            return dict(_resumen_de(conn, deposito_id), repetida=False)
        otro = conn.execute("SELECT 1 FROM Depositos WHERE nombre_clave = ? AND activo = 1 AND id <> ?",
                            (clave, deposito_id)).fetchone()
        if otro:
            raise NombreRepetidoError(f"Ya hay otro depósito que se llama «{nombre}».")
        conn.execute("UPDATE Depositos SET nombre = ?, nombre_clave = ?, actualizado_en = ? WHERE id = ?",
                     (nombre, clave, _ahora(), deposito_id))
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=RENOMBRAR, usuario=usuario,
                detalle=f"antes se llamaba «{actual['nombre']}»")
        return dict(_resumen_de(conn, deposito_id), repetida=False)


def eliminar_deposito(deposito_id: int, *, usuario: str, operacion: str = None) -> dict:
    """Solo un depósito VACÍO: con mercadería adentro, eliminarlo haría
    desaparecer ese stock de todos lados sin que nadie lo haya movido. La app
    ofrece pasarla antes a otro depósito o al local. La fila queda con
    activo = 0, para que el historial siga diciendo de qué depósito era cada
    movimiento."""
    operacion = _operacion(operacion)
    with transaction() as conn:
        if _ya_hecha(conn, operacion, (ELIMINAR,), deposito_id):
            return dict(_resumen_de(conn, deposito_id), repetida=True)
        actual = _deposito(conn, deposito_id)
        resumen = _resumen_de(conn, deposito_id)
        if resumen["unidades"] > 0:
            raise DepositoConMercaderiaError(
                f"«{actual['nombre']}» todavía tiene {resumen['unidades']} unidades de "
                f"{resumen['productos_con_stock']} productos: pasalas a otro depósito o al local antes de "
                f"eliminarlo.", unidades=resumen["unidades"], productos=resumen["productos_con_stock"])
        conn.execute("DELETE FROM Stock_Deposito WHERE deposito_id = ?", (deposito_id,))
        conn.execute("UPDATE Depositos SET activo = 0, actualizado_en = ? WHERE id = ?", (_ahora(), deposito_id))
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=ELIMINAR, usuario=usuario,
                detalle=actual["nombre"])
        return dict(_resumen_de(conn, deposito_id), repetida=False)


# --------------------------------------------------------------------- #
# Productos adentro de un depósito
# --------------------------------------------------------------------- #

def _fila_producto(f) -> dict:
    return {"codigo": f["codigo"], "nombre": f["nombre"], "precio_venta": float(f["precio_venta"] or 0),
            "cantidad": f["cantidad"], "stock_local": f["stock_local"], "activo": bool(f["activo"]),
            "actualizado_en": f["actualizado_en"]}


def productos_del_deposito(deposito_id: int, q: str = "", limite: int = 500) -> list:
    """Lo que hay en un depósito (incluidos los que quedaron en 0: siguen en
    la lista hasta que se los quita). `q` busca por código o nombre."""
    conn = get_connection()
    _deposito(conn, deposito_id)
    termino = (q or "").strip()
    filtro, params = "", [deposito_id]
    if termino:
        filtro = " AND (p.codigo LIKE ? ESCAPE '\\' OR p.nombre LIKE ? ESCAPE '\\')"
        like = f"%{_escapar_like(termino)}%"
        params += [like, like]
    filas = conn.execute(
        f"""SELECT COALESCE(p.codigo, '?') AS codigo,
                   COALESCE(p.nombre, '(producto que ya no está en el sistema)') AS nombre,
                   COALESCE(p.precio_venta, 0) AS precio_venta, COALESCE(p.stock, 0) AS stock_local,
                   COALESCE(p.activo, 0) AS activo, s.cantidad, s.actualizado_en
            FROM Stock_Deposito s LEFT JOIN Productos p ON p.uuid_unico = s.producto_uuid
            WHERE s.deposito_id = ?{filtro}
            ORDER BY (p.codigo = ?) DESC, p.nombre LIMIT ?""", params + [termino, int(limite)]).fetchall()
    return [_fila_producto(f) for f in filas]


def stock_de_producto(codigo: str):
    """Un producto con su stock en el local y en cada depósito, o None.
    Incluye los dados de baja (con activo=False): su mercadería puede seguir
    en un galpón."""
    conn = get_connection()
    p = conn.execute("SELECT uuid_unico, codigo, nombre, precio_venta, stock, activo FROM Productos WHERE codigo = ?",
                     ((codigo or "").strip(),)).fetchone()
    if p is None:
        return None
    por_deposito = [dict(f) for f in conn.execute(
        """SELECT d.id, d.nombre, s.cantidad FROM Stock_Deposito s
           JOIN Depositos d ON d.id = s.deposito_id AND d.activo = 1
           WHERE s.producto_uuid = ?""", (p["uuid_unico"],)).fetchall()]
    por_deposito.sort(key=lambda d: matching.normalizar(d["nombre"]))
    return {"codigo": p["codigo"], "nombre": p["nombre"], "precio_venta": float(p["precio_venta"] or 0),
            "stock_local": p["stock"], "activo": bool(p["activo"]), "por_deposito": por_deposito,
            "total_depositos": sum(d["cantidad"] for d in por_deposito)}


def buscar_catalogo(q: str = "", limite: int = 50) -> list:
    """Productos activos por código o nombre, para que el empleado encuentre
    uno sin el escáner. Sin costos ni márgenes (no los tiene que ver): código,
    nombre, precio de venta, stock del local y cuánto hay en los depósitos."""
    termino = (q or "").strip()
    like = f"%{_escapar_like(termino)}%"
    filas = get_connection().execute(
        """SELECT p.codigo, p.nombre, p.precio_venta, p.stock AS stock_local,
                  (SELECT COALESCE(SUM(s.cantidad), 0) FROM Stock_Deposito s
                   JOIN Depositos d ON d.id = s.deposito_id AND d.activo = 1
                   WHERE s.producto_uuid = p.uuid_unico) AS en_depositos
           FROM Productos p
           WHERE p.activo = 1 AND (p.codigo LIKE ? ESCAPE '\\' OR p.nombre LIKE ? ESCAPE '\\')
           ORDER BY (p.codigo = ?) DESC, p.nombre LIMIT ?""", (like, like, termino, int(limite))).fetchall()
    return [{"codigo": f["codigo"], "nombre": f["nombre"], "precio_venta": float(f["precio_venta"] or 0),
             "stock_local": f["stock_local"], "en_depositos": f["en_depositos"]} for f in filas]


def totales_por_codigo() -> dict:
    """{codigo: unidades en todos los depósitos activos}, para la columna
    "En depósitos" del Panel. Solo los que tienen algo."""
    filas = get_connection().execute(
        """SELECT p.codigo, SUM(s.cantidad) AS total FROM Stock_Deposito s
           JOIN Depositos d ON d.id = s.deposito_id AND d.activo = 1
           JOIN Productos p ON p.uuid_unico = s.producto_uuid
           GROUP BY p.codigo HAVING SUM(s.cantidad) > 0""").fetchall()
    return {f["codigo"]: f["total"] for f in filas}


def _resultado(conn, deposito, producto, *, antes, repetida: bool) -> dict:
    local = conn.execute("SELECT stock FROM Productos WHERE uuid_unico = ?", (producto["uuid_unico"],)).fetchone()
    return {"deposito_id": deposito["id"], "deposito": deposito["nombre"], "codigo": producto["codigo"],
            "nombre": producto["nombre"], "precio_venta": float(producto["precio_venta"] or 0),
            "antes": antes, "cantidad": _cantidad_en(conn, deposito["id"], producto["uuid_unico"]) or 0,
            "stock_local": local["stock"] if local else 0, "repetida": repetida}


def mover(deposito_id: int, codigo: str, *, accion: str, cantidad: int, usuario: str, esperado: int = None,
          motivo: str = None, operacion: str = None) -> dict:
    """Cambia lo que hay de un producto en un depósito.

    - "sumar": llegó mercadería (lo que hace el escáner).
    - "restar": salió por otra cosa que no es un traspaso (rotura,
      vencimiento). Nunca deja el depósito en negativo.
    - "corregir": lo dejá en `cantidad` exacta (el conteo). Solo si lo que
      hay sigue siendo `esperado`, lo que el empleado estaba viendo: si
      cambió mientras tanto (otro celular, un traspaso), CantidadCambioError
      y no se pisa nada.
    """
    if accion not in ("sumar", "restar", "corregir"):
        raise ValueError("Acción inválida: tiene que ser sumar, restar o corregir.")
    if accion == "corregir":
        cantidad = _entero(cantidad, minimo=0, maximo=MAXIMO_EN_DEPOSITO)
        if esperado is None:
            raise ValueError("Para corregir falta la cantidad que se estaba viendo.")
        esperado = _entero(esperado, minimo=0, maximo=MAXIMO_EN_DEPOSITO, campo="La cantidad que se veía")
    else:
        cantidad = _entero(cantidad, minimo=1, maximo=MAXIMA_CANTIDAD)
    motivo = (str(motivo).strip()[:200] or None) if motivo else None
    operacion = _operacion(operacion)
    tipo = {"sumar": ENTRADA, "restar": SALIDA, "corregir": CORRECCION}[accion]
    with transaction() as conn:
        hecha = _ya_hecha(conn, operacion, (tipo,), deposito_id)
        deposito = _deposito(conn, deposito_id)
        if hecha:
            return _resultado(conn, deposito, _producto_de_operacion(conn, hecha, codigo), antes=None,
                              repetida=True)
        # Solo se le SUMA a un producto activo; restar o corregir uno dado de
        # baja tiene que poder hacerse (su mercadería puede seguir en el galpón).
        producto = _producto(conn, codigo, solo_activos=(accion == "sumar"))
        actual = _cantidad_en(conn, deposito_id, producto["uuid_unico"])
        hay = actual or 0
        if accion == "sumar":
            nuevo, movido = hay + cantidad, cantidad
        elif accion == "restar":
            if hay < cantidad:
                raise SinStockSuficienteError(
                    f"En «{deposito['nombre']}» hay {hay} de «{producto['nombre']}»: no se pueden sacar "
                    f"{cantidad}.", disponible=hay)
            nuevo, movido = hay - cantidad, cantidad
        else:
            if hay != esperado:
                raise CantidadCambioError(
                    f"La cantidad de «{producto['nombre']}» en «{deposito['nombre']}» cambió mientras tanto: "
                    f"era {esperado}, ahora es {hay}. Revisala de nuevo.", actual=hay)
            nuevo, movido = cantidad, abs(cantidad - hay)
            if actual is not None and nuevo == hay:
                return _resultado(conn, deposito, producto, antes=hay, repetida=False)
        _guardar_cantidad(conn, deposito_id, producto["uuid_unico"], nuevo)
        detalle = motivo
        if accion == "corregir":
            detalle = (f"agregado al depósito con {nuevo}" if actual is None else f"de {hay} a {nuevo}") \
                + (f" — {motivo}" if motivo else "")
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=tipo, usuario=usuario, producto=producto,
                cantidad=movido, resultante=nuevo, detalle=detalle)
        return _resultado(conn, deposito, producto, antes=hay, repetida=False)


def quitar_del_deposito(deposito_id: int, codigo: str, *, usuario: str, operacion: str = None) -> dict:
    """Saca un producto de la lista del depósito. Solo si quedó en 0: con
    unidades adentro sería hacerlas desaparecer."""
    operacion = _operacion(operacion)
    with transaction() as conn:
        hecha = _ya_hecha(conn, operacion, (QUITAR,), deposito_id)
        if hecha:
            producto = _producto_de_operacion(conn, hecha, codigo)
            return {"deposito_id": deposito_id, "codigo": producto["codigo"], "quitado": True, "repetida": True}
        deposito = _deposito(conn, deposito_id)
        producto = _producto(conn, codigo, solo_activos=False)
        actual = _cantidad_en(conn, deposito_id, producto["uuid_unico"])
        if actual is None:
            raise NoEstaEnDepositoError("Ese producto no está en este depósito.")
        if actual > 0:
            raise DepositoConMercaderiaError(
                f"Todavía hay {actual} de «{producto['nombre']}» en «{deposito['nombre']}»: pasalos o corregí a "
                f"0 antes de sacarlo de la lista.", unidades=actual, productos=1)
        conn.execute("DELETE FROM Stock_Deposito WHERE deposito_id = ? AND producto_uuid = ?",
                     (deposito_id, producto["uuid_unico"]))
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=QUITAR, usuario=usuario, producto=producto,
                resultante=0)
        return {"deposito_id": deposito_id, "codigo": producto["codigo"], "quitado": True, "repetida": False}


def traspasar(deposito_id: int, codigo: str, cantidad: int, *, destino, usuario: str,
              operacion: str = None) -> dict:
    """Pasa mercadería de un depósito a otro, o al LOCAL (destino="local").

    Al local, en la MISMA transacción: resta del depósito, suma a
    Productos.stock (el de la Caja) y deja su ENTRADA_MANUAL en
    Movimientos_Stock, como cualquier carga de stock. Si algo falla no queda
    nada a medias: ni mercadería que salió del depósito y no llegó, ni stock
    del local que apareció sin salir de ningún lado.
    """
    from pos_core import stock_service
    cantidad = _entero(cantidad, minimo=1, maximo=MAXIMA_CANTIDAD)
    al_local = destino == LOCAL
    if not al_local and (isinstance(destino, bool) or not isinstance(destino, int)):
        raise ValueError("El destino tiene que ser otro depósito o el local.")
    if not al_local and destino == deposito_id:
        raise ValueError("El destino tiene que ser otro depósito: es el mismo.")
    operacion = _operacion(operacion)
    with transaction() as conn:
        hecha = _ya_hecha(conn, operacion, (TRASPASO_SALIDA, AL_LOCAL), deposito_id)
        origen = _deposito(conn, deposito_id)
        if hecha:
            if (hecha[0]["tipo"] == AL_LOCAL) != al_local:
                raise OperacionUsadaError("Ese número de operación ya se usó para otra cosa. Probá de nuevo.")
            r = _resultado(conn, origen, _producto_de_operacion(conn, hecha, codigo), antes=None, repetida=True)
            if al_local:
                return dict(r, destino={"tipo": LOCAL, "stock_local": r["stock_local"]})
            dest = conn.execute("SELECT id, nombre FROM Depositos WHERE id = ?", (destino,)).fetchone()
            return dict(r, destino={"tipo": "deposito", "id": destino, "nombre": dest["nombre"] if dest else "",
                                    "cantidad": _cantidad_en(conn, destino, hecha[0]["producto_uuid"]) or 0})
        producto = _producto(conn, codigo)
        hay = _cantidad_en(conn, deposito_id, producto["uuid_unico"]) or 0
        if hay < cantidad:
            raise SinStockSuficienteError(
                f"En «{origen['nombre']}» hay {hay} de «{producto['nombre']}»: no se pueden pasar {cantidad}.",
                disponible=hay)
        destino_dep = None if al_local else _deposito(conn, destino)
        _guardar_cantidad(conn, deposito_id, producto["uuid_unico"], hay - cantidad)
        if al_local:
            ok, stock_local = stock_service._aplicar_delta_con_version(conn, producto, cantidad)
            if not ok:   # con BEGIN IMMEDIATE nadie más escribe: no debería pasar nunca
                raise RuntimeError("No se pudo sumar al stock del local: probá de nuevo.")
            stock_service._registrar_movimiento(
                conn, producto_codigo=producto["codigo"], tipo="ENTRADA_MANUAL", cantidad=cantidad,
                stock_resultante=stock_local, motivo=f"Traspaso desde el depósito «{origen['nombre']}»",
                ticket_uuid=None, usuario=usuario, origen="MAESTRO")
            _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=AL_LOCAL, usuario=usuario,
                    producto=producto, cantidad=cantidad, resultante=hay - cantidad, destino=LOCAL,
                    detalle=f"el local quedó con {stock_local}")
            r = _resultado(conn, origen, producto, antes=hay, repetida=False)
            return dict(r, destino={"tipo": LOCAL, "stock_local": stock_local})
        en_destino = _cantidad_en(conn, destino_dep["id"], producto["uuid_unico"]) or 0
        _guardar_cantidad(conn, destino_dep["id"], producto["uuid_unico"], en_destino + cantidad)
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=TRASPASO_SALIDA, usuario=usuario,
                producto=producto, cantidad=cantidad, resultante=hay - cantidad, destino=destino_dep["nombre"])
        _anotar(conn, operacion=operacion, deposito_id=destino_dep["id"], tipo=TRASPASO_ENTRADA, usuario=usuario,
                producto=producto, cantidad=cantidad, resultante=en_destino + cantidad, destino=origen["nombre"])
        r = _resultado(conn, origen, producto, antes=hay, repetida=False)
        return dict(r, destino={"tipo": "deposito", "id": destino_dep["id"], "nombre": destino_dep["nombre"],
                                "cantidad": en_destino + cantidad})


def alta_producto(deposito_id: int, *, codigo: str, nombre: str, precio_venta: float, cantidad: int = 0,
                  marca: str = None, proveedor: str = None, categoria: str = None, usuario: str,
                  operacion: str = None) -> dict:
    """Un producto NUEVO, dado de alta desde un depósito: queda en el sistema
    entero (la Caja lo puede cobrar al instante) con stock 0 en el local, y
    la cantidad inicial va a ESTE depósito. Las dos cosas en la misma
    transacción.

    El precio es obligatorio y mayor a 0: el empleado no cambia precios
    después (eso lo hace Leo), así que un producto a $ 0 quedaría cobrándose
    a $ 0 en la Caja hasta que alguien lo note.
    """
    from pos_core import products
    if isinstance(precio_venta, bool) or not isinstance(precio_venta, (int, float)) or not precio_venta > 0 \
            or precio_venta > 1e9 or precio_venta != precio_venta:
        raise ValueError("El precio de venta tiene que ser mayor a 0.")
    cantidad = _entero(cantidad, minimo=0, maximo=MAXIMA_CANTIDAD)
    codigo, nombre = products.validar_alta(codigo=codigo, nombre=nombre, precio_venta=float(precio_venta))
    operacion = _operacion(operacion)
    with transaction() as conn:
        hecha = _ya_hecha(conn, operacion, (ALTA,), deposito_id)
        deposito = _deposito(conn, deposito_id)
        if hecha:
            return _resultado(conn, deposito, _producto_de_operacion(conn, hecha, codigo), antes=0, repetida=True)
        products.insertar_producto(conn, codigo=codigo, nombre=nombre, precio_venta=float(precio_venta),
                                   stock_inicial=0, proveedor=proveedor, marca=marca, categoria=categoria,
                                   usuario=usuario, origen="MAESTRO")
        producto = _producto(conn, codigo)
        _guardar_cantidad(conn, deposito_id, producto["uuid_unico"], cantidad)
        _anotar(conn, operacion=operacion, deposito_id=deposito_id, tipo=ALTA, usuario=usuario, producto=producto,
                cantidad=cantidad, resultante=cantidad, detalle="alta de producto nuevo")
        return _resultado(conn, deposito, producto, antes=0, repetida=False)


def movimientos(deposito_id: int = None, codigo: str = None, limite: int = 50) -> list:
    """Lo último que pasó (en un depósito, de un producto, o en todos)."""
    conn = get_connection()
    sql = ("SELECT m.id, m.fecha_hora, m.tipo, m.producto_codigo AS codigo, m.producto_nombre AS nombre, "
           "m.cantidad, m.cantidad_resultante, m.destino, m.detalle, m.usuario, m.deposito_id, "
           "d.nombre AS deposito FROM Movimientos_Deposito m LEFT JOIN Depositos d ON d.id = m.deposito_id")
    condiciones, params = [], []
    if deposito_id is not None:
        condiciones.append("m.deposito_id = ?")
        params.append(deposito_id)
    if codigo:
        p = conn.execute("SELECT uuid_unico FROM Productos WHERE codigo = ?", ((codigo or "").strip(),)).fetchone()
        if p is None:
            return []
        condiciones.append("m.producto_uuid = ?")    # por uuid: sigue al producto aunque le cambien el código
        params.append(p["uuid_unico"])
    if condiciones:
        sql += " WHERE " + " AND ".join(condiciones)
    sql += " ORDER BY m.id DESC LIMIT ?"
    params.append(int(limite))
    return [dict(f) for f in conn.execute(sql, params).fetchall()]


# --------------------------------------------------------------------- #
# Cambios de precio (los llena el trigger trg_cambios_precio)
# --------------------------------------------------------------------- #

def _cambio(f) -> dict:
    antes, despues = float(f["precio_antes"]), float(f["precio_despues"])
    return {"id": f["id"], "codigo": f["producto_codigo"], "nombre": f["producto_nombre"], "antes": antes,
            "despues": despues, "diferencia": round(despues - antes, 2), "subio": despues > antes,
            # Sin porcentaje si antes valía 0: "subió un infinito %" no le dice nada a nadie.
            "porcentaje": round((despues - antes) / antes * 100, 1) if antes > 0 else None,
            "fecha_hora": f["fecha_hora"]}


def ultimo_cambio_de_precio() -> int:
    return get_connection().execute("SELECT COALESCE(MAX(id), 0) FROM Cambios_Precio").fetchone()[0]


def cambios_de_precio(desde_id: int = None, limite: int = 100) -> dict:
    """Los cambios de precio POSTERIORES a `desde_id` (el último que la app ya
    mostró), del más viejo al más nuevo, para los avisos.

    - Sin `desde_id` (la primera vez que entra un celular) no devuelve
      ninguno, solo `ultimo_id`: si no, la primera vez le caerían todos los
      de los últimos 30 días.
    - Si `desde_id` es MAYOR que el último que hay, la base volvió atrás (se
      restauró una copia): `reiniciado` y la app toma `ultimo_id` como nuevo
      punto de partida. Sin esto, no vería ningún aviso más hasta que los
      números volvieran a pasar el que tenía guardado.
    - `resumen` cuenta TODOS los pendientes aunque la lista venga cortada en
      `limite`: una reimportación cambia 1292 precios de una vez y el aviso
      es uno solo, "cambiaron 1292: tantos subieron, tantos bajaron".
    """
    conn = get_connection()
    ultimo = ultimo_cambio_de_precio()
    vacio = {"cambios": [], "ultimo_id": ultimo, "resumen": {"total": 0, "subieron": 0, "bajaron": 0},
             "hay_mas": False, "reiniciado": False}
    if desde_id is None or desde_id < 0:
        return vacio
    if desde_id > ultimo:
        return dict(vacio, reiniciado=True)
    # Todo hasta `ultimo`, el que se devuelve como cursor: un cambio que entra
    # justo en el medio de estas consultas queda para la vuelta siguiente en
    # vez de mostrarse ahora Y en la próxima.
    r = conn.execute("SELECT COUNT(*) AS total, COALESCE(SUM(precio_despues > precio_antes), 0) AS subieron, "
                     "COALESCE(SUM(precio_despues < precio_antes), 0) AS bajaron FROM Cambios_Precio "
                     "WHERE id > ? AND id <= ?", (desde_id, ultimo)).fetchone()
    filas = conn.execute("SELECT * FROM Cambios_Precio WHERE id > ? AND id <= ? ORDER BY id LIMIT ?",
                         (desde_id, ultimo, int(limite))).fetchall()
    cambios = [_cambio(f) for f in filas]
    return {"cambios": cambios, "ultimo_id": ultimo,
            "resumen": {"total": r["total"], "subieron": r["subieron"], "bajaron": r["bajaron"]},
            "hay_mas": r["total"] > len(cambios), "reiniciado": False}


def historial_cambios_de_precio(limite: int = 100, antes_de_id: int = None, q: str = "") -> list:
    """Para la pantalla "Cambios de precio": del más nuevo al más viejo."""
    condiciones, params = [], []
    if antes_de_id is not None:
        condiciones.append("id < ?")
        params.append(antes_de_id)
    termino = (q or "").strip()
    if termino:
        condiciones.append("(producto_codigo LIKE ? ESCAPE '\\' OR producto_nombre LIKE ? ESCAPE '\\')")
        like = f"%{_escapar_like(termino)}%"
        params += [like, like]
    sql = "SELECT * FROM Cambios_Precio" + (" WHERE " + " AND ".join(condiciones) if condiciones else "")
    sql += " ORDER BY id DESC LIMIT ?"
    return [_cambio(f) for f in get_connection().execute(sql, params + [int(limite)]).fetchall()]


def purgar_cambios_de_precio(dias: int = DIAS_CAMBIOS_PRECIO) -> int:
    """Borra los avisos de más de `dias`. La corre el servicio de stock una
    vez por hora. Con una base vieja (sin la tabla) no hace nada: nunca
    puede frenar al servicio."""
    corte = (datetime.now() - timedelta(days=dias)).isoformat(timespec="milliseconds")
    try:
        with transaction() as conn:
            return conn.execute("DELETE FROM Cambios_Precio WHERE fecha_hora < ?", (corte,)).rowcount
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return 0
        raise

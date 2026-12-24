"""Costos de los productos (costo sin IVA, IVA, ganancia) y alta de productos.

Mismo modelo que el sistema viejo del local (MAS_STO.DBF: COS_SIV, IVA_STO,
COS_STO, POR_STO, PRE_STO):

    costo con IVA   = costo sin IVA × (1 + IVA / 100)      -> Productos.precio_compra
    precio sugerido = costo con IVA × (1 + ganancia / 100)

`precio_compra` sigue siendo el costo final (con IVA): contra él se calcula
el margen en la app y es lo que actualiza una factura PDF
(`stock_service.sumar_stock_por_factura_pdf` desglosa el costo sin IVA con
el IVA del producto).

El precio sugerido redondea a la centena superior, la misma regla que la
edición masiva (`bulk_edit.redondear_a_centena_superior`), salvo que se pida
sin redondeo. Recalcular NUNCA deja un precio en 0: si un producto no tiene
costo cargado, su precio de venta no se toca y se avisa.

Toda escritura va en `db.transaction()`; en la edición por filtro, cada
producto en su propia transacción (como la edición masiva de precios).
El stock solo se toca al dar de alta, y el movimiento lo registra
`stock_service.registrar_stock_inicial` dentro de la misma transacción.
"""

import math
import uuid
from datetime import datetime

from pos_core import panel_dueno, stock_service
from pos_core.bulk_edit import PRECIO_MAX, redondear_a_centena_superior
from pos_core.db import get_connection, transaction
from pos_core.stock_service import ProductoNoEncontradoError

IVA_DEFAULT = 21.0
ALICUOTAS_IVA = (21.0, 10.5, 27.0, 0.0)   # las de Argentina, para elegir rápido
IVA_MAX = 100.0
GANANCIA_MAX = 1000.0
COSTO_PORCENTAJE_MIN, COSTO_PORCENTAJE_MAX = -100.0, 1000.0
STOCK_INICIAL_MAX = 1_000_000
MAX_CODIGO = 50
MAX_NOMBRE = 120
MAX_TEXTO = 60   # marca, proveedor, categoría

_COLUMNAS = "codigo, nombre, costo_sin_iva, iva, ganancia, precio_compra, precio_venta"


class ProductoExistenteError(ValueError):
    """El código que se quiere dar de alta ya está en la base."""


# --------------------------------------------------------------------- #
# Cuentas
# --------------------------------------------------------------------- #

def _numero(valor, nombre: str, minimo: float, maximo: float) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{nombre} tiene que ser un número")
    valor = float(valor)
    if not math.isfinite(valor):
        raise ValueError(f"{nombre} tiene que ser un número finito")
    if valor < minimo or valor > maximo:
        raise ValueError(f"{nombre} tiene que estar entre {_fmt(minimo)} y {_fmt(maximo)}")
    return valor


def _fmt(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".") if n == int(n) else f"{n}".replace(".", ",")


def costo_con_iva(costo_sin_iva: float, iva: float) -> float:
    """Costo final del producto (lo que queda en `precio_compra`), a centavos."""
    return round(costo_sin_iva * (1 + iva / 100.0), 2)


def precio_sugerido(costo_sin_iva: float, iva: float, ganancia: float, *, redondear: bool = True) -> float:
    """Precio de venta que sale del costo: costo con IVA + ganancia.
    Ej.: costo sin IVA 236, IVA 21 %, ganancia 40 % -> 285,56 × 1,40 = 399,78
    -> 400 (centena superior) o 399,78 sin redondear."""
    precio = round(costo_con_iva(costo_sin_iva, iva) * (1 + ganancia / 100.0), 2)
    if precio > PRECIO_MAX:
        raise ValueError("El precio que da el costo es demasiado alto")
    return redondear_a_centena_superior(precio) if redondear else precio


def _calcular(actual: dict, *, costo_sin_iva=None, costo_porcentaje=None, iva=None, ganancia=None,
              precio_venta=None, recalcular_precio=True, redondear=True) -> dict:
    """Valores nuevos de un producto a partir de los actuales. Lo que viene
    en None se conserva. `costo_porcentaje` ajusta el costo sin IVA (+/-%)."""
    costo = actual["costo_sin_iva"] if costo_sin_iva is None else costo_sin_iva
    if costo_porcentaje is not None:
        costo = round(costo * (1 + costo_porcentaje / 100.0), 2)
    if costo > PRECIO_MAX:
        raise ValueError("El costo queda demasiado alto")
    iva_nuevo = actual["iva"] if iva is None else iva
    ganancia_nueva = actual["ganancia"] if ganancia is None else ganancia

    aviso = None
    if precio_venta is not None:
        precio = precio_venta
    elif recalcular_precio and costo > 0:
        precio = precio_sugerido(costo, iva_nuevo, ganancia_nueva, redondear=redondear)
    else:
        precio = actual["precio_venta"]
        if recalcular_precio:
            aviso = "Sin costo cargado: el precio de venta no se tocó"
    return {
        "costo_sin_iva": costo, "iva": iva_nuevo, "ganancia": ganancia_nueva,
        "precio_compra": costo_con_iva(costo, iva_nuevo), "precio_venta": precio, "aviso": aviso,
    }


def _resultado(actual, nuevo: dict) -> dict:
    """Antes -> después de un producto (lo que muestran la vista previa y la app)."""
    r = {
        "codigo": actual["codigo"], "ok": True, "nombre": actual["nombre"],
        "costo_sin_iva_anterior": actual["costo_sin_iva"], "costo_sin_iva_nuevo": nuevo["costo_sin_iva"],
        "iva_anterior": actual["iva"], "iva_nuevo": nuevo["iva"],
        "ganancia_anterior": actual["ganancia"], "ganancia_nueva": nuevo["ganancia"],
        "costo_con_iva_nuevo": nuevo["precio_compra"],
        "precio_anterior": actual["precio_venta"], "precio_nuevo": nuevo["precio_venta"],
    }
    if nuevo["aviso"]:
        r["aviso"] = nuevo["aviso"]
    return r


def _validar_costos(costo_sin_iva, iva, ganancia, precio_venta):
    return (
        None if costo_sin_iva is None else _numero(costo_sin_iva, "El costo sin IVA", 0, PRECIO_MAX),
        None if iva is None else _numero(iva, "El IVA", 0, IVA_MAX),
        None if ganancia is None else _numero(ganancia, "La ganancia", 0, GANANCIA_MAX),
        None if precio_venta is None else _numero(precio_venta, "El precio de venta", 0, PRECIO_MAX),
    )


def _texto(valor, nombre: str, maximo: int, *, obligatorio: bool):
    texto = ("" if valor is None else str(valor)).strip()
    if not texto:
        if obligatorio:
            raise ValueError(f"Falta {nombre.lower()}")
        return None
    if len(texto) > maximo:
        raise ValueError(f"{nombre} es demasiado largo (máximo {maximo} caracteres)")
    return texto


def _ahora() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def _sincronizado(origen: str) -> int:
    # Igual que ventas y movimientos: en el Maestro ya está "al día"; en un
    # USB queda pendiente de exportar (sync_export toma sincronizado = 0).
    return 1 if origen == "MAESTRO" else 0


# --------------------------------------------------------------------- #
# Alta de producto
# --------------------------------------------------------------------- #

def crear_producto(*, codigo: str, nombre: str, costo_sin_iva: float = 0.0, iva: float = IVA_DEFAULT,
                   ganancia: float = 0.0, precio_venta: float = None, redondear: bool = True,
                   stock_inicial: int = 0, marca: str = None, proveedor: str = None, categoria: str = None,
                   usuario: str, origen: str = "MAESTRO") -> dict:
    """Da de alta un producto con sus costos. Sin `precio_venta`, el precio
    es el sugerido por costo + IVA + ganancia; con él, queda el que se
    indicó (el dueño lo puede retocar). El stock inicial queda registrado
    como ENTRADA_MANUAL en la misma transacción. Devuelve el producto como
    lo lista el panel del dueño."""
    codigo = _texto(codigo, "El código", MAX_CODIGO, obligatorio=True)
    nombre = _texto(nombre, "El nombre", MAX_NOMBRE, obligatorio=True)
    marca = _texto(marca, "La marca", MAX_TEXTO, obligatorio=False)
    proveedor = _texto(proveedor, "El proveedor", MAX_TEXTO, obligatorio=False)
    categoria = _texto(categoria, "La categoría", MAX_TEXTO, obligatorio=False)
    costo_sin_iva, iva, ganancia, precio_venta = _validar_costos(costo_sin_iva, iva, ganancia, precio_venta)
    if isinstance(stock_inicial, bool) or not isinstance(stock_inicial, int) \
            or not 0 <= stock_inicial <= STOCK_INICIAL_MAX:
        raise ValueError(f"El stock inicial tiene que ser un entero entre 0 y {_fmt(STOCK_INICIAL_MAX)}")
    if precio_venta is None:
        precio_venta = precio_sugerido(costo_sin_iva, iva, ganancia, redondear=redondear)

    ahora = _ahora()
    with transaction() as conn:
        existente = conn.execute("SELECT nombre, activo FROM Productos WHERE codigo = ?", (codigo,)).fetchone()
        if existente is not None:
            estado = "" if existente["activo"] else " (dado de baja)"
            raise ProductoExistenteError(
                f"Ya existe un producto con el código {codigo}: {existente['nombre']}{estado}")
        conn.execute(
            """INSERT INTO Productos
               (uuid_unico, codigo, nombre, precio_venta, precio_compra, costo_sin_iva, iva, ganancia,
                stock, marca, proveedor, categoria, creado_en, actualizado_en, origen, sincronizado)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), codigo, nombre, precio_venta, costo_con_iva(costo_sin_iva, iva),
             costo_sin_iva, iva, ganancia, stock_inicial, marca, proveedor, categoria, ahora, ahora,
             origen, _sincronizado(origen)),
        )
        if stock_inicial > 0:
            stock_service.registrar_stock_inicial(conn, codigo, stock_inicial, usuario=usuario, origen=origen)
    return panel_dueno.obtener_producto(codigo)


# --------------------------------------------------------------------- #
# Edición de costos: un producto
# --------------------------------------------------------------------- #

def _leer(conn, codigo: str):
    return conn.execute(f"SELECT {_COLUMNAS} FROM Productos WHERE codigo = ? AND activo = 1",
                        (codigo,)).fetchone()


def _escribir(conn, codigo: str, nuevo: dict, ahora: str, origen: str) -> None:
    conn.execute(
        """UPDATE Productos SET costo_sin_iva = ?, iva = ?, ganancia = ?, precio_compra = ?,
               precio_venta = ?, actualizado_en = ?, version = version + 1,
               sincronizado = CASE WHEN ? = 1 THEN sincronizado ELSE 0 END
           WHERE codigo = ?""",
        (nuevo["costo_sin_iva"], nuevo["iva"], nuevo["ganancia"], nuevo["precio_compra"],
         nuevo["precio_venta"], ahora, _sincronizado(origen), codigo),
    )


def actualizar_costos(codigo: str, *, costo_sin_iva: float = None, iva: float = None, ganancia: float = None,
                      precio_venta: float = None, recalcular_precio: bool = True, redondear: bool = True,
                      origen: str = "MAESTRO") -> dict:
    """Cambia costo sin IVA, IVA y/o ganancia de un producto (lo que venga
    en None se conserva). El precio de venta: el indicado si viene
    `precio_venta`; si no, el sugerido si `recalcular_precio` (y hay costo
    cargado); si no, el de antes. Devuelve el antes -> después."""
    costo_sin_iva, iva, ganancia, precio_venta = _validar_costos(costo_sin_iva, iva, ganancia, precio_venta)
    if costo_sin_iva is None and iva is None and ganancia is None and precio_venta is None:
        raise ValueError("No hay nada para cambiar")
    with transaction() as conn:
        actual = _leer(conn, codigo)
        if actual is None:
            raise ProductoNoEncontradoError(f"Producto con código '{codigo}' no existe o está inactivo")
        nuevo = _calcular(actual, costo_sin_iva=costo_sin_iva, iva=iva, ganancia=ganancia,
                          precio_venta=precio_venta, recalcular_precio=recalcular_precio, redondear=redondear)
        _escribir(conn, codigo, nuevo, _ahora(), origen)
    return _resultado(actual, nuevo)


# --------------------------------------------------------------------- #
# Edición de costos: todos los productos de un filtro
# --------------------------------------------------------------------- #

def _validar_masivo(costo_porcentaje, iva, ganancia):
    if costo_porcentaje is None and iva is None and ganancia is None:
        raise ValueError("Indicá qué cambiar: costo (%), IVA o ganancia")
    return (
        None if costo_porcentaje is None else _numero(
            costo_porcentaje, "El ajuste del costo", COSTO_PORCENTAJE_MIN, COSTO_PORCENTAJE_MAX),
        None if iva is None else _numero(iva, "El IVA", 0, IVA_MAX),
        None if ganancia is None else _numero(ganancia, "La ganancia", 0, GANANCIA_MAX),
    )


def previsualizar_costos_masivo(codigos: list, *, costo_porcentaje: float = None, iva: float = None,
                                ganancia: float = None, recalcular_precio: bool = True,
                                redondear: bool = True) -> list:
    """Misma cuenta que `aplicar_costos_masivo` pero sin escribir nada: el
    antes -> después de cada producto, para revisar y confirmar. Si algún
    producto da un valor inválido, ValueError (y no se aplica nada)."""
    costo_porcentaje, iva, ganancia = _validar_masivo(costo_porcentaje, iva, ganancia)
    conn = get_connection()
    resultados = []
    for codigo in codigos:
        actual = _leer(conn, codigo)
        if actual is None:
            resultados.append({"codigo": codigo, "ok": False, "error": "no encontrado"})
            continue
        try:
            nuevo = _calcular(actual, costo_porcentaje=costo_porcentaje, iva=iva, ganancia=ganancia,
                              recalcular_precio=recalcular_precio, redondear=redondear)
        except ValueError as e:
            raise ValueError(f"'{actual['nombre']}' ({codigo}): {e}") from e
        resultados.append(_resultado(actual, nuevo))
    return resultados


def aplicar_costos_masivo(codigos: list, *, costo_porcentaje: float = None, iva: float = None,
                          ganancia: float = None, recalcular_precio: bool = True, redondear: bool = True,
                          origen: str = "MAESTRO") -> list:
    """Aplica el mismo cambio de costos a todos los productos del filtro,
    cada uno en su propia transacción (como la edición masiva de precios).
    Antes de escribir se valida todo con la vista previa: si un producto da
    inválido, no se toca ninguno."""
    previsualizar_costos_masivo(codigos, costo_porcentaje=costo_porcentaje, iva=iva, ganancia=ganancia,
                                recalcular_precio=recalcular_precio, redondear=redondear)
    resultados = []
    ahora = _ahora()
    for codigo in codigos:
        with transaction() as conn:
            actual = _leer(conn, codigo)
            if actual is None:
                resultados.append({"codigo": codigo, "ok": False, "error": "no encontrado"})
                continue
            try:
                nuevo = _calcular(actual, costo_porcentaje=costo_porcentaje, iva=iva, ganancia=ganancia,
                                  recalcular_precio=recalcular_precio, redondear=redondear)
            except ValueError as e:
                # solo si otro lo cambió entre la validación y este producto
                resultados.append({"codigo": codigo, "ok": False, "error": str(e)})
                continue
            _escribir(conn, codigo, nuevo, ahora, origen)
            resultados.append(_resultado(actual, nuevo))
    return resultados


def margen_sobre(precio_venta: float, costo_final: float):
    """% de ganancia real del precio sobre el costo con IVA (None sin costo)."""
    return (precio_venta / costo_final - 1) * 100 if costo_final > 0 else None


def resumen_costos(productos: list) -> dict:
    """Totales de costos de un filtro (lo mismo que muestra la app):
    cuántos tienen costo cargado, margen promedio y el stock valuado a costo
    y a precio de venta (solo stock positivo)."""
    con_costo = [p for p in productos if p.get("costo_sin_iva", 0) > 0 or p.get("precio_compra", 0) > 0]
    margenes = [m for m in (margen_sobre(p["precio_venta"], p["precio_compra"]) for p in con_costo) if m is not None]
    return {
        "productos": len(productos),
        "con_costo": len(con_costo),
        "margen_promedio": round(sum(margenes) / len(margenes), 1) if margenes else None,
        "stock_a_costo": round(sum(p["stock"] * p["precio_compra"] for p in con_costo if p.get("stock", 0) > 0), 2),
        "stock_a_precio": round(sum(p["stock"] * p["precio_venta"] for p in productos if p.get("stock", 0) > 0), 2),
    }

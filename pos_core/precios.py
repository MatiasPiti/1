"""Actualización de precios de un producto, uno por uno.

Reemplaza el ida y vuelta con planillas de Excel: el dueño escanea (o
escribe) un producto, ve en pantalla lo que tiene cargado hoy, cambia lo
que haga falta y guarda. Los campos de costo son OPCIONALES — si solo
sabe a cuánto lo quiere vender, alcanza con poner el precio final.

Sobre los cálculos: hay cuatro números encadenados,

    Costo S/IVA  --(+IVA)-->  Precio Costo  --(+% Ganancia)-->  Precio Venta Final

y de cualquier par se puede deducir el resto. Lo que decide qué se
recalcula es **qué campo tocó el dueño** (ver `recalcular`), porque es lo
único que no obliga a adivinar su intención:

  - cambia el % de ganancia  -> se recalcula el precio final
  - cambia el precio final   -> se recalcula el % de ganancia
  - cambia un costo          -> se mantiene el % y se recalcula el final
    (el caso de todos los días: subió el proveedor, quiero mantener el
    margen y saber a cuánto lo tengo que vender)
"""

import math
from datetime import datetime

from pos_core.db import get_connection, transaction

# IVA general de Argentina. Vive acá y no en el código de pantalla para
# que el día que haya que tocarlo sea un solo lugar.
IVA_POR_DEFECTO = 21.0

# Los cuatro valores guardados que tiene que haber visto quien guarda desde
# el celular (ver actualizar_precios(esperado=...)).
CAMPOS_ESPERADO = ("costo_sin_iva", "precio_compra", "margen_ganancia", "precio_venta")


class PrecioCambiadoError(ValueError):
    """Alguno de los 4 valores guardados no es el que vio quien está guardando.

    Lleva el PRIMER campo que difiere, con lo que vio (antes) y lo que hay
    (ahora), para poder decir en castellano qué cambió.
    """

    def __init__(self, campo: str, antes: float, ahora: float):
        self.campo, self.antes, self.ahora = campo, antes, ahora
        super().__init__(f"{campo} cambió mientras tanto: era {antes}, ahora es {ahora}")


def valores_para_pantalla(producto: dict) -> dict:
    """Los cuatro números de la cadena, como los muestra la pantalla de
    precios, a partir de una fila de obtener_para_precios().

    Un 0 guardado es "nunca se cargó" (la misma convención del Panel), así
    que sale como None. No es cosmético: recalcular() con ceros inventa un
    costo y un margen de 0 a partir del precio final; con None deja los
    costos vacíos.
    """
    def _o_none(valor):
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            return None
        return numero if numero != 0 else None

    return {
        "costo_sin_iva": _o_none(producto.get("costo_sin_iva")),
        "precio_costo": _o_none(producto.get("precio_compra")),
        "margen": _o_none(producto.get("margen_ganancia")),
        "precio_final": _o_none(producto.get("precio_venta")),
    }


def _num(valor):
    """Convierte a float lo que venga de un campo de texto.

    Devuelve None si está vacío o no es un número — 'vacío' y 'cero' son
    cosas distintas acá: un costo vacío significa "no lo sé, deducilo",
    y un costo en 0 significa "me lo regalaron".
    """
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
        return numero if math.isfinite(numero) else None
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if not texto:
        return None

    # Números escritos a mano, a la argentina: "1.500,50" y "1.500" son
    # mil quinientos, no uno con medio. Confundirlos acá haría que la
    # Caja cobre $1,50 un producto de $1.500, así que el criterio es
    # explícito y está cubierto por tests:
    #   - punto Y coma  -> manda el que esté más a la derecha
    #   - solo coma     -> es el decimal
    #   - solo punto con EXACTAMENTE 3 dígitos detrás -> separador de miles
    #   - solo punto en cualquier otro caso -> es el decimal ("0.50")
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    elif "." in texto:
        entero, _, decimales = texto.rpartition(".")
        if len(decimales) == 3 and decimales.isdigit() and entero:
            texto = texto.replace(".", "")

    try:
        numero = float(texto)
    except ValueError:
        return None
    # float() acepta "inf", "nan" y "1e999" (infinito): como precio no son
    # números. Un precio infinito quedaba GUARDADO y la Caja lo mostraba así.
    return numero if math.isfinite(numero) else None


def leer_numero(texto):
    """Lo que escribió el dueño en un campo de plata, con el criterio de _num:
    "1.500" es mil quinientos y "1.500,50" lleva centavos. None si está vacío
    o no es un número. Lo usan el alta, el ajuste por monto fijo y las ofertas
    del Panel: con float(), "1.500" quedaba en 1,5 y la Caja cobraba $ 1,50."""
    return _num(texto)


def _redondear(valor):
    return None if valor is None else round(valor + 0.0, 2)


def recalcular(*, costo_sin_iva=None, precio_costo=None, margen=None, precio_final=None,
               cambio: str = None, iva: float = IVA_POR_DEFECTO) -> dict:
    """Completa los campos que faltan a partir de los que hay.

    `cambio` es el nombre del campo que acaba de tocar el dueño
    ("costo_sin_iva", "precio_costo", "margen" o "precio_final"); si no
    se pasa, solo se rellenan los huecos sin pisar nada.

    Nunca lanza: ante cualquier combinación imposible (dividir por cero,
    márgenes de -100%) devuelve lo que sí pudo calcular. Esta pantalla no
    puede trabarse por un número raro.
    """
    costo_sin_iva = _num(costo_sin_iva)
    precio_costo = _num(precio_costo)
    margen = _num(margen)
    precio_final = _num(precio_final)
    factor_iva = 1 + (iva / 100.0)

    # --- 1) Los dos costos son el mismo número con y sin IVA ---
    if cambio == "costo_sin_iva" and costo_sin_iva is not None:
        precio_costo = costo_sin_iva * factor_iva
    elif cambio == "precio_costo" and precio_costo is not None:
        costo_sin_iva = precio_costo / factor_iva
    elif costo_sin_iva is not None and precio_costo is None:
        precio_costo = costo_sin_iva * factor_iva
    elif precio_costo is not None and costo_sin_iva is None:
        costo_sin_iva = precio_costo / factor_iva

    # --- 2) Ganancia y precio final ---
    tiene_costo = precio_costo is not None and precio_costo > 0

    if cambio == "precio_final" and precio_final is not None:
        # El dueño fijó a cuánto lo vende: la ganancia pasa a ser
        # consecuencia de esa decisión.
        if tiene_costo:
            margen = (precio_final / precio_costo - 1) * 100
        elif margen is not None and margen > -100:
            precio_costo = precio_final / (1 + margen / 100.0)
            costo_sin_iva = precio_costo / factor_iva

    elif cambio in ("margen", "costo_sin_iva", "precio_costo"):
        # Cambió el margen o el costo: el precio final es la consecuencia.
        if tiene_costo and margen is not None and margen > -100:
            precio_final = precio_costo * (1 + margen / 100.0)

    else:
        # Sin campo disparador: solo se rellenan huecos.
        if precio_final is None and tiene_costo and margen is not None and margen > -100:
            precio_final = precio_costo * (1 + margen / 100.0)
        elif margen is None and precio_final is not None and tiene_costo:
            margen = (precio_final / precio_costo - 1) * 100
        elif precio_costo is None and precio_final is not None and margen is not None and margen > -100:
            precio_costo = precio_final / (1 + margen / 100.0)
            costo_sin_iva = precio_costo / factor_iva

    return {
        "costo_sin_iva": _redondear(costo_sin_iva),
        "precio_costo": _redondear(precio_costo),
        "margen": _redondear(margen),
        "precio_final": _redondear(precio_final),
    }


def iva_implicito(costo_sin_iva, precio_costo):
    """El % de IVA que hay entre el costo sin IVA y el precio de costo de un
    producto, o None si falta alguno de los dos.

    El IVA no se guarda aparte: es la relación entre esos dos números (casi
    siempre 21 %, algunos 10,5 %). Se redondea a un decimal porque los dos
    costos se guardan con centavos y la cuenta exacta da 20,99 o 21,01; y se
    descarta lo que no puede ser un IVA (negativo, más de 100 %): datos viejos
    cargados a mano, que no tienen que mover ninguna cuenta.
    """
    costo = _num(costo_sin_iva)
    con_iva = _num(precio_costo)
    if not costo or not con_iva or costo <= 0 or con_iva <= 0:
        return None
    iva = round((con_iva / costo - 1) * 100, 1)
    if iva < 0 or iva > 100:
        return None
    if abs(iva - IVA_POR_DEFECTO) <= 0.1:
        return IVA_POR_DEFECTO
    return iva


def resumen_costos(productos: list) -> dict:
    """Totales de costos de los productos de un filtro, para el apartado de
    costos de la pestaña Filtros: cuántos tienen costo cargado, la ganancia
    REAL promedio (venta / costo, no el % guardado, que puede ser el que
    eligió Leo con la venta redondeada arriba) y cuántos se venden por debajo
    del costo. Recibe las filas como las devuelve filters.aplicar_filtro."""
    con_costo = [p for p in productos if (_num(p.get("precio_compra")) or 0) > 0]
    ganancias = [(_num(p.get("precio_venta")) / _num(p.get("precio_compra")) - 1) * 100
                 for p in con_costo if (_num(p.get("precio_venta")) or 0) > 0]
    return {
        "productos": len(productos),
        "con_costo": len(con_costo),
        "ganancia_promedio": round(sum(ganancias) / len(ganancias), 1) if ganancias else None,
        "bajo_costo": sum(1 for g in ganancias if g < 0),
    }


def sincronizar_margen(conn, codigo: str) -> None:
    """Deja el % de ganancia en el real (venta / costo) de un producto.

    Para los caminos que cambian SOLO la venta o SOLO el costo sin que nadie
    haya elegido un %: una factura que trae el costo nuevo, la carga de un
    Excel, la reimportación sin columnas de costo, la conciliación de un
    pendrive. Sin esto el % quedaba diciendo el de antes: la hoja de Precios
    mostraba una ganancia que no era, y el ajuste masivo "sobre el costo"
    partía de ese número. Sin costo cargado no hay ganancia que calcular y
    no se toca nada. Va adentro de la transacción de quien llama."""
    conn.execute(
        "UPDATE Productos SET margen_ganancia = ROUND((precio_venta / precio_compra - 1) * 100, 2) "
        "WHERE codigo = ? AND precio_compra > 0 AND precio_venta > 0", (codigo,))


def buscar_para_precios(termino: str) -> dict:
    """Busca UN producto para editarle los precios.

    Devuelve {"producto": {...}|None, "candidatos": [...]}:
      - Si el término es el código exacto de un producto (lo que pasa al
        escanear), viene resuelto en "producto" y listo.
      - Si no, "candidatos" trae las coincidencias por nombre o código
        parcial para que el dueño elija de una lista.
    """
    termino = (termino or "").strip()
    if not termino:
        return {"producto": None, "candidatos": []}

    conn = get_connection()
    columnas = ("codigo, nombre, categoria, subrubro, costo_sin_iva, precio_compra, "
                "margen_ganancia, precio_venta, stock, actualizado_en")

    exacto = conn.execute(
        f"SELECT {columnas} FROM Productos WHERE activo = 1 AND codigo = ?", (termino,)
    ).fetchone()
    if exacto:
        return {"producto": dict(exacto), "candidatos": []}

    like = f"%{termino}%"
    filas = conn.execute(
        f"SELECT {columnas} FROM Productos WHERE activo = 1 "
        f"AND (codigo LIKE ? OR nombre LIKE ?) ORDER BY nombre LIMIT 50", (like, like)
    ).fetchall()
    candidatos = [dict(f) for f in filas]

    # Una sola coincidencia es tan buena como el código exacto: se
    # resuelve sola en vez de obligar a elegir de una lista de uno.
    if len(candidatos) == 1:
        return {"producto": candidatos[0], "candidatos": []}
    return {"producto": None, "candidatos": candidatos}


def obtener_para_precios(codigo: str) -> dict:
    """El producto tal cual está guardado hoy, para llenar la pantalla."""
    conn = get_connection()
    fila = conn.execute(
        "SELECT codigo, nombre, categoria, subrubro, costo_sin_iva, precio_compra, "
        "margen_ganancia, precio_venta, stock, actualizado_en "
        "FROM Productos WHERE activo = 1 AND codigo = ?", ((codigo or "").strip(),)
    ).fetchone()
    if not fila:
        raise ValueError(f"No existe un producto activo con código '{codigo}'.")
    return dict(fila)


def actualizar_precios(*, codigo: str, nombre: str = None, categoria: str = None,
                        subrubro: str = None, costo_sin_iva=None, precio_costo=None,
                        margen=None, precio_final=None, usuario: str = "dueño",
                        origen: str = "MAESTRO", esperado: dict = None) -> dict:
    """Guarda los cambios de UN producto y devuelve cómo quedó.

    El precio final es lo único obligatorio: es el número con el que
    cobra la Caja. El resto (costos, margen, rubro, subrubro) se guarda
    si vino, y si no queda como estaba.

    `esperado` (opcional, lo manda la app del celular) son los 4 valores
    crudos que vio quien guarda (CAMPOS_ESPERADO, tal como los devolvió
    obtener_para_precios). Si alguno ya no es el guardado, lanza
    PrecioCambiadoError SIN escribir nada. Se comparan los cuatro y no solo
    el precio final: una factura aplicada mientras la hoja estaba abierta
    cambia el costo, y guardar encima dejaba un margen que no era el real.
    Se compara DENTRO de la transacción, así nadie escribe en el medio. Con
    None (el Panel y la API remota no lo mandan) no cambia nada.
    """
    codigo = (codigo or "").strip()
    if not codigo:
        raise ValueError("Hace falta el código del producto.")
    if esperado is not None:
        faltan = [c for c in CAMPOS_ESPERADO if c not in esperado]
        if faltan:
            raise ValueError(f"Falta el valor esperado de: {', '.join(faltan)}")

    precio_final = _num(precio_final)
    if precio_final is None:
        raise ValueError("El precio de venta final es obligatorio.")
    # Un 0 tipeado (o un campo que quedó en 0) dejaba la Caja cobrando $ 0.
    # El celular ya lo rechazaba; el Panel y el Dueño Remoto no.
    if precio_final <= 0:
        raise ValueError("El precio de venta tiene que ser mayor a $ 0: es lo que cobra la Caja.")

    nombre = (nombre or "").strip()
    ahora = datetime.now().isoformat(timespec="milliseconds")

    with transaction() as conn:
        actual = conn.execute(
            "SELECT nombre, categoria, subrubro, costo_sin_iva, precio_compra, margen_ganancia, "
            "precio_venta FROM Productos WHERE codigo = ? AND activo = 1", (codigo,)
        ).fetchone()
        if not actual:
            raise ValueError(f"No existe un producto activo con código '{codigo}'.")
        if esperado is not None:
            # Se avisa primero lo que más le importa al dueño: el precio que
            # cobra la Caja y el costo (una factura mueve el costo, el costo
            # sin IVA y el %; el cartel tiene que hablar del costo).
            for campo in ("precio_venta", "precio_compra", "costo_sin_iva", "margen_ganancia"):
                ahora_ = float(actual[campo] or 0)
                visto = float(esperado[campo] or 0)
                if abs(ahora_ - visto) > 0.005:
                    # La excepción sale de la transacción: ROLLBACK, nada escrito.
                    raise PrecioCambiadoError(campo, antes=visto, ahora=ahora_)

        # Lo que no vino se deja como estaba: esta pantalla nunca tiene
        # que borrar un dato por omisión.
        nuevo_nombre = nombre or actual["nombre"]
        nueva_categoria = categoria.strip() if isinstance(categoria, str) and categoria.strip() else actual["categoria"]
        nuevo_subrubro = subrubro.strip() if isinstance(subrubro, str) and subrubro.strip() else actual["subrubro"]
        nuevo_costo_sin_iva = _num(costo_sin_iva)
        nuevo_precio_costo = _num(precio_costo)
        nuevo_margen = _num(margen)

        conn.execute(
            """UPDATE Productos
               SET nombre = ?, categoria = ?, subrubro = ?, costo_sin_iva = ?,
                   precio_compra = ?, margen_ganancia = ?, precio_venta = ?,
                   actualizado_en = ?, version = version + 1
               WHERE codigo = ?""",
            (nuevo_nombre, nueva_categoria, nuevo_subrubro,
             nuevo_costo_sin_iva if nuevo_costo_sin_iva is not None else actual["costo_sin_iva"],
             nuevo_precio_costo if nuevo_precio_costo is not None else actual["precio_compra"],
             nuevo_margen if nuevo_margen is not None else actual["margen_ganancia"],
             precio_final, ahora, codigo),
        )

    return obtener_para_precios(codigo)


def listar_rubros() -> list:
    """Rubros ya usados, para ofrecerlos en un desplegable y que el dueño
    no tenga que escribir 'ALMACEN' distinto cada vez."""
    conn = get_connection()
    filas = conn.execute(
        "SELECT DISTINCT categoria FROM Productos "
        "WHERE activo = 1 AND categoria IS NOT NULL AND TRIM(categoria) <> '' "
        "ORDER BY categoria"
    ).fetchall()
    return [f["categoria"] for f in filas]


def listar_subrubros(categoria: str = None) -> list:
    """Subrubros ya usados; si se pasa un rubro, solo los de ese rubro."""
    conn = get_connection()
    if categoria:
        filas = conn.execute(
            "SELECT DISTINCT subrubro FROM Productos "
            "WHERE activo = 1 AND subrubro IS NOT NULL AND TRIM(subrubro) <> '' "
            "AND categoria = ? ORDER BY subrubro", (categoria,)
        ).fetchall()
    else:
        filas = conn.execute(
            "SELECT DISTINCT subrubro FROM Productos "
            "WHERE activo = 1 AND subrubro IS NOT NULL AND TRIM(subrubro) <> '' "
            "ORDER BY subrubro"
        ).fetchall()
    return [f["subrubro"] for f in filas]

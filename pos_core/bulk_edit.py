"""Edición masiva de precios (Bulk Edit).

Las reglas, cada una con su prueba (tests/test_ajuste_masivo.py y
tests/test_ajuste_costo_ganancia.py):

- Un AUMENTO redondea hacia arriba a la centena (regla del negocio):
  2500 + 3 % = 2575 -> 2600, y lo que ya cae justo en la centena no se toca:
  3000 + 10 % = 3300 (daba 3400 por la "pelusa" binaria; ver _redondear_venta).
- Una REBAJA también redondea hacia arriba, pero NUNCA queda por encima del
  precio que tenía. Los precios del sistema viejo no son redondos ($ 4650) y
  el techo a la centena daba vuelta la rebaja: -1 % a $ 4650 = 4603,50 -> $ 4700.
  Pasaba con 16 de cada 100 precios al -1 % y con 3 de cada 100 al -5 %. Si el
  redondeo se come la rebaja, el precio queda como estaba y el resultado lo
  dice (sin_cambio).
- Ningún ajuste deja un precio en $ 0 (la Caja lo cobraría): ese producto no
  se toca. Un ajuste de 0 no hace nada y se rechaza; bajar el 100 % también.
- El % de ganancia guardado nunca queda mintiendo (ver _calcular_fila): es lo
  que Leo ve en la hoja de Precios y con lo que decide.
"""

import math
from datetime import datetime

from pos_core.db import get_connection, transaction

# Qué se mueve en un ajuste masivo. Lo elige el dueño cada vez (ver
# aplicar_ajuste_masivo): desde que la lista del sistema viejo trae el costo
# y la ganancia de cada producto, subir "el precio" puede querer decir dos
# cosas distintas, y adivinar cuál deja la mitad de los números mal.
SOBRE_COSTO = "costo"         # subió el proveedor: sube el costo, la ganancia queda igual
SOBRE_GANANCIA = "ganancia"   # el costo queda igual: sube la venta y con ella la ganancia


def redondear_a_centena_superior(valor: float) -> int:
    """math.ceil a la centena: redondea siempre hacia arriba, incluso si
    ya es un múltiplo exacto de 100 no lo modifica (ceil(2600/100)=26)."""
    return int(math.ceil(valor / 100.0) * 100)


def _sube(porcentaje, monto_fijo) -> bool:
    valor = porcentaje if porcentaje is not None else monto_fijo
    return valor is not None and valor > 0


def validar_ajuste(porcentaje: float = None, monto_fijo: float = None) -> None:
    """Lanza ValueError si el ajuste no se puede aplicar, ANTES de tocar el
    primer producto (así un error sale con cero precios modificados).

    Un 0 no cambia nada: aceptarlo decía "N productos actualizados" sin que
    cambiara uno solo. Bajar el 100 % o más deja todo en $ 0."""
    if porcentaje is not None and monto_fijo is not None:
        raise ValueError("Especificá porcentaje o monto_fijo, no ambos")
    if porcentaje is None and monto_fijo is None:
        raise ValueError("Especificá porcentaje o monto_fijo")
    valor = porcentaje if porcentaje is not None else monto_fijo
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValueError("El ajuste tiene que ser un número")
    if valor == 0:
        raise ValueError("Un ajuste de 0 no cambia ningún precio.")
    if porcentaje is not None and porcentaje <= -100:
        raise ValueError("Bajar el 100 % o más deja los precios en $ 0.")


def _redondear_venta(valor: float, actual: float, *, sube: bool, redondear: bool):
    """El precio de venta nuevo con la regla del negocio, sin dar vuelta
    nunca la dirección del ajuste. Devuelve 0 si queda en $ 0 o menos (quien
    aplica no lo guarda; la vista previa del celular lo muestra como "queda
    en cero")."""
    # A centavos ANTES del techo. Las cuentas con decimales binarios dejan
    # "pelusa": 3000 * 1.10 no da 3300 sino 3300.0000000000005, y el techo a
    # la centena lo llevaba a 3400 — cien pesos de más en un producto que ya
    # caía justo en la centena. Ningún precio tiene fracciones de centavo, así
    # que redondear a centavos saca la pelusa sin cambiar nada de verdad.
    valor = round(valor, 2)
    if valor <= 0:
        return 0
    if redondear:
        valor = redondear_a_centena_superior(valor)
    # Un aumento nunca baja el precio y una rebaja nunca lo sube. Con la
    # rebaja es el techo a la centena el que la daba vuelta ($ 4650 -1 % ->
    # $ 4700); con el aumento sobre el costo, un precio que ya estaba
    # redondeado para arriba.
    return max(valor, actual) if sube else min(valor, actual)


def calcular_nuevo_precio(precio_actual: float, *, porcentaje: float = None,
                           monto_fijo: float = None, redondear: bool = True):
    """Aplica UNO de los dos ajustes (porcentaje o monto fijo) al precio de
    venta. El porcentaje puede ser negativo (una promoción). El redondeo a la
    centena es el default pedido por el negocio, pero queda parametrizado por
    si el dueño pide un ajuste sin redondear. Es la cuenta de la vista previa
    del celular y la de aplicar: tienen que dar lo mismo."""
    if porcentaje is not None and monto_fijo is not None:
        raise ValueError("Especificá porcentaje o monto_fijo, no ambos")
    if porcentaje is None and monto_fijo is None:
        raise ValueError("Especificá porcentaje o monto_fijo")
    actual = float(precio_actual or 0)
    if porcentaje is not None:
        nuevo = actual * (1 + porcentaje / 100.0)
    else:
        nuevo = actual + monto_fijo
    return _redondear_venta(nuevo, actual, sube=_sube(porcentaje, monto_fijo), redondear=redondear)


def _explica_la_venta(venta: float, costo: float, margen: float) -> bool:
    """¿El precio de venta sale del costo y del % guardados, salvo redondeo?

    Es lo que separa "el % que Leo puso" de "un % que quedó atrasado". Vale
    cualquier redondeo que use alguno de los caminos que escriben precios:
    la hoja de Precios guarda la cuenta exacta, el sistema viejo la deja sin
    centavos (para arriba o para abajo) y el ajuste masivo la sube a la
    centena. Fuera de eso, el precio se cambió por otro lado (la app del
    celular antes del 1/12/2026, una edición en el sistema viejo) y el %
    guardado ya no es de dónde sale el precio."""
    if costo <= 0 or margen <= -100:
        return False
    exacto = costo * (1 + margen / 100.0)
    # El % se guarda con dos decimales (43,69 y no 43,6851): en un producto
    # caro eso solo ya mueve la cuenta varios pesos ($ 5 con un costo de
    # $ 100.000). Sin esta holgura, un producto coherente parecía tener el %
    # atrasado y al elegir "costo" el % se le cambiaba (43,69 -> 43,73): lo
    # mismo que reportó Leo, en los productos caros.
    holgura = costo * 0.0001          # 0,01 punto de %
    return (exacto - holgura - 1.005 <= venta
            <= redondear_a_centena_superior(round(exacto + holgura, 2)) + 0.005)


def _calcular_fila(row, *, sobre, porcentaje, monto_fijo, redondear) -> dict:
    """Los cuatro números nuevos de un producto y lo que hay que avisar.

    - SOBRE_COSTO: el ajuste va al precio de costo (y al costo sin IVA, en la
      misma proporción), y el % de ganancia que Leo ve queda IGUAL: la venta
      sale del costo nuevo por ese %, como en la hoja de Precios al cambiar el
      costo, con el redondeo de siempre. (Antes se guardaba la ganancia
      "real" después de redondear la venta y su 21 % pasaba a 21,91 %; lo
      reportó Leo el 1/12/2026.) Si el % guardado NO explica el precio (ver
      _explica_la_venta), usarlo podría bajar el precio: la venta sube en la
      proporción del costo y el % se corrige al real (margen_corregido).
      Sin costo cargado no hay costo que subir: se ajusta la venta (nota).
    - SOBRE_GANANCIA: el costo no se toca, se ajusta la venta y el % pasa a
      ser el real.
    - None (la app del celular): lo mismo que GANANCIA. Antes no se tocaba el
      %, y quedaba diciendo 21 % con la venta ya subida.
    """
    venta = float(row["precio_venta"] or 0)
    costo = float(row["precio_compra"] or 0)
    sin_iva = float(row["costo_sin_iva"] or 0)
    margen = float(row["margen_ganancia"] or 0)
    sube = _sube(porcentaje, monto_fijo)
    costo_nuevo, sin_iva_nuevo, margen_nuevo = costo, sin_iva, margen
    nota, margen_corregido, margen_queda = None, False, False

    if sobre == SOBRE_COSTO and costo > 0:
        if porcentaje is not None:
            costo_nuevo = costo * (1 + porcentaje / 100.0)
        else:
            costo_nuevo = costo + monto_fijo
        costo_nuevo = round(costo_nuevo, 2)
        if costo_nuevo <= 0:
            raise ValueError("el costo quedaría en $ 0 o menos: no se tocó")
        factor = costo_nuevo / costo
        sin_iva_nuevo = round(sin_iva * factor, 2) if sin_iva > 0 else sin_iva
        if _explica_la_venta(venta, costo, margen):
            venta_nueva = _redondear_venta(costo_nuevo * (1 + margen / 100.0), venta,
                                           sube=sube, redondear=redondear)
            margen_queda = True
        else:
            venta_nueva = _redondear_venta(venta * factor, venta, sube=sube, redondear=redondear)
            margen_corregido = True
    else:
        if sobre == SOBRE_COSTO:
            nota = "sin precio de costo cargado: se ajustó el precio de venta"
        venta_nueva = calcular_nuevo_precio(venta, porcentaje=porcentaje, monto_fijo=monto_fijo,
                                            redondear=redondear)

    # Un producto CON precio no puede quedar en $ 0. Uno que ya estaba en $ 0
    # (una bolsa que no se cobra) queda igual y no frena el ajuste.
    if venta_nueva <= 0 and venta > 0:
        raise ValueError("el precio de venta quedaría en $ 0: no se tocó")
    sin_cambio = abs(venta_nueva - venta) < 0.005 and abs(costo_nuevo - costo) < 0.005
    # Si no cambia nada no se escribe nada (aplicar_ajuste_masivo), así que
    # tampoco el %: el resultado tiene que decir lo que quedó guardado.
    if costo_nuevo > 0 and not margen_queda and not sin_cambio:
        margen_nuevo = round((venta_nueva / costo_nuevo - 1) * 100.0, 2)

    # Cuánto se pidió y cuánto subió de verdad la venta: el techo a la
    # centena convierte +10 % en +100 % en un producto de $ 50.
    if porcentaje is not None:
        pedido = porcentaje / 100.0
    else:
        base = costo if (sobre == SOBRE_COSTO and costo > 0) else venta
        pedido = monto_fijo / base if base > 0 else 0.0
    efectivo = venta_nueva / venta - 1 if venta > 0 else 0.0
    return {
        "costo_sin_iva": sin_iva_nuevo,
        "precio_compra": costo_nuevo,
        "margen_ganancia": margen_nuevo,
        "precio_venta": venta_nueva,
        "margen_anterior": margen,
        "nota": nota,
        "sin_cambio": sin_cambio,
        "bajo_costo": costo_nuevo > 0 and venta_nueva < costo_nuevo - 0.005,
        "sube_de_mas": pedido > 0 and efectivo > 2 * pedido + 0.005,
        "margen_corregido": margen_corregido and abs(margen_nuevo - margen) >= 0.005,
    }


_COLUMNAS = "codigo, nombre, precio_venta, precio_compra, costo_sin_iva, margen_ganancia"


def _detalle(codigo: str, row, calc: dict) -> dict:
    """Lo que se le cuenta al Panel de cada producto (no al celular: su
    contrato tiene las claves fijas)."""
    detalle = {
        "codigo": codigo, "ok": True,
        "precio_anterior": float(row["precio_venta"] or 0), "precio_nuevo": calc["precio_venta"],
        "costo_anterior": float(row["precio_compra"] or 0), "costo_nuevo": calc["precio_compra"],
        "margen_anterior": calc["margen_anterior"], "margen_nuevo": calc["margen_ganancia"],
        "sin_cambio": calc["sin_cambio"], "bajo_costo": calc["bajo_costo"],
        "sube_de_mas": calc["sube_de_mas"], "margen_corregido": calc["margen_corregido"],
    }
    if calc["nota"]:
        detalle["nota"] = calc["nota"]
    return detalle


def previsualizar_ajuste(codigos: list, *, porcentaje: float = None, monto_fijo: float = None,
                         redondear: bool = True, sobre: str = None) -> list:
    """Lo que haría aplicar_ajuste_masivo, sin escribir nada, con la MISMA
    cuenta (_calcular_fila). El Panel y el Dueño Remoto lo usan para avisar
    ANTES de aplicar lo que el redondeo hace con los precios: productos que
    suben más del doble de lo pedido, rebajas que no cambian nada, precios
    que quedan por debajo del costo o en $ 0."""
    if sobre not in (None, SOBRE_COSTO, SOBRE_GANANCIA):
        raise ValueError(f"sobre tiene que ser '{SOBRE_COSTO}' o '{SOBRE_GANANCIA}'")
    validar_ajuste(porcentaje, monto_fijo)
    conn = get_connection()
    filas = {}
    lista = list(codigos)
    for inicio in range(0, len(lista), 500):
        lote = lista[inicio:inicio + 500]
        marcas = ",".join("?" * len(lote))
        for r in conn.execute(f"SELECT {_COLUMNAS} FROM Productos WHERE activo = 1 "
                              f"AND codigo IN ({marcas})", lote):
            filas[r["codigo"]] = r
    resultado = []
    for codigo in lista:
        row = filas.get(codigo)
        if row is None:
            resultado.append({"codigo": codigo, "ok": False, "error": "no encontrado"})
            continue
        try:
            calc = _calcular_fila(row, sobre=sobre, porcentaje=porcentaje, monto_fijo=monto_fijo,
                                  redondear=redondear)
        except ValueError as e:
            resultado.append({"codigo": codigo, "nombre": row["nombre"], "ok": False, "error": str(e)})
            continue
        detalle = _detalle(codigo, row, calc)
        detalle["nombre"] = row["nombre"]
        resultado.append(detalle)
    return resultado


def aplicar_ajuste_masivo(codigos: list, *, porcentaje: float = None, monto_fijo: float = None,
                           redondear: bool = True, usuario: str, origen: str = "MAESTRO",
                           esperados: dict = None, sobre: str = None,
                           costos_esperados: dict = None) -> list:
    """Aplica el ajuste a una lista de códigos de producto (resultado de
    un filtro guardado o de una selección manual en la grilla). Cada
    producto se actualiza en su propia transacción para no bloquear toda
    la tabla mientras se procesan cientos de artículos.

    `esperados` es {codigo: precio de venta que estaba viendo el dueño} (la
    grilla del Panel, la vista previa del celular). Un producto cuyo precio
    ya no es ese NO se toca y sale con ok=False. Es lo que vuelve seguro
    "aplicar de nuevo" después de un corte: si el primer intento llegó, ese
    producto ya cambió y el segundo no le suma el aumento otra vez.

    `costos_esperados` es lo mismo con el precio de costo, y hace falta con
    SOBRE_COSTO: ahí la venta puede quedar igual (el redondeo de la vez
    anterior ya la cubría) mientras el costo sí sube, y sin mirar el costo
    repetir le sumaba el aumento al costo dos veces.

    `sobre` dice qué se ajusta: SOBRE_COSTO o SOBRE_GANANCIA (lo elige el
    dueño en el Panel y en el Dueño Remoto; ver _calcular_fila). None es la
    app del celular: se ajusta la venta. Su respuesta tiene las claves de
    siempre; el Panel recibe además el detalle (_detalle).
    """
    if sobre not in (None, SOBRE_COSTO, SOBRE_GANANCIA):
        raise ValueError(f"sobre tiene que ser '{SOBRE_COSTO}' o '{SOBRE_GANANCIA}'")
    validar_ajuste(porcentaje, monto_fijo)

    resultados = []
    now = datetime.now().isoformat(timespec="milliseconds")
    for codigo in codigos:
        # Cada producto en su propia transacción Y con su propio manejo de
        # error: uno que falle (fue borrado en el medio, quedó bloqueado)
        # no debe abortar el resto del lote ni dejar a la UI sin saber qué
        # se llegó a aplicar.
        try:
            with transaction() as conn:
                row = conn.execute(
                    f"SELECT {_COLUMNAS} FROM Productos WHERE codigo = ? AND activo = 1", (codigo,)
                ).fetchone()
                if row is None:
                    resultados.append({"codigo": codigo, "ok": False, "error": "no encontrado"})
                    continue
                precio_anterior = row["precio_venta"]
                if esperados is not None:
                    if codigo not in esperados:
                        resultados.append({"codigo": codigo, "ok": False, "error": "sin precio esperado"})
                        continue
                    visto = float(esperados[codigo] or 0)
                    if abs(float(precio_anterior or 0) - visto) > 0.005:
                        resultados.append({
                            "codigo": codigo, "ok": False,
                            "error": f"el precio cambió mientras tanto (era {visto}, ahora es "
                                     f"{float(precio_anterior or 0)}): no se tocó"})
                        continue
                if costos_esperados and codigo in costos_esperados and costos_esperados[codigo] is not None:
                    visto = float(costos_esperados[codigo] or 0)
                    ahora = float(row["precio_compra"] or 0)
                    if abs(ahora - visto) > 0.005:
                        resultados.append({
                            "codigo": codigo, "ok": False,
                            "error": f"el costo cambió mientras tanto (era {visto}, ahora es {ahora}): "
                                     f"no se tocó"})
                        continue
                calc = _calcular_fila(row, sobre=sobre, porcentaje=porcentaje, monto_fijo=monto_fijo,
                                      redondear=redondear)
                # Si no cambia nada (una rebaja que el redondeo se comió) no
                # se escribe nada: ni la fecha ni la versión.
                if not calc["sin_cambio"]:
                    conn.execute(
                        "UPDATE Productos SET precio_venta = ?, precio_compra = ?, costo_sin_iva = ?, "
                        "margen_ganancia = ?, actualizado_en = ?, version = version + 1 "
                        "WHERE codigo = ?",
                        (calc["precio_venta"], calc["precio_compra"], calc["costo_sin_iva"],
                         calc["margen_ganancia"], now, codigo),
                    )
            if sobre is None:
                resultados.append({"codigo": codigo, "ok": True, "precio_anterior": precio_anterior,
                                   "precio_nuevo": calc["precio_venta"]})
            else:
                resultados.append(_detalle(codigo, row, calc))
        except Exception as e:
            resultados.append({"codigo": codigo, "ok": False, "error": str(e)})
    return resultados


# ---------------------------------------------------------------------- #
# Misma ganancia para todo un filtro (pedido de Leo, 24/12/2026: ver y
# editar los costos y la ganancia desde la pestaña Filtros).
#
# A diferencia del ajuste de arriba, no es "sumale X": es "que todos ganen
# X %". Por eso repetirlo da lo mismo (no hace falta el freno de
# `esperados`: si el primer intento llegó, el segundo deja los mismos
# números), y por eso no sirve sin costo: sin costo no hay de dónde sacar
# la ganancia, y el producto no se toca.
# ---------------------------------------------------------------------- #
def validar_ganancia(margen) -> float:
    """El % de ganancia a fijar, o ValueError con el texto para mostrar."""
    if isinstance(margen, bool) or not isinstance(margen, (int, float)) or not math.isfinite(margen):
        raise ValueError("La ganancia tiene que ser un número.")
    if margen <= -100:
        raise ValueError("Una ganancia de -100 % o menos deja los precios en $ 0.")
    return float(margen)


def _calcular_ganancia_fija(row, margen: float, redondear: bool) -> dict:
    """Los números de un producto con la ganancia `margen`.

    La venta sale de costo x ganancia, con el redondeo de siempre de la
    edición masiva (a la centena, sin dar vuelta la dirección: si la
    ganancia baja, la venta nunca sube). El % que queda guardado es el que
    eligió Leo aunque el redondeo deje la venta unos pesos arriba: es la
    misma regla que el ajuste "sobre el costo" (ver _calcular_fila), y lo
    que Leo ve después en la hoja de Precios."""
    venta = float(row["precio_venta"] or 0)
    costo = float(row["precio_compra"] or 0)
    margen_anterior = float(row["margen_ganancia"] or 0)
    if costo <= 0:
        raise ValueError("no tiene precio de costo cargado: no se tocó")
    exacto = costo * (1 + margen / 100.0)
    sube = exacto > venta + 0.005
    venta_nueva = _redondear_venta(exacto, venta, sube=sube, redondear=redondear)
    if venta_nueva <= 0:
        raise ValueError("el precio de venta quedaría en $ 0: no se tocó")
    sin_cambio = abs(venta_nueva - venta) < 0.005 and abs(margen - margen_anterior) < 0.005
    pedido = exacto / venta - 1 if venta > 0 else 0.0
    efectivo = venta_nueva / venta - 1 if venta > 0 else 0.0
    return {
        "costo_sin_iva": float(row["costo_sin_iva"] or 0),
        "precio_compra": costo,
        "margen_ganancia": round(margen, 2),
        "precio_venta": venta_nueva,
        "margen_anterior": margen_anterior,
        "nota": None,
        "sin_cambio": sin_cambio,
        "bajo_costo": venta_nueva < costo - 0.005,
        "sube_de_mas": pedido > 0 and efectivo > 2 * pedido + 0.005,
        "margen_corregido": False,
    }


def _filas_por_codigo(conn, codigos: list) -> dict:
    filas = {}
    lista = list(codigos)
    for inicio in range(0, len(lista), 500):
        lote = lista[inicio:inicio + 500]
        marcas = ",".join("?" * len(lote))
        for r in conn.execute(f"SELECT {_COLUMNAS} FROM Productos WHERE activo = 1 "
                              f"AND codigo IN ({marcas})", lote):
            filas[r["codigo"]] = r
    return filas


def previsualizar_ganancia(codigos: list, *, margen: float, redondear: bool = True) -> list:
    """Lo que haría fijar_ganancia, sin escribir nada y con la MISMA cuenta.
    El Panel lo muestra antes de preguntar si se aplica."""
    margen = validar_ganancia(margen)
    filas = _filas_por_codigo(get_connection(), codigos)
    resultado = []
    for codigo in codigos:
        row = filas.get(codigo)
        if row is None:
            resultado.append({"codigo": codigo, "ok": False, "error": "no encontrado"})
            continue
        try:
            calc = _calcular_ganancia_fija(row, margen, redondear)
        except ValueError as e:
            resultado.append({"codigo": codigo, "nombre": row["nombre"], "ok": False, "error": str(e)})
            continue
        detalle = _detalle(codigo, row, calc)
        detalle["nombre"] = row["nombre"]
        resultado.append(detalle)
    return resultado


def fijar_ganancia(codigos: list, *, margen: float, usuario: str, origen: str = "MAESTRO",
                   redondear: bool = True) -> list:
    """Deja a todos esos productos con la ganancia `margen` %.

    Cada producto en su propia transacción, como aplicar_ajuste_masivo: uno
    que falle no frena al resto ni deja sin saber qué se aplicó. Los que no
    tienen costo salen con ok=False y su motivo. `usuario` va por la misma
    firma que el resto de las funciones que escriben precios."""
    margen = validar_ganancia(margen)
    resultados = []
    now = datetime.now().isoformat(timespec="milliseconds")
    for codigo in codigos:
        try:
            with transaction() as conn:
                row = conn.execute(
                    f"SELECT {_COLUMNAS} FROM Productos WHERE codigo = ? AND activo = 1", (codigo,)
                ).fetchone()
                if row is None:
                    resultados.append({"codigo": codigo, "ok": False, "error": "no encontrado"})
                    continue
                calc = _calcular_ganancia_fija(row, margen, redondear)
                if not calc["sin_cambio"]:
                    conn.execute(
                        "UPDATE Productos SET precio_venta = ?, margen_ganancia = ?, actualizado_en = ?, "
                        "version = version + 1 WHERE codigo = ?",
                        (calc["precio_venta"], calc["margen_ganancia"], now, codigo),
                    )
            resultados.append(_detalle(codigo, row, calc))
        except Exception as e:
            resultados.append({"codigo": codigo, "ok": False, "error": str(e)})
    return resultados

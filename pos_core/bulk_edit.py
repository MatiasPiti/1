"""Edición masiva de precios (Bulk Edit).

Regla estricta del negocio: un aumento porcentual siempre redondea hacia
ARRIBA a la centena más cercana (techo, no redondeo "al más cercano").
Ejemplo obligatorio: 2500 + 3% = 2575  ->  2600 (no 2500, no 2575).
Y un resultado que ya cae justo en la centena NO se toca: 3000 + 10% = 3300
(ver calcular_nuevo_precio: daba 3400 por un error de redondeo binario).
"""

import math
from datetime import datetime

from pos_core.db import transaction

# Qué se mueve en un ajuste masivo. Lo elige el dueño cada vez (ver
# aplicar_ajuste_masivo): desde que la lista del sistema viejo trae el costo
# y la ganancia de cada producto, subir "el precio" puede querer decir dos
# cosas distintas, y adivinar cuál deja la mitad de los números mal.
SOBRE_COSTO = "costo"         # subió el proveedor: sube el costo, la ganancia queda igual
SOBRE_GANANCIA = "ganancia"   # el costo queda igual: sube la venta y con ella la ganancia

# Cuántos puntos puede diferir el % de ganancia guardado de la ganancia de
# verdad (venta / costo) para darlo por bueno al subir el costo. Con la lista
# del sistema viejo la diferencia es de centésimos (el viejo guarda el precio
# sin centavos); más de 2 puntos es un % que quedó atrasado.
TOLERANCIA_MARGEN = 2.0


def redondear_a_centena_superior(valor: float) -> int:
    """math.ceil a la centena: redondea siempre hacia arriba, incluso si
    ya es un múltiplo exacto de 100 no lo modifica (ceil(2600/100)=26)."""
    return int(math.ceil(valor / 100.0) * 100)


def calcular_nuevo_precio(precio_actual: float, *, porcentaje: float = None,
                           monto_fijo: float = None, redondear: bool = True) -> int:
    """Aplica UNO de los dos ajustes (porcentaje o monto fijo). El
    porcentaje puede ser negativo (ej. -5% en una promoción). El
    redondeo a centena superior es el default pedido por el negocio, pero
    queda parametrizado por si el dueño pide un ajuste sin redondear."""
    if porcentaje is not None and monto_fijo is not None:
        raise ValueError("Especificá porcentaje o monto_fijo, no ambos")
    if porcentaje is not None:
        nuevo = precio_actual * (1 + porcentaje / 100.0)
    elif monto_fijo is not None:
        nuevo = precio_actual + monto_fijo
    else:
        raise ValueError("Especificá porcentaje o monto_fijo")

    if nuevo < 0:
        nuevo = 0
    # A centavos ANTES del techo. Las cuentas con decimales binarios dejan
    # "pelusa": 3000 * 1.10 no da 3300 sino 3300.0000000000005, y el techo a
    # la centena lo llevaba a 3400 — cien pesos de más en un producto que ya
    # caía justo en la centena (pasaba también con 6000, 7000, 11000... al
    # 10 %, y con otros al 8 % y al 12 %). Ningún precio tiene fracciones de
    # centavo, así que redondear a centavos saca la pelusa sin cambiar nada
    # que sea de verdad: 2575.00 sigue yendo a 2600 y 3300.00 queda en 3300.
    nuevo = round(nuevo, 2)
    return redondear_a_centena_superior(nuevo) if redondear else nuevo


def _calcular_fila(row, *, sobre, porcentaje, monto_fijo, redondear):
    """Los cuatro números nuevos de un producto: (costo_sin_iva, precio_compra,
    margen_ganancia, precio_venta), y una nota si no se pudo hacer lo pedido.

    - SOBRE_COSTO: el ajuste va al precio de costo (y al costo sin IVA, en la
      misma proporción), y la venta sale del costo nuevo por el % de ganancia
      guardado, que queda IGUAL. Si ese % quedó atrasado (difiere más de
      TOLERANCIA_MARGEN de venta / costo), usarlo bajaría el precio: la venta
      sube en la proporción del costo y el % se corrige. Sin costo cargado no hay costo que subir: se ajusta el precio de
      venta, que es lo que haría un aumento del proveedor con la ganancia fija.
    - SOBRE_GANANCIA: el costo no se toca, sube la venta, y el % de ganancia se
      recalcula para que diga la verdad.
    - None: solo el precio de venta, como fue siempre (lo usa el celular).
    """
    venta = float(row["precio_venta"] or 0)
    costo = float(row["precio_compra"] or 0)
    sin_iva = float(row["costo_sin_iva"] or 0)
    margen = row["margen_ganancia"]
    nota = None

    if sobre == SOBRE_COSTO and costo > 0:
        if porcentaje is not None:
            costo_nuevo = costo * (1 + porcentaje / 100.0)
        else:
            costo_nuevo = costo + monto_fijo
        costo_nuevo = round(costo_nuevo, 2)
        if costo_nuevo <= 0:
            raise ValueError("el costo quedaría en cero o menos: no se tocó")
        factor = costo_nuevo / costo
        sin_iva = round(sin_iva * factor, 2) if sin_iva > 0 else sin_iva
        guardado = float(margen) if margen is not None else None
        real = (venta / costo - 1) * 100.0
        if guardado is not None and guardado > -100 and abs(guardado - real) <= TOLERANCIA_MARGEN:
            # El % guardado es el de verdad (con la lista del sistema viejo
            # difiere de venta/costo solo por los centavos que el viejo saca
            # al precio): ESE es el que el dueño ve y el que tiene que quedar
            # igual. La venta sale del costo nuevo por ese %, como en la hoja
            # de Precios al cambiar el costo, y después el redondeo de siempre.
            # Antes se guardaba la ganancia "real" después de redondear la
            # venta a la centena, y Leo veía su 21 % pasar a 21,91 % (1/12/2026).
            venta_nueva = calcular_nuevo_precio(costo_nuevo * (1 + guardado / 100.0), porcentaje=0,
                                                redondear=redondear)
            costo = costo_nuevo
            return sin_iva, costo, round(guardado, 2), venta_nueva, nota
        # El % guardado quedó atrasado (una edición vieja subió solo la venta):
        # usarlo bajaría el precio. La venta sube en la proporción del costo y
        # el % se corrige a la ganancia de verdad. Con un % la venta sube ese
        # mismo %; con $ fijo, en la proporción en que subió el costo.
        pct_venta = porcentaje if porcentaje is not None else (factor - 1) * 100.0
        venta_nueva = calcular_nuevo_precio(venta, porcentaje=pct_venta, redondear=redondear)
        costo = costo_nuevo
    else:
        if sobre == SOBRE_COSTO:
            nota = "sin precio de costo cargado: se ajustó el precio de venta"
        venta_nueva = calcular_nuevo_precio(venta, porcentaje=porcentaje, monto_fijo=monto_fijo,
                                            redondear=redondear)
    if sobre is not None and costo > 0:
        margen = round((venta_nueva / costo - 1) * 100.0, 2)
    return sin_iva, costo, margen, venta_nueva, nota


def aplicar_ajuste_masivo(codigos: list, *, porcentaje: float = None, monto_fijo: float = None,
                           redondear: bool = True, usuario: str, origen: str = "MAESTRO",
                           esperados: dict = None, sobre: str = None) -> list:
    """Aplica el ajuste a una lista de códigos de producto (resultado de
    un filtro guardado o de una selección manual en la grilla). Cada
    producto se actualiza en su propia transacción para no bloquear toda
    la tabla mientras se procesan cientos de artículos.

    `esperados` (opcional, lo manda la app del celular) es {codigo: precio
    que mostró la vista previa}. Un producto cuyo precio ya no es ese NO se
    toca y sale con ok=False. Es lo que vuelve seguro "aplicar de nuevo"
    después de un corte con datos móviles: si el primer intento llegó, todos
    tienen ya el precio nuevo y el segundo no suma el aumento otra vez. Con
    None (el Panel no lo manda) el comportamiento es el de siempre.

    `sobre` dice qué se ajusta: SOBRE_COSTO o SOBRE_GANANCIA (lo elige el
    dueño en el Panel y en el Dueño Remoto; ver _calcular_fila). None es lo
    de antes: solo el precio de venta (la app del celular no lo manda).
    """
    if sobre not in (None, SOBRE_COSTO, SOBRE_GANANCIA):
        raise ValueError(f"sobre tiene que ser '{SOBRE_COSTO}' o '{SOBRE_GANANCIA}'")
    # El ajuste se valida ANTES de tocar el primer producto: si los
    # parámetros están mal, la excepción tiene que salir con cero precios
    # modificados. Validándolo recién adentro del bucle (como estaba), el
    # error saltaba en el primer producto y abortaba la función entera, pero
    # en una segunda pasada podía dejar parte del lote ya actualizado y
    # parte no, sin devolverle a la UI ningún resumen de lo aplicado.
    calcular_nuevo_precio(1.0, porcentaje=porcentaje, monto_fijo=monto_fijo, redondear=redondear)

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
                    "SELECT precio_venta, precio_compra, costo_sin_iva, margen_ganancia "
                    "FROM Productos WHERE codigo = ? AND activo = 1", (codigo,)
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
                sin_iva, costo, margen, precio_nuevo, nota = _calcular_fila(
                    row, sobre=sobre, porcentaje=porcentaje, monto_fijo=monto_fijo,
                    redondear=redondear)
                if sobre is None:
                    conn.execute(
                        "UPDATE Productos SET precio_venta = ?, actualizado_en = ?, "
                        "version = version + 1 WHERE codigo = ?",
                        (precio_nuevo, now, codigo),
                    )
                else:
                    conn.execute(
                        "UPDATE Productos SET precio_venta = ?, precio_compra = ?, costo_sin_iva = ?, "
                        "margen_ganancia = ?, actualizado_en = ?, version = version + 1 "
                        "WHERE codigo = ?",
                        (precio_nuevo, costo, sin_iva, margen, now, codigo),
                    )
            resultado = {
                "codigo": codigo, "ok": True,
                "precio_anterior": precio_anterior, "precio_nuevo": precio_nuevo,
            }
            if sobre is not None:
                resultado["costo_anterior"] = float(row["precio_compra"] or 0)
                resultado["costo_nuevo"] = costo
                resultado["margen_nuevo"] = margen
            if nota:
                resultado["nota"] = nota
            resultados.append(resultado)
        except Exception as e:
            resultados.append({"codigo": codigo, "ok": False, "error": str(e)})
    return resultados

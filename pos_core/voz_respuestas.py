"""Lo que la voz sabe contestar: una lista CERRADA de datos, con frases fijas.

La IA elige QUÉ dato quiere Leo; el número lo lee esta parte de la base, con las
mismas funciones que usan el Panel, la Caja y el resto de la app. Ningún número
que se escucha lo dijo la IA.

Cada respuesta trae dos cosas:
- `decir`: la frase para la voz (los números en palabras, ver voz_texto).
- `mostrar`: la tarjeta para la pantalla, con el nombre y los números exactos.

Es de SOLO LECTURA: acá no hay ninguna función que escriba.
"""

import sqlite3
from datetime import date, datetime

from pos_core import bulk_edit, depositos, panel_celular, precios, vencimientos
from pos_core import voz_texto as vt

DATOS_PRODUCTO = ("resumen", "precio", "costo", "costo_sin_iva", "iva", "ganancia", "stock", "oferta", "alerta",
                  "vencimiento", "movimientos", "rubro", "codigo")
DATOS_FILTRO = ("resumen", "stock")
DATOS_NEGOCIO = ("ventas", "mas_vendidos", "metodos_de_pago", "alertas", "vencimientos", "ofertas", "quitados",
                 "depositos")
PERIODOS = ("ninguno", "hoy", "ayer", "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo", "7dias",
            "30dias", "historico", "otro")

MAX_RENGLONES = 30
MAX_DICHOS = 4                # cuántos de una lista se dicen; el resto queda en pantalla

QUE_SE = ("Te puedo decir precios, costos, ganancias, IVA, stock, ofertas, alertas y vencimientos de un producto, "
          "los datos de un filtro, y lo que se vendió hoy o en los últimos siete días.")


# --------------------------------------------------------------------- #
# Lo que se muestra
# --------------------------------------------------------------------- #

def pesos(valor) -> str:
    """"$ 4.600", o "$ 2.450,50" si tiene centavos: igual que en la app."""
    valor = round(float(valor or 0), 2)
    texto = f"{abs(valor):,.2f}".replace(",", "#").replace(".", ",").replace("#", ".")
    if texto.endswith(",00"):
        texto = texto[:-3]
    return ("-" if valor < 0 else "") + "$ " + texto


def porciento(valor) -> str:
    return f"{round(float(valor), 2):g}".replace(".", ",") + " %"


def cantidad(n, singular="unidad", plural="unidades") -> str:
    return f"{n:,}".replace(",", ".") + " " + (singular if abs(n) == 1 else plural)


def _fecha_corta(iso: str) -> str:
    f = date.fromisoformat(iso[:10])
    return f.strftime("%d/%m/%Y")


def renglon(etiqueta: str, valor: str, *, detalle: str = None, tono: str = "normal") -> dict:
    """tono: "normal", "fuerte" (lo que preguntó) o "alerta" (algo para mirar)."""
    return {"etiqueta": etiqueta, "valor": valor, "detalle": detalle, "tono": tono}


def tarjeta(titulo: str, renglones: list, *, subtitulo: str = None, nota: str = None) -> dict:
    return {"titulo": titulo, "subtitulo": subtitulo, "renglones": renglones[:MAX_RENGLONES], "nota": nota}


def _frase(*partes) -> str:
    """Junta pedazos en una oración, con mayúscula y punto."""
    texto = " ".join(p for p in partes if p).strip()
    return (texto[:1].upper() + texto[1:]).rstrip(".") + "." if texto else ""


# --------------------------------------------------------------------- #
# Un producto (o varios códigos con el mismo nombre)
# --------------------------------------------------------------------- #

class Grupo:
    """Los productos que se llaman igual. Casi siempre es uno solo; en
    "SAPHIRUS TEXTIL 250ML." son 53 códigos que valen lo mismo. Si no valen
    lo mismo se dice "entre tanto y tanto": elegir uno sería inventar."""

    def __init__(self, nombre: str, productos: list):
        self.nombre, self.productos = nombre, productos
        self.codigos = [p["codigo"] for p in productos]

    def valores(self, campo) -> list:
        leer = campo if callable(campo) else (lambda p: p[campo])
        return sorted({round(float(v), 2) for v in map(leer, self.productos) if v is not None})

    def uno(self, campo):
        """El valor si es el mismo en todos, o None."""
        valores = self.valores(campo)
        return valores[0] if len(valores) == 1 else None

    def dicho(self, campo) -> str:
        valores = self.valores(campo)
        if len(valores) < 2:
            return vt.pesos_en_palabras(valores[0] if valores else 0)
        return (f"entre {vt.pesos_en_palabras(valores[0])} y {vt.pesos_en_palabras(valores[-1])}, según el código")

    def escrito(self, campo) -> str:
        valores = self.valores(campo)
        if len(valores) < 2:
            return pesos(valores[0] if valores else 0)
        return f"{pesos(valores[0])} a {pesos(valores[-1])}"


def _con_costo(g: Grupo) -> bool:
    return bool(g.productos) and all(p["precio_compra"] > 0 for p in g.productos)


def _precio(g: Grupo) -> tuple:
    con_oferta = [p for p in g.productos if p["oferta"]]
    if g.uno("precio_venta") == 0:
        return "no tiene precio cargado", [renglon("Precio", "Sin precio", tono="alerta")]
    if con_oferta and len(con_oferta) == len(g.productos) and g.uno("precio_efectivo") is not None:
        return (f"está en oferta a {g.dicho('precio_efectivo')}. Sin la oferta sale {g.dicho('precio_venta')}",
                [renglon("Precio con la oferta", g.escrito("precio_efectivo")),
                 renglon("Precio sin la oferta", g.escrito("precio_venta"))])
    # Lo que cobra la Caja, que ya tiene en cuenta las ofertas.
    detalle = f"{cantidad(len(con_oferta), 'código', 'códigos')} en oferta" if con_oferta else None
    return f"sale {g.dicho('precio_efectivo')}", [renglon("Precio", g.escrito("precio_efectivo"), detalle=detalle)]


def _costo(g: Grupo) -> tuple:
    if not _con_costo(g):
        return "no tiene costo cargado", [renglon("Costo", "Sin cargar")]
    return f"te cuesta {g.dicho('precio_compra')}", [renglon("Costo", g.escrito("precio_compra"), detalle="con IVA")]


def _costo_sin_iva(g: Grupo) -> tuple:
    if not all(p["costo_sin_iva"] > 0 for p in g.productos):
        return "no tiene cargado el costo sin IVA", [renglon("Costo sin IVA", "Sin cargar")]
    return f"el costo sin IVA es {g.dicho('costo_sin_iva')}", [renglon("Costo sin IVA", g.escrito("costo_sin_iva"))]


def _iva_de(p: dict):
    return precios.iva_implicito(p["costo_sin_iva"], p["precio_compra"])


def _iva(g: Grupo) -> tuple:
    ivas = {_iva_de(p) for p in g.productos}
    if len(ivas) != 1 or None in ivas:
        return ("no puedo saber el IVA, porque no tiene cargados los dos costos",
                [renglon("IVA", "No se puede saber", detalle="faltan los costos")])
    iva, monto = ivas.pop(), lambda p: p["precio_compra"] - p["costo_sin_iva"]
    return (f"lleva {vt.porcentaje_en_palabras(iva)} de IVA: {g.dicho(monto)} por unidad",
            [renglon("IVA", porciento(iva), detalle=f"{g.escrito(monto)} por unidad")])


def _margen_de(p: dict):
    """El % que ve Leo en Precios. Si ese % no explica el precio (quedó
    atrasado), el real: decirle 20 % cuando gana 50 sería mentirle."""
    if p["precio_compra"] <= 0 or p["precio_venta"] <= 0:
        return None
    if bulk_edit._explica_la_venta(p["precio_venta"], p["precio_compra"], p["margen_ganancia"]):
        return p["margen_ganancia"]
    return (p["precio_venta"] / p["precio_compra"] - 1) * 100


def _ganancia(g: Grupo) -> tuple:
    if not _con_costo(g):
        return ("no tiene costo cargado, así que no sé cuánto le ganás",
                [renglon("Ganancia", "No se puede saber", detalle="falta el costo")])
    if any(p["precio_venta"] <= 0 for p in g.productos):
        return "no tiene precio cargado", [renglon("Ganancia", "No se puede saber", detalle="falta el precio")]
    por_unidad = lambda p: p["precio_efectivo"] - p["precio_compra"]        # noqa: E731 - lo que deja HOY
    en_oferta = any(p["oferta"] for p in g.productos)
    montos, margenes = g.valores(por_unidad), g.valores(_margen_de)
    if montos[-1] < 0:
        falta = Grupo(g.nombre, g.productos)
        perdida = lambda p: p["precio_compra"] - p["precio_efectivo"]       # noqa: E731
        return (f"ojo, se vende por debajo del costo: perdés {falta.dicho(perdida)} por unidad",
                [renglon("Ganancia", f"-{g.escrito(perdida)}", detalle="por unidad: se vende bajo el costo", tono="alerta")])
    escrito = porciento(margenes[0]) if len(margenes) == 1 else f"{porciento(margenes[0])} a {porciento(margenes[-1])}"
    fila = renglon("Ganancia", escrito, detalle=f"{g.escrito(por_unidad)} por unidad" + (" con la oferta" if en_oferta else ""),
                   tono="alerta" if montos[0] < 0 else "normal")
    if en_oferta:
        return f"con la oferta le ganás {g.dicho(por_unidad)} por unidad", [fila]
    porcentaje = vt.porcentaje_en_palabras(margenes[0]) if len(margenes) == 1 else (
        f"entre {vt.numero_en_palabras(margenes[0], 1)} y {vt.porcentaje_en_palabras(margenes[-1])}")
    return f"le ganás {porcentaje}: {g.dicho(por_unidad)} por unidad", [fila]


def _en_depositos(g: Grupo) -> list:
    """[(depósito, unidades)] sumando todos los códigos. Vacío si no hay
    depósitos (o la base todavía no los tiene)."""
    juntos = {}
    try:
        for codigo in g.codigos[:200]:
            for d in (depositos.stock_de_producto(codigo) or {}).get("por_deposito", ()):
                if d["cantidad"]:
                    juntos[d["nombre"]] = juntos.get(d["nombre"], 0) + d["cantidad"]
    except sqlite3.OperationalError:
        return []
    return sorted(juntos.items())


def _stock(g: Grupo) -> tuple:
    local = sum(int(p["stock"] or 0) for p in g.productos)
    afuera = _en_depositos(g)
    filas = [renglon("Stock en el local", cantidad(local))] + [renglon(f"En {n}", cantidad(u)) for n, u in afuera]
    texto = f"hay {vt.cantidad_en_palabras(local)} en el local" if local else "el sistema tiene cero en el local"
    if afuera:
        total = sum(u for _, u in afuera)
        texto += f", y {vt.entero_en_palabras(total, 'una')} en {_deposito_dicho(afuera[0][0]) if len(afuera) == 1 else 'los depósitos'}"
    return texto, filas


def _deposito_dicho(nombre: str) -> str:
    """"Norte" se dice "el depósito Norte"; "Galpón de Casado", tal cual."""
    ya_lo_dice = vt.sin_tildes(nombre).split(" ")[0] in ("deposito", "galpon", "local", "el", "la")
    return nombre if ya_lo_dice else f"el depósito {nombre}"


def _oferta(g: Grupo) -> tuple:
    con = [p for p in g.productos if p["oferta"]]
    if not con:
        return "no tiene ninguna oferta", [renglon("Oferta", "No tiene")]
    p, o = con[0], con[0]["oferta"]
    que = {"PORCENTAJE": f"{vt.porcentaje_en_palabras(o['valor'])} de descuento",
           "MONTO_FIJO": f"{vt.pesos_en_palabras(o['valor'])} menos",
           "PRECIO_FIJO": "un precio fijo"}.get(o["tipo_descuento"], "una oferta")
    hasta = date.fromisoformat(o["fecha_fin"][:10])
    todos = "" if len(con) == len(g.productos) else f" en {vt.cantidad_en_palabras(len(con), 'código', 'códigos', False)}"
    return (f"tiene {que}{todos}: queda en {vt.pesos_en_palabras(p['precio_efectivo'])}, hasta el {vt.fecha_en_palabras(hasta)}",
            [renglon("Oferta", pesos(p["precio_efectivo"]),
                     detalle=f"{o['descripcion'] + ' · ' if o['descripcion'] else ''}hasta el {_fecha_corta(o['fecha_fin'])}")])


def _alerta(g: Grupo) -> tuple:
    p = g.productos[0]
    minimo, maximo = p["stock_minimo"], p["stock_maximo"]
    propio = "alerta propia" if p["umbral_propio"] else "alerta general"
    if not minimo and not maximo:
        return "no tiene ninguna alerta de stock", [renglon("Alerta de stock", "No tiene")]
    dichas, escritas = [], []
    if minimo:
        dichas.append(f"cuando quedan {vt.entero_en_palabras(minimo)} o menos")
        escritas.append(f"con {minimo} o menos")
    if maximo:
        dichas.append(f"cuando hay {vt.entero_en_palabras(maximo)} o más")
        escritas.append(f"con {maximo} o más")
    return (f"avisa {' y '.join(dichas)}, por {'una' if p['umbral_propio'] else 'la'} {propio}",
            [renglon("Alerta de stock", " y ".join(escritas).capitalize(), detalle=propio)])


def _cuando_vence(dias: int) -> str:
    if dias < -1:
        return f"venció hace {vt.cantidad_en_palabras(-dias, 'día', 'días', False)}"
    return {-1: "venció ayer", 0: "vence hoy", 1: "vence mañana"}.get(
        dias) or f"vence en {vt.cantidad_en_palabras(dias, 'día', 'días', False)}"


def _fila_vencimiento(v: dict, con_nombre: bool) -> dict:
    lugar = v["deposito"] or "en el local"
    detalle = " · ".join(p for p in (cantidad(v["cantidad"]) if v["cantidad"] else None, lugar,
                                     _fecha_corta(v["fecha"]) if con_nombre else None) if p)
    return renglon(v["nombre"] if con_nombre else f"Vence el {_fecha_corta(v['fecha'])}",
                   vencimientos.texto_faltan(v["dias_restantes"]), detalle=detalle,
                   tono="normal" if v["estado"] == vencimientos.MAS_ADELANTE else "alerta")


def _vencimiento(g: Grupo) -> tuple:
    try:
        anotados = [v for codigo in g.codigos[:100] for v in vencimientos.listar("pendientes", q=codigo)
                    if v["codigo"] in g.codigos]
    except sqlite3.OperationalError:
        anotados = []
    vistos = {v["id"]: v for v in anotados}
    if not vistos:
        return "no tiene ningún vencimiento anotado", [renglon("Vencimientos", "Ninguno anotado")]
    lista = sorted(vistos.values(), key=lambda v: (v["fecha"], v["id"]))
    primero = lista[0]
    fecha = date.fromisoformat(primero["fecha"])
    texto = f"{_cuando_vence(primero['dias_restantes'])}, el {vt.fecha_en_palabras(fecha)}"
    if primero["cantidad"]:
        texto += f": son {vt.cantidad_en_palabras(primero['cantidad'])}" if primero["cantidad"] > 1 else ": es una unidad"
    if len(lista) > 1:
        texto += f". Tiene {vt.cantidad_en_palabras(len(lista) - 1, 'fecha más anotada', 'fechas más anotadas')}"
    return texto, [_fila_vencimiento(v, con_nombre=False) for v in lista]


_TIPOS_DE_MOVIMIENTO = {"SALIDA_VENTA": ("se vendieron", "se vendió", "Venta"),
                        "ENTRADA_PDF": ("entraron", "entró", "Factura"),
                        "ENTRADA_EXCEL": ("entraron", "entró", "Excel"),
                        "ENTRADA_MANUAL": ("entraron", "entró", "Entrada manual")}


def _movimientos(g: Grupo) -> tuple:
    filas = sorted((m for codigo in g.codigos[:50] for m in panel_celular.movimientos(codigo, 6)),
                   key=lambda m: m["fecha_hora"], reverse=True)[:6]
    if not filas:
        return "no tiene movimientos de stock", [renglon("Movimientos", "Ninguno")]
    ultimo = filas[0]
    n = abs(int(ultimo["cantidad"] or 0))
    plural, singular, _ = _TIPOS_DE_MOVIMIENTO.get(ultimo["tipo"], ("se ajustaron", "se ajustó", ""))
    cuando = _dia_dicho(date.fromisoformat(ultimo["fecha_hora"][:10]))
    texto = f"el último movimiento fue {cuando}: {singular if n == 1 else plural} {vt.entero_en_palabras(n, 'una')}"
    return texto, [renglon(_TIPOS_DE_MOVIMIENTO.get(m["tipo"], ("", "", "Ajuste"))[2],
                           f"{int(m['cantidad'] or 0):+d}",
                           detalle=datetime.fromisoformat(m["fecha_hora"]).strftime("%d/%m %H:%M")) for m in filas]


def _rubro(g: Grupo) -> tuple:
    p = g.productos[0]
    if not p["categoria"]:
        return "no tiene rubro cargado", [renglon("Rubro", "Sin cargar")]
    sub = p["subrubro"]
    return (f"está en {vt.palabras_habladas(p['categoria'])}" + (f", {vt.palabras_habladas(sub)}" if sub else ""),
            [renglon("Rubro", p["categoria"], detalle=sub)])


def _codigo(g: Grupo) -> tuple:
    if len(g.codigos) > 1:
        return (f"tiene {vt.cantidad_en_palabras(len(g.codigos), 'código', 'códigos', False)}, te los dejo en pantalla",
                [renglon("Código", c) for c in g.codigos])
    return "te dejo el código en pantalla", [renglon("Código", g.codigos[0])]


_LEER = {"precio": _precio, "costo": _costo, "costo_sin_iva": _costo_sin_iva, "iva": _iva, "ganancia": _ganancia,
         "stock": _stock, "oferta": _oferta, "alerta": _alerta, "vencimiento": _vencimiento, "movimientos": _movimientos,
         "rubro": _rubro, "codigo": _codigo}
_RESUMEN = ("precio", "costo", "ganancia")                   # lo que se DICE si nombró el producto y nada más
_SIEMPRE = ("precio", "costo", "ganancia", "iva", "stock")   # lo que lleva toda tarjeta, abajo de lo que preguntó


def grupo_de(nombre: str, codigos) -> Grupo:
    """Los productos activos de ese nombre, como están AHORA en la base."""
    por_codigo = panel_celular.productos_por_codigo(list(codigos))
    return Grupo(nombre, [por_codigo[c] for c in codigos if c in por_codigo])


def producto(g: Grupo, datos: list) -> tuple:
    """(decir, tarjeta) de uno o más datos de un producto."""
    pedidos = [d for d in dict.fromkeys(datos) if d in _LEER]
    if "resumen" in datos or not pedidos:
        pedidos = list(dict.fromkeys([*pedidos, *_RESUMEN]))
    leidos = {d: _LEER[d](g) for d in dict.fromkeys([*pedidos, *_SIEMPRE])}
    # Sin costo, "no tiene costo cargado" se dice una sola vez.
    frases = [leidos[d][0] for d in pedidos if not (d == "ganancia" and "costo" in pedidos and not _con_costo(g))]
    # "Natura mayonesa...: sale tanto; te cuesta tanto; y le ganás tanto."
    corridas = len(frases) < 3 and not any(c in f for f in frases for c in ",:.")
    decir = _frase(vt.nombre_hablado(g.nombre) + ":", vt.lista_en_palabras(frases) if corridas or len(frases) < 2 else
                   "; ".join(frases[:-1]) + "; y " + frases[-1])
    renglones = []
    for d in pedidos:
        renglones += [dict(f, tono="fuerte") if f["tono"] == "normal" else f for f in leidos[d][1]]
    for d in _SIEMPRE:
        if d not in pedidos:
            renglones += leidos[d][1]
    p = g.productos[0]
    subtitulo = " · ".join(x for x in (p["categoria"], p["subrubro"]) if x) or None
    if len(g.codigos) > 1:
        subtitulo = " · ".join(x for x in (subtitulo, cantidad(len(g.codigos), "código", "códigos")) if x)
    return decir, tarjeta(g.nombre, renglones, subtitulo=subtitulo, nota=_nota(g, pedidos))


def _nota(g: Grupo, pedidos: list):
    if "stock" in pedidos and not any(int(p["stock"] or 0) for p in g.productos):
        return "Si todavía no se cargó el inventario de este producto, el cero no quiere decir que no haya."
    if "alerta" in pedidos and not panel_celular.telegram_habilitado():
        return "El bot de Telegram está apagado: ninguna alerta llega."
    return None


def valor_corto(g: Grupo, dato: str) -> str:
    """El dato al lado de cada opción ("475 g -> $ 4.600"): así, si pregunta
    cuál, el precio de todas ya está a la vista."""
    filas = _LEER.get(dato, _precio)(g)[1]
    return filas[0]["valor"] if filas else ""


def varios(grupos: list, dato: str) -> tuple:
    """(decir, tarjeta) de una lista: "todas las Natura"."""
    dato = dato if dato in _LEER else "precio"
    filas = [(g, _LEER[dato](g)) for g in grupos]
    dichos = [f"{vt.nombre_hablado(g.nombre)}, {texto}" for g, (texto, _) in filas[:MAX_DICHOS]]
    if len(grupos) > MAX_DICHOS:
        decir = _frase(f"Son {vt.cantidad_en_palabras(len(grupos), 'producto', 'productos', False)}.",
                       f"Te digo los primeros {vt.entero_en_palabras(MAX_DICHOS)} y te dejo el resto en pantalla.",
                       ". ".join(dichos))
    else:
        decir = _frase(". ".join(dichos))
    return decir, tarjeta(cantidad(len(grupos), "producto", "productos"),
                          [dict(leido[1][0], etiqueta=g.nombre) for g, leido in filas])


# --------------------------------------------------------------------- #
# Un filtro guardado
# --------------------------------------------------------------------- #

def filtro(nombre: str, datos: list):
    """(decir, tarjeta) o None si el filtro ya no está."""
    f = panel_celular.ver_filtro(nombre)
    if f is None:
        return None
    productos = f["productos"]
    dicho = f"El filtro {vt.nombre_hablado(nombre)}"
    if not productos:
        return _frase(dicho, "no tiene ningún producto activo"), tarjeta(nombre, [renglon("Productos", "0")])
    precios_f = sorted({round(p["precio_efectivo"], 2) for p in productos})
    costos = precios.resumen_costos(productos)
    unidades = sum(int(p["stock"] or 0) for p in productos)
    cuantos = vt.cantidad_en_palabras(len(productos), "producto", "productos", False)
    escrito = pesos(precios_f[0]) if len(precios_f) == 1 else f"{pesos(precios_f[0])} a {pesos(precios_f[-1])}"
    filas = [renglon("Productos", str(len(productos)), tono="fuerte"), renglon("Precio", escrito, tono="fuerte"),
             renglon("Ganancia promedio", porciento(costos["ganancia_promedio"]) if costos["ganancia_promedio"] is not None
                     else "Sin costos cargados", detalle=None if costos["con_costo"] == len(productos)
                     else f"{costos['con_costo']} de {len(productos)} tienen costo"),
             renglon("Stock en el local", cantidad(unidades))]
    if costos["bajo_costo"]:
        filas.append(renglon("Por debajo del costo", cantidad(costos["bajo_costo"], "producto", "productos"), tono="alerta"))
    if "stock" in datos and "resumen" not in datos:
        texto = f"suma {vt.cantidad_en_palabras(unidades)} en el local, entre {cuantos}"
        filas[3]["tono"] = "fuerte"
    else:
        a_cuanto = ("todos a " if len(productos) > 1 else "a ") + vt.pesos_en_palabras(precios_f[0]) if len(precios_f) == 1 \
            else f"de {vt.pesos_en_palabras(precios_f[0])} a {vt.pesos_en_palabras(precios_f[-1])}"
        texto = f"tiene {cuantos}, {a_cuanto}"
        if costos["ganancia_promedio"] is not None:
            texto += f". La ganancia promedio es {vt.porcentaje_en_palabras(costos['ganancia_promedio'])}"
        if costos["bajo_costo"]:
            texto += (f". Ojo: {vt.cantidad_en_palabras(costos['bajo_costo'], 'se vende', 'se venden', False)} "
                      "por debajo del costo")
    nota = f"{len(f['faltantes'])} códigos de este filtro ya no existen." if len(f["faltantes"]) > 1 else (
        "Un código de este filtro ya no existe." if f["faltantes"] else None)
    return _frase(dicho, texto), tarjeta(nombre, filas, subtitulo="Filtro guardado", nota=nota)


# --------------------------------------------------------------------- #
# El negocio
# --------------------------------------------------------------------- #

def _dia_dicho(dia: date, hoy: date = None) -> str:
    """"hoy", "ayer" o "el martes veintinueve"."""
    hoy = hoy or date.today()
    diferencia = (hoy - dia).days
    if diferencia in (0, 1):
        return ("hoy", "ayer")[diferencia]
    if 1 < diferencia < 7:
        return f"el {vt.DIAS_SEMANA[dia.weekday()]} {vt.entero_en_palabras(dia.day)}"
    return f"el {vt.fecha_en_palabras(dia, hoy)}"


def _dia_escrito(dia: date) -> str:
    return f"{vt.DIAS_SEMANA[dia.weekday()].capitalize()} {dia.day}/{dia.month}"


def _tickets(n: int) -> str:
    return vt.cantidad_en_palabras(n, "ticket", "tickets", False)


def _ventas(periodo: str) -> tuple:
    r = panel_celular.resumen_dashboard("hoy")
    dias = [dict(d, fecha=date.fromisoformat(d["dia"])) for d in r["ultimos_7_dias"]]
    hoy = dias[-1]["fecha"]
    if periodo == "7dias":
        total, tickets = sum(d["total"] for d in dias), sum(d["tickets"] for d in dias)
        if not tickets:
            return "En los últimos siete días no hay ninguna venta registrada.", tarjeta(
                "Ventas de los últimos 7 días", [renglon("Total", pesos(0), tono="fuerte")])
        mejor = max(dias, key=lambda d: d["total"])
        texto = f"En los últimos siete días vendiste {vt.pesos_en_palabras(total)}, en {_tickets(tickets)}"
        if total:
            texto += f". El mejor día fue {_dia_dicho(mejor['fecha'], hoy)}, con {vt.pesos_en_palabras(mejor['total'])}"
        filas = [renglon("Total", pesos(total), detalle=cantidad(tickets, "ticket", "tickets"), tono="fuerte")]
        filas += [renglon(_dia_escrito(d["fecha"]), pesos(d["total"]), detalle=cantidad(d["tickets"], "ticket", "tickets"))
                  for d in reversed(dias)]
        return _frase(texto), tarjeta("Ventas de los últimos 7 días", filas)
    if periodo in ("ninguno", "hoy"):
        elegido = dias[-1]
    elif periodo == "ayer":
        elegido = dias[-2]
    elif periodo in PERIODOS[3:10]:
        dia_pedido = PERIODOS[3:10].index(periodo)
        elegido = next(d for d in reversed(dias) if d["fecha"].weekday() == dia_pedido)
    else:
        texto = "Por ahora sé las ventas de hoy y de los últimos siete días"
        decir, t = _ventas("7dias")
        return _frase(texto) + " " + decir, dict(t, nota=texto + ".")
    cuando = _dia_dicho(elegido["fecha"], hoy)
    if not elegido["tickets"]:
        return _frase(f"{cuando} no hay ninguna venta registrada"), tarjeta(
            f"Ventas: {_dia_escrito(elegido['fecha'])}", [renglon("Total", pesos(0), tono="fuerte")])
    promedio = elegido["total"] / elegido["tickets"]
    texto = (f"{cuando} vendiste {vt.pesos_en_palabras(elegido['total'])}, en {_tickets(elegido['tickets'])}. "
             f"El promedio es {vt.pesos_en_palabras(promedio)}")
    filas = [renglon("Total", pesos(elegido["total"]), tono="fuerte"), renglon("Tickets", str(elegido["tickets"])),
             renglon("Promedio por ticket", pesos(promedio))]
    if elegido is dias[-1]:
        filas += [renglon(m["metodo_pago"].capitalize(), pesos(m["total"])) for m in r["hoy"]["por_metodo"]]
    return _frase(texto), tarjeta(f"Ventas: {_dia_escrito(elegido['fecha'])}", filas)


def _metodos_de_pago(periodo: str) -> tuple:
    por_metodo = panel_celular.resumen_dashboard("hoy")["hoy"]["por_metodo"]
    aviso = "" if periodo in ("ninguno", "hoy") else "Los medios de pago los sé solo de hoy. "
    if not por_metodo:
        return aviso + "Hoy todavía no hay ninguna venta registrada.", tarjeta(
            "Medios de pago de hoy", [renglon("Total", pesos(0))])
    dichos = [f"en {m['metodo_pago'].lower()}, {vt.pesos_en_palabras(m['total'])}" for m in por_metodo]
    return aviso + _frase("Hoy se cobró", vt.lista_en_palabras(dichos)), tarjeta(
        "Medios de pago de hoy", [renglon(m["metodo_pago"].capitalize(), pesos(m["total"]),
                                          detalle=cantidad(m["tickets"], "ticket", "tickets"), tono="fuerte")
                                  for m in por_metodo])


_TOP = {"hoy": ("hoy", "Hoy", "Lo más vendido de hoy"), "7dias": ("7dias", "En los últimos siete días", "Lo más vendido, 7 días"),
        "30dias": ("30dias", "En los últimos treinta días", "Lo más vendido, 30 días"),
        "historico": ("historico", "Desde siempre", "Lo más vendido de siempre")}


def _mas_vendidos(periodo: str) -> tuple:
    clave, cuando, titulo = _TOP.get(periodo, _TOP["hoy" if periodo == "ninguno" else "7dias"])
    top = panel_celular.resumen_dashboard(clave, limite_top=10)["top_productos"]
    if not top:
        return _frase(f"{cuando} no hay ninguna venta registrada"), tarjeta(titulo, [renglon("Sin ventas", "0")])
    dichos = [f"{vt.nombre_hablado(t['nombre'])}, con {vt.cantidad_en_palabras(int(t['cantidad']))}" for t in top[:3]]
    return _frase(f"{cuando} lo que más se vendió fue", "; ".join(dichos)), tarjeta(
        titulo, [renglon(t["nombre"], cantidad(int(t["cantidad"])), detalle=pesos(t["importe"])) for t in top])


def _alertas_del_negocio(periodo: str) -> tuple:
    lista = panel_celular.listar_alertas()
    if not lista:
        return "No hay ningún producto con alerta de stock.", tarjeta("Alertas de stock", [renglon("Alertas", "Ninguna")])
    bajos, altos = [a for a in lista if a["tipo"] == "BAJO"], [a for a in lista if a["tipo"] != "BAJO"]
    partes = []
    if bajos:
        partes.append(f"{vt.cantidad_en_palabras(len(bajos), 'producto', 'productos', False)} con stock bajo")
    if altos:
        partes.append(f"{vt.cantidad_en_palabras(len(altos), 'producto', 'productos', False)} con stock de más")
    texto = f"Hay {vt.lista_en_palabras(partes)}"
    if len(lista) <= MAX_DICHOS:
        texto += ": " + "; ".join(vt.nombre_hablado(a["nombre"]) for a in lista)
    return _frase(texto), tarjeta("Alertas de stock", [
        renglon(a["nombre"], cantidad(a["stock"]), detalle="stock bajo" if a["tipo"] == "BAJO" else "stock de más")
        for a in lista], subtitulo=cantidad(len(lista), "producto", "productos"),
        nota=None if len(lista) <= MAX_RENGLONES else f"Son {len(lista)}: acá están los primeros {MAX_RENGLONES}.")


def _vencimientos_del_negocio(periodo: str) -> tuple:
    vista = vencimientos.vista("avisar")
    if not vista["lista"]:
        cuando = vt.cantidad_en_palabras(vista["dias_aviso"], "día", "días", False)
        return f"No hay nada vencido ni que venza en los próximos {cuando}.", tarjeta(
            "Vencimientos", [renglon("Para mirar", "Nada")])
    partes = []
    if vista["vencidos"]:
        partes.append(f"{vt.entero_en_palabras(vista['vencidos'])} vencido{'' if vista['vencidos'] == 1 else 's'}")
    if vista["por_vencer"]:
        partes.append(f"{vt.entero_en_palabras(vista['por_vencer'])} por vencer")
    dichos = [f"{vt.nombre_hablado(v['nombre'])}, que {_cuando_vence(v['dias_restantes'])}" for v in vista["lista"][:3]]
    return _frase(f"Hay {vt.lista_en_palabras(partes)}. Lo más urgente:", "; ".join(dichos)), tarjeta(
        "Vencimientos", [_fila_vencimiento(v, con_nombre=True) for v in vista["lista"]])


def _ofertas_del_negocio(periodo: str) -> tuple:
    lista = [o for o in panel_celular.ofertas_para_pantalla("activas") if o["vigente"]]
    if not lista:
        return "No hay ninguna oferta andando.", tarjeta("Ofertas", [renglon("Ofertas", "Ninguna")])
    dichos = [f"{vt.nombre_hablado(o['nombre'])} a {vt.pesos_en_palabras(o['precio_que_cobra'])}" for o in lista[:MAX_DICHOS]]
    texto = f"Hay {vt.cantidad_en_palabras(len(lista), 'oferta', 'ofertas')}"
    texto += ": " if len(lista) <= MAX_DICHOS else ". Las últimas son "
    return _frase(texto + "; ".join(dichos)), tarjeta("Ofertas", [
        renglon(o["nombre"], pesos(o["precio_que_cobra"]),
                detalle=f"antes {pesos(o['precio_normal'])} · hasta el {_fecha_corta(o['fecha_fin'])}") for o in lista])


def _quitados(periodo: str) -> tuple:
    r = panel_celular.lineas_eliminadas(MAX_RENGLONES)
    hoy = date.today().isoformat()
    de_hoy = [x for x in r["lista"] if x["fecha_hora"][:10] == hoy]
    if not r["hoy"]["lineas"]:
        texto = "Hoy no se quitó nada del carrito"
    else:
        n = r["hoy"]["lineas"]
        texto = (f"Hoy se {'quitó' if n == 1 else 'quitaron'} {vt.cantidad_en_palabras(n, 'línea', 'líneas')} del carrito, "
                 f"por {vt.pesos_en_palabras(r['hoy']['importe'])}. Lo último fue {vt.nombre_hablado(de_hoy[0]['nombre'])}")
    return _frase(texto), tarjeta("Quitado del carrito", [
        renglon(x["nombre"], pesos(x["subtotal"]),
                detalle=datetime.fromisoformat(x["fecha_hora"]).strftime("%d/%m %H:%M") + f" · {cantidad(int(x['cantidad']))}")
        for x in r["lista"]] or [renglon("Quitado", "Nada")])


def _depositos(periodo: str) -> tuple:
    lista = depositos.listar_depositos()
    if not lista:
        return "No hay ningún depósito cargado.", tarjeta("Depósitos", [renglon("Depósitos", "Ninguno")])
    dichos = [f"{d['nombre']}, con {vt.cantidad_en_palabras(d['unidades'])} de "
              f"{vt.cantidad_en_palabras(d['productos_con_stock'], 'producto', 'productos', False)}" for d in lista[:MAX_DICHOS]]
    return _frase(f"Hay {vt.cantidad_en_palabras(len(lista), 'depósito', 'depósitos', False)}:", "; ".join(dichos)), tarjeta(
        "Depósitos", [renglon(d["nombre"], cantidad(d["unidades"]),
                              detalle=cantidad(d["productos_con_stock"], "producto", "productos")) for d in lista])


_NEGOCIO = {"ventas": _ventas, "mas_vendidos": _mas_vendidos, "metodos_de_pago": _metodos_de_pago,
            "alertas": _alertas_del_negocio, "vencimientos": _vencimientos_del_negocio, "ofertas": _ofertas_del_negocio,
            "quitados": _quitados, "depositos": _depositos}


def negocio(datos: list, periodo: str):
    """(decir, tarjeta) de lo primero que preguntó del negocio, o None."""
    dato = next((d for d in datos if d in _NEGOCIO), None)
    if dato is None:
        return None
    try:
        return _NEGOCIO[dato](periodo if periodo in PERIODOS else "ninguno")
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e).lower():
            raise
        return ("Para eso falta actualizar la PC del local.",
                tarjeta("Falta actualizar", [renglon("PC del local", "Falta el Actualizador", tono="alerta")]))

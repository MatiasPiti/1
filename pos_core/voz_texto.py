"""El idioma de la voz: entender medidas dichas y decir números y nombres.

Dos mitades, las dos sin base de datos ni internet (se prueban solas):

- ENTENDER lo que dice Leo. "medio kilo", "litro y medio" o "dos y cuarto"
  son medidas igual que "500 g", "1,5 L" o "2,25"; los nombres de la lista
  las traen escritas de cualquier forma ("475G.", "1,5L.", "3OOML." con
  letras O en vez de ceros).
- DECIR la respuesta. Los números van en PALABRAS: "4.600" leído por una voz
  sintética puede salir "cuatro punto seiscientos". Y un nombre de góndola
  como "NATURA MAYO 475G." se dice "Natura mayonesa, cuatrocientos setenta y
  cinco gramos".

La misma frase va también escrita en la pantalla, con los números en cifras:
ahí las palabras cansan. Se arma una sola vez (ver "La misma frase, para la
voz y para la pantalla").
"""

import re
import unicodedata
from datetime import date

# --------------------------------------------------------------------- #
# Normalizar
# --------------------------------------------------------------------- #


def sin_tildes(texto: str) -> str:
    """Minúsculas sin acentos, pero la ñ se queda: "pañal" no es "panal"."""
    texto = (texto or "").lower().replace("ñ", "\0")
    texto = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return texto.replace("\0", "ñ")


_RE_CEROS_CON_O = re.compile(r"(?<![a-zñ0-9])(\d[\do]*|o{2,})(?=(?:gr?s?|kgs?|ml|cc|lts?|l|u|p|mts?|cm|m)?\b)")


# "N°40" y "Nº 40": número 40. ("N 40" a secas es la letra.)
_RE_NUMERO = re.compile(r"\bn\s*[°º]\s*(?=\d)", re.IGNORECASE)
_RE_PEGADO = re.compile(r"(?<=[a-zñ])\.(?=\d)|(?<=[a-zñ]{2})(?=\d)")
_RE_H2O = re.compile(r"\b(?:h2[o0]|(?:h|hache) 2 o)(?: ?(h))?\b")          # "hache dos o" y "H20"
_RE_SIN = re.compile(r"\bs/([ap])\b(?!/)")            # "MERMELADA S/A", "PROTECTORES S/P"
# Las siglas: "C.M.T", o "k b" y "o b" si el celular escribió las letras
# separadas. Las que tienen una vocal van nombradas, para no juntar "la coca o b".
_SIGLAS = ("ob", "ocb", "usb")
_CONSONANTE = r"(?!x \d)[bcdfghjklmnpqrstvwxzñ]"          # la de "TALLE M X 8" es un "por"
_RE_LETRAS = re.compile(r"(?<![\w.])(?:[a-zñ]\.)+[a-zñ]\b\.?|(?<![\w/'.])(?:" + "|".join(" ".join(s) for s in _SIGLAS)
                        + f"|{_CONSONANTE}(?: {_CONSONANTE})+)" + r"(?![\w/'.])")


def _arreglar(texto: str) -> str:
    """Lo que está mal escrito: "3ooml" es "300ml" (en la lista hay medidas con
    la letra O; solo donde ya hay un dígito al lado), "h20" es el agua, en
    "desinf.24u" y "pickles150g" el tamaño quedó pegado, y "k b" es "kb"."""
    texto = _RE_CEROS_CON_O.sub(lambda m: m.group(1).replace("o", "0") if any(c.isdigit() for c in m.group(1))
                                else m.group(1), texto)
    texto = _RE_H2O.sub(lambda m: "h2o" + (m.group(1) or ""), texto)
    texto = _RE_SIN.sub(lambda m: "s/" + {"a": "azucar", "p": "perfume"}[m.group(1)], texto)
    return _RE_PEGADO.sub(" ", _RE_LETRAS.sub(lambda m: re.sub("[. ]", "", m.group(0)), texto))


# --------------------------------------------------------------------- #
# Medidas
# --------------------------------------------------------------------- #

# Cómo se escribe o se dice cada unidad -> (unidad base, factor).
UNIDADES = {
    "g": ("g", 1), "gr": ("g", 1), "grs": ("g", 1), "gramo": ("g", 1), "gramos": ("g", 1),
    "kg": ("g", 1000), "kgs": ("g", 1000), "k": ("g", 1000), "kilo": ("g", 1000), "kilos": ("g", 1000),
    "kilogramo": ("g", 1000), "kilogramos": ("g", 1000),
    "ml": ("ml", 1), "mililitro": ("ml", 1), "mililitros": ("ml", 1), "cc": ("ml", 1), "cm3": ("ml", 1),
    "centimetros cubicos": ("ml", 1), "centimetro cubico": ("ml", 1),
    "l": ("ml", 1000), "lt": ("ml", 1000), "lts": ("ml", 1000), "litro": ("ml", 1000), "litros": ("ml", 1000),
    "u": ("u", 1), "un": ("u", 1), "uni": ("u", 1), "unid": ("u", 1), "unidad": ("u", 1), "unidades": ("u", 1),
    "saquito": ("u", 1), "saquitos": ("u", 1), "saq": ("u", 1), "rollos": ("u", 1),
    "m": ("m", 1), "mt": ("m", 1), "mts": ("m", 1), "metro": ("m", 1), "metros": ("m", 1),
    "cm": ("cm", 1), "cms": ("cm", 1), "centimetro": ("cm", 1), "centimetros": ("cm", 1),
    "mm": ("mm", 1), "milimetros": ("mm", 1), "milimetro": ("mm", 1),
    "w": ("w", 1), "watts": ("w", 1), "watt": ("w", 1), "vatios": ("w", 1), "vatio": ("w", 1),
    "v": ("v", 1), "volts": ("v", 1), "volt": ("v", 1), "voltios": ("v", 1), "voltio": ("v", 1),
    "p": ("p", 1), "paños": ("p", 1), "fps": ("fps", 1),
    "%": ("%", 1), "por ciento": ("%", 1),
}
# Una medida sin unidad ("la de 475", "MAYO NATURA 500"): vale contra
# cualquiera que tenga ese número escrito.
SUELTA = ""

_NUMERO = r"\d+(?:[.,]\d+)?"
# "un" es unidad solo pegado al número ("8un"): suelto es el artículo ("de 8 un poco").
_PALABRAS_UNIDAD = sorted((u for u in UNIDADES if u != "un"), key=len, reverse=True)
# La equis de "NATURA X 5LTS." es un "por": va con el tamaño, no con el nombre.
_RE_MEDIDA = re.compile(r"(?<![\w.,])(?:(?:x|por)\s*)?(" + _NUMERO + r")\s*(" + "|".join(re.escape(u) for u in _PALABRAS_UNIDAD)
                        + r")(?![a-zñ0-9])")
_RE_MEDIDA_UN = re.compile(r"(?<![\w.,])(" + _NUMERO + r")(un)(?![a-zñ0-9])")
_RE_LADOS = re.compile(r"(?<![\w.,])(" + _NUMERO + r")\s*(?:x|por)\s*(" + _NUMERO + r")\s*(cm|cms|centimetros|mts?|metros)?(?![a-zñ0-9])")
_RE_POR_CANTIDAD = re.compile(r"(?<![\w.,])(?:x|por)\s*(\d+)(?:\s*(?:u|uni|unid|unidad|unidades))?(?![\w.,]\d|[a-zñ0-9%])")
_RE_PIEZAS = re.compile(r"(?<![\w.,])t(\d{1,2})(?!\w)")          # "FERRERO ROCHER T12": de doce
_RE_SUELTO = re.compile(r"(?<![\w.,])(" + _NUMERO + r")(?!\w|\s*%)")


def _a_numero(texto: str) -> float:
    return float(texto.replace(",", "."))


def _redondo(valor: float) -> float:
    return round(valor + 0.0, 3)


def _suelta(numero: str) -> tuple:
    """La medida de un número sin unidad. La harina "000" y la "0000" no son
    las dos el número cero: se guardan como están escritas. Y un "0" solo no es
    ninguna medida: "COCA COLA 0" es la cero."""
    if numero == "0":
        return None
    return SUELTA, numero if re.fullmatch("0{2,}", numero) else _redondo(_a_numero(numero))


def separar_medidas(texto: str, dejar=()) -> tuple:
    """(medidas, resto) de un NOMBRE o de una frase ya pasada por
    `frase_a_cifras`. `medidas` son pares (unidad base, valor) en el orden en
    que aparecen: ("g", 475.0), ("ml", 1500.0), ("u", 8.0), ("cm", "45x60"),
    y (SUELTA, 500.0) para un número sin unidad. `resto`, el texto sin ellas
    (las de `dejar` se quedan ahí, en su lugar)."""
    texto = _arreglar(sin_tildes(texto))
    halladas = []

    def _sacar(patron, leer):
        nonlocal texto

        def _uno(m):
            valor = leer(m)
            if valor is None:
                return m.group(0)
            halladas.append((m.start(), valor))
            return " " * len(m.group(0))      # mismo largo: las posiciones siguen valiendo
        texto = patron.sub(_uno, texto)

    def _lados(m):
        a, b = sorted((_a_numero(m.group(1)), _a_numero(m.group(2))))
        # Dos números con una equis son los lados de una bolsa o un repasador.
        # "3 x 85" (tres latas de 85) no: ahí el primero es una cantidad chica.
        if a < 10 and not (m.group(3) or "").startswith("c"):
            return None
        return ("cm", f"{a:g}x{b:g}")

    def _con_unidad(m):
        base, factor = UNIDADES[m.group(2)]
        valor = _redondo(_a_numero(m.group(1)) * factor)
        # "HEINEKEN 0% LATA" no es un tamaño de la Heineken: es la cero.
        return None if (base == "%" and not valor) or (base, valor) in dejar else (base, valor)

    _sacar(_RE_LADOS, _lados)
    _sacar(_RE_MEDIDA, _con_unidad)
    _sacar(_RE_MEDIDA_UN, _con_unidad)
    _sacar(_RE_POR_CANTIDAD, lambda m: ("u", _redondo(float(m.group(1)))))
    _sacar(_RE_PIEZAS, lambda m: ("u", _redondo(float(m.group(1)))))
    _sacar(_RE_SUELTO, lambda m: None if _suelta(m.group(1)) in dejar else _suelta(m.group(1)))
    halladas.sort(key=lambda h: h[0])
    return tuple(v for _, v in halladas), re.sub(r"\s+", " ", texto).strip()


def nombre_a_cifras(nombre: str) -> str:
    """El nombre para buscarlo: "DOS ANCLAS" es "2 ANCLAS", que es como queda
    lo que dijo Leo, y en "N°40" lo que cuenta es el 40."""
    return re.sub(r"\b(?:" + "|".join(p for p, v in _VALOR.items() if 2 <= v < 100) + r")\b(?=\s+\w)",
                  lambda m: str(_VALOR[sin_tildes(m.group(0))]), _RE_NUMERO.sub("", nombre or ""), flags=re.IGNORECASE)


def misma_medida(dicha: tuple, escrita: tuple) -> bool:
    """¿La medida que dijo Leo es la que tiene el producto?

    Con la misma unidad tienen que ser iguales. Un número sin unidad vale por
    el número tal como se lee: "la de 475" es 475 g; "la de uno y medio", la
    de 1,5 L (que se guarda como 1500 ml)."""
    (ud, vd), (ue, ve) = dicha, escrita
    if ud == ue:
        return vd == ve
    if SUELTA not in (ud, ue) or isinstance(vd, str) or isinstance(ve, str):
        return False
    con_unidad, sola = (escrita, vd) if ud == SUELTA else (dicha, ve)
    unidad, valor = con_unidad
    if sola == valor:
        return True
    # 1500 ml también se lee "1,5" (litros) y 1000 g, "1" (kilo). Y "la de dos
    # veinticinco" (2,25 L) llega como 225; pero "la de 500" no es la de 5 L.
    return unidad in ("g", "ml") and valor >= 1000 and (
        sola == _redondo(valor / 1000) or (valor % 1000 != 0 and sola == _redondo(valor / 10)))


# --------------------------------------------------------------------- #
# De palabras a cifras (lo que dice Leo)
# --------------------------------------------------------------------- #

_VALOR = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiuno": 21,
    "veintiun": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25,
    "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40,
    "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100,
    "doscientos": 200, "doscientas": 200, "trescientos": 300, "trescientas": 300, "cuatrocientos": 400,
    "cuatrocientas": 400, "quinientos": 500, "quinientas": 500, "seiscientos": 600, "seiscientas": 600,
    "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800, "novecientos": 900,
    "novecientas": 900,
}


def _cifras_en_palabras(palabras: list, i: int) -> tuple:
    """(valor, cuántas palabras ocupa) del número que empieza en `i`, o
    (None, 0). "cuatrocientos setenta y cinco" -> (475, 4)."""
    total = parcial = usadas = 0
    ultimo = None        # el escalón de la última palabra, para no juntar "dos tres"
    j = i
    while j < len(palabras):
        p = palabras[j]
        if p == "y" and ultimo is not None and 20 <= ultimo < 100 and j + 1 < len(palabras) \
                and 1 <= _VALOR.get(palabras[j + 1], 0) <= 9:
            parcial += _VALOR[palabras[j + 1]]
            j += 2
            ultimo, usadas = 1, j - i
            continue
        if p == "mil" and total == 0:
            total, parcial, ultimo = (parcial or 1) * 1000, 0, None
            j += 1
            usadas = j - i
            continue
        valor = _VALOR.get(p)
        if valor is None or (ultimo is not None and not (valor < 100 <= ultimo)):
            break
        parcial += valor
        ultimo = valor
        j += 1
        usadas = j - i
    return (total + parcial, usadas) if usadas else (None, 0)


_CONTENIDO = r"(kilos?|kg|litros?|lts?|l)"
_PARTE = {"medio": 0.5, "media": 0.5, "cuarto": 0.25, "tres cuartos": 0.75, "3 cuartos": 0.75,
          "1/2": 0.5, "1/4": 0.25, "3/4": 0.75}
_FRACCIONES = (
    # Con el entero adelante: "dos litros y cuarto", "un kilo y medio", "litro y medio".
    (re.compile(r"\b(?:(\d+)\s*)?" + _CONTENIDO + r"\s+y\s+(medio|media|cuarto|(?:3|tres) cuartos|1/2|1/4|3/4)(?![\w/])"),
     lambda m: f"{int(m.group(1) or 1) + _PARTE[m.group(3)]:g} {m.group(2)}"),
    # "dos y cuarto", "uno y medio": la unidad la dice (o no) después.
    (re.compile(r"(?<![\d/])\b(\d+)\s+(?:y\s+(?=[mct3\d]))?((?<=y )(?:medio|media|cuarto|(?:3|tres) cuartos)|1/2|1/4|3/4)(?![\w/])"
                r"(?:\s*(?:de\s+)?" + _CONTENIDO + r"\b)?"),
     lambda m: f"{int(m.group(1)) + _PARTE[m.group(2)]:g}" + (f" {m.group(3)}" if m.group(3) else "")),
    # "medio kilo", "un cuarto de kilo", "tres cuartos litro", "1/2 kilo".
    (re.compile(r"(?<![\w/])(?:(?:1|un)\s+)?(medio|media|cuarto|(?:3|tres) cuartos|1/2|1/4|3/4)\s*(?:de\s+)?"
                + _CONTENIDO + r"\b"),
     lambda m: f"{_PARTE[m.group(1)]:g} {m.group(2)}"),
    # "el queso de cuarto", "un cuarto de queso", "la de medio": gramos o mililitros, los que tenga.
    (re.compile(r"\bde (?:(?:1|un)\s+)?(medio|cuarto|(?:3|tres) cuartos|1/2|1/4|3/4)(?![\w/])(?! de pago)"),
     lambda m: f"de {_PARTE[m.group(1)] * 1000:g}"),
    (re.compile(r"(?<![\w/])(?:1|un) (cuarto) (?=de )"), lambda m: f"{_PARTE[m.group(1)] * 1000:g} "),
    (re.compile(r"\bmedia docena\b"), lambda m: "6 unidades"),
    (re.compile(r"\b(?:(?:1|una) )?docena\b"), lambda m: "12 unidades"),
    # "la yerba de kilo", "la coca litro": uno.
    (re.compile(r"(?<![\d.,])(?<!\d )\b(kilo|litro)\b"), lambda m: f"1 {m.group(1)}"),
    (re.compile(r"(?<![\d.,])\b(\d) en un[oa]\b"), lambda m: f"{m.group(1)} en 1"),       # el shampoo "dos en uno"
    (re.compile(r"\bfactor (\d+)\b"), lambda m: f"{m.group(1)} fps"),                      # el protector solar
    # "Ochenta por ciento diez": una bolsa de 80 por 110. ("Setenta por ciento setenta gramos", no.)
    (re.compile(r"\b(\d{2,3}) ?% ?(\d{1,2})(?= ?(?:cms?|centimetros)\b|$)"), lambda m: f"{m.group(1)} x {100 + int(m.group(2))}"),
    (re.compile(r"\bnumero (?=\d)"), lambda m: ""),                                        # el secador "N°40"
    # La harina "cuatro ceros" (o "cuatro cero") es la 0000.
    (re.compile(r"(?<![\d.,])\b(?:([2-5]) ceros|([34]) cero)\b"), lambda m: "0" * int(m.group(1) or m.group(2))),
    # "la de cuatro setenta y cinco": 475.
    (re.compile(r"(?<![\d.,])(?<!\d )([1-9]) ([1-9]\d)(?![\d.,])(?! \d)"), lambda m: m.group(1) + m.group(2)),
)


def _es_un_numero(palabras: list, i: int) -> bool:
    """"un"/"una"/"uno" es el número 1 y no el artículo ("una coca") solo
    delante de una unidad, de "y medio" o de "coma cinco"."""
    siguiente = palabras[i + 1] if i + 1 < len(palabras) else ""
    despues = palabras[i + 2] if i + 2 < len(palabras) else ""
    if siguiente in UNIDADES:
        return True
    if siguiente == "y":
        return despues in ("medio", "media", "cuarto", "tres")
    return siguiente in ("coma", "punto") and _cifras_en_palabras(palabras, i + 2)[1] > 0


def frase_a_cifras(frase: str) -> str:
    """La frase en minúsculas, sin tildes y con los números en cifras:
    "la natura de cuatrocientos setenta y cinco" -> "la natura de 475",
    "la coca de litro y medio" -> "la coca de 1.5 litro".

    "un" y "una" se dejan como están (son artículos: "una coca") salvo delante
    de una unidad ("un kilo", "un litro y medio")."""
    texto = sin_tildes((frase or "").replace("½", " 1/2 ").replace("¼", " 1/4 ").replace("¾", " 3/4 "))
    # "4.600" y "1.500" son miles; "2.25" y "1.5" no.
    texto = re.sub(r"(?<![\d.,])(\d{1,3})((?:\.\d{3})+)(?![\d.])", lambda m: m.group(1) + m.group(2).replace(".", ""), texto)
    texto = re.sub(r"\bpor ciento\b", "%", texto)          # "setenta por ciento" no es 70 por 100
    texto = re.sub(r"[^\wñ\s.,/%'+-]", " ", texto)
    texto = re.sub(r"[.,](?!\d)|(?<!\d)[.,]", " ", texto)
    palabras = texto.split()
    salida, i = [], 0
    while i < len(palabras):
        valor, usadas = _cifras_en_palabras(palabras, i)
        siguiente = palabras[i + usadas] if usadas and i + usadas < len(palabras) else ""
        if palabras[i] in ("cero", "0") and not (palabras[i + 1:i + 2] and palabras[i + 1] in (*UNIDADES, "coma", "punto")):
            salida.append("cero")          # "la coca cola CERO" no es un número: es cuál
            i += 1
            continue
        if usadas == 1 and palabras[i] in ("un", "una", "uno") and not _es_un_numero(palabras, i):
            salida.append(palabras[i])
            i += 1
            continue
        if not usadas:
            salida.append(palabras[i])
            i += 1
            continue
        # "uno coma cinco", "dos con veinticinco" (litros).
        if siguiente in ("coma", "punto") or (siguiente == "con" and valor < 100):
            decimal, mas = _cifras_en_palabras(palabras, i + usadas + 1)
            if mas and decimal < 100:
                salida.append(f"{int(valor)}.{int(decimal)}")
                i += usadas + 1 + mas
                continue
        salida.append(str(int(valor)))
        i += usadas
    texto = " ".join(salida)
    for patron, reemplazo in _FRACCIONES:
        texto = patron.sub(reemplazo, texto)
    return re.sub(r"\s+", " ", texto).strip()


# --------------------------------------------------------------------- #
# De cifras a palabras (lo que contesta la PC)
# --------------------------------------------------------------------- #

_HASTA_29 = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis "
             "diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco "
             "veintiséis veintisiete veintiocho veintinueve").split()
_DECENAS = ("", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa")
_CENTENAS = ("", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos", "seiscientos", "setecientos",
             "ochocientos", "novecientos")


def _hasta_999(n: int, genero: str) -> str:
    """genero: "uno" (el número solo), "un" (delante de un masculino: "treinta
    y un pesos") o "una" (femenino: "doscientas una unidades")."""
    if n == 100:
        return "cien"
    partes = []
    if n >= 100:
        centena = _CENTENAS[n // 100]
        partes.append(centena[:-2] + "as" if genero == "una" and n >= 200 else centena)
        n %= 100
    if n >= 30:
        decena = _DECENAS[n // 10]
        if n % 10:
            unidad = genero if n % 10 == 1 else _HASTA_29[n % 10]
            decena += " y " + unidad
        partes.append(decena)
    elif n == 21:
        partes.append({"uno": "veintiuno", "un": "veintiún", "una": "veintiuna"}[genero])
    elif n == 1:
        partes.append(genero)
    elif n:
        partes.append(_HASTA_29[n])
    return " ".join(partes)


def entero_en_palabras(n: int, genero: str = "uno") -> str:
    n = int(n)
    if n < 0:
        return "menos " + entero_en_palabras(-n, genero)
    if n == 0:
        return "cero"
    partes = []
    millones, resto = divmod(n, 1_000_000)
    if millones:
        partes.append("un millón" if millones == 1 else entero_en_palabras(millones, "un") + " millones")
    miles, unidades = divmod(resto, 1000)
    if miles:
        # Las centenas concuerdan ("doscientas cincuenta mil unidades"); el uno
        # del final, no ("veintiún mil unidades").
        texto = _hasta_999(miles, "un")
        if genero == "una" and miles >= 200:
            centena, _, resto_miles = texto.partition(" ")
            texto = " ".join(p for p in (centena[:-2] + "as", resto_miles) if p)
        partes.append("mil" if miles == 1 else texto + " mil")
    if unidades:
        partes.append(_hasta_999(unidades, genero))
    return " ".join(partes)


def numero_en_palabras(valor: float, decimales: int = 2) -> str:
    """"10,5" -> "diez coma cinco"; "2,25" -> "dos coma veinticinco"; un
    cero adelante se dice: "1,05" -> "uno coma cero cinco"."""
    redondeado = round(float(valor), decimales)
    signo = "menos " if redondeado < 0 else ""
    entero, _, resto = f"{abs(redondeado):.{decimales}f}".partition(".")
    resto = resto.rstrip("0")
    texto = entero_en_palabras(int(entero))
    if resto:
        ceros = len(resto) - len(resto.lstrip("0"))
        texto += " coma " + "cero " * ceros + entero_en_palabras(int(resto))
    return signo + texto


def pesos_en_palabras(valor: float) -> str:
    """"cuatro mil seiscientos pesos". Los centavos solo se dicen por debajo
    de cien pesos: arriba de eso son ruido al oído, y en pantalla está el
    importe exacto."""
    valor = float(valor or 0)
    signo = "menos " if valor < 0 else ""
    centavos_totales = int(round(abs(valor) * 100))
    if centavos_totales >= 100_00:
        enteros, centavos = int(centavos_totales / 100 + 0.5), 0
    else:
        enteros, centavos = divmod(centavos_totales, 100)
    if enteros == 0 and centavos:
        return f"{signo}{entero_en_palabras(centavos, 'un')} centavo{'' if centavos == 1 else 's'}"
    texto = entero_en_palabras(enteros, "un")
    if enteros >= 1_000_000 and enteros % 1_000_000 == 0:
        texto += " de"           # "un millón de pesos"
    texto += " peso" if enteros == 1 else " pesos"
    if centavos:
        texto += f" con {entero_en_palabras(centavos, 'uno')}"
    return signo + texto


def porcentaje_en_palabras(valor: float) -> str:
    return numero_en_palabras(valor, 1) + " por ciento"


def cantidad_en_palabras(n: int, singular: str = "unidad", plural: str = "unidades", femenino: bool = True) -> str:
    """"doce unidades", "una unidad", "un producto"."""
    genero = "una" if femenino else "un"
    texto = entero_en_palabras(n, genero)
    if abs(int(n)) >= 1_000_000 and int(n) % 1_000_000 == 0:
        texto += " de"
    return f"{texto} {singular if abs(int(n)) == 1 else plural}"


MESES = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre").split()
DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def fecha_en_palabras(dia: date, hoy: date = None) -> str:
    """"veinte de diciembre"; el año solo si está lejos: el 30 de diciembre,
    "el siete de enero" es el que viene."""
    hoy = hoy or date.today()
    texto = ("primero" if dia.day == 1 else entero_en_palabras(dia.day)) + " de " + MESES[dia.month - 1]
    return texto if abs((dia - hoy).days) < 300 else f"{texto} de {entero_en_palabras(dia.year)}"


def lista_en_palabras(partes: list, conector: str = "y") -> str:
    """"a, b y c". Delante de una i- suena "e" ("Ilolay e Ives") y de una o-,
    "u" ("la de siete u ocho")."""
    partes = [p for p in partes if p]
    if len(partes) < 2:
        return "".join(partes)
    ultima = sin_tildes(para_la_voz(partes[-1]))
    if conector == "y" and re.match(r"h?i(?![aeou])", ultima):
        conector = "e"
    elif conector == "o" and re.match(r"h?o", ultima):
        conector = "u"
    return f"{', '.join(partes[:-1])} {conector} {partes[-1]}"


# --------------------------------------------------------------------- #
# El nombre de un producto, dicho
# --------------------------------------------------------------------- #

# Abreviaturas de góndola que se usan en cualquier kiosco. Sirven para las dos
# cosas: para decirlas bien y para encontrarlas ("desodorante" -> "DEO.").
ABREVIATURAS = {
    "mayo": "mayonesa", "deo": "desodorante", "desod": "desodorante", "ddl": "dulce de leche", "lv": "La Virginia",
    "hamb": "hamburguesas", "protec": "protectores", "prot": "protector", "desinf": "desinfectante",
    "rep": "repuesto", "orig": "original", "bizco": "bizcochos", "ret": "retornable", "desc": "descartable",
    "malb": "malbec", "cab": "cabernet", "sab": "sabor", "arom": "aromatizante", "amb": "ambiental",
    "nat": "natural", "blanq": "blanqueador", "desnat": "desnatada", "descr": "descremada", "dosif": "dosificador",
    "liq": "líquido", "sens": "sensitivo", "ched": "cheddar", "barb": "barbacoa", "antibac": "antibacterial",
    "infant": "infantil", "cep": "cepillo", "desmaq": "desmaquillante", "choc": "chocolate", "vain": "vainilla",
    "frut": "frutilla", "gall": "galletitas", "ac": "aceite", "alum": "aluminio", "rall": "rallado",
    "integ": "integral", "aero": "aerosol", "edulc": "edulcorante", "enj": "enjuague", "acond": "acondicionador",
    "sh": "shampoo", "shamp": "shampoo", "lav": "lavandina", "deterg": "detergente", "det": "detergente",
    "suav": "suavizante", "limp": "limpiador", "insect": "insecticida", "tabl": "tabletas", "past": "pastillas",
    "pque": "paquete", "paq": "paquete", "cja": "caja", "bot": "botella", "fco": "frasco", "bco": "blanco",
    "tto": "tinto", "s/tacc": "sin TACC", "tacc": "sin TACC", "p/": "para", "c/": "con", "s/": "sin",
    "lc": "La Campagnola", "lm": "La Morenita", "dp": "doypack", "liv": "liviana", "dgc": "Dolce Gusto", "mr": "míster",
    "dr": "doctor",
    "cyv": "carne y verdura", "jyq": "jamón y queso",
}
# Palabras de la lista que sin la tilde se dirían mal ("jabon" suena "jábon").
_CON_TILDE = {sin_tildes(p): p for p in (
    "jabón jabón limón café té azúcar atún maíz jamón salchichón algodón champú higiénico higiénica líquido líquida "
    "clásico clásica clásicos clásicas plástico plástica plásticos eléctrico económico económica rápido máquina "
    "máquinas cítrico cítrica melón ananá maní turrón bombón mazapán budín orégano pimentón ají azafrán depilación "
    "coloración protección hidratación loción húmedo húmeda húmedos húmedas lámpara lámparas fósforos carbón sifón "
    "lácteo fécula almidón puré paté infusión escobillón latón morrón cartón jazmín bebé bebés anís cáscara "
    "colágeno ácido ácida básico íntimo íntima óptimo único única energía Serenísima yogurísimo exótico tropical "
    "ébano ámbar maquinita débil fácil móvil útil frágil fútbol lápiz lápices ajíes champiñón jengibre "
    "plátano maracuyá fragancia pájaro tónica tónico cosmético mágico mágica gástrico aloé eucalipto orgánico "
    "orgánica pastelón cañón rincón sartén imán almacén desinfección solución expresión ración edición número").split()}

_RE_SIGLA = re.compile(r"^[bcdfghjklmnpqrstvwxyzñ]{1,4}$")
_UNIDAD_HABLADA = {"g": ("gramo", "gramos"), "ml": ("mililitro", "mililitros"), "u": ("unidad", "unidades"),
                   "m": ("metro", "metros"), "cm": ("centímetro", "centímetros"), "mm": ("milímetro", "milímetros"),
                   "w": ("vatio", "vatios"), "%": ("por ciento", "por ciento"), "v": ("voltio", "voltios"),
                   "p": ("paño", "paños")}
_ANTES = {"fps": "factor"}                 # la que se dice antes del número
_UNIDAD_ESCRITA = {"w": "W", "v": "V", "p": "paños"}


def medida_hablada(medida: tuple, con_unidad: bool = True) -> str:
    """("g", 475) -> "cuatrocientos setenta y cinco gramos"; ("ml", 1500) ->
    "un litro y medio"; ("g", 500) -> "quinientos gramos"."""
    unidad, valor = medida
    if unidad == SUELTA and isinstance(valor, str):
        return f"{_HASTA_29[len(valor)]} ceros"          # la harina 0000
    if isinstance(valor, str):
        return " por ".join(numero_en_palabras(float(x)) for x in valor.split("x")) + (
            " centímetros" if con_unidad else "")
    if unidad in ("g", "ml") and valor >= 1000:
        grande, uno = ("kilo", "un kilo") if unidad == "g" else ("litro", "un litro")
        enteros, resto = divmod(valor / 1000, 1)
        base = uno if enteros == 1 else f"{entero_en_palabras(int(enteros), 'un')} {grande}s"
        if abs(resto) < 0.0005:
            return base
        if abs(resto - 0.5) < 0.0005:
            return base + " y medio"
        if abs(resto - 0.25) < 0.0005:
            return base + " y cuarto"
        return f"{numero_en_palabras(valor / 1000, 3)} {grande}s"
    if unidad == SUELTA or not con_unidad:
        return numero_en_palabras(valor, 3)
    if unidad in _ANTES:
        return f"{_ANTES[unidad]} {numero_en_palabras(valor, 3)}"
    singular, plural = _UNIDAD_HABLADA[unidad]
    if valor == int(valor) and unidad != "%":
        return cantidad_en_palabras(int(valor), singular, plural, femenino=unidad == "u")
    return f"{numero_en_palabras(valor, 3)} {plural}"


def medida_corta(medida: tuple) -> str:
    """Para el botón: ("g", 475) -> "475 g"; ("ml", 1500) -> "1,5 L"."""
    unidad, valor = medida
    if isinstance(valor, str):
        return valor if unidad == SUELTA else valor.replace("x", " x ") + " cm"
    if unidad in ("g", "ml") and valor >= 1000:
        return f"{valor / 1000:g} ".replace(".", ",") + ("kg" if unidad == "g" else "L")
    numero = f"{valor:g}".replace(".", ",")
    if unidad in _ANTES:
        return f"{_ANTES[unidad]} {numero}"
    return numero if unidad == SUELTA else f"{numero}{'' if unidad == '%' else ' '}{_UNIDAD_ESCRITA.get(unidad, unidad)}"


def _piezas(resto: str) -> list:
    texto = re.sub(r"\b([csp])\s*/\s*(?=[a-zñ])", r"\1/ ", sin_tildes(resto))
    texto = re.sub(r"\b([cj]) y ([vq])\b", r"\1y\2", texto)       # los rellenos de las pastas: "J Y Q"
    texto = re.sub(r"(?<![csp])/|(?<=[a-zñ]{2})/", " ", texto)
    texto = re.sub(r"(?<=\d)\s+%", "%", texto)
    texto = re.sub(r"((?<=\d)(?:[.,](?=\d)|%))|[^\wñ\s/+&]", lambda m: m.group(1) or ("" if m.group(0) == "'" else " "), texto)
    return [p for p in texto.replace("&", " y ").replace("+", " ").split() if p != "/"]


def palabras_del_nombre(resto: str) -> list:
    """Las palabras de un nombre sin sus medidas, separando lo que viene
    pegado con barras y puntos ("AJO/AHU/PIC." -> ajo, ahu, pic). La
    abreviatura "C/" o "S/" queda como "c/" y "s/". La cerveza "0%" es la
    "cero"."""
    return ["cero" if p in ("0", "0%") else p for p in _piezas(resto)]


def _palabra_hablada(palabra: str, deletrear: bool = True) -> str:
    if re.fullmatch(_NUMERO + "%?", palabra):
        if not deletrear:
            return palabra.replace(".", ",")
        numero = palabra.rstrip("%")
        dicho = medida_hablada(_suelta(numero)) if numero != "0" else "cero"
        return dicho + (" por ciento" if palabra.endswith("%") else "")
    if any(c.isdigit() for c in palabra):          # "H2O", "BX7": todo junto, una voz lo lee mal
        return " ".join(entero_en_palabras(int(p)) if p.isdigit() else " ".join(p.upper())
                        for p in re.findall(r"\d+|[^\d]+", palabra)) if deletrear else palabra.upper()
    if palabra in ABREVIATURAS:
        return ABREVIATURAS[palabra]
    if palabra in _CON_TILDE:
        return _CON_TILDE[palabra]
    if re.search(r"[a-z]{2}(c|s)ion$", palabra):
        return palabra[:-2] + "ón"
    if palabra in _SIGLAS or (_RE_SIGLA.match(palabra) and palabra not in ("y", "x")):
        return (" " if deletrear else "").join(palabra.upper())
    return palabra


def palabras_habladas(texto: str, deletrear: bool = True) -> str:
    """Un texto de la lista (un rubro, el nombre sin medidas) como se dice:
    "ALMACEN" -> "almacén". Una sigla se deletrea ("K B") solo para la voz."""
    dicho = " ".join(_palabra_hablada(p, deletrear) for p in _piezas(texto))
    return re.sub(r"\bsin sin TACC\b", "sin TACC", dicho)


def es_del_nombre(medida: tuple) -> bool:
    """¿Es un número del nombre y no un tamaño? El de "9 DE ORO" o "MACH 3
    REP." (sin unidad), y el del alcohol "70%"."""
    return medida[0] in (SUELTA, "%")


def _partes_del_nombre(nombre: str) -> tuple:
    """(medidas, resto) para decirlo: el tamaño va al final, pero un número
    que es del nombre se queda donde está."""
    nombre = _RE_NUMERO.sub("NUMERO ", nombre or "")
    return separar_medidas(nombre, [x for x in separar_medidas(nombre)[0] if es_del_nombre(x)])


def nombre_hablado(nombre: str) -> str:
    """"NATURA MAYO 475G." -> "Natura mayonesa, cuatrocientos setenta y cinco
    gramos". Nunca devuelve vacío: ante un nombre raro, dice lo que hay."""
    medidas, resto = _partes_del_nombre(nombre)
    texto = palabras_habladas(resto)
    dichas = [medida_hablada(m) for m in medidas]
    completo = ", ".join(p for p in (texto, *dichas) if p) or (nombre or "").strip().lower()
    return completo[:1].upper() + completo[1:]


# --------------------------------------------------------------------- #
# La misma frase, para la voz y para la pantalla
# --------------------------------------------------------------------- #

# Lo que se dice de una forma y se lee de otra (un importe, un tamaño) va
# adentro de la frase de las dos, entre marcas que ningún teclado escribe. Al
# final sale una para la voz y otra para la pantalla: como se armaron juntas,
# no pueden decir números distintos.
_LAS_DOS = re.compile("\ue000([^\ue001]*)\ue001([^\ue002]*)\ue002")


def _las_dos(escrito: str, dicho: str) -> str:
    return dicho if escrito == dicho else f"\ue000{escrito}\ue001{dicho}\ue002"


def _con_mayuscula(frase: str) -> str:
    return frase[:1].upper() + frase[1:]


def para_la_voz(frase: str) -> str:
    return _con_mayuscula(_LAS_DOS.sub(r"\2", frase))


def para_la_pantalla(frase: str) -> str:
    return _con_mayuscula(_LAS_DOS.sub(r"\1", frase))


def numero_en_cifras(valor: float, decimales: int = 2) -> str:
    texto = f"{round(float(valor), decimales) + 0.0:.{decimales}f}"
    return (texto.rstrip("0").rstrip(".") if "." in texto else texto).replace(".", ",")


def entero_en_cifras(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def pesos_en_cifras(valor: float) -> str:
    """"$ 4.600", o "$ 2.450,50" si tiene centavos: igual que en la app."""
    valor = round(float(valor or 0), 2)
    texto = f"{abs(valor):,.2f}".replace(",", "#").replace(".", ",").replace("#", ".")
    return ("-" if valor < 0 else "") + "$ " + texto.removesuffix(",00")


def porcentaje_en_cifras(valor: float) -> str:
    return numero_en_cifras(valor) + " %"


def cantidad_en_cifras(n: int, singular: str = "unidad", plural: str = "unidades") -> str:
    return f"{entero_en_cifras(n)} {singular if abs(int(n)) == 1 else plural}"


def nombre_en_cifras(nombre: str) -> str:
    """"NATURA MAYO 475G." -> "Natura mayonesa, 475 g". Uno con minúsculas lo
    escribió una persona: ya se lee bien como está."""
    if any(c.islower() for c in nombre or ""):
        return nombre.strip()
    medidas, resto = _partes_del_nombre(nombre)
    partes = [palabras_habladas(resto, deletrear=False), *map(medida_corta, medidas)]
    return _con_mayuscula(", ".join(p for p in partes if p) or (nombre or "").strip())


def pesos_en_frase(valor: float) -> str:
    return _las_dos(pesos_en_cifras(valor), pesos_en_palabras(valor))


def porcentaje_en_frase(valor: float) -> str:
    return _las_dos(porcentaje_en_cifras(valor), porcentaje_en_palabras(valor))


def numero_en_frase(valor: float, decimales: int = 2) -> str:
    return _las_dos(numero_en_cifras(valor, decimales), numero_en_palabras(valor, decimales))


def entero_en_frase(n: int, genero: str = "uno") -> str:
    return _las_dos(entero_en_cifras(n), entero_en_palabras(n, genero))


def cantidad_en_frase(n: int, singular: str = "unidad", plural: str = "unidades", femenino: bool = True) -> str:
    return _las_dos(cantidad_en_cifras(n, singular, plural), cantidad_en_palabras(n, singular, plural, femenino))


def fecha_en_frase(dia: date, hoy: date = None) -> str:
    dicha = fecha_en_palabras(dia, hoy)
    con_el_ano = f" de {dia.year}" if dicha.count(" de ") > 1 else ""
    return _las_dos(f"{dia.day} de {MESES[dia.month - 1]}{con_el_ano}", dicha)


def nombre_en_frase(nombre: str) -> str:
    return _las_dos(nombre_en_cifras(nombre), nombre_hablado(nombre))


def palabras_en_frase(texto: str) -> str:
    return _las_dos(palabras_habladas(texto, deletrear=False), palabras_habladas(texto))


def familia_en_frase(nombre: str, dejar=()) -> str:
    """El nombre sin sus medidas: "NATURA MAYO 475G." -> "Natura mayonesa".
    `dejar`: los números que son del nombre (el 3 de "MACH 3 REP. 2U.")."""
    resto = separar_medidas(_RE_NUMERO.sub("NUMERO ", nombre or ""), dejar)[1]
    return _las_dos(_con_mayuscula(palabras_habladas(resto, deletrear=False)), _con_mayuscula(palabras_habladas(resto)))


def medida_en_frase(medida: tuple, con_unidad: bool = True) -> str:
    corta = medida_corta(medida)
    if not con_unidad and not isinstance(medida[1], str):
        corta = numero_en_cifras(medida[1], 3)
    return _las_dos(corta, medida_hablada(medida, con_unidad))

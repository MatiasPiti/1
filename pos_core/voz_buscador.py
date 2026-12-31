"""Encontrar de qué producto (o filtro) habla Leo, sin que diga el nombre exacto.

"la mayonesa natura de medio kilo" contra una lista donde ese producto se llama
"NATURA MAYO 475G.". Se hace en dos pasos, y ninguno adivina:

1. `Indice.candidatas()` elige los nombres MÁS PARECIDOS a lo que dijo (hasta
   40). Aguanta abreviaturas ("MAYO", "DEO."), medidas dichas de cualquier forma,
   plurales, y marcas mal escuchadas por el celular ("jelmans" -> HELLMANN'S).
   Esa lista de nombres, y nada más, es lo que ve la IA: ella solo puede
   contestar con un número de la lista.
2. `Indice.aclarar()` decide si con lo que dijo ALCANZA para saber cuál es. No lo
   decide la IA: si entra más de un producto (la Natura viene de 118, 237, 475 y
   950 g y no dijo el tamaño), hay que preguntarle.

Un "nombre" acá puede ser varios productos: en Otter cada código de barras es un
producto suelto, y "SAPHIRUS TEXTIL 250ML." son 53. Se juntan por nombre, porque
para Leo son uno solo.

El índice se arma con los nombres de la base y se guarda en memoria: se rehace
solo cuando cambia algún nombre (alta, baja o cambio de nombre).
"""

import difflib
import itertools
import math
import re
import threading
from dataclasses import dataclass, field, replace

from pos_core import voz_texto as vt
from pos_core.db import get_connection

MAX_CANDIDATAS = 40
MAX_FILTROS = 8

# Lo que no ayuda a saber de qué producto habla: artículos, y las palabras con
# las que se pregunta. (Un producto que se llama SOLO con palabras de estas las
# conserva: "LA PROVIDENCIA" no pierde nada, "LOS DOS" no queda vacío.)
VACIAS = frozenset(vt.sin_tildes(
    "el la los las lo un una unos unas de del al a en con para por y o u e and que cual cuales como cuanto cuanta cuantos "
    "cuantas cuando donde quien es son esta estan este esta estos estas ese esa esos esas eso esto aquel aquella me te "
    "se le les nos mi mis tu tus su sus si no ya muy mas menos sale salen salia vale valen valia cuesta cuestan costaba "
    "sabes saber quiero queria querria quisiera necesito decime decir decirme decis dame deci dice digame digas diria "
    "dirias pasame pasa mostrame mostra ver veo fijate averigua gracias ok "
    "mira buscame busca contame conta averiguame tengo tenemos tenes tiene tienen hay habia queda quedan quedaron vendo "
    "vendemos vende venden precio precios preciol costo costos ganancia ganancias margen iva stock cantidad unidades "
    "producto productos articulo articulos cosa cosas marca codigo favor porfa hola che bueno dale eh ah mmm ahora hoy "
    "ayer final plata pesos peso otter aca ahi alla tambien ademas entonces porque pero tipo tamaño tamano tamaños "
    "medida gano gana ganamos dejo deja deje oferta ofertas alerta vence vencen vencimiento vencimientos rubro "
    "proveedor subrubro movimientos movimiento informacion info dato datos todo toda todos todas grupo "
    "grupos otro otra otros otras mismo misma vez comun normalito gustaria podes podrias puedo puede local deposito "
    "depositos salir cuestame estaria estarian seria serian anda andan va van fue estar hace").split())
# Dos que además son parte de un nombre: "GREEN HILLS TE", "KINDER BUENO". En la
# lista lo son siempre; en lo que dijo Leo, según cómo lo dijo.
_TAMBIEN_NOMBRE = frozenset(("te", "bueno"))
_HABLA_DEL_TE = re.compile(r"\bté\b|\btés\b|\b(?:el|un|los|unos|de|del|al|algun|algún) tes?\b")
# "Tres alfajores": cuántos, no de qué tamaño. ("De 4 quesos" sí es el nombre.)
_CUANTOS = re.compile(r"(?<!\bde )(?<!\bx )(?<!\bpor )\b\d{1,2} (?=([a-zñ]{3,}s)\b)")

# Tamaños dichos con palabras: -1 chico, 0 mediano, 1 grande.
RELATIVAS = {}
for _palabra in ("chico chica chicos chicas chiquito chiquita chiquitos chiquitas pequeño pequeña pequeños pequeñas "
                 "chiquitin chiquitina chicazo menor individual").split():
    RELATIVAS[_palabra] = -1
for _palabra in "mediano mediana medianos medianas intermedio intermedia".split():
    RELATIVAS[_palabra] = 0
for _palabra in ("grande grandes grandote grandota grandotes grandotas grandecito grandecita gigante familiar "
                 "mayor").split():
    RELATIVAS[_palabra] = 1

# Palabras que dicen QUÉ es y no de qué marca. Una frase con estas solas ("la
# yerba de medio kilo") no alcanza para saber cuál: en la lista muchos están nada
# más que por la marca ("PLAYADITO 500G."), y el único que dice "YERBA" no tiene
# por qué ser el que busca.
_CLASES = (
    "aceite aceitunas aderezo agua ajo alcohol alfajor alfajores algodon arroz arvejas atun avena azucar bebida bizcochos "
    "bombones budin cafe caballa cacao caldo caldito canela caramelo carne cereal cerveza chicle chocolate chocolatada "
    "choclo chupetin crema dulce durazno edulcorante empanadas energizante espumante fernet fiambre fideo flan fosforos "
    "fruta frutilla galleta galletita garbanzos gaseosa gelatina golosina gomitas grisines hamburguesa harina helado hielo "
    "huevo jamon jugo ketchup leche lentejas levadura licor limon maicena maiz mani manteca margarina mate mayonesa "
    "mermelada miel milanesa mostaza ñoquis oregano paleta pan panceta papas pasta pastas pate pescado picadillo pickles "
    "pimenton pimienta pizza pochoclo polenta pollo porotos postre prepizza pure queso ravioles ricota rallado sal salame "
    "salchicha salsa sardinas semillas snack soda soja sopa tabaco tallarines tapas te tomate tostadas turron vainillas "
    "vinagre vino vodka whisky yerba yogur yogurt "
    "aromatizante balde bolsa bolsita broches cepillo cera desengrasante desinfectante desodorante detergente enjuague "
    "escoba escobillon esponja espirales guantes higienico insecticida jabon lavandina limpiador limpiavidrios papel "
    "perfumina quitamanchas rejilla repasador repelente rollo sahumerio secador servilletas suavizante toalla toallitas "
    "trapo vela filtro "
    "acondicionador afeitadora champu shampoo colonia cotonetes hisopos curitas maquinita pañales pañuelos pañuelitos "
    "perfume preservativos protectores talco tampones tintura "
    "cigarrillo pucho encendedor carga pila foco foquito lampara lamparita figuritas "
    "lata latita botella frasco paquete sachet pote sobre barra repuesto aerosol gel liquido polvo pack descartable "
    "retornable "
    "blanco negro rojo verde azul amarillo tinto rosado light clasico original salado suave natural integral saborizada "
    "cocina baño ropa piso vidrios auto familiar economico caja cajita")

# De esas, las que dicen en qué viene: "la caja de fósforos" busca fósforos.
_ENVASES = frozenset("lata latita botella frasco paquete sachet pote sobre barra pack caja cajita bolsa bolsita".split())

_RE_SUPERLATIVO = re.compile(r"\b(?:mas|la mas|el mas) (chic\w+|pequeñ\w+|grand\w+)\b")

PARECIDO_MINIMO = 0.7
# "¿QUÉ sabores hay?" no es la marca QUESABORES, ni "casi NO queda", CASINO, ni
# "¿a cuánto la COMPRO?", COM PRO.
_NO_SE_PEGAN = frozenset(("que", "mas", "no", "si", "compro"))


# --------------------------------------------------------------------- #
# Parecido entre palabras
# --------------------------------------------------------------------- #

_SONIDOS = tuple((re.compile(p), r) for p, r in (
    (r"^s(?=[bcdfgklmnpqrtv])", "es"),      # "smuggler" -> "esmuggler"
    (r"sch|sh|ch", "C"),                     # "shampoo" y "champu"
    (r"ph", "f"), (r"ght", "t"), (r"th", "t"), (r"ck", "k"),
    (r"oo|ou", "u"), (r"oa|ow", "o"), (r"ee|ea(?=[^aeiou]*$)", "i"),
    (r"a[iy](?=[^aeiou]|$)|ey(?=[^aeiou]|$)", "ei"),     # "lays" -> "leis"
    (r"(?:ll|y)(?=[aeiou])", "Y"), (r"y", "i"),          # en "hellmanns" y "bull" no es una elle
    (r"qu(?=[ei])", "k"), (r"gu(?=[ei])", "G"), (r"g(?=[ei])", "j"), (r"c(?=[ei])", "s"),
    (r"[cq]", "k"), (r"z", "s"), (r"v", "b"), (r"w", "u"), (r"x", "ks"), (r"G", "g"), (r"h", ""),
    (r"(.)\1+", r"\1"), (r"n(?=[bp])", "m"),
))


def sonido(palabra: str) -> str:
    """Cómo suena, más o menos, en el oído de acá: "hellmanns" y "elmans" dan
    lo mismo. Sirve para lo que el celular escribió como lo escuchó."""
    for patron, reemplazo in _SONIDOS:
        palabra = patron.sub(reemplazo, palabra)
    return palabra


def _raiz(palabra: str) -> str:
    """Sin plural ni género: "amarillos" y "amarilla" -> "amarill"."""
    if len(palabra) > 4 and palabra.endswith("es") and palabra[-3] not in "aeiou":
        palabra = palabra[:-2]
    elif len(palabra) > 3 and palabra.endswith("s"):
        palabra = palabra[:-1]
    return palabra[:-1] if len(palabra) > 4 and palabra[-1] in "ao" else palabra


def _oida(palabra: str) -> tuple:
    """(palabra, raíz, sonido): lo que se compara. De las de la lista se
    calcula una sola vez, que es lo que hace rápida la búsqueda."""
    raiz = _raiz(palabra)
    return palabra, raiz, sonido(raiz)


_RAICES_DE_CLASE = frozenset(_raiz(vt.sin_tildes(p)) for p in _CLASES.split())


def parecido(dicha: str, escrita: str, abreviada: bool = False) -> float:
    """0 a 1. `abreviada`: la de la lista está cortada con un punto ("HAMB.")."""
    return _parecido(_oida(dicha), _oida(escrita), abreviada)


def _parecido(una: tuple, otra: tuple, abreviada: bool) -> float:
    (dicha, a, sa), (escrita, b, sb) = una, otra
    if dicha == escrita:
        return 1.0
    corto = min(len(dicha), len(escrita))
    if corto < 2 or any(c.isdigit() for c in dicha + escrita):
        return 0.0
    if a == b and corto > 2:
        return 0.97
    if dicha.startswith(escrita) and (len(escrita) >= 4 or (abreviada and len(escrita) >= 2)):
        return 0.9
    if len(dicha) >= 4 and escrita.startswith(dicha):
        return 0.86
    if sa == sb and corto > 2:
        return 0.93
    if min(len(sa), len(sb)) < 4 or abs(len(sa) - len(sb)) > 3:
        return 0.0
    comparador = difflib.SequenceMatcher(None, sa, sb, autojunk=False)
    if comparador.real_quick_ratio() < 0.76 or comparador.quick_ratio() < 0.76:
        return 0.0
    r = comparador.ratio()
    return 0.92 * r if r >= 0.76 else 0.0


# --------------------------------------------------------------------- #
# Un nombre de la lista y una mención de Leo
# --------------------------------------------------------------------- #

@dataclass(frozen=True)
class Entrada:
    """Un nombre de la lista (un producto, o varios códigos con el mismo
    nombre) o un filtro guardado."""
    nombre: str
    clave: str                       # el nombre normalizado: la identidad
    codigos: tuple                   # vacío en un filtro
    rubro: str
    palabras: tuple
    cortadas: frozenset              # las que están abreviadas
    medidas: tuple
    todas: tuple                     # con las que se saltean: el "o" de "BON O BON", el "no" de "NO RAYA"
    base: tuple = field(default=())  # las palabras ordenadas: la "familia"

    @property
    def es_filtro(self) -> bool:
        return not self.codigos


def _las_que_dicen(todas: tuple) -> tuple:
    return tuple(p for p in todas if (p not in VACIAS or p in _TAMBIEN_NOMBRE) and p.strip("/")) or todas


def _entrada(nombre: str, codigos: tuple = (), rubro: str = "") -> Entrada:
    medidas, resto = vt.separar_medidas(vt.nombre_a_cifras(nombre))
    todas = tuple(vt.palabras_del_nombre(resto))
    palabras = _las_que_dicen(todas)
    cortadas = {p for p in re.findall(r"([a-zñ]{2,})\.", vt.sin_tildes(nombre)) if p != "gas"}      # "H2O SIN GAS."
    cortadas |= {p for p in palabras if p in vt.ABREVIATURAS}
    return Entrada(nombre=nombre, clave=" ".join(vt.sin_tildes(nombre).split()), codigos=tuple(codigos), rubro=rubro or "",
                   palabras=palabras, cortadas=frozenset(cortadas & set(palabras)), medidas=medidas, todas=todas,
                   base=tuple(sorted(palabras)))


def _con_la_marca_junta(e: Entrada, enteras: dict) -> Entrada:
    """"PACHA MAMA TABACO" y "PACHAMAMA TABACO" se escuchan igual: si la marca
    está entera en otro nombre, acá también. (Dos productos así se preguntan.)"""
    for i, (una, otra) in enumerate(zip(e.todas, e.todas[1:])):
        entera = enteras.get(sonido(_raiz(una + otra)))
        if entera and not e.cortadas & {una, otra}:
            todas = (*e.todas[:i], entera, *e.todas[i + 2:])
            palabras = _las_que_dicen(todas)
            return _con_la_marca_junta(replace(e, todas=todas, palabras=palabras, base=tuple(sorted(palabras))), enteras)
    return e


@dataclass(frozen=True)
class Mencion:
    """Lo que dijo Leo para nombrar un producto, ya separado."""
    texto: str
    palabras: tuple                  # sin artículos ni palabras de preguntar
    medidas: tuple
    relativa: int = None             # -1 chica, 0 mediana, 1 grande
    superlativa: bool = False        # "la MÁS grande"
    cuantas: tuple = ()              # "DOS cocas": un número que no es del nombre ni un tamaño

    @property
    def vacia(self) -> bool:
        return not self.palabras and not self.medidas and self.relativa is None

    @property
    def clave(self) -> str:
        """Para los apodos: las mismas palabras en otro orden son el mismo."""
        medidas = [f"{v}{u}" if isinstance(v, str) else f"{v:g}{u}" for u, v in self.medidas]
        return " ".join(sorted(self.palabras) + sorted(medidas))


def mencion(texto: str) -> Mencion:
    cifras = vt.frase_a_cifras(texto)
    cifras = re.sub(r"\b\d+(?:[.,]\d+)?\s*(?:pesos|mangos|lucas)\b", " ", cifras)     # plata, no tamaño
    cifras = _CUANTOS.sub(lambda m: m.group(0) if m.group(1) in vt.UNIDADES else "", cifras)
    medidas, resto = vt.separar_medidas(cifras)
    superlativo = _RE_SUPERLATIVO.search(resto)
    todas = ["te" if p == "tes" else p for p in vt.palabras_del_nombre(resto)]
    del_te = bool(_HABLA_DEL_TE.search((texto or "").lower()))
    # "Kinder BUENO" es el nombre; "bueno, la coca" y "a ver bueno la coca", no.
    palabras = [p for i, p in enumerate(todas) if p not in VACIAS or (p == "te" and del_te)
                or (p == "bueno" and i and todas[i - 1] not in VACIAS)]
    relativas = [RELATIVAS[p] for p in palabras if p in RELATIVAS]
    # "9 de oro" no son nueve: una cantidad va pegada al nombre ("2 cocas", "2 de las cocas").
    cuantas = re.search(rf"(?<![\d.,/])\b(\d{{1,2}}) (?:de (?:la|las|el|los) )?{re.escape(palabras[0])}\b", cifras) if palabras else None
    return Mencion(texto=texto, palabras=tuple(dict.fromkeys(palabras)), medidas=medidas,
                   relativa=relativas[-1] if relativas else None, superlativa=bool(superlativo),
                   cuantas=((vt.SUELTA, float(cuantas.group(1))),) if cuantas else ())


def es_clase(palabra: str) -> bool:
    return _raiz(palabra) in _RAICES_DE_CLASE


def solo_la_clase(m: Mencion) -> bool:
    """¿Dijo solo QUÉ es ("la yerba", "el papel higiénico") y ninguna marca?"""
    nombres = [p for p in m.palabras if p not in RELATIVAS]
    return bool(nombres) and all(es_clase(p) for p in nombres)


def lo_que_nombra(m: Mencion) -> list:
    """Las palabras que dicen qué producto es: sin "grande" y, si dijo algo
    más, sin el envase."""
    nombres = [p for p in m.palabras if p not in RELATIVAS]
    return [p for p in nombres if p not in _ENVASES] or nombres


# Cómo queda la medida que dijo Leo contra la de un producto.
IGUAL, NO_DICHA, SIN_DATO, DISTINTA = "igual", "no_dicha", "sin_dato", "distinta"


def medida_de(m: Mencion, e: Entrada) -> str:
    if not m.medidas:
        return NO_DICHA
    if any(vt.misma_medida(d, x) for d in m.medidas for x in e.medidas):
        return IGUAL
    return DISTINTA if e.medidas else SIN_DATO


def en_comun(entradas: list) -> set:
    """Los tamaños que tienen todas: no sirven para elegir entre ellas."""
    return set.intersection(*(set(e.medidas) for e in entradas))


def _cuantas_tiene(m: Mencion, e: Entrada) -> int:
    """De los tamaños que dijo, cuántos tiene. "El repuesto mach TRES de DOS"
    es el que tiene los dos, y no cualquiera con un tres."""
    dichas = [d for d in m.medidas if d not in m.cuantas] or m.medidas
    return sum(any(vt.misma_medida(d, x) for x in e.medidas) for d in dichas)


def le_falta(m: Mencion, entradas: list) -> list:
    """Los tamaños que dijo y no tiene ninguna: "el de 90 metros POR CUATRO",
    "el nivea SIETE en uno" (y está el cinco en uno)."""
    tienen = {x for e in entradas for x in e.medidas}
    return [d for d in m.medidas if d not in m.cuantas and not any(vt.misma_medida(d, x) for x in tienen)]


def tiene_las_medidas(m: Mencion, e: Entrada) -> bool:
    """¿Tiene TODAS las que dijo?"""
    return not le_falta(m, [e])


def dijo_cuantas(texto: str, e: Entrada) -> bool:
    """"Dos cocas de litro y medio", "tres natura de 475". Un número que es del
    nombre ("9 DE ORO") o del tamaño no cuenta."""
    for m in re.finditer(r"(?<!\bx )(?<!\bpor )(?<![\d.,/])\b(\d{1,2}) (?=([a-zñ]{2,}))", vt.frase_a_cifras(texto or "")):
        numero, sigue = int(m.group(1)), m.group(2)
        if numero > 1 and sigue not in vt.UNIDADES and not re.search(rf"(?<![\d.,]){numero}(?![.,]?\d)", e.nombre) \
                and not any(vt.misma_medida((vt.SUELTA, float(numero)), x) for x in e.medidas):
            return True
    return False


def casi_mide(m: Mencion, e: Entrada) -> bool:
    """"Medio kilo" y viene de 475 gramos, "de litro" y viene de 900: se le
    dice así, pero hay que preguntar."""
    for unidad, dicha in m.medidas:
        for otra, tiene in e.medidas:
            if isinstance(dicha, str) or isinstance(tiene, str) or unidad not in (vt.SUELTA, otra) or not tiene or not dicha:
                continue
            if min(dicha, tiene) / max(dicha, tiene) >= 0.88:
                return True
    return False


# --------------------------------------------------------------------- #
# El índice
# --------------------------------------------------------------------- #

class Indice:
    """Los nombres de la lista, preparados para buscar. No cambia una vez
    armado: con un nombre nuevo se arma otro."""

    def __init__(self, entradas: list):
        self._enteras = {sonido(_raiz(p)): p for e in entradas for p in e.palabras if len(p) >= 6 and p.isalpha()}
        self.entradas = [_con_la_marca_junta(e, self._enteras) for e in entradas]
        self.por_clave = {e.clave: e for e in self.entradas}
        self.por_codigo = {c: e for e in self.entradas for c in e.codigos}
        self._familias, self._con_palabra, self._cortadas = {}, {}, set()
        for e in self.entradas:
            self._familias.setdefault(e.base, []).append(e)
            for p in set(e.palabras):
                self._con_palabra.setdefault(p, []).append(e)
            self._cortadas |= e.cortadas
        # Lo que quiere decir cada abreviatura: "ddl" se encuentra con "dulce"
        # y con "leche". La que no se sabe se encuentra por cómo empieza.
        self._vocabulario = [(_oida(p), p in self._cortadas and p not in vt.ABREVIATURAS,
                              [_oida(x) for x in vt.sin_tildes(vt.ABREVIATURAS.get(p, "")).split() if x not in VACIAS])
                             for p in self._con_palabra]
        # Cómo suenan pegadas las marcas de más de una palabra: "bonobon", "redbull".
        self._pegadas = {}
        for e in self.entradas:
            marca = tuple(itertools.dropwhile(lambda p: p in VACIAS, e.todas))       # el nombre empieza con la marca
            for tramo in {marca[:2], marca[:3]}:
                junta = "".join(tramo)
                if len(tramo) > 1 and len(junta) >= 6 and junta.isalpha() and min(len(tramo[0]), len(tramo[-1])) > 1 \
                        and not e.cortadas & set(tramo) and sonido(_raiz(junta)) not in self._enteras:
                    self._pegadas.setdefault(sonido(_raiz(junta)), " ".join(tramo))
        self._memoria = {}
        self._candado = threading.Lock()

    # -- palabras ------------------------------------------------------- #

    def como_en_la_lista(self, texto: str) -> str:
        """El celular pega o separa las marcas como le parece: "bonobon" es BON
        O BON, y "rosa monte", ROSAMONTE. Solo si suena igual, entera."""
        partes = re.split(r"([^\W\d_]+)", texto or "")         # en las impares, las palabras
        planas = [vt.sin_tildes(p) for p in partes]
        i = 1
        while i < len(partes):
            dos = planas[i:i + 3:2]
            entera = self._enteras.get(sonido(_raiz("".join(dos)))) if len(dos) == 2 and partes[i + 1] == " " else None
            if entera and not _NO_SE_PEGAN & set(dos):
                partes[i:i + 3], planas[i:i + 3] = [entera], [entera]
            elif len(planas[i]) >= 6 and planas[i] not in VACIAS | _NO_SE_PEGAN:
                partes[i] = self._pegadas.get(sonido(_raiz(planas[i])), partes[i])
            i += 2
        return "".join(partes)

    def _parecidas(self, dicha: str) -> dict:
        """{palabra de la lista: parecido} para una palabra dicha."""
        with self._candado:
            if dicha in self._memoria:
                return self._memoria[dicha]
        salida, oida = {}, _oida(dicha)
        for escrita, cortada, enteras in self._vocabulario:
            valor = _parecido(oida, escrita, cortada)
            for entera in enteras:
                valor = max(valor, 0.98 * _parecido(oida, entera, False))
            if valor >= PARECIDO_MINIMO:
                salida[escrita[0]] = valor
        with self._candado:
            if len(self._memoria) > 4000:
                self._memoria.clear()
            self._memoria[dicha] = salida
        return salida

    def _peso(self, palabra: str) -> float:
        """Cuánto dice una palabra: "SAPHIRUS" mucho, "LATA" poco."""
        return math.log((len(self.entradas) + 1) / (len(self._con_palabra.get(palabra, ())) + 0.5))

    def con_palabra(self, palabra: str) -> list:
        """Los nombres que tienen esa palabra, escrita así."""
        return self._con_palabra.get(palabra, [])

    def cuantas_tienen(self, dicha: str) -> int:
        """En cuántos nombres está esa palabra (con la que más se le parece)."""
        parecidas = self._parecidas(dicha)
        tope = max(parecidas.values(), default=0)
        return sum(len(self._con_palabra[x]) for x, v in parecidas.items() if v == tope)

    def cubre(self, m: Mencion, e: Entrada) -> dict:
        """Qué palabras de lo que dijo Leo están en este nombre, y qué tan
        bien: {palabra dicha: parecido}."""
        salida = {}
        for p in m.palabras:
            valor = max((self._parecidas(p).get(x, 0) for x in e.palabras), default=0)
            if valor:
                salida[p] = valor
        return salida

    def empareja(self, m: Mencion, e: Entrada) -> dict:
        """{palabra dicha: la del nombre a la que corresponde}."""
        salida = {}
        for p in m.palabras:
            parecidas = self._parecidas(p)
            mejor = max(e.palabras, key=lambda x: parecidas.get(x, 0), default=None)
            if mejor is not None and parecidas.get(mejor, 0):
                salida[p] = mejor
        return salida

    def dice_todo(self, m: Mencion, e: Entrada) -> bool:
        """¿Dijo el nombre completo, sin que falte ni sobre nada?"""
        return not self._sobra(m, e) and not self._sin_explicar(m, e)

    def _sobra(self, m: Mencion, e: Entrada) -> frozenset:
        """Lo que el nombre tiene y Leo no dijo (palabras y medidas). Cada
        palabra que dijo vale por una sola del nombre: "boxer" no es también
        el "BOX" de "BOXER BOX"."""
        dichas = set()
        for p in m.palabras:
            parecidas = self._parecidas(p)
            mejor = max((parecidas.get(x, 0) for x in e.palabras), default=0)
            dichas |= {x for x in e.palabras if mejor and parecidas.get(x, 0) == mejor}
        sobran = set(e.palabras) - dichas
        return frozenset(sobran | {x for x in e.medidas if not any(vt.misma_medida(d, x) for d in m.medidas)})

    # -- buscar --------------------------------------------------------- #

    def puntuar(self, m: Mencion) -> list:
        """[(puntaje, entrada)] de las que tienen algo de lo que dijo, de la
        más parecida a la menos."""
        puntos = {}
        for dicha in m.palabras:
            mejor, parecidas = {}, self._parecidas(dicha)
            if not parecidas:
                continue
            # Pesa lo que dice la palabra que MÁS se le parece: "natura" no
            # puede traer antes a "NATURALES" (que es más rara) que a NATURA.
            # Y "grande" o "chica" casi siempre es el tamaño y no el nombre.
            tope = max(parecidas.values())
            peso = max(self._peso(x) for x, v in parecidas.items() if v == tope) * (0.3 if dicha in RELATIVAS else 1)
            for escrita, valor in parecidas.items():
                suma = valor * valor * peso
                for e in self._con_palabra[escrita]:
                    if suma > mejor.get(e.clave, 0):
                        mejor[e.clave] = suma
            for clave, suma in mejor.items():
                puntos[clave] = puntos.get(clave, 0) + suma
        if not puntos and m.medidas and not m.palabras:
            puntos = {e.clave: 0.01 for e in self.entradas if medida_de(m, e) == IGUAL}
        salida = []
        for clave, suma in puntos.items():
            e = self.por_clave[clave]
            estado = medida_de(m, e)
            suma += {IGUAL: 2.5, DISTINTA: -1.0}.get(estado, 0)
            salida.append((suma / (1 + 0.04 * len(self._sobra(m, e))), e))
        salida.sort(key=lambda x: (-x[0], x[1].nombre))
        return salida

    def candidatas(self, menciones: list, primero: list = (), limite: int = MAX_CANDIDATAS) -> list:
        """Los nombres para mostrarle a la IA. `primero` van siempre (el
        producto del que venían hablando y sus tamaños, las opciones de la
        pregunta que quedó abierta); después, lo más parecido a cada una de
        las `menciones` (lo que escuchó el celular y sus alternativas)."""
        salida = {e.clave: e for e in primero}
        listas = [self.puntuar(m) for m in menciones if not m.vacia]
        # De a una de cada lista: la segunda opción del reconocimiento también
        # tiene su lugar, sin sacarle el suyo a la primera.
        for i in range(max((len(x) for x in listas), default=0)):
            for lista in listas:
                if i < len(lista) and len(salida) < limite:
                    salida.setdefault(lista[i][1].clave, lista[i][1])
            if len(salida) >= limite:
                break
        return list(salida.values())

    def familia(self, e: Entrada) -> list:
        """El mismo producto en todos sus tamaños, del más chico al más grande."""
        return sorted(self._familias.get(e.base, [e]), key=orden_de_medida)

    # -- ¿alcanza con lo que dijo? ---------------------------------------- #

    def aclarar(self, m: Mencion, elegidas: list) -> list:
        """De las que eligió la IA, las que de verdad entran en lo que dijo.
        Una sola: está claro. Más de una: hay que preguntar.

        - Un tamaño que no dijo se pregunta SIEMPRE, por más que la IA haya
          elegido uno (nadie puede saberlo).
        - Si la IA eligió uno solo, entran también los nombres que tienen lo
          que dijo tan bien como ese, y los que lo tienen MEJOR: si la IA y la
          lista no coinciden, se pregunta. Si ya eligió varios, vio la duda
          ella misma y las opciones son las suyas.
        - Uno "pelado" le gana al que agrega algo que Leo no dijo ("coca cola"
          no es "coca cola zero"). Si lo que agrega es solo el tamaño, no: ahí
          gana únicamente si dijo el nombre completo.
        - Si dijo algo que no está en el nombre ("el papel higiénico Family"),
          la IA lo entendió por lo que quiere decir y se respeta.
        - Un tamaño que no hay ("medio kilo", y viene de 475 g) deja las que
          andan cerca. Que no es el que dijo se lo avisa quien pregunta.

        Lo que eligió la IA nunca se cambia por otra cosa en silencio: a lo
        sumo se pregunta entre las dos."""
        grupo = {e.clave: e for e in elegidas}
        propuestas = set(grupo)
        for e in (elegidas if len(elegidas) == 1 else ()):
            propias, estado, explicado = self.cubre(m, e), medida_de(m, e), not self._sin_explicar(m, e)
            parecidas = {x.clave: x for p in m.palabras for w in self._parecidas(p) for x in self._con_palabra[w]}
            for otra in parecidas.values():
                suyas = self.cubre(m, otra)
                if not _alcanza(medida_de(m, otra), estado) or any(suyas.get(p, 0) < v - 0.06 for p, v in propias.items()):
                    continue
                if len(suyas) > len(propias) or (explicado and propias):
                    grupo.setdefault(otra.clave, otra)
        for e in list(grupo.values()):
            for hermana in self._familias.get(e.base, ()):
                if _alcanza(medida_de(m, hermana), medida_de(m, e)):
                    grupo.setdefault(hermana.clave, hermana)
        entradas = list(grupo.values())
        # La medida que dijo manda sobre las que no la tienen.
        tope = max((_cuantas_tiene(m, e) for e in entradas), default=0)
        if tope:
            entradas = [e for e in entradas if _cuantas_tiene(m, e) == tope or e.clave in propuestas]
        elif m.medidas:
            # "La de medio kilo", y viene de 475: esa, y no las cuatro que hay.
            entradas = [e for e in entradas if casi_mide(m, e)] or entradas
        entradas = [e for e in entradas if not any(
            self._le_gana(m, otra, e) and (e.clave not in propuestas or otra.clave in propuestas) for otra in entradas)]
        if len(entradas) > 1:
            entradas = self._por_tamano(m, entradas)
        return sorted(entradas, key=lambda e: (e.base, orden_de_medida(e)))

    def hay_rivales(self, m: Mencion, e: Entrada) -> bool:
        """¿Otro producto (no otro tamaño del mismo) explica lo que dijo tan
        bien como este? "La natura grande" puede ser la mayonesa o el aceite;
        "la coca grande", solo la Coca Cola: las demás son "coca" y algo más."""
        propias = self.cubre(m, e)
        sobran = {x for x in self._sobra(m, e) if isinstance(x, str)}
        otras = {x.clave: x for p in m.palabras for w in self._parecidas(p) for x in self._con_palabra[w]}
        for otra in otras.values():
            suyas = self.cubre(m, otra)
            if otra.base == e.base or any(suyas.get(p, 0) < v - 0.06 for p, v in propias.items()):
                continue
            if len(suyas) > len(propias) or (
                    propias and not sobran < {x for x in self._sobra(m, otra) if isinstance(x, str)}):
                return True
        return False

    def contradice(self, m: Mencion, e: Entrada) -> bool:
        """Dijo "la grande" y esta es la más chica de todas (o al revés)."""
        familia = self.familia(e)
        if not m.relativa or len(familia) < 2 or not comparables(familia):
            return False
        return e is familia[0 if m.relativa == 1 else -1]

    def _sin_explicar(self, m: Mencion, e: Entrada) -> bool:
        """¿Dijo algo (que no sea "grande" o "chica") que este nombre no tiene?"""
        return bool(set(m.palabras) - set(self.cubre(m, e)) - set(RELATIVAS))

    def _le_gana(self, m: Mencion, una: Entrada, otra: Entrada) -> bool:
        """`otra` es `una` con algo de más que Leo no dijo."""
        if una is otra or self._sin_explicar(m, una) or self._sin_explicar(m, otra):
            return False
        if una.base == otra.base and self._sobra(m, una):
            return False            # mismo producto, uno con el tamaño y otro sin: falta el tamaño
        if m.relativa is not None and otra.medidas and not una.medidas:
            return False            # dijo "la chica": la que no tiene tamaño no es más clara
        suyas = self.cubre(m, una)
        return all(suyas.get(p, 0) >= v - 0.06 for p, v in self.cubre(m, otra).items()) \
            and self._sobra(m, una) < self._sobra(m, otra)

    def _por_tamano(self, m: Mencion, entradas: list) -> list:
        """"la más grande" es la más grande; "la grande", si hay dos, también.
        Con tres o más tamaños "la grande" no alcanza: se pregunta."""
        if m.relativa is None or len({e.base for e in entradas}) != 1 or not comparables(entradas):
            return entradas
        if any(p in RELATIVAS and self._parecidas(p) and any(p in self.cubre(m, e) for e in entradas) for p in m.palabras):
            return entradas         # "GRANDE" es parte del nombre: ya se tuvo en cuenta
        ordenadas = sorted(entradas, key=orden_de_medida)
        if m.superlativa or (len(ordenadas) == 2 and m.relativa != 0):
            return [ordenadas[-1 if m.relativa == 1 else 0]] if m.relativa else entradas
        if m.relativa == 0 and len(ordenadas) == 3:
            return [ordenadas[1]]
        return entradas


def _alcanza(otra: str, propia: str) -> bool:
    """¿La medida de `otra` encaja con lo que dijo tan bien como la propia?"""
    orden = {IGUAL: 2, NO_DICHA: 2, SIN_DATO: 1, DISTINTA: 0}
    return orden[otra] >= orden[propia]


def orden_de_medida(e: Entrada) -> tuple:
    numeros = [v for _, v in e.medidas if not isinstance(v, str)]
    return (0 if e.medidas else -1, numeros[-1] if numeros else 0, e.nombre)


def comparables(entradas: list) -> bool:
    """¿Se pueden ordenar por tamaño? Todas con una sola medida y de la misma
    clase (gramos con gramos)."""
    clases = {e.medidas[0][0] if len(e.medidas) == 1 and not isinstance(e.medidas[0][1], str) else None for e in entradas}
    return len(clases) == 1 and None not in clases


# --------------------------------------------------------------------- #
# Lo que contesta cuando se le preguntó "¿cuál?"
# --------------------------------------------------------------------- #

_SI = frozenset("si sii sip claro dale esa ese eso correcto exacto exactamente obvio ok okey oka perfecto seguro "
                "afirmativo bien".split())
_NO = frozenset("no nop ninguna ninguno nada cancelar cancela cancelalo dejalo dejala deja olvidate olvidalo olvidala "
                "salir chau basta negativo tampoco".split())
_TODAS = frozenset("todas todos ambas ambos".split())
_RELLENO = frozenset("la el las los lo de del un una a al eh em mm mmm este esta esas esos estas estos bueno y o quiero "
                     "queria decia digo dije dame decime mejor creo que es era seria por favor porfa gracias che ahi "
                     "opcion numero misma mismo digamos ver importa señor poneme pone elegi elijo usa agarra".split())
_ORDINALES = {"primera": 0, "primero": 0, "primer": 0, "segunda": 1, "segundo": 1, "tercera": 2, "tercero": 2,
              "tercer": 2, "cuarta": 3, "cuarto": 3, "quinta": 4, "quinto": 4, "sexta": 5, "sexto": 5, "septima": 6,
              "septimo": 6, "octava": 7, "octavo": 7, "ultima": -1, "ultimo": -1, "arriba": 0, "abajo": -1}
_COMUN = frozenset("comun normal sola solo pelada pelado".split())

# Lo que puede salir de una respuesta: una elegida, todas, ninguna, sigue la
# duda entre las que quedan (se vuelve a preguntar), o no contestó eso (es
# otra pregunta: que la lea la IA).
ELEGIDA, TODAS, NINGUNA, SIGUE, OTRA_COSA = "elegida", "todas", "ninguna", "sigue", "otra_cosa"


def leer_respuesta(indice: "Indice", texto: str, opciones: list) -> tuple:
    """(qué contestó, [entradas]). `opciones` son las que se le acaban de
    decir, en ese orden. Se resuelve acá, sin la IA: es al instante, y elegir
    entre cuatro cosas que se acaban de nombrar no necesita interpretar nada.

    Todo lo que no encaja justo es OTRA_COSA: nunca se elige por descarte."""
    palabras = re.findall(r"[a-zñ]+|\d+(?:[.,]\d+)?", vt.frase_a_cifras(texto))
    if not palabras or not opciones:
        return OTRA_COSA, []
    contenido = [p for p in palabras if p not in _RELLENO]
    dichas = set(palabras)
    if dichas & _NO and not set(contenido) - _NO - _SI:
        return NINGUNA, []
    if "no" in palabras[1:]:
        return OTRA_COSA, []                                   # "la primera no"
    contenido = [p for p in contenido if p != "no"]            # "no, la de 475"
    if not set(contenido) - _SI:
        return (ELEGIDA, list(opciones)) if len(opciones) == 1 else (SIGUE, list(opciones))
    contenido = [p for p in contenido if p not in _SI] or contenido
    if (not set(contenido) - _TODAS) or (len(palabras) == 2 and palabras[0] in ("las", "los")
                                         and palabras[1] == str(len(opciones)) and len(opciones) > 1):
        return TODAS, list(opciones)
    if len(contenido) == 1 and contenido[0] in _ORDINALES:
        lugar = _ORDINALES[contenido[0]]
        return (ELEGIDA, [opciones[lugar]]) if lugar < len(opciones) else (SIGUE, list(opciones))
    if len(contenido) == 1 and contenido[0] in _COMUN:
        menos = min(len(e.palabras) + len(e.medidas) for e in opciones)
        quedan = [e for e in opciones if len(e.palabras) + len(e.medidas) == menos]
        return (ELEGIDA if len(quedan) == 1 else SIGUE), quedan
    m = mencion(" ".join(p for p in palabras if p not in _RELLENO or p in VACIAS))      # "mejor la de 475"
    quedan = _las_que_dice(indice, m, opciones)
    if not quedan and len(contenido) == 1 and contenido[0].isdigit() and 1 <= int(contenido[0]) <= len(opciones):
        return ELEGIDA, [opciones[int(contenido[0]) - 1]]      # "la dos", y ninguna mide dos
    if not quedan:
        return OTRA_COSA, []
    return (ELEGIDA if len(quedan) == 1 else SIGUE), quedan


def _las_que_dice(indice: "Indice", m: Mencion, opciones: list) -> list:
    """Las opciones que tienen TODO lo que dijo. Vacío si dijo algo que
    ninguna tiene."""
    if m.vacia:
        return []
    quedan = list(opciones)
    if m.medidas:
        # "La de setenta", entre el chocolate 70% y el 80%, los dos de 70
        # gramos: es por lo que se distinguen.
        comunes = en_comun(opciones)
        quedan = [e for e in quedan if any(vt.misma_medida(d, x) for d in m.medidas for x in e.medidas if x not in comunes)] \
            or [e for e in quedan if medida_de(m, e) == IGUAL]
    for p in m.palabras:
        con_ella = [e for e in quedan if p in indice.cubre(m, e)]
        if not con_ella and p not in RELATIVAS:
            return []
        if con_ella:
            quedan = con_ella
        elif len(quedan) > 1:
            # "la grande", "la más chica": por tamaño, si se pueden comparar.
            if not comparables(quedan):
                return []
            ordenadas = sorted(quedan, key=orden_de_medida)
            if m.relativa == 0:
                quedan = ordenadas[1:-1]            # ni la más chica ni la más grande
            else:
                punta = ordenadas[-1 if m.relativa == 1 else 0]
                # Con más de dos, "la grande" a secas no es por fuerza la más
                # grande de todas: se pregunta entre las dos de esa punta.
                quedan = [punta] if m.superlativa or len(ordenadas) == 2 else (
                    ordenadas[-2:] if m.relativa == 1 else ordenadas[:2])
    return quedan


# --------------------------------------------------------------------- #
# Armarlo con la base
# --------------------------------------------------------------------- #

_cache = {"productos": (None, None), "filtros": (None, None)}
_candado_cache = threading.Lock()


def _guardado(cual: str, filas: tuple, armar) -> Indice:
    """El índice de estas filas: el de memoria si no cambió ningún nombre."""
    with _candado_cache:
        anterior, indice = _cache[cual]
        if anterior == filas:
            return indice
    indice = Indice(armar(filas))
    with _candado_cache:
        _cache[cual] = (filas, indice)
    return indice


def _armar_productos(filas: tuple) -> list:
    juntos = {}
    for codigo, nombre, rubro in filas:
        clave = " ".join(vt.sin_tildes(nombre).split())
        if clave:
            juntos.setdefault(clave, (nombre, rubro, []))[2].append(codigo)
    return [_entrada(nombre, codigos, rubro) for nombre, rubro, codigos in juntos.values()]


def indice_productos() -> Indice:
    filas = tuple((f["codigo"], f["nombre"] or "", f["categoria"] or "") for f in get_connection().execute(
        "SELECT codigo, nombre, categoria FROM Productos WHERE activo = 1 AND codigo <> '1' ORDER BY id").fetchall())
    return _guardado("productos", filas, _armar_productos)


def indice_filtros() -> Indice:
    filas = tuple(f["nombre"] for f in get_connection().execute(
        "SELECT nombre FROM Filtros_Guardados ORDER BY nombre").fetchall())
    return _guardado("filtros", filas, lambda nombres: [_entrada(n) for n in nombres if n.strip()])

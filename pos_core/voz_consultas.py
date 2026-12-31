"""La conversación: de lo que dijo Leo a la respuesta que se escucha.

El camino de una pregunta:

1. Si se le acababa de preguntar "¿cuál?", se mira si contestó eso ("la de 475",
   "la segunda", "ninguna"). Lo resuelve la PC, al instante.
2. Si la frase es simple y TODAS sus palabras se explican ("precio de la natura
   de 475", "¿y el costo?", "cuánto vendí hoy"), también la resuelve la PC sola.
   Es más rápido, no se paga y anda aunque la IA no conteste.
3. Si no, se le pregunta a la IA qué quiso decir (voz_ia), dándole los nombres
   más parecidos.
4. En los tres casos la PC decide si está CLARO de qué producto habla. Si entra
   más de uno, o si dijo algo que el producto no tiene, pregunta. Lo que elige
   Leo se recuerda (voz_apodos).

Es de solo lectura: acá no hay forma de cambiar un precio, un stock ni nada. Lo
único que se guarda es cómo llama Leo a cada producto.

La charla no vive en la PC: con cada respuesta va un `contexto` chico (de qué
venían hablando, qué se le preguntó) que el celular devuelve con la pregunta
siguiente. Se revisa como cualquier dato que llega de afuera.
"""

import re

from pos_core import voz_apodos as ap
from pos_core import voz_buscador as vb
from pos_core import voz_ia
from pos_core import voz_respuestas as vr
from pos_core import voz_texto as vt
from pos_core.voz_ia import Ficha

RESPONDIDA, PREGUNTA, NO_ENTENDI, NO_SE = "respondida", "pregunta", "no_entendi", "no_se"

MAX_TEXTO = 300
MAX_OPCIONES = 12             # botones en pantalla
MAX_RECORDADAS = 40           # entre cuántas puede seguir eligiendo hablando
MAX_OPCIONES_DICHAS = 6       # las que se dicen de corrido: más no se retienen de oído
MAX_NOMBRES_DICHOS = 4        # y de cuántos productos distintos (el resto son tamaños del mismo)
MAX_SEGUNDA_LISTA = 60        # cuando la IA pide buscar por las marcas que conoce


# --------------------------------------------------------------------- #
# Lo que entiende la PC sola
# --------------------------------------------------------------------- #

_ARTICULOS = frozenset("el la los las lo un una uno unos unas de del al a en con para por y".split())
_CORTESIA = frozenset("hola che ver decime deci decis dame pasame mostrame quiero saber necesito favor porfa me podes "
                      "podrias decir eh bueno sabes contame fijate averiguame gracias ok dale otter querria quisiera "
                      "digame decirme averigua buscame".split())

_LO = r"(?:(?:la|lo|las|los) )?"
# (dato, cómo se pide). El orden importa: "precio de costo" es el costo y no el
# precio, y "cuánto ME sale" es el costo aunque "cuánto sale" sea el precio.
_DATOS_DICHOS = tuple((dato, re.compile(r"\b(?:" + patron + r")\b")) for dato, patron in (
    ("costo_sin_iva", r"(?:cual es |cuanto es )?(?:el )?(?:precio de )?costo sin (?:el )?iva|precio sin (?:el )?iva"),
    ("iva", r"(?:cuanto |que |cual es )?(?:es )?(?:de |el )?iva(?: (?:tiene|tienen|lleva|llevan|paga|pagan|es))?"),
    ("costo", r"(?:cual es |cuanto es )?(?:el )?(?:precio de )?costo|(?:a )?cuanto (?:me|nos) (?:cuesta|cuestan|sale|salen)|"
              r"a cuanto (?:me|nos) (?:queda|quedan)|a cuanto " + _LO + r"(?:compro|compramos|pago|pagamos)|"
              r"cuanto " + _LO + r"(?:pago|pagamos)(?: por)?"),
    ("alerta", r"(?:que |hay |tiene |con )?(?:alguna )?alerta(?: de stock)?(?: (?:tiene|hay))?"),
    ("precio", r"(?:a )?(?:cuanto|que precio) " + _LO + r"(?:esta|estan|sale|salen|vale|valen|cuesta|cuestan|es|son|cobro|"
               r"cobramos)|a (?:cuanto|que precio|como) " + _LO + r"(?:esta|estan|tengo|tenemos|vendo|vendemos|anda|andan|"
               r"queda|quedan|quedo|quedaron)|que (?:sale|salen|vale|valen)|"
               r"(?:cual es |que )?(?:el )?precio(?: (?:final|de venta|al publico))?(?: (?:tiene|tienen|es))?"),
    ("ganancia", r"(?:cual es |cuanto es |cuanta |que )?(?:el |la )?(?:margen|ganancia)(?: (?:tiene|tienen|hay))?|"
                 r"cuanto (?:(?:le|les) )?(?:gano|ganamos|saco|sacamos)(?: (?:con|por))?|cuanto (?:me|nos) (?:deja|dejan)"),
    ("stock", r"(?:cuanto |que |hay )?(?:el )?stock(?: (?:tiene|tienen|hay|tengo|tenemos|queda|quedan))?|"
              r"cuant[oa]s?(?: unidades)? (?:(?:me|nos) )?(?:hay|queda|quedan|tengo|tenemos)|(?:(?:me|nos) )?(?:queda|quedan)|"
              r"hay|tengo|tenemos"),
    ("vencimiento", r"(?:cuando )?(?:se )?(?:vence|vencen)|(?:cual es |que )?(?:el |la )?(?:fecha de )?vencimiento(?: tiene)?"),
    ("oferta", r"(?:que |hay |tiene |tienen |esta en |estan en )?(?:alguna )?oferta(?: (?:tiene|tienen|hay))?"),
    ("movimientos", r"(?:los |que )?(?:ultimos? )?movimientos?(?: (?:tiene|tuvo|hubo))?"),
    ("codigo", r"(?:cual es |que )?(?:el )?codigo(?: de barras)?(?: tiene)?"),
    ("rubro", r"(?:en )?(?:que |cual es )?(?:el )?rubro(?: (?:tiene|esta|es))?"),
))

_PERIODOS_DICHOS = (
    (r"(?:(?:en|de) )?(?:(?:los|estos) )?(?:ultimos )?(?:7|siete) dias|(?:(?:en|de) )?(?:la|esta) (?:ultima )?semana", "7dias"),
    (r"(?:(?:en|de) )?(?:(?:los|estos) )?(?:ultimos )?(?:30|treinta) dias", "30dias"),
    (r"(?:(?:en|de) )?(?:el |este )?(?:mes|ano)", "otro"),
    (r"(?:de |desde )siempre", "historico"),
    (r"(?:en |de )?(?:el dia de )?hoy", "hoy"), (r"(?:de )?ayer", "ayer"),
) + tuple((rf"(?:del? )?(?:el )?(?:dia )?{d}(?: pasado)?", d) for d in vr.PERIODOS[3:10])

_VENDI = r"(?:vendi|vendimos|se vendio|vendio|hice|hicimos|facture|facturamos|llevo|llevamos|va|vamos|entro|hay)(?: vendido)?"
_NEGOCIO_DICHO = tuple((dato, re.compile(patron)) for dato, patron in (
    ("ventas", rf"(?:en )?cuanto {_VENDI}(?: en total)?|(?:cuanto es |cual es )?(?:las |el |que )?(?:total de )?ventas?(?: total)?|"
               r"como (?:vienen|van|estan|estuvieron|fueron) las ventas|como (?:vengo|venimos|viene|estuvo) (?:la venta|el dia)?"),
    ("mas_vendidos", r"(?:cual(?:es)? (?:es|son|fue|fueron) |que (?:es|fue) )?(?:los productos |los |lo |el producto )?"
                     r"(?:que )?mas (?:se )?(?:vendidos?|vendio|vende|venden|vendieron|sale|salen|salio)|"
                     r"que (?:es lo que )?(?:se vendio|se vende|sale|salio) mas"),
    ("metodos_de_pago", r"(?:los )?(?:metodos|medios) de pago|cuanto (?:entro|hay|vendi|vendimos|se cobro|cobre|cobramos) (?:en|con|por) "
                        r"(?:efectivo|debito|tarjeta|transferencia|credito|mercado pago)"),
    ("alertas", r"(?:que |hay |las |cuales son las )?(?:alguna )?alertas(?: de stock)?(?: (?:hay|tengo|tenemos))?"),
    ("vencimientos", r"(?:hay |tengo )?(?:algo |que |lo )?(?:que )?(?:se |este |esta |hay )?(?:vence|por vencer|vencido|vencidos)|"
                     r"(?:que |los |hay )?vencimientos(?: (?:hay|tengo|tenemos))?"),
    ("ofertas", r"(?:que |hay |las |cuales son las )?ofertas(?: (?:hay|tengo|tenemos|activas|andando))?"),
    ("quitados", r"(?:que )?(?:lo que )?(?:se )?(?:quitaron|quito|sacaron|saco|borraron|borro)(?: (?:del|en el) (?:carrito|ticket))|"
                 r"(?:las )?lineas (?:eliminadas|quitadas|borradas)"),
    ("depositos", r"(?:que |cuanto )?(?:hay )?(?:en )?(?:los |mis )?depositos|que hay en los depositos|cuales son los depositos"),
))

_OTRA_VEZ = re.compile(r"(?:(?:me )?(?:repeti|repetis|repetime|repetilo|repetimelo)(?: (?:por favor|eso))?|(?:decilo |decimelo )?"
                       r"(?:otra vez|de nuevo)|como(?: dijiste)?|que dijiste|no te (?:escuche|entendi))")
_HOLA = re.compile(r"(?:hola |buenas )?(?:hola|buen dia|buenos dias|buenas(?: tardes| noches)?|otter)(?: otter| como estas| como andas)?")
_AYUDA = re.compile(r"ayuda(?:me)?|(?:en )?que (?:cosas )?(?:me )?(?:podes|puedes|sabes) (?:hacer|decir(?:me)?|contestar|ayudar)|"
                    r"que (?:cosas )?(?:te )?puedo (?:preguntar(?:te)?|pedir(?:te)?|decir(?:te)?)|como funciona(?:s)?")
_CANCELAR = ("nada cancelar cancela cancelalo dejalo dejala deja olvidate olvidalo olvidala salir chau basta").split()
_CHAU = re.compile(r"(?:(?:muchas )?gracias|listo|nada mas|eso es todo|ya esta|perfecto|genial|barbaro|joya|buenisimo|bien|ok|"
                   r"dale|bueno|" + "|".join(_CANCELAR) + r")(?: gracias| chau| listo)?")
# Lo que pide CAMBIAR algo. Todavía no se hace por voz, pero hay que entenderlo
# para decirlo: contestar un precio cuando pidió subirlo confunde.
_ORDEN = re.compile(r"(?:sub[ie]|baj[ae]|aument[ae]|rebaj[ae]|pone|cambi[ae]|carg[ae]|sum[ae]|rest[ae]|agreg[ae]|cre[ae]|"
                    r"borr[ae]|elimin[ae]|modific[ae]|actualiz[ae]|descont[ae]|sac[ae]|quit[ae]|renombr[ae]|anot[ae])"
                    r"r?(?:me|le|les|lo|la|los|las|melo|mela|selo|sela)?")
# "Ponele que la de 475" es una forma de decir, y "sacame una duda" también.
_NO_ES_ORDEN = re.compile(r"que\b.*|(?:una |la |esta |de )?(?:una )?(?:duda|cuenta|curiosidad)\b.*")
_HACEME = re.compile(r"hace(?:r|me|le|les|lo)? .*\b(?:oferta|descuento|alerta|filtro)\b.*")
# Cuánto subirle no es el tamaño del producto: "subile 300 al costo de la de 475".
_CUANTO_CAMBIA = re.compile(r"^\d+(?:[.,]\d+)?(?= |$)|\b\d+(?:[.,]\d+)? ?(?:pesos|mangos|lucas|por ciento|%|unidades|cajas)")


# Con lo que se empieza a hablar y no dice nada: "ponele que la de 950", "sacame
# una duda, ¿a cuánto está...?".
_MULETILLA = re.compile(r"^(?:ponele que|digamos(?: que)?|a ver|escuchame|decime una cosa|(?:sacame |tengo )?una duda|"
                        r"(?:te hago )?una (?:pregunta|consulta)|te (?:pregunto|consulto)|haceme (?:el|un) favor)[ ,]+(?=.)")


# "El filtro de limpieza", "¿qué productos hay en el grupo Saphirus?": lo que va
# después es el nombre del filtro, y lo de antes, si es esto, pide verlo.
_UN_FILTRO = re.compile(r"\b(?:filtro|grupo) (?:(?:de|del|que se llama|llamado) )?(?:(?:la|las|los|el) )?(.+)")
_VER_UN_FILTRO = re.compile(r"(?:(?:abri(?:me)?|ver|mostrar(?:me)?|entra(?:me)?|anda) )?(?:(?:que|cuantos|cuales) )?(?:son )?"
                            r"(?:(?:los )?(?:productos|articulos|cosas|precios) )?(?:(?:hay|tiene|tengo|trae|estan|entran) )?"
                            r"(?:adentro |dentro )?(?:en|del?|al?)? ?(?:el|ese|un)? ?")
_CUALES_FILTROS = re.compile(r"(?:(?:que|cuales|cuantos) (?:son )?)?(?:(?:los|mis) )?(?:filtros|grupos)(?: (?:hay|tengo|tenemos|guardados?))*")


def _sin_muletilla(texto: str) -> str:
    plano = " ".join(vt.sin_tildes(texto).split())
    m = _MULETILLA.match(plano)
    # Se corta del texto de verdad, con sus tildes ("el té"): el largo es el mismo.
    return _sin_muletilla(" ".join(texto.split())[m.end():]) if m and len(plano) == len(" ".join(texto.split())) else texto


def _plano(texto: str) -> str:
    """Minúsculas, sin tildes ni signos: "¿Y el costo?" -> "y el costo"."""
    return " ".join(re.sub(r"[^a-z0-9ñ/%.,' ]", " ", vt.sin_tildes(texto)).replace(" .", " ").rstrip(".,").split())


def datos_dichos(texto: str) -> tuple:
    """(datos que pidió, en el orden en que los dijo; la frase sin eso)."""
    resto, hallados = _plano(texto), []
    for dato, patron in _DATOS_DICHOS:
        m = patron.search(resto)
        if m:
            hallados.append((m.start(), dato))
            resto = resto[:m.start()] + " " * (m.end() - m.start()) + resto[m.end():]
    return [d for _, d in sorted(hallados)], " ".join(resto.split())


def _como_lo_nombro(texto: str) -> str:
    """"de la mayonesa natura grande" -> "la mayonesa natura grande": lo que
    se guarda y se muestra como apodo."""
    palabras = texto.split()
    while len(palabras) > 1 and palabras[0] in ("de", "del", "a", "al", "con", "por", "en", "y", "para"):
        palabras = palabras[1:]
    return " ".join(palabras)


def _sin_cortesia(texto: str) -> str:
    palabras = texto.split()
    while palabras and palabras[0] in _CORTESIA | {"y", "a", "por"} and len(palabras) > 1:
        if palabras[0] in ("a", "por") and palabras[1] not in _CORTESIA:
            break                       # "a cuanto" se queda; "a ver" y "por favor" se van
        palabras = palabras[1:]
    while len(palabras) > 1 and palabras[-1] in _CORTESIA:
        palabras = palabras[:-1]
        if palabras[-1] == "por" and len(palabras) > 1:
            palabras = palabras[:-1]
    return " ".join(palabras)


def _del_negocio(texto: str, venian_hablando: str = None):
    """La ficha de una pregunta del negocio dicha derecho, o None. Con el hilo:
    "¿cuánto vendí hoy?" y después "¿y ayer?"."""
    frase, periodo = _sin_cortesia(_plano(texto)), "ninguno"
    for patron, nombre in _PERIODOS_DICHOS:
        m = re.search(rf"\b(?:{patron})\b", frase)
        if m:
            periodo = nombre
            frase = _sin_cortesia(" ".join((frase[:m.start()] + frase[m.end():]).split()))
            break
    if frase in ("", "y", "en", "que") and periodo != "ninguno" and venian_hablando:
        return Ficha("negocio", [venian_hablando], periodo=periodo)
    for dato, patron in _NEGOCIO_DICHO:
        if patron.fullmatch(frase):
            return Ficha("negocio", [dato], periodo=periodo)
    return None


# --------------------------------------------------------------------- #
# De qué venían hablando
# --------------------------------------------------------------------- #

def _textos(valor, tope: int) -> list:
    return [v for v in valor if isinstance(v, str)][:tope] if isinstance(valor, list) else []


class _Contexto:
    """Lo que devolvió el celular, revisado: un código o un filtro que no
    existe se ignora, como si no hubiera venido."""

    def __init__(self, crudo, productos: vb.Indice, filtros: vb.Indice):
        crudo = crudo if isinstance(crudo, dict) else {}
        self.entrada = productos.por_codigo.get(str(crudo.get("codigo") or ""))
        self.filtro = filtros.por_clave.get(_clave_de(crudo.get("filtro")))
        self.negocio = crudo.get("negocio") if crudo.get("negocio") in vr.DATOS_NEGOCIO else None
        self.periodo = crudo.get("periodo") if crudo.get("periodo") in vr.PERIODOS else "ninguno"
        self.datos = [d for d in _textos(crudo.get("datos"), 6) if d in vr.DATOS_PRODUCTO]
        dicho = crudo.get("dicho")
        self.dicho = dicho[:MAX_TEXTO] if isinstance(dicho, str) else ""
        self.opciones, self.preguntado = [], False
        pregunta = crudo.get("pregunta")
        if isinstance(pregunta, dict):
            self.preguntado = True
            codigos = _textos(pregunta.get("codigos"), MAX_RECORDADAS)
            nombres = _textos(pregunta.get("filtros"), MAX_RECORDADAS)
            encontradas = [productos.por_codigo.get(c) for c in codigos] + [filtros.por_clave.get(_clave_de(n)) for n in nombres]
            self.opciones = list(dict.fromkeys(e for e in encontradas if e is not None))

    @property
    def nombre(self) -> str:
        """De qué venían hablando, para la IA."""
        if self.entrada or self.filtro:
            return (self.entrada or self.filtro).nombre
        return f"{self.negocio.replace('_', ' ')} ({self.periodo}), del negocio" if self.negocio else ""

    def igual(self) -> dict:
        """El mismo contexto, para devolverlo cuando no se avanzó: una frase
        que no se entendió no puede cortar el hilo."""
        return _contexto(codigo=self.entrada.codigos[0] if self.entrada else None,
                         filtro=self.filtro.nombre if self.filtro else None, negocio=self.negocio, periodo=self.periodo,
                         datos=self.datos, dicho=self.dicho,
                         pregunta=_pregunta(self.opciones) if self.preguntado else None)


def _contexto(**datos) -> dict:
    return {"codigo": None, "filtro": None, "negocio": None, "periodo": "ninguno", "datos": [], "dicho": "",
            "pregunta": None, **datos}


def _pregunta(entradas: list) -> dict:
    """Lo que quedó preguntado. Van más que las que se muestran: si de catorce
    contesta "la mostaza de 250", tiene que estar entre ellas."""
    mas = entradas[:MAX_RECORDADAS]
    return {"codigos": [e.codigos[0] for e in mas if not e.es_filtro], "filtros": [e.nombre for e in mas if e.es_filtro]}


def _clave_de(nombre) -> str:
    return " ".join(vt.sin_tildes(nombre if isinstance(nombre, str) else "").split())


# --------------------------------------------------------------------- #
# La charla
# --------------------------------------------------------------------- #

class _Charla:
    def __init__(self, texto, alternativas, contexto, usuario, interprete):
        self.texto = " ".join(str(texto or "").split())[:MAX_TEXTO]
        self.alternativas = [t for t in (" ".join(str(a).split())[:MAX_TEXTO] for a in (alternativas or ())[:4])
                             if t and t != self.texto]
        self.productos, self.filtros = vb.indice_productos(), vb.indice_filtros()
        self.antes = _Contexto(contexto, self.productos, self.filtros)
        self.usuario = usuario
        self.interprete = interprete or voz_ia.interpretar
        self.aviso = None               # si la IA no pudo, por qué

    # -- entender ------------------------------------------------------- #

    def contestar(self) -> dict:
        if not _plano(self.texto):
            return self._no_entendi()
        if self.antes.preguntado:
            respuesta = self._contesto_lo_que_le_pregunte()
            if respuesta is not None:
                return respuesta
        respuesta = self._charlar()
        if respuesta is not None:
            return respuesta
        # Primero lo que escuchó el celular. Sus otras lecturas valen si a esas
        # sí se les entiende TODO: "la gelman de 475" no está en la lista, "la
        # hellmanns de 475" está entera.
        for i, texto in enumerate([self.texto, *self.alternativas]):
            ficha = self._entender_sola(texto)
            if ficha is not None and (i == 0 or ficha.que != "orden"):
                return self._responder(ficha)
        return self._con_ia()

    def _charlar(self):
        """Lo que no es una pregunta: el saludo, las gracias, "¿cómo?"."""
        entero, plano = _plano(self.texto), _sin_cortesia(_plano(self.texto))
        if _HOLA.fullmatch(entero):
            return self._respuesta(PREGUNTA, "Hola. ¿Qué querés saber?", escuchar=True)
        if _AYUDA.fullmatch(plano):
            return self._respuesta(RESPONDIDA, vr.QUE_SE, mostrar=vr.tarjeta("Qué me podés preguntar", [], nota=vr.QUE_SE))
        if _CHAU.fullmatch(plano) or _CHAU.fullmatch(entero):
            # Se cierra lo que se le estaba preguntando, no de qué hablaban.
            return self._respuesta(RESPONDIDA, "De nada." if "gracias" in entero else "Bueno.",
                                   contexto=dict(self.antes.igual(), pregunta=None))
        if _CUALES_FILTROS.fullmatch(plano):
            hay = self.filtros.entradas
            if 0 < len(hay) <= MAX_OPCIONES:
                return self._preguntar(hay, ["resumen"], "")
            decir = (f"Tenés {vt.entero_en_frase(len(hay))} filtros. Decime «filtro» y el nombre del que querés."
                     if hay else "No tenés filtros guardados.")
            return self._respuesta(RESPONDIDA, decir, abrir={"pantalla": "filtros"})
        if _OTRA_VEZ.fullmatch(plano):
            if self.antes.opciones:
                return self._preguntar(self.antes.opciones, self.antes.datos, self.antes.dicho)
            if self.antes.negocio:
                return self._responder(Ficha("negocio", [self.antes.negocio], periodo=self.antes.periodo))
            if self.antes.entrada or self.antes.filtro:
                return self._responder(self._lo_mismo(self.antes.datos))
        return None

    def _contesto_lo_que_le_pregunte(self):
        opciones, antes = self.antes.opciones, self.antes
        indice = self.filtros if opciones and opciones[0].es_filtro else self.productos
        # "Poneme la de 475" contesta cuál; "ponele 4000 a la de 475" es otra cosa.
        orden = self._es_una_orden(self.texto)
        if orden is not None and (_CUANTO_CAMBIA.search(_plano(self.texto).partition(" ")[2]) or datos_dichos(self.texto)[0]):
            return self._responder(orden)
        for dicho in map(_sin_muletilla, [self.texto, *self.alternativas]):
            datos, resto = datos_dichos(dicho)
            que, quedan = vb.leer_respuesta(indice, resto or dicho, opciones)
            if que == vb.OTRA_COSA and resto != dicho:
                que, quedan = vb.leer_respuesta(indice, dicho, opciones)
            datos = datos or antes.datos
            if que == vb.ELEGIDA:
                return self._elegida(quedan[0], datos)
            if que == vb.TODAS:
                return self._lista(opciones, datos)
            if que == vb.NINGUNA:
                if set(_plano(dicho).split()) & set(_CANCELAR):
                    return self._respuesta(RESPONDIDA, "Bueno.")
                return self._de_cual("Decime cuál es, entonces.", datos)
            if que == vb.SIGUE:
                return self._preguntar(quedan, datos, antes.dicho)
        return None

    def _es_una_orden(self, texto: str):
        """"Subile 300 pesos al costo de la natura de 475": la ficha, con el
        producto si se entiende cuál es. None si no pide cambiar nada."""
        plano = _sin_cortesia(_plano(texto))
        verbo, _, lo_demas = plano.partition(" ")
        if not (_ORDEN.fullmatch(verbo) and lo_demas) and not _HACEME.fullmatch(plano):
            return None
        if _NO_ES_ORDEN.fullmatch(lo_demas) or self._la_que_dice_todo(self.productos, vb.mencion(plano)):
            return None             # hay productos que se llaman así ("CARGA ENCENDEDOR", "QUITA ESMALTE")
        _, resto = datos_dichos(_CUANTO_CAMBIA.sub(" ", lo_demas).strip())
        m = vb.mencion(resto)
        if vb.lo_que_nombra(m):
            e = self._la_que_dice_todo(self.productos, m)
            return Ficha("orden", dicho=m.texto, productos=[e] if e else [])
        # "Subile 300", "subile 300 a la de 475": a la que venían nombrando.
        entre = self.antes.opciones or (self.productos.familia(self.antes.entrada) if self.antes.entrada else [])
        if m.vacia:
            quedan = [self.antes.entrada] if self.antes.entrada else entre
        else:
            que, quedan = vb.leer_respuesta(self.productos, m.texto, entre)
        return Ficha("orden", productos=[e for e in quedan if not e.es_filtro] if len(quedan) == 1 else [])

    def _entender_sola(self, texto: str):
        """La ficha si la PC entiende TODA la frase; None si queda aunque sea
        una palabra sin explicar (esa la mira la IA)."""
        texto = _sin_muletilla(texto)
        ficha = _del_negocio(texto, self.antes.negocio) or self._ver_un_filtro(texto) or self._es_una_orden(texto)
        if ficha is not None:
            return ficha
        datos, resto = datos_dichos(texto)
        de_filtro = re.search(r"\b(?:filtro|grupo)\b", resto)
        resto = re.sub(r"\b(?:filtro|grupo)\b", " ", resto)
        sueltas = [p for p in re.findall(r"[a-zñ]+", resto) if p not in _CORTESIA and p not in _ARTICULOS]
        # Sin tildes ya no se sabe si "te" es la infusión: eso se mira en lo que dijo.
        m = vb.mencion(re.sub(r"\bte\b", "té", resto) if "te" in vb.mencion(texto).palabras else resto)
        if any(p in vb.VACIAS for p in sueltas if p not in m.palabras and not (p == "mas" and m.superlativa)):
            return None                 # "no", "todas", "ayer"...: cambia lo que pide
        if m.vacia:
            if datos and (self.antes.entrada or self.antes.filtro):
                return self._lo_mismo(datos)
            return Ficha("producto", datos) if datos else None
        if not de_filtro:
            _, conocida = ap.buscar(self.productos, [m])
            if conocida is not None:
                return Ficha("producto", datos, dicho=m.texto, productos=[conocida])
        if de_filtro:
            f = self._la_que_dice_todo(self.filtros, m)
            return Ficha("filtro", datos, dicho=m.texto, filtros=[f]) if f else None
        if not set(m.palabras) - set(vb.RELATIVAS):
            # "¿y la de 950?", "¿y la más chica?": de lo que venían hablando.
            if self.antes.entrada is None:
                return None
            familia = self.productos.familia(self.antes.entrada)
            que, quedan = vb.leer_respuesta(self.productos, m.texto, familia)
            if que not in (vb.ELEGIDA, vb.SIGUE):
                return None
            return Ficha("producto", datos or self.antes.datos, productos=quedan, dicho=m.texto)
        e = self._la_que_dice_todo(self.productos, m)
        return Ficha("producto", datos, dicho=m.texto, productos=[e]) if e else None

    def _ver_un_filtro(self, texto: str):
        """"¿Qué hay en el filtro limpieza?": la ficha, o None si no es eso (o
        no hay un filtro que se llame así)."""
        plano = _sin_cortesia(_plano(texto))
        nombrado = _UN_FILTRO.search(plano)
        if nombrado is None or not _VER_UN_FILTRO.fullmatch(plano[:nombrado.start()]):
            return None
        f = self._la_que_dice_todo(self.filtros, vb.mencion(nombrado.group(1)))
        return Ficha("filtro", ["resumen"], dicho=nombrado.group(1), filtros=[f]) if f else None

    def _lo_mismo(self, datos: list) -> Ficha:
        if self.antes.entrada is not None:
            return Ficha("producto", datos, productos=[self.antes.entrada])
        return Ficha("filtro", datos, filtros=[self.antes.filtro])

    @staticmethod
    def _la_que_dice_todo(indice: vb.Indice, m: vb.Mencion):
        """La más parecida que tiene TODAS las palabras y la medida que dijo.
        Con una sola que no esté, None."""
        nombres = [p for p in m.palabras if p not in vb.RELATIVAS]
        for _, e in indice.puntuar(m)[:80]:
            cubre = indice.cubre(m, e)
            if all(cubre.get(p, 0) >= 0.86 for p in nombres) and vb.medida_de(m, e) in (vb.IGUAL, vb.NO_DICHA):
                # "La yerba de medio kilo" no dice cuál, aunque una sola lo tenga en el nombre.
                return e if not vb.solo_la_clase(m) or indice.dice_todo(m, e) else None
        return None

    def _con_ia(self) -> dict:
        antes = self.antes
        menciones = [vb.mencion(t) for t in [self.texto, *self.alternativas[:2]]]
        opciones = [e for e in antes.opciones if not e.es_filtro][:MAX_OPCIONES]
        primero = opciones + (self.productos.familia(antes.entrada)[:8] if antes.entrada else [])
        _, conocida = ap.buscar(self.productos, menciones)
        lista = self.productos.candidatas(menciones, [*primero, *([conocida] if conocida else [])])
        filtros = self.filtros.candidatas(menciones, [antes.filtro] if antes.filtro else [], limite=vb.MAX_FILTROS)
        mas = dict(contexto=antes.nombre, preguntado=[i for i, e in enumerate(lista, 1) if e in opciones])
        try:
            ficha = self.interprete(self.texto, self.alternativas, lista, filtros, **mas)
            if self._hay_que_volver_a_buscar(ficha):
                # Sabe qué es, pero en la lista está por la marca: una vuelta más, y nada más que una.
                m = vb.mencion(ficha.buscar)
                con_marcas = vb.Mencion(texto=m.texto, palabras=m.palabras, medidas=menciones[0].medidas)
                otra_lista = self.productos.candidatas([con_marcas, menciones[0]], ficha.productos,
                                                       limite=MAX_SEGUNDA_LISTA)
                segunda = self.interprete(self.texto, self.alternativas, otra_lista, filtros, **dict(mas, preguntado=[]))
                if segunda.productos:
                    ficha = segunda
        except voz_ia.IaNoDisponible as e:
            self.aviso = {"motivo": e.motivo, "texto": str(e)}
            return self._a_tientas()
        return self._responder(ficha)

    def _hay_que_volver_a_buscar(self, f: Ficha) -> bool:
        if f.que != "producto" or f.filtros or vb.mencion(f.buscar).vacia:
            return False
        return not f.productos or vb.solo_la_clase(self._mencion_de(f)[0])

    def _a_tientas(self) -> dict:
        """Sin la IA: si algo de la lista se parece bastante, se ofrece. Nunca
        se contesta directo, porque quedó algo sin entender."""
        nombrado = _UN_FILTRO.search(_sin_cortesia(_plano(self.texto)))
        if nombrado is not None:
            m = vb.mencion(nombrado.group(1))
            entradas = [e for _, e in self.filtros.puntuar(m)[:20]
                        if 2 * sum(v >= 0.8 for v in self.filtros.cubre(m, e).values()) >= len(m.palabras) > 0]
            return self._preguntar(entradas[:5], ["resumen"], m.texto) if entradas else self._de_filtro(Ficha("filtro"))
        datos, resto = datos_dichos(_sin_muletilla(self.texto))
        m = vb.mencion(_como_lo_nombro(_sin_cortesia(resto)))
        parecidas = self._parecidas([m])
        if parecidas:
            return self._preguntar(parecidas, datos, m.texto,
                                   antes="" if vb.solo_la_clase(m) else "No te entendí del todo.")
        return self._no_entendi()

    def _parecidas(self, menciones: list, menos=(), cuantas: int = 5) -> list:
        """Las más parecidas para ofrecer: las que tienen por lo menos la mitad
        de lo que dijo, o justo la palabra que casi ninguna otra tiene (la
        marca: "el papel higiénico FAMILY"). La que tiene solo una parte de lo
        que ya tiene otra no se ofrece: a "la natura mayo" no le sirve la de
        otra marca."""
        salida, tiene = {}, {}
        for m in menciones:
            nombres = vb.lo_que_nombra(m)
            for _, e in self.productos.puntuar(m)[:120]:
                cubre = {p: v for p, v in self.productos.cubre(m, e).items() if p in nombres and v >= 0.8}
                marca = any(v >= 0.93 and self.productos.cuantas_tienen(p) <= 12 for p, v in cubre.items())
                if nombres and (len(cubre) * 2 >= len(nombres) or marca) and e.clave not in menos:
                    salida.setdefault(e.clave, e)
                    tiene.setdefault(e.clave, set(cubre))
        lista = [e for clave, e in salida.items() if not any(tiene[clave] < otra for otra in tiene.values())]
        # Primero las de la marca que nombró: a "el aceite natura" le sirve más
        # la Natura que las sardinas en aceite.
        lista.sort(key=lambda e: -sum(not vb.es_clase(p) for p in tiene[e.clave]))
        # Si dijo el tamaño y alguna lo tiene (o casi), las otras no son.
        return ([e for e in lista if any(vb.medida_de(m, e) == vb.IGUAL for m in menciones)]
                or [e for e in lista if any(vb.casi_mide(m, e) for m in menciones)] or lista)[:cuantas]

    # -- responder ------------------------------------------------------ #

    def _responder(self, f: Ficha) -> dict:
        if f.que == "negocio":
            return self._del_negocio(f)
        if f.que == "otra_cosa":
            return self._no_se()
        if f.que == "no_se_entiende":
            return self._no_entendi()
        if f.que == "filtro" or (f.filtros and not f.productos):
            return self._de_filtro(f)
        if f.que == "orden":
            return self._orden(f)
        return self._de_producto(f)

    def _del_negocio(self, f: Ficha) -> dict:
        dato = next((d for d in f.datos if d in vr.DATOS_NEGOCIO), None)
        if dato is None:
            return self._no_se()
        decir, tarjeta = vr.negocio([dato], f.periodo)
        return self._respuesta(RESPONDIDA, decir, mostrar=tarjeta, abrir={"pantalla": dato},
                               contexto=_contexto(negocio=dato, periodo=f.periodo))

    def _de_producto(self, f: Ficha) -> dict:
        datos = [d for d in f.datos if d in vr.DATOS_PRODUCTO]
        if not set(datos) - {"resumen"} and (self.antes.preguntado or _plano(self.texto).startswith("y ")):
            # "¿De qué producto?" "La coca", o "¿y la coca?": sigue en pie lo que quería saber.
            datos = self.antes.datos or datos
        datos = datos or ["resumen"]
        if not f.productos:
            return self._no_esta(f, datos)
        m, sobre_lo_mismo = self._mencion_de(f)
        if f.todas and len(f.productos) > 1:
            return self._lista(f.productos, datos)
        if self.antes.opciones and len(f.productos) == 1 and f.productos[0] in self.antes.opciones:
            return self._elegida(f.productos[0], datos)
        if sobre_lo_mismo:
            return self._una(f.productos[0], datos) if len(f.productos) == 1 else self._preguntar(f.productos, datos, "")
        apodo, conocida = ap.buscar(self.productos, [m])
        if conocida is not None:
            return self._una(conocida, datos, dicho=m.texto,
                             apodo={"id": apodo, "dicho": _como_lo_nombro(m.texto), "nuevo": False})
        entradas = self.productos.aclarar(m, f.productos)
        falta = self._lo_que_no_tiene(f, m, entradas)
        # Dijo un tamaño y el nombre no trae ninguno: tampoco se puede saber.
        if len(entradas) > 1 or falta or vb.medida_de(m, entradas[0]) == vb.SIN_DATO:
            return self._preguntar(entradas, datos, m.texto, antes=falta)
        return self._una(entradas[0], datos, dicho=m.texto)

    def _mencion_de(self, f: Ficha) -> tuple:
        """(con qué palabras lo nombró, si no nombró nada y sigue hablando de
        lo mismo). Lo que dice la IA que dijo tiene que haberlo dicho: si no,
        se usa la frase entera."""
        if not f.dicho:
            familia = self.productos.familia(self.antes.entrada) if self.antes.entrada else []
            if familia and all(e in familia for e in f.productos):
                return vb.mencion(""), True
            return vb.mencion(self.texto), False
        m = vb.mencion(f.dicho)
        dichas = {p for t in [self.texto, *self.alternativas] for p in vb.mencion(t).palabras}
        return (m if set(m.palabras) <= dichas and not m.vacia else vb.mencion(self.texto)), False

    def _lo_que_no_tiene(self, f: Ficha, m: vb.Mencion, entradas: list) -> str:
        """Pidió algo que ninguna de esas es: "No encontré una que diga zero"."""
        if all(vb.medida_de(m, e) == vb.DISTINTA for e in entradas):
            return f"No encontré una de {vt.medida_en_frase(m.medidas[0])}."
        falta = [p for p in vb.mencion(f.no_tiene).palabras
                 if p in m.palabras and not any(p in self.productos.cubre(m, e) for e in entradas)]
        return f"No encontré una que diga {vt.lista_en_palabras(falta)}." if falta else ""

    def _no_esta(self, f: Ficha, datos: list) -> dict:
        if not f.dicho and vb.mencion(self.texto).vacia:
            return self._de_cual("¿De qué producto?", datos)
        m, _ = self._mencion_de(f)
        parecidas = self._parecidas([m])
        if parecidas:
            return self._preguntar(parecidas, datos, m.texto, antes="No lo encontré con ese nombre.")
        return self._respuesta(NO_ENTENDI, f"No encontré {_como_lo_nombro(m.texto)} en la lista. Decímelo de otra forma.",
                               escuchar=True, contexto=_contexto(datos=datos, pregunta={}))

    def _de_cual(self, decir: str, datos: list) -> dict:
        """Una pregunta abierta: lo que conteste es el nombre de un producto,
        y el dato que quería sigue en pie."""
        return self._respuesta(PREGUNTA, decir, escuchar=True, contexto=_contexto(datos=datos, pregunta={}))

    def _de_filtro(self, f: Ficha) -> dict:
        datos = [d for d in f.datos if d in vr.DATOS_FILTRO] or ["resumen"]
        if not f.filtros:
            return self._respuesta(NO_ENTENDI, "No encontré ese filtro. Decime el nombre como está guardado.", escuchar=True)
        elegidos = f.filtros
        if f.dicho and len(elegidos) == 1 and elegidos[0] not in self.antes.opciones:
            elegidos = self.filtros.aclarar(vb.mencion(f.dicho), elegidos)
        if len(elegidos) > 1:
            return self._preguntar(elegidos, datos, f.dicho)
        r = vr.filtro(elegidos[0].nombre, datos)
        if r is None:
            return self._respuesta(NO_ENTENDI, "Ese filtro ya no está.", escuchar=True)
        return self._respuesta(RESPONDIDA, r[0], mostrar=r[1], contexto=_contexto(filtro=elegidos[0].nombre, datos=datos),
                               abrir={"pantalla": "filtro", "nombre": elegidos[0].nombre})

    def _orden(self, f: Ficha) -> dict:
        """Todavía no hay cambios por voz: se dice, y se deja a mano dónde."""
        m, _ = self._mencion_de(f)
        entradas = self.productos.aclarar(m, f.productos) if f.productos and not m.vacia else f.productos
        abrir = {"pantalla": "producto", "codigo": entradas[0].codigos[0]} if len(entradas) == 1 else None
        decir = "Los cambios todavía no los hago por voz."
        if abrir:
            decir += f" Te dejo el botón para abrir {vt.nombre_en_frase(entradas[0].nombre)}."
        return self._respuesta(NO_SE, decir, abrir=abrir, contexto=self.antes.igual())

    # -- las respuestas -------------------------------------------------- #

    def _elegida(self, e: vb.Entrada, datos: list) -> dict:
        """Contestó cuál era: se le da el dato y se recuerda cómo la llamó."""
        if e.es_filtro:
            return self._de_filtro(Ficha("filtro", datos, filtros=[e]))
        apodo = None
        if self.antes.dicho:
            m = vb.mencion(_como_lo_nombro(self.antes.dicho))
            numero = ap.aprender(self.productos, m, e, usuario=self.usuario)
            apodo = {"id": numero, "dicho": m.texto, "nuevo": True} if numero else None
        return self._una(e, datos, dicho=self.antes.dicho, apodo=apodo)

    def _una(self, e: vb.Entrada, datos: list, *, dicho: str = "", apodo: dict = None) -> dict:
        g = vr.grupo_de(e.nombre, e.codigos)
        if not g.productos:
            return self._respuesta(NO_ENTENDI, "Ese producto ya no está en la lista.")
        decir, tarjeta = vr.producto(g, datos or ["resumen"])
        return self._respuesta(RESPONDIDA, decir, mostrar=tarjeta, apodo=apodo,
                               contexto=_contexto(codigo=e.codigos[0], datos=datos, dicho=dicho),
                               abrir={"pantalla": "producto", "codigo": e.codigos[0]})

    def _lista(self, entradas: list, datos: list) -> dict:
        if entradas and entradas[0].es_filtro:
            return self._preguntar(entradas, datos, self.antes.dicho)
        dato = next((d for d in datos if d != "resumen"), "precio")
        decir, tarjeta = vr.varios([vr.grupo_de(e.nombre, e.codigos) for e in entradas], dato)
        return self._respuesta(RESPONDIDA, decir, mostrar=tarjeta)

    def _preguntar(self, entradas: list, datos: list, dicho: str, *, antes: str = "") -> dict:
        """"¿Cuál?", con las opciones dichas y en botones, cada una con su
        dato al lado: muchas veces con mirar ya alcanza."""
        mostradas = entradas[:MAX_OPCIONES]
        de_filtros = mostradas[0].es_filtro
        dato = next((d for d in datos if d not in ("resumen",)), "precio")
        misma = len({e.base for e in entradas}) == 1 and all(e.medidas for e in entradas)
        etiquetas = [" ".join(vt.medida_corta(x) for x in e.medidas) for e in mostradas] if misma else []
        if len(set(etiquetas)) != len(mostradas) or len(mostradas) == 1:
            etiquetas = [e.nombre for e in mostradas]
        opciones = [{"texto": etiqueta, "detalle": e.nombre if etiqueta != e.nombre else None,
                     "valor": None if de_filtros else vr.valor_corto(vr.grupo_de(e.nombre, e.codigos), dato),
                     "codigo": None if de_filtros else e.codigos[0], "filtro": e.nombre if de_filtros else None}
                    for e, etiqueta in zip(mostradas, etiquetas)]
        decir = " ".join(p for p in (antes, _como_preguntar(entradas, vb.mencion(dicho))) if p)
        return self._respuesta(PREGUNTA, decir, opciones=opciones, escuchar=True,
                               contexto=_contexto(datos=datos, dicho=dicho, pregunta=_pregunta(entradas)))

    def _no_entendi(self) -> dict:
        if self.antes.opciones:
            return self._preguntar(self.antes.opciones, self.antes.datos, self.antes.dicho, antes="No te entendí.")
        return self._respuesta(NO_ENTENDI, "No te entendí. ¿Me lo decís de nuevo?", escuchar=True, contexto=self.antes.igual())

    def _no_se(self) -> dict:
        return self._respuesta(NO_SE, "Eso todavía no lo sé.", contexto=self.antes.igual(),
                               mostrar=vr.tarjeta("Eso todavía no lo sé", [], nota=vr.QUE_SE))

    def _respuesta(self, estado: str, decir: str, *, mostrar=None, opciones=(), escuchar=False, contexto=None, apodo=None,
                   abrir=None) -> dict:
        return {"estado": estado, "decir": vt.para_la_voz(decir), "leer": vt.para_la_pantalla(decir), "escuchar": escuchar,
                "mostrar": mostrar, "opciones": list(opciones), "contexto": contexto or _contexto(), "apodo": apodo,
                "abrir": abrir, "aviso": self.aviso}


def _como_preguntar(entradas: list, m: vb.Mencion) -> str:
    if len(entradas) == 1:
        return f"¿Decís {vt.nombre_en_frase(entradas[0].nombre)}?"
    familias = {}
    for e in entradas:
        familias.setdefault(e.base, []).append(e)
    if len(entradas) > MAX_OPCIONES_DICHAS or len(familias) > MAX_NOMBRES_DICHOS:
        cuantas = f"Hay {vt.entero_en_frase(len(entradas), 'una')} que pueden ser."
        if len(entradas) <= MAX_OPCIONES:
            return f"{cuantas} Te los dejo en pantalla: ¿cuál?"
        falta = "la marca o el tamaño" if vb.solo_la_clase(m) else "qué es, o el tamaño"
        return f"{cuantas} Decime un poco más: {falta}."
    if len(familias) == 1:
        con_medida = [e for e in entradas if e.medidas]
        if len(con_medida) == len(entradas):
            return f"{_familia_dicha(entradas[0])} hay de {_medidas_dichas(entradas)}. ¿Cuál?"
        return f"¿{_familia_dicha(entradas[0])} solo, o de {_medidas_dichas(con_medida, 'o')}?"
    # El tamaño que tienen todas no ayuda a elegir: no se dice.
    comunes = set.intersection(*(set(e.medidas) for e in entradas))
    partes = []
    for grupo in familias.values():
        con_medida, nombre = [e for e in grupo if set(e.medidas) - comunes], _familia_dicha(grupo[0])
        solo = " solo, o" if con_medida and len(con_medida) < len(grupo) else ""
        partes.append(f"{nombre}{solo} de {_medidas_dichas(con_medida, 'o')}" if con_medida else nombre)
    # Con comas adentro, las opciones se separan con una pausa más larga.
    pausa = "; " if any("," in vt.para_la_voz(p) or " o " in p for p in partes) else ", "
    return f"¿Cuál? {pausa.join(partes[:-1])}{';' if pausa == '; ' else ''} o {partes[-1]}."


def _familia_dicha(e: vb.Entrada) -> str:
    return vt.familia_en_frase(e.nombre) if e.palabras else vt.nombre_en_frase(e.nombre)


def _medidas_dichas(entradas: list, conector: str = "y") -> str:
    """"118, 237, 475 y 950 gramos": la unidad se dice una sola vez."""
    medidas = [e.medidas for e in entradas]
    if all(len(m) == 1 and not isinstance(m[0][1], str) for m in medidas) and len({m[0][0] for m in medidas}) == 1:
        unidad = medidas[0][0][0]
        if unidad not in (vt.SUELTA, "%") and all(m[0][1] < 1000 or unidad not in ("g", "ml") for m in medidas):
            numeros = [vt.medida_en_frase(m[0], con_unidad=False) for m in medidas[:-1]]
            return vt.lista_en_palabras([*numeros, vt.medida_en_frase(medidas[-1][0])], conector)
    return vt.lista_en_palabras([" ".join(vt.medida_en_frase(x) for x in m) for m in medidas], conector)


# --------------------------------------------------------------------- #
# Lo que llama la API
# --------------------------------------------------------------------- #

def consultar(texto: str, *, alternativas: list = (), contexto: dict = None, usuario: str, interprete=None) -> dict:
    """Contesta una pregunta hablada. `alternativas` son las otras lecturas que
    dio el celular de lo mismo. `interprete` lo usan las pruebas."""
    return _Charla(texto, alternativas, contexto, usuario, interprete).contestar()


def elegir(*, codigo: str = None, filtro: str = None, contexto: dict = None, usuario: str) -> dict:
    """Tocó un botón en vez de contestar hablando."""
    charla = _Charla("", (), contexto, usuario, None)
    e = charla.productos.por_codigo.get(codigo or "") if codigo else charla.filtros.por_clave.get(_clave_de(filtro))
    if e is None:
        return charla._respuesta(NO_ENTENDI, "Eso ya no está en la lista.")
    return charla._elegida(e, charla.antes.datos)


def no_era_ese(*, contexto: dict, apodo_id: int = None, usuario: str) -> dict:
    """Tocó "No era ese": se olvida el apodo que lo eligió, si fue por eso, y
    se le ofrecen los otros que se parecen a lo que dijo."""
    if apodo_id is not None:
        ap.olvidar(apodo_id)
    charla = _Charla("", (), contexto, usuario, None)
    antes = charla.antes
    menos = {antes.entrada.clave} if antes.entrada else set()
    familia = [e for e in charla.productos.familia(antes.entrada) if e.clave not in menos] if antes.entrada else []
    parecidas = charla._parecidas([vb.mencion(antes.dicho)], menos=menos, cuantas=8) if antes.dicho else []
    otras = list({e.clave: e for e in [*parecidas, *familia]}.values())[:8]
    if otras:
        return charla._preguntar(sorted(otras, key=lambda e: (e.base, vb.orden_de_medida(e))), antes.datos, antes.dicho)
    return charla._de_cual("Decime cuál es, entonces.", antes.datos)

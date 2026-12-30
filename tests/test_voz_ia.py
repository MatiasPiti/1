"""La conexión con la IA: la clave, lo que se le manda, y qué pasa cuando falla.

Se usa la librería de verdad contra un servidor local que se hace pasar por la IA
(_ia_de_mentira.py). Lo que se cuida:

- La clave viaja en un solo lugar, y no aparece en ningún mensaje ni registro.
- Un voz.json ilegible no deja muda a la voz ni se pisa (se perdería la clave).
- La IA puede contestar cualquier cosa: solo entra lo que está en las listas.
- Cada falla (sin clave, sin internet, sin saldo, tope del día, ocupada, tarda,
  librería que no está) tiene su motivo, y NINGUNA es un error para el que usa la
  voz: sigue con lo que entiende sola.
- Lo que se gasta queda anotado, también si lo que contestó no sirvió.
"""
import io
import json
import logging
import os
import sys
import tempfile
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import _base_voz as V  # noqa: E402
from _ia_de_mentira import CLAVE, FICHA_VACIA, IaDeMentira, ficha  # noqa: E402

from pos_core import registro, voz_consultas, voz_ia  # noqa: E402
from pos_core import voz_buscador as vb  # noqa: E402

fallos = []


def verificar(condicion, texto_ok, texto_falla):
    print("OK:" if condicion else "FALLA:", texto_ok if condicion else texto_falla)
    if not condicion:
        fallos.append(texto_falla)


# Todo lo que se registra, sin tapar: así se ve si la clave llegó hasta ahí.
registrado = io.StringIO()
_manejador = logging.StreamHandler(registrado)
_manejador.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
logging.getLogger("api_celular").addHandler(_manejador)
logging.getLogger("api_celular").setLevel(logging.DEBUG)
logging.getLogger("api_celular").propagate = False
for nombre in ("anthropic", "httpx2", "httpcore2", "httpx"):
    logging.getLogger(nombre).addHandler(_manejador)
    logging.getLogger(nombre).setLevel(logging.INFO)

TMP = tempfile.mkdtemp(prefix="voz_ia_")
V.armar(TMP)
PRODUCTOS = vb.indice_productos().candidatas([vb.mencion("mayonesa natura")])[:6]


mensajes = set()


def preguntarle(texto="che la natura mayo", **mas):
    """(ficha, None) o (None, el motivo por el que no se pudo)."""
    try:
        return voz_ia.interpretar(texto, [], PRODUCTOS, [], **mas), None
    except voz_ia.IaNoDisponible as e:
        mensajes.add(str(e))
        return None, e.motivo


def olvidar_cliente():
    voz_ia._cliente_guardado.update({"de": None, "cliente": None})


# --------------------------------------------------------------------- #
print("== voz.json ==")
# --------------------------------------------------------------------- #

ruta = voz_ia.ruta_config()
c = voz_ia.leer_config()
verificar(c["clave_ia"] == "" and c["modelo"] == "opus" and c["tope_diario"] == 300, "sin archivo: la de fabrica", str(c))
verificar(preguntarle() == (None, "sin_clave"), "sin clave, lo dice", "sin clave hizo otra cosa")
verificar("anthropic" not in sys.modules, "y sin clave ni se carga la libreria (son dos segundos)", "se cargo la libreria sin hacer falta")
voz_ia.guardar_config(clave_ia=CLAVE)
voz_ia.guardar_config(modelo="haiku")
c = voz_ia.leer_config()
verificar(c["clave_ia"] == CLAVE and c["modelo"] == "haiku", "cambiar una cosa deja lo demas como estaba", str(c)[:80])
verificar(os.path.dirname(ruta).endswith("api_celular") and not os.path.exists(os.path.join(TMP, "config.ini"))
          or CLAVE not in open(os.path.join(TMP, "config.ini"), encoding="utf-8").read(),
          "la clave no va a config.ini (la API remota lo muestra entero)", "la clave quedo en config.ini")
for cambios in ({"clave_ia": 5}, {"otra": "x"}, {"tope_diario": "10"}):
    try:
        voz_ia.guardar_config(**cambios)
        verificar(False, "", f"guardo {cambios}")
    except ValueError:
        pass
with open(ruta, encoding="utf-8") as f:
    bueno = f.read()
with open(ruta, "w", encoding="utf-8") as f:
    f.write(bueno[:40])                                  # quedó por la mitad
verificar(voz_ia.leer_config()["clave_ia"] == "" and preguntarle() == (None, "sin_clave"),
          "un voz.json roto: la voz sigue, sin la IA", "un voz.json roto la rompe")
try:
    voz_ia.guardar_config(modelo="opus")
    verificar(False, "", "piso un voz.json que no pudo leer")
except (ValueError, OSError):
    verificar(open(ruta, encoding="utf-8").read() == bueno[:40], "y no se pisa: se perderia la clave", "lo piso igual")
with open(ruta, "w", encoding="utf-8") as f:
    json.dump({"clave_ia": CLAVE, "modelo": "gpt", "tope_diario": -3, "sobra": 1, "region_microsoft": 7}, f)
c = voz_ia.leer_config()
verificar(c["clave_ia"] == CLAVE and c["modelo"] == "opus" and c["tope_diario"] == 300 and "sobra" not in c and c["region_microsoft"] == "",
          "lo que tiene un valor que no va, queda en el de fabrica", str(c)[:80])
malas = ["", "hola", "sk-ant-corta", CLAVE[:20] + " " + CLAVE[20:], "AIza" + "x" * 40]
aceptadas = []
for m in malas:
    try:
        voz_ia.validar_clave(m)
        aceptadas.append(m)
    except ValueError:
        pass
verificar(aceptadas == [] and voz_ia.validar_clave(f"  {CLAVE}\n") == CLAVE, "una clave mal copiada se rechaza al cargarla",
          f"{len(aceptadas)} claves malas aceptadas")

# --------------------------------------------------------------------- #
print("\n== Lo que se le manda ==")
# --------------------------------------------------------------------- #


def objetos(esquema):
    if isinstance(esquema, dict):
        if esquema.get("type") == "object":
            yield esquema
        for v in esquema.values():
            yield from objetos(v)
    elif isinstance(esquema, list):
        for v in esquema:
            yield from objetos(v)


with IaDeMentira() as ia:
    ia.contestar = lambda p: ficha(datos=["precio"], dicho="la natura mayo", productos=[1, 2])
    for modelo, nombre in voz_ia.MODELOS.items():
        voz_ia.guardar_config(modelo=modelo)
        f, motivo = preguntarle()
        p = ia.ultimo
        verificar(motivo is None and f.que == "producto" and f.productos == PRODUCTOS[:2] and p.modelo == nombre,
                  f"{modelo}: contesta", f"{modelo}: {f} {motivo}")
        con_red = "server-side-fallback" in p.cabeceras.get("anthropic-beta", "") and p.cuerpo.get("fallbacks") == "default"
        verificar(con_red == (modelo != "haiku"), f"{modelo}: {'con' if con_red else 'sin'} la respuesta de respaldo",
                  f"{modelo}: {p.cabeceras.get('anthropic-beta')} {p.cuerpo.get('fallbacks')}")
    donde = [k for k, v in p.cabeceras.items() if CLAVE in v]
    verificar(len(donde) == 1 and CLAVE not in json.dumps(p.cuerpo) and CLAVE not in p.ruta,
              "la clave viaja en una sola cabecera", f"la clave esta en {donde} o en el cuerpo")
    formato = p.cuerpo["output_config"]["format"]
    verificar(formato["type"] == "json_schema" and all(
        o.get("additionalProperties") is False and set(o["required"]) == set(o["properties"]) for o in objetos(formato["schema"]))
        and set(formato["schema"]["properties"]) == set(FICHA_VACIA), "la ficha tiene forma fija y cerrada", str(formato)[:200])
    verificar(not {"temperature", "top_p", "top_k", "tools"} & set(p.cuerpo) and p.cuerpo["max_tokens"] <= 4096,
              "sin opciones que el modelo rechaza", str(set(p.cuerpo)))
    voz_ia.interpretar("la de 475", ["la de 465"], PRODUCTOS, [], contexto="NATURA MAYO 118G.", preguntado=[1, 3])
    p = ia.ultimo
    verificar(p.dijo == "la de 475" and p.alternativas == ["la de 465"] and p.contexto == "NATURA MAYO 118G." and p.preguntado == [1, 3]
              and [x.split(" (")[0] for x in p.productos] == [e.nombre for e in PRODUCTOS],
              "van la frase, la otra lectura, de que hablaban y que se le pregunto", p.texto)

    # ----------------------------------------------------------------- #
    print("\n== Lo que contesta se revisa ==")
    # ----------------------------------------------------------------- #

    n = len(PRODUCTOS)
    f = voz_ia.leer_ficha({"que": "producto", "datos": ["precio", "clave", 3, "precio", "ofertas"], "dicho": ["x"],
                           "productos": [1, "2", True, 2.0, 0, -1, n + 1, 99, 1, None], "filtros": "1", "todas": "si",
                           "periodo": "siglo", "no_tiene": None, "buscar": "x" * 900}, PRODUCTOS, [])
    verificar(f.datos == ["precio", "oferta"] and f.dicho == "" and f.productos == [PRODUCTOS[0]] and f.filtros == []
              and f.todas is False and f.periodo == "ninguno" and f.no_tiene == "" and len(f.buscar) == 200,
              "solo entra lo que esta en las listas", str(f))
    f = voz_ia.leer_ficha({"que": "borrar_todo"}, PRODUCTOS, [])
    verificar(f.que == "no_se_entiende" and f.productos == [], "un pedido que no existe no es nada", str(f))
    f = voz_ia.leer_ficha({"que": "negocio", "datos": ["vencimiento", "oferta"]}, PRODUCTOS, [])
    verificar(f.datos == ["vencimientos", "ofertas"], "\"vencimiento\" del negocio son los vencimientos", str(f))

    # ----------------------------------------------------------------- #
    print("\n== Cuando no puede ==")
    # ----------------------------------------------------------------- #

    def gastadas():
        return voz_ia.consultas_de_hoy()

    casos = [
        ((401, "authentication_error"), "clave"), ((403, "permission_error"), "clave"), ((402, "billing_error"), "saldo"),
        ((429, "rate_limit_error", "enforced_spend_limit_reached"), "saldo"), ((429, "rate_limit_error"), "caida"),
        ((400, "invalid_request_error"), "caida"), ((404, "not_found_error"), "caida"), ((500, "api_error"), "caida"),
        ((529, "overloaded_error"), "caida"), ("esto no es una ficha", "caida"), ("[1, 2]", "caida"),
    ]
    for contesta, motivo in casos:
        ia.contestar = lambda p, contesta=contesta: contesta
        antes = gastadas()
        dio = preguntarle()
        verificar(dio == (None, motivo), f"{str(contesta)[:60]} -> {motivo}", f"{contesta}: {dio}")
        verificar(gastadas() - antes == (1 if isinstance(contesta, str) else 0), "   y se cuenta solo lo que se paga",
                  f"{contesta}: se contaron {gastadas() - antes}")
    ia.contestar = lambda p: ficha()
    for corte in ("refusal", "max_tokens", "schema_enforcement_failed"):
        ia.motivo_de_corte = corte
        verificar(preguntarle() == (None, "caida"), f"no termino ({corte}) -> caida", corte)
    ia.motivo_de_corte = "end_turn"

    # Tarda demasiado: Leo no espera para siempre.
    voz_ia.SEGUNDOS, voz_ia.REINTENTOS, antes = 0.4, 0, (voz_ia.SEGUNDOS, voz_ia.REINTENTOS)
    olvidar_cliente()
    ia.demora = threading.Event()
    desde = time.monotonic()
    verificar(preguntarle() == (None, "caida") and time.monotonic() - desde < 3, "si tarda, se corta", "se quedo esperando")
    # Dos a la vez como mucho: la tercera no se suma a la cola.
    voz_ia.SEGUNDOS = 10
    olvidar_cliente()
    colgadas = [threading.Thread(target=preguntarle, daemon=True) for _ in range(2)]
    [h.start() for h in colgadas]
    while voz_ia._turnos._value:
        time.sleep(0.01)
    verificar(preguntarle() == (None, "ocupada"), "con dos preguntas en curso, la tercera no espera", "la tercera quedo en la cola")
    ia.demora.set()
    [h.join(10) for h in colgadas]
    ia.demora = None
    voz_ia.SEGUNDOS, voz_ia.REINTENTOS = antes
    olvidar_cliente()
    verificar(voz_ia._turnos._value == 2 and preguntarle()[1] is None, "y despues sigue andando", "quedo trabada")

    # El tope del día.
    voz_ia.guardar_config(tope_diario=gastadas() + 1)
    pedidos = len(ia.pedidos)
    dio = [preguntarle()[1] for _ in range(3)]
    verificar(dio == [None, "tope", "tope"] and len(ia.pedidos) == pedidos + 1, "al llegar al tope del dia no se llama mas", str(dio))
    r = voz_consultas.consultar("precio de la natura de 475", usuario="Leo")
    verificar(r["estado"] == "respondida" and "cuatro mil doscientos" in r["decir"], "y la voz sigue contestando lo que entiende sola", str(r))
    voz_ia.guardar_config(tope_diario=300)
    uso = voz_ia.uso_del_mes()
    verificar(uso["consultas"] == gastadas() and uso["tokens_entrada"] == 1200 * uso["consultas"] and uso["tokens_salida"] == 90 * uso["consultas"],
              "lo que se uso en el mes", str(uso))

# Sin internet: a donde se llama no hay nadie.
voz_ia.REINTENTOS, antes = 0, voz_ia.REINTENTOS
olvidar_cliente()
verificar(preguntarle() == (None, "caida"), "sin conexion -> caida", "sin conexion hizo otra cosa")
voz_ia.REINTENTOS = antes

# Un .exe armado sin la librería (o uno que no la puede cargar).
olvidar_cliente()
guardados = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "anthropic" or k.startswith("anthropic.")}
sys.modules["anthropic"] = None
verificar(preguntarle() == (None, "libreria"), "sin la libreria -> lo dice", "sin la libreria hizo otra cosa")
voz_ia.precalentar()
r = voz_consultas.consultar("precio de la natura de 475", usuario="Leo")
verificar(r["estado"] == "respondida", "y la voz sigue sola (y el servicio arranca igual)", str(r))
del sys.modules["anthropic"]
sys.modules.update(guardados)

# --------------------------------------------------------------------- #
print("\n== La clave no queda escrita en ningun lado ==")
# --------------------------------------------------------------------- #

escrito = registrado.getvalue()
verificar(len(escrito) > 500 and CLAVE not in escrito, "el registro tiene los errores y no tiene la clave", "la clave quedo en el registro")
verificar(len(mensajes) >= 8 and not any(CLAVE in m or "anthropic" in m.lower() or "Traceback" in m for m in mensajes),
          f"los {len(mensajes)} mensajes de falla se le pueden mostrar a Leo", str(mensajes))
tapado = registro.FormatterQueTapa("%(message)s").format(logging.LogRecord("x", 20, "x", 1, f"algo con {CLAVE} adentro", (), None))
verificar(CLAVE not in tapado and "algo con" in tapado, "y si algun dia se escapara, el registro la tapa", tapado)

print()
print("TODO OK" if not fallos else f"{len(fallos)} FALLAS")
raise SystemExit(1 if fallos else 0)

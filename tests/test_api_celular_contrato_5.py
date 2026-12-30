"""La voz, por donde la usa la app: las rutas /api/voz/... (contrato 5).

Lo que entiende y lo que contesta la voz lo cuidan test_voz_*.py. Acá se le pega a
la API como el celular (desde una IP de Tailscale, con la sesión de Leo) y se mira
lo que pasa en el medio:

- la charla entera va y viene por la API: pregunta, "¿cuál?", el botón, el "¿y el
  costo?" y el "no era ese", con el contexto que la app devuelve sin mirarlo;
- si la IA no contesta, la respuesta igual es un 200: la app nunca ve un error;
- nada de lo que se pregunta (ni de lo que se le PIDE cambiar) toca la base;
- un contexto con cualquier cosa adentro no rompe nada, y uno enorme se rechaza;
- la voz de Microsoft lee solo lo que armó la PC, y la clave no aparece en ninguna
  respuesta ni en los registros;
- con la base sin las tablas de la voz anda igual (sin acordarse de los nombres), y
  con la base vieja o sin base lo dice, como el resto.

La forma de cada respuesta es la del contrato compartido con la app
(apps/movil_dueno/test/fixtures/contrato_api_celular_v5.json), que se escribe con
las respuestas REALES de esta misma prueba:

    venv/bin/python tests/test_api_celular_contrato_5.py --escribir
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import _base_celular as B  # noqa: E402  (agrega la raíz del repo al path)
import _base_voz as V  # noqa: E402
from _ia_de_mentira import CLAVE, CLAVE_MICROSOFT, IaDeMentira, VozDeMentira, ficha  # noqa: E402

from pos_core import acceso_celular, db, filters, panel_celular, paths, sales, voz_ia, voz_microsoft  # noqa: E402

ESCRIBIR = "--escribir" in sys.argv
fallos = []


def verificar(condicion, texto_ok, texto_falla):
    print("OK:" if condicion else "FALLA:", texto_ok if condicion else texto_falla)
    if not condicion:
        fallos.append(texto_falla)
    return condicion


RAIZ_TMP = tempfile.mkdtemp(prefix="api_celular_contrato5_")
TMP = os.path.join(RAIZ_TMP, "instalacion")
os.makedirs(TMP)
V.armar(TMP)
with open(os.path.join(TMP, "config.ini"), "w", encoding="utf-8") as f:
    f.write(B.CONFIG_INI)
acceso_celular.definir_pin_dueno(B.PIN)
MAYO = [V.codigo(f"NATURA MAYO {t}G.") for t in (118, 237, 475, 950)]
filters.guardar_filtro_manual("Mayonesas", MAYO)
filters.guardar_filtro_manual("Lavandinas", [V.codigo("AYUDIN 1L."), V.codigo("AYUDIN 2L.")])
for cuantas in (2, 1):
    sales.cerrar_ticket([{"codigo": V.codigo("COCA COLA 1,5L."), "nombre": "COCA COLA 1,5L.", "cantidad": cuantas,
                          "precio_unitario": 3000}], metodo_pago="EFECTIVO", usuario="El Galpón Del Nono")


def usar_instalacion(tmp: str) -> str:
    db.cerrar_conexion()
    paths.set_base_override(tmp)
    ruta = os.path.join(tmp, "database", "stock.db")
    db.usar_solo_base_existente(ruta)
    panel_celular.olvidar_cache_columnas()
    return ruta


RUTA_DB = usar_instalacion(TMP)

from services import api_celular  # noqa: E402

api_celular.configurar_logs("servicio")
textos = []             # todo lo que contestó la API
charla = []             # las respuestas de la voz: todas tienen la misma forma
otros = {}              # nombre -> ejemplo, de lo que no es una respuesta de la voz


def negocio(ruta: str = None) -> list:
    """Todo lo que hay en la base menos lo único que la voz puede escribir."""
    con = sqlite3.connect(ruta or RUTA_DB)
    try:
        return [x for x in con.iterdump() if "Voz_" not in x and "sqlite_sequence" not in x]
    finally:
        con.close()


ANTES = negocio()


class App:
    """Lo que hace la app: manda lo que se dijo con el contexto de la última
    respuesta, sin mirarlo."""

    def __init__(self, c, H):
        self.c, self.H, self.contexto, self.ultima = c, H, None, None

    def _pedir(self, ruta, cuerpo):
        r = self.c.post(ruta, headers=self.H, json=dict(cuerpo, contexto=self.contexto))
        textos.append(r.text)
        if r.status_code != 200:
            verificar(False, "", f"{ruta} {cuerpo} dio {r.status_code}: {r.text[:300]}")
            raise SystemExit(1)
        self.ultima = r.json()
        self.contexto = self.ultima["contexto"]
        charla.append(self.ultima)
        return self.ultima

    def dice(self, texto, *alternativas):
        return self._pedir("/api/voz/consulta", {"texto": texto, "alternativas": list(alternativas)})

    def toca(self, texto):
        o = next(o for o in self.ultima["opciones"] if o["texto"] == texto)
        return self._pedir("/api/voz/elegir", {"codigo": o["codigo"], "filtro": o["filtro"]})

    def no_era_ese(self):
        return self._pedir("/api/voz/no-era-ese", {"apodo_id": (self.ultima["apodo"] or {}).get("id")})

    def pedir(self, metodo, ruta, ejemplo=None):
        r = self.c.request(metodo, ruta, headers=self.H)
        textos.append(r.text)
        if ejemplo:
            otros.setdefault(ejemplo, {"metodo": metodo, "ruta": ruta, "status": r.status_code,
                                       "respuestas": []})["respuestas"].append(r.json())
        return r


def titulo(r):
    return (r["mostrar"] or {}).get("titulo")


app = api_celular.crear_app()
with B.cliente(app) as c:
    app.state.estado.refrescar()
    H = B.auth(B.login(c))
    leo = App(c, H)

    print("\n== Sin la clave de la IA: las frases simples ==")
    r = leo.pedir("GET", "/api/voz/estado", "voz_estado").json()
    verificar(r == {"ia": {"cargada": False, "consultas_hoy": 0, "tope_diario": 300, "consultas_mes": 0}, "voces": [],
                    "apodos": 0}, "de fabrica: sin IA y sin voz de Microsoft", str(r))
    r = leo.dice("¿a cuánto está la natura de 475?")
    verificar(r["estado"] == "respondida" and titulo(r) == "NATURA MAYO 475G." and "cuatro mil doscientos pesos" in r["decir"]
              and r["audio"] is None and r["aviso"] is None, "contesta el precio", str(r))
    r = leo.dice("¿y el costo?")
    verificar("te cuesta tres mil pesos" in r["decir"], "y el costo, con el contexto que devolvio la app", str(r))
    r = leo.dice("cuánto vendí hoy")
    verificar("nueve mil pesos" in r["decir"] and r["abrir"] == {"pantalla": "ventas"}, "lo que se vendio hoy", str(r))
    r = leo.dice("qué hay en el filtro mayonesas")
    verificar(r["abrir"] == {"pantalla": "filtro", "nombre": "Mayonesas"}, "un filtro", str(r))
    r = leo.dice("qué filtros tengo")
    verificar([o["filtro"] for o in r["opciones"]] == ["Lavandinas", "Mayonesas"], "ofrece los filtros", str(r))
    r = leo.toca("Lavandinas")
    verificar(titulo(r) == "Lavandinas" and r["apodo"] is None, "y se elige con un boton", str(r))
    r = leo.dice("subile 300 pesos al costo de la natura de 475")
    verificar(r["estado"] == "no_se" and r["abrir"] == {"pantalla": "producto", "codigo": MAYO[2]},
              "una orden no se hace: se dice y se deja el boton", str(r))
    leo.dice("hola")
    leo.dice("qué podés hacer")
    r = leo.dice("asdf qwerty")
    verificar(r["estado"] == "no_entendi" and r["escuchar"] is True and r["aviso"]["motivo"] == "sin_clave",
              "lo que no entiende: lo dice, y por que esta limitada", str(r))
    r = leo.dice("precio de la coca")
    verificar(r["estado"] == "pregunta" and len(r["opciones"]) > 1 and all(o["codigo"] and o["valor"] for o in r["opciones"]),
              "si entran varias pregunta, cada una con su precio", str(r))

    print("\n== Con la IA ==")
    voz_ia.guardar_config(clave_ia=CLAVE)
    with IaDeMentira() as ia:
        FRASE = "a cuánto está la mayonesa natura grande que lleva mi vieja"
        ia.contestar = lambda p: ficha(datos=["precio"], dicho="la mayonesa natura grande",
                                       productos=p.numeros(*[f"NATURA MAYO {t}G." for t in (118, 237, 475, 950)]))
        leo = App(c, H)
        r = leo.dice(FRASE, "a cuánto está la mayonesa natura grande que lleva mi abuela")
        verificar(r["estado"] == "pregunta" and [o["texto"] for o in r["opciones"]] == ["118 g", "237 g", "475 g", "950 g"]
                  and r["escuchar"] is True, "\"la grande\" no dice cual: pregunta, con botones", str(r))
        verificar(ia.ultimo.alternativas, "las otras lecturas del celular llegan a la IA", str(ia.ultimo.texto)[:300])
        r = leo.toca("475 g")
        verificar(titulo(r) == "NATURA MAYO 475G." and r["apodo"] and r["apodo"]["nuevo"] is True,
                  "toco el boton: contesta, y se acuerda", str(r))
        leo = App(c, H)
        r = leo.dice(FRASE)
        verificar(titulo(r) == "NATURA MAYO 475G." and r["apodo"]["nuevo"] is False, "la proxima vez no pregunta", str(r))
        r = leo.pedir("GET", "/api/voz/estado", "voz_estado").json()
        verificar(r["ia"]["cargada"] is True and r["ia"]["consultas_hoy"] == r["ia"]["consultas_mes"] == len(ia.pedidos)
                  and r["apodos"] == 1, "el estado cuenta las consultas a la IA", str(r))
        lista = leo.pedir("GET", "/api/voz/apodos", "voz_apodos").json()
        verificar([(a["dicho"], a["nombre"]) for a in lista] == [("la mayonesa natura grande", "NATURA MAYO 475G.")],
                  "se ve en la lista de como llama a cada producto", str(lista))
        r = leo.no_era_ese()
        verificar(r["estado"] == "pregunta" and MAYO[2] not in [o["codigo"] for o in r["opciones"]] and r["opciones"]
                  and leo.pedir("GET", "/api/voz/apodos").json() == [],
                  "\"no era ese\": se lo olvida y ofrece las otras", str(r))
        r = leo.toca(r["opciones"][-1]["texto"])
        verificar(titulo(r) == "NATURA MAYO 950G." and r["apodo"]["nuevo"] is True, "y se queda con la que eligio", str(r))
        numero = leo.pedir("GET", "/api/voz/apodos").json()[0]["id"]
        r = [leo.pedir("DELETE", f"/api/voz/apodos/{numero}", "voz_olvidar").json() for _ in range(2)]
        verificar(r == [{"id": numero, "borrado": True}, {"id": numero, "borrado": False}],
                  "olvidarlo desde los ajustes; repetirlo tras un corte no es un error", str(r))
        verificar(not ia.errores, "a la IA le llego lo que tenia que llegar", str(ia.errores))
        ia.contestar = lambda p: (529, "overloaded_error")
        r = App(c, H).dice(FRASE)
        verificar(r["aviso"]["motivo"] == "caida" and r["estado"] == "pregunta" and r["opciones"],
                  "la IA caida es un 200 con aviso, y ofrece lo mas parecido", str(r))

    print("\n== La voz de Microsoft ==")
    r = leo.pedir("GET", f"/api/voz/audio/{voz_microsoft.MUESTRA}?voz=elena", "voz_audio_no_disponible")
    verificar(r.status_code == 503 and r.json()["motivo"] == "sin_clave", "sin clave lo dice (la app usa la del celular)", r.text)
    voz_ia.guardar_config(clave_microsoft=CLAVE_MICROSOFT, region_microsoft="brazilsouth")
    with VozDeMentira() as voz:
        r = leo.pedir("GET", "/api/voz/estado", "voz_estado").json()
        verificar([v["nombre"] for v in r["voces"]] == ["Elena", "Tomás"], "se ofrecen Elena y Tomas", str(r))
        r = leo.dice("precio de la natura de 475")
        sonido = leo.c.get(f"/api/voz/audio/{r['audio']}?voz=tomas", headers=H)
        cabeceras, pedido = voz.pedidos[-1]
        verificar(sonido.status_code == 200 and sonido.headers["content-type"] == "audio/mpeg"
                  and sonido.content.startswith(b"ID3") and r["decir"] in pedido and "es-AR-TomasNeural" in pedido
                  and cabeceras["ocp-apim-subscription-key"] == CLAVE_MICROSOFT
                  and cabeceras["x-microsoft-outputformat"].endswith("mp3"),
                  "la respuesta se escucha con la voz que eligio Leo", f"{sonido.status_code} {cabeceras} {pedido}")
        numero = voz_microsoft.guardar("Lays & Oreo <b>rica</b>")
        leo.c.get(f"/api/voz/audio/{numero}?voz=elena", headers=H)
        verificar("Lays &amp; Oreo &lt;b&gt;rica&lt;/b&gt;" in voz.pedidos[-1][1], "un & en el nombre no rompe el pedido",
                  voz.pedidos[-1][1])
        r = leo.pedir("GET", "/api/voz/audio/0123456789abcdef?voz=elena", "voz_audio_no_existe")
        verificar(r.status_code == 404 and r.json()["codigo"] == "audio_no_existe", "una respuesta que no esta: 404", r.text)
        r = leo.pedir("GET", f"/api/voz/audio/{voz_microsoft.MUESTRA}?voz=otra")
        verificar(r.status_code == 422, "una voz que no es de las dos: 422", r.text)
        antes = len(voz.pedidos)
        verificar(leo.c.get(f"/api/voz/audio/{voz_microsoft.MUESTRA}?voz=elena").status_code == 401
                  and len(voz.pedidos) == antes, "sin sesion no se lee nada", f"{len(voz.pedidos)} pedidos")
        for estado, motivo in ((429, "limite"), (401, "clave"), (500, "caida")):
            voz.estado = estado
            r = leo.pedir("GET", f"/api/voz/audio/{voz_microsoft.MUESTRA}?voz=elena", "voz_audio_no_disponible")
            verificar(r.status_code == 503 and r.json()["motivo"] == motivo, f"Microsoft contesta {estado}: 503 {motivo}", r.text)
    r = leo.pedir("GET", f"/api/voz/audio/{voz_microsoft.MUESTRA}?voz=elena")
    verificar(r.status_code == 503 and r.json()["motivo"] == "caida", "sin internet: 503 caida", r.text)
    voz_ia.guardar_config(clave_ia="", clave_microsoft="", region_microsoft="")

    print("\n== Lo que manda el celular no se cree ==")
    basura = [{}, {"codigo": ["x"], "filtro": 5, "datos": "precio", "pregunta": [], "periodo": {}, "negocio": "todo"},
              {"codigo": "no-existe", "pregunta": {"codigos": [None, 3, "2002"], "filtros": "x"}, "dicho": {"a": 1}},
              {"pregunta": {"codigos": {"a": 1}}, "datos": [["precio"], None]}, {"a": {"b": [1, 2, {"c": None}]}}]
    malos = []
    for contexto in basura:
        for ruta, cuerpo in (("consulta", {"texto": "¿y el costo?"}), ("elegir", {"codigo": MAYO[2]}), ("no-era-ese", {})):
            r = c.post(f"/api/voz/{ruta}", headers=H, json=dict(cuerpo, contexto=contexto))
            if r.status_code != 200:
                malos.append((ruta, contexto, r.status_code, r.text[:200]))
            else:
                charla.append(r.json())
    verificar(not malos, "un contexto con cualquier cosa adentro se ignora", str(malos))
    LARGO = {"dicho": "x" * 30_000}
    for ruta, cuerpo, estado, por_que in (
            ("consulta", {"texto": "precio", "contexto": LARGO}, 422, "un contexto enorme"),
            ("consulta", {"texto": "   "}, 422, "un texto vacio"), ("consulta", {}, 422, "sin texto"),
            ("consulta", {"texto": "x" * 5000}, 422, "un texto larguisimo"),
            ("consulta", {"texto": "precio", "contexto": "nada"}, 422, "un contexto que no es un objeto"),
            ("elegir", {}, 400, "elegir sin decir cual"),
            ("elegir", {"codigo": MAYO[0], "filtro": "Mayonesas"}, 400, "elegir dos cosas"),
            ("no-era-ese", {"apodo_id": "1; DROP"}, 422, "un numero que no es")):
        r = c.post(f"/api/voz/{ruta}", headers=H, json=cuerpo)
        verificar(r.status_code == estado and r.json()["codigo"] == "dato_invalido", f"{por_que}: {estado}",
                  f"{ruta} {str(cuerpo)[:80]}: {r.status_code} {r.text[:200]}")
    r = c.post("/api/voz/elegir", headers=H, json={"codigo": "ya-no-esta"}).json()
    verificar(r["estado"] == "no_entendi", "elegir un producto que borraron mientras tanto: lo dice", str(r))
    charla.append(r)
    # Una frase larga (se quedo escuchando) se corta: la IA no recibe la charla entera.
    r = App(c, H).dice("precio de la natura de 475 " + "bla " * 300)
    verificar(r["estado"] != "respondida", "una frase larguisima no se contesta como si se hubiera entendido", str(r))

    verificar(negocio() == ANTES, f"despues de {len(charla)} respuestas, en la base no cambio nada del negocio",
              "la voz cambio algo de la base")

    print("\n== Los registros ==")
    db.cerrar_conexion()
    registros = {}
    for nombre in os.listdir(os.path.join(TMP, "logs")):
        with open(os.path.join(TMP, "logs", nombre), encoding="utf-8") as f:
            registros[nombre] = f.read()
    renglones = [json.loads(x) for x in registros["api_celular_voz.log"].splitlines()]
    una = next(x for x in renglones if x.get("dijo") == "¿a cuánto está la natura de 475?")
    verificar(una["producto"] == MAYO[2] and una["estado"] == "respondida" and una["datos"] == ["precio"]
              and "4200" not in str(una) and "4.200" not in str(una) and "doscientos" not in str(una),
              "queda anotado que se escucho y a que producto fue, sin el precio", str(una))
    verificar(any(x.get("eligio") == MAYO[2] for x in renglones) and any(x.get("no_era") == MAYO[2] for x in renglones)
              and "natura" not in registros["api_celular.log"].lower(),
              "tambien los botones; y lo que se dice no va al registro general", str(renglones)[-600:])
    con_clave = [n for n, t in [*registros.items(), *[("respuesta", t) for t in textos]]
                 if CLAVE in t or CLAVE_MICROSOFT in t or "DE-PRUEBA" in t]
    verificar(not con_clave, f"ninguna de las {len(textos)} respuestas ni los registros traen una clave", str(con_clave))

# ===================================================================== #
print("\n== La base de una PC sin actualizar ==")
# ===================================================================== #
PEDIDOS = [("POST", "/api/voz/consulta", {"texto": "precio de la natura de 475"}),
           ("POST", "/api/voz/elegir", {"codigo": MAYO[2], "contexto": {"dicho": "la natura mayonesa grande"}}),
           ("POST", "/api/voz/no-era-ese", {"apodo_id": 1}), ("GET", "/api/voz/estado", None),
           ("GET", "/api/voz/apodos", None), ("DELETE", "/api/voz/apodos/1", None),
           ("GET", "/api/voz/audio/muestra?voz=elena", None)]


def rutas_de_la_voz(app) -> set:
    from fastapi.routing import APIRoute
    return {(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods if r.path.startswith("/api/voz/")}


probadas = {(m, ruta.split("?")[0].replace("/apodos/1", "/apodos/{apodo_id}").replace("/audio/muestra", "/audio/{numero}"))
            for m, ruta, _ in PEDIDOS}
verificar(rutas_de_la_voz(app) == probadas, f"se prueban las {len(PEDIDOS)} rutas de la voz",
          f"{rutas_de_la_voz(app) ^ probadas}")


def otra_instalacion(nombre: str, *cambios) -> str:
    carpeta = os.path.join(RAIZ_TMP, nombre)
    db.cerrar_conexion()
    B.copiar_instalacion(TMP, carpeta)
    con = sqlite3.connect(os.path.join(carpeta, "database", "stock.db"))
    for sql in cambios:
        con.execute(sql)
    con.commit()
    con.close()
    return usar_instalacion(carpeta)


ruta = otra_instalacion("sin_tablas", *[f"DROP TABLE {t}" for t in db.TABLAS_VOZ])
app = api_celular.crear_app()
with B.cliente(app) as c:
    estados = [c.request(m, r, headers=H, json=cuerpo) for m, r, cuerpo in PEDIDOS]
    verificar([r.status_code for r in estados] == [200] * 6 + [503] and estados[1].json()["apodo"] is None
              and titulo(estados[0].json()) == "NATURA MAYO 475G.",
              "sin las tablas de la voz contesta igual: solo no se acuerda de los nombres",
              f"{[(r.status_code, r.text[:100]) for r in estados]}")
ruta = otra_instalacion("vieja", "ALTER TABLE Productos DROP COLUMN subrubro")
antes = B.volcado_base(ruta)
app = api_celular.crear_app()
with B.cliente(app) as c:
    codigos = {c.request(m, r, headers=H, json=cuerpo).json().get("codigo") for m, r, cuerpo in PEDIDOS}
    verificar(codigos == {"base_desactualizada"} and B.volcado_base(ruta) == antes,
              "con una base sin migrar pide actualizar, y no toca nada", str(codigos))
VACIA = os.path.join(RAIZ_TMP, "vacia")
os.makedirs(VACIA)
shutil.copytree(os.path.join(TMP, "api_celular"), os.path.join(VACIA, "api_celular"))
usar_instalacion(VACIA)
app = api_celular.crear_app()
with B.cliente(app) as c:
    codigos = {c.request(m, r, headers=H, json=cuerpo).json().get("codigo") for m, r, cuerpo in PEDIDOS}
    verificar(codigos == {"base_no_disponible"} and not os.path.exists(os.path.join(VACIA, "database")),
              "sin base lo dice, y no crea una vacia", str(codigos))
db.cerrar_conexion()
api_celular.cerrar_logs()

# ===================================================================== #
print("\n== La forma: el contrato compartido con la app ==")
# ===================================================================== #
# Las tres preguntas contestan lo mismo, y la app las lee con el mismo código:
# sus respuestas van juntas. Para que el archivo no sea eterno van las que
# aportan una forma o un estado que las otras no.
vistas, distintas = set(), []


def forma(v):
    if isinstance(v, dict):
        return tuple((k, forma(x)) for k, x in sorted(v.items()))
    if isinstance(v, list):
        return tuple(sorted({forma(x) for x in v}, key=repr))
    return B.tipo_json(v)


for r in charla:
    clave = (r["estado"], forma(r))
    if clave not in vistas:
        vistas.add(clave)
        distintas.append(r)
CUERPO = {"contexto": "el de la respuesta anterior, sin tocar"}
ejemplos = {"voz_respuesta": {"metodo": "POST", "ruta": "/api/voz/consulta", "status": 200,
                              "pedido": {"texto": "", "alternativas": [], **CUERPO}, "respuestas": distintas}, **otros}


def anulables_de(ejemplos: dict) -> dict:
    muestras = B.Contrato({"ejemplos": ejemplos}).tipos
    return {ruta: f"{sorted(tipos - {'null'})[0]}|null" for ruta, tipos in muestras.items()
            if "null" in tipos and tipos - {"null"}}


if ESCRIBIR and not fallos:
    with open(B.ruta_fixture(5), "w", encoding="utf-8") as f:
        json.dump({"descripcion": "Ejemplos REALES de la voz de la API del celular (contrato 5). Lo de antes está en "
                                  "contrato_api_celular_v3.json y v4.json. Lo escribe "
                                  "tests/test_api_celular_contrato_5.py --escribir; lo leen esa prueba y "
                                  "test/contrato_5_test.dart. No se edita a mano.",
                   "contrato": 5, "firma": api_celular.FIRMA, "ejemplos": ejemplos,
                   "misma_forma": {"/api/voz/elegir": {"codigo": None, "filtro": None, **CUERPO},
                                   "/api/voz/no-era-ese": {"apodo_id": None, **CUERPO}},
                   "tipos_anulables": anulables_de(ejemplos), "siempre_null": []}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"Escrito {B.ruta_fixture(5)} ({len(distintas)} respuestas de la voz)")

contrato = B.Contrato(B.cargar_fixture(5))
fx = contrato.fixture
verificar(fx["contrato"] == api_celular.CONTRATO and fx["firma"] == api_celular.FIRMA,
          "el contrato 5 es el que declara la API", f"{fx['contrato']} {fx['firma']}")
errores = contrato.errores_del_fixture()
verificar(not errores, "el archivo es valido (cada dato que puede faltar aparece con y sin)", f"{errores}")
verificar(set(fx["ejemplos"]) == set(ejemplos), f"se compararon los {len(ejemplos)} ejemplos",
          f"{set(fx['ejemplos']) ^ set(ejemplos)}")
sin_numero = lambda ruta: re.sub(r"/\d+$", "/{id}", ruta.split("?")[0])  # noqa: E731
errores = [f"{n}: {e['ruta']} {e['status']}" for n, e in ejemplos.items()
           if (e["metodo"], sin_numero(e["ruta"]), e["status"]) != tuple(
               [fx["ejemplos"][n]["metodo"], sin_numero(fx["ejemplos"][n]["ruta"]), fx["ejemplos"][n]["status"]])]
for nombre, e in ejemplos.items():
    for respuesta in (charla if nombre == "voz_respuesta" else e["respuestas"]):
        errores += contrato.comparar(respuesta, nombre)
verificar(not errores, f"las {len(charla)} respuestas reales tienen la forma del contrato 5",
          "no cumplen el contrato:\n    " + "\n    ".join(sorted(set(errores))))
verificar({r["estado"] for r in fx["ejemplos"]["voz_respuesta"]["respuestas"]}
          == {"respondida", "pregunta", "no_entendi", "no_se"}, "los ejemplos traen los cuatro estados", "falta un estado")

db.usar_solo_base_existente(None)
shutil.rmtree(RAIZ_TMP, ignore_errors=True)
print()
if fallos:
    print(f"=== {len(fallos)} FALLA(S) API CELULAR (CONTRATO 5) ===")
    for x in fallos:
        print(" -", x[:600])
    sys.exit(1)
print("=== API CELULAR (CONTRATO 5) OK ===")

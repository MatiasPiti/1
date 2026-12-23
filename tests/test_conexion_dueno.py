"""OtterConexion: por qué el Dueño Remoto no conecta, y que arregle lo que se puede desde la laptop.

Leo tenía internet y el Dueño Remoto no entraba (22/12/2026). Las causas están en tres lugares y
cada una pide otra cosa; esta prueba recorre cada una con un Windows de mentira y mira lo que se ve
(la fila de la tabla y la línea grande de "qué hacer"), y que lo arreglado quede arreglado:

  - Tailscale desconectado en la laptop: se reconecta y queda en "unattended".
  - El servicio de Tailscale parado o en Manual: queda corriendo y automático.
  - La PC del local con otra dirección en Tailscale: se corrige el config.ini (y el token sigue).
  - Un proxy de Windows: el Dueño Remoto mandaba la conexión por ahí. Se agrega la excepción.
  - Lo que NO se arregla desde la laptop dice qué hacer: sin internet, Tailscale que perdió la
    sesión, la PC del local apagada, el servicio de stock caído, el token que no es.
  - "Solo revisar" no cambia nada.
  - Nada de lo que se ve ni del informe muestra una IP, el token ni la cuenta (regla 4).

Y con piezas de verdad: la API remota levantada en esta PC con un proxy muerto configurado (el
Dueño Remoto tiene que llegar igual: antes no llegaba), la cuenta de urllib para la excepción
"100.*", el registro de Windows (solo en Windows), la ventana entera y el --autoprueba del .exe.
"""
import glob
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pos_core import diagnostico_conexion as dc
from pos_core import paths

fallos = []
TOKEN = "tok-DE-PRUEBA-del-cliente-123456"
IP_PC = "100.101.102.103"
IP_NUEVA = "100.90.80.70"
IP_LAPTOP = "100.64.1.2"
AHORA = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def health_pc(token):
    if token == TOKEN:
        return 200, {"ok": True}
    return 401, {"ok": False, "error": "token inválido"}


class WindowsFalso:
    """Una laptop de mentira: cada atributo es un pedazo del estado, y los arreglos lo cambian."""

    def __init__(self):
        self.internet = "ok"
        self.dns = True
        self.instalado = True
        self.srv = ("corriendo", "auto")
        self.srv_arreglable = True
        self.estado_ts = "Running"
        self.up_funciona = True
        self.vence = None
        self.peers = {"nodekey:pc": {"HostName": "caja", "DNSName": "caja.tail0000.ts.net.",
                                     "OS": "windows", "TailscaleIPs": [IP_PC, "fd7a:115c:a1e0::1"],
                                     "Online": True, "LastSeen": "2026-12-22T14:59:00Z"}}
        self.http = {f"http://{IP_PC}:8765/health": health_pc}
        self.proxy = ("", "")
        self.proxy_arreglable = True
        self.placas = []
        self.llamadas = []

    def ahora(self):
        return AHORA

    def dormir(self, s):
        self.llamadas.append("dormir")

    def tcp(self, host, puerto, timeout=6):
        if host == "controlplane.tailscale.com":
            return self.internet
        if host == "1.1.1.1":
            return "ok" if self.internet in ("sin_dns", "rechazado") else self.internet
        if not self._llega(host):
            return "no_contesta"
        return "ok" if any(u.startswith(f"http://{host}:{puerto}/") for u in self.http) else "no_contesta"

    def _llega(self, host):
        """A una compu de Tailscale se llega solo con Tailscale andando acá y esa compu conectada."""
        if not host.startswith("100."):
            return True
        if not (self.instalado and self.internet == "ok" and self.srv[0] == "corriendo"
                and self.estado_ts == "Running"):
            return False
        return any(host in (p.get("TailscaleIPs") or []) and p.get("Online") for p in self.peers.values())

    def http_json(self, url, token="", timeout=8):
        self.llamadas.append(("http", url, token))
        if not self._llega(url.split("//")[1].split(":")[0]):
            return None, None
        r = self.http.get(url)
        if r is None:
            return None, None
        return r(token) if callable(r) else r

    def proxy_para(self, url):
        return self.proxy

    def agregar_excepciones_proxy(self, patrones):
        self.llamadas.append(("proxy", tuple(patrones)))
        if self.proxy_arreglable:
            self.proxy = ("", "")
        return True

    def servicio(self, nombre):
        return self.srv if self.instalado else ("no_instalado", "desconocido")

    def arreglar_servicio(self, nombre):
        self.llamadas.append("arreglar_servicio")
        if self.srv_arreglable:
            self.srv = ("corriendo", "auto")
        return self.srv_arreglable

    def placas_en_rango_tailscale(self):
        return self.placas

    def tailscale_exe(self):
        return r"C:\Program Files\Tailscale\tailscale.exe" if self.instalado else ""

    def tailscale_status(self):
        if not self.instalado or self.srv[0] != "corriendo":
            return None
        yo = {"HostName": "laptop-leo", "TailscaleIPs": [IP_LAPTOP], "Online": True}
        if self.vence:
            yo["KeyExpiry"] = self.vence
        return {"BackendState": self.estado_ts, "Self": yo, "Peer": self.peers,
                "Health": [f"no se pudo hablar con {IP_PC} de la cuenta leo@example.com"]}

    def tailscale_up(self):
        self.llamadas.append("up")
        if self.up_funciona:
            self.estado_ts = "Running"
        return self.up_funciona

    def tailscale_unattended(self):
        self.llamadas.append("unattended")
        return True


def carpeta_con_config(url=f"http://{IP_PC}:8765", token=TOKEN, con_config=True):
    raiz = tempfile.mkdtemp(prefix="conexion_")
    carpeta = os.path.join(raiz, "DuenoRemoto")
    os.makedirs(carpeta)
    open(os.path.join(carpeta, "DuenoRemoto.exe"), "wb").close()
    if con_config:
        with open(os.path.join(carpeta, "config.ini"), "w", encoding="utf-8") as f:
            f.write(f"[general]\nmodo = REMOTO\n\n[conexion_remota]\nurl = {url}\ntoken = {token}\n")
    return carpeta


def correr(nombre, sistema, carpeta=None, arreglar=True):
    carpeta = carpeta or carpeta_con_config()
    vistos = []
    informe = dc.revisar(sistema, carpeta_dueno=carpeta, arreglar=arreglar, avisar=vistos.append)
    # Lo que se ve tiene que ser lo mismo que queda en el informe, y nada puede traer secretos.
    if [p.nombre for p in vistos] != [p.nombre for p in informe.pasos]:
        fallos.append(f"{nombre}: la ventana no mostró los mismos pasos que el informe")
    texto = informe.texto()
    for donde, t in (("el informe", texto),
                     ("la pantalla", "\n".join(f"{p.nombre} {p.detalle}" for p in vistos) + informe.que_hacer)):
        if TOKEN in t or "otro-token" in t or _IP.search(t) or "@" in t or "fd7a" in t.lower():
            fallos.append(f"{nombre}: {donde} muestra una IP, el token o la cuenta:\n{t}")
    return informe, carpeta


def paso(informe, nombre):
    for p in informe.pasos:
        if p.nombre == nombre:
            return p
    return None


def esperar(nombre, condicion, mensaje):
    if not condicion:
        fallos.append(f"{nombre}: {mensaje}")
    return condicion


base_original = paths.get_base_path()

# 1. Todo bien -----------------------------------------------------------------------------------
w = WindowsFalso()
inf, _ = correr("todo bien", w)
if esperar("todo bien", inf.conecta and inf.que_hacer.startswith("LISTO"),
           f"con todo andando no dice LISTO: {inf.que_hacer}") and \
        esperar("todo bien", not [l for l in w.llamadas if l in ("up", "arreglar_servicio", "unattended")],
                f"con todo andando arregló algo igual: {w.llamadas}"):
    print("OK: con todo andando dice LISTO y no toca nada")

# 2. Tailscale desconectado en la laptop (se apagó desde el ícono) -------------------------------
w = WindowsFalso()
w.estado_ts = "Stopped"
inf, _ = correr("tailscale apagado", w)
p = paso(inf, "Tailscale conectado")
if esperar("tailscale apagado", p and p.estado == dc.ARREGLADO, f"no lo marcó ARREGLADO: {p}") and \
        esperar("tailscale apagado", "up" in w.llamadas and "unattended" in w.llamadas,
                f"no reconectó o no lo dejó en unattended: {w.llamadas}") and \
        esperar("tailscale apagado", inf.conecta and inf.que_hacer.startswith("ARREGLADO"),
                f"después de reconectar no dice que anda: {inf.que_hacer}"):
    print("OK: Tailscale desconectado en la laptop se reconecta, queda en unattended y vuelve a probar")

# 3. El servicio de Tailscale parado y en Manual ---------------------------------------------------
w = WindowsFalso()
w.srv = ("parado", "manual")
inf, _ = correr("servicio parado", w)
p = paso(inf, "Servicio de Tailscale")
if esperar("servicio parado", p and p.estado == dc.ARREGLADO and "arreglar_servicio" in w.llamadas,
           f"no arregló el servicio: {p} {w.llamadas}") and \
        esperar("servicio parado", inf.conecta, f"con el servicio arreglado no conecta: {inf.que_hacer}"):
    print("OK: el servicio de Tailscale parado/en Manual queda corriendo y automático")

w = WindowsFalso()
w.srv = ("corriendo", "manual")
w.srv_arreglable = False
inf, _ = correr("servicio en manual", w)
p = paso(inf, "Servicio de Tailscale")
if esperar("servicio en manual", p and p.estado == dc.OJO and inf.conecta,
           f"un servicio que corre en Manual (sin poder cambiarlo) frena la conexión: {p} {inf.que_hacer}"):
    print("OK: el servicio corriendo en Manual que no se puede cambiar avisa sin frenar")

# 4. Tailscale perdió la sesión: no se arregla desde acá, y NO se intenta ---------------------------
w = WindowsFalso()
w.estado_ts = "NeedsLogin"
inf, _ = correr("sesión vencida", w)
if esperar("sesión vencida", not inf.conecta and "up" not in w.llamadas,
           f"intentó reconectar una sesión vencida o dijo que conecta: {inf.conecta} {w.llamadas}") and \
        esperar("sesión vencida", "autorizar" in inf.que_hacer and "Matías" in inf.que_hacer,
                f"no dice que hay que autorizar con Matías: {inf.que_hacer}") and \
        esperar("sesión vencida", paso(inf, "Servicio de stock del local").estado == dc.SIN_REVISAR,
                "culpa al local de algo que es de la laptop"):
    print("OK: Tailscale sin sesión dice que la autorice Matías, sin culpar al local")

# 5. La PC del local apagada ------------------------------------------------------------------------
w = WindowsFalso()
w.peers["nodekey:pc"]["Online"] = False
w.peers["nodekey:pc"]["LastSeen"] = (AHORA - timedelta(hours=3, minutes=5)).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")
inf, _ = correr("pc apagada", w)
if esperar("pc apagada", not inf.conecta and "prendida" in inf.que_hacer and "hace 3 horas" in inf.que_hacer,
           f"no dice que la PC está apagada y desde cuándo: {inf.que_hacer}") and \
        esperar("pc apagada", not [l for l in w.llamadas if isinstance(l, tuple) and l[0] == "http"],
                "le pegó a la PC sabiendo que está desconectada"):
    print("OK: la PC del local desconectada: dice que la prendan y desde cuándo no está")

# 6. El servicio de stock caído (la PC contesta en el 8766) -----------------------------------------
w = WindowsFalso()
w.http = {f"http://{IP_PC}:8766/api/salud": (200, {"ok": True, "servicio": dc.FIRMA_CELULAR})}
inf, _ = correr("servicio de stock caído", w)
if esperar("servicio de stock caído", not inf.conecta and "servicio de stock" in inf.que_hacer
           and "10" in inf.que_hacer, f"no dice que es el servicio de stock: {inf.que_hacer}"):
    print("OK: la PC conectada sin el servicio de stock: dice que se levanta solo y cuándo probar")

# 7. El token no es el de la PC -----------------------------------------------------------------------
w = WindowsFalso()
inf, _ = correr("token", w, carpeta_con_config(token="otro-token-viejo-99"))
if esperar("token", not inf.conecta and "token" in inf.que_hacer and "tipeado" in inf.que_hacer,
           f"no dice que es el token: {inf.que_hacer}"):
    print("OK: un token que la PC no acepta lo dice, y que se copia (no se tipea)")

# 8. La PC del local cambió de dirección en Tailscale ------------------------------------------------
w = WindowsFalso()
w.peers["nodekey:pc"]["TailscaleIPs"] = [IP_NUEVA]
w.peers["nodekey:otra"] = {"HostName": "celu", "OS": "android", "TailscaleIPs": ["100.70.70.70"], "Online": True}
w.http = {f"http://{IP_NUEVA}:8765/health": health_pc}
inf, carpeta = correr("dirección nueva", w)
from pos_core import config
paths.set_base_override(carpeta)
guardado = config.cargar_config(estricto=True)["conexion_remota"]
copias = glob.glob(os.path.join(carpeta, "config.ini.antes_revision_*"))
mandados = [l for l in w.llamadas if isinstance(l, tuple) and l[0] == "http" and l[2] == TOKEN]
if esperar("dirección nueva", guardado.get("url") == f"http://{IP_NUEVA}:8765" and guardado.get("token") == TOKEN,
           f"no corrigió la dirección o perdió el token: {dict(guardado)}") and \
        esperar("dirección nueva", copias and IP_PC in open(copias[0], encoding="utf-8").read(),
                "no dejó la copia del config.ini de antes") and \
        esperar("dirección nueva", inf.conecta, f"con la dirección corregida no conecta: {inf.que_hacer}") and \
        esperar("dirección nueva", len([p for p in inf.pasos if p.nombre == "PC del local en Tailscale"]) == 1,
                "la fila de la PC del local salió dos veces") and \
        esperar("dirección nueva", all(IP_NUEVA in l[1] for l in mandados),
                f"mandó el token a otra compu: {[l[1] for l in mandados]}"):
    print("OK: la PC con otra dirección se encuentra (por su API y el token), se corrige y queda copia")

# 9. Dos compus con la API de Otter: no se adivina ----------------------------------------------------
w = WindowsFalso()
w.peers["nodekey:pc"]["TailscaleIPs"] = [IP_NUEVA]
w.peers["nodekey:otra"] = {"HostName": "otro-local", "OS": "windows", "TailscaleIPs": ["100.70.70.70"], "Online": True}
w.http = {f"http://{IP_NUEVA}:8765/health": health_pc, "http://100.70.70.70:8765/health": health_pc}
inf, carpeta = correr("dos candidatas", w)
paths.set_base_override(carpeta)
if esperar("dos candidatas", config.cargar_config(estricto=True)["conexion_remota"]["url"] == f"http://{IP_PC}:8765",
           "con dos compus candidatas cambió la dirección igual") and \
        esperar("dos candidatas", not [l for l in w.llamadas if isinstance(l, tuple) and l[2]],
                "con dos candidatas mandó el token"):
    print("OK: con dos compus de Otter en la red no se elige ninguna ni se manda el token")

# 10. Un proxy de Windows que se lleva la conexión --------------------------------------------------
w = WindowsFalso()
w.proxy = ("http://10.0.0.1:3128", "windows")
inf, _ = correr("proxy", w)
p = paso(inf, "Proxy de Windows")
if esperar("proxy", p and p.estado == dc.ARREGLADO and ("proxy", ("100.*",)) in w.llamadas,
           f"no agregó la excepción 100.*: {p} {w.llamadas}") and \
        esperar("proxy", inf.conecta, f"con el proxy salteado no dice que anda: {inf.que_hacer}"):
    print("OK: el proxy de Windows queda salteado para Tailscale (excepción 100.*)")

w = WindowsFalso()
w.proxy = ("http://10.0.0.1:3128", "variables")
inf, _ = correr("proxy por variables", w)
if esperar("proxy por variables", not inf.conecta and "proxy" in inf.que_hacer
           and not [l for l in w.llamadas if isinstance(l, tuple) and l[0] == "proxy"],
           f"un proxy por variables de entorno: {inf.que_hacer} {w.llamadas}"):
    print("OK: un proxy por variables de entorno no se toca, y se dice")

# 11. Sin internet, Tailscale sin instalar, sin la conexión guardada --------------------------------
w = WindowsFalso()
w.internet = "no_contesta"
inf, _ = correr("sin internet", w)
esperar("sin internet", "no tiene internet" in inf.que_hacer, f"sin internet dice otra cosa: {inf.que_hacer}")
w = WindowsFalso()
w.instalado = False
inf, _ = correr("sin tailscale", w)
esperar("sin tailscale", "no está instalado" in inf.que_hacer, f"sin Tailscale dice otra cosa: {inf.que_hacer}")
w = WindowsFalso()
inf, _ = correr("sin config", w, carpeta_con_config(con_config=False))
if esperar("sin config", "no tiene guardada la conexión" in inf.que_hacer,
           f"sin la conexión guardada dice otra cosa: {inf.que_hacer}"):
    print("OK: sin internet, sin Tailscale o sin la conexión guardada, dice cuál")

# 12. La autorización de Tailscale por vencer -----------------------------------------------------
w = WindowsFalso()
w.vence = (AHORA + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
inf, _ = correr("vence", w)
p = paso(inf, "Autorización de Tailscale")
if esperar("vence", p and p.estado == dc.OJO and inf.conecta, f"no avisa que la llave vence: {p}"):
    print("OK: la autorización de Tailscale por vencer se avisa (sin frenar la conexión)")

# 13. Solo revisar: no cambia NADA ---------------------------------------------------------------
w = WindowsFalso()
w.estado_ts = "Stopped"
w.srv = ("corriendo", "manual")
w.proxy = ("http://10.0.0.1:3128", "windows")
w.peers["nodekey:pc"]["TailscaleIPs"] = [IP_NUEVA]
w.http = {f"http://{IP_NUEVA}:8765/health": health_pc}
carpeta = carpeta_con_config()
antes = open(os.path.join(carpeta, "config.ini"), encoding="utf-8").read()
inf, _ = correr("solo revisar", w, carpeta, arreglar=False)
cambios = [l for l in w.llamadas if l in ("up", "unattended", "arreglar_servicio")
           or (isinstance(l, tuple) and l[0] == "proxy")]
if esperar("solo revisar", not cambios and open(os.path.join(carpeta, "config.ini"), encoding="utf-8").read() == antes
           and not glob.glob(os.path.join(carpeta, "config.ini.antes_*")), f"revisando cambió algo: {cambios}"):
    print("OK: solo revisar no toca Tailscale, el servicio, el proxy ni el config.ini")

# Corrido desde el pendrive del Actualizador (22/12/2026, en la laptop de Leo): al lado del .exe
# está D:\DuenoRemoto, la copia del build, con el .exe y SIN config.ini. Se tomaba esa y decía
# "no tiene guardada la conexión" con la de C:\Otter intacta.
pendrive = tempfile.mkdtemp(prefix="pendrive_")
os.makedirs(os.path.join(pendrive, "DuenoRemoto"))
open(os.path.join(pendrive, "DuenoRemoto", "DuenoRemoto.exe"), "wb").close()
instalada = carpeta_con_config()
raices_antes = dc.RAICES_DUENO
dc.RAICES_DUENO = [os.path.dirname(instalada)]
try:
    elegida = dc.buscar_carpeta_dueno(dc.carpetas_candidatas(pendrive))
    if esperar("desde el pendrive", os.path.samefile(elegida, instalada),
               f"tomó {elegida} en vez del Dueño Remoto instalado"):
        print("OK: corrido desde el pendrive del build, revisa el Dueño Remoto instalado")
    # La instalada sin config.ini (nunca conectó, o se perdió): igual es ESA, no la del pendrive.
    os.remove(os.path.join(instalada, "config.ini"))
    elegida = dc.buscar_carpeta_dueno(dc.carpetas_candidatas(pendrive))
    if esperar("instalada sin config", os.path.samefile(elegida, instalada),
               f"sin config.ini tomó {elegida} en vez del Dueño Remoto instalado"):
        print("OK: sin conexión guardada, también revisa el instalado y no el del pendrive")
finally:
    dc.RAICES_DUENO = raices_antes

# --------------------------------------------------------------------------------------------- #
# Con piezas de verdad
# --------------------------------------------------------------------------------------------- #
import urllib.request

if urllib.request._proxy_bypass_winreg_override("100.101.102.103", "<local>;100.*") and \
        not urllib.request._proxy_bypass_winreg_override("8.8.8.8", "<local>;100.*"):
    print("OK: la excepción 100.* saltea el proxy para Tailscale y solo para Tailscale")
else:
    fallos.append("urllib no entiende la excepción 100.* como la escribe la revisión")

# La API remota levantada de verdad, con un proxy muerto configurado como en la laptop de Leo.
base = tempfile.mkdtemp(prefix="conexion_api_")
paths.set_base_override(base)
from pos_core import db
db.preparar_base()
from services import remote_api
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
puerto = s.getsockname()[1]
s.close()
servidor = remote_api.iniciar_servidor(puerto=puerto, token=TOKEN, escuchar_en="127.0.0.1")
time.sleep(0.3)
guardado_env = {k: os.environ.get(k) for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
                                                 "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")}
try:
    for k in guardado_env:
        os.environ.pop(k, None)
    os.environ["HTTP_PROXY"] = os.environ["http_proxy"] = "http://127.0.0.1:9"
    real = dc.SistemaWindows()
    url = f"http://127.0.0.1:{puerto}/health"
    r_bien, r_mal = real.http_json(url, token=TOKEN), real.http_json(url, token="otro")
    if esperar("http de verdad", r_bien == (200, {"ok": True}) and r_mal[0] == 401
               and str(r_mal[1].get("error", "")).startswith("token inv"),
               f"la revisión no habla bien con la API remota: {r_bien} {r_mal}"):
        print("OK: la revisión habla con la API remota de verdad, sin el proxy (token bueno y malo)")
    proxy, origen = real.proxy_para(f"http://{IP_PC}:8765/health")
    esperar("proxy de verdad", proxy and origen == "variables",
            f"no ve el proxy de las variables de entorno: {proxy!r} {origen!r}")

    from pos_core.dueno_backend import RemoteBackend
    backend = RemoteBackend(f"http://127.0.0.1:{puerto}", TOKEN)
    try:
        backend.alerts.obtener_umbral_global()
        rpc = True
    except Exception as e:
        rpc = f"{type(e).__name__}: {e}"
    if esperar("dueño remoto con proxy", backend.verificar_conexion() and rpc is True,
               f"con un proxy configurado el Dueño Remoto no llega al local (antes del 22/12 pasaba): {rpc}"):
        print("OK: el Dueño Remoto llega al local aunque Windows tenga un proxy configurado")

    for k in ("HTTP_PROXY", "http_proxy"):
        os.environ.pop(k, None)
    if os.name != "nt":
        esperar("sin proxy", real.proxy_para(f"http://{IP_PC}:8765/health") == ("", ""),
                "sin proxy configurado dice que hay uno")

    # La revisión entera con el sistema de verdad, sin arreglar: que no se caiga en ningún paso.
    carpeta = carpeta_con_config(url=f"http://127.0.0.1:{puerto}")
    inf = dc.revisar(real, carpeta_dueno=carpeta, arreglar=False)
    esperar("revisión de verdad", inf.que_hacer and TOKEN not in inf.texto(),
            f"la revisión de verdad no terminó bien: {inf.texto()}")
    if not [p for p in inf.pasos if p.estado == dc.SIN_REVISAR and "no se pudo revisar" in p.detalle]:
        print("OK: la revisión con el sistema de verdad corre entera sin caerse")
    else:
        fallos.append("un paso de la revisión de verdad se cayó: " + inf.texto())
finally:
    for k, v in guardado_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    servidor.shutdown()

# El registro de Windows: un proxy configurado, la excepción, y todo como estaba.
if os.name == "nt":
    import winreg
    clave = dc._CLAVE_INTERNET
    nombres = ("ProxyEnable", "ProxyServer", "ProxyOverride")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave, 0, winreg.KEY_READ) as k:
        antes = {}
        for n in nombres:
            try:
                antes[n] = winreg.QueryValueEx(k, n)
            except OSError:
                antes[n] = None
    env_antes = {k: os.environ.pop(k, None) for k in list(guardado_env)}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, "127.0.0.1:9")
            winreg.SetValueEx(k, "ProxyOverride", 0, winreg.REG_SZ, "<local>")
        real = dc.SistemaWindows()
        url = f"http://{IP_PC}:8765/health"
        con, origen = real.proxy_para(url)
        ok_agregar = real.agregar_excepciones_proxy(dc.EXCEPCIONES_PROXY)
        sin, _ = real.proxy_para(url)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave, 0, winreg.KEY_READ) as k:
            override = winreg.QueryValueEx(k, "ProxyOverride")[0]
        if esperar("registro", con and origen == "windows" and ok_agregar and not sin
                   and override == "<local>;100.*", f"registro: {con!r} {origen} {sin!r} {override!r}"):
            print("OK (Windows): el proxy del registro se ve, y con 100.* el Dueño Remoto lo saltea")
    finally:
        for k, v in env_antes.items():
            if v is not None:
                os.environ[k] = v
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave, 0, winreg.KEY_SET_VALUE) as k:
            for n, v in antes.items():
                if v is None:
                    try:
                        winreg.DeleteValue(k, n)
                    except OSError:
                        pass
                else:
                    winreg.SetValueEx(k, n, 0, v[1], v[0])

# --------------------------------------------------------------------------------------------- #
# La ventana: el botón, lo que se ve y el informe en el Escritorio
# --------------------------------------------------------------------------------------------- #
from apps.conexion.main import AppConexion, NOMBRE_INFORME

w = WindowsFalso()
w.estado_ts = "Stopped"
escritorio = tempfile.mkdtemp(prefix="escritorio_")
app = AppConexion(sistema=w, carpeta_dueno=carpeta_con_config(), carpeta_informe=escritorio)
app.update()
app.boton.invoke()
limite = time.time() + 30
while (app.trabajando or app.informe is None) and time.time() < limite:
    app.update()
    time.sleep(0.05)
app.update()
filas = [app.grilla.item(i, "values") for i in app.grilla.get_children()]
ruta = os.path.join(escritorio, NOMBRE_INFORME)
texto = open(ruta, encoding="utf-8-sig").read() if os.path.isfile(ruta) else ""
if esperar("ventana", any(f[0] == dc.ARREGLADO and f[1] == "Tailscale conectado" for f in filas),
           f"la tabla no muestra lo arreglado: {filas}") and \
        esperar("ventana", app.lbl_veredicto.cget("text").startswith("ARREGLADO"),
                f"la línea grande dice otra cosa: {app.lbl_veredicto.cget('text')}") and \
        esperar("ventana", texto and "CONECTA: SI" in texto and TOKEN not in texto and not _IP.search(texto),
                f"el informe del Escritorio falta o trae secretos:\n{texto}") and \
        esperar("ventana", app.boton.cget("text") == "REVISAR DE NUEVO" and not app.boton.instate(["disabled"]),
                "el botón no quedó listo para revisar de nuevo"):
    print("OK: la ventana muestra cada paso, la línea grande y deja el informe en el Escritorio")
app.destroy()

# --autoprueba (lo que corre el CI sobre el .exe): sin ventana, revisa sin arreglar y escribe.
salida = os.path.join(tempfile.mkdtemp(prefix="autoprueba_"), "informe.txt")
raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
r = subprocess.run([sys.executable, os.path.join(raiz, "apps", "conexion", "main.py"), "--autoprueba", salida],
                   capture_output=True, text=True, timeout=180)
contenido = open(salida, encoding="utf-8").read() if os.path.isfile(salida) else ""
if esperar("autoprueba", r.returncode == 0 and "Qué se revisó" in contenido,
           f"--autoprueba salió con {r.returncode}: {contenido or r.stderr[-2000:]}"):
    print("OK: --autoprueba revisa sin ventana y escribe el informe")

paths.set_base_override(base_original)
if fallos:
    print("\nFALLAS:")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("\nTodo OK")

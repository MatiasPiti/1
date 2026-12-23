"""Por qué el Dueño Remoto no conecta: revisado, y arreglado si se puede, desde la laptop de Leo.

Leo tiene internet y el Dueño Remoto no entra. Las causas están en tres lugares, y desde la laptop
solo se pueden ARREGLAR las de la laptop; las otras se dicen con nombre y apellido, para que no se
pierda tiempo mirando IPs y tokens cuando lo que pasa es que la PC del local está apagada (lo que se
aprendió en septiembre: "Tailscale en verde" no dice nada de lo que hay más arriba).

  En la laptop, se arreglan solas:
    - el servicio de Tailscale parado o en Manual (no vuelve después de reiniciar),
    - Tailscale desconectado: se apagó desde el ícono, o se cerró el ícono sin el modo "unattended"
      (en Windows, salir del ícono desconecta). Se vuelve a conectar y se deja en "unattended",
    - un proxy de Windows que se lleva la conexión: el Dueño Remoto anterior al 22/12/2026 mandaba
      sus pedidos por el proxy del sistema (requests lo lee del registro), y un proxy no llega a la
      red de Tailscale. Se agrega 100.* a las excepciones del proxy: lo demás queda igual,
    - la dirección de la PC del local cambió en Tailscale (la PC entró de nuevo a la red): se busca
      la PC que tiene la API de Otter y acepta el token de esta laptop, y se corrige la dirección.
  En la laptop, no se arreglan solas (se dice qué hacer):
    - sin internet, Tailscale sin instalar, Tailscale que perdió la sesión con la cuenta (autorizar
      de nuevo es con la cuenta de Matías: lo hace él), la red de la casa en el rango de Tailscale.
  En la PC del local o en el medio (se dice cuál):
    - la PC apagada, suspendida o sin internet (Tailscale la ve desconectada),
    - el servicio de stock caído: la PC contesta en el 8766 (la API del celular) y no en el 8765,
    - el token de la laptop que no es el de la PC.

Nada de lo que devuelve muestra una IP, el token ni la cuenta de Tailscale: el informe termina en el
Escritorio y en una foto, y una foto es un chat igual (regla 4).

La lógica no toca Windows directamente: todo pasa por un `Sistema` (SistemaWindows en la laptop, uno
de mentira en las pruebas), así cada caso se prueba en Linux. Las funciones de SistemaWindows que no
dependen de Tailscale se prueban de verdad en el CI de Windows.
"""

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

PUERTO_REMOTO = 8765
PUERTO_CELULAR = 8766
FIRMA_CELULAR = "otter-api-celular"
SERVICIO_TAILSCALE = "Tailscale"
# Dónde instala el Dueño Remoto el Instalador (C:\Otter) y dónde lo busca el Actualizador.
RAICES_DUENO = [r"C:\Otter", r"C:\DuenoRemoto"]
DIAS_AVISO_LLAVE = 14
# Las direcciones de Tailscale (100.64.0.0/10). Un patrón del registro de Windows, no un rango:
# es lo que entiende la lista de excepciones del proxy (y urllib, que la lee igual).
EXCEPCIONES_PROXY = ("100.*",)

BIEN = "SI"
MAL = "NO"
ARREGLADO = "ARREGLADO"
OJO = "OJO"
SIN_REVISAR = "-"

_IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_IPV6_TS = re.compile(r"\bfd7a:[0-9a-f:]+", re.I)
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")


def tapar(texto: str, secretos=()) -> str:
    """Saca del texto las IPs, las cuentas (el tailnet se llama como el correo) y los secretos."""
    texto = str(texto)
    for s in secretos:
        if s and len(s) >= 4:
            texto = texto.replace(s, "[TAPADO]")
    texto = _IPV4.sub("x.x.x.x", texto)
    texto = _IPV6_TS.sub("[IPv6]", texto)
    return _CORREO.sub("[cuenta]", texto)


@dataclass
class Paso:
    nombre: str
    estado: str
    detalle: str = ""


@dataclass
class Informe:
    pasos: list = field(default_factory=list)
    conecta: bool = False
    que_hacer: str = ""
    arreglos: list = field(default_factory=list)
    tecnico: list = field(default_factory=list)
    secretos: tuple = ()

    def texto(self) -> str:
        ahora = datetime.now().strftime("%d/%m/%Y %H:%M")
        ancho = max([len(p.nombre) for p in self.pasos] + [4])
        filas = [f"{p.estado:<10} {p.nombre:<{ancho}}  {p.detalle}" for p in self.pasos]
        partes = [f"Otter - Revisión de la conexión del Dueño Remoto ({ahora})", "",
                  "CONECTA: " + ("SI" if self.conecta else "NO"), "", self.que_hacer, "",
                  f"{'Resultado':<10} {'Qué se revisó':<{ancho}}  Detalle",
                  *filas]
        if self.arreglos:
            partes += ["", "Lo que se arregló:", *[f"  - {a}" for a in self.arreglos]]
        if self.tecnico:
            partes += ["", "Para Matías:", *[f"  {t}" for t in self.tecnico]]
        return tapar("\n".join(partes) + "\n", self.secretos)


# --------------------------------------------------------------------------------------------- #
# La conexión guardada en la laptop (config.ini del Dueño Remoto, sección [conexion_remota])
# --------------------------------------------------------------------------------------------- #

def carpetas_candidatas(carpeta_del_programa: str = "") -> list:
    """Dónde puede estar la carpeta del Dueño Remoto, en orden.

    Si este programa está al lado del Dueño Remoto (C:\\Otter\\OtterConexion.exe), se mira primero
    ahí; después donde lo instalan el Instalador y el Actualizador.
    """
    raices = []
    if carpeta_del_programa:
        raices += [carpeta_del_programa, os.path.dirname(carpeta_del_programa)]
    raices += RAICES_DUENO
    vistas, carpetas = set(), []
    for raiz in raices:
        for c in (os.path.join(raiz, "DuenoRemoto"), raiz):
            clave = os.path.normcase(os.path.abspath(c))
            if clave not in vistas:
                vistas.add(clave)
                carpetas.append(c)
    return carpetas


def _tiene_conexion_guardada(carpeta: str) -> bool:
    ini = os.path.join(carpeta, "config.ini")
    if not os.path.isfile(ini):
        return False
    try:
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            return "[conexion_remota]" in f.read()
    except OSError:
        return False


def _en_raiz_habitual(carpeta: str, raices: list) -> bool:
    c = os.path.normcase(os.path.abspath(carpeta))
    for r in raices:
        r = os.path.normcase(os.path.abspath(r))
        if c == r or c.startswith(r.rstrip("\\/") + os.sep):
            return True
    return False


def buscar_carpeta_dueno(candidatas: list, raices: list = None) -> str:
    """La carpeta del Dueño Remoto INSTALADO, la que tiene la conexión guardada.

    Primero, la que tiene un config.ini con [conexion_remota]: es donde el Dueño Remoto la guarda.
    Si ninguna, la que tiene DuenoRemoto.exe, prefiriendo donde lo instalan (C:\\Otter). El orden
    importa (22/12/2026): corrido desde el pendrive del Actualizador, al lado está D:\\DuenoRemoto,
    la copia del build, con el .exe y sin config.ini (regla 3). Se tomaba esa y la revisión decía
    "no tiene guardada la conexión" con la de C:\\Otter intacta.
    """
    raices = RAICES_DUENO if raices is None else raices
    for c in candidatas:
        if _tiene_conexion_guardada(c):
            return c
    con_exe = [c for c in candidatas if os.path.isfile(os.path.join(c, "DuenoRemoto.exe"))]
    for c in con_exe:
        if _en_raiz_habitual(c, raices):
            return c
    return con_exe[0] if con_exe else ""


def leer_conexion(carpeta: str) -> dict:
    """{"url", "token"} del config.ini de esa carpeta; vacíos si no está o no se puede leer.

    Se lee con pos_core.config (el mismo código que usa el Dueño Remoto) apuntado a esa carpeta.
    """
    from pos_core import config, paths
    if not carpeta or not os.path.isfile(os.path.join(carpeta, "config.ini")):
        return {"url": "", "token": "", "error": "no_esta"}
    paths.set_base_override(carpeta)
    try:
        cfg = config.cargar_config(estricto=True)
    except Exception:
        return {"url": "", "token": "", "error": "ilegible"}
    seccion = cfg["conexion_remota"] if cfg.has_section("conexion_remota") else {}
    return {"url": (seccion.get("url") or "").strip(), "token": (seccion.get("token") or "").strip(),
            "error": ""}


def guardar_url(carpeta: str, url_nueva: str) -> bool:
    """Cambia SOLO la dirección. Deja una copia del config.ini de antes al lado.

    Se lee en modo estricto: si el archivo no se pudo leer entero, no se escribe (si no, se
    pisaría con los valores por defecto y el token se perdería, que es justo lo que no se puede
    recuperar sin tipearlo).
    """
    from pos_core import config, paths
    paths.set_base_override(carpeta)
    ruta = os.path.join(carpeta, "config.ini")
    try:
        copia = f"{ruta}.antes_revision_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        shutil.copy2(ruta, copia)
        with config._candado_config():
            cfg = config.cargar_config(estricto=True)
            if not cfg.has_section("conexion_remota"):
                cfg.add_section("conexion_remota")
            cfg.set("conexion_remota", "url", url_nueva)
            config.guardar_config(cfg)
        return leer_conexion(carpeta)["url"] == url_nueva
    except Exception:
        return False


def separar_url(url: str):
    """(host, puerto) de lo que guardó el Dueño Remoto ("http://100.x.y.z:8765" o sin http://)."""
    url = (url or "").strip()
    if not url:
        return None, None
    if "://" not in url:
        url = "http://" + url
    try:
        partes = urlsplit(url)
        return partes.hostname, (partes.port or PUERTO_REMOTO)
    except ValueError:
        return None, None


def _es_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


# --------------------------------------------------------------------------------------------- #
# Lo que dice Tailscale
# --------------------------------------------------------------------------------------------- #

def _fecha(texto):
    """Una fecha de Tailscale ("2027-03-01T12:00:00Z", con o sin nanosegundos), o None."""
    if not texto or str(texto).startswith("0001-"):
        return None
    t = str(texto).replace("Z", "+00:00")
    t = re.sub(r"(\.\d{6})\d+", r"\1", t)
    try:
        f = datetime.fromisoformat(t)
    except ValueError:
        return None
    return f if f.tzinfo else f.replace(tzinfo=timezone.utc)


def _hace(fecha, ahora) -> str:
    if fecha is None:
        return "nunca"
    seg = max(0, (ahora - fecha).total_seconds())
    if seg < 120:
        return "hace un momento"
    if seg < 7200:
        return f"hace {int(seg // 60)} minutos"
    if seg < 172800:
        return f"hace {int(seg // 3600)} horas"
    return f"hace {int(seg // 86400)} días"


def buscar_pc(status: dict, host: str):
    """El peer de Tailscale que es la PC del local, por IP o por nombre. None si no está."""
    if not status or not host:
        return None
    host_l = host.lower().rstrip(".")
    for peer in (status.get("Peer") or {}).values():
        ips = peer.get("TailscaleIPs") or []
        nombre_dns = (peer.get("DNSName") or "").lower().rstrip(".")
        nombre = (peer.get("HostName") or "").lower()
        if host in ips or host_l == nombre_dns or host_l == nombre or \
                (nombre_dns and nombre_dns.split(".")[0] == host_l):
            return peer
    return None


def _ipv4_del_peer(peer: dict) -> str:
    for ip in peer.get("TailscaleIPs") or []:
        if "." in ip:
            return ip
    return ""


# --------------------------------------------------------------------------------------------- #
# El Sistema de verdad (Windows)
# --------------------------------------------------------------------------------------------- #

_SIN_VENTANA = {}
if os.name == "nt":
    _SIN_VENTANA = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}

_CLAVE_INTERNET = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"


class SistemaWindows:
    """Las preguntas y los arreglos de verdad. Ningún método lanza."""

    def ahora(self):
        return datetime.now(timezone.utc)

    def dormir(self, segundos: float) -> None:
        time.sleep(segundos)

    # --- internet y conexiones ---------------------------------------------------------------
    def tcp(self, host: str, puerto: int, timeout: float = 6) -> str:
        """'ok' | 'rechazado' | 'no_contesta' | 'sin_dns' | 'error'."""
        try:
            with socket.create_connection((host, int(puerto)), timeout=timeout):
                return "ok"
        except socket.gaierror:
            return "sin_dns"
        except ConnectionRefusedError:
            return "rechazado"
        except (socket.timeout, TimeoutError):
            return "no_contesta"
        except OSError:
            return "error"

    def http_json(self, url: str, token: str = "", timeout: float = 8):
        """GET -> (status | None, dict | None), SIN proxy. Un 401 con su JSON también se devuelve."""
        import urllib.error
        import urllib.request
        pedido = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
        try:
            abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with abridor.open(pedido, timeout=timeout) as r:
                    status, cuerpo = r.status, r.read(65536)
            except urllib.error.HTTPError as e:
                status = e.code
                try:
                    cuerpo = e.read(65536)
                except Exception:
                    cuerpo = b""
        except Exception:
            return None, None
        try:
            datos = json.loads(cuerpo.decode("utf-8"))
        except Exception:
            datos = None
        return status, (datos if isinstance(datos, dict) else None)

    # --- proxy -------------------------------------------------------------------------------
    def proxy_para(self, url: str):
        """(proxy, origen) que usaría el Dueño Remoto anterior para esa dirección.

        origen: 'variables' (HTTP_PROXY y parecidas) o 'windows' (el registro). ("", "") si no
        pasa por ningún proxy; (None, "") si no se pudo saber. Es la MISMA cuenta que hace requests.
        """
        try:
            from requests.utils import get_environ_proxies
            proxies = get_environ_proxies(url) or {}
        except Exception:
            return None, ""
        proxy = proxies.get("http") or proxies.get("all") or ""
        if not proxy:
            return "", ""
        variables = any(os.environ.get(v) for v in
                        ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"))
        return proxy, ("variables" if variables else "windows")

    def agregar_excepciones_proxy(self, patrones) -> bool:
        """Suma los patrones a 'No usar proxy para' de Windows (HKCU), sin sacar nada."""
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLAVE_INTERNET, 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                try:
                    actual = str(winreg.QueryValueEx(k, "ProxyOverride")[0] or "")
                except OSError:
                    actual = ""
                partes = [p.strip() for p in actual.split(";") if p.strip()]
                for p in patrones:
                    if p not in partes:
                        partes.append(p)
                winreg.SetValueEx(k, "ProxyOverride", 0, winreg.REG_SZ, ";".join(partes))
            return True
        except Exception:
            return False

    # --- servicios y placas --------------------------------------------------------------------
    def servicio(self, nombre: str):
        """(estado, arranque): ('corriendo'|'parado'|'no_instalado'|'desconocido', 'auto'|...)."""
        from pos_core import servicio_windows as sw
        return sw.estado(nombre), sw.tipo_de_arranque(nombre)

    def arreglar_servicio(self, nombre: str) -> bool:
        from pos_core import servicio_windows as sw
        sw.poner_en_automatico(nombre)
        ok, _ = sw.arrancar(nombre, espera_s=20)
        return ok and sw.tipo_de_arranque(nombre) == "auto"

    def placas_en_rango_tailscale(self) -> list:
        from pos_core import servicio_windows as sw
        return sw.placas_lan_en_rango_tailscale()

    # --- Tailscale -----------------------------------------------------------------------------
    def tailscale_exe(self) -> str:
        candidatos = [os.path.join(os.environ.get(v, ""), "Tailscale", "tailscale.exe")
                      for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if os.environ.get(v)]
        candidatos += [r"C:\Program Files\Tailscale\tailscale.exe", shutil.which("tailscale") or ""]
        for c in candidatos:
            if c and os.path.isfile(c):
                return c
        return ""

    def _tailscale(self, *args, timeout: float = 30):
        exe = self.tailscale_exe()
        if not exe:
            return None, "", "no está instalado"
        try:
            r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, **_SIN_VENTANA)
            return r.returncode, r.stdout or "", r.stderr or ""
        except subprocess.TimeoutExpired:
            return None, "", "tardó demasiado"
        except Exception as e:
            return None, "", str(e)

    def tailscale_status(self):
        """El JSON de `tailscale status --json`, o algo con BackendState deducido, o None."""
        _codigo, salida, error = self._tailscale("status", "--json", timeout=20)
        texto = salida.strip()
        if texto.startswith("{"):
            try:
                return json.loads(texto)
            except ValueError:
                pass
        todo = (salida + "\n" + error).lower()
        if "stopped" in todo:
            return {"BackendState": "Stopped"}
        if "logged out" in todo or "needslogin" in todo or "log in at" in todo:
            return {"BackendState": "NeedsLogin"}
        return None

    def tailscale_up(self) -> bool:
        """`tailscale up` sin opciones: con la sesión hecha solo vuelve a conectar (no cambia nada
        de la configuración). Si hubiera que repetir opciones, Tailscale lo dice y no aplica nada."""
        codigo, _s, _e = self._tailscale("up", timeout=45)
        return codigo == 0

    def tailscale_unattended(self) -> bool:
        """Que Tailscale siga conectado aunque se cierre el ícono o la sesión de Windows. `set`
        cambia SOLO esa preferencia (con `up` habría que repetir todas: ver CLAUDE.md)."""
        codigo, _s, _e = self._tailscale("set", "--unattended=true", timeout=30)
        return codigo == 0


# --------------------------------------------------------------------------------------------- #
# La revisión
# --------------------------------------------------------------------------------------------- #

def _esperar_estado(sistema, intentos: int = 10):
    """El estado de Tailscale, esperando si está arrancando (Starting/NoState)."""
    status = sistema.tailscale_status()
    for _ in range(intentos):
        estado = (status or {}).get("BackendState")
        if estado not in ("Starting", "NoState"):
            break
        sistema.dormir(2)
        status = sistema.tailscale_status()
    return status


def _buscar_pc_de_nuevo(sistema, status: dict, puerto: int, token: str, host_viejo: str):
    """La PC del local con otra dirección: la ÚNICA compu conectada de la red que tiene la API
    remota de Otter (contesta /health sin token con 401 "token inválido") y acepta el token de
    esta laptop. El token se manda solo a esa: con dos candidatas no se adivina."""
    candidatas = []
    for peer in (status.get("Peer") or {}).values():
        ip = _ipv4_del_peer(peer)
        if not ip or ip == host_viejo or not peer.get("Online"):
            continue
        if (peer.get("OS") or "windows").lower() != "windows":
            continue  # la PC del local es Windows: un celular o una Linux no son
        if sistema.tcp(ip, puerto, timeout=3) != "ok":
            continue
        codigo, datos = sistema.http_json(f"http://{ip}:{puerto}/health", timeout=5)
        if codigo == 401 and datos and datos.get("ok") is False and \
                str(datos.get("error", "")).startswith("token inv"):
            candidatas.append(ip)
    if len(candidatas) != 1:
        return "", len(candidatas)
    codigo, datos = sistema.http_json(f"http://{candidatas[0]}:{puerto}/health", token=token)
    if codigo == 200 and datos and datos.get("ok") is True:
        return candidatas[0], 1
    return "", 1


def revisar(sistema, carpeta_del_programa: str = "", carpeta_dueno: str = "",
            arreglar: bool = True, avisar=None) -> Informe:
    """Revisa todo, arregla lo que se puede (si `arreglar`) y vuelve a probar al final.

    `avisar(paso)` se llama con cada paso apenas se sabe (la ventana lo va mostrando). Nunca lanza:
    un paso que falla se anota como no revisado y se sigue con el resto.
    """
    inf = Informe()
    problemas = []  # (orden, qué hacer): gana el de menor orden

    def anotar(nombre, estado, detalle=""):
        paso = Paso(nombre, estado, tapar(detalle, inf.secretos))
        inf.pasos.append(paso)
        if avisar:
            try:
                avisar(paso)
            except Exception:
                pass
        return paso

    def problema(orden, texto):
        problemas.append((orden, texto))

    # 1. La conexión guardada en esta laptop -----------------------------------------------------
    carpeta = carpeta_dueno or buscar_carpeta_dueno(carpetas_candidatas(carpeta_del_programa))
    conexion = leer_conexion(carpeta) if carpeta else {"url": "", "token": "", "error": "no_esta"}
    url, token = conexion["url"], conexion["token"]
    inf.secretos = tuple(s for s in (token,) if s)
    host, puerto = separar_url(url)
    if not carpeta:
        anotar("Dueño Remoto en esta laptop", MAL, "no se encontró la carpeta del Dueño Remoto")
        problema(20, "No se encontró el Dueño Remoto en esta laptop (se busca en C:\\Otter). "
                     "Avisale a Matías.")
    elif conexion["error"] == "ilegible":
        anotar("Conexión guardada", MAL, "el config.ini del Dueño Remoto no se puede leer")
        problema(20, "El archivo donde el Dueño Remoto guarda la conexión está dañado. "
                     "Avisale a Matías: hay que cargarla de nuevo (no la tipees vos).")
    elif not url or not token or not host:
        anotar("Conexión guardada", MAL, "falta la dirección o el token de la PC del local")
        problema(20, "Esta laptop no tiene guardada la conexión con la PC del local. "
                     "Avisale a Matías: hay que cargarla de nuevo (no la tipees vos).")
    else:
        anotar("Conexión guardada", BIEN, "dirección y token de la PC del local")

    # 2. Internet ----------------------------------------------------------------------------------
    try:
        red = sistema.tcp("controlplane.tailscale.com", 443)
        if red == "ok":
            anotar("Internet", BIEN, "llega a Tailscale")
        else:
            otra = sistema.tcp("1.1.1.1", 443)
            if otra == "ok" and red == "sin_dns":
                anotar("Internet", MAL, "hay internet pero no se pueden buscar nombres (DNS)")
                problema(10, "Esta laptop tiene internet pero no resuelve nombres (DNS). "
                             "Reiniciá el módem y la laptop; si sigue, avisale a Matías.")
            elif otra == "ok":
                anotar("Internet", MAL, "hay internet pero no llega a Tailscale")
                problema(10, "Esta laptop tiene internet pero algo bloquea Tailscale "
                             "(un antivirus, un firewall o la red). Avisale a Matías.")
            else:
                anotar("Internet", MAL, "esta laptop no tiene internet")
                problema(5, "Esta laptop no tiene internet. Conectala (wifi o cable) y volvé a probar.")
    except Exception as e:
        anotar("Internet", SIN_REVISAR, f"no se pudo revisar ({type(e).__name__})")

    # 3. Tailscale en esta laptop ----------------------------------------------------------------
    status = None
    corriendo = False
    try:
        if not sistema.tailscale_exe():
            anotar("Tailscale instalado", MAL, "no está instalado en esta laptop")
            problema(15, "Tailscale no está instalado en esta laptop: sin él no hay conexión con el "
                         "local. Avisale a Matías.")
        else:
            anotar("Tailscale instalado", BIEN)
            estado_srv, arranque = sistema.servicio(SERVICIO_TAILSCALE)
            if estado_srv == "corriendo" and arranque in ("auto", "desconocido"):
                anotar("Servicio de Tailscale", BIEN, "corriendo" +
                       (" y arranca solo con Windows" if arranque == "auto" else ""))
            elif estado_srv == "no_instalado":
                anotar("Servicio de Tailscale", MAL, "no está registrado en Windows")
                problema(15, "Tailscale está mal instalado en esta laptop. Avisale a Matías.")
            elif arreglar and sistema.arreglar_servicio(SERVICIO_TAILSCALE):
                anotar("Servicio de Tailscale", ARREGLADO,
                       f"estaba {estado_srv}, arranque {arranque}: quedó corriendo y automático")
                inf.arreglos.append("El servicio de Tailscale estaba parado o no arrancaba solo: "
                                    "quedó corriendo y automático.")
            elif estado_srv == "corriendo":
                # Hoy anda: que no arranque solo es un problema del próximo reinicio, no de ahora.
                anotar("Servicio de Tailscale", OJO, f"corriendo, pero no arranca solo con Windows ({arranque})")
                inf.tecnico.append("El servicio de Tailscale de esta laptop no está en Automático: "
                                   "después de reiniciar no va a conectar.")
            else:
                anotar("Servicio de Tailscale", MAL, f"{estado_srv}, arranque {arranque}")
                problema(15, "El servicio de Tailscale de esta laptop no está corriendo. "
                             "Reiniciá la laptop; si sigue, avisale a Matías.")

            status = _esperar_estado(sistema)
            estado = (status or {}).get("BackendState")
            if estado == "Stopped" and arreglar:
                if sistema.tailscale_up():
                    status = _esperar_estado(sistema)
                    estado = (status or {}).get("BackendState")
                if estado == "Running":
                    extra = ""
                    if sistema.tailscale_unattended():
                        extra = " Quedó para que no se corte al cerrar el ícono."
                    anotar("Tailscale conectado", ARREGLADO, "estaba desconectado: se volvió a conectar")
                    inf.arreglos.append("Tailscale estaba desconectado en esta laptop (se apaga "
                                        "desde el ícono o al cerrarlo): se volvió a conectar." + extra)
                    estado = "Running"
                else:
                    estado = estado or "Stopped"
            if estado == "Running":
                corriendo = True
                if not any(p.nombre == "Tailscale conectado" for p in inf.pasos):
                    anotar("Tailscale conectado", BIEN)
            elif estado == "Stopped":
                anotar("Tailscale conectado", MAL, "Tailscale está desconectado en esta laptop")
                problema(16, "Tailscale está desconectado en esta laptop. Abrí Tailscale (el ícono "
                             "al lado del reloj) y tocá Connect; si no conecta, avisale a Matías.")
            elif estado in ("NeedsLogin", "NeedsMachineAuth"):
                anotar("Tailscale conectado", MAL,
                       "perdió la sesión con la cuenta" if estado == "NeedsLogin"
                       else "espera que la aprueben en el panel de Tailscale")
                problema(16, "Tailscale de esta laptop perdió la autorización (se venció o se cerró "
                             "la sesión). Avisale a Matías: hay que volver a autorizarla con su "
                             "cuenta. No entres con otra cuenta.")
            else:
                anotar("Tailscale conectado", MAL, f"estado: {estado or 'no contesta'}")
                problema(16, "No se pudo saber qué le pasa a Tailscale en esta laptop. Reiniciá la "
                             "laptop y volvé a probar; si sigue, avisale a Matías.")

            if status:
                vence = _fecha((status.get("Self") or {}).get("KeyExpiry"))
                if vence is not None and vence - sistema.ahora() < timedelta(days=DIAS_AVISO_LLAVE):
                    anotar("Autorización de Tailscale", OJO, f"vence el {vence.strftime('%d/%m/%Y')}")
                    inf.tecnico.append("La llave de Tailscale de esta laptop vence pronto: en el panel "
                                       "de Tailscale, en esta compu, 'Disable key expiry'.")
                for aviso in (status.get("Health") or [])[:5]:
                    inf.tecnico.append(f"Tailscale avisa: {aviso}")
    except Exception as e:
        anotar("Tailscale", SIN_REVISAR, f"no se pudo revisar ({type(e).__name__})")

    # 4. La red de la casa en el rango de Tailscale -------------------------------------------------
    try:
        placas = sistema.placas_en_rango_tailscale()
        if placas:
            anotar("Red de la casa", OJO, "usa las mismas direcciones que Tailscale: " + ", ".join(placas))
            inf.tecnico.append("Una placa de esta laptop tiene una dirección 100.64.0.0/10 (la red de "
                               "la casa o el módem): choca con Tailscale.")
    except Exception:
        pass

    # 5. La PC del local en Tailscale -----------------------------------------------------------
    pc_en_red = False
    if corriendo and host and token:
        try:
            pc = buscar_pc(status, host)
            if pc is None and arreglar:
                nueva, cuantas = _buscar_pc_de_nuevo(sistema, status, puerto, token, host)
                if nueva and guardar_url(carpeta, f"http://{nueva}:{puerto}"):
                    anotar("PC del local en Tailscale", ARREGLADO,
                           "cambió de dirección: se corrigió en esta laptop")
                    inf.arreglos.append("La PC del local cambió de dirección en Tailscale: se "
                                        "corrigió en esta laptop (quedó una copia de la anterior).")
                    host = nueva
                    pc_en_red = True
                elif cuantas > 1:
                    inf.tecnico.append(f"Hay {cuantas} compus con la API de Otter en la red: no se "
                                       "eligió ninguna.")
            if pc_en_red:
                pass
            elif pc is None:
                anotar("PC del local en Tailscale", MAL, "no figura en la red de esta laptop")
                problema(30, "La PC del local no aparece en la red de Tailscale de esta laptop: puede "
                             "que Tailscale esté con otra cuenta, o que la PC haya salido de la red. "
                             "Avisale a Matías.")
            elif not pc.get("Online"):
                visto = _hace(_fecha(pc.get("LastSeen")), sistema.ahora())
                anotar("PC del local en Tailscale", MAL, f"desconectada (conectada por última vez {visto})")
                problema(30, "La PC del local no está conectada: está apagada, suspendida o sin "
                             f"internet (estuvo conectada por última vez {visto}). Fijate que esté "
                             "prendida; si lo está, reiniciala. Si sigue, avisale a Matías.")
            else:
                pc_en_red = True
                anotar("PC del local en Tailscale", BIEN, "conectada")
        except Exception as e:
            anotar("PC del local en Tailscale", SIN_REVISAR, f"no se pudo revisar ({type(e).__name__})")

    # 6. El programa de la PC del local que atiende al Dueño Remoto (8765) y el token ----------
    contesta_bien = False
    if host and token and corriendo and not pc_en_red:
        anotar("Servicio de stock del local", SIN_REVISAR, "sin la PC conectada no se puede probar")
    elif host and token:
        try:
            codigo, datos = sistema.http_json(f"http://{host}:{puerto}/health", token=token)
            if codigo == 200 and datos and datos.get("ok") is True:
                contesta_bien = True
                anotar("Servicio de stock del local", BIEN, "contesta")
                anotar("Token de esta laptop", BIEN, "lo acepta")
            elif not corriendo:
                # Con Tailscale caído en esta laptop no se llega: no es culpa del local.
                anotar("Servicio de stock del local", SIN_REVISAR,
                       "sin Tailscale conectado no se puede probar")
            elif codigo == 401:
                anotar("Servicio de stock del local", BIEN, "contesta")
                anotar("Token de esta laptop", MAL, "la PC del local no lo acepta")
                problema(40, "La PC del local contesta, pero no acepta el token guardado en esta "
                             "laptop. Avisale a Matías: hay que cargarlo de nuevo, copiado de la PC "
                             "(nunca tipeado).")
            else:
                _c, c_datos = sistema.http_json(f"http://{host}:{PUERTO_CELULAR}/api/salud", timeout=6)
                if c_datos and c_datos.get("servicio") == FIRMA_CELULAR:
                    anotar("Servicio de stock del local", MAL,
                           "la PC contesta (API del celular) pero el servicio de stock no")
                    problema(35, "La PC del local está prendida y conectada, pero el programa que "
                                 "atiende al Dueño Remoto (el servicio de stock) no contesta. Se "
                                 "levanta solo en 5 minutos: probá de nuevo en 10. Si sigue, avisale "
                                 "a Matías (lo arregla desde su casa).")
                else:
                    anotar("Servicio de stock del local", MAL, "la PC está conectada pero no contesta nada")
                    problema(35, "La PC del local figura conectada pero no contesta: puede estar "
                                 "colgada o con el servicio parado. Reiniciala; si sigue, avisale a "
                                 "Matías.")
        except Exception as e:
            anotar("Servicio de stock del local", SIN_REVISAR, f"no se pudo revisar ({type(e).__name__})")

    # 7. Un proxy de Windows que se lleva la conexión del Dueño Remoto ---------------------------
    sin_proxy = True
    if host:
        try:
            url_prueba = f"http://{host}:{puerto}/health"
            proxy, origen = sistema.proxy_para(url_prueba)
            if proxy is None:
                anotar("Proxy de Windows", SIN_REVISAR, "no se pudo revisar")
            elif not proxy:
                anotar("Proxy de Windows", BIEN, "no se mete")
            elif origen == "windows" and arreglar and sistema.agregar_excepciones_proxy(EXCEPCIONES_PROXY) \
                    and not (sistema.proxy_para(url_prueba)[0]):
                anotar("Proxy de Windows", ARREGLADO, "se llevaba la conexión: quedó como excepción")
                inf.arreglos.append("Windows tenía un proxy que se llevaba la conexión del Dueño "
                                    "Remoto: las direcciones de Tailscale quedaron como excepción.")
            else:
                sin_proxy = False
                anotar("Proxy de Windows", MAL,
                       "hay un proxy configurado que se lleva la conexión" +
                       (" (variables de entorno)" if origen == "variables" else ""))
                problema(25, "Esta laptop tiene configurado un proxy que se lleva la conexión del "
                             "Dueño Remoto. Avisale a Matías.")
        except Exception as e:
            anotar("Proxy de Windows", SIN_REVISAR, f"no se pudo revisar ({type(e).__name__})")

    # Veredicto -----------------------------------------------------------------------------------
    inf.conecta = contesta_bien and sin_proxy
    if inf.conecta:
        inf.que_hacer = "LISTO: la conexión con el local anda. Abrí el Dueño Remoto."
        if inf.arreglos:
            inf.que_hacer = "ARREGLADO: la conexión con el local anda de nuevo. Abrí el Dueño Remoto."
    elif problemas:
        inf.que_hacer = sorted(problemas, key=lambda p: p[0])[0][1]
    else:
        inf.que_hacer = ("No se pudo conectar y no se encontró por qué. Sacale una foto a esta "
                         "pantalla y mandásela a Matías.")
    inf.que_hacer = tapar(inf.que_hacer, inf.secretos)
    return inf

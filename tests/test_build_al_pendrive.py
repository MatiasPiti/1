"""Los .exe que compila GitHub y el script que los pasa al pendrive (3/12/2026).

Desde el 3/12/2026 la laptop de Matías es Linux (CachyOS): los .exe los compila GitHub (job
exe-windows de .github/workflows/panel-dueno.yml) y scripts/pasar_build_al_pendrive.sh los baja y
los copia al pendrive que va al local. Una equivocación acá es un programa roto instalado en la
caja, o la base de un pendrive de emergencia borrada. Se prueba de verdad, con git, rsync, curl y
un gh y un GitHub de mentira:

- toma el build del código de hoy aunque después haya commits de solo documentos, guías .txt o las
  apps del celular (los APK), y
  frena si el código cambió y su build todavía no está, falló o venció;
- frena SIN TOCAR el pendrive si el BUILD.txt no es de ese commit o si falta un .exe;
- espeja cada carpeta (lo viejo de adentro se borra) y no toca nada más de la raíz;
- una copia cortada no deja una app a medias con su nombre de siempre, y la siguiente la termina;
- el pendrive de emergencia: solo el .exe y _internal; la base, el config.ini y lo exportado
  quedan como estaban;
- reusa lo ya bajado y borra los builds viejos;
- si la bajada se corta, sigue desde donde quedó, en la misma vuelta o la siguiente y con ese mismo
  build aunque haya otro del mismo código; lo bajado tiene que ser igual a la huella de GitHub, y
  sin permiso manda a gh auth login;
- la vuelta atrás sin otra computadora: --guardar copia a la laptop lo que tiene el pendrive (sin
  tocarlo, y sin pisar nunca uno ya guardado) y --build lo vuelve a poner, sin preguntarle a GitHub;
  si algo no se puede leer, guarda el resto y --guardar --desde lo completa (sin datos del cliente),
  y --build no usa una vuelta atrás incompleta (sin las herramientas sí: deja el Actualizador del
  pendrive y le saca el USB de Mantenimiento del build nuevo); el build nuevo nunca entra en la
  vuelta atrás;
- un arreglo de solo este script no obliga a bajar otro build: sirve el ya bajado;
- solo la raíz de un pendrive (no cualquier carpeta) y, si hay uno solo enchufado, lo encuentra;
- la lista de lo que entra en el build es la misma en el script y en el workflow, y el job compila
  las 11 apps, solo de main y después de las pruebas.

El script es para la laptop Linux: en Windows se revisa solo lo estático.
"""
import http.server
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(RAIZ, "scripts", "pasar_build_al_pendrive.sh")
WORKFLOW = os.path.join(RAIZ, ".github", "workflows", "panel-dueno.yml")
INTEGRACION = os.environ.get("OTTER_INTEGRACION") == "1"

TODAS = ["MaestroCaja", "MaestroDueno", "USB_Caja", "USB_Dueno", "USB_Mantenimiento", "DuenoRemoto",
         "OtterInstalador", "OtterActualizador", "OtterBlindaje", "StockService", "ApiCelular"]
ACTUALIZADOR = ["OtterActualizador", "MaestroCaja", "MaestroDueno", "StockService", "DuenoRemoto",
                "ApiCelular", "OtterBlindaje", "USB_Mantenimiento"]

fallos = []


def ok(texto):
    print(f"OK: {texto}")


def esperar(condicion, texto):
    if not condicion:
        fallos.append(texto)
    return condicion


def leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


# ================================================================ #
# 1. Estático: el workflow y el script dicen lo mismo
# ================================================================ #
print("=== El job de GitHub y el script ===")
workflow = leer(WORKFLOW)
script = leer(SCRIPT)

m = re.search(r"\n  push:\n(?:.*\n)*?    paths:\n((?:      (?:- |#).*\n)+)", workflow)
rutas_workflow = re.findall(r'^      - "([^"]+)"', m.group(1), re.MULTILINE) if m else []


def como_pathspec(ruta):
    """El filtro de GitHub escrito como lo entiende git diff: "x/**" es "x", y "!x/**.txt" es
    ":(exclude)x/*.txt" (en git, sin la magia glob, el * también cruza carpetas)."""
    if ruta.startswith("!"):
        return ":(exclude)" + ruta[1:].replace("**", "*")
    return ruta[:-3] if ruta.endswith("/**") else ruta


rutas_workflow = sorted(como_pathspec(r) for r in rutas_workflow)
m = re.search(r"^RUTAS_BUILD=\((.*)\)\s*$", script, re.MULTILINE)
rutas_script = sorted(shlex.split(m.group(1))) if m else []
# Lo único que el script saltea de más: el propio script, su prueba, el README de las pruebas y las
# apps del celular. No cambian ningún .exe, y el workflow sí corre con ellos (para probarlos, y para
# armar los APK): así un arreglo del script o un cambio de la app del depósito no obliga a esperar
# ni a bajar otro build.
SOLO_EN_EL_SCRIPT = [":(exclude)scripts/pasar_build_al_pendrive.sh",
                     ":(exclude)tests/test_build_al_pendrive.py", ":(exclude)tests/README.md",
                     ":(exclude)apps/movil_*",
                     # Actualizar por SSH (12/12/2026): corre en la laptop y el ayudante viaja a la
                     # PC en cada corrida, no adentro de un .exe.
                     ":(exclude)scripts/actualizar_por_ssh.sh", ":(exclude)scripts/otter_remoto.ps1",
                     ":(exclude)tests/test_actualizar_por_ssh.py",
                     # El examen de la voz y la prueba en un celular (31/12/2026): se corren en una
                     # computadora, con una copia de la base; ningún .exe los lleva.
                     ":(exclude)scripts/examen_voz.py", ":(exclude)tests/test_examen_voz.py",
                     ":(exclude)scripts/probar_voz.py", ":(exclude)tests/test_probar_voz.py"]
esperar(rutas_workflow and sorted(rutas_workflow + SOLO_EN_EL_SCRIPT) == rutas_script,
        f"el script decide qué entra en el build con {rutas_script} y el workflow se dispara con "
        f"{rutas_workflow}: tienen que ser lo mismo (salvo {SOLO_EN_EL_SCRIPT}), o el script toma un "
        f"build de otro código")

m = re.search(r"^TODAS=\(([^)]*)\)", script, re.MULTILINE)
esperar(m and sorted(m.group(1).split()) == sorted(TODAS), "el script no conoce las 11 apps")
m = re.search(r"^APPS_ACTUALIZADOR=\(([^)]*)\)", script, re.MULTILINE)
esperar(m and sorted(m.group(1).split()) == sorted(ACTUALIZADOR),
        "el script no copia por defecto las 8 carpetas que busca el Actualizador")

m = re.search(r"\n  exe-windows:\n((?:(?:    .*)?\n)+?)\n  [a-z]", workflow)
job = m.group(1) if m else ""
esperar(job, "falta el job exe-windows en el workflow")
for pedazo, por_que in (
        ("if: github.ref == 'refs/heads/main'", "tiene que compilar solo main"),
        ("needs: [python-linux, python-windows]", "tiene que compilar después de las pruebas en Linux y en Windows"),
        ("runs-on: windows-latest", "los .exe se compilan en Windows"),
        ("call build\\build_all.bat", "tiene que compilar con build_all.bat"),
        ("if errorlevel 1 exit /b 1", "si build_all.bat frena, el job tiene que fallar"),
        ("espejo_apps\\ApiCelular\\ApiCelular.exe", "tiene que mirar que ApiCelular pasó su autoprueba"),
        ('"config.ini","database"', "tiene que frenar si hay datos de prueba en dist (regla 3)"),
        ("commit: $env:GITHUB_SHA", "BUILD.txt tiene que decir el commit (el script lo compara)"),
        ("name: otter-windows-${{ github.sha }}", "el artefacto tiene que llamarse otter-windows-<commit>"),
        ("include-hidden-files: true", "un archivo con punto adelante es parte del programa igual"),
        ("if-no-files-found: error", "sin dist no puede quedar un artefacto vacío")):
    esperar(pedazo in job, f"job exe-windows: {por_que} (falta {pedazo!r})")
for app in TODAS:
    esperar(f'"{app}"' in job, f"job exe-windows: no verifica que esté {app}.exe")
esperar(re.search(r"apt-get install -y [^\n]*\brsync\b", workflow),
        "el job de Linux no instala rsync: esta prueba no correría en el CI")
if not fallos:
    ok("workflow: compila las 11 apps solo de main y después de las pruebas, verifica, BUILD.txt "
       "con el commit; el script mira las mismas carpetas que disparan el build")

if os.name == "nt":
    print("\n(el script es para la laptop Linux: en Windows se revisa solo lo estático)")
    if fallos:
        print("\n=== FALLOS BUILD AL PENDRIVE ===")
        for f in fallos:
            print(f" - {f}")
        sys.exit(1)
    print("\n=== BUILD AL PENDRIVE OK ===")
    sys.exit(0)

faltan = [p for p in ("bash", "git", "rsync", "findmnt") if not shutil.which(p)]
if faltan:
    texto = f"SALTEADA la prueba de verdad: faltan {', '.join(faltan)}"
    if INTEGRACION:
        fallos.append(texto + " (con OTTER_INTEGRACION=1 cuenta como falla)")
    else:
        print(texto)
    if fallos:
        print("\n=== FALLOS BUILD AL PENDRIVE ===")
        for f in fallos:
            print(f" - {f}")
        sys.exit(1)
    sys.exit(0)


# ================================================================ #
# 2. De verdad: un repo, un gh de mentira, pendrives en carpetas
# ================================================================ #
BASE = tempfile.mkdtemp(prefix="otter_pendrive_")
HOME = os.path.join(BASE, "home")
ORIGEN = os.path.join(BASE, "origen.git")
REPO = os.path.join(BASE, "repo")
BIN = os.path.join(BASE, "bin")
GH = os.path.join(BASE, "gh")
CACHE = os.path.join(BASE, "cache")
for d in (HOME, BIN, os.path.join(GH, "artefactos"), CACHE):
    os.makedirs(d)

ENV_GIT = dict(os.environ, HOME=HOME, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Prueba",
               GIT_AUTHOR_EMAIL="prueba@ejemplo", GIT_COMMITTER_NAME="Prueba",
               GIT_COMMITTER_EMAIL="prueba@ejemplo")


def git(*args, cwd=REPO):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV_GIT, check=True, capture_output=True,
                          text=True).stdout.strip()


def escribir(ruta, contenido):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    modo = "wb" if isinstance(contenido, bytes) else "w"
    with open(ruta, modo) as f:
        f.write(contenido)


def commit(archivos, mensaje):
    for ruta, contenido in archivos.items():
        escribir(os.path.join(REPO, ruta), contenido)
    git("add", "-A")
    git("commit", "-q", "-m", mensaje)
    git("push", "-q", "origin", "HEAD:main")
    return git("rev-parse", "HEAD")


# gh de mentira: contesta lo que el script le pregunta, con lo que haya en BASE/gh. Para la lista de
# artefactos contesta lo que daría el --jq del script ("<id> <bytes> sha256:<huella>"), y arma el zip
# que después sirve el GitHub de mentira (más abajo). El id sale del contenido: un build distinto del
# mismo commit es otro artefacto, como en GitHub.
FAKE_GH = os.path.join(BASE, "fake_gh.py")
escribir(FAKE_GH, r'''
import hashlib, os, sys, time, zipfile
ctl = os.environ["FAKE_GH"]
args = sys.argv[1:]
with open(os.path.join(ctl, "llamadas.log"), "a") as f:
    f.write(" ".join(args) + "\n")
if args[:2] == ["auth", "status"]:
    sys.exit(0)
if args[:2] == ["auth", "token"]:
    print("token-de-prueba")
    sys.exit(0)
if args[:2] == ["run", "list"]:
    with open(os.path.join(ctl, "runs.tsv")) as f:
        print(f.read(), end="")
    sys.exit(0)
if args[0] == "api":
    nombre = args[1].split("name=")[1]
    origen = os.path.join(ctl, "artefactos", nombre)
    if not os.path.isdir(origen):
        sys.exit(0)
    archivos = sorted(os.path.relpath(os.path.join(d, n), origen)
                      for d, _, ns in os.walk(origen) for n in ns)
    h = hashlib.sha256()
    for r in archivos:
        h.update(r.encode())
        with open(os.path.join(origen, r), "rb") as f:
            h.update(f.read())
    ident = int(h.hexdigest()[:12], 16)
    zips = os.path.join(ctl, "zips")
    os.makedirs(zips, exist_ok=True)
    ruta_zip = os.path.join(zips, f"{ident}.zip")
    if not os.path.exists(ruta_zip):
        with zipfile.ZipFile(ruta_zip + ".tmp", "w", zipfile.ZIP_DEFLATED) as z:
            for r in archivos:
                p = os.path.join(origen, r)
                # Con la hora del archivo (en UTC, como los Windows de GitHub).
                info = zipfile.ZipInfo(r.replace(os.sep, "/"), time.gmtime(os.path.getmtime(p))[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(p, "rb") as f:
                    z.writestr(info, f.read())
        os.replace(ruta_zip + ".tmp", ruta_zip)
        with open(os.path.join(zips, f"{ident}.nombre"), "w") as f:
            f.write(nombre)
    with open(ruta_zip, "rb") as f:
        datos = f.read()
    huella = "sha256:" + hashlib.sha256(datos).hexdigest()
    if os.path.exists(os.path.join(ctl, "huella_mala")):
        huella = "sha256:" + "0" * 64
    print(f"{ident} {len(datos)} {huella}")
    sys.exit(0)
print("gh de mentira: no se hacer " + " ".join(args), file=sys.stderr)
sys.exit(2)
''')
escribir(os.path.join(BIN, "gh"), f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n')
os.chmod(os.path.join(BIN, "gh"), 0o755)


class GitHubDeMentira(http.server.BaseHTTPRequestHandler):
    """La API que da el link firmado (un 302) y el lugar de donde se baja el zip, que sigue desde la
    mitad (Range) como el de GitHub. Con lo que haya en BASE/gh:
    - api_estado: el código con el que contesta la API (403, 401, 410...) en vez del link;
    - cortes: "0.3 0 ..." -> el primer pedido manda el 30 % del build y corta la conexión, el
      segundo no manda nada y corta, etc. (cada pedido se lleva el primero de la lista);
    - sin_rangos: contesta el build entero aunque le pidan desde la mitad.
    Anota en rangos.log desde qué byte le pidieron cada vez, y en descargas.log cada build que llegó
    entero."""

    def log_message(self, *args):
        pass

    def contestar(self, estado, cuerpo=b""):
        self.send_response(estado)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        ruta = self.path.split("?")[0]
        m = re.fullmatch(r"/repos/MatiasPiti/1/actions/artifacts/(\d+)/zip", ruta)
        if m:
            if self.headers.get("Authorization") != "Bearer token-de-prueba":
                return self.contestar(401, b'{"message": "Bad credentials"}')
            estado = os.path.join(GH, "api_estado")
            if os.path.exists(estado):
                return self.contestar(int(leer(estado)), b'{"message": "You must have the actions scope"}')
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{PUERTO}/blob/{m.group(1)}?firma=de-prueba")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        m = re.fullmatch(r"/blob/(\d+)", ruta)
        if not m or "firma=de-prueba" not in self.path:
            return self.contestar(404)
        with open(os.path.join(GH, "zips", m.group(1) + ".zip"), "rb") as f:
            datos = f.read()
        rango = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range", ""))
        desde = int(rango.group(1)) if rango else 0
        with open(os.path.join(GH, "rangos.log"), "a") as f:
            f.write(f"{desde}\n")
        # Sin rangos, a un pedido desde la mitad le manda el build entero: curl no lo acepta (no es lo
        # que pidió), así que eso no cuenta como un build que llegó.
        no_cuenta = bool(desde) and os.path.exists(os.path.join(GH, "sin_rangos"))
        if no_cuenta:
            desde = 0
        cuerpo = datos[desde:]
        cortar = None
        ruta_cortes = os.path.join(GH, "cortes")
        if os.path.exists(ruta_cortes):
            cortes = leer(ruta_cortes).split()
            if cortes:
                cortar = min(int(len(datos) * float(cortes[0])), len(cuerpo) - 1)
                escribir(ruta_cortes, " ".join(cortes[1:]))
        try:
            if desde:
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {desde}-{len(datos) - 1}/{len(datos)}")
            else:
                self.send_response(200)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            if cortar is not None:   # se corta la conexión a mitad de camino
                self.wfile.write(cuerpo[:cortar])
                self.wfile.flush()
                self.close_connection = True
                return
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            return
        if no_cuenta:
            return
        with open(os.path.join(GH, "zips", m.group(1) + ".nombre")) as f:
            nombre = f.read()
        with open(os.path.join(GH, "descargas.log"), "a") as f:
            f.write(nombre + "\n")


SERVIDOR = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHubDeMentira)
PUERTO = SERVIDOR.server_address[1]
threading.Thread(target=SERVIDOR.serve_forever, daemon=True).start()


def rangos():
    """Desde qué byte se pidió el build cada vez, y lo borra para la próxima."""
    ruta = os.path.join(GH, "rangos.log")
    if not os.path.exists(ruta):
        return []
    valores = [int(x) for x in leer(ruta).split()]
    os.remove(ruta)
    return valores


def datos_del_artefacto(sha):
    """Lo que GitHub dice del build de ese commit (y deja armado su zip): id, bytes y el zip."""
    p = subprocess.run([os.path.join(BIN, "gh"), "api", f"repos/x/actions/artifacts?name=otter-windows-{sha}"],
                       env=dict(os.environ, FAKE_GH=GH), capture_output=True, text=True, check=True)
    ident, tam, _ = p.stdout.split()
    return ident, int(tam), os.path.join(GH, "zips", f"{ident}.zip")


def a_medias():
    """Lo que quedó en la carpeta de builds de una bajada sin terminar."""
    return sorted(n for n in os.listdir(CACHE) if re.fullmatch(r"[0-9a-f]{40}(\.bajando|-\d+\.zip)", n))


def corridas(*filas):
    escribir(os.path.join(GH, "runs.tsv"), "".join(f"{s}\t{e}\t{c}\n" for s, e, c in filas))


def artefacto(sha, commit_en_build=None, sin=()):
    """Un build de mentira como el que sube el job: BUILD.txt con CRLF (Set-Content de Windows)."""
    raiz = os.path.join(GH, "artefactos", f"otter-windows-{sha}")
    escribir(os.path.join(raiz, "BUILD.txt"),
             f"Otter - los .exe de Windows\r\ncommit: {commit_en_build or sha}\r\n"
             f"fecha (UTC): 2026-12-03 17:30\r\n")
    for app in TODAS:
        if app not in sin:
            escribir(os.path.join(raiz, app, f"{app}.exe"), f"{app} del build {sha[:7]}")
        escribir(os.path.join(raiz, app, "_internal", "base_library.zip"), f"base {sha[:7]}")
        escribir(os.path.join(raiz, app, "_internal", "tcl", "init.tcl"), f"tcl {sha[:7]}")
    return raiz


def foto(carpeta):
    """Todo lo que hay en una carpeta: ruta -> contenido."""
    salida = {}
    for actual, _, archivos in os.walk(carpeta):
        for nombre in archivos:
            ruta = os.path.join(actual, nombre)
            with open(ruta, "rb") as f:
                salida[os.path.relpath(ruta, carpeta)] = f.read()
        if not archivos and actual != carpeta:
            salida[os.path.relpath(actual, carpeta) + "/"] = b""
    return salida


def correr(*args, prueba=True, media=None, path_extra=None):
    env = dict(ENV_GIT, PATH=os.pathsep.join(filter(None, [path_extra, BIN, os.environ["PATH"]])),
               FAKE_GH=GH, OTTER_BUILDS=CACHE, USER="prueba",
               OTTER_API_GITHUB=f"http://127.0.0.1:{PUERTO}", OTTER_ESPERA_REINTENTO="0")
    for var in ("NO_PROXY", "no_proxy"):   # el GitHub de mentira está acá mismo
        env[var] = ",".join(filter(None, ["127.0.0.1", env.get(var)]))
    env.pop("OTTER_PRUEBA", None)
    if prueba:
        env["OTTER_PRUEBA"] = "1"
    if media:
        env["OTTER_DIR_MEDIA"] = media
    p = subprocess.run(["bash", os.path.join(REPO, "scripts", "pasar_build_al_pendrive.sh"), *args],
                       cwd=BASE, env=env, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


def descargas():
    ruta = os.path.join(GH, "descargas.log")
    return leer(ruta).split() if os.path.exists(ruta) else []


def pendrive(nombre, contenido):
    raiz = os.path.join(BASE, nombre)
    os.makedirs(raiz)
    for ruta, texto in contenido.items():
        if ruta.endswith("/"):
            os.makedirs(os.path.join(raiz, ruta), exist_ok=True)
        else:
            escribir(os.path.join(raiz, ruta), texto)
    return raiz


git("init", "-q", "--bare", "-b", "main", ORIGEN, cwd=BASE)
git("clone", "-q", ORIGEN, REPO, cwd=BASE)
git("checkout", "-q", "-b", "main")
os.makedirs(os.path.join(REPO, "scripts"))
shutil.copy(SCRIPT, os.path.join(REPO, "scripts", "pasar_build_al_pendrive.sh"))
c1 = commit({"apps/caja.py": "v1", "CLAUDE.md": "memoria 1"}, "código 1")
# Un commit de solo documentos y una guía de pasos: no dispara build, y el de c1 sigue siendo el del
# código de hoy (las guías .txt de scripts/ viajan dentro de OtterBlindaje, pero no cambian nada).
c2 = commit({"CLAUDE.md": "memoria 2", "scripts/desplegar_PASOS.txt": "guia 2"}, "solo memoria y una guia")
corridas((c1, "completed", "success"))
artefacto(c1)

# Un build viejo y uno bajado a medias que tienen que borrarse, y algo que no es un build y no se toca.
escribir(os.path.join(CACHE, "a" * 40, "BUILD.txt"), "commit: viejo")
escribir(os.path.join(CACHE, "b" * 40 + "-123.zip"), "medio build viejo")
escribir(os.path.join(CACHE, "notas", "mias.txt"), "no es un build")

# ---------------------------------------------------------------- las 8 del Actualizador
print("\n=== Pendrive del Actualizador ===")
PEN = pendrive("pen", {
    "MaestroCaja/MaestroCaja.exe": "caja vieja",
    "MaestroCaja/_internal/viejo.pyd": "de la version anterior",
    "MaestroCaja.antes_pestanas/MaestroCaja.exe": "copia de Matias",
    # Una copia anterior que se cortó: sin MaestroDueno con su nombre, y basura a medio copiar.
    "MaestroDueno.copiando/basura.tmp": "a medias",
    "database/stock.db": "BASE REAL",
    "config.ini": "[remoto]\ntoken = secreto\n",
    "lista_pendrives.xlsx": "la lista",
})
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
build = os.path.join(GH, "artefactos", f"otter-windows-{c1}")
esperado = foto(build)
en_pen = foto(PEN)
if esperar(codigo == 0, f"el caso normal no terminó bien ({codigo}):\n{salida}"):
    for app in ACTUALIZADOR:
        copia = {r: v for r, v in en_pen.items() if r.startswith(app + os.sep)}
        del_build = {r: v for r, v in esperado.items() if r.startswith(app + os.sep)}
        esperar(copia == del_build, f"{app}: el pendrive no quedó igual al build")
    esperar("MaestroCaja/_internal/viejo.pyd" not in en_pen, "lo viejo de adentro de MaestroCaja no se borró")
    for app in ("USB_Caja", "USB_Dueno", "OtterInstalador"):
        esperar(not os.path.exists(os.path.join(PEN, app)), f"copió {app}, que no va al pendrive del Actualizador")
    for ruta, texto in (("database/stock.db", b"BASE REAL"), ("config.ini", b"[remoto]\ntoken = secreto\n"),
                        ("lista_pendrives.xlsx", b"la lista"),
                        ("MaestroCaja.antes_pestanas/MaestroCaja.exe", b"copia de Matias")):
        esperar(en_pen.get(ruta) == texto, f"tocó {ruta} en la raíz del pendrive")
    esperar(not [r for r in en_pen if ".copiando" in r], "quedó una carpeta .copiando en el pendrive")
    esperar(descargas() == [f"otter-windows-{c1}"],
            f"tenía que bajar el build de {c1[:7]} (el de main tiene solo documentos): bajó {descargas()}")
    esperar(not os.path.exists(os.path.join(CACHE, "a" * 40)), "no borró el build viejo de la carpeta de builds")
    esperar(not a_medias(), f"quedó algo bajado a medias en la carpeta de builds: {a_medias()}")
    esperar(os.path.exists(os.path.join(CACHE, "notas", "mias.txt")), "borró algo de la carpeta de builds que no era un build")
    esperar("Todo copiado" in salida and "OK: MaestroCaja" in salida, f"no dijo qué copió:\n{salida}")
    esperar(c1[:7] in salida and "2026-12-03 17:30" in salida, "no dijo de qué commit y de cuándo es el build")
if not fallos:
    ok("las 8 carpetas espejadas, la raíz intacta, la copia cortada terminada, el build del código "
       "de hoy aunque main tenga un commit de solo documentos, builds viejos borrados")

# Otra vez: reusa lo bajado.
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
esperar(codigo == 0 and descargas() == [f"otter-windows-{c1}"],
        f"la segunda vez tenía que usar el build ya bajado ({codigo}, {descargas()}):\n{salida}")

# Un arreglo de este script (con su prueba y el README de las pruebas) no cambia ningún .exe: sirve
# el build ya bajado aunque GitHub haya compilado otro, o lo esté compilando (bajarlo son 750 MB).
SCRIPT_REPO = os.path.join(REPO, "scripts", "pasar_build_al_pendrive.sh")
c_script = commit({"scripts/pasar_build_al_pendrive.sh": leer(SCRIPT_REPO) + "# un arreglo del script\n",
                   "tests/test_build_al_pendrive.py": "prueba 2", "tests/README.md": "readme 2"},
                  "solo el script de la laptop")
corridas((c_script, "in_progress", ""), (c1, "completed", "success"))
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
esperar(codigo == 0 and descargas() == [f"otter-windows-{c1}"] and c1[:7] in salida,
        f"con GitHub compilando un cambio de solo el script, tenía que usar el build ya bajado ({codigo}, "
        f"{descargas()}):\n{salida}")
corridas((c_script, "completed", "success"), (c1, "completed", "success"))
artefacto(c_script)
# Sus archivos miden lo mismo que los del de c1: que la hora sea otra, como en un build de verdad (si
# no, rsync los da por iguales sin leerlos, y el script frena porque el .exe quedó distinto).
for actual, _, archivos in os.walk(os.path.join(GH, "artefactos", f"otter-windows-{c_script}")):
    for nombre in archivos:
        os.utime(os.path.join(actual, nombre), (time.time() - 86400,) * 2)
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
esperar(codigo == 0 and descargas() == [f"otter-windows-{c1}"] and c1[:7] in salida,
        f"con el build de un cambio de solo el script, tenía que seguir con el ya bajado ({codigo}, "
        f"{descargas()}):\n{salida}")


# --solo-bajar (lo usa scripts/actualizar_por_ssh.sh): deja el build de hoy en la laptop y no pide
# ningún pendrive; con un pendrive u otra opción, frena.
MEDIA_VACIA = os.path.join(BASE, "media_vacia")
os.makedirs(MEDIA_VACIA, exist_ok=True)
codigo, salida = correr("--solo-bajar", prueba=False, media=MEDIA_VACIA)
esperar(codigo == 0 and f"listo en {os.path.join(CACHE, c1)}" in salida
        and os.path.isfile(os.path.join(CACHE, c1, "BUILD.txt")),
        f"--solo-bajar sin pendrive tenía que dejar el build de hoy en la laptop ({codigo}):\n{salida}")
codigo, salida = correr("--solo-bajar", "--pendrive", PEN)
esperar(codigo != 0 and "--solo-bajar va solo" in salida,
        f"--solo-bajar con un pendrive tenía que frenar ({codigo}):\n{salida}")
if not [f for f in fallos if "--solo-bajar" in f]:
    ok("--solo-bajar deja el build de hoy en la laptop sin pedir pendrive (lo usa actualizar_por_ssh.sh)")


def dejar_bajado_solo(sha):
    """La carpeta de builds con ese solo, como si fuera el último bajado (lo que siguen esperando las
    pruebas de abajo, aunque una de arriba haya fallado)."""
    for nombre in os.listdir(CACHE):
        if re.fullmatch(r"[0-9a-f]{40}(\.bajando)?", nombre) and nombre != sha:
            shutil.rmtree(os.path.join(CACHE, nombre))
        elif re.fullmatch(r"[0-9a-f]{40}-\d+\.zip", nombre):
            os.remove(os.path.join(CACHE, nombre))
    if not os.path.isdir(os.path.join(CACHE, sha)):
        shutil.copytree(os.path.join(GH, "artefactos", f"otter-windows-{sha}"), os.path.join(CACHE, sha))


# Sin nada bajado, el más nuevo de los que sirven.
shutil.rmtree(os.path.join(CACHE, c1), ignore_errors=True)
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
esperar(codigo == 0 and descargas()[-1:] == [f"otter-windows-{c_script}"] and c_script[:7] in salida,
        f"sin nada bajado tenía que bajar el más nuevo de los que sirven ({codigo}, {descargas()}):\n{salida}")
dejar_bajado_solo(c1)
# Un cambio en otra prueba sí cuenta: el build se compila solo si pasan todas.
c_prueba = commit({"tests/test_otra.py": "prueba nueva"}, "una prueba nueva")
corridas((c_prueba, "in_progress", ""), (c_script, "completed", "success"), (c1, "completed", "success"))
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
esperar(codigo != 0 and "todavia esta compilando" in salida,
        f"con una prueba nueva compilándose tenía que esperar su build ({codigo}):\n{salida}")
git("reset", "-q", "--hard", c_script)
git("push", "-q", "-f", "origin", "HEAD:main")
# Un cambio de las apps del celular (5/12/2026, el precio en la app del depósito) tampoco: son los APK
# y ningún .exe las lleva. GitHub igual compila otro build (el workflow corre para armar los APK),
# pero bajarlo serían otros 750 MB de programas iguales.
c_movil = commit({"apps/movil_deposito/lib/pantallas/precios.dart": "precios 1",
                  "apps/movil_comun/lib/formato.dart": "formato 2"}, "solo la app del depósito")
corridas((c_movil, "completed", "success"), (c_script, "completed", "success"), (c1, "completed", "success"))
artefacto(c_movil)
bajados_antes = descargas()
codigo, salida = correr("--pendrive", PEN, "--no-expulsar")
esperar(codigo == 0 and descargas() == bajados_antes and c1[:7] in salida,
        f"con un cambio de solo las apps del celular tenía que seguir con el build ya bajado ({codigo}, "
        f"bajó {descargas()[len(bajados_antes):]}):\n{salida}")
git("reset", "-q", "--hard", c_script)
git("push", "-q", "-f", "origin", "HEAD:main")
corridas((c_script, "completed", "success"), (c1, "completed", "success"))
if not fallos:
    ok("un arreglo de solo este script, o de solo las apps del celular, usa el build ya bajado (aunque "
       "haya otro, o se esté compilando); sin nada bajado, el más nuevo que sirve; otra prueba nueva sí "
       "espera su build")

# ---------------------------------------------------------------- bajar el build
def vaciar_builds():
    """Nada bajado: ni builds enteros ni a medias."""
    for nombre in os.listdir(CACHE):
        if re.fullmatch(r"[0-9a-f]{40}(\.bajando)?", nombre):
            shutil.rmtree(os.path.join(CACHE, nombre))
        elif re.fullmatch(r"[0-9a-f]{40}-\d+\.zip", nombre):
            os.remove(os.path.join(CACHE, nombre))


# Si GitHub no deja bajarlo por permisos (4/12/2026: un token pegado a mano en gh, sin alcances),
# volver a correrlo no sirve: tiene que decir que se arregla con gh auth login, no "¿se cortó
# internet?" (se corrió tres veces). Si el build ya no está, lo dice.
vaciar_builds()
PEN_BAJADA = pendrive("pen_bajada", {"MaestroCaja/MaestroCaja.exe": "caja vieja"})
antes_b = foto(PEN_BAJADA)
for estado, texto in (("403", "gh auth login"), ("401", "gh auth login"), ("410", "ya no esta en GitHub")):
    escribir(os.path.join(GH, "api_estado"), estado)
    codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
    esperar(codigo != 0 and texto in salida and "se corto" not in salida.lower()
            and foto(PEN_BAJADA) == antes_b and not a_medias(),
            f"con GitHub contestando {estado} tenía que frenar diciendo {texto!r}, sin tocar el pendrive ni "
            f"dejar nada a medias ({codigo}, {a_medias()}):\n{salida}")
os.remove(os.path.join(GH, "api_estado"))
rangos()
if not fallos:
    ok("si GitHub no deja bajar el build por permisos, dice que se arregla con gh auth login; si ya no "
       "está, lo dice; en los dos casos no toca el pendrive ni deja nada a medias")

# Se corta (4/12/2026: "connection reset by peer" a los 6 minutos, y gh run download empezaba los
# 750 MB de cero): sigue desde donde quedó, en la misma vuelta... Sin nada bajado, el build que se
# baja es el más nuevo de los que sirven: el de c_script.
NUEVO = c_script
BUILD_NUEVO = os.path.join(GH, "artefactos", f"otter-windows-{NUEVO}")
id_nuevo, tam_nuevo, _ = datos_del_artefacto(NUEVO)
escribir(os.path.join(GH, "cortes"), "0.3 0.3")
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
pedidos, tercio = rangos(), int(tam_nuevo * 0.3)
exe_bajado = os.path.join(CACHE, NUEVO, "MaestroCaja", "MaestroCaja.exe")
esperar(codigo == 0 and pedidos == [0, tercio, 2 * tercio] and "sigo desde ahi" in salida
        and descargas()[-1:] == [f"otter-windows-{NUEVO}"] and not a_medias()
        and foto(PEN_BAJADA).get("MaestroCaja/MaestroCaja.exe") == f"MaestroCaja del build {NUEVO[:7]}".encode(),
        f"cortada dos veces, tenía que seguir cada vez desde donde quedó y terminar ({codigo}, pidió desde "
        f"{pedidos}, cada corte {tercio}):\n{salida}")
esperar(os.path.isdir(os.path.join(CACHE, NUEVO)) and foto(os.path.join(CACHE, NUEVO)) == foto(BUILD_NUEVO),
        "lo bajado de a pedazos no quedó igual al build")
esperar(os.path.exists(exe_bajado)
        and abs(os.path.getmtime(exe_bajado) - os.path.getmtime(os.path.join(BUILD_NUEVO, "MaestroCaja", "MaestroCaja.exe"))) <= 2,
        "los archivos bajados no tienen la hora del build (rsync no vería qué cambió de un build a otro)")

# ... o la vez siguiente: si no avanza, frena sin tocar el pendrive, deja lo bajado, y la próxima
# vez sigue desde ahí.
vaciar_builds()
escribir(os.path.join(GH, "cortes"), "0.4 0 0 0 0 0")
antes_b = foto(PEN_BAJADA)
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
pedidos, cuarenta = rangos(), int(tam_nuevo * 0.4)
parcial = os.path.join(CACHE, f"{NUEVO}-{id_nuevo}.zip")
esperar(codigo != 0 and "sigue desde ahi" in salida and foto(PEN_BAJADA) == antes_b
        and pedidos == [0] + [cuarenta] * 5 and a_medias() == [os.path.basename(parcial)]
        and os.path.getsize(parcial) == cuarenta,
        f"si la bajada no avanza tenía que frenar sin tocar el pendrive y dejar lo bajado ({codigo}, pidió "
        f"desde {pedidos}, quedó {a_medias()}):\n{salida}")
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
pedidos = rangos()
esperar(codigo == 0 and pedidos == [cuarenta] and "Sigo bajando el build" in salida and not a_medias()
        and foto(os.path.join(CACHE, NUEVO)) == foto(BUILD_NUEVO),
        f"la vez siguiente tenía que seguir desde lo ya bajado ({codigo}, pidió desde {pedidos}):\n{salida}")

# Lo bajado no es igual al build de GitHub: no se usa, y no queda nada.
vaciar_builds()
escribir(os.path.join(GH, "huella_mala"), "")
antes_b = foto(PEN_BAJADA)
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
esperar(codigo != 0 and "se dano en el camino" in salida and foto(PEN_BAJADA) == antes_b and not a_medias()
        and not os.path.exists(os.path.join(CACHE, NUEVO)),
        f"con la huella distinta tenía que frenar sin usar lo bajado ({codigo}, {a_medias()}):\n{salida}")
os.remove(os.path.join(GH, "huella_mala"))
rangos()

# Si el servidor no sigue desde la mitad, empieza de cero (y no junta dos pedazos que no van).
escribir(os.path.join(GH, "cortes"), "0.5")
escribir(os.path.join(GH, "sin_rangos"), "")
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
pedidos, mitad = rangos(), int(tam_nuevo * 0.5)
esperar(codigo == 0 and pedidos == [0, mitad, 0] and "empiezo de nuevo" in salida and not a_medias()
        and foto(os.path.join(CACHE, NUEVO)) == foto(BUILD_NUEVO),
        f"sin poder seguir desde la mitad tenía que empezar de cero ({codigo}, pidió desde {pedidos}):\n{salida}")
os.remove(os.path.join(GH, "sin_rangos"))

# Una bajada cortada sigue con ESE build aunque GitHub haya compilado otro del mismo código después
# (pasa con cada arreglo de este script): si no, empezaría otros 750 MB de cero.
vaciar_builds()
id_c1, tam_c1, zip_c1 = datos_del_artefacto(c1)
with open(zip_c1, "rb") as f:
    escribir(os.path.join(CACHE, f"{c1}-{id_c1}.zip"), f.read()[: tam_c1 // 2])
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
pedidos = rangos()
esperar(codigo == 0 and pedidos == [tam_c1 // 2] and descargas()[-1:] == [f"otter-windows-{c1}"]
        and c1[:7] in salida and not a_medias()
        and foto(os.path.join(CACHE, c1)) == foto(os.path.join(GH, "artefactos", f"otter-windows-{c1}")),
        f"con media bajada del build de {c1[:7]} tenía que seguir esa, no bajar el de {NUEVO[:7]} de cero "
        f"({codigo}, pidió desde {pedidos}, {descargas()[-1:]}):\n{salida}")
# Lo bajado a medias de un build que ya no está (se volvió a compilar) se borra: no sirve.
vaciar_builds()
escribir(os.path.join(CACHE, f"{c1}-999.zip"), "de un build que ya no está")
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_BAJADA, "--no-expulsar")
pedidos = rangos()
esperar(codigo == 0 and pedidos == [0] and descargas()[-1:] == [f"otter-windows-{NUEVO}"] and not a_medias(),
        f"lo bajado de un build que ya no está tenía que borrarse, y bajar el más nuevo ({codigo}, pidió "
        f"desde {pedidos}, {a_medias()}):\n{salida}")
dejar_bajado_solo(c1)
if not fallos:
    ok("si se corta, sigue desde donde quedó (en la misma vuelta o la siguiente, con ese mismo build "
       "aunque haya otro); lo bajado tiene que ser igual al build de GitHub; sin poder seguir, de cero")

# Solo una app: las demás no se tocan.
PEN_UNA = pendrive("pen_una", {"MaestroDueno/MaestroDueno.exe": "dueño viejo"})
codigo, salida = correr("MaestroCaja", "--pendrive", PEN_UNA, "--no-expulsar")
en_una = foto(PEN_UNA)
esperar(codigo == 0 and en_una.get("MaestroCaja/MaestroCaja.exe") == f"MaestroCaja del build {c1[:7]}".encode()
        and en_una.get("MaestroDueno/MaestroDueno.exe") == b"due\xc3\xb1o viejo",
        f"con una app nombrada tenía que copiar solo esa ({codigo}):\n{salida}")
codigo, salida = correr("MaestroCajita", "--pendrive", PEN_UNA, "--no-expulsar")
esperar(codigo != 0 and foto(PEN_UNA) == en_una, "un nombre de app que no existe tenía que frenar sin tocar nada")

# Una copia que se corta a la mitad no deja la app con su nombre de siempre.
RSYNC_REAL = shutil.which("rsync")
CORTA = os.path.join(BASE, "bin_corta")
escribir(os.path.join(CORTA, "rsync"),
         '#!/bin/sh\ncase "$*" in *StockService*) for u; do d="$u"; done; '
         'mkdir -p "$d"; echo medio > "$d/medio_archivo"; exit 23;; esac\n'
         f'exec "{RSYNC_REAL}" "$@"\n')
os.chmod(os.path.join(CORTA, "rsync"), 0o755)
PEN_CORTE = pendrive("pen_corte", {"StockService/StockService.exe": "servicio viejo"})
codigo, salida = correr("--pendrive", PEN_CORTE, "--no-expulsar", path_extra=CORTA)
esperar(codigo != 0 and "NO uses este pendrive" in salida,
        f"si rsync falla tiene que decir que no se use el pendrive ({codigo}):\n{salida}")
esperar(not os.path.exists(os.path.join(PEN_CORTE, "StockService")),
        "con la copia cortada quedó una carpeta StockService: el Actualizador la instalaría a medias")
codigo, salida = correr("--pendrive", PEN_CORTE, "--no-expulsar")
esperar(codigo == 0 and foto(PEN_CORTE).get("StockService/StockService.exe")
        == f"StockService del build {c1[:7]}".encode()
        and not [r for r in foto(PEN_CORTE) if ".copiando" in r],
        f"la vez siguiente tenía que terminar la copia ({codigo}):\n{salida}")
if not fallos:
    ok("reusa lo bajado; una app nombrada copia solo esa; una copia cortada no deja la app con su "
       "nombre y la siguiente la termina")

# ---------------------------------------------------------------- pendrive de emergencia
print("\n=== Pendrive de emergencia ===")
EMER = pendrive("emer", {
    "USB_Caja.exe": "usb caja viejo",
    "_internal/viejo.dll": "de antes",
    "database/stock.db": "VENTAS DE LA EMERGENCIA",
    "config.ini": "[general]\n",
    "SYNC_DATA/export.json": "{}",
    "logs/caja.log": "log",
})
antes = foto(EMER)
codigo, salida = correr("--emergencia", "USB_Caja", "--pendrive", EMER, "--no-expulsar")
despues = foto(EMER)
if esperar(codigo == 0, f"el pendrive de emergencia no terminó bien ({codigo}):\n{salida}"):
    esperar(despues.get("USB_Caja.exe") == f"USB_Caja del build {c1[:7]}".encode(), "no reemplazó USB_Caja.exe")
    internal = {r: v for r, v in despues.items() if r.startswith("_internal" + os.sep)}
    del_build = {os.path.relpath(r, "USB_Caja"): v for r, v in esperado.items()
                 if r.startswith(os.path.join("USB_Caja", "_internal") + os.sep)}
    esperar(internal == del_build, "_internal no quedó igual al build (o quedó lo viejo)")
    for ruta in ("database/stock.db", "config.ini", "SYNC_DATA/export.json", "logs/caja.log"):
        esperar(despues.get(ruta) == antes[ruta], f"tocó {ruta} del pendrive de emergencia")
    esperar(not [r for r in despues if ".copiando" in r], "quedó algo .copiando en el pendrive de emergencia")
    esperar(not os.path.exists(os.path.join(EMER, "USB_Caja")), "copió la carpeta USB_Caja en vez de la raíz")
NO_ES = pendrive("no_es", {"USB_Dueno.exe": "dueño", "database/stock.db": "base"})
antes = foto(NO_ES)
codigo, salida = correr("--emergencia", "USB_Caja", "--pendrive", NO_ES, "--no-expulsar")
esperar(codigo != 0 and foto(NO_ES) == antes and "no es el pendrive de USB_Caja" in salida,
        f"en el pendrive del Dueño tenía que frenar sin tocar nada ({codigo}):\n{salida}")
LOS_DOS = pendrive("los_dos", {"USB_Caja.exe": "caja", "USB_Dueno.exe": "dueño"})
antes = foto(LOS_DOS)
codigo, salida = correr("--emergencia", "USB_Caja", "--pendrive", LOS_DOS, "--no-expulsar")
esperar(codigo != 0 and foto(LOS_DOS) == antes, "con los dos .exe en la raíz tenía que frenar sin tocar nada")
if not fallos:
    ok("emergencia: el .exe y _internal en la raíz, la base, el config.ini y lo exportado intactos; "
       "en otro pendrive frena")

# ---------------------------------------------------------------- dónde copia
print("\n=== Adónde copia ===")
codigo, salida = correr("--pendrive", PEN, "--no-expulsar", prueba=False)
esperar(codigo != 0 and "no es la raiz de un pendrive" in salida,
        f"una carpeta cualquiera no es un pendrive: tenía que frenar ({codigo}):\n{salida}")
MEDIA = os.path.join(BASE, "media")
os.makedirs(os.path.join(MEDIA, "PENDRIVE"))
codigo, salida = correr("MaestroCaja", "--no-expulsar", media=MEDIA)
esperar(codigo == 0 and os.path.exists(os.path.join(MEDIA, "PENDRIVE", "MaestroCaja", "MaestroCaja.exe")),
        f"con un solo pendrive enchufado tenía que encontrarlo ({codigo}):\n{salida}")
os.makedirs(os.path.join(MEDIA, "OTRO"))
codigo, salida = correr("MaestroCaja", "--no-expulsar", media=MEDIA)
esperar(codigo != 0 and "OTRO" in salida and not os.path.exists(os.path.join(MEDIA, "OTRO", "MaestroCaja")),
        f"con dos pendrives tenía que preguntar cuál ({codigo}):\n{salida}")
if not fallos:
    ok("solo la raíz de un pendrive; con uno solo enchufado lo encuentra, con dos pregunta")

# ---------------------------------------------------------------- guardar y volver atrás
print("\n=== Guardar lo del pendrive y volver a eso ===")
GUARDADO = os.path.join(CACHE, "guardado")
VIEJO = {f"{app}/{app}.exe": f"{app} que anda en el local" for app in ACTUALIZADOR}
VIEJO.update({f"{app}/_internal/base_library.zip": f"base vieja de {app}" for app in ACTUALIZADOR})


def llamadas_gh():
    ruta = os.path.join(GH, "llamadas.log")
    return leer(ruta) if os.path.exists(ruta) else ""


# Al pendrive le falta una app (o no se puede leer: el 4/12/2026 el pendrive tenía MaestroDueno y
# StockService dañados): se guarda el resto, dice qué falta, y --build no usa una incompleta.
PEN_FALTA = pendrive("pen_falta", {r: v for r, v in VIEJO.items() if not r.startswith("ApiCelular/")})
antes = foto(PEN_FALTA)
codigo, salida = correr("--guardar", "--pendrive", PEN_FALTA)
parcial = foto(GUARDADO) if os.path.isdir(GUARDADO) else {}
if esperar(codigo == 0 and "INCOMPLETA" in salida and "ApiCelular" in salida,
           f"--guardar con una app que falta tenía que guardar el resto y decir qué falta ({codigo}):\n{salida}"):
    esperar(foto(PEN_FALTA) == antes, "--guardar tocó el pendrive")
    esperar(parcial.get("MaestroCaja/MaestroCaja.exe") == VIEJO["MaestroCaja/MaestroCaja.exe"].encode(),
            "--guardar no guardó lo que sí estaba")
    esperar(not [r for r in parcial if r.startswith("ApiCelular")], "--guardar inventó la app que faltaba")
    esperar("FALTA ApiCelular" in parcial.get("GUARDADO.txt", b"").decode(), "GUARDADO.txt no dice qué falta")
    esperar(not os.path.exists(GUARDADO + ".copiando"), "quedó la carpeta .copiando")
PEN_X = pendrive("pen_x", {"MaestroCaja/MaestroCaja.exe": "caja del build nuevo"})
antes = foto(PEN_X)
codigo, salida = correr("--build", GUARDADO, "--pendrive", PEN_X, "--no-expulsar")
esperar(codigo != 0 and "incompleta" in salida and "ApiCelular" in salida and foto(PEN_X) == antes,
        f"--build con la vuelta atrás incompleta tenía que frenar sin tocar el pendrive ({codigo}):\n{salida}")

# Se completa desde una carpeta cualquiera (las apps sacadas de la PC del local): solo lo que falta,
# sin el config.ini ni la base, y sin pisar lo que ya estaba guardado.
DEL_LOCAL = pendrive("del_local", {
    "ApiCelular/ApiCelular.exe": "ApiCelular sacada del local",
    "ApiCelular/_internal/base_library.zip": "base del local",
    "ApiCelular/config.ini": "[api_celular]\ntoken = secreto\n",
    "ApiCelular/database/stock.db": "BASE REAL",
    "MaestroCaja/MaestroCaja.exe": "otra caja: no tiene que pisar la guardada",
})
antes = foto(DEL_LOCAL)
codigo, salida = correr("--guardar", "--desde", DEL_LOCAL, prueba=False)
completo = foto(GUARDADO)
if esperar(codigo == 0 and "INCOMPLETA" not in salida and "--build" in salida,
           f"--guardar --desde no completó la vuelta atrás ({codigo}):\n{salida}"):
    esperar(completo.get("ApiCelular/ApiCelular.exe") == b"ApiCelular sacada del local"
            and completo.get("ApiCelular/_internal/base_library.zip") == b"base del local",
            "no agregó la app que faltaba")
    esperar(not [r for r in completo if r.startswith(("ApiCelular/config.ini", "ApiCelular/database"))],
            "se llevó el config.ini o la base: la vuelta atrás guarda el programa, nunca los datos")
    esperar(all(completo.get(r) == v for r, v in parcial.items() if r != "GUARDADO.txt"),
            "pisó algo que ya estaba guardado")
    texto = completo.get("GUARDADO.txt", b"").decode()
    esperar("FALTA" not in texto and "Completado desde" in texto and "Guardado desde" in texto,
            f"GUARDADO.txt no cuenta de dónde salió cada parte:\n{texto}")
    esperar(foto(DEL_LOCAL) == antes, "--guardar --desde tocó el origen")
codigo, salida = correr("--guardar", "--desde", DEL_LOCAL)
esperar(codigo != 0 and "ya hay un build guardado" in salida and foto(GUARDADO) == completo,
        f"con la vuelta atrás completa, otro --guardar tenía que frenar sin tocarla ({codigo}):\n{salida}")
codigo, salida = correr("--desde", DEL_LOCAL, "--no-expulsar")
esperar(codigo != 0 and "--desde va con --guardar" in salida, f"--desde sin --guardar tenía que frenar:\n{salida}")
codigo, salida = correr("--guardar", "--desde", GUARDADO)
esperar(codigo != 0 and foto(GUARDADO) == completo, f"--desde lo ya guardado tenía que frenar:\n{salida}")
shutil.rmtree(GUARDADO)
# Un pendrive sin ninguna de las apps: frena sin crear nada.
VACIO = pendrive("pen_vacio", {"otra_cosa.txt": "nada"})
codigo, salida = correr("--guardar", "--pendrive", VACIO)
esperar(codigo != 0 and not os.path.exists(GUARDADO) and not os.path.exists(GUARDADO + ".copiando"),
        f"sin nada para guardar tenía que frenar sin crear la vuelta atrás ({codigo}):\n{salida}")
if not fallos:
    ok("--guardar con algo que no se lee: guarda el resto y dice qué falta; --build no la usa; "
       "--guardar --desde la completa sin pisar nada ni llevarse los datos del cliente")

PEN_G = pendrive("pen_guardar", dict(VIEJO, **{"database/stock.db": "BASE REAL", "config.ini": "[remoto]\n"}))
antes = foto(PEN_G)
gh_antes = llamadas_gh()
codigo, salida = correr("--guardar", "--pendrive", PEN_G)
guardado = foto(GUARDADO)
if esperar(codigo == 0, f"--guardar no terminó bien ({codigo}):\n{salida}"):
    esperar(foto(PEN_G) == antes, "--guardar tocó el pendrive")
    for ruta, texto in VIEJO.items():
        esperar(guardado.get(ruta) == texto.encode(), f"--guardar no guardó {ruta}")
    esperar(not [r for r in guardado if r.startswith("database") or r == "config.ini"],
            "--guardar se llevó la base o el config.ini del pendrive")
    esperar("GUARDADO.txt" in guardado and "--build" in salida,
            f"no dejó GUARDADO.txt o no dijo cómo volver:\n{salida}")
    esperar(llamadas_gh() == gh_antes, "--guardar le preguntó algo a GitHub")

# El build nuevo al pendrive (y la limpieza de builds viejos) no toca lo guardado; un segundo
# --guardar, con el pendrive ya actualizado, se llevaría la vuelta atrás: tiene que frenar.
codigo, salida = correr("--pendrive", PEN_G, "--no-expulsar")
esperar(codigo == 0 and foto(PEN_G).get("MaestroCaja/MaestroCaja.exe") == f"MaestroCaja del build {c1[:7]}".encode(),
        f"no copió el build nuevo sobre el pendrive guardado ({codigo}):\n{salida}")
esperar(foto(GUARDADO) == guardado, "copiar el build de GitHub (que borra los builds viejos) tocó lo guardado")
codigo, salida = correr("--guardar", "--pendrive", PEN_G)
esperar(codigo != 0 and foto(GUARDADO) == guardado and "ya hay un build guardado" in salida,
        f"un segundo --guardar tenía que frenar sin pisar lo guardado ({codigo}):\n{salida}")

# La vuelta atrás: --build pone lo guardado en el pendrive, sin preguntarle nada a GitHub.
gh_antes = llamadas_gh()
codigo, salida = correr("--build", GUARDADO, "--pendrive", PEN_G, "--no-expulsar")
en_pen = foto(PEN_G)
if esperar(codigo == 0, f"--build no terminó bien ({codigo}):\n{salida}"):
    for ruta, texto in VIEJO.items():
        esperar(en_pen.get(ruta) == texto.encode(), f"--build no repuso {ruta}")
    esperar("MaestroCaja/_internal/tcl/init.tcl" not in en_pen, "--build dejó archivos del build nuevo")
    esperar(en_pen.get("database/stock.db") == b"BASE REAL" and en_pen.get("config.ini") == b"[remoto]\n",
            "--build tocó la raíz del pendrive")
    esperar(llamadas_gh() == gh_antes, "--build le preguntó algo a GitHub")
    esperar("Todo copiado" in salida and GUARDADO in salida, f"no dijo qué build copió:\n{salida}")
# Un guardado incompleto, o el mismo pendrive como origen: frena sin tocar nada.
INCOMPLETO = os.path.join(BASE, "incompleto")
shutil.copytree(GUARDADO, INCOMPLETO)
os.remove(os.path.join(INCOMPLETO, "StockService", "StockService.exe"))
antes = foto(PEN_G)
codigo, salida = correr("--build", INCOMPLETO, "--pendrive", PEN_G, "--no-expulsar")
esperar(codigo != 0 and foto(PEN_G) == antes and "StockService" in salida,
        f"--build con un .exe que falta tenía que frenar sin tocar el pendrive ({codigo}):\n{salida}")
codigo, salida = correr("--build", PEN_G, "--pendrive", PEN_G, "--no-expulsar")
esperar(codigo != 0 and foto(PEN_G) == antes,
        f"--build desde el mismo pendrive tenía que frenar sin tocarlo ({codigo}):\n{salida}")
if not fallos:
    ok("--guardar copia el pendrive a la laptop sin tocarlo y nunca pisa uno guardado; --build lo "
       "vuelve a poner sin preguntarle a GitHub; incompleto o el mismo pendrive, frena")

# Sin el Actualizador (el 4/12/2026 tampoco se leía del pendrive dañado, y en el local no queda
# ninguno): la vuelta atrás sirve igual. Es la herramienta que instala: queda la del pendrive (la del
# build nuevo), que vuelve a instalar las de antes. Las otras siete sí tienen que estar.
shutil.rmtree(GUARDADO)
PEN_SIN_ACT = pendrive("pen_sin_act", {r: v for r, v in VIEJO.items() if not r.startswith("OtterActualizador/")})
codigo, salida = correr("--guardar", "--pendrive", PEN_SIN_ACT)
ruta_txt = os.path.join(GUARDADO, "GUARDADO.txt")
texto = leer(ruta_txt) if os.path.exists(ruta_txt) else ""
esperar(codigo == 0 and "INCOMPLETA" not in salida and "Para volver a esto" in salida
        and "FALTA OtterActualizador" in texto,
        f"sin el Actualizador la vuelta atrás tenía que quedar lista para usar ({codigo}):\n{salida}\n{texto}")
NUEVO = {f"{app}/{app}.exe": f"{app} del build nuevo" for app in ACTUALIZADOR}
PEN_NUEVO = pendrive("pen_nuevo", NUEVO)
codigo, salida = correr("--build", GUARDADO, "--pendrive", PEN_NUEVO, "--no-expulsar")
en_pen = foto(PEN_NUEVO)
if esperar(codigo == 0 and "el que ya tiene el pendrive" in salida,
           f"--build sin el Actualizador guardado tenía que volver atrás con el del pendrive ({codigo}):\n{salida}"):
    esperar(en_pen.get("OtterActualizador/OtterActualizador.exe") == b"OtterActualizador del build nuevo",
            "--build tocó el Actualizador del pendrive")
    for app in ACTUALIZADOR:
        if app != "OtterActualizador":
            esperar(en_pen.get(f"{app}/{app}.exe") == VIEJO[f"{app}/{app}.exe"].encode(),
                    f"--build no volvió atrás {app}")
# En un pendrive sin Actualizador, o pidiendo justo ese: frena sin tocar nada.
PEN_SIN = pendrive("pen_sin", {"MaestroCaja/MaestroCaja.exe": "caja del build nuevo"})
antes = foto(PEN_SIN)
codigo, salida = correr("--build", GUARDADO, "--pendrive", PEN_SIN, "--no-expulsar")
esperar(codigo != 0 and "Actualizador" in salida and foto(PEN_SIN) == antes,
        f"sin Actualizador en ningún lado, --build tenía que frenar sin tocar el pendrive ({codigo}):\n{salida}")
antes = foto(PEN_NUEVO)
codigo, salida = correr("--build", GUARDADO, "OtterActualizador", "--pendrive", PEN_NUEVO, "--no-expulsar")
esperar(codigo != 0 and "incompleta" in salida and foto(PEN_NUEVO) == antes,
        f"pidiendo el Actualizador que no se guardó, --build tenía que frenar ({codigo}):\n{salida}")
# El USB de Mantenimiento también es una herramienta. El 4/12/2026 salió dañado y Matías lo sacó a mano
# de la vuelta atrás: GUARDADO.txt todavía lo nombra, pero --build mira lo que hay. El del pendrive
# (el del build nuevo) repara copiando los programas que lleva adentro: con los de antes en el local
# les pondría los nuevos, así que se saca.
shutil.rmtree(os.path.join(GUARDADO, "USB_Mantenimiento"))
PEN_NUEVO2 = pendrive("pen_nuevo2", dict(NUEVO, **{
    "USB_Mantenimiento/espejo_apps/MaestroCaja/MaestroCaja.exe": "MaestroCaja del build nuevo",
    "USB_Mantenimiento.copiando/basura.tmp": "a medias", "database/stock.db": "BASE REAL"}))
codigo, salida = correr("--build", GUARDADO, "--pendrive", PEN_NUEVO2, "--no-expulsar")
en_pen = foto(PEN_NUEVO2)
if esperar(codigo == 0 and "Saque del pendrive el USB de Mantenimiento" in salida,
           f"--build sin el USB de Mantenimiento guardado tenía que volver atrás y sacar el del build nuevo "
           f"({codigo}):\n{salida}"):
    esperar(not [r for r in en_pen if r.startswith("USB_Mantenimiento")],
            "dejó en el pendrive el USB de Mantenimiento del build nuevo")
    esperar(en_pen.get("OtterActualizador/OtterActualizador.exe") == b"OtterActualizador del build nuevo",
            "--build tocó el Actualizador del pendrive")
    for app in ACTUALIZADOR:
        if app not in ("OtterActualizador", "USB_Mantenimiento"):
            esperar(en_pen.get(f"{app}/{app}.exe") == VIEJO[f"{app}/{app}.exe"].encode(),
                    f"--build no volvió atrás {app}")
    esperar(en_pen.get("database/stock.db") == b"BASE REAL", "--build tocó la raíz del pendrive")
antes = foto(PEN_NUEVO)
codigo, salida = correr("--build", GUARDADO, "USB_Mantenimiento", "--pendrive", PEN_NUEVO, "--no-expulsar")
esperar(codigo != 0 and "incompleta" in salida and foto(PEN_NUEVO) == antes,
        f"pidiendo el USB de Mantenimiento que no está, --build tenía que frenar ({codigo}):\n{salida}")
# A una vuelta atrás a la que solo le faltan herramientas no se le agregan (las de otro pendrive
# pueden ser de otro build): frena como con una completa. Nombrada, sí.
PEN_HERR = pendrive("pen_herr", {"OtterActualizador/OtterActualizador.exe": "Actualizador de otro pendrive",
                                 "USB_Mantenimiento/USB_Mantenimiento.exe": "Mantenimiento de otro pendrive"})
antes_g = foto(GUARDADO)
codigo, salida = correr("--guardar", "--pendrive", PEN_HERR)
esperar(codigo != 0 and "ya hay un build guardado" in salida and foto(GUARDADO) == antes_g,
        f"a una vuelta atrás sin herramientas, --guardar no tenía que agregarle las de otro pendrive "
        f"({codigo}):\n{salida}")
codigo, salida = correr("--guardar", "--pendrive", PEN_HERR, "USB_Mantenimiento")
texto = leer(ruta_txt) if os.path.exists(ruta_txt) else ""
esperar(codigo == 0 and foto(GUARDADO).get("USB_Mantenimiento/USB_Mantenimiento.exe") == b"Mantenimiento de otro pendrive"
        and "FALTA OtterActualizador" in texto and "FALTA USB" not in texto and "Para volver a esto" in salida,
        f"nombrado, --guardar tenía que agregarle el USB de Mantenimiento ({codigo}):\n{salida}\n{texto}")
# Guardado sin ninguna de las dos: lista para usar, y dice qué pasa con cada una al volver atrás.
shutil.rmtree(GUARDADO)
PEN_SIN_HERR = pendrive("pen_sin_herr", {r: v for r, v in VIEJO.items()
                                         if not r.startswith(("OtterActualizador/", "USB_Mantenimiento/"))})
codigo, salida = correr("--guardar", "--pendrive", PEN_SIN_HERR)
texto = leer(ruta_txt) if os.path.exists(ruta_txt) else ""
esperar(codigo == 0 and "INCOMPLETA" not in salida and "Para volver a esto" in salida
        and "No tiene el Actualizador" in salida and "No tiene el USB de Mantenimiento" in salida
        and "FALTA OtterActualizador" in texto and "FALTA USB_Mantenimiento" in texto,
        f"sin las dos herramientas la vuelta atrás tenía que quedar lista para usar ({codigo}):\n{salida}\n{texto}")
# Si falta otra además del Actualizador, sigue incompleta.
shutil.rmtree(GUARDADO)
PEN_SIN_DOS = pendrive("pen_sin_dos", {r: v for r, v in VIEJO.items()
                                       if not r.startswith(("OtterActualizador/", "StockService/"))})
codigo, salida = correr("--guardar", "--pendrive", PEN_SIN_DOS)
esperar(codigo == 0 and "INCOMPLETA: falta StockService." in salida,
        f"sin el Actualizador y sin StockService tenía que decir INCOMPLETA por StockService ({codigo}):\n{salida}")
codigo, salida = correr("--build", GUARDADO, "--pendrive", PEN_NUEVO, "--no-expulsar")
esperar(codigo != 0 and "StockService" in salida and foto(PEN_NUEVO) == antes,
        f"sin StockService, --build tenía que frenar sin tocar el pendrive ({codigo}):\n{salida}")
# Con el pendrive ya actualizado, o con las apps sacadas del local DESPUÉS del Actualizador, lo que
# hay es el build nuevo (el mismo .exe que el bajado de GitHub): no entra en la vuelta atrás, ni para
# completarla (ahí no frena por "ya hay uno guardado") ni para empezarla.
BUILD_C1 = os.path.join(CACHE, c1)
if not esperar(os.path.isfile(os.path.join(BUILD_C1, "StockService", "StockService.exe")),
               "el build de GitHub no quedó bajado en la laptop"):
    dejar_bajado_solo(c1)   # para que lo que sigue se pruebe igual
PEN_YA = pendrive("pen_ya", {})
shutil.copytree(os.path.join(BUILD_C1, "StockService"), os.path.join(PEN_YA, "StockService"))
antes_g = foto(GUARDADO)
codigo, salida = correr("--guardar", "--desde", PEN_YA)
esperar(codigo != 0 and "build de GitHub" in salida and foto(GUARDADO) == antes_g,
        f"completar la vuelta atrás con el build nuevo tenía que frenar sin tocarla ({codigo}):\n{salida}")
shutil.rmtree(GUARDADO)
PEN_YA_TODO = pendrive("pen_ya_todo", VIEJO)
shutil.rmtree(os.path.join(PEN_YA_TODO, "MaestroCaja"))
shutil.copytree(os.path.join(BUILD_C1, "MaestroCaja"), os.path.join(PEN_YA_TODO, "MaestroCaja"))
codigo, salida = correr("--guardar", "--pendrive", PEN_YA_TODO)
esperar(codigo != 0 and "build de GitHub" in salida
        and not os.path.exists(GUARDADO) and not os.path.exists(GUARDADO + ".copiando"),
        f"guardar un pendrive con una app del build nuevo tenía que frenar sin guardar nada ({codigo}):\n{salida}")
if not fallos:
    ok("sin las herramientas guardadas: la vuelta atrás vuelve con el Actualizador del pendrive y le saca "
       "el USB de Mantenimiento del build nuevo (aunque GUARDADO.txt lo nombre); sin Actualizador en "
       "ningún lado, o si falta otra app, frena; a una guardada no se le agregan herramientas sin "
       "nombrarlas; el build nuevo nunca entra en la vuelta atrás")

# ---------------------------------------------------------------- builds que no sirven
print("\n=== Builds que no sirven ===")
SANO = pendrive("sano", {"MaestroCaja/MaestroCaja.exe": "caja que anda", "database/stock.db": "base"})
foto_sano = foto(SANO)


def frena_sin_tocar(que, texto_esperado):
    codigo, salida = correr("--pendrive", SANO, "--no-expulsar")
    esperar(codigo != 0 and texto_esperado in salida and foto(SANO) == foto_sano,
            f"{que}: tenía que frenar sin tocar el pendrive, diciendo {texto_esperado!r} ({codigo}):\n{salida}")


c3 = commit({"apps/caja.py": "v3"}, "código 3")
corridas((c3, "completed", "success"), (c1, "completed", "success"))
artefacto(c3, commit_en_build=c1)
frena_sin_tocar("BUILD.txt de otro commit", "BUILD.txt")
esperar(not os.path.exists(os.path.join(CACHE, c3)), "un build con el BUILD.txt equivocado quedó guardado")

c4 = commit({"apps/caja.py": "v4"}, "código 4")
corridas((c4, "completed", "success"), (c3, "completed", "success"), (c1, "completed", "success"))
artefacto(c4, sin=("StockService",))
frena_sin_tocar("falta un .exe", "StockService")

# Un .ps1 de scripts/ SÍ es código (OtterBlindaje lo ejecuta): solo las guías .txt no cuentan.
c5 = commit({"scripts/blindar_local.ps1": "v5"}, "código 5")
corridas((c5, "in_progress", ""), (c4, "completed", "success"), (c1, "completed", "success"))
frena_sin_tocar("el build de hoy se está compilando (el de ayer es de otro código)", "todavia esta compilando")
corridas((c5, "completed", "failure"), (c4, "completed", "success"), (c1, "completed", "success"))
frena_sin_tocar("el build de hoy falló", "fallo")
corridas((c5, "completed", "success"), (c4, "completed", "success"), (c1, "completed", "success"))
frena_sin_tocar("el build de hoy venció", "no hay un build del codigo de hoy")
if not fallos:
    ok("frena sin tocar el pendrive: BUILD.txt de otro commit, un .exe que falta, y el código de hoy "
       "sin build (compilando, fallado o vencido)")

shutil.rmtree(BASE, ignore_errors=True)

if fallos:
    print("\n=== FALLOS BUILD AL PENDRIVE ===")
    for f in fallos:
        print(f" - {f}")
    sys.exit(1)
print("\n=== BUILD AL PENDRIVE OK ===")

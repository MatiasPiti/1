"""Actualizar la PC del local desde la casa, por SSH (12/12/2026).

scripts/actualizar_por_ssh.sh (en la laptop) manda el build a la PC y corre ahí el Actualizador
sin ventana, como tarea programada, con la ayuda de scripts/otter_remoto.ps1 (en la PC). Una
equivocación acá es la Caja a medias a la mañana siguiente, sin nadie en el local, o la dirección
de la PC en una captura. Lo que se prueba:

- sin la llave de la laptop no hace nada; --instalar-llave la pone, y después entra con ella;
- la PC fuera de Tailscale o la conexión caída: frena, y la dirección de la PC no sale NUNCA;
- de punta a punta: manda el build (solo lo que se instala), lo compara, lo descomprime, corre el
  Actualizador sin ventana DE VERDAD sobre una instalación de mentira, muestra el informe y dice
  cómo terminó; borra la tarea y lo viejo de la PC;
- lo ya mandado no se manda de nuevo (--solo-mandar de día, actualizar de noche);
- si la subida se corta, sigue desde donde quedó; si llegó dañado, lo manda entero otra vez;
- con la Caja abierta en la PC no lanza nada;
- un Actualizador viejo (sin --sin-ventana) se detiene sin tocar nada; uno que muere sin
  terminar su informe se dice;
- --resultado muestra cómo terminó la última;
- la vuelta atrás (--build con lo guardado de un pendrive) instala eso, con el Actualizador del
  build de hoy.

El ayudante de la PC se corre de verdad con PowerShell (pwsh, si está; si no, esa parte se
saltea). Lo que solo existe en Windows (las tareas programadas, los permisos) se prueba en
Windows con el powershell.exe de siempre: que la carpeta quede solo para administradores y SYSTEM,
que las llaves queden con sus permisos, y una tarea de verdad como SYSTEM.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(RAIZ, "scripts", "actualizar_por_ssh.sh")
AYUDANTE = os.path.join(RAIZ, "scripts", "otter_remoto.ps1")
IP = "100.88.77.66"
sys.path.insert(0, RAIZ)

fallos = []


def ok(texto):
    print(f"OK: {texto}")


def esperar(condicion, texto):
    if not condicion:
        fallos.append(texto)
    return condicion


def leer(ruta):
    if not os.path.exists(ruta):
        return ""
    with open(ruta, encoding="utf-8", errors="replace") as f:
        return f.read()


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        f.write(texto)


# ================================================================ #
# 1. Lo estático (en cualquier sistema)
# ================================================================ #
script = leer(SCRIPT)
ayudante = leer(AYUDANTE)
esperar(all(ord(c) < 128 for c in ayudante),
        "otter_remoto.ps1 tiene caracteres que no son ASCII: PowerShell 5.1 lee en ANSI un .ps1 sin BOM y los rompe")
for nombre, texto in (("actualizar_por_ssh.sh", script), ("otter_remoto.ps1", ayudante)):
    esperar(not re.search(r"\b100\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", texto),
            f"{nombre} tiene una dirección de Tailscale escrita: el repo es público")
# Los permisos por SID: en el Windows del local el grupo se llama "Administradores".
for linea in [l for l in ayudante.splitlines() if "icacls" in l.lower() or "/grant" in l]:
    esperar(not re.search(r"Administrador|Administrators|'SYSTEM:|\"SYSTEM:", linea),
            f"otter_remoto.ps1 da permisos por nombre y no por SID: {linea.strip()}")
esperar("'*S-1-5-32-544'" in ayudante and "'*S-1-5-18'" in ayudante,
        "otter_remoto.ps1 no usa los SID de Administradores y SYSTEM")
# "$SID_X:(OI)" PowerShell lo lee como una variable con ámbito (como $env:) y queda vacía.
esperar(not re.search(r'"\$[A-Za-z_]+:', ayudante),
        'otter_remoto.ps1 tiene "$variable:..." en un texto: PowerShell lo lee como $env: (va "$($variable):")')
# Lanzado desde un PowerShell 7 (el CI, o un SSH con pwsh), el 5.1 hereda sus carpetas de módulos
# y los cmdlets que vienen de un módulo "no existen": en el CI de Windows, Get-FileHash. Lo crítico
# va con .NET, y el ayudante limpia esas carpetas al arrancar.
for cmdlet in ("Get-FileHash", "Get-Acl", "Set-Acl", "New-TemporaryFile", "Format-Hex", "New-Guid"):
    esperar(cmdlet not in ayudante, f"otter_remoto.ps1 usa {cmdlet}, que puede no cargar (va con .NET)")
esperar("PSModulePath" in ayudante, "otter_remoto.ps1 no limpia las carpetas de módulos de PowerShell 7")
# El script y el ayudante hablan de la misma carpeta y del mismo informe que lee el Actualizador.
m = re.search(r"\[string\]\$Base = '([^']+)'", ayudante)
esperar(m and f"BASE_WIN='{m.group(1)}'" in script,
        "la carpeta de la PC no es la misma en actualizar_por_ssh.sh y en otter_remoto.ps1")
esperar('--sin-ventana --informe' in ayudante and "resultado.txt" in ayudante and "resultado.txt" in script,
        "el ayudante no lanza el Actualizador con --sin-ventana --informe ...resultado.txt")
esperar("-UserId 'SYSTEM'" in ayudante and "ExecutionTimeLimit" in ayudante,
        "la tarea no corre como SYSTEM o no tiene tope de tiempo")
# Nunca el Actualizador directo en la sesión de SSH (se muere si se corta): siempre la tarea.
esperar("OtterActualizador.exe --sin-ventana" not in script and "Start-ScheduledTask" in ayudante,
        "el Actualizador se corre directo por SSH y no como tarea: si se corta la conexión queda a medias")
from apps.actualizador import main as act  # noqa: E402
esperar(re.search(r"^APPS_LOCAL=\(MaestroCaja MaestroDueno StockService\)$", script, re.M)
        and act.APPS_LOCAL == ["MaestroCaja", "MaestroDueno", "StockService"],
        "lo que manda el script no es lo que instala el Actualizador (APPS_LOCAL)")
if not fallos:
    ok("lo estático: el ayudante en ASCII, permisos por SID, sin direcciones, la misma carpeta y el "
       "mismo informe en los dos lados, la tarea como SYSTEM con tope")


# ================================================================ #
# 2. En Linux: el script de verdad contra una PC de mentira
# ================================================================ #
PWSH = os.environ.get("OTTER_PWSH") or shutil.which("pwsh")
faltan = [p for p in ("bash", "tar", "sha256sum", "sed") if not shutil.which(p)]
if os.name == "nt":
    print("En Windows, el script de la laptop no se corre (es para la laptop Linux).")
elif faltan or not PWSH:
    print(f"SALTEADA la prueba de punta a punta: faltan {', '.join(faltan + ([] if PWSH else ['pwsh']))}")
else:
    BASE = tempfile.mkdtemp(prefix="ssh_")
    FAKE = os.path.join(BASE, "pc")             # lo que hay "en la PC"
    REMOTO = os.path.join(FAKE, "OtterActualizacion")
    LLAVES = os.path.join(FAKE, "ProgramData_ssh")
    INSTALACION = os.path.join(FAKE, "SistemaDual")
    BIN = os.path.join(BASE, "bin")
    CACHE = os.path.join(BASE, "otter_builds")
    LLAVE = os.path.join(BASE, "llaves", "otter_soporte")
    CASA = os.path.join(BASE, "casa")
    os.makedirs(os.path.join(CASA, "Desktop"))
    os.makedirs(LLAVES)
    escribir(os.path.join(LLAVES, "sshd_config"),
             "Match Group administrators\n       AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys\n")

    # ---------------------------------------------------------- los programas de mentira
    COMUN = f'''
import json, os, shlex, shutil, signal, subprocess, sys, time
FAKE = {FAKE!r}; REMOTO = {REMOTO!r}; LLAVES = {LLAVES!r}; INSTALACION = {INSTALACION!r}
PWSH = {PWSH!r}; RAIZ = {RAIZ!r}; IP = {IP!r}; BIN = {BIN!r}
def anotar(**d):
    with open(os.path.join(FAKE, "log.jsonl"), "a") as f:
        f.write(json.dumps(d) + "\\n")
def caida():
    if os.path.exists(os.path.join(FAKE, "caida")):
        sys.stderr.write("ssh: connect to host " + IP + " port 22: Connection timed out\\n")
        sys.exit(255)
def remota(ruta):
    assert ruta.startswith("/C:/OtterActualizacion"), ruta
    return REMOTO + ruta[len("/C:/OtterActualizacion"):]
def opciones(args, con_valor):
    i, op, ctl = 0, [], None
    while i < len(args):
        a = args[i]
        if a in con_valor:
            if a == "-O": ctl = args[i + 1]
            if a == "-o": op.append(args[i + 1])
            if a == "-i": op.append("identity=" + args[i + 1])
            if a == "-b": op.append("lote=" + args[i + 1])
            i += 2; continue
        if a.startswith("-") and len(a) > 1:
            i += 1; continue
        break
    return op, ctl, args[i], args[i + 1:]
'''
    escribir(os.path.join(BIN, "tailscale"), f"""#!/bin/sh
if [ "$1 $2 $3" = "ip -4 caja" ]; then echo {IP}; exit 0; fi
echo "no existe ese equipo" >&2; exit 1
""")

    escribir(os.path.join(BIN, "ssh"), "#!/usr/bin/env python3\n" + COMUN + r'''
op, ctl, destino, palabras = opciones(sys.argv[1:], {"-o", "-i", "-O", "-S", "-p", "-l", "-E", "-F"})
if ctl:
    sys.exit(0)
caida()
comando = " ".join(palabras)
anotar(prog="ssh", op=op, comando=comando)
assert destino == "otter_soporte@" + IP, destino
# Con llave: entra solo si su .pub está en las llaves de los administradores (como el SSH de
# Windows). Con contraseña (--instalar-llave) entra siempre.
if "PreferredAuthentications=publickey" in op:
    llave = [o.split("=", 1)[1] for o in op if o.startswith("identity=")][0]
    cuerpo = open(llave + ".pub").read().split()[1]
    autorizadas = os.path.join(LLAVES, "administrators_authorized_keys")
    if not os.path.exists(autorizadas) or cuerpo not in open(autorizadas).read():
        sys.stderr.write("otter_soporte@" + IP + ": Permission denied (publickey).\n")
        sys.exit(255)
if comando == "echo OTTER_OK":
    sys.stdout.write("OTTER_OK\r\n"); sys.exit(0)
partes = comando.split()
assert partes[:5] == ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"], comando
assert partes[5] == r"C:\OtterActualizacion\otter_remoto.ps1", partes[5]
verbo = partes[6] if len(partes) > 6 else ""
nombre = partes[7] if len(partes) > 7 else ""
estado_tarea = os.path.join(FAKE, "tarea.json")

def tarea():
    return json.load(open(estado_tarea)) if os.path.exists(estado_tarea) else None

def salir(lineas, codigo=0):
    sys.stdout.write("".join(l + "\r\n" for l in lineas)); sys.exit(codigo)

t = tarea()
if verbo in ("preparar", "desempacar", "lanzar") and t and t["estado"] == "Running":
    salir(["ERROR=hay una actualizacion corriendo: espera a que termine"], 1)
if verbo == "lanzar":
    carpeta = os.path.join(REMOTO, nombre)
    if not os.path.exists(os.path.join(carpeta, ".listo")):
        salir(["ERROR=ese build no esta desempacado"], 1)
    if os.path.exists(os.path.join(carpeta, "resultado.txt")):
        os.remove(os.path.join(carpeta, "resultado.txt"))
    json.dump({"estado": "Running", "resultado": 267009}, open(estado_tarea, "w"))
    p = subprocess.Popen([sys.executable, os.path.join(BIN, "tarea.py"), nombre], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    json.dump({"estado": "Running", "resultado": 267009, "pid": p.pid}, open(estado_tarea, "w"))
    salir(["LANZADO=si"])
if verbo == "estado":
    informe = os.path.join(REMOTO, nombre, "resultado.txt")
    texto = open(informe, encoding="utf-8").read() if os.path.exists(informe) else ""
    salir(["TAREA=" + (t["estado"] if t else "no_existe"), "RESULTADO=" + (str(t["resultado"]) if t else ""),
           "INFORME_BYTES=" + str(len(texto.encode())),
           "FIN=" + ("si" if any(l.startswith("=== FIN: ") for l in texto.splitlines()) else "no")])
if verbo == "detener":
    if t and t["estado"] == "Running":
        try:
            os.killpg(t["pid"], signal.SIGKILL)
        except Exception:
            pass
        t.update(estado="Ready", resultado=267014); json.dump(t, open(estado_tarea, "w"))
    salir(["TAREA=" + (t["estado"] if t else "no_existe")])
if verbo == "borrar-tarea":
    if t and t["estado"] == "Running":
        salir(["TAREA_BORRADA=corriendo"])
    if t:
        os.remove(estado_tarea); salir(["TAREA_BORRADA=si"])
    salir(["TAREA_BORRADA=no_existia"])
# Lo demás, el ayudante DE VERDAD (el que llegó a la PC por sftp), con PowerShell.
r = subprocess.run([PWSH, "-NoProfile", "-File", os.path.join(REMOTO, "otter_remoto.ps1")]
                   + [x for x in (verbo, nombre) if x]
                   + ["-Base", REMOTO, "-ArchivoLlaves", os.path.join(LLAVES, "administrators_authorized_keys")],
                   capture_output=True, text=True)
salida = r.stdout.replace("\r\n", "\n").splitlines()
if t and verbo == "preparar":
    salida = ["TAREA=" + t["estado"] if l.startswith("TAREA=") else l for l in salida]
salir(salida, r.returncode)
''')

    escribir(os.path.join(BIN, "tarea.py"), "#!/usr/bin/env python3\n" + COMUN + r'''
nombre = sys.argv[1]
time.sleep(0.2)
carpeta = os.path.join(REMOTO, nombre)
informe = os.path.join(carpeta, "resultado.txt")
modo = open(os.path.join(FAKE, "modo_tarea")).read().strip() if os.path.exists(os.path.join(FAKE, "modo_tarea")) else "real"
if modo == "viejo":            # un Actualizador de antes: abre su ventana y espera el botón
    time.sleep(300); codigo = 0
elif modo == "fin0":
    with open(informe, "w", encoding="utf-8", newline="") as f:
        f.write("=== ACTUALIZADOR SIN VENTANA ===\r\n   [SI] todo\r\n\r\n=== FIN: 0 (actualizada, revision toda en SI) ===\r\n")
    codigo = 0
elif modo == "muere":
    with open(informe, "w", encoding="utf-8", newline="") as f:
        f.write("=== ACTUALIZADOR SIN VENTANA ===\r\nActualizando MaestroCaja...\r\n")
    codigo = 3
else:                          # el Actualizador sin ventana de verdad, sobre la instalación de mentira
    codigo = subprocess.run([os.environ["FAKE_PYTHON"], os.path.join(RAIZ, "apps", "actualizador", "main.py"),
                             "--sin-ventana", "--origen", carpeta, "--destino", INSTALACION, "--informe", informe],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
estado = os.path.join(FAKE, "tarea.json")
t = json.load(open(estado))
if t["estado"] == "Running":
    t.update(estado="Ready", resultado=codigo); json.dump(t, open(estado, "w"))
''')

    escribir(os.path.join(BIN, "sftp"), "#!/usr/bin/env python3\n" + COMUN + r'''
op, ctl, destino, _resto = opciones(sys.argv[1:], {"-o", "-i", "-b", "-P", "-S", "-F", "-l"})
caida()
assert destino == "otter_soporte@" + IP, destino
lote = [o.split("=", 1)[1] for o in op if o.startswith("lote=")][0]
for linea in open(lote).read().splitlines():
    linea = linea.strip()
    if not linea:
        continue
    ignorar = linea.startswith("-")
    partes = shlex.split(linea.lstrip("-"))
    orden = partes[0]
    anotar(prog="sftp", orden=orden, args=[os.path.basename(p) for p in partes[1:]])
    try:
        if orden == "progress":
            pass
        elif orden == "mkdir":
            os.mkdir(remota(partes[1]))
        elif orden in ("put", "reput"):
            local, remoto = partes[1], remota(partes[2])
            datos = open(local, "rb").read()
            desde = 0
            if orden == "reput":
                desde = os.path.getsize(remoto)          # falla si no existe, como el de verdad
            corte = os.path.join(FAKE, "cortar_subida")
            hasta = len(datos)
            if remoto.endswith(".tar.gz") and os.path.exists(corte):
                hasta = min(hasta, int(open(corte).read())); os.remove(corte)
            with open(remoto, "ab" if orden == "reput" else "wb") as f:
                f.write(datos[desde:hasta])
            danar = os.path.join(FAKE, "danar_subida")
            if remoto.endswith(".tar.gz") and os.path.exists(danar) and hasta == len(datos):
                os.remove(danar)
                with open(remoto, "r+b") as f:
                    f.seek(len(datos) // 2); b = f.read(1); f.seek(len(datos) // 2); f.write(bytes([b[0] ^ 255]))
            if hasta < len(datos):
                sys.stderr.write("Connection to " + IP + " closed by remote host.\n"); sys.exit(1)
        elif orden == "get":
            shutil.copyfile(remota(partes[1]), partes[2])
        elif orden == "rm":
            os.remove(remota(partes[1]))
        else:
            raise RuntimeError("orden desconocida " + orden)
    except SystemExit:
        raise
    except Exception as e:
        if not ignorar:
            sys.stderr.write(str(e) + "\n"); sys.exit(1)
''')
    escribir(os.path.join(BIN, "ssh-keygen"), "#!/usr/bin/env python3\n" + COMUN + r'''
args = sys.argv[1:]
anotar(prog="ssh-keygen", args=args)
llave = args[args.index("-f") + 1]
assert args[args.index("-t") + 1] == "ed25519", args
os.makedirs(os.path.dirname(llave), exist_ok=True)
open(llave, "w").write("PRIVADA DE MENTIRA\n")
open(llave + ".pub", "w").write("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPruebaDeOtterSoporte otter-soporte-laptop\n")
''')
    escribir(os.path.join(BIN, "bajar.sh"), "#!/bin/sh\necho \"Build de hoy: listo\"\nexit \"${FAKE_BAJAR_RC:-0}\"\n")
    for nombre in os.listdir(BIN):
        os.chmod(os.path.join(BIN, nombre), 0o755)

    # ---------------------------------------------------------- builds e instalación
    def build_de_github(sha, contenido="NUEVO"):
        carpeta = os.path.join(CACHE, sha)
        for app in ("OtterActualizador", "MaestroCaja", "MaestroDueno", "StockService", "USB_Mantenimiento",
                    "DuenoRemoto", "OtterBlindaje"):
            escribir(os.path.join(carpeta, app, f"{app}.exe"), f"{contenido} {app}")
            # Algo que no se comprime: así el paquete es más grande que el corte de la subida.
            os.makedirs(os.path.join(carpeta, app, "_internal"), exist_ok=True)
            with open(os.path.join(carpeta, app, "_internal", "base_library.zip"), "wb") as f:
                f.write(os.urandom(20000))
        escribir(os.path.join(carpeta, "BUILD.txt"), f"commit: {sha}\nfecha (UTC): 2026-12-12 10:00\n")
        return carpeta

    def instalacion():
        shutil.rmtree(INSTALACION, ignore_errors=True)
        for app in ("MaestroCaja", "MaestroDueno", "StockService"):
            escribir(os.path.join(INSTALACION, app, f"{app}.exe"), "VIEJO")
        escribir(os.path.join(INSTALACION, "config.ini"), "[remoto]\nhabilitado = true\npuerto = 8765\ntoken = T\n")
        escribir(os.path.join(INSTALACION, "database", "stock.db"), "")

    def programas():
        return {a: leer(os.path.join(INSTALACION, a, f"{a}.exe")) for a in ("MaestroCaja", "MaestroDueno", "StockService")}

    def log():
        ruta = os.path.join(FAKE, "log.jsonl")
        return [json.loads(l) for l in open(ruta)] if os.path.exists(ruta) else []

    def limpiar_log():
        if os.path.exists(os.path.join(FAKE, "log.jsonl")):
            os.remove(os.path.join(FAKE, "log.jsonl"))

    def subidas_del_paquete():
        return [e["orden"] for e in log() if e["prog"] == "sftp" and e["orden"] in ("put", "reput")
                and e["args"] and e["args"][0].endswith(".tar.gz")]

    def correr(*args, **extra_env):
        limpiar_log()
        env = dict(os.environ, PATH=BIN + os.pathsep + os.environ["PATH"], OTTER_BUILDS=CACHE,
                   OTTER_LLAVE_SSH=LLAVE, OTTER_CONTROL_SSH=os.path.join(BASE, "control"),
                   OTTER_SCRIPT_BAJAR=os.path.join(BIN, "bajar.sh"), OTTER_ESPERA_SSH="0.3",
                   OTTER_ESPERA_INFORME="20", OTTER_TOPE_SSH="120", FAKE_PYTHON=sys.executable,
                   HOME=CASA, USERPROFILE=CASA)
        env.pop("DISPLAY", None)
        env.update(extra_env)
        p = subprocess.run(["bash", SCRIPT, *args], env=env, capture_output=True, text=True, timeout=300)
        salida = p.stdout + p.stderr
        esperar(IP not in salida, f"la dirección de la PC salió en la pantalla ({' '.join(args)}):\n{salida}")
        return p.returncode, salida

    def modo_tarea(modo):
        escribir(os.path.join(FAKE, "modo_tarea"), modo)

    SHA1 = "1" * 40
    build_de_github(SHA1)
    instalacion()

    # ---------------------------------------------------------- 2.1 la llave
    codigo, salida = correr()
    esperar(codigo != 0 and "--instalar-llave" in salida and programas()["MaestroCaja"] == "VIEJO",
            f"sin la llave de la laptop tenía que frenar mandando a --instalar-llave ({codigo}):\n{salida}")
    escribir(LLAVE, "PRIVADA DE MENTIRA\n")
    escribir(LLAVE + ".pub", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPruebaDeOtterSoporte otter-soporte-laptop\n")
    codigo, salida = correr()
    esperar(codigo != 0 and "nunca la pusiste" in salida,
            f"con una llave que la PC no conoce tenía que frenar diciendo cómo ponerla ({codigo}):\n{salida}")
    os.remove(LLAVE)
    os.remove(LLAVE + ".pub")
    codigo, salida = correr("--instalar-llave")
    autorizadas = os.path.join(LLAVES, "administrators_authorized_keys")
    esperar(codigo == 0 and "entra a la PC con su llave" in salida and os.path.exists(LLAVE)
            and [e for e in log() if e["prog"] == "ssh-keygen"]
            and "PruebaDeOtterSoporte" in leer(autorizadas) and "no le saques foto" in salida,
            f"--instalar-llave no creó la llave de la laptop y la dejó andando ({codigo}):\n{salida}")
    primeras = [e for e in log() if e["prog"] == "ssh"]
    esperar(primeras and "PubkeyAuthentication=no" in primeras[0]["op"]
            and any("ControlPath=none" in e["op"] and "PreferredAuthentications=publickey" in e["op"] for e in primeras),
            "--instalar-llave no entró con contraseña y después probó la llave sola")
    codigo, salida = correr("--instalar-llave")
    esperar(codigo == 0 and "ya estaba puesta" in salida and leer(autorizadas).count("PruebaDeOtterSoporte") == 1
            and not [e for e in log() if e["prog"] == "ssh-keygen"],
            f"--instalar-llave dos veces tenía que dejarla una sola vez ({codigo}):\n{salida}")
    if not [f for f in fallos if "llave" in f]:
        ok("sin llave no hace nada; --instalar-llave crea la de la laptop, entra con contraseña, la pone "
           "(una vez) y prueba entrar con ella sola")

    # ---------------------------------------------------------- 2.2 sin PC
    codigo, salida = correr("--pc", "otra")
    esperar(codigo != 0 and "no encuentro la PC" in salida and "network is down" in salida,
            f"con la PC fuera de Tailscale tenía que frenar ({codigo}):\n{salida}")
    escribir(os.path.join(FAKE, "caida"), "")
    codigo, salida = correr()
    os.remove(os.path.join(FAKE, "caida"))
    esperar(codigo != 0 and "no pude entrar a la PC" in salida and "la-PC" in salida,
            f"con la conexión caída tenía que frenar tapando la dirección ({codigo}):\n{salida}")
    if not [f for f in fallos if "Tailscale" in f or "caída" in f or "dirección" in f]:
        ok("la PC fuera de Tailscale o sin conexión: frena, y la dirección sale tapada")

    # ---------------------------------------------------------- 2.3 de punta a punta
    escribir(os.path.join(REMOTO, "viejo_build", "x.txt"), "de otra vez")
    codigo, salida = correr()
    nombre1 = SHA1[:12]
    carpeta1 = os.path.join(REMOTO, nombre1)
    esperar(codigo == 1 and "revision final dejo algo en NO" in salida and "=== REVISIÓN FINAL ===" in salida,
            f"de punta a punta tenía que terminar actualizada con pendientes (sin Windows, la revisión da NO) "
            f"({codigo}):\n{salida}")
    esperar(set(programas().values()) == {"NUEVO MaestroCaja", "NUEVO MaestroDueno", "NUEVO StockService"},
            f"la instalación no quedó con los programas nuevos: {programas()}")
    esperar("token = T" in leer(os.path.join(INSTALACION, "config.ini")), "se tocó el config.ini")
    esperar(sorted(os.listdir(REMOTO)) == sorted([nombre1, "otter_remoto.ps1"]),
            f"en la PC quedó algo más que el build y el ayudante: {sorted(os.listdir(REMOTO))}")
    esperar(os.path.isdir(carpeta1) and sorted(n for n in os.listdir(carpeta1) if not n.startswith(".")) ==
            ["BUILD.txt", "MaestroCaja", "MaestroDueno", "OtterActualizador", "StockService", "resultado.txt"],
            f"el paquete no lleva solo lo que se instala: {os.path.isdir(carpeta1) and sorted(os.listdir(carpeta1))}")
    esperar(not os.path.exists(os.path.join(FAKE, "tarea.json")), "quedó la tarea programada en la PC")
    esperar(leer(os.path.join(CACHE, "ssh", "ultimo")).strip() == nombre1, "no anotó cuál fue la última")
    informe1 = os.path.join(CACHE, "ssh", f"resultado-{nombre1}.txt")
    esperar(os.path.exists(informe1) and "=== FIN: 1" in leer(informe1), "no dejó el informe en la laptop")
    esperar(subidas_del_paquete() == ["put"], f"las subidas no fueron una sola: {subidas_del_paquete()}")
    if not [f for f in fallos if "punta" in f or "instalación" in f or "paquete" in f or "tarea" in f
            or "config" in f or "quedó" in f or "informe" in f]:
        ok("de punta a punta: manda solo lo que se instala, lo descomprime, el Actualizador sin ventana "
           "actualiza, se ve el informe, y la PC queda sin la tarea y sin lo viejo")

    # ---------------------------------------------------------- 2.4 no se manda dos veces / --resultado
    instalacion()
    modo_tarea("fin0")
    codigo, salida = correr()
    esperar(codigo == 0 and "ya esta en la PC" in salida and "LISTO" in salida and subidas_del_paquete() == [],
            f"con el build ya en la PC no tenía que mandarlo otra vez, y con FIN 0 decir LISTO ({codigo}, "
            f"{subidas_del_paquete()}):\n{salida}")
    codigo, salida = correr("--resultado")
    esperar(codigo == 0 and "=== FIN: 0" in salida and "LISTO" in salida,
            f"--resultado tenía que mostrar cómo terminó la última ({codigo}):\n{salida}")
    if not [f for f in fallos if "otra vez" in f or "--resultado" in f]:
        ok("lo ya mandado no se manda de nuevo; --resultado muestra cómo terminó la última")

    # ---------------------------------------------------------- 2.5 --solo-mandar, corte y daño
    shutil.rmtree(os.path.join(CACHE, SHA1))
    SHA2 = "2" * 40
    build_de_github(SHA2)
    paquete2 = os.path.join(CACHE, "ssh", f"{SHA2[:12]}.tar.gz")
    escribir(os.path.join(FAKE, "cortar_subida"), "3000")
    codigo, salida = correr("--solo-mandar")
    esperar(codigo == 0 and "Listo para actualizar" in salida and subidas_del_paquete() == ["put", "reput"]
            and "desde donde se corto" in salida and os.path.exists(os.path.join(REMOTO, SHA2[:12], ".listo"))
            and not [e for e in log() if e["prog"] == "ssh" and " lanzar " in e["comando"]],
            f"--solo-mandar con la subida cortada tenía que seguir desde ahí y no actualizar ({codigo}, "
            f"{subidas_del_paquete()}):\n{salida}")
    esperar(not os.path.exists(os.path.join(CACHE, "ssh", f"{SHA1[:12]}.tar.gz")) and os.path.exists(paquete2),
            "en la laptop quedó el paquete del build anterior")
    shutil.rmtree(os.path.join(REMOTO, SHA2[:12]), ignore_errors=True)
    escribir(os.path.join(FAKE, "danar_subida"), "")
    codigo, salida = correr("--solo-mandar")
    esperar(codigo == 0 and "lo mando entero de nuevo" in salida and subidas_del_paquete() == ["put", "put"]
            and os.path.exists(os.path.join(REMOTO, SHA2[:12], ".listo")),
            f"con lo subido dañado tenía que mandarlo entero otra vez ({codigo}, {subidas_del_paquete()}):\n{salida}")
    if not [f for f in fallos if "solo-mandar" in f or "dañado" in f or "anterior" in f]:
        ok("--solo-mandar no actualiza; una subida cortada sigue desde donde quedó y una dañada se manda "
           "entera otra vez")

    # ---------------------------------------------------------- 2.6 la Caja abierta
    instalacion()
    modo_tarea("real")
    caja_falsa = os.path.join(BASE, "MaestroCaja")
    shutil.copy(shutil.which("sleep"), caja_falsa)
    proceso_caja = subprocess.Popen([caja_falsa, "60"])
    try:
        codigo, salida = correr()
    finally:
        proceso_caja.kill()
        proceso_caja.wait()
    esperar(codigo != 0 and "abierto la Caja" in salida and "no se toco nada" in salida
            and programas()["MaestroCaja"] == "VIEJO"
            and not [e for e in log() if e["prog"] == "ssh" and " lanzar " in e["comando"]],
            f"con la Caja abierta en la PC no tenía que lanzar nada ({codigo}):\n{salida}")
    if not [f for f in fallos if "Caja abierta" in f]:
        ok("con la Caja abierta en la PC no se lanza nada, y lo dice")

    # ---------------------------------------------------------- 2.7 Actualizador viejo, y uno que muere
    modo_tarea("viejo")
    codigo, salida = correr(OTTER_ESPERA_INFORME="1")
    esperar(codigo != 0 and "no sabe correr sin ventana" in salida and programas()["MaestroCaja"] == "VIEJO"
            and [e for e in log() if e["prog"] == "ssh" and e["comando"].endswith(" detener")]
            and not os.path.exists(os.path.join(FAKE, "tarea.json")),
            f"con un Actualizador sin --sin-ventana tenía que detenerlo y decirlo ({codigo}):\n{salida}")
    modo_tarea("muere")
    codigo, salida = correr()
    esperar(codigo != 0 and "termino sin terminar su informe" in salida and "Actualizando MaestroCaja" in salida,
            f"con un Actualizador que muere sin FIN tenía que decirlo y mostrar lo que llegó ({codigo}):\n{salida}")
    if not [f for f in fallos if "Actualizador" in f]:
        ok("un Actualizador viejo se detiene sin tocar nada; uno que muere sin terminar el informe se dice")

    # ---------------------------------------------------------- 2.8 la vuelta atrás
    instalacion()
    modo_tarea("real")
    GUARDADO = os.path.join(CACHE, "guardado")
    for app in ("MaestroCaja", "MaestroDueno", "StockService"):
        escribir(os.path.join(GUARDADO, app, f"{app}.exe"), f"GUARDADO {app}")
    escribir(os.path.join(GUARDADO, "GUARDADO.txt"), "guardado el 5/12 del pendrive OTTER\n")
    codigo, salida = correr("--build", GUARDADO)
    vueltas = [n for n in os.listdir(REMOTO) if n.startswith("vuelta-")]
    esperar(codigo == 1 and programas()["MaestroCaja"] == "GUARDADO MaestroCaja" and len(vueltas) == 1
            and leer(os.path.join(REMOTO, vueltas[0], "OtterActualizador", "OtterActualizador.exe"))
            == "NUEVO OtterActualizador",
            f"la vuelta atrás tenía que instalar lo guardado con el Actualizador del build de hoy ({codigo}, "
            f"{programas()}):\n{salida}")
    shutil.rmtree(os.path.join(CACHE, SHA2))
    codigo, salida = correr("--build", GUARDADO)
    esperar(codigo != 0 and "build de hoy bajado" in salida,
            f"la vuelta atrás sin el build de hoy bajado tenía que frenar ({codigo}):\n{salida}")
    if not [f for f in fallos if "vuelta atrás" in f]:
        ok("la vuelta atrás instala lo guardado con el Actualizador del build de hoy; sin él, frena")

    # Lo de siempre desde el 31/12/2026 (paso 4 de la guía): el build que anda en el local se muda a
    # "guardado" ANTES de bajar el nuevo, que lo borraría. Es un build entero: va con su Actualizador.
    SHA3 = "3" * 40
    shutil.rmtree(GUARDADO)
    os.rename(build_de_github(SHA3, "ANTERIOR"), GUARDADO)
    instalacion()
    codigo, salida = correr("--build", GUARDADO)
    esperar(codigo == 1 and f"build {SHA3[:7]}" in salida
            and set(programas().values()) == {"ANTERIOR MaestroCaja", "ANTERIOR MaestroDueno", "ANTERIOR StockService"}
            and leer(os.path.join(REMOTO, SHA3[:12], "OtterActualizador", "OtterActualizador.exe"))
            == "ANTERIOR OtterActualizador",
            f"un build entero guardado tenía que instalarse solo, sin el de hoy ({codigo}, {programas()}):\n{salida}")
    if not [f for f in fallos if "build entero guardado" in f]:
        ok("un build de GitHub mudado a la vuelta atrás se instala con su propio Actualizador")


# ================================================================ #
# 3. En Windows: el ayudante con el PowerShell de siempre
# ================================================================ #
def ps(*args):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", AYUDANTE, *args],
                       capture_output=True, text=True, timeout=180)
    return r.returncode, dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l), r.stdout + r.stderr


def sids(ruta):
    # Con GetAccessControl() y no con Get-Acl: este powershell.exe lo lanza Python desde el pwsh 7
    # del CI y hereda sus carpetas de módulos, y ahí Get-Acl "no existe" (devolvía vacío).
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"$a = (Get-Item -LiteralPath '{ruta}' -Force).GetAccessControl(); "
                        "'PROTEGIDA=' + $a.AreAccessRulesProtected; "
                        "$a.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | "
                        "ForEach-Object { 'SID=' + $_.IdentityReference.Value }"],
                       capture_output=True, text=True, timeout=60)
    lineas = r.stdout.splitlines()
    if not any(l.startswith("PROTEGIDA=") and len(l) > 10 for l in lineas):
        print("No se pudieron leer los permisos de", ruta, "->", (r.stdout + r.stderr).strip()[:500])
    return ("PROTEGIDA=True" in lineas), {l[4:] for l in lineas if l.startswith("SID=")}


def es_admin():
    return subprocess.run(["powershell", "-NoProfile", "-Command",
                           "([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent())"
                           ".IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)"],
                          capture_output=True, text=True).stdout.strip() == "True"


if os.name == "nt" and not es_admin():
    # En la PC del local el SSH entra como administrador; el CI de Windows también lo es.
    print("SALTEADA la parte de Windows: estas pruebas no corren como administrador")
elif os.name == "nt":
    base_w = os.path.join(tempfile.mkdtemp(prefix="ci_"), "OtterActualizacionPrueba")
    nombre_w = "abc123def456"
    codigo, d, texto = ps("preparar", nombre_w, "-Base", base_w, "-Tarea", "OtterPruebaCI")
    esperar(codigo == 0 and d.get("PERMISOS") == "ok" and d.get("LISTO") == "no",
            f"preparar en Windows no anduvo ({codigo}):\n{texto}")
    protegida, quienes = sids(base_w)
    esperar(protegida and quienes == {"S-1-5-32-544", "S-1-5-18"},
            f"la carpeta no quedó solo para Administradores y SYSTEM (protegida={protegida}, {quienes}):\n{texto}")
    # Un paquete como el de la laptop, con el tar de Windows.
    origen_w = tempfile.mkdtemp(prefix="paq_")
    for app in ("OtterActualizador", "MaestroCaja", "MaestroDueno", "StockService"):
        escribir(os.path.join(origen_w, app, f"{app}.exe"), "x")
    paquete_w = os.path.join(base_w, f"{nombre_w}.tar.gz")
    with tarfile.open(paquete_w, "w:gz") as t:
        for app in os.listdir(origen_w):
            t.add(os.path.join(origen_w, app), arcname=app)
    codigo, d, texto = ps("huella", nombre_w, "-Base", base_w)
    import hashlib
    esperar(d.get("HUELLA") == hashlib.sha256(open(paquete_w, "rb").read()).hexdigest(),
            f"la huella de Windows no es la sha256 del paquete:\n{texto}")
    codigo, d, texto = ps("desempacar", nombre_w, "-Base", base_w, "-Tarea", "OtterPruebaCI")
    esperar(codigo == 0 and os.path.isfile(os.path.join(base_w, nombre_w, ".listo"))
            and os.path.isfile(os.path.join(base_w, nombre_w, "MaestroCaja", "MaestroCaja.exe"))
            and not os.path.exists(paquete_w),
            f"desempacar con el tar de Windows no anduvo ({codigo}):\n{texto}")
    # Las llaves, con sus permisos.
    ssh_w = tempfile.mkdtemp(prefix="ssh_")
    escribir(os.path.join(ssh_w, "sshd_config"),
             "Match Group administrators\n  AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys\n")
    escribir(os.path.join(base_w, "llave.pub"), "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPruebaCI otter-soporte-laptop\n")
    llaves_w = os.path.join(ssh_w, "administrators_authorized_keys")
    codigo, d, texto = ps("instalar-llave", "-Base", base_w, "-ArchivoLlaves", llaves_w)
    protegida, quienes = sids(llaves_w)
    esperar(codigo == 0 and d.get("LLAVE") == "agregada" and d.get("CONFIG_ADMINS") == "si"
            and "PruebaCI" in leer(llaves_w) and protegida and quienes == {"S-1-5-32-544", "S-1-5-18"},
            f"instalar-llave en Windows no dejó la llave con sus permisos ({codigo}, {quienes}):\n{texto}")
    # Una tarea de verdad, como SYSTEM: un .exe cualquiera en el lugar del Actualizador (whoami
    # rechaza --sin-ventana y termina con error, sin informe).
    shutil.copy(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "whoami.exe"),
                os.path.join(base_w, nombre_w, "OtterActualizador", "OtterActualizador.exe"))
    codigo, d, texto = ps("lanzar", nombre_w, "-Base", base_w, "-Tarea", "OtterPruebaCI")
    esperar(codigo == 0 and d.get("LANZADO") == "si", f"lanzar no anduvo ({codigo}):\n{texto}")
    d = {}
    for _ in range(60):
        codigo, d, texto = ps("estado", nombre_w, "-Base", base_w, "-Tarea", "OtterPruebaCI")
        if d.get("TAREA") not in ("Running", "Queued") and d.get("RESULTADO") not in ("267009", "267011", ""):
            break
        time.sleep(1)
    esperar(d.get("TAREA") == "Ready" and d.get("RESULTADO") not in ("0", "", "267009", "267011")
            and d.get("FIN") == "no",
            f"la tarea como SYSTEM no corrió y terminó como se esperaba: {d}\n{texto}")
    codigo, d, texto = ps("borrar-tarea", "-Base", base_w, "-Tarea", "OtterPruebaCI")
    esperar(d.get("TAREA_BORRADA") == "si", f"borrar-tarea no la borró: {texto}")
    if not [f for f in fallos if "Windows" in f or "tarea" in f or "carpeta" in f]:
        ok("en Windows: la carpeta solo para Administradores y SYSTEM, el tar de Windows, la huella, las "
           "llaves con sus permisos y una tarea de verdad como SYSTEM")

print()
if fallos:
    print("FALLÓ:")
    for f in fallos:
        print("  -", f)
    sys.exit(1)
print("=== ACTUALIZAR POR SSH OK ===")

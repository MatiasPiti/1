"""OtterSSH: el SSH de soporte de la laptop del dueño, en un botón desde el pendrive.

El 13/12/2026 el SSH de la laptop de Leo quedó a medias: soporte_remoto.ps1 siguió sin ser
administrador (pidió la contraseña y después todo dio NO), mostró la IP de Tailscale, no reconoció
el OpenSSH del .msi, el .msi dejó el 22 abierto a todo internet, y el sftp se cortaba. Lo que se
prueba de verdad (instalar, entrar con la llave, sftp, romper y arreglar) lo hace el CI de Windows
(job exe-ssh-laptop). Acá, lo que se puede ver sin Windows:

  - scripts/ssh_soporte.ps1 es ASCII (PowerShell 5.1 lee en ANSI un .ps1 sin BOM), parsea, frena
    sin administrador ANTES de tocar nada, no pide nada por teclado (lo corre un .exe sin consola),
    no muestra IPs, limita el firewall a Tailscale en cualquier tipo de red, prueba el sftp de
    verdad y saca su llave de prueba, y para la llave usa otter_remoto.ps1 (no copia ese código).
  - la ventana: qué llave elige del pendrive (y que con varias no adivina), que tapa las IPs de lo
    que muestra, el cartel final según el resultado, y el informe en el Escritorio.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fallos = []


def esperar(nombre, condicion, mensaje):
    if not condicion:
        fallos.append(f"{nombre}: {mensaje}")
    return condicion


# --------------------------------------------------------------------------------------------- #
# El script, sin ejecutarlo
# --------------------------------------------------------------------------------------------- #
ruta = os.path.join(RAIZ, "scripts", "ssh_soporte.ps1")
crudo = open(ruta, "rb").read()
try:
    crudo.decode("ascii")
    print("OK: ssh_soporte.ps1 es ASCII")
except UnicodeDecodeError:
    fallos.append("ssh_soporte.ps1 tiene caracteres que no son ASCII: PowerShell 5.1 los rompe")
texto = crudo.decode("utf-8", errors="replace")
codigo = "\n".join(l for l in texto.splitlines() if not l.lstrip().startswith("#"))

i_admin = codigo.find("IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)")
i_primer_cambio = min(i for i in (codigo.find("Set-Service"), codigo.find("Add-WindowsCapability"),
                                  codigo.find("Set-NetFirewallRule"), codigo.find("New-LocalUser")) if i >= 0)
if esperar("admin", 0 <= i_admin < i_primer_cambio and "exit 2" in codigo[i_admin:i_primer_cambio],
           "no frena sin administrador antes de cambiar algo"):
    print("OK: sin administrador frena antes de tocar nada")

chequeos = [
    ("Read-Host" not in codigo, "pide algo por teclado: lo corre un .exe sin consola y se colgaría"),
    (not re.search(r"tailscale(\.exe)?\W+ip\b", codigo, re.I) and "'ip'" not in codigo,
     "le pide su IP a Tailscale: el informe termina en una foto"),
    ("function Tapar" in codigo and "Tapar (" in codigo, "no tapa las IPs de lo que muestra"),
    ("-Profile Any" in codigo and "$RANGO = '100.64.0.0/10'" in codigo,
     "el firewall no queda limitado a Tailscale en cualquier tipo de red"),
    ("Get-NetFirewallApplicationFilter" in codigo, "no mira las reglas por programa (sshd.exe)"),
    ("Disable-NetFirewallRule" in codigo, "no apaga las reglas que bloquean el SSH"),
    ("otter_remoto.ps1" in codigo and "'instalar-llave'" in codigo,
     "la llave no la instala otter_remoto.ps1 (el código que ya anduvo en el local)"),
    ("SetAccessControl" not in codigo and "PurgeAccessRules" not in codigo,
     "copia el código de permisos de otter_remoto.ps1: en tres meses una mitad va a estar arreglada y la otra no"),
    ("$sftp" in codigo and "'-b'" in codigo and "put prueba.txt" in codigo, "no prueba el sftp de verdad"),
    ("SacarLlaveDePrueba" in codigo and re.search(r"finally\s*\{\s*SacarLlaveDePrueba", codigo),
     "la llave de prueba no se saca en un finally"),
    ("sshd @('-t')" in codigo or "$sshd @('-t')" in codigo, "no comprueba el sshd_config con sshd -t"),
    ("Remove-ItemProperty -Path 'HKLM:\\SOFTWARE\\OpenSSH' -Name DefaultShell" in codigo
     and "New-ItemProperty -Path 'HKLM:\\SOFTWARE\\OpenSSH' -Name DefaultShell -Value $valorShell" in codigo,
     "no prueba sin el shell por defecto, o no lo devuelve si no sirvió"),
    ("internal-sftp" in codigo, "no prueba el sftp de adentro del servidor"),
    ("O=Microsoft Corporation" in codigo and "Get-AuthenticodeSignature" in codigo,
     "instala un .msi sin mirar que sea de Microsoft"),
    ("[IO.FileMode]::Truncate" in codigo, "reescribe el archivo de llaves de una forma que puede cambiarle los permisos"),
    ("RESULTADO=OK" in codigo and "RESULTADO=FALTA" in codigo, "no termina con RESULTADO="),
]
for ok, mensaje in chequeos:
    esperar("script", ok, mensaje)
for palabra in ("'Index'", '"Index"', "'Running'", "'Enabled'", "'Success'"):
    for linea in codigo.splitlines():
        if "Select-String" in linea and palabra in linea:
            fallos.append(f"script: busca {palabra} en la salida de un comando de Windows (depende del idioma)")
if not [f for f in fallos if f.startswith("script")]:
    print("OK: el script no pide nada, no muestra IPs, firewall solo Tailscale, llave por otter_remoto, "
          "prueba el sftp y deshace lo que no sirvió")

# El 31/12/2026 la prueba de verdad dio NO con el SSH andando: era la primera entrada de un usuario recién
# creado, Windows le estaba armando el perfil, y a los 20 segundos sin respuesta el ssh se cansó.
primera = re.search(r"\$probado = Probar\b([^\n]*)", codigo).group(1).strip()
cada = int(re.search(r"ServerAliveInterval=(\d+)", codigo).group(1))
if esperar("primera entrada", primera.isdigit() and int(primera) * cada >= 120,
           f"la primera entrada no tiene paciencia (Probar {primera}, cada {cada} s): le da NO a un SSH que anda"):
    print("OK: la primera entrada espera a que Windows arme el perfil del usuario")

pwsh = shutil.which("pwsh") or (os.environ.get("OTTER_PWSH") or "")
if pwsh and os.path.isfile(pwsh):
    r = subprocess.run([pwsh, "-NoProfile", "-Command",
                        "$e=$null;$t=$null;[void][System.Management.Automation.Language.Parser]::ParseFile("
                        f"'{ruta}',[ref]$t,[ref]$e); if ($e) {{ $e | % {{ \"$($_.Extent.StartLineNumber): $($_.Message)\" }}; exit 1 }}"],
                       capture_output=True, text=True, timeout=120)
    if esperar("parsea", r.returncode == 0, f"ssh_soporte.ps1 no parsea: {r.stdout} {r.stderr}"):
        print("OK: ssh_soporte.ps1 parsea en PowerShell")
    # Y con un servidor de mentira que la primera vez tarda 100 segundos (sin esperarlos: el ssh de mentira
    # saca la cuenta de cuánto aguantaría, como el de verdad, con la primera opción de cada una).
    tmp = tempfile.mkdtemp(prefix="otter_ssh_")
    try:
        with open(os.path.join(tmp, "ssh.ps1"), "w", encoding="ascii") as f:
            f.write("""$o = @{}
foreach ($a in $args) { if ("$a" -match '^(ServerAlive\\w+)=(\\d+)$' -and -not $o.ContainsKey($Matches[1])) { $o[$Matches[1]] = [int]$Matches[2] } }
$ya = Join-Path $PSScriptRoot 'perfil'
$anda = (Test-Path $ya) -or ($o['ServerAliveInterval'] * ($o['ServerAliveCountMax'] + 1) -gt 100)
New-Item $ya -ItemType File -Force | Out-Null
if (-not $anda) { exit 255 }
if ("$args" -cmatch 'OTTER_\\w+') { $Matches[0] }
exit 0
""")
        with open(os.path.join(tmp, "correr.ps1"), "w", encoding="utf-8") as f:
            f.write(f"""$t = $null; $e = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{ruta}', [ref]$t, [ref]$e)
$funciones = $ast.FindAll({{ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -in 'Correr', 'Probar' }}, $true)
foreach ($f in $funciones) {{ . ([scriptblock]::Create($f.Extent.Text)) }}
$USUARIO = 'otter_soporte'; $dirPrueba = $PSScriptRoot; $ssh = $sftp = Join-Path $PSScriptRoot 'ssh.ps1'
$r = Probar {primera}
"comando=$($r.Comando) powershell=$($r.PowerShell) sftp=$($r.Sftp)"
""")
        r = subprocess.run([pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(tmp, "correr.ps1")], capture_output=True, text=True, timeout=120)
        if esperar("primera entrada", "comando=True powershell=True sftp=True" in r.stdout,
                   f"con la primera entrada lenta da NO: {r.stdout.strip()} {r.stderr.strip()[:400]}"):
            print("OK: con la primera entrada lenta, la prueba de verdad da SI")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
else:
    print("(sin pwsh en esta máquina: el parseo lo hace el CI de Windows)")

# --------------------------------------------------------------------------------------------- #
# La ventana
# --------------------------------------------------------------------------------------------- #
from apps.ssh_laptop import main as app_ssh

pendrive = tempfile.mkdtemp(prefix="pendrive_")
esperar("llave", app_ssh.buscar_llave(pendrive) == ("", ""), "sin .pub encontró algo")
open(os.path.join(pendrive, "otra.pub"), "w").write("ssh-ed25519 AAAA x\n")
esperar("llave", app_ssh.buscar_llave(pendrive)[0].endswith("otra.pub"), "con una sola .pub no la usa")
open(os.path.join(pendrive, "segunda.pub"), "w").write("ssh-ed25519 AAAB y\n")
ruta_llave, aviso = app_ssh.buscar_llave(pendrive)
esperar("llave", ruta_llave == "" and "varias" in aviso, "con varias .pub adivinó una")
open(os.path.join(pendrive, "otter_soporte.pub"), "w").write("ssh-ed25519 AAAC z\n")
esperar("llave", app_ssh.buscar_llave(pendrive)[0].endswith("otter_soporte.pub"),
        "con otter_soporte.pub y otras no eligió otter_soporte.pub")
open(os.path.join(pendrive, "OpenSSH-Win64-v10.4.0.0.msi"), "wb").close()
esperar("msi", app_ssh.buscar_msi(pendrive).endswith(".msi"), "no encontró el .msi")
cmd = app_ssh.comando_powershell("C:/x/otter_soporte.pub", "C:/x/a.msi")
if esperar("comando", cmd[:5] == ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
           and cmd[5].endswith("ssh_soporte.ps1") and "-LlavePublica" in cmd and "-Msi" in cmd,
           f"el comando no es el esperado: {cmd}"):
    print("OK: elige otter_soporte.pub del pendrive (con varias no adivina) y le pasa la llave y el .msi")

# correr() de verdad, con un "PowerShell" de mentira que imprime una IP y el resultado.
falso = [sys.executable, "-c",
         "print('[SI] Servicio sshd: corriendo'); print('Evento: Accepted publickey from 100.101.102.103 port 5');"
         "print('NOMBRE_TAILSCALE=laptop-leo'); print('RESULTADO=OK'); raise SystemExit(0)"]
vistas = []
salida = app_ssh.correr(falso, vistas.append)
if esperar("correr", salida["resultado"] == "OK" and salida["nombre"] == "laptop-leo" and salida["codigo"] == 0
           and not any("RESULTADO" in v or "100.101" in v for v in vistas) and any("x.x.x.x" in v for v in vistas),
           f"correr no tapa o no lee el resultado: {salida} {vistas}"):
    print("OK: lo que muestra va con las IPs tapadas, y el resultado se lee sin mostrarse")

# La ventana entera con un ejecutor de mentira.
for resultado, espera in (("OK", "LISTO"), ("FALTA", "sin resolver"), ("SIN_ADMIN", "administrador")):
    def ejecutor(comando, avisar, resultado=resultado):
        for linea in ("[ARREGLADO] Firewall del SSH: 1 regla(s) limitadas a Tailscale",
                      "Evento: from 100.64.5.6"):
            avisar(app_ssh.tapar(linea))
        return {"codigo": 0 if resultado == "OK" else 1, "resultado": resultado,
                "nombre": "laptop-leo" if resultado == "OK" else "", "lineas": ["Evento: from x.x.x.x"]}
    escritorio = tempfile.mkdtemp(prefix="escritorio_")
    informe = os.path.join(escritorio, app_ssh.NOMBRE_INFORME)
    app = app_ssh.AppSSH(carpeta=pendrive, ejecutor=ejecutor, ruta_informe=informe)
    app.update()
    app.boton.invoke()
    limite = time.time() + 20
    while app.salida is None and time.time() < limite:
        app.update()
        time.sleep(0.05)
    app.update()
    grande = app.lbl_veredicto.cget("text")
    consola = app.texto.get("1.0", "end")
    guardado = open(informe, encoding="utf-8-sig").read() if os.path.isfile(informe) else ""
    if esperar(f"ventana {resultado}", espera in grande and "100.64" not in consola and "ARREGLADO" in consola
               and guardado and "100.64" not in guardado and espera in guardado
               and not app.boton.instate(["disabled"]),
               f"lo que se ve: {grande!r} / informe: {guardado[:200]!r}"):
        print(f"OK: con RESULTADO={resultado} el cartel dice '{espera}', y el informe queda sin IPs")
    if resultado == "OK" and "laptop-leo" not in grande:
        fallos.append("con todo bien no dice el nombre de la compu en Tailscale")
    app.destroy()

if fallos:
    print("\nFALLAS:")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("\nTodo OK")

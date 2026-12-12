"""El Actualizador sin ventana (--sin-ventana): lo que se corre por SSH, desde la casa de Matías.

Por SSH no hay pantalla, y el .exe está compilado sin consola: lo único que queda es el informe
que escribe y su última línea, "=== FIN: <código> (...) ===", que es lo que la laptop lee
(scripts/actualizar_por_ssh.sh). Lo que se cuida:

  - Hace lo mismo que el botón ACTUALIZAR, con el MISMO código (no una copia): la ventana y el
    modo sin ventana comparten TrabajoDeActualizacion.
  - Corre sin pantalla de verdad: se lo lanza como proceso sin DISPLAY.
  - Con la Caja abierta no toca nada y lo dice (código 2), igual que el botón.
  - Los cuatro códigos dicen la verdad: 0 todo en SI, 1 con pendientes, 2 no se tocó nada,
    3 se detuvo a la mitad.
  - Un FIN de una corrida anterior no se puede leer como el de esta.
  - El informe no lleva IPs (se trae a la laptop y se puede terminar pegando en un chat).
  - Ni un error inesperado ni una opción mal escrita lo hacen morir sin informe.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from apps.actualizador import main as act  # noqa: E402
from pos_core import instancia_unica  # noqa: E402

fallos = []


def ok(texto):
    print(f"OK: {texto}")


def esperar(condicion, texto):
    if not condicion:
        fallos.append(texto)
    return condicion


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def armar(raiz, apps_en_build=None):
    """Un build nuevo (como lo deja GitHub) y una instalación del local andando."""
    origen = os.path.join(raiz, "build")
    for app in (apps_en_build if apps_en_build is not None else act.APPS_LOCAL) + ["OtterActualizador"]:
        escribir(os.path.join(origen, app, f"{app}.exe"), "NUEVO")
    escribir(os.path.join(origen, "BUILD.txt"), "commit: 0123456789abcdef0123456789abcdef01234567\n")
    destino = os.path.join(raiz, "SistemaDual")
    for app in act.APPS_LOCAL:
        escribir(os.path.join(destino, app, f"{app}.exe"), "VIEJO")
    escribir(os.path.join(destino, "config.ini"), "[remoto]\nhabilitado = true\npuerto = 8765\ntoken = T\n")
    os.makedirs(os.path.join(destino, "database"))
    escribir(os.path.join(destino, "database", "stock.db"), "")
    return origen, destino


def fin(informe):
    """El código de la línea FIN (la que lee la laptop), o None."""
    for linea in reversed(leer(informe).splitlines()):
        if linea.startswith("=== FIN: "):
            return int(linea.split()[2])
    return None


def programas(destino):
    return {a: leer(os.path.join(destino, a, f"{a}.exe")) for a in act.APPS_LOCAL}


# La casa del usuario aislada: la revisión final deja su informe en el Escritorio.
casa = tempfile.mkdtemp(prefix="casa_")
os.makedirs(os.path.join(casa, "Desktop"))
ENV = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
ENV.update(HOME=casa, USERPROFILE=casa)
os.environ["HOME"] = casa
os.environ["USERPROFILE"] = casa


def correr_proceso(argumentos):
    r = subprocess.run([sys.executable, os.path.join(RAIZ, "apps", "actualizador", "main.py"), "--sin-ventana"]
                       + argumentos, env=ENV, capture_output=True, text=True, timeout=120)
    return r.returncode


# ---------------------------------------------------------------- #
# 1. La ventana y el modo sin ventana usan el MISMO trabajo
# ---------------------------------------------------------------- #
for nombre in ("_hacer_actualizacion", "_revision_final", "_parar_servicio", "_arrancar_servicio",
               "_respaldar_base", "_migrar_base", "_volver_a_arrancar"):
    esperar(getattr(act.Actualizador, nombre) is getattr(act.ActualizadorSinVentana, nombre),
            f"{nombre} no es el mismo en la ventana y sin ventana: van a dejar de hacer lo mismo")
    esperar(nombre not in vars(act.VentanaDelActualizador),
            f"{nombre} quedó en la ventana: el modo sin ventana no lo tendría")
if not fallos:
    ok("la ventana y el modo sin ventana comparten el trabajo (TrabajoDeActualizacion)")

# ---------------------------------------------------------------- #
# 2. Como proceso, sin pantalla: con la Caja abierta no toca nada
# ---------------------------------------------------------------- #
raiz = tempfile.mkdtemp(prefix="sinventana_")
origen, destino = armar(raiz)
informe = os.path.join(raiz, "resultado.txt")
escribir(informe, "de una corrida anterior\n=== FIN: 0 (actualizada) ===\n")
candado = open(os.path.join(destino, "database", ".candado_caja"), "a+b")
candado.seek(0)
esperar(instancia_unica._bloquear(candado), "la prueba no pudo simular la Caja abierta")   # su candado
salida = correr_proceso(["--origen", origen, "--destino", destino, "--informe", informe])
candado.close()
texto = leer(informe)
esperar(salida == act.NO_SE_TOCO_NADA, f"con la Caja abierta salió con {salida} y no con 2")
esperar(fin(informe) == act.NO_SE_TOCO_NADA, "con la Caja abierta el FIN no dice 2")
esperar("de una corrida anterior" not in texto, "quedó el informe de la corrida anterior (su FIN se leería)")
esperar("Primero cerrá la Caja" in texto and "No se tocó nada" in texto,
        "con la Caja abierta el informe no dice que hay que cerrarla ni que no se tocó nada")
esperar(set(programas(destino).values()) == {"VIEJO"}, "con la Caja abierta se tocó un programa")
esperar(not [n for n in os.listdir(os.path.join(destino, "database")) if "backup" in n],
        "con la Caja abierta se hizo la copia de la base igual (se para antes)")
if not [f for f in fallos if "Caja abierta" in f or "anterior" in f]:
    ok("sin pantalla y con la Caja abierta: no se toca nada, código 2, y el FIN viejo no queda")

# ---------------------------------------------------------------- #
# 3. Como proceso, de punta a punta: actualiza, copia la base, y la revisión
#    final (que acá, sin Windows, da NO) termina en código 1
# ---------------------------------------------------------------- #
salida = correr_proceso(["--origen", origen, "--destino", destino, "--informe", informe])
texto = leer(informe)
esperar(salida == act.TERMINO_CON_PENDIENTES, f"de punta a punta salió con {salida} y no con 1")
esperar(fin(informe) == act.TERMINO_CON_PENDIENTES, "de punta a punta el FIN no dice 1")
esperar(set(programas(destino).values()) == {"NUEVO"}, "de punta a punta no se actualizaron los programas")
esperar([n for n in os.listdir(os.path.join(destino, "database")) if "backup" in n],
        "no hizo la copia de la base antes de actualizar")
esperar("token = T" in leer(os.path.join(destino, "config.ini")), "se tocó el config.ini")
esperar("build 0123456789ab" in texto, "el informe no dice de qué build son los programas")
esperar("=== REVISIÓN FINAL ===" in texto, "sin ventana no corrió la revisión final")
if not [f for f in fallos if "punta" in f or "config" in f or "build" in f or "revisión" in f]:
    ok("de punta a punta como proceso: programas nuevos, copia de la base, revisión final, código 1")


# ---------------------------------------------------------------- #
# 4. Los otros códigos, en el mismo proceso, con los servicios de mentira
# ---------------------------------------------------------------- #
class Parches:
    def __init__(self):
        self.puestos = []

    def poner(self, dueno, nombre, valor):
        self.puestos.append((dueno, nombre, getattr(dueno, nombre)))
        setattr(dueno, nombre, valor)

    def sacar(self):
        for dueno, nombre, valor in reversed(self.puestos):
            setattr(dueno, nombre, valor)


def correr(argumentos):
    """correr_sin_ventana en este proceso, sin el eco en pantalla (va también al informe)."""
    with contextlib.redirect_stdout(io.StringIO()):
        return act.correr_sin_ventana(argumentos)


def sin_servicios(p, filas=None):
    cls = act.TrabajoDeActualizacion
    p.poner(cls, "_parar_servicio", lambda self, destino: True)
    p.poner(cls, "_arrancar_servicio", lambda self, destino: None)
    p.poner(cls, "_migrar_base", lambda self, destino: None)
    p.poner(cls, "_volver_a_arrancar", lambda self, celular, stock: [])

    def revision(self, destino):
        self._log("   [SI] revisión de mentira — en 100.101.102.103")
        self.filas_revision = filas if filas is not None else [("todo", True, "")]
    p.poner(cls, "_revision_final", revision)


# 4.1 todo en SI -> 0, y sin IPs en el informe
raiz = tempfile.mkdtemp(prefix="sinventana_")
origen, destino = armar(raiz)
informe = os.path.join(raiz, "resultado.txt")
p = Parches()
try:
    sin_servicios(p)
    codigo = correr(["--sin-ventana", "--origen", origen, "--destino", destino, "--informe", informe])
finally:
    p.sacar()
texto = leer(informe)
esperar(codigo == act.TERMINO_BIEN and fin(informe) == act.TERMINO_BIEN, f"con todo en SI devolvió {codigo}")
esperar("100.101.102.103" not in texto and "x.x.x.x" in texto, "el informe lleva una IP")
if not [f for f in fallos if "todo en SI" in f or "IP" in f]:
    ok("con la revisión toda en SI: código 0, y el informe sin IPs")

# 4.2 la revisión con un NO -> 1
raiz = tempfile.mkdtemp(prefix="sinventana_")
origen, destino = armar(raiz)
informe = os.path.join(raiz, "resultado.txt")
p = Parches()
try:
    sin_servicios(p, filas=[("uno", True, ""), ("otro", False, "falta")])
    codigo = correr(["--sin-ventana", "--origen", origen, "--destino", destino, "--informe", informe])
finally:
    p.sacar()
esperar(codigo == act.TERMINO_CON_PENDIENTES, f"con un NO en la revisión devolvió {codigo} y no 1")

# 4.3 un programa que falta en el build -> 2, sin tocar nada
raiz = tempfile.mkdtemp(prefix="sinventana_")
origen, destino = armar(raiz, apps_en_build=["MaestroCaja", "MaestroDueno"])
informe = os.path.join(raiz, "resultado.txt")
p = Parches()
try:
    sin_servicios(p)
    codigo = correr(["--sin-ventana", "--origen", origen, "--destino", destino, "--informe", informe])
finally:
    p.sacar()
esperar(codigo == act.NO_SE_TOCO_NADA, f"con StockService faltando en el build devolvió {codigo} y no 2")
esperar(set(programas(destino).values()) == {"VIEJO"}, "con un programa faltando en el build se tocó algo")
esperar("StockService" in leer(informe), "el informe no dice qué programa falta")

# 4.4 la copia de un programa falla a la mitad -> 3
raiz = tempfile.mkdtemp(prefix="sinventana_")
origen, destino = armar(raiz)
informe = os.path.join(raiz, "resultado.txt")
real = act.reemplazar_programa


def reemplazar_que_falla(origen_app, destino_app, log):
    if os.path.basename(destino_app) == "MaestroDueno":
        raise PermissionError(13, "lo está usando otro proceso")
    return real(origen_app, destino_app, log)


p = Parches()
try:
    sin_servicios(p)
    p.poner(act, "reemplazar_programa", reemplazar_que_falla)
    codigo = correr(["--sin-ventana", "--origen", origen, "--destino", destino, "--informe", informe])
finally:
    p.sacar()
esperar(codigo == act.SE_DETUVO and fin(informe) == act.SE_DETUVO, f"con la copia cortada devolvió {codigo} y no 3")
esperar("SE DETUVO" in leer(informe), "con la copia cortada el informe no dice que se detuvo")

# 4.5 la instalación no está -> 2
informe = os.path.join(raiz, "resultado2.txt")
codigo = correr(["--sin-ventana", "--origen", origen, "--destino", os.path.join(raiz, "no-existe"),
                                 "--informe", informe])
esperar(codigo == act.NO_SE_TOCO_NADA and fin(informe) == act.NO_SE_TOCO_NADA,
        f"sin la instalación devolvió {codigo} y no 2")
if not [f for f in fallos if "devolvió" in f or "falta" in f or "cortada" in f]:
    ok("los códigos dicen la verdad: 1 con un NO, 2 si falta un programa o la instalación, 3 si se cortó")

# 4.6 un error inesperado o una opción mal escrita: nunca lanza
informe = os.path.join(raiz, "resultado3.txt")
p = Parches()
try:
    p.poner(act, "buscar_origen", lambda: (_ for _ in ()).throw(RuntimeError("se rompió todo")))
    codigo = correr(["--sin-ventana", "--informe", informe])
finally:
    p.sacar()
esperar(codigo == act.SE_DETUVO, f"con un error inesperado devolvió {codigo}")
try:
    codigo = correr(["--sin-ventana", "--informe"])
    esperar(codigo == act.SE_DETUVO, f"con --informe sin archivo devolvió {codigo}")
except BaseException as e:      # noqa: BLE001
    fallos.append(f"con --informe sin archivo lanzó {type(e).__name__}: moriría sin dejar nada")
if not [f for f in fallos if "inesperado" in f or "--informe" in f]:
    ok("un error inesperado o una opción mal escrita no lo hacen morir: código 3")

print()
if fallos:
    print("FALLÓ:")
    for f in fallos:
        print("  -", f)
    sys.exit(1)
print("Todo bien.")

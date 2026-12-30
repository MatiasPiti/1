"""Cargar la clave de la IA y la de la voz de Microsoft en la PC del local.

Son claves que cuestan plata: van por la consola de la PC (o por SSH, con la clave
llegando por la entrada), nunca por el chat, el celular ni como argumento, que queda
en el historial. Lo que se cuida:

- la clave se PRUEBA al cargarla: si no la aceptan no se guarda, y queda la de antes;
- si no hay internet se guarda igual, y lo dice;
- no aparece nunca en la pantalla ni en el registro;
- un voz.json dañado no se pisa (adentro puede haber una clave que anda);
- en una carpeta que no es la del local no se crea nada.

Contra servidores de mentira (_ia_de_mentira.py): no sale nada a internet.
"""
import contextlib
import getpass
import io
import os
import shutil
import subprocess
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
sys.path.insert(0, RAIZ)
from _ia_de_mentira import CLAVE, CLAVE_MICROSOFT, IaDeMentira, VozDeMentira, ficha  # noqa: E402

from pos_core import db, paths, voz_ia, voz_microsoft  # noqa: E402
from services import api_celular, api_celular_servicio  # noqa: E402

if len(sys.argv) >= 2 and sys.argv[1] == "--cli":
    # Un verbo como lo corre Windows, en otro proceso, contra la IA de mentira.
    voz_ia.URL_BASE = os.environ["OTTER_PRUEBA_IA"]
    sys.exit(api_celular_servicio.main(sys.argv[2:]))

fallos = []


def verificar(condicion, texto_ok, texto_falla):
    print("OK:" if condicion else "FALLA:", texto_ok if condicion else texto_falla)
    if not condicion:
        fallos.append(texto_falla)


class _Teclado(io.StringIO):
    def isatty(self):
        return True


dicho = []          # todo lo que se mostró: ahí no puede haber una clave


def correr(*args, base=None, entrada="", tipea=None) -> tuple:
    """(código, lo que se vio). `entrada`: lo que llega por SSH. `tipea`: lo que
    se pega en la consola, una vez por pregunta."""
    salida, pegar = io.StringIO(), list(tipea or ())
    antes = sys.stdin, getpass.getpass
    sys.stdin = io.StringIO(entrada) if tipea is None else _Teclado()
    getpass.getpass = lambda pregunta="": (print(pregunta), pegar.pop(0) if pegar else (_ for _ in ()).throw(EOFError))[1]
    try:
        with contextlib.redirect_stdout(salida):
            codigo = api_celular_servicio.main([*args, "--base", base or TMP])
    finally:
        sys.stdin, getpass.getpass = antes
        api_celular.cerrar_logs()
    dicho.append(salida.getvalue())
    return codigo, salida.getvalue()


def crudo() -> str:
    try:
        with open(voz_ia.ruta_config(), encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


RAIZ_TMP = tempfile.mkdtemp(prefix="voz_consola_")
TMP = os.path.join(RAIZ_TMP, "local")
paths.set_base_override(TMP)
os.makedirs(TMP)
db.usar_solo_base_existente(None)
db.preparar_base()
db.cerrar_conexion()
OTRA = "sk-ant-" + "LA-SEGUNDA-" * 3

# --------------------------------------------------------------------- #
print("== La clave de la IA ==")
# --------------------------------------------------------------------- #

codigo, vio = correr("definir-clave-ia", CLAVE)
verificar(codigo == 2 and "queda en el historial" in vio and crudo() == "", "como argumento no se acepta", f"{codigo} {vio}")
with IaDeMentira() as ia:
    ia.contestar = lambda p: ficha(datos=["precio"], productos=[1])
    codigo, vio = correr("definir-clave-ia", tipea=["cualquier cosa", CLAVE])
    verificar(codigo == 0 and "no parece una clave" in vio and "Listo" in vio and voz_ia.leer_config()["clave_ia"] == CLAVE
              and len(ia.pedidos) == 1, "pegada en la consola: la prueba contra la IA y la guarda", f"{codigo} {vio}")
    verificar("botón derecho" in vio, "dice como se pega (en la consola de Windows, Ctrl+V no anda)", vio)
    verificar(voz_ia.consultas_de_hoy() == 1, "la prueba cuenta como una consulta", str(voz_ia.consultas_de_hoy()))
    ia.contestar = lambda p: (401, "authentication_error")
    codigo, vio = correr("definir-clave-ia", entrada=OTRA + "\n")
    verificar(codigo == 1 and "no acepta" in vio and voz_ia.leer_config()["clave_ia"] == CLAVE,
              "una que la IA no acepta no se guarda, y queda la de antes", f"{codigo} {vio}")
    codigo, vio = correr("definir-clave-ia", tipea=[OTRA, OTRA, OTRA])
    verificar(codigo == 1 and vio.count("no acepta") == 3 and "No se guardó ninguna clave" in vio,
              "en la consola se puede volver a intentar", f"{codigo} {vio}")
    ia.contestar = lambda p: (402, "billing_error")
    codigo, vio = correr("elegir-ia", "haiku")
    verificar(codigo == 1 and "saldo" in vio and voz_ia.leer_config()["modelo"] == "haiku",
              "elegir la IA la prueba, y avisa si no hay saldo", f"{codigo} {vio}")
    ia.contestar = lambda p: ficha(datos=["precio"], productos=[1])
    codigo, vio = correr("elegir-ia", "Sonnet")
    verificar(codigo == 0 and ia.ultimo.modelo == voz_ia.MODELOS["sonnet"] and voz_ia.leer_config()["clave_ia"] == CLAVE,
              "cambiar de IA no toca la clave", f"{codigo} {vio} {ia.ultimo.modelo}")
    # Por SSH, como de verdad: otro proceso y la clave por la entrada.
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "--cli", "definir-clave-ia", "--base", TMP],
                       input=OTRA + "\r\n", capture_output=True, text=True, timeout=120, cwd=RAIZ,
                       env=dict(os.environ, OTTER_PRUEBA_IA=ia.url))
    dicho.append(r.stdout + r.stderr)
    verificar(r.returncode == 0 and voz_ia.leer_config()["clave_ia"] == OTRA, "por SSH, con la clave por la entrada",
              f"{r.returncode} {r.stdout} {r.stderr[-800:]}")
codigo, vio = correr("definir-clave-ia", entrada=CLAVE)
verificar(codigo == 1 and "quedó guardada, pero" in vio and voz_ia.leer_config()["clave_ia"] == CLAVE,
          "sin internet la guarda igual y lo dice", f"{codigo} {vio}")
for args in ((), ("gpt",), ("opus", "haiku")):
    codigo, vio = correr("elegir-ia", *args)
    verificar(codigo == 2 and "haiku|sonnet|opus" in vio and voz_ia.leer_config()["modelo"] == "sonnet",
              f"elegir-ia {' '.join(args)}: dice cuales hay", f"{codigo} {vio}")
codigo, vio = correr("definir-clave-ia", tipea=[])
verificar(codigo == 1 and "Cancelado" in vio and voz_ia.leer_config()["clave_ia"] == CLAVE, "cancelar no toca nada", f"{codigo} {vio}")

# --------------------------------------------------------------------- #
print("\n== La voz de Microsoft ==")
# --------------------------------------------------------------------- #

with VozDeMentira() as voz:
    codigo, vio = correr("definir-voz-microsoft", entrada=CLAVE_MICROSOFT)
    verificar(codigo == 2 and "--region" in vio and not voz_microsoft.disponible(), "por SSH hay que decir la region", f"{codigo} {vio}")
    codigo, vio = correr("definir-voz-microsoft", "--region", "http://mala", entrada=CLAVE_MICROSOFT)
    verificar(codigo == 2 and not voz.pedidos, "una region que no es una palabra no se usa para armar la direccion", f"{codigo} {vio}")
    codigo, vio = correr("definir-voz-microsoft", "--region", "brazilsouth", CLAVE_MICROSOFT)
    verificar(codigo == 2 and not voz_microsoft.disponible(), "la clave como argumento tampoco se acepta", f"{codigo} {vio}")
    voz.estado = 401
    codigo, vio = correr("definir-voz-microsoft", "--region", "brazilsouth", entrada=CLAVE_MICROSOFT)
    verificar(codigo == 1 and "no acepta" in vio and not voz_microsoft.disponible(), "una clave rechazada no se guarda", f"{codigo} {vio}")
    voz.estado = 200
    codigo, vio = correr("definir-voz-microsoft", "--region=Brazil South", entrada=CLAVE_MICROSOFT)
    c = voz_ia.leer_config()
    verificar(codigo == 0 and "Elena o Tomás" in vio and c["region_microsoft"] == "brazilsouth" and c["clave_ia"] == CLAVE,
              "la prueba, la guarda y no toca la de la IA", f"{codigo} {vio}")
codigo, vio = correr("diagnostico")
verificar("[SI] La voz usa la IA" in vio and "sonnet" in vio and "[SI] La voz argentina de Microsoft" in vio,
          "el diagnostico dice que estan cargadas y cuanto se usa", vio[:900])
codigo, vio = correr("quitar-voz-microsoft")
verificar(codigo == 0 and not voz_microsoft.disponible() and voz_ia.leer_config()["clave_ia"] == CLAVE, "quitarla", f"{codigo} {vio}")

# --------------------------------------------------------------------- #
print("\n== Lo que no se rompe ==")
# --------------------------------------------------------------------- #

with open(voz_ia.ruta_config(), "w", encoding="utf-8") as f:
    f.write('{"clave_ia": "' + CLAVE[:12])
antes = crudo()
for args in (("quitar-clave-ia",), ("elegir-ia", "opus")):
    codigo, vio = correr(*args)
    verificar(codigo == 1 and "dañado" in vio and crudo() == antes, f"{args[0]} con voz.json roto: lo dice y no lo pisa",
              f"{codigo} {vio}")
os.remove(voz_ia.ruta_config())
codigo, vio = correr("quitar-clave-ia")
verificar(codigo == 0 and voz_ia.leer_config()["clave_ia"] == "", "quitar la clave", f"{codigo} {vio}")
codigo, vio = correr("diagnostico")
verificar("[--] La voz usa la IA" in vio and "definir-clave-ia" in vio, "sin clave el diagnostico no lo da como una falla", vio[:900])
VACIA = os.path.join(RAIZ_TMP, "otra")
os.makedirs(VACIA)
codigo, vio = correr("definir-clave-ia", base=VACIA, entrada=CLAVE)
verificar(codigo == 2 and "No encontré la base" in vio and os.listdir(VACIA) == [], "en otra carpeta no crea nada",
          f"{codigo} {vio} {os.listdir(VACIA)}")
paths.set_base_override(TMP)
with open(os.path.join(TMP, "logs", "api_celular_cli.log"), encoding="utf-8") as f:
    registro = f.read()
verificar("Clave de la IA cargada" in registro and "Voz de Microsoft cargada" in registro, "queda anotado en el registro", registro)
con_clave = [t[:200] for t in [*dicho, registro] if CLAVE in t or OTRA in t or CLAVE_MICROSOFT in t]
verificar(not con_clave, f"ninguna clave aparecio en lo que se mostro ({len(dicho)} corridas) ni en el registro", str(con_clave))

db.cerrar_conexion()
db.usar_solo_base_existente(None)
shutil.rmtree(RAIZ_TMP, ignore_errors=True)
print()
print("TODO OK" if not fallos else f"{len(fallos)} FALLAS")
raise SystemExit(1 if fallos else 0)

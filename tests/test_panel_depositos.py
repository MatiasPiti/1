"""Leo ve los depósitos en el Panel y en el Dueño Remoto (sin poder tocarlos).

Lo que carga el empleado desde su celular tiene que "repercutir en todo el
sistema": Leo lo ve en la pestaña Depósitos del Panel, que es la misma del
Dueño Remoto en su laptop. Acá se arma una base con depósitos de verdad y se
abre el Panel de verdad, mirando lo que muestra cada grilla:

- en la PC del local (LocalBackend),
- en la laptop, contra la API remota levantada de verdad (RemoteBackend),
- contra un local VIEJO (sin las funciones del depósito en su lista de
  permitidas): la pestaña lo dice adentro, sin cartel ni traceback, y el
  resto del Panel abre igual,
- y que el Panel del pendrive de emergencia NO tenga la pestaña (su base no
  tiene esos datos), y que la API remota no deje escribir en los depósitos.
"""
import os
import socket
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="panel_depositos_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)
from pos_core import db  # noqa: E402
db.preparar_base()

from tkinter import messagebox  # noqa: E402
for nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, nombre, lambda *a, **k: None)
messagebox.askyesno = lambda *a, **k: True

from pos_core import depositos, products  # noqa: E402
from pos_core.dueno_backend import RemoteBackend  # noqa: E402
from services import remote_api  # noqa: E402
from apps.master_dueno.main import AppDueno  # noqa: E402

fallos = []
QUIEN = "depósito (celular)"


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)


def filas(tree):
    return [tuple(str(v) for v in tree.item(i, "values")) for i in tree.get_children()]


products.crear_producto(codigo="779100", nombre="YERBA PLAYADITO 1KG", precio_venta=3800, stock_inicial=4, usuario="t")
products.crear_producto(codigo="779200", nombre="COCA COLA 1,5L.", precio_venta=2500, stock_inicial=0, usuario="t")
norte = depositos.crear_deposito("Galpón Norte", usuario=QUIEN)["id"]
sur = depositos.crear_deposito("Depósito Sur", usuario=QUIEN)["id"]
depositos.mover(norte, "779100", accion="sumar", cantidad=24, usuario=QUIEN)
depositos.mover(norte, "779200", accion="sumar", cantidad=36, usuario=QUIEN)
depositos.traspasar(norte, "779200", 12, destino=depositos.LOCAL, usuario=QUIEN)
depositos.mover(sur, "779100", accion="sumar", cantidad=6, usuario=QUIEN)


def mirar(app, donde):
    nombres = [app.nb.tab(i, "text") for i in app.nb.tabs()]
    verificar("Depósitos" in nombres, f"{donde}: el Panel tiene la pestaña Depósitos", f"{donde}: pestañas {nombres}")
    app.nb.select(app.tab_depositos)
    app.update()
    deps = filas(app.tree_depositos)
    verificar(sorted(deps) == [("Depósito Sur", "1", "6"), ("Galpón Norte", "2", "48")],
              f"{donde}: se ven los depósitos con cuántos productos y unidades tienen", f"{donde}: depósitos {deps}")
    for iid in app.tree_depositos.get_children():
        if app.tree_depositos.item(iid, "values")[0] == "Galpón Norte":
            app.tree_depositos.selection_set(iid)
    app.update()
    prods = filas(app.tree_deposito_productos)
    verificar(sorted(prods) == [("779100", "YERBA PLAYADITO 1KG", "24", "4"), ("779200", "COCA COLA 1,5L.", "24", "12")],
              f"{donde}: al elegir un depósito se ve qué tiene, y al lado lo que hay en el local",
              f"{donde}: productos {prods}")
    movs = filas(app.tree_deposito_movs)
    verificar(any("Pasaron 12 al local" in m[4] for m in movs) and any(m[6] == QUIEN for m in movs),
              f"{donde}: se ve lo último que hizo el empleado (y que lo hizo él)", f"{donde}: movimientos {movs[:3]}")


# --------------------------------------------------------------------- #
# En la PC del local
# --------------------------------------------------------------------- #
app = AppDueno()
app.update()
mirar(app, "Panel del local")
app.destroy()

# --------------------------------------------------------------------- #
# En la laptop de Leo, contra la API remota de verdad
# --------------------------------------------------------------------- #
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
servidor = remote_api.iniciar_servidor(puerto=puerto, token="token-de-prueba")
try:
    backend = RemoteBackend(f"http://127.0.0.1:{puerto}", "token-de-prueba")
    remoto = AppDueno(backend=backend)
    remoto.update()
    mirar(remoto, "Dueño Remoto")
    remoto.destroy()

    # La API remota NO deja escribir en los depósitos: eso es del empleado.
    escrituras = [f for f in remote_api._construir_allowlist() if f.startswith("depositos.")]
    verificar(sorted(escrituras) == ["depositos.listar_depositos", "depositos.movimientos",
                                     "depositos.productos_del_deposito"],
              "la API remota solo deja MIRAR los depósitos (crear, sumar o pasar no están permitidos)",
              f"funciones de depósito en la API remota: {escrituras}")
    try:
        backend.llamar("depositos", "mover", args=(norte, "779100"), kwargs={"accion": "sumar", "cantidad": 1,
                                                                             "usuario": "x"})
        escribio = True
    except Exception as e:
        escribio = "no permitida" not in str(e)
    verificar(not escribio, "y si alguien lo intenta igual, contesta 'función no permitida'", "la API remota dejó sumar")
finally:
    servidor.shutdown()

# --------------------------------------------------------------------- #
# Contra un local VIEJO (sin las funciones del depósito)
# --------------------------------------------------------------------- #
viejo_allowlist = remote_api._construir_allowlist


def _sin_depositos():
    return {k: v for k, v in viejo_allowlist().items() if not k.startswith("depositos.")}


remote_api._construir_allowlist = _sin_depositos
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
servidor = remote_api.iniciar_servidor(puerto=puerto, token="token-de-prueba")
try:
    remoto = AppDueno(backend=RemoteBackend(f"http://127.0.0.1:{puerto}", "token-de-prueba"))
    remoto.update()
    nombres = [remoto.nb.tab(i, "text") for i in remoto.nb.tabs()]
    remoto.nb.select(remoto.tab_depositos)
    remoto.update()
    aviso = remoto.lbl_depositos_aviso.cget("text")
    verificar("Stock" in nombres and "Actualizador" in aviso and not filas(remoto.tree_depositos),
              "con un local viejo, la pestaña dice que hay que actualizar la PC del local y el Panel abre igual",
              f"local viejo: pestañas {nombres}, aviso «{aviso}»")
    remoto.destroy()
finally:
    servidor.shutdown()
    remote_api._construir_allowlist = viejo_allowlist

# --------------------------------------------------------------------- #
# El pendrive de emergencia no tiene la pestaña
# --------------------------------------------------------------------- #
from apps.usb_dueno.main import AppUsbDueno  # noqa: E402
usb = AppUsbDueno()
usb.update()
nombres = [usb.nb.tab(i, "text") for i in usb.nb.tabs()]
verificar("Depósitos" not in nombres and "Stock" in nombres,
          "el Panel del pendrive de emergencia no tiene la pestaña Depósitos (su base no tiene esos datos)",
          f"pestañas del USB: {nombres}")
usb.destroy()
db.cerrar_conexion()

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

"""Leo ve los vencimientos en el Panel y en el Dueño Remoto (y en ningún otro lado).

Lo pidió Matías: al empleado le salta el aviso en la app del depósito; a Leo
le aparece SOLO en la pestaña Vencimientos del Panel (sin Telegram). Acá se
arma una base con fechas de verdad y se abre el Panel de verdad, mirando lo
que muestra la pestaña y apretando sus botones:

- en la PC del local (LocalBackend) y en la laptop de Leo contra la API
  remota levantada de verdad (RemoteBackend): el resumen, la lista con lo
  vencido y lo por vencer, anotar una fecha desde el formulario (en el local
  o en un depósito), darla por resuelta y cambiar los días de anticipación;
- contra un local VIEJO (sin las funciones de vencimientos en su lista de
  permitidas): la pestaña lo dice adentro y el resto del Panel abre igual;
- que el Panel del pendrive de emergencia NO tenga la pestaña;
- que ningún vencimiento mande nada por Telegram.
"""
import os
import socket
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="panel_vencimientos_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)
from pos_core import db  # noqa: E402
db.preparar_base()

from tkinter import messagebox  # noqa: E402
mensajes = []
for nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, nombre, lambda titulo, texto="", *a, _n=nombre, **k: mensajes.append((_n, titulo, texto)))
messagebox.askyesno = lambda *a, **k: True

from pos_core import depositos, products, telegram_bot, vencimientos  # noqa: E402
from pos_core.dueno_backend import RemoteBackend  # noqa: E402
from services import remote_api  # noqa: E402
from apps.master_dueno.main import AppDueno  # noqa: E402

fallos = []
QUIEN = "depósito (celular)"
HOY = date.today()

# Si algo de esto intentara mandar un Telegram, que quede anotado.
telegram_enviados = []
telegram_bot.enviar_mensaje = lambda *a, **k: telegram_enviados.append(a) or True


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)


def filas(tree):
    return [tuple(str(v) for v in tree.item(i, "values")) for i in tree.get_children()]


def dia(n):
    return (HOY + timedelta(days=n)).isoformat()


products.crear_producto(codigo="L1", nombre="LECHE ENTERA 1L", precio_venta=1500, stock_inicial=10, usuario="t")
products.crear_producto(codigo="Y1", nombre="YOGUR FRUTILLA", precio_venta=900, stock_inicial=5, usuario="t")
products.crear_producto(codigo="F1", nombre="FIDEOS TALLARIN", precio_venta=1200, stock_inicial=0, usuario="t")
products.crear_producto(codigo="A1", nombre="ATUN AL NATURAL", precio_venta=2500, stock_inicial=3, usuario="t")
norte = depositos.crear_deposito("Galpón Norte", usuario=QUIEN)["id"]
vencimientos.anotar("L1", dia(5), cantidad=24, deposito_id=norte, usuario=QUIEN, operacion="op-venc-0001")
vencimientos.anotar("Y1", dia(-2), usuario=QUIEN, operacion="op-venc-0002")
vencimientos.anotar("F1", dia(40), cantidad=6, usuario=QUIEN, operacion="op-venc-0003")


def nombre_pestana(app):
    return app.nb.tab(app.tab_vencimientos, "text")


def mirar(app, donde, codigo_nuevo):
    nombres = [app.nb.tab(i, "text") for i in app.nb.tabs()]
    verificar(any(n.startswith("Vencimientos") for n in nombres), f"{donde}: el Panel tiene la pestaña Vencimientos",
              f"{donde}: pestañas {nombres}")
    app.nb.select(app.tab_vencimientos)
    app.update()
    resumen = app.lbl_venc_resumen.cget("text")
    verificar(resumen == "1 vencido · 1 por vencer en los próximos 14 días" and nombre_pestana(app) == "Vencimientos (2)",
              f"{donde}: arriba dice cuántos hay vencidos y por vencer, y la pestaña lleva el número",
              f"{donde}: resumen «{resumen}», pestaña «{nombre_pestana(app)}»")
    lista = filas(app.tree_vencimientos)
    verificar([f[3] for f in lista] == ["Y1", "L1"] and lista[0][1] == "Venció hace 2 días"
              and lista[1][1] == "Faltan 5 días" and lista[1][5] == "Galpón Norte" and lista[0][5] == "En el local"
              and lista[1][4] == "24" and lista[1][6] == QUIEN,
              f"{donde}: la lista muestra lo vencido y lo por vencer, cuánto falta, dónde está y quién lo anotó",
              f"{donde}: lista {lista}")
    colores = [app.tree_vencimientos.item(i, "tags") for i in app.tree_vencimientos.get_children()]
    verificar([tuple(c) for c in colores] == [("vencido",), ("por_vencer",)],
              f"{donde}: lo vencido en rojo y lo por vencer en amarillo", f"{donde}: tags {colores}")
    app.venc_filtro.set("pendientes")
    app._refrescar_vencimientos()
    verificar([f[3] for f in filas(app.tree_vencimientos)] == ["Y1", "L1", "F1"],
              f"{donde}: «Todos los anotados» trae también lo de dentro de 40 días", f"{donde}: pendientes")

    # Anotar desde el formulario, en un depósito y sin año en la fecha.
    app.venc_filtro.set("avisar")
    app.venc_codigo.insert(0, codigo_nuevo)
    fecha = HOY + timedelta(days=3)
    app.venc_fecha.insert(0, fecha.strftime("%d/%m"))
    app.venc_cantidad.insert(0, "8")
    app.venc_lugar.set("Galpón Norte")
    mensajes.clear()
    app._anotar_vencimiento()
    app.update()
    lista = filas(app.tree_vencimientos)
    nueva = [f for f in lista if f[3] == codigo_nuevo]
    verificar(nueva and nueva[0][1] == "Faltan 3 días" and nueva[0][4] == "8" and nueva[0][5] == "Galpón Norte"
              and mensajes and mensajes[-1][0] == "showinfo" and app.venc_codigo.get() == "",
              f"{donde}: Leo anota una fecha desde el formulario (día/mes) y aparece al instante",
              f"{donde}: anotar {nueva} {mensajes}")
    for fecha_mala, cantidad_mala in (("31/02/2027", ""), ("mañana", ""), (fecha.strftime("%d/%m/%Y"), "dos")):
        app.venc_codigo.insert(0, "A1")
        app.venc_fecha.insert(0, fecha_mala)
        app.venc_cantidad.insert(0, cantidad_mala)
        mensajes.clear()
        app._anotar_vencimiento()
        verificar(mensajes and mensajes[-1][0] == "showerror" and len(filas(app.tree_vencimientos)) == len(lista),
                  f"{donde}: con «{fecha_mala}» / cantidad «{cantidad_mala}» avisa qué revisar y no anota nada",
                  f"{donde}: {fecha_mala!r} {cantidad_mala!r}: {mensajes}")
        for campo in (app.venc_codigo, app.venc_fecha, app.venc_cantidad):
            campo.delete(0, "end")
    app.venc_codigo.insert(0, "NO-EXISTE")
    app.venc_fecha.insert(0, fecha.strftime("%d/%m/%Y"))
    mensajes.clear()
    app._anotar_vencimiento()
    verificar(mensajes and "No hay ningún producto con el código NO-EXISTE" in mensajes[-1][2],
              f"{donde}: un código que no existe se dice en castellano", f"{donde}: {mensajes}")
    for campo in (app.venc_codigo, app.venc_fecha, app.venc_cantidad):
        campo.delete(0, "end")

    # Dar por resuelto el vencido.
    for iid in app.tree_vencimientos.get_children():
        if app.tree_vencimientos.item(iid, "values")[3] == "Y1":
            app.tree_vencimientos.selection_set(iid)
    app._resolver_vencimiento()
    app.update()
    verificar("Y1" not in [f[3] for f in filas(app.tree_vencimientos)] and app.lbl_venc_resumen.cget("text").startswith("2 por vencer"),
              f"{donde}: dar por resuelto lo saca de la lista", f"{donde}: después de resolver {filas(app.tree_vencimientos)}")
    app.venc_filtro.set("resueltos")
    app._refrescar_vencimientos()
    resueltos = filas(app.tree_vencimientos)
    verificar(resueltos and resueltos[0][3] == "Y1" and "Resuelto desde el Panel" in resueltos[0][7],
              f"{donde}: y queda en «Resueltos» con quién y por qué", f"{donde}: resueltos {resueltos}")
    app.venc_filtro.set("avisar")

    # Los días de anticipación.
    app.venc_dias.set("60")
    app._guardar_dias_vencimiento()
    app.update()
    verificar(vencimientos.dias_aviso() == 60 and "F1" in [f[3] for f in filas(app.tree_vencimientos)]
              and "próximos 60 días" in app.lbl_venc_resumen.cget("text"),
              f"{donde}: con 60 días de anticipación, lo de dentro de 40 entra en la lista",
              f"{donde}: 60 días: {app.lbl_venc_resumen.cget('text')} {filas(app.tree_vencimientos)}")
    app.venc_dias.set("0")
    mensajes.clear()
    app._guardar_dias_vencimiento()
    verificar(mensajes and mensajes[-1][0] == "showerror" and vencimientos.dias_aviso() == 60,
              f"{donde}: 0 días no se guarda (avisa)", f"{donde}: 0 días {mensajes}")
    app.venc_dias.set("14")
    app._guardar_dias_vencimiento()


# --------------------------------------------------------------------- #
# En la PC del local
# --------------------------------------------------------------------- #
app = AppDueno()
app.update()
mirar(app, "Panel del local", "A1")
app.destroy()

# Para la vuelta remota: lo mismo de entrada (Y1 sin resolver, F1 a 40 días).
vencimientos.anotar("Y1", dia(-2), usuario=QUIEN, operacion="op-venc-0004")
db.get_connection().execute("UPDATE Vencimientos SET resuelto = 1 WHERE producto_codigo = 'A1'")
products.crear_producto(codigo="A2", nombre="ARVEJAS", precio_venta=800, stock_inicial=3, usuario="t")
db.cerrar_conexion()

# --------------------------------------------------------------------- #
# En la laptop de Leo, contra la API remota de verdad
# --------------------------------------------------------------------- #
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
servidor = remote_api.iniciar_servidor(puerto=puerto, token="token-de-prueba")
try:
    remoto = AppDueno(backend=RemoteBackend(f"http://127.0.0.1:{puerto}", "token-de-prueba"))
    remoto.update()
    mirar(remoto, "Dueño Remoto", "A2")
    remoto.destroy()
finally:
    servidor.shutdown()

verificar(not telegram_enviados, "ningún vencimiento mandó nada por Telegram (a Leo solo le aparece en la pestaña)",
          f"telegram: {telegram_enviados}")

# --------------------------------------------------------------------- #
# Contra un local VIEJO (sin las funciones de vencimientos)
# --------------------------------------------------------------------- #
viejo_allowlist = remote_api._construir_allowlist
remote_api._construir_allowlist = lambda: {k: v for k, v in viejo_allowlist().items()
                                           if not k.startswith("vencimientos.")}
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
servidor = remote_api.iniciar_servidor(puerto=puerto, token="token-de-prueba")
try:
    remoto = AppDueno(backend=RemoteBackend(f"http://127.0.0.1:{puerto}", "token-de-prueba"))
    remoto.update()
    nombres = [remoto.nb.tab(i, "text") for i in remoto.nb.tabs()]
    remoto.nb.select(remoto.tab_vencimientos)
    remoto.update()
    aviso = remoto.lbl_venc_resumen.cget("text")
    verificar("Stock" in nombres and "Actualizador" in aviso and not filas(remoto.tree_vencimientos),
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
verificar(not any(n.startswith("Vencimientos") for n in nombres) and "Stock" in nombres,
          "el Panel del pendrive de emergencia no tiene la pestaña Vencimientos", f"pestañas del USB: {nombres}")
usb.destroy()
db.cerrar_conexion()

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

"""Varias ventas abiertas a la vez en la Caja, en pestañas (pedido de Matías, 1/12/2026).

El caso del mostrador: un cliente va a buscar algo que se olvidó y el de atrás
quiere pagar una sola cosa. Con F6 (o "+ Nueva venta") se abre otra venta en
una pestaña, F7 (o un clic en la pestaña) pasa de una a otra, y cada una
guarda su carrito, su línea elegida y su medio de pago.

La prueba lo hace en las dos Cajas con las teclas de verdad y mira lo que se
VE (el texto de cada celda del carrito con celda.get(), el TOTAL A PAGAR y el
texto de cada pestaña) y lo que queda en la base. Cuida en especial:

- que lo que se escanea vaya SOLO a la pestaña activa, y que cobrar cobre solo
  esa: con el medio de pago de esa venta y sin tocar la que espera;
- que después de cobrar NO se salte sola a la venta que espera (el escaneo del
  cliente siguiente caería en el ticket de otro);
- que una cantidad a medio escribir se aplique a SU venta antes de cambiar;
- que descartar una venta con productos pregunte (y que decir que no, no toque
  nada) y deje cada línea en la auditoría anti-robo, como "Quitar línea";
- que cerrar la Caja con ventas sin cobrar pregunte, y que la ventana tenga
  esa pregunta enganchada de verdad a su X.
"""
import os
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="caja_pestanas_")
from pos_core import paths
paths.set_base_override(base)
from pos_core import db, products
db.preparar_base()

PRODUCTOS = {"111": ("COCA COLA 1,5L.", 2500.0), "222": ("YERBA PLAYADITO 1KG", 4100.0),
             "333": ("GALLETITAS OREO", 980.0)}
for codigo, (nombre, precio) in PRODUCTOS.items():
    products.crear_producto(codigo=codigo, nombre=nombre, precio_venta=precio, stock_inicial=50,
                            usuario="test")

avisos = []
for nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, nombre, lambda *a, _n=nombre, **k: avisos.append((_n, a)))
respuestas = []      # lo que "contesta" el cajero a cada askyesno, en orden
preguntas = []


def _askyesno(titulo, texto, **k):
    preguntas.append((titulo, texto, k.get("default")))
    return respuestas.pop(0) if respuestas else False


messagebox.askyesno = _askyesno

from apps.theme import COLORS
import apps.master_caja.main as caja_local
import apps.usb_caja.main as caja_pendrive

fallos = []


def consulta(sql, *args):
    return db.get_connection().execute(sql, args).fetchall()


def escanear(app, codigo):
    app.buscador.delete(0, "end")
    app.buscador.insert(0, codigo)
    app._on_buscar()
    app.update()


def tecla(app, nombre):
    app.event_generate(f"<{nombre}>")
    app.update()


def lo_que_se_ve(app):
    """Las líneas del carrito tal como están dibujadas, de arriba a abajo."""
    filas = sorted(app._filas_carrito.values(), key=lambda e: e["widgets"][0].grid_info()["row"])
    return [tuple(c.get() for c in e["widgets"]) for e in filas]


def celdas_dibujadas(app):
    # 5 encabezados + 5 celdas por línea: si quedara una celda de otra venta
    # colgada en la grilla, sobraría.
    return len(app.carrito_grid.grid_slaves()) - 5


def pestanas(app):
    """[(texto, activa)] en el orden en que se ven."""
    salida = []
    for venta in app._ventas:
        etiqueta = app.etiquetas_pestanas[venta["clave"]]
        salida.append((etiqueta.cget("text"), etiqueta.cget("bg") == COLORS["accent"]))
    return salida


def cobrar(app):
    """F5 y "N" en el cartel de Venta cobrada (no imprimir)."""
    def contestar():
        carteles = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
        if not carteles:
            app.after(20, contestar)
            return
        carteles[-1].event_generate("<n>")
        app.update()
    app.after(50, contestar)
    app._cobrar_sin_facturar()
    app.update()


def linea_vista(codigo, cantidad):
    nombre, precio = PRODUCTOS[codigo]
    return (codigo, nombre, str(cantidad), f"${precio:.2f}", f"${precio * cantidad:.2f}")


def revisar(donde, condicion, detalle):
    if not condicion:
        fallos.append(f"{donde}: {detalle}")
    return condicion


for nombre_caja, clase, origen in (("Caja del local", caja_local.AppCaja, "MAESTRO"),
                                   ("Caja del pendrive", caja_pendrive.AppUsbCaja, "USB_CAJA")):
    avisos.clear(); preguntas.clear(); respuestas.clear()
    antes_ventas = len(consulta("SELECT 1 FROM Ventas WHERE origen = ?", origen))
    app = clase()
    app.update()
    n = nombre_caja

    # --- 1. arranca con una sola venta -----------------------------------
    revisar(n, pestanas(app) == [("Venta 1", True)], f"al abrir, las pestañas son {pestanas(app)}")

    # --- 2. Venta 1: dos Coca y una Yerba, con tarjeta --------------------
    for codigo in ("111", "111", "222"):
        escanear(app, codigo)
    app.metodo_pago.set("TARJETA")
    revisar(n, lo_que_se_ve(app) == [linea_vista("111", 2), linea_vista("222", 1)],
            f"la Venta 1 se ve {lo_que_se_ve(app)}")

    # --- 3. F6: venta nueva, vacía y con el medio de pago de siempre ------
    tecla(app, "F6")
    revisar(n, pestanas(app) == [("Venta 1  ·  $9100.00", False), ("Venta 2", True)],
            f"después de F6 las pestañas son {pestanas(app)}")
    revisar(n, lo_que_se_ve(app) == [] and celdas_dibujadas(app) == 0,
            f"la Venta 2 nueva muestra líneas: {lo_que_se_ve(app)} ({celdas_dibujadas(app)} celdas)")
    revisar(n, app.lbl_total.cget("text") == "$0.00",
            f"la Venta 2 nueva muestra total {app.lbl_total.cget('text')}")
    revisar(n, app.metodo_pago.get() == "EFECTIVO",
            f"la Venta 2 nueva arranca con {app.metodo_pago.get()}")
    revisar(n, app.focus_get() is app.buscador or app.zona == "buscador",
            "después de F6 el teclado no quedó en el buscador")

    # --- 4. lo escaneado va solo a la activa ------------------------------
    escanear(app, "333")
    revisar(n, lo_que_se_ve(app) == [linea_vista("333", 1)], f"la Venta 2 se ve {lo_que_se_ve(app)}")
    revisar(n, app.lbl_total.cget("text") == "$980.00", f"total de la Venta 2: {app.lbl_total.cget('text')}")
    revisar(n, pestanas(app) == [("Venta 1  ·  $9100.00", False), ("Venta 2  ·  $980.00", True)],
            f"con las dos cargadas las pestañas son {pestanas(app)}")

    # --- 5. F7 vuelve a la Venta 1, tal cual quedó ------------------------
    tecla(app, "F7")
    revisar(n, lo_que_se_ve(app) == [linea_vista("111", 2), linea_vista("222", 1)],
            f"al volver, la Venta 1 se ve {lo_que_se_ve(app)}")
    revisar(n, celdas_dibujadas(app) == 10, f"al volver quedaron {celdas_dibujadas(app)} celdas (eran 10)")
    revisar(n, app.lbl_total.cget("text") == "$9100.00", f"al volver, el total es {app.lbl_total.cget('text')}")
    revisar(n, app.metodo_pago.get() == "TARJETA", f"al volver, el pago es {app.metodo_pago.get()}")
    revisar(n, [a for a, _ in pestanas(app)] == ["Venta 1  ·  $9100.00", "Venta 2  ·  $980.00"]
            and pestanas(app)[0][1], f"al volver, las pestañas son {pestanas(app)}")

    # --- 6. cobrar la Venta 2 no toca la Venta 1 ni salta a ella ----------
    tecla(app, "F7")
    cobrar(app)
    ventas = consulta("SELECT uuid_unico, total, metodo_pago FROM Ventas WHERE origen = ? "
                      "ORDER BY id", origen)[antes_ventas:]
    if revisar(n, len(ventas) == 1, f"al cobrar la Venta 2 se registraron {len(ventas)} ventas"):
        detalle = consulta("SELECT producto_codigo, cantidad FROM Detalle_Ventas WHERE venta_uuid = ?",
                           ventas[0]["uuid_unico"])
        revisar(n, [tuple(d) for d in detalle] == [("333", 1)] and ventas[0]["total"] == 980.0
                and ventas[0]["metodo_pago"] == "EFECTIVO",
                f"la Venta 2 se cobró como {[tuple(d) for d in detalle]} ${ventas[0]['total']} "
                f"{ventas[0]['metodo_pago']}")
    revisar(n, pestanas(app) == [("Venta 1  ·  $9100.00", False), ("Venta 2", True)],
            f"después de cobrar la Venta 2 las pestañas son {pestanas(app)} (tiene que quedar en la "
            f"Venta 2, vacía)")
    revisar(n, lo_que_se_ve(app) == [], f"después de cobrar se ve {lo_que_se_ve(app)}")

    # --- 7. clic en la Venta 1: la 2, vacía, se cierra sola; se cobra la 1 --
    app.etiquetas_pestanas[app._ventas[0]["clave"]].event_generate("<Button-1>")
    app.update()
    revisar(n, pestanas(app) == [("Venta 1  ·  $9100.00", True)],
            f"al pasar a la Venta 1 las pestañas son {pestanas(app)}")
    cobrar(app)
    ventas = consulta("SELECT uuid_unico, total, metodo_pago FROM Ventas WHERE origen = ? "
                      "ORDER BY id", origen)[antes_ventas:]
    if revisar(n, len(ventas) == 2, f"después de cobrar las dos hay {len(ventas)} ventas"):
        detalle = consulta("SELECT producto_codigo, cantidad FROM Detalle_Ventas WHERE venta_uuid = ? "
                           "ORDER BY producto_codigo", ventas[1]["uuid_unico"])
        revisar(n, [tuple(d) for d in detalle] == [("111", 2), ("222", 1)] and ventas[1]["total"] == 9100.0
                and ventas[1]["metodo_pago"] == "TARJETA",
                f"la Venta 1 se cobró como {[tuple(d) for d in detalle]} ${ventas[1]['total']} "
                f"{ventas[1]['metodo_pago']}")

    # --- 8. una cantidad a medio escribir queda en SU venta, con F6 y con F7 -
    def escribir_cantidad(texto):
        app._editar_cantidad(app.carrito[0]["_id"])
        app.update()
        app._editor_cantidad.delete(0, "end")
        app._editor_cantidad.insert(0, texto)

    escanear(app, "222")
    escribir_cantidad("3")
    tecla(app, "F6")                                   # sin apretar Enter
    revisar(n, lo_que_se_ve(app) == [], f"la venta nueva se ve {lo_que_se_ve(app)}")
    escanear(app, "111")
    tecla(app, "F7")
    revisar(n, lo_que_se_ve(app) == [linea_vista("222", 3)],
            f"la cantidad escrita sin Enter antes de F6 quedó {lo_que_se_ve(app)} (tenía que ser 3)")
    escribir_cantidad("4")
    tecla(app, "F7")                                   # sin apretar Enter
    revisar(n, lo_que_se_ve(app) == [linea_vista("111", 1)],
            f"con una cantidad a medio escribir, F7 dejó a la vista {lo_que_se_ve(app)}")
    tecla(app, "F7")
    revisar(n, lo_que_se_ve(app) == [linea_vista("222", 4)],
            f"la cantidad escrita sin Enter antes de F7 quedó {lo_que_se_ve(app)} (tenía que ser 4)")
    # La venta con la Coca se descarta acá (sin preguntar: se responde SÍ) para
    # seguir con una sola venta cargada, como antes de este paso.
    respuestas.append(True)
    app._descartar_venta(app._ventas[1])
    app.update()
    revisar(n, len(app._ventas) == 1, f"quedaron {len(app._ventas)} ventas después de descartar la de la Coca")

    # --- 9. F6 sobre una venta vacía no abre otra -------------------------
    tecla(app, "F6")
    cuantas = len(app._ventas)
    tecla(app, "F6")
    revisar(n, len(app._ventas) == cuantas, f"F6 sobre una venta vacía abrió otra ({len(app._ventas)})")
    escanear(app, "333")

    # --- 10. descartar: pregunta, NO por defecto, y queda en la auditoría ---
    venta_1 = app._ventas[0]
    antes_quitadas = len(consulta("SELECT 1 FROM Lineas_Eliminadas WHERE origen = ?", origen))
    cruz = [w for w in app.etiquetas_pestanas[venta_1["clave"]].master.winfo_children()
            if isinstance(w, tk.Label) and w.cget("text") == "×"]
    if revisar(n, len(cruz) == 1, "la pestaña de la Venta 1 no tiene la cruz para descartarla"):
        respuestas.append(False)
        cruz[0].event_generate("<Button-1>")
        app.update()
        revisar(n, preguntas and preguntas[-1][2] == "no",
                f"descartar no preguntó, o la pregunta no arranca en NO: {preguntas[-1:]}")
        revisar(n, venta_1 in app._ventas and len(consulta(
            "SELECT 1 FROM Lineas_Eliminadas WHERE origen = ?", origen)) == antes_quitadas,
                "contestar NO a descartar igual tocó algo")
        respuestas.append(True)
        cruz[0].event_generate("<Button-1>")
        app.update()
        quitadas = consulta("SELECT producto_codigo, cantidad FROM Lineas_Eliminadas WHERE origen = ? "
                            "ORDER BY id", origen)[antes_quitadas:]
        revisar(n, venta_1 not in app._ventas, "contestar SÍ no descartó la Venta 1")
        revisar(n, [tuple(q) for q in quitadas] == [("222", 4)],
                f"descartar la Venta 1 dejó en la auditoría {[tuple(q) for q in quitadas]} "
                f"(tenía que quedar 222 x4)")
        revisar(n, lo_que_se_ve(app) == [linea_vista("333", 1)] and len(app._ventas) == 1,
                f"después de descartar se ve {lo_que_se_ve(app)} con {len(app._ventas)} pestañas")

    # --- 11. no más de MAX_VENTAS_ABIERTAS ---------------------------------
    for _ in range(app.MAX_VENTAS_ABIERTAS + 1):
        tecla(app, "F6")
        escanear(app, "111")
    revisar(n, len(app._ventas) == app.MAX_VENTAS_ABIERTAS,
            f"se abrieron {len(app._ventas)} ventas (el tope es {app.MAX_VENTAS_ABIERTAS})")
    revisar(n, any("Muchas ventas" in str(a) for a in avisos), "pasado el tope no avisó nada")

    # --- 12. la X de la ventana con ventas sin cobrar ----------------------
    cerrar = app.protocol("WM_DELETE_WINDOW")
    revisar(n, bool(cerrar), "la X de la ventana no tiene enganchada ninguna pregunta")
    respuestas.append(False)
    app.tk.call(cerrar)
    revisar(n, app.winfo_exists() and preguntas[-1][0] == "Hay ventas sin cobrar",
            "con ventas sin cobrar la X cerró sin preguntar (o contestar NO la cerró igual)")
    pendientes = sum(len(app._carrito_de(v)) for v in app._ventas)
    quitadas_antes = len(consulta("SELECT 1 FROM Lineas_Eliminadas WHERE origen = ?", origen))
    respuestas.append(True)
    app.tk.call(cerrar)
    try:
        sigue = bool(app.winfo_exists())
    except tk.TclError:
        sigue = False
    revisar(n, not sigue, "contestar SÍ a cerrar con ventas sin cobrar no cerró la Caja")
    quitadas = len(consulta("SELECT 1 FROM Lineas_Eliminadas WHERE origen = ?", origen)) - quitadas_antes
    revisar(n, quitadas == pendientes, f"al cerrar con {pendientes} líneas sin cobrar quedaron "
                                       f"{quitadas} en la auditoría")

    if not [f for f in fallos if f.startswith(n)]:
        print(f"OK: {n}: F6 abre otra venta y F7 pasa de una a otra, cada una con su carrito y su pago; "
              f"cobrar cobra solo la activa y no salta a la que espera; descartar y cerrar preguntan "
              f"y dejan la auditoría")

db.cerrar_conexion()
print()
if fallos:
    print("=== FALLOS PESTAÑAS DE LA CAJA ===")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("=== PESTAÑAS DE LA CAJA OK ===")

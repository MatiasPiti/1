"""Imprimir el ticket lo elige el cajero, en el mismo cartel de "Venta cobrada".

Antes cada venta mandaba el ticket a la impresora sin preguntar (y sin
impresora, dejaba un archivo en tickets\\). Ahora el cartel de "Venta
cobrada" pregunta "¿Imprimir el ticket?" y se contesta con el teclado:
flechas + Enter, S o N, Esc es no. Arranca en NO: el lector de códigos manda
un Enter al final de cada lectura, y escanear el producto siguiente con el
cartel abierto no puede gastar papel.

Se prueba con las teclas de verdad sobre el cartel, en las dos Cajas, mirando
si se llamó a la impresora y que el carrito quede vacío en todos los casos.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="imprimir_eleccion_")
from pos_core import paths
paths.set_base_override(base)
from pos_core import db, products, ticket_printer
db.preparar_base()
products.crear_producto(codigo="111", nombre="COCA COLA 1,5L.", precio_venta=2500.0,
                        stock_inicial=50, usuario="test")

import tkinter as tk
from tkinter import messagebox
for nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, nombre, lambda *a, **k: None)

impresos = []
ticket_printer.imprimir_ticket = lambda texto, venta_uuid="", nombre_impresora=None: (
    impresos.append(venta_uuid), (True, "prueba"))[1]

fallos = []


def ventas(origen):
    return db.get_connection().execute(
        "SELECT COUNT(*) FROM Ventas WHERE origen = ?", (origen,)).fetchone()[0]


def cobrar_con_teclas(app, teclas, cobrar):
    """Escanea, cobra y aprieta `teclas` en el cartel cuando aparece.
    Devuelve los textos que mostró el cartel."""
    vistos = []

    def apretar():
        carteles = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
        if not carteles:
            app.after(20, apretar)
            return
        cartel = carteles[-1]
        textos = []

        def juntar(w):
            for h in w.winfo_children():
                if isinstance(h, tk.Label):
                    textos.append(h.cget("text"))
                juntar(h)
        juntar(cartel)
        vistos.append(textos)
        for tecla in teclas:
            if not cartel.winfo_exists():
                break
            cartel.event_generate(f"<{tecla}>")
            app.update()

    app.buscador.delete(0, "end")
    app.buscador.insert(0, "111")
    app._on_buscar()
    app.update()
    app.after(50, apretar)
    cobrar()
    app.update()
    return vistos


casos = [
    (["Return"], False, "Enter directo (arranca en NO)"),
    (["Right", "Return"], True, "flecha derecha + Enter"),
    (["Right", "Left", "Return"], False, "derecha, izquierda, Enter"),
    (["s"], True, "la tecla S"),
    (["n"], False, "la tecla N"),
    (["Right", "Escape"], False, "Esc (aunque estuviera marcado SÍ)"),
]

import apps.master_caja.main as caja_maestro
import apps.usb_caja.main as caja_usb

for nombre_caja, crear, origen in (("Caja del local", caja_maestro.AppCaja, "MAESTRO"),
                                   ("Caja del USB", caja_usb.AppUsbCaja, "USB_CAJA")):
    app = crear()
    app.update()
    bien = 0
    for teclas, imprime, motivo in casos:
        impresos.clear()
        antes = ventas(origen)
        vistos = cobrar_con_teclas(app, teclas, app._cobrar_sin_facturar)
        if not vistos:
            fallos.append(f"{nombre_caja}: al cobrar no apareció el cartel que pregunta si se imprime")
            continue
        if not any("Imprimir el ticket" in t for t in vistos[0]):
            fallos.append(f"{nombre_caja}: el cartel no pregunta si se imprime: {vistos[0]}")
        if not any("Venta cobrada" in t for t in vistos[0]):
            fallos.append(f"{nombre_caja}: el cartel ya no dice 'Venta cobrada': {vistos[0]}")
        if ventas(origen) - antes != 1:
            fallos.append(f"{nombre_caja}, {motivo}: se registraron {ventas(origen) - antes} ventas")
        if bool(impresos) != imprime:
            fallos.append(f"{nombre_caja}, {motivo}: {'imprimió' if impresos else 'no imprimió'} "
                          f"y tenía que {'imprimir' if imprime else 'NO imprimir'}")
        elif app.carrito:
            fallos.append(f"{nombre_caja}, {motivo}: el carrito quedó cargado después de cobrar")
        else:
            bien += 1
    if bien == len(casos):
        print(f"OK: {nombre_caja}: Enter solo no imprime; flecha + Enter o S imprime; N y Esc no; "
              f"el carrito queda vacío siempre")
    app.destroy()

print()
if fallos:
    print("=== FALLOS IMPRIMIR A ELECCION ===")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("=== IMPRIMIR A ELECCION OK ===")

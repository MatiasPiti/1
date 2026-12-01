"""El cartel de "Venta cobrada" tiene que entrar en la pantalla, con 1 producto o con 30.

Lo reportó Leo (1/12/2026): "pasados los 10 productos la caja se traba". Con el
catálogo en stock 0 (el inventario está pendiente) a TODAS las líneas les falla
el descuento de stock, y el cartel de "Venta registrada con avisos" sumaba un
renglón por producto ("- 7798...: Stock insuficiente para '7798...': disponible
0, se pidió descontar 1"), que con un código de 13 cifras ocupa dos: 40 px por
producto. En la pantalla del local (1366x768) con 11 productos la barra de
tareas tapaba los botones NO / SÍ, y con 12 quedaban fuera de la pantalla. El
cartel es modal, así que la Caja no respondía a ningún clic: parecía trabada.
(Con Enter o Esc se cerraba, pero eso no lo sabe nadie.)

La prueba arma la Caja del local en la ventana que toma allá (maximizada en
1366x768), cobra tickets de 1 a 30 productos con stock 0, por F5 y por F12 (con
ARCA deshabilitado, que suma su propio renglón), y mira DÓNDE quedan dibujados
los botones: tienen que caer adentro de lo que se ve de la pantalla, contando
la barra de título que Windows le pone al cartel. Además: que el cartel no
crezca con la cantidad de productos pero diga cuántos no descontaron, y que un
mensaje larguísimo (un error de ARCA de 60 renglones) también deje los botones
a la vista, en las dos Cajas.
"""
import os
import re
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="cartel_cobro_")
from pos_core import paths
paths.set_base_override(base)
from pos_core import db, products
db.preparar_base()

for nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, nombre, lambda *a, **k: None)

# Códigos de 13 cifras y stock 0: como el catálogo real del local hoy.
CODIGOS = [f"77984344{n:05d}" for n in range(30)]
for n, codigo in enumerate(CODIGOS):
    products.crear_producto(codigo=codigo, nombre=f"PRODUCTO DE PRUEBA {n:02d} 500G",
                            precio_venta=1000.0 + 10 * n, usuario="test")

# La pantalla del local: 1366x768 con la barra de tareas de 40 px. Se fija acá
# para que la prueba dé lo mismo con cualquier pantalla de xvfb o de Windows.
ABAJO_UTIL = 768 - 40
import apps.theme as theme
theme.area_util_pantalla = lambda root: (0, 0, 1366, ABAJO_UTIL)
# Windows pone el cartel con su marco en (x, y) y lo de adentro empieza más
# abajo, después de la barra de título. Bajo xvfb no hay gestor de ventanas ni
# barra: ahí se simula la de Windows al 100 %.
TITULO_WINDOWS = 31

fallos = []


def marco_y_barra(cartel):
    """(y del marco del cartel, alto de su barra de título). wm geometry dice
    dónde quedó el marco y winfo_rooty dónde empieza lo de adentro: la
    diferencia es la barra de verdad (en Windows). Sin barra (xvfb), se simula.
    Sumarle 31 a winfo_rooty en Windows contaba la barra dos veces."""
    encontrado = re.match(r"^\d+x\d+\+(-?\d+)\+(-?\d+)$", cartel.wm_geometry())
    y_marco = int(encontrado.group(2)) if encontrado else cartel.winfo_rooty()
    barra = cartel.winfo_rooty() - y_marco
    return y_marco, (barra if barra > 0 else TITULO_WINDOWS)


def botones_del_cartel(cartel):
    encontrados = []

    def recorrer(w):
        for h in w.winfo_children():
            if isinstance(h, tk.Label) and h.cget("text") in ("NO  (N)", "SÍ, IMPRIMIR  (S)"):
                encontrados.append(h)
            recorrer(h)
    recorrer(cartel)
    return encontrados


def textos_del_cartel(cartel):
    textos = []

    def recorrer(w):
        for h in w.winfo_children():
            if isinstance(h, tk.Label):
                textos.append(h.cget("text"))
            recorrer(h)
    recorrer(cartel)
    return textos


def medir_y_cerrar(app, medidas):
    """Espera el cartel, mide lo que se ve y lo cierra con N (no imprimir)."""
    carteles = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_exists()]
    if not carteles:
        app.after(20, lambda: medir_y_cerrar(app, medidas))
        return
    cartel = carteles[-1]
    cartel.update_idletasks()
    botones = botones_del_cartel(cartel)
    y_marco, barra = marco_y_barra(cartel)
    arriba_adentro = y_marco + barra               # donde empieza lo de adentro, en Windows
    medidas["alto"] = cartel.winfo_height()
    medidas["arriba"] = y_marco
    medidas["abajo"] = arriba_adentro + cartel.winfo_height()
    medidas["botones"] = len(botones)
    medidas["abajo_botones"] = (max(arriba_adentro + (b.winfo_rooty() - cartel.winfo_rooty())
                                    + b.winfo_height() for b in botones)
                                if botones else None)
    medidas["textos"] = textos_del_cartel(cartel)
    cartel.event_generate("<n>")
    app.update()
    if cartel.winfo_exists():       # que la prueba nunca deje la Caja colgada
        cartel.destroy()


def problemas_de_ubicacion(medidas, donde):
    problemas = []
    if medidas.get("botones") != 2:
        return [f"{donde}: no se encontraron los botones NO / SÍ en el cartel"]
    if medidas["arriba"] < 0:
        problemas.append(f"{donde}: el cartel empieza arriba de la pantalla (y={medidas['arriba']})")
    if medidas["abajo_botones"] > ABAJO_UTIL:
        problemas.append(f"{donde}: los botones NO / SÍ terminan en y={medidas['abajo_botones']}, debajo de "
                         f"la barra de tareas (lo que se ve termina en y={ABAJO_UTIL}); cartel de "
                         f"{medidas['alto']}px")
    elif medidas["abajo"] > ABAJO_UTIL:
        problemas.append(f"{donde}: el cartel termina en y={medidas['abajo']}, debajo de la barra de tareas")
    return problemas


def cobrar(app, codigos, *, facturar):
    for codigo in codigos:
        app.buscador.delete(0, "end")
        app.buscador.insert(0, codigo)
        app._on_buscar()
        app.update()
    medidas = {}
    app.after(50, lambda: medir_y_cerrar(app, medidas))
    (app._cobrar_y_facturar if facturar else app._cobrar_sin_facturar)()
    app.update()
    if app.carrito:
        fallos.append(f"con {len(codigos)} productos el carrito quedó cargado después de cobrar")
    return medidas


def armar(clase):
    app = clase()
    try:
        app.state("normal")         # en Windows abre maximizada: se fija la ventana a mano
    except tk.TclError:
        pass
    app.geometry("1366x697+0+23")   # maximizada en 1366x768: lo de adentro arranca en y=23
    app.update()
    return app


import apps.master_caja.main as caja_local
import apps.usb_caja.main as caja_pendrive

# --- 1. la Caja del local, de 1 a 30 productos, por F5 y por F12 -------------
app = armar(caja_local.AppCaja)
for facturar, tecla in ((False, "F5"), (True, "F12")):
    altos = {}
    for n in (1, 10, 11, 12, 15, 30):
        medidas = cobrar(app, CODIGOS[:n], facturar=facturar)
        donde = f"Caja del local, {tecla} con {n} productos sin stock"
        if not medidas:
            fallos.append(f"{donde}: no apareció el cartel de venta cobrada")
            continue
        fallos.extend(problemas_de_ubicacion(medidas, donde))
        altos[n] = medidas["alto"]
        # Que siga diciendo que el stock no se descontó, y de cuántos.
        # Sin el renglón de ayuda: trae flechas, y un print con un caracter
        # fuera de cp1252 hace caer la prueba en la consola de Windows.
        texto = "\n".join(t for t in medidas["textos"] if "elegir" not in t)
        cuantos = f"{n} producto" + ("s" if n > 1 else "")
        if "stock" not in texto.lower() or cuantos not in texto:
            fallos.append(f"{donde}: el cartel ya no avisa que no se descontó el stock de {cuantos}: "
                          f"{texto!r}")
    if altos and max(altos.values()) - min(altos.values()) > 10:
        fallos.append(f"Caja del local, {tecla}: el cartel crece con la cantidad de productos "
                      f"({min(altos.values())}px con 1, {max(altos.values())}px con 30)")
    elif altos:
        print(f"OK: Caja del local, {tecla}: de 1 a 30 productos sin stock el cartel mide "
              f"{min(altos.values())}-{max(altos.values())}px y los botones NO / SÍ se ven")
app.destroy()

# --- 2. un mensaje larguísimo, en las dos Cajas -------------------------------
LARGO = "La venta se cobró OK, pero NO se pudo facturar con ARCA:\n" + "\n".join(
    f"renglón {n} de un error larguísimo que mandó ARCA" for n in range(60))
for nombre, clase in (("Caja del local", caja_local.AppCaja), ("Caja del pendrive", caja_pendrive.AppUsbCaja)):
    app = armar(clase)
    medidas = {}
    app.after(50, lambda: medir_y_cerrar(app, medidas))
    elegido = app._preguntar_imprimir("Venta cobrada", LARGO)
    app.update()
    donde = f"{nombre}, cartel con un mensaje de 61 renglones"
    if not medidas:
        fallos.append(f"{donde}: no apareció el cartel")
    else:
        problemas = problemas_de_ubicacion(medidas, donde)
        fallos.extend(problemas)
        if elegido:
            fallos.append(f"{donde}: con N contestó que imprima")
        if not problemas:
            print(f"OK: {donde}: los botones NO / SÍ se ven (cartel de {medidas['alto']}px)")
    app.destroy()

db.cerrar_conexion()
print()
if fallos:
    print("=== FALLOS CARTEL DE COBRO ===")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("=== CARTEL DE COBRO OK ===")

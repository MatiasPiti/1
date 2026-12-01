"""La edición masiva le pregunta al dueño si el aumento va al COSTO o a la GANANCIA.

Desde que la lista del sistema viejo trae el costo y el % de ganancia de cada
producto, "subirle 10 % al grupo" puede querer decir dos cosas:

  - subió el proveedor: sube el costo, y la venta con él, la ganancia queda igual;
  - el costo es el mismo y se quiere ganar más: sube la venta y la ganancia.

Antes solo se tocaba el precio de venta y el costo y la ganancia quedaban
diciendo cualquier cosa. Ahora sale una ventanita que se maneja con flechas y
Enter. Se prueba lo que queda GUARDADO en los cuatro números, la ventanita con
el teclado de verdad, que Escape no toque nada, y el camino del Dueño Remoto
contra la API levantada. De paso, que la búsqueda de la pestaña Precios
muestre el precio de costo de cada producto.
"""
import os
import socket
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="ajuste_costo_")
from pos_core import paths
paths.set_base_override(base)
from pos_core import db
db.preparar_base()

from pos_core import bulk_edit, products, precios, filters

fallos = []


def nums(codigo):
    f = db.get_connection().execute(
        "SELECT costo_sin_iva, precio_compra, margen_ganancia, precio_venta FROM Productos "
        "WHERE codigo = ?", (codigo,)).fetchone()
    return (round(f["costo_sin_iva"] or 0, 2), round(f["precio_compra"] or 0, 2),
            round(f["margen_ganancia"] or 0, 2), round(f["precio_venta"] or 0, 2))


def crear(codigo, nombre, sin_iva, costo, margen, venta):
    products.crear_producto(codigo=codigo, nombre=nombre, precio_venta=venta, usuario="test")
    with db.transaction() as conn:
        conn.execute("UPDATE Productos SET costo_sin_iva=?, precio_compra=?, margen_ganancia=? "
                     "WHERE codigo=?", (sin_iva, costo, margen, codigo))


def _cerca(a, b):
    if isinstance(a, tuple):
        return isinstance(b, tuple) and len(a) == len(b) and all(_cerca(x, y) for x, y in zip(a, b))
    return abs(a - b) <= 0.011     # un centavo: el costo sin IVA arrastra el redondeo de la vez anterior


def esperar(nombre, dado, esperado):
    if not _cerca(dado, esperado):
        fallos.append(f"{nombre}: quedó {dado} y tenía que quedar {esperado}")
        return False
    return True


# --------------------------------------------------------------------- #
# 1. La cuenta, función por función
# --------------------------------------------------------------------- #
crear("C1", "YERBA", 1652.89, 2000, 50, 3000)
bulk_edit.aplicar_ajuste_masivo(["C1"], porcentaje=10, usuario="t", sobre="costo")
if esperar("costo +10 %", nums("C1"), (1818.18, 2200.0, 50.0, 3300.0)):
    print("OK: sobre el COSTO, +10 % sube el costo a 2200 y la venta a 3300; la ganancia queda en 50 %")

# Con números como los de la lista del sistema viejo (no redondos), el
# redondeo a la centena hacía que la ganancia guardada pasara de 21 a 21,91 %
# aunque Leo eligió "costo" (1/12/2026). El % que él ve tiene que quedar igual.
crear("R1", "SAPHIRUS TEXTIL", 3142.98, 3803, 21, 4601)
bulk_edit.aplicar_ajuste_masivo(["R1"], porcentaje=10, usuario="t", sobre="costo")
if esperar("costo +10 % con números reales", nums("R1"), (3457.28, 4183.3, 21.0, 5100.0)):
    print("OK: sobre el COSTO, con un 21 % real la ganancia sigue en 21 % (antes quedaba 21,91 %)")
crear("R2", "MILKA", 1000, 1210, 40, 1694)
bulk_edit.aplicar_ajuste_masivo(["R2"], monto_fijo=121, usuario="t", sobre="costo")
if esperar("costo +$121 con números reales", nums("R2"), (1100.0, 1331.0, 40.0, 1900.0)):
    print("OK: +$ fijo sobre el costo también deja la ganancia en 40 % (antes 42,75 %)")

crear("C2", "YERBA 1KG", 1652.89, 2000, 50, 3000)
bulk_edit.aplicar_ajuste_masivo(["C2"], porcentaje=10, usuario="t", sobre="ganancia")
if esperar("ganancia +10 %", nums("C2"), (1652.89, 2000.0, 65.0, 3300.0)):
    print("OK: sobre la GANANCIA, +10 % deja el costo en 2000, la venta en 3300 y la ganancia en 65 %")

# El % guardado quedó atrasado (una edición vieja subió solo la venta): se
# usa la ganancia de verdad, venta / costo. Con el 20 % guardado la venta
# BAJARÍA de 3000 a 2700.
crear("C3", "AZUCAR", 1652.89, 2000, 20, 3000)
bulk_edit.aplicar_ajuste_masivo(["C3"], porcentaje=10, usuario="t", sobre="costo")
if esperar("costo con % atrasado", nums("C3"), (1818.18, 2200.0, 50.0, 3300.0)):
    print("OK: con el % de ganancia guardado atrasado, subir el costo no baja la venta")

# $ fijo sobre el costo: la venta sube en la misma proporción que el costo.
crear("C4", "ARROZ", 1652.89, 2000, 50, 3000)
bulk_edit.aplicar_ajuste_masivo(["C4"], monto_fijo=200, usuario="t", sobre="costo")
if esperar("costo +$200", nums("C4"), (1818.18, 2200.0, 50.0, 3300.0)):
    print("OK: +$200 sobre el costo (2000 -> 2200) sube la venta 10 % (3000 -> 3300)")

# Sin costo cargado no hay costo que subir: sube la venta y se avisa.
products.crear_producto(codigo="C5", nombre="CHICLE", precio_venta=500, usuario="test")
r = bulk_edit.aplicar_ajuste_masivo(["C5"], porcentaje=10, usuario="t", sobre="costo")
if esperar("sin costo", nums("C5"), (0, 0, 0, 600.0)) and r[0].get("nota"):
    print("OK: un producto sin costo cargado sube la venta y el resultado lo avisa")
elif not r[0].get("nota"):
    fallos.append("un producto sin costo, con 'costo' elegido, no avisó que se ajustó la venta")

# Sin elegir (la app del celular no manda nada): solo la venta, como siempre.
crear("C6", "CAFE", 1652.89, 2000, 50, 3000)
bulk_edit.aplicar_ajuste_masivo(["C6"], porcentaje=10, usuario="t")
if esperar("sin elegir", nums("C6"), (1652.89, 2000.0, 50.0, 3300.0)):
    print("OK: sin elegir (el celular) se toca solo el precio de venta, como antes")

# El freno de "repetir no suma dos veces" sigue andando con el costo.
crear("C7", "TE", 1652.89, 2000, 50, 3000)
bulk_edit.aplicar_ajuste_masivo(["C7"], porcentaje=10, usuario="t", sobre="costo",
                                esperados={"C7": 3000})
bulk_edit.aplicar_ajuste_masivo(["C7"], porcentaje=10, usuario="t", sobre="costo",
                                esperados={"C7": 3000})
if esperar("repetir sobre el costo", nums("C7"), (1818.18, 2200.0, 50.0, 3300.0)):
    print("OK: repetir un aumento al costo que 'no contestó' no lo suma dos veces")

# Lo que guarda tiene que ser lo que muestra la hoja de precios: la cadena cierra.
p = precios.obtener_para_precios("C2")
r = precios.recalcular(precio_costo=p["precio_compra"], margen=p["margen_ganancia"], cambio="margen")
if abs(r["precio_final"] - p["precio_venta"]) > 0.01:
    fallos.append(f"después del ajuste la cadena no cierra: costo y ganancia dan {r['precio_final']}, "
                  f"la venta guardada es {p['precio_venta']}")
else:
    print("OK: después del ajuste, costo x ganancia da el precio de venta guardado")

# --------------------------------------------------------------------- #
# 2. La ventanita, con el teclado de verdad
# --------------------------------------------------------------------- #
from tkinter import messagebox
import tkinter as tk
carteles = []
for nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, nombre, lambda *a, _n=nombre, **k: carteles.append((_n, a)))

from apps.master_dueno.main import AppDueno

crear("G1", "GALLETITAS", 1652.89, 2000, 50, 3000)
crear("G2", "GALLETITAS DULCES", 826.45, 1000, 100, 2000)
filters.guardar_filtro_manual("GALLETITAS", ["G1", "G2"])


def cargar_filtro(a):
    a.buscar_filtro.delete(0, "end")
    a.buscar_filtro.insert(0, "galletitas")
    a._refrescar_lista_filtros()
    a.lista_filtros.selection_clear(0, "end")
    a.lista_filtros.selection_set(0)
    a._cargar_filtro_guardado()
    a.update()


def teclas(a, secuencia):
    """Aprieta las teclas en la ventanita cuando aparezca."""
    vistos = []

    def apretar():
        ventanas = [w for w in a.winfo_children() if isinstance(w, tk.Toplevel)]
        if not ventanas:
            a.after(20, apretar)
            return
        lista = [w for w in ventanas[-1].winfo_children()[0].winfo_children()
                 if isinstance(w, tk.Listbox)][0]
        vistos.append([lista.get(i) for i in range(lista.size())])
        for tecla in secuencia:
            lista.event_generate(f"<{tecla}>")
            if not lista.winfo_exists():
                break
            a.update()
    a.after(50, apretar)
    return vistos


app = AppDueno()
app.update()
cargar_filtro(app)

# Bajar una vez y Enter = "Ganancia".
app.bulk_pct.insert(0, "10")
vistos = teclas(app, ["Down", "Return"])
app._aplicar_bulk_pct()
app.update()
if not vistos or len(vistos[0]) != 2 or "costo" not in vistos[0][0].lower():
    fallos.append(f"la ventanita no mostró las dos opciones: {vistos}")
if esperar("flecha abajo + Enter (ganancia)", (nums("G1"), nums("G2")),
           ((1652.89, 2000.0, 65.0, 3300.0), (826.45, 1000.0, 120.0, 2200.0))):
    print("OK: en la ventanita, flecha abajo + Enter elige GANANCIA y el costo no se toca")

# Escape: no se toca nada.
cargar_filtro(app)
antes = (nums("G1"), nums("G2"))
carteles.clear()
teclas(app, ["Escape"])
app._aplicar_bulk_pct()
app.update()
if esperar("Escape", (nums("G1"), nums("G2")), antes) and not carteles:
    print("OK: Escape cierra la ventanita y no se toca ningún precio")
elif carteles:
    fallos.append(f"con Escape no se tenía que aplicar nada y salió un cartel: {carteles}")

# Enter directo = la primera opción, "Precio de costo". Abajo, arriba, Enter: también.
cargar_filtro(app)
teclas(app, ["Down", "Up", "Return"])
app._aplicar_bulk_pct()
app.update()
if esperar("abajo, arriba, Enter (costo)", (nums("G1"), nums("G2")),
           ((1818.18, 2200.0, 65.0, 3700.0), (909.1, 1100.0, 120.0, 2500.0))):
        # 2200 x 1,65 = 3630 -> 3700 por el redondeo a la centena, y la ganancia
        # que ve Leo sigue en 65 % (antes se guardaba 68,18 %: lo reportó él).
    print("OK: flecha abajo, arriba y Enter elige COSTO: sube el costo y la venta, no la ganancia")
if not carteles or "costo $2000.00 -> $2200.00" not in str(carteles[-1][1]):
    fallos.append(f"el cartel del resultado no dice cómo quedó el costo: {carteles[-1:]}")

# --------------------------------------------------------------------- #
# 3. Precios: la búsqueda muestra el precio de costo
# --------------------------------------------------------------------- #
app.precio_buscar.insert(0, "GALLETITAS")
app._buscar_para_precios()
app.update()
filas = {app.tree_candidatos.item(i, "values")[0]: app.tree_candidatos.item(i, "values")
         for i in app.tree_candidatos.get_children()}
titulos = [app.tree_candidatos.heading(c, "text") for c in app.tree_candidatos["columns"]]
if "Precio costo" not in titulos:
    fallos.append(f"la búsqueda de Precios no tiene la columna del costo: {titulos}")
elif filas.get("G1", ())[-1:] != ("$2200.00",) or filas.get("G2", ())[-1:] != ("$1100.00",):
    fallos.append(f"la columna del costo no muestra el costo guardado: {filas}")
else:
    print("OK: la búsqueda de Precios muestra el precio de costo de cada producto")
app.precio_buscar.delete(0, "end")
app.precio_buscar.insert(0, "CHICLE")
products.crear_producto(codigo="C8", nombre="CHICLE DE MENTA", precio_venta=500, usuario="test")
app._buscar_para_precios()
app.update()
sin = [app.tree_candidatos.item(i, "values") for i in app.tree_candidatos.get_children()]
if not sin or any(v[-1] != "—" for v in sin):
    fallos.append(f"un producto sin costo tiene que mostrar una raya, no $0: {sin}")
else:
    print("OK: un producto sin costo cargado muestra una raya, no un $0.00 que parece dato")
app.destroy()

# --------------------------------------------------------------------- #
# 4. Desde el Dueño Remoto, contra la API levantada de verdad
# --------------------------------------------------------------------- #
from services import remote_api
from pos_core.dueno_backend import RemoteBackend

_libre = socket.socket()
_libre.bind(("127.0.0.1", 0))
puerto = _libre.getsockname()[1]
_libre.close()
servidor = remote_api.iniciar_servidor(puerto=puerto, token="token-de-prueba", escuchar_en="127.0.0.1")
try:
    remoto = AppDueno(backend=RemoteBackend(f"http://127.0.0.1:{puerto}", "token-de-prueba"))
    remoto.update()
    cargar_filtro(remoto)
    remoto.bulk_pct.insert(0, "10")
    teclas(remoto, ["Return"])
    carteles.clear()
    remoto._aplicar_bulk_pct()
    remoto.update()
    if esperar("Dueño Remoto, costo", (nums("G1"), nums("G2")),
               ((2000.0, 2420.0, 69.42, 4100.0), (1000.0, 1210.0, 131.4, 2800.0))):
        print("OK: desde el Dueño Remoto (API real) el aumento al costo llega y se guarda")
    remoto.destroy()
finally:
    servidor.shutdown()
    servidor.server_close()

print()
if fallos:
    print("=== FALLOS AJUSTE COSTO / GANANCIA ===")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("=== AJUSTE COSTO / GANANCIA OK ===")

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
import time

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
# Un producto CARO: el % se guarda con dos decimales (43,69 y no 43,6851) y en
# $ 100.000 de costo eso solo mueve la cuenta $ 5. Se tomaba como un % atrasado
# y al elegir "costo" el % igual cambiaba (43,69 -> 43,73): lo de Leo, en los caros.
crear("R0", "PERFUME IMPORTADO", 82644.63, 100000, 43.69, 143685)
bulk_edit.aplicar_ajuste_masivo(["R0"], porcentaje=10, usuario="t", sobre="costo")
if esperar("costo +10 % en un producto caro", nums("R0"), (90909.09, 110000.0, 43.69, 158100.0)):
    print("OK: en un producto caro la ganancia también queda igual (antes 43,69 % pasaba a 43,73 %)")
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

# Sin elegir (la app del celular no manda nada): sube la venta y el % pasa a
# ser el real. Antes quedaba diciendo 50 % con la venta ya en 3300 (65 %).
crear("C6", "CAFE", 1652.89, 2000, 50, 3000)
r = bulk_edit.aplicar_ajuste_masivo(["C6"], porcentaje=10, usuario="t")
if esperar("sin elegir", nums("C6"), (1652.89, 2000.0, 65.0, 3300.0)):
    print("OK: sin elegir (el celular) sube la venta y el % de ganancia pasa a ser el real (65 %)")
if set(r[0]) != {"codigo", "ok", "precio_anterior", "precio_nuevo"}:
    fallos.append(f"la respuesta para el celular cambió de forma (su contrato es fijo): {sorted(r[0])}")

# El freno de "repetir no suma dos veces" sigue andando con el costo.
crear("C7", "TE", 1652.89, 2000, 50, 3000)
bulk_edit.aplicar_ajuste_masivo(["C7"], porcentaje=10, usuario="t", sobre="costo",
                                esperados={"C7": 3000})
bulk_edit.aplicar_ajuste_masivo(["C7"], porcentaje=10, usuario="t", sobre="costo",
                                esperados={"C7": 3000})
if esperar("repetir sobre el costo", nums("C7"), (1818.18, 2200.0, 50.0, 3300.0)):
    print("OK: repetir un aumento al costo que 'no contestó' no lo suma dos veces")

# --------------------------------------------------------------------- #
# 1b. Los casos que se encontraron revisando todo (1/12/2026)
# --------------------------------------------------------------------- #
def version(codigo):
    return db.get_connection().execute("SELECT version FROM Productos WHERE codigo = ?",
                                       (codigo,)).fetchone()[0]


# Repetir un aumento al COSTO que "no contestó", cuando la venta no cambia
# (ya estaba redondeada para arriba): sin mirar el costo, se sumaba dos veces.
crear("R3", "SAPHIRUS AEROSOL", 3457.27, 4183.3, 21, 5100)
for _ in range(2):
    r = bulk_edit.aplicar_ajuste_masivo(["R3"], porcentaje=0.5, usuario="t", sobre="costo",
                                        esperados={"R3": 5100}, costos_esperados={"R3": 4183.3})
if esperar("repetir con la venta igual", nums("R3"), (3474.56, 4204.22, 21.0, 5100.0)) and \
        not r[0]["ok"] and "costo" in r[0]["error"]:
    print("OK: repetir un aumento al costo con la venta igual no lo suma dos veces (se mira el costo)")
elif r[0]["ok"]:
    fallos.append(f"la segunda vez se aplicó otra vez: {r[0]}")

# Un % guardado que no explica la venta (12300 no sale de 10000 al 21 %): subir
# el costo nunca puede BAJAR el precio (con la primera versión del 1/12 bajaba a 12200).
crear("R4", "ACEITE", 8264.46, 10000, 21, 12300)
r = bulk_edit.aplicar_ajuste_masivo(["R4"], porcentaje=0.5, usuario="t", sobre="costo")
if esperar("% que no explica la venta", nums("R4"), (8305.78, 10050.0, 23.38, 12400.0)) and \
        r[0]["margen_corregido"]:
    print("OK: si el % guardado no explica el precio, subir el costo no baja la venta y el % se corrige")

# Una baja del costo con el % que sí explica la venta: la venta baja y el % queda.
crear("R5", "ACEITE 1,5L", 8264.46, 10000, 21, 12100)
bulk_edit.aplicar_ajuste_masivo(["R5"], porcentaje=-1, usuario="t", sobre="costo")
if esperar("baja del costo", nums("R5"), (8181.82, 9900.0, 21.0, 12000.0)):
    print("OK: bajar el costo baja la venta y deja la ganancia en 21 %")

# 0 % y -100 % no se aplican: nada que hacer, o todo a $ 0.
crear("R6", "VINO", 3142.98, 3803, 21, 4601)
for ajuste in ({"porcentaje": 0}, {"monto_fijo": 0}, {"porcentaje": -100}):
    try:
        bulk_edit.aplicar_ajuste_masivo(["R6"], usuario="t", sobre="ganancia", **ajuste)
        fallos.append(f"{ajuste} se aceptó")
    except ValueError:
        pass
if esperar("0 y -100", nums("R6"), (3142.98, 3803.0, 21.0, 4601.0)) and version("R6") == 1:
    print("OK: un ajuste de 0 o de -100 % se rechaza sin tocar nada")

# Un producto con precio nunca queda en $ 0 (la Caja lo cobraría).
r = bulk_edit.aplicar_ajuste_masivo(["R6"], monto_fijo=-5000, usuario="t", sobre="ganancia")
if esperar("-$5000", nums("R6"), (3142.98, 3803.0, 21.0, 4601.0)) and not r[0]["ok"]:
    print("OK: un ajuste que deja un precio en $ 0 no se aplica a ese producto")

# Una rebaja que el redondeo se come: el precio queda igual (antes -1 % a $ 4650
# daba $ 4700) y no se escribe nada.
crear("R7", "GALLETITAS SURTIDAS", 3803, 3803, 22.27, 4650)
v = version("R7")
r = bulk_edit.aplicar_ajuste_masivo(["R7"], porcentaje=-1, usuario="t", sobre="ganancia")
if esperar("rebaja comida", nums("R7"), (3803.0, 3803.0, 22.27, 4650.0)) and r[0]["sin_cambio"] \
        and version("R7") == v:
    print("OK: una rebaja más chica que el redondeo deja el precio igual (no lo sube) y no escribe nada")

# Los avisos: por debajo del costo, y lo que el redondeo infla en un producto barato.
crear("R8", "PANETTONE", 3142.98, 3803, 21, 4601)
r = bulk_edit.aplicar_ajuste_masivo(["R8"], porcentaje=-40, usuario="t", sobre="ganancia")
if not r[0].get("bajo_costo"):
    fallos.append(f"una rebaja que deja la venta por debajo del costo no lo avisó: {r[0]}")
crear("R9", "CARAMELO", 29.75, 36, 38.89, 50)
r = bulk_edit.aplicar_ajuste_masivo(["R9"], porcentaje=10, usuario="t", sobre="costo")
if not r[0].get("sube_de_mas"):
    fallos.append(f"un caramelo de $ 50 que pasa a $ 100 con +10 % no lo avisó: {r[0]}")
else:
    print("OK: avisa lo que queda por debajo del costo y lo que el redondeo sube más del doble")

# La vista previa es lo que se aplica, número por número.
for i, (s, c, m, v) in enumerate([(3142.98, 3803, 21, 4601), (826.45, 1000, 35, 1350),
                                  (0, 2000, 20, 3000), (29.75, 36, 38.89, 50)]):
    crear(f"V{i}", f"VISTA {i}", s, c, m, v)
distinta = False
claves = ("precio_nuevo", "costo_nuevo", "margen_nuevo", "sin_cambio", "bajo_costo", "sube_de_mas")
for sobre, ajuste in (("costo", {"porcentaje": 7.5}), ("ganancia", {"porcentaje": -3}),
                      ("costo", {"monto_fijo": 150})):
    codigos = [f"V{i}" for i in range(4)]
    vista = bulk_edit.previsualizar_ajuste(codigos, sobre=sobre, **ajuste)
    hecho = bulk_edit.aplicar_ajuste_masivo(codigos, usuario="t", sobre=sobre, **ajuste)
    for a, b in zip(vista, hecho):
        if any(a.get(k) != b.get(k) for k in claves):
            distinta = True
            fallos.append(f"la vista previa ({sobre} {ajuste}) no es lo que se aplicó: {a} / {b}")
if not distinta:
    print("OK: la vista previa da exactamente lo que después se aplica")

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


def tiene_el_teclado(a, lista):
    """Le da el foco a la lista y espera (hasta ~2 s) a que de verdad lo tenga.

    Una tecla simulada va a donde está el foco, no a la lista. En la laptop de
    Matías (1/12/2026), con la consola de las pruebas adelante, la ventanita
    tardó en recibirlo: el Abajo se perdió, el Enter sí llegó, se eligió
    "costo" en vez de "ganancia" y fallaron en cadena los pasos siguientes.
    En el CI no pasaba. Por eso se reenfoca antes de cada tecla."""
    for _ in range(100):
        if not lista.winfo_exists():
            return False
        lista.focus_force()
        a.update()
        if str(lista.focus_get()) == str(lista):
            return True
        time.sleep(0.02)
    return False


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
            if not tiene_el_teclado(a, lista):
                fallos.append(f"la ventanita nunca recibió el teclado para apretar {tecla} "
                              f"(otra ventana adelante?)")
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
# 2b. Antes de aplicar, el Panel avisa lo raro (con la misma cuenta)
# --------------------------------------------------------------------- #
preguntas = []
respuesta = {"si": False}
messagebox.askyesno = lambda titulo, texto, **k: (preguntas.append(texto), respuesta["si"])[1]
crear("K1", "CARAMELO MASTICABLE", 29.75, 36, 38.89, 50)
crear("K2", "CHUPETIN", 59.5, 72, 38.89, 100)
filters.guardar_filtro_manual("KIOSCO BARATO", ["K1", "K2"])


def cargar_por_nombre(a, termino):
    a.buscar_filtro.delete(0, "end")
    a.buscar_filtro.insert(0, termino)
    a._refrescar_lista_filtros()
    a.lista_filtros.selection_clear(0, "end")
    a.lista_filtros.selection_set(0)
    a._cargar_filtro_guardado()
    a.update()


antes = (nums("K1"), nums("K2"))
cargar_por_nombre(app, "kiosco")
app.bulk_pct.delete(0, "end")
app.bulk_pct.insert(0, "10")
teclas(app, ["Down", "Return"])            # ganancia
app._aplicar_bulk_pct()
app.update()
if len(preguntas) != 1 or "MÁS DEL DOBLE" not in preguntas[0] or "CARAMELO" not in preguntas[0]:
    fallos.append(f"antes de aplicar no avisó que el redondeo sube más del doble: {preguntas}")
elif (nums("K1"), nums("K2")) != antes:
    fallos.append(f"Leo dijo que no y se aplicó igual: {(nums('K1'), nums('K2'))}")
else:
    print("OK: antes de aplicar avisa lo que el redondeo sube más del doble, y si Leo dice que no, no se toca")

# Que diga que sí: se aplica, y con el precio Y el costo que estaba viendo (el freno).
respuesta["si"] = True
llamadas = []
real = app.backend.bulk_edit.aplicar_ajuste_masivo
app.backend.bulk_edit.aplicar_ajuste_masivo = lambda *a, **k: (llamadas.append(k), real(*a, **k))[1]
teclas(app, ["Down", "Return"])
app._aplicar_bulk_pct()
app.update()
app.backend.bulk_edit.aplicar_ajuste_masivo = real
if nums("K1")[3] != 100.0 or nums("K2")[3] != 200.0:
    fallos.append(f"dijo que sí y no se aplicó: {(nums('K1'), nums('K2'))}")
elif not llamadas or llamadas[0].get("costos_esperados") != {"K1": 36.0, "K2": 72.0}:
    fallos.append(f"el Panel no mandó los costos que estaba viendo: {llamadas[:1]}")
else:
    print("OK: si Leo dice que sí se aplica, mandando el precio y el costo que estaba viendo")

# Un 0 % no abre la ventanita ni toca nada: lo dice.
carteles.clear()
antes = (nums("K1"), nums("K2"))
app.bulk_pct.delete(0, "end")
app.bulk_pct.insert(0, "0")
app._aplicar_bulk_pct()
app.update()
if (nums("K1"), nums("K2")) != antes or not carteles or "no cambia" not in str(carteles[-1][1]):
    fallos.append(f"un 0 % no avisó que no cambia nada: {carteles[-1:]}")
else:
    print("OK: un 0 % avisa que no cambia ningún precio y no toca nada")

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
               ((2000.0, 2420.0, 65.0, 4000.0), (1000.0, 1210.0, 120.0, 2700.0))):
        # 2420 x 1,65 = 3993 -> 4000 y 1210 x 2,20 = 2662 -> 2700: las ganancias
        # siguen en 65 % y 120 % (antes quedaban 69,42 % y 131,4 %).
        print("OK: desde el Dueño Remoto (API real) el aumento al costo llega, y la ganancia queda igual")
    # La vista previa tiene que andar por la red: si fallara, el Panel sigue sin
    # avisar nada (a propósito, para no frenar un ajuste) y no se notaría.
    vista = remoto.backend.bulk_edit.previsualizar_ajuste(["K1"], porcentaje=10, sobre="ganancia")
    if not vista or not vista[0].get("sube_de_mas"):
        fallos.append(f"la vista previa no anda desde el Dueño Remoto: {vista}")
    else:
        print("OK: la vista previa con los avisos anda desde el Dueño Remoto")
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

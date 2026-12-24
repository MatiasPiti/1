"""Los pedidos de Leo del 24/12/2026, en el Panel y en el Dueño Remoto.

1. El alta de un producto lleva ya el costo sin IVA, el IVA y la ganancia
   (antes solo el precio: los costos había que ir a cargarlos a Precios).
2. Lo elegido en una lista se ve en NEGRITA (todas las grillas del Panel y
   la lista de filtros guardados).
3. En Filtros, escanear un código lo suma al filtro; si el código no existe,
   se abre el alta con ese código y, al darlo de alta, queda en el filtro.
4. En Filtros, un apartado con los costos de cada producto del filtro (IVA,
   ganancia, cuánto gana) que se pueden cambiar ahí mismo, y la misma
   ganancia para todo el filtro de una vez.

Se mira lo que queda GUARDADO en la base y lo que se VE en la pantalla, y
lo de la red se prueba contra la API remota levantada de verdad (el Dueño
Remoto es como lo usa Leo).
"""
import os
import socket
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="alta_costos_filtros_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)

import tkinter as tk  # noqa: E402
import tkinter.font as tkfont  # noqa: E402
from tkinter import messagebox  # noqa: E402

carteles = []
for _nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, _nombre, lambda *a, _n=_nombre, **k: carteles.append((_n, a)))
respuesta_si_no = {"valor": True}
messagebox.askyesno = lambda *a, **k: (carteles.append(("askyesno", a)), respuesta_si_no["valor"])[1]

from pos_core import db, products, filters, bulk_edit, precios  # noqa: E402

db.preparar_base()
fallos = []


def ok(texto):
    print("OK:", texto)


def fila(codigo):
    con = sqlite3.connect(os.path.join(base, "database", "stock.db"))
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT codigo, nombre, costo_sin_iva, precio_compra, margen_ganancia, "
                        "precio_venta, stock FROM Productos WHERE codigo = ?", (codigo,)).fetchone()
        return dict(r) if r else None
    finally:
        con.close()


def numeros(codigo):
    f = fila(codigo)
    return None if f is None else (round(f["costo_sin_iva"], 2), round(f["precio_compra"], 2),
                                   round(f["margen_ganancia"], 2), round(f["precio_venta"], 2))


def escribir(entrada, texto):
    entrada.delete(0, "end")
    entrada.insert(0, texto)


# --------------------------------------------------------------------- #
# 1a. El alta con costos, en pos_core
# --------------------------------------------------------------------- #
products.crear_producto(codigo="C1", nombre="Con costos", precio_venta=1694, usuario="prueba",
                        costo_sin_iva="1.000", margen="40")
if numeros("C1") != (1000.0, 1210.0, 40.0, 1694.0):
    fallos.append(f"el alta con costo sin IVA '1.000' y 40 % guardó {numeros('C1')}")
else:
    ok("alta con costo sin IVA '1.000' y 40 %: costo 1210 (con IVA) y venta 1694, todo guardado")

products.crear_producto(codigo="C2", nombre="Solo precio costo", precio_venta=1500, usuario="prueba",
                        precio_costo=1210)
if numeros("C2") != (1000.0, 1210.0, 23.97, 1500.0):
    fallos.append(f"el alta con solo el precio de costo guardó {numeros('C2')} "
                  f"(sin IVA 1000 y la ganancia real, 23,97 %)")
else:
    ok("alta con solo el precio de costo: deduce el sin IVA y guarda la ganancia real")

products.crear_producto(codigo="C3", nombre="Sin costos", precio_venta=900, usuario="prueba")
if numeros("C3") != (0.0, 0.0, 0.0, 900.0):
    fallos.append(f"el alta sin costos guardó {numeros('C3')} (tienen que quedar en 0, como siempre)")
else:
    ok("alta sin costos: los costos quedan en 0 (\"nunca se cargó\"), como antes")

products.crear_producto(codigo="C4", nombre="Ganancia que miente", precio_venta=3000, usuario="prueba",
                        precio_costo=1000, margen=20)
if numeros("C4")[2] != 200.0:
    fallos.append(f"un % que no explica el precio quedó guardado: {numeros('C4')}")
else:
    ok("un % de ganancia que no explica el precio no se guarda: queda el real")

try:
    products.crear_producto(codigo="C5", nombre="Costo negativo", precio_venta=100, usuario="prueba",
                            costo_sin_iva=-5)
    fallos.append("un costo negativo se aceptó en el alta")
except ValueError:
    if fila("C5") is None:
        ok("un costo negativo se rechaza y no da de alta nada")

casos_iva = {(1000, 1210): 21.0, (1000, 1105): 10.5, (999.99, 1209.99): 21.0, (0, 1210): None,
             (1000, 0): None, (1000, 900): None}
mal_iva = {k: precios.iva_implicito(*k) for k, v in casos_iva.items() if precios.iva_implicito(*k) != v}
if mal_iva:
    fallos.append(f"iva_implicito no da el IVA esperado: {mal_iva}")
else:
    ok("el IVA de cada producto sale de sus dos costos (21 %, 10,5 %, raya si falta)")

# --------------------------------------------------------------------- #
# 1b. Misma ganancia para todo un filtro, en pos_core
# --------------------------------------------------------------------- #
products.crear_producto(codigo="G1", nombre="GALLETITAS", precio_venta=3000, usuario="prueba",
                        costo_sin_iva=1652.89, precio_costo=2000, margen=50)
products.crear_producto(codigo="G2", nombre="GALLETITAS DULCES", precio_venta=1450, usuario="prueba",
                        precio_costo=1000, margen=45)
products.crear_producto(codigo="G3", nombre="GALLETITAS SIN COSTO", precio_venta=800, usuario="prueba")
vista = bulk_edit.previsualizar_ganancia(["G1", "G2", "G3"], margen=44)
res = bulk_edit.fijar_ganancia(["G1", "G2", "G3"], margen=44, usuario="prueba")
por_codigo = {r["codigo"]: r for r in res}
# G1: 2000 x 1,44 = 2880 -> 2900 (baja de 3000, sin pasar el precio de antes).
# G2: 1000 x 1,44 = 1440 -> techo 1500, pero una baja nunca sube: queda 1450, con 44 %.
if numeros("G1")[2:] != (44.0, 2900.0) or numeros("G2")[2:] != (44.0, 1450.0):
    fallos.append(f"poner 44 % dejó G1={numeros('G1')} G2={numeros('G2')} "
                  f"(tienen que quedar 2900 y 1450, con 44 %)")
else:
    ok("misma ganancia: la venta sale del costo, a la centena, y una baja nunca sube el precio")
if por_codigo["G3"]["ok"] or numeros("G3") != (0.0, 0.0, 0.0, 800.0):
    fallos.append(f"un producto sin costo se tocó al poner la ganancia: {por_codigo['G3']}, {numeros('G3')}")
else:
    ok("misma ganancia: el que no tiene costo no se toca y dice por qué")
if [(v["codigo"], v.get("precio_nuevo"), v["ok"]) for v in vista] != \
        [(r["codigo"], r.get("precio_nuevo"), r["ok"]) for r in res]:
    fallos.append(f"la vista previa de la ganancia no da lo mismo que aplicarla: {vista} / {res}")
else:
    ok("la vista previa de la misma ganancia es la misma cuenta que aplicarla")
otra_vez = bulk_edit.fijar_ganancia(["G1", "G2"], margen=44, usuario="prueba")
if not all(r["sin_cambio"] for r in otra_vez) or numeros("G1")[3] != 2900.0:
    fallos.append(f"repetir la misma ganancia cambió algo: {otra_vez}")
else:
    ok("repetir la misma ganancia (después de un corte) no cambia nada")
for malo in (-100, float("nan"), True):
    try:
        bulk_edit.fijar_ganancia(["G1"], margen=malo, usuario="prueba")
        fallos.append(f"se aceptó la ganancia {malo!r}")
    except ValueError:
        pass

db.cerrar_conexion()

# --------------------------------------------------------------------- #
# 2. El Panel: alta con costos, con Enter de campo en campo
# --------------------------------------------------------------------- #
from apps.master_dueno.main import AppDueno  # noqa: E402
from apps.theme import TAG_ELEGIDA  # noqa: E402

filters.guardar_filtro_manual("GALLETITAS", ["G1", "G2", "G3"])
filters.guardar_filtro_manual("007", ["C3"])   # un nombre que un Treeview devolvería como el número 7
db.cerrar_conexion()

app = AppDueno()
app._elegir_que_se_ajusta = lambda *a: "ganancia"
app.update()


def enfocar(widget):
    """Le da el foco y espera a que de verdad lo tenga (una tecla simulada va
    adonde está el foco). Bajo xvfb no hay gestor de ventanas: focus_force."""
    for _ in range(100):
        widget.focus_force()
        app.update()
        if app.focus_get() is widget:
            return True
        time.sleep(0.02)
    return False


def enter(widget):
    enfocar(widget)
    widget.event_generate("<Return>")
    app.update()


app.nb.select(app.tab_stock)
app.update()
c = app.alta_costos.entradas
escribir(app.alta_codigo, "7790900")
escribir(app.alta_nombre, "ALFAJOR TRIPLE")
escribir(app.alta_stock, "12")
# Como Leo: entra al campo y DESPUÉS tipea (un campo solo recalcula si
# cambió desde que se entró en él; ver cadena_costos).
teclado = enfocar(c["costo_sin_iva"])
escribir(c["costo_sin_iva"], "1.000")
if not teclado:
    print("SALTEADA la parte de teclado: no hay gestor de ventanas que dé el foco")
    for clave in ("costo_sin_iva", "margen"):
        if clave == "margen":
            escribir(c["margen"], "40")
        app.alta_costos.recalcular(clave)
else:
    c["costo_sin_iva"].event_generate("<Return>")
    app.update()
    if c["precio_costo"].get() != "1210.00" or app.focus_get() is not c["iva"]:
        fallos.append(f"Enter en el costo sin IVA no calculó el precio de costo o no pasó al IVA "
                      f"({c['precio_costo'].get()!r}, foco en {app.focus_get()})")
    enter(c["iva"])
    enter(c["precio_costo"])
    enfocar(c["margen"])
    escribir(c["margen"], "40")
    enter(c["margen"])
    if c["precio_final"].get() != "1694.00":
        fallos.append(f"Enter en la ganancia no calculó el precio de venta: {c['precio_final'].get()!r}")
    enter(c["precio_final"])
    if app.focus_get() is not app.btn_alta:
        fallos.append("Enter en el precio de venta no llevó a «Agregar producto»")
    if fila("7790900") is not None:
        fallos.append("recorrer el alta con Enter dio de alta el producto antes del botón")
carteles.clear()
if teclado:
    enter(app.btn_alta)
else:
    app.btn_alta.invoke()
app.update()
if numeros("7790900") != (1000.0, 1210.0, 40.0, 1694.0) or fila("7790900")["stock"] != 12:
    fallos.append(f"el alta del Panel con costos guardó {fila('7790900')}")
else:
    ok("Panel: alta con costo sin IVA '1.000' + 40 % (con Enter): guarda los cuatro números y el stock")
if c["costo_sin_iva"].get() or c["precio_final"].get() or c["iva"].get() != "21":
    fallos.append("después del alta los costos no se limpiaron (o el IVA no volvió a 21)")

# IVA 10,5: el precio de costo sale con ese IVA.
escribir(app.alta_codigo, "7790901")
escribir(app.alta_nombre, "LECHE")
escribir(c["costo_sin_iva"], "1000")
app.alta_costos.recalcular("costo_sin_iva")
escribir(c["iva"], "10,5")
app.alta_costos.recalcular("iva")
escribir(c["margen"], "20")
app.alta_costos.recalcular("margen")
app._crear_producto_nuevo()
if numeros("7790901") != (1000.0, 1105.0, 20.0, 1326.0):
    fallos.append(f"el alta con IVA 10,5 % guardó {numeros('7790901')}")
else:
    ok("Panel: el IVA del alta se puede cambiar (10,5 %): el precio de costo y la venta salen con ese IVA")

# Lo de siempre sigue andando: solo el precio.
escribir(app.alta_codigo, "7790902")
escribir(app.alta_nombre, "SIN COSTOS")
escribir(app.alta_precio, "1.500")
app._crear_producto_nuevo()
if numeros("7790902") != (0.0, 0.0, 0.0, 1500.0):
    fallos.append(f"el alta con solo el precio guardó {numeros('7790902')}")
else:
    ok("Panel: el alta con solo el precio sigue igual (los costos son opcionales)")

# Contra una PC del local vieja (no conoce los costos del alta): lo dice claro.
from pos_core.dueno_backend import RemoteError  # noqa: E402


class _ProductosViejos:
    def crear_producto(self, **kw):
        if "costo_sin_iva" in kw:
            raise RemoteError("crear_producto() got an unexpected keyword argument 'costo_sin_iva'")
        return products.crear_producto(**kw)


reales = app.backend.products
app.backend.products = _ProductosViejos()
carteles.clear()
escribir(app.alta_codigo, "7790903")
escribir(app.alta_nombre, "CONTRA LOCAL VIEJO")
escribir(c["costo_sin_iva"], "500")
escribir(app.alta_precio, "900")
app._crear_producto_nuevo()
app.backend.products = reales
textos = " ".join(str(a) for _, a in carteles)
if "Actualizador" not in textos or "unexpected keyword" in textos:
    fallos.append(f"contra un local viejo, el alta con costos no explicó qué pasa: {carteles}")
else:
    ok("contra una PC del local vieja, el alta con costos dice que falta el Actualizador (sin error en inglés)")
app.alta_costos.limpiar()

# --------------------------------------------------------------------- #
# 3. Negrita en lo elegido
# --------------------------------------------------------------------- #


def es_negrita(tree):
    descripcion = tree.tag_configure(TAG_ELEGIDA, "font")
    return bool(descripcion) and tkfont.Font(root=app, font=descripcion).actual("weight") == "bold"


def todas_las_grillas(widget):
    if widget.winfo_class() == "Treeview":
        yield widget
    for hijo in widget.winfo_children():
        yield from todas_las_grillas(hijo)


sin_negrita = [str(t) for t in todas_las_grillas(app) if not getattr(t, "_resalta_seleccion", False)]
if sin_negrita:
    fallos.append(f"hay listas donde lo elegido no se pone en negrita: {sin_negrita}")
else:
    ok(f"todas las listas del Panel ({len(list(todas_las_grillas(app)))}) ponen lo elegido en negrita")

app._refrescar_stock_actual()
app.update()
filas_stock = app.tree_stock_actual.get_children()
app.tree_stock_actual.selection_set(filas_stock[0])
app.update()
primera = TAG_ELEGIDA in app.tree_stock_actual.item(filas_stock[0], "tags")
app.tree_stock_actual.selection_set(filas_stock[1])
app.update()
if not primera or not es_negrita(app.tree_stock_actual) \
        or TAG_ELEGIDA in app.tree_stock_actual.item(filas_stock[0], "tags") \
        or TAG_ELEGIDA not in app.tree_stock_actual.item(filas_stock[1], "tags"):
    fallos.append("en «Stock actual» el producto elegido no queda en negrita (o el anterior no la pierde)")
else:
    ok("en «Stock actual» el elegido va en negrita y el anterior vuelve a la letra normal")

# --------------------------------------------------------------------- #
# 4. Filtros: la lista de filtros (con negrita), escanear y el alta
# --------------------------------------------------------------------- #
app.nb.select(app.tab_bulk)
app.update()


def cargar_filtro(a, nombre):
    a.buscar_filtro.delete(0, "end")
    a.buscar_filtro.insert(0, nombre.lower())
    a._refrescar_lista_filtros()
    a.lista_filtros.selection_clear(0, "end")
    a.lista_filtros.selection_set(0)
    a.update()
    a._cargar_filtro_guardado()
    a.update()


cargar_filtro(app, "007")
if app.nombre_filtro.get() != "007" or app.filtro_codigos != ["C3"]:
    fallos.append(f"el filtro «007» no se cargó por su nombre exacto: {app.nombre_filtro.get()!r}")
cargar_filtro(app, "GALLETITAS")
if TAG_ELEGIDA not in app.lista_filtros.item("0", "tags") or not es_negrita(app.lista_filtros):
    fallos.append("en la lista de filtros guardados el elegido no está en negrita")
elif app.filtro_codigos != ["G1", "G2", "G3"]:
    fallos.append(f"el filtro cargado no es el de GALLETITAS: {app.filtro_codigos}")
else:
    ok("la lista de filtros guardados muestra el elegido en negrita y carga por el nombre exacto")


def en_este_filtro(a):
    return [str(a.bulk_tree.item(f, "values")[0]) for f in a.bulk_tree.get_children()]


# Un producto que existe y no está en el filtro: escanear lo suma.
escribir(app.filtro_escaneo, "C1")
app._escanear_para_filtro()
app.update()
if en_este_filtro(app)[-1] != "C1" or "Con costos" not in app.lbl_filtro_escaneo.cget("text"):
    fallos.append(f"escanear un código que existe no lo sumó al filtro: {en_este_filtro(app)}")
else:
    ok("escanear un código en Filtros lo suma a «En este filtro» y dice cuál es")
escribir(app.filtro_escaneo, "C1")
app._escanear_para_filtro()
if en_este_filtro(app).count("C1") != 1 or "Ya estaba" not in app.lbl_filtro_escaneo.cget("text"):
    fallos.append("escanear dos veces el mismo código lo repitió en el filtro")
else:
    ok("escanear de nuevo uno que ya está no lo repite (y lo dice)")

# Un código que no existe: se abre el alta con ese código; Esc no crea nada.
escribir(app.filtro_escaneo, "7790555")
app._escanear_para_filtro()
app.update()
ventana = getattr(app, "_ventana_alta_filtro", None)
if ventana is None or not ventana.winfo_exists():
    fallos.append("escanear un código que no existe no abrió el alta")
else:
    ventana.event_generate("<Escape>")
    app.update()
    if ventana.winfo_exists() or fila("7790555") is not None or "7790555" in app.filtro_codigos:
        fallos.append("Esc en el alta desde Filtros creó algo o no cerró la ventana")
    else:
        ok("escanear un código que no existe abre el alta; Esc la cierra sin crear nada")

escribir(app.filtro_escaneo, "7790556")
app._escanear_para_filtro()
app.update()
ventana = app._ventana_alta_filtro
escribir(ventana.nombre, "GALLETITAS NUEVAS")
escribir(ventana.stock, "6")
escribir(ventana.cadena.entradas["costo_sin_iva"], "826,45")
ventana.cadena.recalcular("costo_sin_iva")
escribir(ventana.cadena.entradas["margen"], "50")
ventana.cadena.recalcular("margen")
ventana.boton.invoke()
app.update()
if numeros("7790556") != (826.45, 1000.0, 50.0, 1500.0) or fila("7790556")["stock"] != 6:
    fallos.append(f"el alta desde Filtros guardó {fila('7790556')}")
elif ventana.winfo_exists() or en_este_filtro(app)[-1] != "7790556":
    fallos.append(f"el producto dado de alta desde Filtros no quedó en el filtro: {en_este_filtro(app)}")
else:
    ok("alta desde Filtros (código escaneado + costos): se crea con sus costos y queda en el filtro")
app._guardar_filtro_actual()
guardado = {f["nombre"]: f["definicion"] for f in filters.listar_filtros_guardados()}["GALLETITAS"]
if guardado.get("codigos") != ["G1", "G2", "G3", "C1", "7790556"]:
    fallos.append(f"al guardar el filtro no quedaron los escaneados: {guardado}")
else:
    ok("al guardar el filtro quedan los productos sumados escaneando")

# --------------------------------------------------------------------- #
# 5. El apartado de costos del filtro
# --------------------------------------------------------------------- #
valores = {f: app.tree_costos.item(f, "values") for f in app.tree_costos.get_children()}
esperados = {
    "G1": ("G1", "GALLETITAS", "1652.89", "21 %", "2000.00", "44.00 %", "900.00", "2900.00"),
    "G3": ("G3", "GALLETITAS SIN COSTO", "—", "—", "—", "—", "—", "800.00"),
    "7790556": ("7790556", "GALLETITAS NUEVAS", "826.45", "21 %", "1000.00", "50.00 %", "500.00", "1500.00"),
}
distintos = {k: valores.get(k) for k, v in esperados.items() if tuple(map(str, valores.get(k, ()))) != v}
if distintos:
    fallos.append(f"el apartado de costos no muestra lo guardado: {distintos}")
else:
    ok("el apartado de costos muestra costo sin IVA, IVA, costo, % ganancia, cuánto gana y venta (raya si falta)")
resumen = app.lbl_costos_resumen.cget("text")
if "5 productos" not in resumen or "4 con costo" not in resumen or "1 sin costo" not in resumen:
    fallos.append(f"el resumen de costos del filtro no cuenta bien: {resumen!r}")
else:
    ok(f"resumen del filtro: {resumen}")

# Elegir uno lo carga abajo (con el nombre) y queda en negrita.
app.tree_costos.selection_set("G1")
app.update()
cadena = app.filtro_cadena.entradas
if app.filtro_cadena.entradas["precio_costo"].get() != "2000.00" or "GALLETITAS" not in \
        app.lbl_costo_elegido.cget("text") or TAG_ELEGIDA not in app.tree_costos.item("G1", "tags"):
    fallos.append("elegir un producto en el apartado de costos no lo cargó para editar (o no va en negrita)")
escribir(cadena["costo_sin_iva"], "2000")
app.filtro_cadena.recalcular("costo_sin_iva")
escribir(cadena["margen"], "25")
app.filtro_cadena.recalcular("margen")
app._guardar_costo_filtro()
app.update()
if numeros("G1") != (2000.0, 2420.0, 25.0, 3025.0):
    fallos.append(f"cambiar el costo y la ganancia desde Filtros guardó {numeros('G1')}")
elif app.tree_costos.item("G1", "values")[7] != "3025.00" or app.tree_costos.selection() != ("G1",):
    fallos.append("después de guardar, la lista de costos no muestra lo nuevo o perdió el elegido")
elif dict(zip(["c", "n", "p"], app.bulk_tree.item(app.bulk_tree.get_children()[0], "values")))["p"] != "3025.00":
    fallos.append("después de guardar, «En este filtro» sigue mostrando el precio de antes")
else:
    ok("Filtros: se cambia el costo y la ganancia de un producto ahí mismo y se ve al instante")

# El IVA también se edita: con 10,5 % el precio de costo sale con ese IVA.
escribir(cadena["iva"], "10,5")
app.filtro_cadena.recalcular("iva")
if cadena["precio_costo"].get() != "2210.00" or cadena["precio_final"].get() != "2762.50":
    fallos.append(f"cambiar el IVA no recalculó: costo {cadena['precio_costo'].get()!r}, "
                  f"venta {cadena['precio_final'].get()!r}")
else:
    ok("Filtros: cambiar el IVA recalcula el precio de costo y la venta (la ganancia queda)")
app._elegir_costo_filtro()   # volver a lo guardado

# Si cambió mientras tanto (una factura, el celular), no se pisa.
con = db.get_connection()
con.execute("UPDATE Productos SET precio_venta = 3100 WHERE codigo = 'G1'")
con.commit()
escribir(cadena["margen"], "30")
app.filtro_cadena.recalcular("margen")
carteles.clear()
app._guardar_costo_filtro()
app.update()
if numeros("G1")[2:] != (25.0, 3100.0) or not any("Cambió mientras" in str(a) for _, a in carteles):
    fallos.append(f"guardar sobre un producto que cambió mientras tanto lo pisó: {numeros('G1')}, {carteles}")
elif app.tree_costos.item("G1", "values")[7] != "3100.00":
    fallos.append("después del aviso, la lista no muestra el precio guardado de verdad")
else:
    ok("Filtros: si el producto cambió mientras tanto, no se pisa, avisa y muestra lo guardado")

# Misma ganancia para todo el filtro, desde la pantalla.
app.bulk_tree.selection_set(())
escribir(app.filtro_ganancia_todos, "50")
carteles.clear()
app._fijar_ganancia_filtro()
app.update()
pregunta = " ".join(str(a) for n, a in carteles if n == "askyesno")
if numeros("G1")[2:] != (50.0, 3700.0) or numeros("G3") != (0.0, 0.0, 0.0, 800.0):
    fallos.append(f"«Aplicar ganancia» dejó G1={numeros('G1')} G3={numeros('G3')}")
elif "no tienen precio de costo" not in pregunta:
    fallos.append(f"antes de poner la ganancia no avisó cuáles no tienen costo: {pregunta!r}")
elif app.tree_costos.item("G1", "values")[5] != "50.00 %":
    fallos.append("después de poner la ganancia, el apartado de costos no la muestra")
else:
    ok("Filtros: «Misma ganancia» a todo el filtro (pregunta antes; los sin costo no se tocan)")

app.destroy()
db.cerrar_conexion()

# --------------------------------------------------------------------- #
# 6. Lo mismo desde el Dueño Remoto, contra la API levantada de verdad
# --------------------------------------------------------------------- #
from services import remote_api  # noqa: E402
from pos_core.dueno_backend import RemoteBackend  # noqa: E402

_libre = socket.socket()
_libre.bind(("127.0.0.1", 0))
puerto = _libre.getsockname()[1]
_libre.close()
servidor = remote_api.iniciar_servidor(puerto=puerto, token="token-de-prueba", escuchar_en="127.0.0.1")
try:
    remoto = AppDueno(backend=RemoteBackend(f"http://127.0.0.1:{puerto}", "token-de-prueba"))
    remoto.update()
    rc = remoto.alta_costos.entradas
    escribir(remoto.alta_codigo, "7790950")
    escribir(remoto.alta_nombre, "DESDE LA LAPTOP")
    escribir(rc["costo_sin_iva"], "1.000")
    remoto.alta_costos.recalcular("costo_sin_iva")
    escribir(rc["margen"], "30")
    remoto.alta_costos.recalcular("margen")
    carteles.clear()
    remoto._crear_producto_nuevo()
    if numeros("7790950") != (1000.0, 1210.0, 30.0, 1573.0):
        fallos.append(f"Dueño Remoto: el alta con costos guardó {numeros('7790950')} ({carteles})")
    else:
        ok("Dueño Remoto: el alta con costos llega entera a la PC del local")

    cargar_filtro(remoto, "GALLETITAS")
    escribir(remoto.filtro_escaneo, "7790950")
    remoto._escanear_para_filtro()
    remoto.update()
    if "7790950" not in remoto.filtro_codigos or remoto.tree_costos.item("7790950", "values")[5] != "30.00 %":
        fallos.append("Dueño Remoto: escanear no sumó el producto al filtro con sus costos")
    else:
        ok("Dueño Remoto: escanear en Filtros suma el producto y muestra sus costos")
    remoto.bulk_tree.selection_set(())
    escribir(remoto.filtro_ganancia_todos, "40")
    carteles.clear()
    remoto._fijar_ganancia_filtro()
    remoto.update()
    if numeros("G2")[2:] != (40.0, 1400.0) or numeros("7790950")[2:] != (40.0, 1700.0):
        fallos.append(f"Dueño Remoto: «Misma ganancia» dejó G2={numeros('G2')} "
                      f"7790950={numeros('7790950')} ({carteles})")
    else:
        ok("Dueño Remoto: «Misma ganancia» para todo el filtro se aplica en el local")
    remoto.tree_costos.selection_set("G2")
    remoto.update()
    escribir(remoto.filtro_cadena.entradas["precio_final"], "1.450")
    remoto.filtro_cadena.recalcular("precio_final")
    remoto._guardar_costo_filtro()
    if numeros("G2")[3] != 1450.0 or numeros("G2")[2] != 45.0:
        fallos.append(f"Dueño Remoto: cambiar la venta desde el apartado de costos guardó {numeros('G2')}")
    else:
        ok("Dueño Remoto: cambiar el precio desde el apartado de costos recalcula la ganancia y guarda")
    remoto.destroy()
finally:
    servidor.shutdown()

if fallos:
    print("\nFALLAS:")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("\nTodo bien.")

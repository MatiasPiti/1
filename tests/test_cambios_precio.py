"""Cada cambio de precio deja UN aviso para la app del depósito, venga de donde venga.

El empleado del depósito ve un cartel cuando Leo cambia un precio. Los
avisos los anota un trigger de SQLite (trg_cambios_precio) y no el código
de cada pantalla, porque el precio se cambia desde muchos lados: la
pantalla de precios (Panel, Dueño Remoto, celular de Leo), el ajuste
masivo, la reimportación de la lista, la carga de Excel y la conciliación
del pendrive del dueño. Uno que se olvidara de anotar sería un cambio que
el empleado no se entera.

Acá se cambia un precio por CADA camino real y se cuentan los avisos, y se
mira lo que NO tiene que avisar: una venta, un movimiento de stock, cambiar
solo el costo, reescribir el mismo precio o dar de alta un producto. Y la
lectura que usa la app: sin cursor no trae los viejos, el resumen cuenta
todo aunque la lista venga cortada, una base restaurada no deja a la app
sorda, y la poda de 30 días.
"""
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="cambios_precio_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)
from pos_core import db  # noqa: E402
db.preparar_base()

import openpyxl  # noqa: E402
from pos_core import (actualizacion_precios, bulk_edit, depositos, excel_import, precios, products,  # noqa: E402
                      reconciliation, sales, stock_service)

fallos = []


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)


def avisos(desde=0):
    return db.get_connection().execute(
        "SELECT producto_codigo, producto_nombre, precio_antes, precio_despues FROM Cambios_Precio "
        "WHERE id > ? ORDER BY id", (desde,)).fetchall()


def ultimo():
    return depositos.ultimo_cambio_de_precio()


for codigo, nombre, precio in (("A1", "ACEITE COCINERO 900ML", 3000.0), ("A2", "ARROZ GALLO 1KG", 1800.0),
                               ("A3", "AZUCAR LEDESMA 1KG", 1200.0), ("A4", "ALFAJOR JORGITO", 900.0),
                               ("A5", "AGUA VILLAVICENCIO 2L", 1500.0)):
    products.crear_producto(codigo=codigo, nombre=nombre, precio_venta=precio, stock_inicial=20, usuario="test")

verificar(avisos() == [], "dar de alta productos no deja avisos (no es un cambio de precio)",
          f"el alta dejó avisos: {[tuple(a) for a in avisos()]}")

# --------------------------------------------------------------------- #
# 1. La pantalla de precios (Panel, Dueño Remoto y el celular de Leo usan esta función)
# --------------------------------------------------------------------- #
marca = ultimo()
precios.actualizar_precios(codigo="A1", precio_final=3300, usuario="dueño")
hechos = avisos(marca)
verificar([tuple(a) for a in hechos] == [("A1", "ACEITE COCINERO 900ML", 3000.0, 3300.0)],
          "la pantalla de precios deja un aviso con el producto, el precio de antes y el nuevo",
          f"pantalla de precios: {[tuple(a) for a in hechos]}")

marca = ultimo()
precios.actualizar_precios(codigo="A1", precio_costo=2000, precio_final=3300, usuario="dueño")
precios.actualizar_precios(codigo="A1", precio_final=3300, usuario="dueño")
verificar(avisos(marca) == [], "cambiar solo el costo, o volver a guardar el mismo precio, no avisa",
          f"avisó sin cambio de precio: {[tuple(a) for a in avisos(marca)]}")

# --------------------------------------------------------------------- #
# 2. El ajuste masivo (Panel y celular de Leo)
# --------------------------------------------------------------------- #
marca = ultimo()
bulk_edit.aplicar_ajuste_masivo(["A2", "A3"], porcentaje=10, redondear=True, usuario="dueño")
hechos = {a["producto_codigo"]: (a["precio_antes"], a["precio_despues"]) for a in avisos(marca)}
verificar(hechos == {"A2": (1800.0, 2000.0), "A3": (1200.0, 1400.0)} and len(avisos(marca)) == 2,
          "el ajuste masivo deja un aviso por producto", f"ajuste masivo: {hechos}")

# --------------------------------------------------------------------- #
# 3. La reimportación de la lista de precios del sistema viejo
# --------------------------------------------------------------------- #
ruta = os.path.join(base, "lista.xlsx")
wb = openpyxl.Workbook()
wb.active.append(["Código", "Nombre", "Precio Venta", "Stock Inicial", "Proveedor"])
wb.active.append(["A4", "ALFAJOR JORGITO", 1000.0, 0, ""])
wb.active.append(["A5", "AGUA VILLAVICENCIO 2L", 1500.0, 0, ""])   # mismo precio: no avisa
wb.save(ruta)
marca = ultimo()
actualizacion_precios.aplicar(ruta, usuario="test")
verificar([tuple(a) for a in avisos(marca)] == [("A4", "ALFAJOR JORGITO", 900.0, 1000.0)],
          "la reimportación avisa lo que cambió y no lo que vino igual",
          f"reimportación: {[tuple(a) for a in avisos(marca)]}")

# Cambio de código + precio en el mismo UPDATE (el caso PUGLISI CABALLA bien resuelto)
products.crear_producto(codigo="VIEJO-9", nombre="PUGLISI CABALLA", precio_venta=3500.0, usuario="test")
ruta2 = os.path.join(base, "lista2.xlsx")
wb = openpyxl.Workbook()
wb.active.append(["Código", "Nombre", "Precio Venta", "Stock Inicial", "Proveedor"])
wb.active.append(["NUEVO-9", "PUGLISI CABALLA", 3700.0, 0, ""])
wb.save(ruta2)
marca = ultimo()
actualizacion_precios.aplicar(ruta2, usuario="test")
verificar([tuple(a) for a in avisos(marca)] == [("NUEVO-9", "PUGLISI CABALLA", 3500.0, 3700.0)],
          "si la reimportación le cambia el código y el precio, el aviso lleva el código nuevo",
          f"cambio de código: {[tuple(a) for a in avisos(marca)]}")

# --------------------------------------------------------------------- #
# 4. La carga masiva de siempre ("Subir Excel/CSV")
# --------------------------------------------------------------------- #
ruta3 = os.path.join(base, "carga.xlsx")
wb = openpyxl.Workbook()
wb.active.append(["Código", "Nombre", "Precio Venta", "Stock Inicial", "Proveedor"])
wb.active.append(["A5", "AGUA VILLAVICENCIO 2L", 1650.0, 0, ""])
wb.save(ruta3)
marca = ultimo()
excel_import.cargar_masivo(ruta3, usuario="test")
verificar([tuple(a)[2:] for a in avisos(marca)] == [(1500.0, 1650.0)],
          "la carga masiva de Excel deja su aviso", f"carga masiva: {[tuple(a) for a in avisos(marca)]}")

# --------------------------------------------------------------------- #
# 5. La conciliación del pendrive del dueño (USB_Dueno)
# --------------------------------------------------------------------- #
export = os.path.join(base, "export_dueno.json")
futuro = (datetime.now() + timedelta(minutes=5)).isoformat(timespec="milliseconds")
with open(export, "w", encoding="utf-8") as f:
    json.dump({"tipo": "USB_DUENO", "productos": [{"codigo": "A2", "nombre": "ARROZ GALLO 1KG",
                                                   "precio_venta": 2100.0, "actualizado_en": futuro,
                                                   "uuid_unico": "x"}],
               "movimientos": []}, f)
marca = ultimo()
reconciliation.aplicar_export_dueno(export, usuario_dev="test")
verificar([tuple(a)[2:] for a in avisos(marca)] == [(2000.0, 2100.0)],
          "conciliar el pendrive del dueño deja su aviso", f"conciliación: {[tuple(a) for a in avisos(marca)]}")

# --------------------------------------------------------------------- #
# Lo que NO es un cambio de precio
# --------------------------------------------------------------------- #
marca = ultimo()
sales.cerrar_ticket([{"codigo": "A1", "nombre": "ACEITE COCINERO 900ML", "cantidad": 2, "precio_unitario": 3300}],
                    metodo_pago="EFECTIVO", usuario="El Galpón Del Nono")
stock_service.sumar_stock_manual("A2", 5, usuario="test")
stock_service.restar_stock_manual("A3", 1, usuario="test")
with db.transaction() as conn:   # la pelusa de los REAL: mismo precio con un error de redondeo
    conn.execute("UPDATE Productos SET precio_venta = precio_venta + 0.000000001 WHERE codigo = 'A1'")
verificar(avisos(marca) == [], "una venta, sumar o restar stock y la pelusa de redondeo no avisan nada",
          f"avisó sin cambio de precio: {[tuple(a) for a in avisos(marca)]}")

# --------------------------------------------------------------------- #
# Lo que lee la app del depósito
# --------------------------------------------------------------------- #
r = depositos.cambios_de_precio(None)
verificar(r["cambios"] == [] and r["ultimo_id"] == ultimo() and r["ultimo_id"] > 0,
          "la primera vez (sin cursor) no trae los avisos viejos: solo dice desde dónde seguir",
          f"sin cursor: {r}")

marca = ultimo()
bulk_edit.aplicar_ajuste_masivo(["A1", "A2", "A3", "A4", "A5"], porcentaje=-10, redondear=False, usuario="dueño")
precios.actualizar_precios(codigo="A1", precio_final=5000, usuario="dueño")
r = depositos.cambios_de_precio(marca, limite=2)
verificar(len(r["cambios"]) == 2 and r["hay_mas"] and r["resumen"] == {"total": 6, "subieron": 1, "bajaron": 5},
          "con muchos cambios juntos el resumen los cuenta TODOS (subieron y bajaron) aunque la lista venga cortada",
          f"resumen: {r['resumen']} hay_mas={r['hay_mas']} cambios={len(r['cambios'])}")
primero = r["cambios"][0]
verificar(primero["codigo"] == "A1" and primero["subio"] is False and primero["porcentaje"] == -10.0
          and primero["diferencia"] == round(primero["despues"] - primero["antes"], 2),
          "cada aviso dice si subió o bajó, cuánto y en qué porcentaje", f"aviso: {primero}")
todos = depositos.cambios_de_precio(marca, limite=100)
verificar([c["id"] for c in todos["cambios"]] == sorted(c["id"] for c in todos["cambios"])
          and not todos["hay_mas"] and todos["cambios"][-1]["subio"] is True,
          "los avisos vienen del más viejo al más nuevo y el último dice que subió",
          f"orden: {[c['id'] for c in todos['cambios']]}")
nada = depositos.cambios_de_precio(todos["ultimo_id"])
verificar(nada["cambios"] == [] and nada["resumen"]["total"] == 0,
          "pedir desde el último no trae nada", f"desde el último: {nada}")

# precio 0 -> algo: sin porcentaje (no hay "infinito %")
products.crear_producto(codigo="B0", nombre="BOLSA", precio_venta=0, usuario="test")
marca = ultimo()
precios.actualizar_precios(codigo="B0", precio_final=100, usuario="dueño")
c = depositos.cambios_de_precio(marca)["cambios"][0]
verificar(c["porcentaje"] is None and c["subio"] is True, "si antes valía 0 no se inventa un porcentaje",
          f"desde 0: {c}")

# Base restaurada: el cursor de la app quedó MÁS ADELANTE que el último que hay
r = depositos.cambios_de_precio(ultimo() + 500)
verificar(r["reiniciado"] is True and r["ultimo_id"] == ultimo() and r["cambios"] == [],
          "con la base restaurada (cursor adelantado) avisa que hay que reiniciar el cursor",
          f"restaurada: {r}")

h = depositos.historial_cambios_de_precio(limite=3)
verificar(len(h) == 3 and h[0]["id"] > h[1]["id"] > h[2]["id"],
          "el historial viene del más nuevo al más viejo", f"historial: {[x['id'] for x in h]}")
verificar(all(x["codigo"] == "A1" for x in depositos.historial_cambios_de_precio(q="aceite")),
          "el historial se puede buscar por nombre", "búsqueda del historial")

# --------------------------------------------------------------------- #
# La poda (la corre el servicio de stock)
# --------------------------------------------------------------------- #
viejo = (datetime.now() - timedelta(days=40)).isoformat(timespec="milliseconds")
with db.transaction() as conn:
    conn.execute("INSERT INTO Cambios_Precio (producto_codigo, producto_nombre, precio_antes, precio_despues, "
                 "fecha_hora) VALUES ('A1', 'VIEJO', 1, 2, ?)", (viejo,))
antes = db.get_connection().execute("SELECT COUNT(*) FROM Cambios_Precio").fetchone()[0]
borrados = depositos.purgar_cambios_de_precio()
despues = db.get_connection().execute("SELECT COUNT(*) FROM Cambios_Precio").fetchone()[0]
verificar(borrados == 1 and despues == antes - 1, "la poda borra solo los avisos de más de 30 días",
          f"poda: borró {borrados}, quedaron {despues} de {antes}")
marca = ultimo()
precios.actualizar_precios(codigo="A2", precio_final=9999, usuario="dueño")
verificar(depositos.cambios_de_precio(marca)["cambios"][0]["id"] > marca,
          "después de podar los números siguen subiendo (AUTOINCREMENT): el cursor de la app sigue sirviendo",
          "los números de aviso se reusaron")

# --------------------------------------------------------------------- #
# Una base VIEJA recibe la tabla y el trigger al abrir (y la poda no la rompe)
# --------------------------------------------------------------------- #
db.cerrar_conexion()
vieja = tempfile.mkdtemp(prefix="cambios_precio_vieja_")
conn = sqlite3.connect(os.path.join(vieja, "stock.db"))
esquema_viejo = db._schema_sql().split("-- DEPÓSITOS (app")[0]
conn.executescript(esquema_viejo)
conn.execute("INSERT INTO Productos (uuid_unico, codigo, nombre, precio_venta) VALUES ('u', 'V1', 'VIEJO', 10)")
conn.commit()
conn.close()
paths.set_base_override(vieja)
os.makedirs(os.path.join(vieja, "database"), exist_ok=True)
os.replace(os.path.join(vieja, "stock.db"), os.path.join(vieja, "database", "stock.db"))
verificar(depositos.purgar_cambios_de_precio() == 0,
          "la poda sobre una base sin la tabla no hace nada (no puede frenar al servicio)", "poda en base vieja")
db.cerrar_conexion()
db.init_db()   # lo que hace el servicio de stock al arrancar
precios.actualizar_precios(codigo="V1", precio_final=20, usuario="dueño")
verificar([tuple(a)[2:] for a in avisos()] == [(10.0, 20.0)],
          "una base de antes recibe la tabla y el trigger con init_db (lo que corre el servicio de stock)",
          f"base vieja: {[tuple(a) for a in avisos()]}")
db.init_db()
db.preparar_base()
precios.actualizar_precios(codigo="V1", precio_final=30, usuario="dueño")
verificar(len(avisos()) == 2, "abrir la base varias veces no duplica el trigger (un cambio, un aviso)",
          f"trigger duplicado: {[tuple(a) for a in avisos()]}")
db.cerrar_conexion()

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

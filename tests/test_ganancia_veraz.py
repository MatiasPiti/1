"""El % de ganancia que ve Leo nunca queda mintiendo, venga de donde venga el cambio.

La hoja de Precios muestra cuatro números encadenados (Costo S/IVA -> Precio
Costo -> % Ganancia -> Precio Venta), y Leo decide con ellos; el ajuste
masivo "sobre el costo" además parte del % guardado. Varios caminos cambiaban
SOLO la venta o SOLO el costo y dejaban el % de antes, diciendo una ganancia
que ya no era (encontrado revisando todo el 1/12/2026):

- una factura PDF trae el costo nuevo: solo se pisaba el Precio Costo; el
  costo sin IVA y el % quedaban los de antes;
- la carga de un Excel ("Subir Excel/CSV") cambiaba la venta y dejaba el %;
- la conciliación del pendrive del dueño traía la venta y dejaba el %.

(La reimportación sin columnas de costo y el ajuste masivo del celular se
prueban en test_costos_lista.py y test_ajuste_costo_ganancia.py.)

Y la hoja de Precios del Panel y del Dueño Remoto dejaba guardar un precio
de venta en $ 0: la Caja lo cobraba así. El celular ya lo rechazaba.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="ganancia_veraz_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)
from pos_core import db  # noqa: E402
db.preparar_base()

from pos_core import excel_import, precios, products, reconciliation, stock_service  # noqa: E402

fallos = []


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)


def crear(codigo, nombre, sin_iva, costo, margen, venta):
    products.crear_producto(codigo=codigo, nombre=nombre, precio_venta=venta, usuario="test")
    with db.transaction() as conn:
        conn.execute("UPDATE Productos SET costo_sin_iva=?, precio_compra=?, margen_ganancia=? "
                     "WHERE codigo=?", (sin_iva, costo, margen, codigo))


def nums(codigo):
    f = db.get_connection().execute(
        "SELECT costo_sin_iva, precio_compra, margen_ganancia, precio_venta FROM Productos "
        "WHERE codigo = ?", (codigo,)).fetchone()
    return tuple(round(float(x or 0), 2) for x in f)


def cierra(codigo):
    """¿Costo x (1 + %) da la venta guardada? Es lo que hace la hoja de Precios.
    El % se guarda con dos decimales: la cuenta cierra con esa precisión
    (16,67 % de $ 3000 da $ 3500,10, no $ 3500)."""
    s, c, m, v = nums(codigo)
    return c > 0 and abs(c * (1 + m / 100) - v) <= c * 0.00005 + 0.01


# --------------------------------------------------------------------- #
# 1. Factura PDF con el costo nuevo
# --------------------------------------------------------------------- #
crear("F1", "YERBA MATE 1KG", 2000, 2420, 44.63, 3500)
products.crear_producto(codigo="F2", nombre="FIDEOS SIN COSTO", precio_venta=1500, usuario="test")
r = stock_service.sumar_stock_por_factura_pdf(
    [{"codigo": "F1", "cantidad": 6, "precio_compra": 3000},
     {"codigo": "F2", "cantidad": 12, "precio_compra": 1210}],
    usuario="test", factura_nombre="proveedor.pdf")
verificar(all(x["ok"] for x in r), "la factura se aplica", f"la factura falló: {r}")
# 3000 / 2420 = +23,97 %: el costo sin IVA se mueve igual; la venta NO se toca
# (la decide el dueño) y el % pasa a ser el real: 3500 / 3000 = 16,67 %.
verificar(nums("F1") == (2479.34, 3000.0, 16.67, 3500.0) and cierra("F1"),
          "una factura con el costo nuevo deja el costo sin IVA y el % reales, y no toca la venta",
          f"factura: quedó {nums('F1')} (antes el % seguía en 44,63 y el sin IVA en 2000)")
verificar(nums("F2") == (1000.0, 1210.0, 23.97, 1500.0) and cierra("F2"),
          "a un producto sin costo, la factura le carga el costo sin IVA (con IVA 21 %) y el %",
          f"factura sin costo previo: quedó {nums('F2')}")

# --------------------------------------------------------------------- #
# 2. Carga de un Excel ("Subir Excel/CSV") que cambia la venta
# --------------------------------------------------------------------- #
crear("E1", "AZUCAR 1KG", 1652.89, 2000, 50, 3000)
ruta = os.path.join(base, "lista.csv")
with open(ruta, "w", encoding="utf-8") as f:
    f.write("codigo,nombre,precio_venta,stock_inicial\nE1,AZUCAR 1KG,3200,0\n")
excel_import.cargar_masivo(ruta, usuario="test")
verificar(nums("E1") == (1652.89, 2000.0, 60.0, 3200.0) and cierra("E1"),
          "un Excel que sube la venta deja los costos y el % real (3200 / 2000 = 60 %)",
          f"Excel: quedó {nums('E1')} (antes el % seguía en 50)")

# --------------------------------------------------------------------- #
# 3. Conciliación del pendrive del dueño con un precio más nuevo
# --------------------------------------------------------------------- #
crear("U1", "CAFE 500G", 2479.34, 3000, 30, 3900)
archivo = os.path.join(base, "export_dueno.json")
with open(archivo, "w", encoding="utf-8") as f:
    json.dump({"tipo": "export_dueno", "productos": [
        {"codigo": "U1", "nombre": "CAFE 500G", "precio_venta": 4500,
         "actualizado_en": "2099-01-01T00:00:00.000", "uuid_unico": "x"}],
        "movimientos_stock": []}, f)
reconciliation.aplicar_export_dueno(archivo, usuario_dev="test")
verificar(nums("U1") == (2479.34, 3000.0, 50.0, 4500.0) and cierra("U1"),
          "un precio que llega del pendrive deja el % real (4500 / 3000 = 50 %)",
          f"pendrive: quedó {nums('U1')} (antes el % seguía en 30)")

# --------------------------------------------------------------------- #
# 4. La hoja de Precios no guarda una venta en $ 0
# --------------------------------------------------------------------- #
crear("P1", "GALLETITAS", 826.45, 1000, 50, 1500)
for cero in (0, "0", "0,00"):
    try:
        precios.actualizar_precios(codigo="P1", precio_final=cero, usuario="test")
        fallos.append(f"la hoja de Precios guardó la venta en $ 0 con {cero!r}")
    except ValueError:
        pass
verificar(nums("P1")[3] == 1500.0 and not [f for f in fallos if "$ 0" in f],
          "la hoja de Precios no deja guardar la venta en $ 0 (la Caja lo cobraría)",
          f"P1 quedó {nums('P1')}")

# Un cambio por la hoja que SÍ trae el %, lo respeta: el % es el que puso Leo.
precios.actualizar_precios(codigo="P1", precio_costo=1100, margen=50, precio_final=1650, usuario="test")
verificar(nums("P1") == (826.45, 1100.0, 50.0, 1650.0),
          "lo que guarda la hoja de Precios se guarda tal cual (el % lo eligió Leo)",
          f"hoja: quedó {nums('P1')}")

db.cerrar_conexion()
print()
if fallos:
    print("=== FALLOS GANANCIA VERAZ ===")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("=== GANANCIA VERAZ OK ===")

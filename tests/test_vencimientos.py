"""Vencimientos: anotar una fecha es opcional, avisa a tiempo y nunca se duplica.

El empleado anota desde la app del depósito cuándo vence lo que llegó, y Leo
lo ve en la pestaña Vencimientos del Panel. La lógica vive en
pos_core/vencimientos.py y acá se prueba contra una base de verdad:

- Sin tocar nada se avisa con 14 días (dos semanas), y Leo lo puede cambiar.
- "Por vencer" es faltan 14 días o menos (incluido hoy); "vencido", ya pasó.
  La cuenta la hace la PC con SU fecha.
- Con mala señal la app reintenta: la misma operación no anota dos veces.
- Anotar otra vez lo mismo (producto, fecha y lugar) junta las cantidades en
  vez de duplicar el aviso; en otro depósito o con otra fecha, es otra fila.
- Resolver no borra: queda quién y por qué, y deja de avisar.
- Fechas imposibles o tipeadas de más se rechazan sin anotar nada.
- Si la reimportación le cambia el código al producto, la fecha lo sigue.
- No toca el stock del local ni el de los depósitos.
- Con una base sin las tablas, los días de anticipación valen 14 y lo de Leo
  en la API del celular sigue andando.
"""
import os
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="vencimientos_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)
from pos_core import db  # noqa: E402
db.preparar_base()

import openpyxl  # noqa: E402
from pos_core import actualizacion_precios, depositos, panel_celular, products, vencimientos as V  # noqa: E402
from pos_core.stock_service import ProductoNoEncontradoError  # noqa: E402

fallos = []
QUIEN = "depósito (celular)"
HOY = date(2026, 12, 12)


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)


def espera_error(clase, funcion, *args, **kwargs):
    try:
        funcion(*args, **kwargs)
    except clase as e:
        return e
    except Exception as e:   # otro error: que se vea cuál
        return e
    return None


def dia(n):
    return (HOY + timedelta(days=n)).isoformat()


def filas_vencimientos():
    return db.get_connection().execute("SELECT COUNT(*) FROM Vencimientos").fetchone()[0]


def stock(codigo):
    return db.get_connection().execute("SELECT stock FROM Productos WHERE codigo = ?", (codigo,)).fetchone()[0]


products.crear_producto(codigo="L1", nombre="LECHE ENTERA 1L", precio_venta=1500, stock_inicial=10, usuario="t")
products.crear_producto(codigo="Y1", nombre="YOGUR FRUTILLA", precio_venta=900, stock_inicial=5, usuario="t")
products.crear_producto(codigo="F1", nombre="FIDEOS TALLARIN", precio_venta=1200, stock_inicial=0, usuario="t")
norte = depositos.crear_deposito("Galpón Norte", usuario=QUIEN)["id"]
sur = depositos.crear_deposito("Depósito Sur", usuario=QUIEN)["id"]
depositos.mover(norte, "L1", accion="sumar", cantidad=24, usuario=QUIEN)

# --------------------------------------------------------------------- #
# Días de anticipación
# --------------------------------------------------------------------- #
verificar(V.dias_aviso() == 14 and V.resumen(hoy=HOY)["dias_aviso"] == 14,
          "sin tocar nada avisa con 14 días de anticipación (dos semanas)", f"días: {V.dias_aviso()}")
verificar(V.listar("avisar", hoy=HOY) == [] and V.resumen(hoy=HOY)["pendientes"] == 0,
          "sin nada anotado no hay nada que avisar (todo es opcional)", "lista vacía")

# --------------------------------------------------------------------- #
# Anotar, y en qué estado queda cada fecha
# --------------------------------------------------------------------- #
stock_antes = (stock("L1"), depositos.stock_de_producto("L1")["total_depositos"])
a = V.anotar("L1", dia(14), cantidad=24, deposito_id=norte, usuario=QUIEN, operacion="op-venc-0001", hoy=HOY)
verificar(a["estado"] == "por_vencer" and a["dias_restantes"] == 14 and a["deposito"] == "Galpón Norte"
          and a["cantidad"] == 24 and a["repetida"] is False and a["junto"] is False,
          "lo que vence justo dentro de 14 días ya entra en el aviso", f"anotar: {a}")
b = V.anotar("Y1", dia(-2), usuario="Leo", hoy=HOY)
verificar(b["estado"] == "vencido" and b["dias_restantes"] == -2 and b["deposito"] is None and b["cantidad"] is None,
          "sin cantidad ni depósito también se puede (queda en el local) y si ya pasó, figura vencido", f"{b}")
c = V.anotar("F1", dia(15), cantidad=6, deposito_id=sur, usuario=QUIEN, hoy=HOY)
verificar(c["estado"] == "mas_adelante", "a 15 días todavía no avisa", f"{c}")
d = V.anotar("Y1", dia(0), cantidad=3, usuario=QUIEN, hoy=HOY)
verificar(d["estado"] == "por_vencer" and V.texto_faltan(d["dias_restantes"]) == "Vence hoy",
          "lo que vence hoy está por vencer (todavía no venció)", f"{d}")
verificar((stock("L1"), depositos.stock_de_producto("L1")["total_depositos"]) == stock_antes,
          "anotar una fecha no toca el stock del local ni el del depósito", "el stock cambió")

lista = V.listar("avisar", hoy=HOY)
verificar([x["codigo"] for x in lista] == ["Y1", "Y1", "L1"] and [x["estado"] for x in lista] ==
          ["vencido", "por_vencer", "por_vencer"],
          "la lista para avisar trae vencidos y por vencer, de lo más urgente a lo menos", f"{lista}")
r = V.resumen(hoy=HOY)
verificar(r == {"dias_aviso": 14, "hoy": HOY.isoformat(), "vencidos": 1, "por_vencer": 2, "pendientes": 4},
          "el resumen cuenta 1 vencido, 2 por vencer y 4 anotados", f"resumen: {r}")
verificar([x["codigo"] for x in V.listar("pendientes", hoy=HOY)] == ["Y1", "Y1", "L1", "F1"],
          "«pendientes» trae todo lo anotado sin resolver, por fecha", "pendientes")
verificar([x["codigo"] for x in V.listar("avisar", deposito_id=norte, hoy=HOY)] == ["L1"]
          and [x["codigo"] for x in V.listar("pendientes", q="yog", hoy=HOY)] == ["Y1", "Y1"],
          "se puede ver lo de un depósito y buscar por nombre", "filtros")
verificar(V.listar("avisar", hoy=HOY + timedelta(days=1))[-1]["codigo"] == "F1",
          "al día siguiente lo que estaba a 15 días entra solo en el aviso (la cuenta es de cada día)", "al otro día")

# --------------------------------------------------------------------- #
# Leo cambia los días de anticipación
# --------------------------------------------------------------------- #
V.definir_dias_aviso(30, usuario="Leo")
verificar(V.dias_aviso() == 30 and [x["codigo"] for x in V.listar("avisar", hoy=HOY)][-1] == "F1",
          "con 30 días, lo que vence en 15 también avisa", f"días {V.dias_aviso()}")
V.definir_dias_aviso("7", usuario="Leo")
verificar(V.resumen(hoy=HOY)["por_vencer"] == 1, "con 7 días, lo de dentro de 14 deja de avisar", "7 días")
for malo in (0, 366, -3, 2.5, True, "dos semanas"):
    e = espera_error(ValueError, V.definir_dias_aviso, malo, usuario="Leo")
    verificar(isinstance(e, ValueError) and V.dias_aviso() == 7,
              f"días de anticipación inválidos ({malo!r}) no se guardan", f"{malo!r}: {e!r}")
V.definir_dias_aviso(14, usuario="Leo")

# --------------------------------------------------------------------- #
# Reintentos y anotaciones repetidas
# --------------------------------------------------------------------- #
antes = filas_vencimientos()
otra = V.anotar("L1", dia(14), cantidad=24, deposito_id=norte, usuario=QUIEN, operacion="op-venc-0001", hoy=HOY)
verificar(otra["repetida"] and otra["id"] == a["id"] and otra["cantidad"] == 24 and filas_vencimientos() == antes,
          "la misma operación dos veces (se cortó la señal) no anota ni suma de nuevo", f"repetida: {otra}")
junta = V.anotar("L1", dia(14), cantidad=12, deposito_id=norte, usuario=QUIEN, operacion="op-venc-0002", hoy=HOY)
verificar(junta["junto"] and junta["id"] == a["id"] and junta["cantidad"] == 36 and filas_vencimientos() == antes,
          "anotar otra tanda con la misma fecha en el mismo depósito junta las cantidades (un solo aviso)",
          f"junto: {junta}")
otra = V.anotar("L1", dia(14), cantidad=12, deposito_id=norte, usuario=QUIEN, operacion="op-venc-0002", hoy=HOY)
verificar(otra["repetida"] and otra["cantidad"] == 36,
          "y reintentar esa anotación tampoco suma dos veces", f"junta repetida: {otra}")
e = espera_error(V.OperacionUsadaError, V.anotar, "Y1", dia(3), usuario=QUIEN, operacion="op-venc-0002", hoy=HOY)
verificar(isinstance(e, V.OperacionUsadaError), "un número de operación usado para otra cosa da operacion_usada", f"{e!r}")
sin_cant = V.anotar("L1", dia(14), deposito_id=norte, usuario=QUIEN, hoy=HOY)
verificar(sin_cant["junto"] and sin_cant["cantidad"] == 36, "juntar sin cantidad no borra la que se sabía", f"{sin_cant}")
otro_lugar = V.anotar("L1", dia(14), cantidad=5, deposito_id=sur, usuario=QUIEN, hoy=HOY)
otra_fecha = V.anotar("L1", dia(20), cantidad=5, deposito_id=norte, usuario=QUIEN, hoy=HOY)
verificar(not otro_lugar["junto"] and not otra_fecha["junto"] and filas_vencimientos() == antes + 2,
          "en otro depósito, o con otra fecha, es otra anotación", "otro lugar/fecha")

# --------------------------------------------------------------------- #
# Datos que no se aceptan (y no anotan nada)
# --------------------------------------------------------------------- #
antes = filas_vencimientos()
for fecha, texto in (("2026-02-30", "una fecha que no existe"), ("20/12/2026", "una fecha en otro formato"),
                     (dia(-400), "una de hace más de un año"), ("2062-12-20", "una de dentro de 36 años")):
    e = espera_error(ValueError, V.anotar, "L1", fecha, usuario=QUIEN, hoy=HOY)
    verificar(isinstance(e, ValueError), f"{texto} no se anota", f"{fecha}: {e!r}")
for cant in (0, -1, 100001, "3", 2.5, True):
    e = espera_error(ValueError, V.anotar, "L1", dia(5), cantidad=cant, usuario=QUIEN, hoy=HOY)
    verificar(isinstance(e, ValueError), f"una cantidad {cant!r} no se anota", f"cantidad {cant!r}: {e!r}")
e = espera_error(ProductoNoEncontradoError, V.anotar, "NO-EXISTE", dia(5), usuario=QUIEN, hoy=HOY)
verificar(isinstance(e, ProductoNoEncontradoError), "un código que no está en el sistema da no existe", f"{e!r}")
e = espera_error(depositos.DepositoNoExisteError, V.anotar, "L1", dia(5), deposito_id=999, usuario=QUIEN, hoy=HOY)
verificar(isinstance(e, depositos.DepositoNoExisteError), "un depósito que no existe da deposito_no_existe", f"{e!r}")
e = espera_error(ValueError, V.anotar, "L1", dia(5), usuario=QUIEN, operacion="corta", hoy=HOY)
verificar(isinstance(e, ValueError), "un número de operación mal armado se rechaza", f"{e!r}")
verificar(filas_vencimientos() == antes, "nada de eso dejó una fila a medias", f"filas {filas_vencimientos()} vs {antes}")

# --------------------------------------------------------------------- #
# Resolver
# --------------------------------------------------------------------- #
r = V.resolver(b["id"], usuario=QUIEN, motivo="Se tiró", hoy=HOY)
verificar(r["resuelto"] and r["resolucion"] == "Se tiró" and r["resuelto_por"] == QUIEN and r["repetida"] is False
          and b["id"] not in [x["id"] for x in V.listar("avisar", hoy=HOY)],
          "resolver deja de avisar y anota quién y por qué", f"resolver: {r}")
r2 = V.resolver(b["id"], usuario="otro", motivo="otra cosa", hoy=HOY)
verificar(r2["repetida"] and r2["resolucion"] == "Se tiró" and r2["resuelto_por"] == QUIEN,
          "resolverlo de nuevo (un reintento) no pisa quién lo resolvió", f"{r2}")
verificar([x["id"] for x in V.listar("resueltos", hoy=HOY)] == [b["id"]],
          "lo resuelto sigue a la vista en «resueltos» (no se borra)", "resueltos")
verificar(V.resolver(d["id"], usuario="Leo", hoy=HOY)["resolucion"] == "Resuelto", "sin motivo queda «Resuelto»",
          "sin motivo")
e = espera_error(V.VencimientoNoExisteError, V.resolver, 9999, usuario=QUIEN, hoy=HOY)
verificar(isinstance(e, V.VencimientoNoExisteError) and e.codigo == "vencimiento_no_existe",
          "resolver uno que no existe da vencimiento_no_existe", f"{e!r}")
otra_y = V.anotar("Y1", dia(-2), usuario=QUIEN, hoy=HOY)
verificar(otra_y["id"] != b["id"] and not otra_y["junto"],
          "anotar de nuevo algo igual a uno ya resuelto es una anotación nueva (no revive la vieja)", f"{otra_y}")

# --------------------------------------------------------------------- #
# Reimportación que cambia el código: la fecha sigue al producto
# --------------------------------------------------------------------- #
products.crear_producto(codigo="PUG-VIEJO", nombre="PUGLISI CABALLA", precio_venta=3500.0, usuario="test")
pug = V.anotar("PUG-VIEJO", dia(10), cantidad=8, usuario=QUIEN, hoy=HOY)
ruta = os.path.join(base, "lista.xlsx")
wb = openpyxl.Workbook()
wb.active.append(["Código", "Nombre", "Precio Venta", "Stock Inicial", "Proveedor"])
wb.active.append(["PUG-NUEVO", "PUGLISI CABALLA", 3600.0, 0, ""])
wb.save(ruta)
actualizacion_precios.aplicar(ruta, usuario="test")
encontrado = [x for x in V.listar("avisar", hoy=HOY) if x["id"] == pug["id"]]
verificar(encontrado and encontrado[0]["codigo"] == "PUG-NUEVO",
          "si la reimportación le cambia el código al producto, la fecha lo sigue (va por uuid)", f"{encontrado}")
verificar(V.anotar("PUG-NUEVO", dia(10), cantidad=2, usuario=QUIEN, hoy=HOY)["junto"],
          "y anotar con el código nuevo se junta con la de antes", "junto con código nuevo")

# --------------------------------------------------------------------- #
# Base sin las tablas nuevas
# --------------------------------------------------------------------- #
db.cerrar_conexion()
vieja = tempfile.mkdtemp(prefix="vencimientos_vieja_")
os.makedirs(os.path.join(vieja, "database"))
conn = sqlite3.connect(os.path.join(vieja, "database", "stock.db"))
conn.executescript(db._schema_sql().split("-- VENCIMIENTOS (diciembre")[0])
conn.close()
paths.set_base_override(vieja)
panel_celular.olvidar_cache_columnas()
ruta_vieja = os.path.join(vieja, "database", "stock.db")
verificar(V.dias_aviso() == 14, "con una base sin las tablas, los días de anticipación valen 14 (no revienta)",
          f"días {V.dias_aviso()}")
verificar(not V.tablas_listas(ruta_vieja) and depositos.tablas_listas(ruta_vieja),
          "esa base se reconoce como sin vencimientos (pero con depósitos)", "tablas_listas")
estado = panel_celular.estado_base()
verificar(estado["ok"] and panel_celular.columnas_ok(),
          "lo de Leo en la API del celular no exige las tablas de vencimientos", f"estado: {estado}")
db.cerrar_conexion()
db.preparar_base()
verificar(V.tablas_listas(ruta_vieja), "al abrir cualquier programa (o el servicio) las tablas se crean solas",
          "migración")

# --------------------------------------------------------------------- #
# Leer la fecha como la escribe una persona. La tabla de casos es la misma
# que usa la app del depósito (test/logica_test.dart): el Panel y el celular
# no pueden entender distinto la misma fecha.
# --------------------------------------------------------------------- #
import json  # noqa: E402
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "apps", "movil_deposito", "test", "fixtures", "fechas_vencimiento.json"), encoding="utf-8") as f:
    tabla = json.load(f)
hoy_tabla = date.fromisoformat(tabla["hoy"])
for caso in tabla["casos"]:
    try:
        leida = V.leer_fecha(caso["texto"], hoy=hoy_tabla).isoformat()
    except ValueError as e:
        leida = None
        verificar(len(str(e)) > 10, f"«{caso['texto']}» explica qué está mal: {e}", f"«{caso['texto']}» sin explicación")
    verificar(leida == caso["fecha"], f"«{caso['texto']}» se lee {caso['fecha'] or 'como error'}",
              f"«{caso['texto']}» dio {leida}, se esperaba {caso['fecha']}")

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

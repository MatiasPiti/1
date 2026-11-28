"""Depósitos: lo que carga el empleado no se pierde, no se duplica y llega a la Caja.

El empleado de Leo maneja los depósitos de la ciudad desde su celular (app
"Otter Depósito"). La lógica vive en pos_core/depositos.py y acá se prueba
contra una base de verdad, mirando lo que le importa al negocio:

- Lo del depósito NO es el stock del local: sumar en un depósito no cambia
  lo que la Caja ve, y "pasar al local" sí (con su movimiento de stock).
- Con mala señal la app reintenta: la misma operación dos veces NO suma dos
  veces. Y un número de operación usado para otra cosa no se confunde.
- Un traspaso nunca queda a medias, ni deja un depósito en negativo.
- Un depósito con mercadería no se puede eliminar (haría desaparecer stock).
- Corregir a un número fijo solo si la cantidad sigue siendo la que se vio.
- Un producto nuevo dado de alta desde el depósito se puede cobrar en la
  Caja al instante, con stock 0 en el local, y a $ 0 no se puede dar de alta.
- Si la reimportación de la lista le cambia el código a un producto, el
  depósito no pierde ese stock (va por uuid, no por código).
- Lo de Leo en la API del celular no exige las tablas nuevas.
"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="depositos_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)
from pos_core import db  # noqa: E402
db.preparar_base()

import openpyxl  # noqa: E402
from pos_core import actualizacion_precios, depositos, panel_celular, products, sales, stock_service  # noqa: E402

fallos = []
QUIEN = "depósito (celular)"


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
    except Exception as e:   # otra excepción: la prueba lo dice
        return e
    return None


def stock_local(codigo):
    return db.get_connection().execute("SELECT stock FROM Productos WHERE codigo = ?", (codigo,)).fetchone()["stock"]


def en(dep, codigo):
    for p in depositos.productos_del_deposito(dep):
        if p["codigo"] == codigo:
            return p["cantidad"]
    return None


def huella():
    """Todo lo que un error no tiene que tocar."""
    conn = db.get_connection()
    return ([tuple(f) for f in conn.execute("SELECT deposito_id, producto_uuid, cantidad FROM Stock_Deposito "
                                            "ORDER BY deposito_id, producto_uuid")],
            [tuple(f) for f in conn.execute("SELECT codigo, stock FROM Productos ORDER BY codigo")],
            conn.execute("SELECT COUNT(*) FROM Movimientos_Deposito").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM Movimientos_Stock").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM Depositos WHERE activo = 1").fetchone()[0])


for codigo, nombre, precio, stock in (("C1", "COCA COLA 1,5L.", 2500.0, 0), ("Y1", "YERBA PLAYADITO 1KG", 3800.0, 4),
                                      ("F1", "FIDEOS MATARAZZO 500G", 1500.0, 10)):
    products.crear_producto(codigo=codigo, nombre=nombre, precio_venta=precio, stock_inicial=stock, usuario="test")

# --------------------------------------------------------------------- #
# Crear, renombrar, nombres repetidos
# --------------------------------------------------------------------- #
norte = depositos.crear_deposito("Galpón Norte", usuario=QUIEN)["id"]
sur = depositos.crear_deposito("  Depósito   Sur ", usuario=QUIEN)["id"]
lista = depositos.listar_depositos()
verificar([d["nombre"] for d in lista] == ["Depósito Sur", "Galpón Norte"] and all(d["unidades"] == 0 for d in lista),
          "se crean depósitos, el nombre se limpia de espacios y la lista sale por nombre",
          f"lista: {[d['nombre'] for d in lista]}")
e = espera_error(depositos.NombreRepetidoError, depositos.crear_deposito, "galpon norte", usuario=QUIEN)
verificar(isinstance(e, depositos.NombreRepetidoError),
          "no puede haber dos depósitos con el mismo nombre (sin importar mayúsculas ni acentos)", f"repetido: {e!r}")
for malo in ("", "   ", "!!!", "x" * 61):
    e = espera_error(ValueError, depositos.crear_deposito, malo, usuario=QUIEN)
    verificar(isinstance(e, ValueError), f"un nombre inválido ({malo[:10]!r}) se rechaza con un texto para mostrar",
              f"nombre {malo!r}: {e!r}")
r = depositos.renombrar_deposito(norte, "Galpón Norte (Bv. Lisandro)", usuario=QUIEN)
verificar(r["nombre"] == "Galpón Norte (Bv. Lisandro)", "se puede cambiar el nombre", f"renombrar: {r}")
e = espera_error(depositos.NombreRepetidoError, depositos.renombrar_deposito, norte, "DEPOSITO SUR", usuario=QUIEN)
verificar(isinstance(e, depositos.NombreRepetidoError), "renombrar no puede chocar con otro depósito", f"{e!r}")

# --------------------------------------------------------------------- #
# Sumar (el escáner) NO es stock del local
# --------------------------------------------------------------------- #
r = depositos.mover(norte, "C1", accion="sumar", cantidad=24, usuario=QUIEN, operacion="op-sumar-0001")
verificar(r["cantidad"] == 24 and r["stock_local"] == 0 and stock_local("C1") == 0,
          "sumar en el depósito no cambia el stock del local (el de la Caja)", f"sumar: {r}, local {stock_local('C1')}")
r2 = depositos.mover(norte, "C1", accion="sumar", cantidad=24, usuario=QUIEN, operacion="op-sumar-0001")
verificar(r2["repetida"] is True and en(norte, "C1") == 24,
          "la misma operación mandada dos veces (señal cortada) NO suma dos veces", f"repetida: {r2}")
e = espera_error(depositos.OperacionUsadaError, depositos.mover, norte, "C1", accion="restar", cantidad=1,
                 usuario=QUIEN, operacion="op-sumar-0001")
verificar(isinstance(e, depositos.OperacionUsadaError),
          "un número de operación usado para otra cosa se rechaza en vez de contestar con lo que no es", f"{e!r}")
for valor in (0, -3, True, 2.5, "3", 100001):
    e = espera_error(ValueError, depositos.mover, norte, "C1", accion="sumar", cantidad=valor, usuario=QUIEN)
    verificar(isinstance(e, ValueError), f"sumar {valor!r} se rechaza", f"sumar {valor!r}: {e!r}")
e = espera_error(stock_service.ProductoNoEncontradoError, depositos.mover, norte, "NO-EXISTE", accion="sumar",
                 cantidad=1, usuario=QUIEN)
verificar(isinstance(e, stock_service.ProductoNoEncontradoError), "un código que no existe no se suma", f"{e!r}")

# Restar: nunca en negativo
depositos.mover(sur, "Y1", accion="sumar", cantidad=6, usuario=QUIEN)
antes = huella()
e = espera_error(depositos.SinStockSuficienteError, depositos.mover, sur, "Y1", accion="restar", cantidad=7,
                 usuario=QUIEN)
verificar(isinstance(e, depositos.SinStockSuficienteError) and e.extra.get("disponible") == 6 and huella() == antes,
          "restar más de lo que hay no deja el depósito en negativo y no toca nada", f"restar de más: {e!r}")
r = depositos.mover(sur, "Y1", accion="restar", cantidad=2, motivo="se rompieron", usuario=QUIEN)
verificar(r["cantidad"] == 4 and stock_local("Y1") == 4, "restar baja solo el depósito", f"restar: {r}")

# --------------------------------------------------------------------- #
# Corregir a un número fijo (el conteo)
# --------------------------------------------------------------------- #
antes = huella()
e = espera_error(depositos.CantidadCambioError, depositos.mover, sur, "Y1", accion="corregir", cantidad=10,
                 esperado=6, usuario=QUIEN)
verificar(isinstance(e, depositos.CantidadCambioError) and e.extra.get("actual") == 4 and huella() == antes,
          "corregir con una cantidad vieja en pantalla no pisa nada y dice cuánto hay ahora", f"corregir: {e!r}")
r = depositos.mover(sur, "Y1", accion="corregir", cantidad=10, esperado=4, usuario=QUIEN)
verificar(r["cantidad"] == 10, "corregir con la cantidad que se ve la deja exacta", f"corregir: {r}")
r = depositos.mover(sur, "F1", accion="corregir", cantidad=0, esperado=0, usuario=QUIEN)
verificar(en(sur, "F1") == 0, "corregir a 0 un producto que no estaba lo agrega a la lista del depósito", f"{r}")
e = espera_error(ValueError, depositos.mover, sur, "Y1", accion="corregir", cantidad=3, usuario=QUIEN)
verificar(isinstance(e, ValueError), "corregir sin decir qué se estaba viendo se rechaza", f"{e!r}")

# --------------------------------------------------------------------- #
# Traspasos: a otro depósito y al LOCAL
# --------------------------------------------------------------------- #
r = depositos.traspasar(norte, "C1", 10, destino=sur, usuario=QUIEN, operacion="op-tras-0001")
verificar(en(norte, "C1") == 14 and en(sur, "C1") == 10 and r["destino"]["cantidad"] == 10
          and stock_local("C1") == 0,
          "pasar a otro depósito resta de uno y suma al otro, sin tocar el local", f"traspaso: {r}")
r = depositos.traspasar(norte, "C1", 10, destino=sur, usuario=QUIEN, operacion="op-tras-0001")
verificar(r["repetida"] and en(norte, "C1") == 14 and en(sur, "C1") == 10,
          "el mismo traspaso reintentado no se aplica dos veces", f"traspaso repetido: {r}")
movs_antes = db.get_connection().execute("SELECT COUNT(*) FROM Movimientos_Stock WHERE producto_codigo = 'C1'"
                                         ).fetchone()[0]
r = depositos.traspasar(norte, "C1", 12, destino=depositos.LOCAL, usuario=QUIEN, operacion="op-local-0001")
mov = db.get_connection().execute("SELECT * FROM Movimientos_Stock WHERE producto_codigo = 'C1' ORDER BY id DESC "
                                  "LIMIT 1").fetchone()
verificar(stock_local("C1") == 12 and en(norte, "C1") == 2 and r["destino"] == {"tipo": "local", "stock_local": 12}
          and mov["tipo"] == "ENTRADA_MANUAL" and mov["cantidad"] == 12 and mov["stock_resultante"] == 12
          and "Galpón Norte" in mov["motivo"] and mov["usuario"] == QUIEN,
          "pasar al local suma al stock de la Caja y deja su movimiento de stock firmado por el empleado",
          f"al local: {r}, local {stock_local('C1')}, movimiento {dict(mov) if mov else None}")
depositos.traspasar(norte, "C1", 12, destino=depositos.LOCAL, usuario=QUIEN, operacion="op-local-0001")
movs_despues = db.get_connection().execute("SELECT COUNT(*) FROM Movimientos_Stock WHERE producto_codigo = 'C1'"
                                           ).fetchone()[0]
verificar(stock_local("C1") == 12 and movs_despues == movs_antes + 1,
          "el traspaso al local reintentado no suma dos veces al stock de la Caja",
          f"local {stock_local('C1')}, movimientos {movs_antes} -> {movs_despues}")
# La Caja no muestra el stock a propósito ("stock invisible"): se mira la pestaña Stock del Panel.
encontrado = products.listar_stock("C1")
verificar(encontrado and encontrado[0]["stock"] == 12,
          "el Panel (y la Caja al descontar) ven el stock que llegó del depósito", f"panel: {encontrado}")
antes = huella()
e = espera_error(depositos.SinStockSuficienteError, depositos.traspasar, norte, "C1", 3, destino=depositos.LOCAL,
                 usuario=QUIEN)
verificar(isinstance(e, depositos.SinStockSuficienteError) and huella() == antes,
          "pasar más de lo que hay no toca nada (ni el depósito ni el local)", f"{e!r}")
e = espera_error(ValueError, depositos.traspasar, norte, "C1", 1, destino=norte, usuario=QUIEN)
verificar(isinstance(e, ValueError), "no se puede pasar a sí mismo", f"{e!r}")

# Un traspaso al local que falla A MITAD (el producto se dio de baja): nada a medias
depositos.mover(norte, "F1", accion="sumar", cantidad=5, usuario=QUIEN)
with db.transaction() as conn:   # simula: el Panel no tiene función para dar de baja
    conn.execute("UPDATE Productos SET activo = 0 WHERE codigo = 'F1'")
antes = huella()
e = espera_error(stock_service.ProductoNoEncontradoError, depositos.traspasar, norte, "F1", 5,
                 destino=depositos.LOCAL, usuario=QUIEN)
verificar(e is not None and huella() == antes,
          "si el traspaso no se puede completar no queda NADA a medias", f"a medias: {e!r}")
r = depositos.mover(norte, "F1", accion="corregir", cantidad=0, esperado=5, usuario=QUIEN)
verificar(r["cantidad"] == 0, "un producto dado de baja se puede corregir a 0 (su mercadería puede seguir ahí)", f"{r}")
e = espera_error(stock_service.ProductoNoEncontradoError, depositos.mover, norte, "F1", accion="sumar", cantidad=1,
                 usuario=QUIEN)
verificar(isinstance(e, stock_service.ProductoNoEncontradoError), "a un producto dado de baja no se le suma", f"{e!r}")
with db.transaction() as conn:
    conn.execute("UPDATE Productos SET activo = 1 WHERE codigo = 'F1'")

# --------------------------------------------------------------------- #
# Dónde hay de cada cosa (lo que ve el empleado y la columna del Panel)
# --------------------------------------------------------------------- #
s = depositos.stock_de_producto("C1")
verificar(s["stock_local"] == 12 and s["total_depositos"] == 12
          and [(d["nombre"], d["cantidad"]) for d in s["por_deposito"]] == [("Depósito Sur", 10),
                                                                            ("Galpón Norte (Bv. Lisandro)", 2)],
          "de cada producto se ve cuánto hay en el local y en cada depósito", f"stock_de_producto: {s}")
verificar(depositos.totales_por_codigo() == {"C1": 12, "Y1": 10},
          "el total en depósitos por producto cuenta solo lo que tiene algo", f"totales: {depositos.totales_por_codigo()}")
verificar([p["codigo"] for p in depositos.productos_del_deposito(sur, q="yerba")] == ["Y1"],
          "dentro de un depósito se busca por nombre", "búsqueda en el depósito")

# --------------------------------------------------------------------- #
# Alta de un producto nuevo desde el depósito
# --------------------------------------------------------------------- #
r = depositos.alta_producto(sur, codigo="7790999", nombre="GALLETITAS NUEVAS", precio_venta=1200.0, cantidad=36,
                            categoria="ALMACEN", usuario=QUIEN, operacion="op-alta-0001")
caja = sales.buscar_productos("7790999")
verificar(r["cantidad"] == 36 and caja and caja[0]["precio_venta"] == 1200.0 and stock_local("7790999") == 0,
          "el producto nuevo queda en el sistema (la Caja lo cobra al instante), con stock 0 en el local y la "
          "cantidad en el depósito", f"alta: {r}, caja {caja}")
r = depositos.alta_producto(sur, codigo="7790999", nombre="GALLETITAS NUEVAS", precio_venta=1200.0, cantidad=36,
                            usuario=QUIEN, operacion="op-alta-0001")
verificar(r["repetida"] and en(sur, "7790999") == 36, "el alta reintentada no se duplica", f"alta repetida: {r}")
antes = huella()
e = espera_error(products.ProductoExistenteError, depositos.alta_producto, sur, codigo="Y1", nombre="OTRA",
                 precio_venta=10.0, cantidad=5, usuario=QUIEN)
verificar(isinstance(e, products.ProductoExistenteError) and huella() == antes,
          "dar de alta un código que ya existe no crea nada ni suma al depósito", f"{e!r}")
for precio in (0, -5, float("nan"), "1500"):
    e = espera_error(ValueError, depositos.alta_producto, sur, codigo="NUEVO-X", nombre="X", precio_venta=precio,
                     cantidad=1, usuario=QUIEN)
    verificar(isinstance(e, ValueError), f"un producto a precio {precio!r} no se da de alta (la Caja cobraría eso)",
              f"precio {precio!r}: {e!r}")
e = espera_error(ValueError, depositos.alta_producto, sur, codigo="1", nombre="X", precio_venta=10.0, usuario=QUIEN)
verificar(isinstance(e, ValueError), "el código 1 (artículos sin código de la Caja) no se puede dar de alta", f"{e!r}")

# --------------------------------------------------------------------- #
# La reimportación le cambia el código: el depósito no pierde el stock
# --------------------------------------------------------------------- #
products.crear_producto(codigo="PUG-VIEJO", nombre="PUGLISI CABALLA", precio_venta=3500.0, usuario="test")
depositos.mover(sur, "PUG-VIEJO", accion="sumar", cantidad=8, usuario=QUIEN)
ruta = os.path.join(base, "lista.xlsx")
wb = openpyxl.Workbook()
wb.active.append(["Código", "Nombre", "Precio Venta", "Stock Inicial", "Proveedor"])
wb.active.append(["PUG-NUEVO", "PUGLISI CABALLA", 3600.0, 0, ""])
wb.save(ruta)
actualizacion_precios.aplicar(ruta, usuario="test")
verificar(en(sur, "PUG-NUEVO") == 8 and en(sur, "PUG-VIEJO") is None,
          "si la reimportación le cambia el código a un producto, el depósito sigue teniendo su stock",
          f"cambio de código: nuevo={en(sur, 'PUG-NUEVO')} viejo={en(sur, 'PUG-VIEJO')}")
historial = depositos.movimientos(codigo="PUG-NUEVO")
verificar(len(historial) == 1 and historial[0]["codigo"] == "PUG-VIEJO",
          "el historial lo sigue encontrando con el código nuevo (y guarda el de ese momento)", f"{historial}")

# --------------------------------------------------------------------- #
# Quitar de la lista y eliminar depósitos
# --------------------------------------------------------------------- #
e = espera_error(depositos.DepositoConMercaderiaError, depositos.quitar_del_deposito, sur, "Y1", usuario=QUIEN)
verificar(isinstance(e, depositos.DepositoConMercaderiaError),
          "no se saca de la lista un producto que todavía tiene unidades", f"{e!r}")
r = depositos.quitar_del_deposito(sur, "F1", usuario=QUIEN)
verificar(r["quitado"] and en(sur, "F1") is None, "un producto en 0 se saca de la lista", f"{r}")
antes = huella()
e = espera_error(depositos.DepositoConMercaderiaError, depositos.eliminar_deposito, sur, usuario=QUIEN)
verificar(isinstance(e, depositos.DepositoConMercaderiaError) and e.extra.get("unidades", 0) > 0 and huella() == antes,
          "un depósito con mercadería no se puede eliminar (y dice cuánto tiene)", f"{e!r}")
vacio = depositos.crear_deposito("Galpón Viejo", usuario=QUIEN)["id"]
depositos.mover(vacio, "Y1", accion="corregir", cantidad=0, esperado=0, usuario=QUIEN)
r = depositos.eliminar_deposito(vacio, usuario=QUIEN, operacion="op-elim-0001")
verificar(r["activo"] is False and vacio not in [d["id"] for d in depositos.listar_depositos()],
          "un depósito vacío se elimina y deja de aparecer", f"eliminar: {r}")
r = depositos.eliminar_deposito(vacio, usuario=QUIEN, operacion="op-elim-0001")
verificar(r["repetida"], "eliminar reintentado contesta lo mismo en vez de 'no existe'", f"{r}")
e = espera_error(depositos.DepositoNoExisteError, depositos.mover, vacio, "Y1", accion="sumar", cantidad=1,
                 usuario=QUIEN)
verificar(isinstance(e, depositos.DepositoNoExisteError), "a un depósito eliminado no se le carga nada", f"{e!r}")
nombres = [m["deposito"] for m in depositos.movimientos(deposito_id=vacio)]
verificar(nombres and all(n == "Galpón Viejo" for n in nombres),
          "el historial de un depósito eliminado sigue diciendo de cuál era", f"historial: {nombres}")
verificar(depositos.crear_deposito("Galpón Viejo", usuario=QUIEN)["id"] != vacio,
          "se puede crear uno nuevo con el nombre de uno eliminado", "nombre de uno eliminado")

# --------------------------------------------------------------------- #
# Lo de Leo no exige las tablas nuevas
# --------------------------------------------------------------------- #
db.cerrar_conexion()
vieja = tempfile.mkdtemp(prefix="depositos_vieja_")
os.makedirs(os.path.join(vieja, "database"))
conn = sqlite3.connect(os.path.join(vieja, "database", "stock.db"))
conn.executescript(db._schema_sql().split("-- DEPÓSITOS (app")[0])
conn.close()
paths.set_base_override(vieja)
panel_celular.olvidar_cache_columnas()
estado = panel_celular.estado_base()
verificar(estado["ok"] and panel_celular.columnas_ok() and not depositos.tablas_listas(panel_celular.ruta_base_datos()),
          "con una base sin las tablas del depósito, lo de Leo anda y solo el depósito dice que falta actualizar",
          f"base vieja: {estado}")
db.cerrar_conexion()
paths.set_base_override(base)
verificar(depositos.tablas_listas(os.path.join(base, "database", "stock.db")),
          "con la base al día, las tablas del depósito están", "tablas_listas en la base nueva")

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

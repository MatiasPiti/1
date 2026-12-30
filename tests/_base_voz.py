"""El catálogo inventado de las pruebas de la voz (no es una prueba: no empieza
con test_, así correr_todos.py no lo corre solo).

Son nombres de marcas que hay en cualquier almacén, escritos como en la góndola
("NATURA MAYO 475G."), con precios INVENTADOS. El repo es público: acá no va
nada del catálogo real del cliente.
"""
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

# (nombre, costo con IVA, % de ganancia, rubro). El precio sale de ahí, justo.
CATALOGO = (
    ("NATURA MAYO 118G.", 1000, 40, "ALMACEN"), ("NATURA MAYO 237G.", 2000, 40, "ALMACEN"),
    ("NATURA MAYO 475G.", 3000, 40, "ALMACEN"), ("NATURA MAYO 950G.", 5000, 40, "ALMACEN"),
    ("NATURA MOSTAZA 250G.", 1200, 50, "ALMACEN"), ("NATURA MOSTAZA 500G.", 2200, 50, "ALMACEN"),
    ("NATURA 900ML.", 2500, 30, "ALMACEN"), ("NATURA 1,5L.", 4000, 30, "ALMACEN"),
    ("HELLMANN'S MAYO 237G.", 2400, 40, "ALMACEN"), ("HELLMANN'S MAYO 475G.", 3500, 40, "ALMACEN"),
    ("COCA COLA 500ML.", 1000, 50, "BEBIDAS"), ("COCA COLA 1,5L.", 2000, 50, "BEBIDAS"),
    ("COCA COLA 2,25L.", 2800, 50, "BEBIDAS"), ("COCA COLA ZERO 1,5L.", 2100, 50, "BEBIDAS"),
    ("COCA COLA LATA", 900, 50, "BEBIDAS"), ("SPRITE 1,5L.", 1900, 50, "BEBIDAS"), ("SEVEN UP 1,5L.", 1800, 50, "BEBIDAS"),
    ("FAMILY 30M.", 1500, 30, "LIMPIEZA"), ("FAMILY 60M.", 2600, 30, "LIMPIEZA"), ("FAMILY 90M.", 3600, 30, "LIMPIEZA"),
    ("AYUDIN 1L.", 800, 50, "LIMPIEZA"), ("AYUDIN 2L.", 1400, 50, "LIMPIEZA"),
    ("PLAYADITO 500G.", 2000, 35, "ALMACEN"), ("PLAYADITO 1KG.", 3800, 35, "ALMACEN"),
    ("AXE DEO. BLACK 150ML.", 2000, 45, "PERFUMERIA"), ("DOVE DEO. ORIGINAL 150ML.", 2100, 45, "PERFUMERIA"),
    ("LAYS CLASICAS 85G.", 1300, 40, "SNACK"), ("OREO 118G.", 900, 40, "KIOSCO"), ("PEPAS TRIO 500G.", 1100, 40, "ALMACEN"),
    ("PHILIP MORRIS BOX", 3000, 10, "CIGARRILLOS"), ("PHILIP MORRIS BOX 20", 3200, 10, "CIGARRILLOS"),
    ("CARGA ENCENDEDOR", 700, 60, "KIOSCO"), ("LA PROVIDENCIA AZUCAR 1KG.", 900, 25, "ALMACEN"),
    ("ILOLAY CREMA 200ML.", 1000, 30, "LACTEOS"), ("LA SERENISIMA CREMA 200ML.", 1100, 30, "LACTEOS"),
    ("LV YERBA 500G.", 1800, 35, "ALMACEN"), ("TODDY GALLETITAS 126G.", 1000, 40, "KIOSCO"),
    ("LV TE 25U.", 700, 40, "ALMACEN"), ("GREEN HILLS TE 50U.", 1500, 40, "ALMACEN"), ("KINDER BUENO", 1200, 40, "KIOSCO"),
    ("KINDER CHOCOLATE", 1300, 40, "KIOSCO"), ("BON O BON", 200, 50, "KIOSCO"), ("BON O BON CAJA", 5000, 50, "KIOSCO"),
    ("LC ENSALADA ATUN", 1700, 30, "ALMACEN"), ("DON JAIME RAVIOLES J Y Q", 2600, 30, "CONGELADOS"),
    ("DON JAIME RAVIOLES C Y V", 2500, 30, "CONGELADOS"),
)
# Un producto del local con varios códigos de barras son varios productos en
# Otter: se llaman igual. Los primeros valen todos lo mismo; los otros no.
VARIOS_CODIGOS = (("SAPHIRUS TEXTIL 250ML.", (4000,) * 6), ("QUENTO SNACK MEDIANO", (1000, 1000, 1200)))


def codigo(nombre: str, cual: int = 0) -> str:
    """El código de ese producto en la base de prueba."""
    nombres = [c[0] for c in CATALOGO]
    if nombre in nombres:
        return str(2000 + nombres.index(nombre))
    lugar = [v[0] for v in VARIOS_CODIGOS].index(nombre)
    return str(5000 + 100 * lugar + cual)


def precio(nombre: str) -> float:
    return next(costo * (100 + margen) / 100 for n, costo, margen, _ in CATALOGO if n == nombre)


def armar(tmp: str) -> None:
    from pos_core import db, paths, products
    paths.set_base_override(tmp)
    db.usar_solo_base_existente(None)
    db.cerrar_conexion()
    db.preparar_base()
    for nombre, costo, margen, rubro in CATALOGO:
        products.crear_producto(codigo=codigo(nombre), nombre=nombre, precio_venta=precio(nombre), stock_inicial=0,
                                categoria=rubro, usuario="prueba", costo_sin_iva=round(costo / 1.21, 2), precio_costo=costo,
                                margen=margen)
    for nombre, valores in VARIOS_CODIGOS:
        for i, valor in enumerate(valores):
            products.crear_producto(codigo=codigo(nombre, i), nombre=nombre, precio_venta=valor, stock_inicial=0,
                                    categoria="LIMPIEZA", usuario="prueba")
    products.editar_ficha(codigo=codigo("COCA COLA 1,5L."), nombre="COCA COLA 1,5L.", categoria="BEBIDAS",
                          subrubro="GASEOSAS")
    db.cerrar_conexion()

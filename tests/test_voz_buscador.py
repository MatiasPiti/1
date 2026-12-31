"""Encontrar de qué producto habla Leo, y saber cuándo hay que preguntarle.

Lo que no puede pasar es contestar por OTRO producto. Por eso, además de que
encuentre lo que dijo (con abreviaturas, plurales, medidas dichas de cualquier
forma y marcas mal escuchadas), se cuida que PREGUNTE cuando no alcanza:

- no dijo el tamaño y hay varios;
- dijo solo la clase ("la yerba") y hay de varias marcas;
- la IA eligió uno y la lista dice que otro entra igual de bien.

Y que entienda la respuesta: "la de 475", "la segunda", "la más grande", "no, la
de 950", "ninguna". Lo que no encaja justo no se elige por descarte.
"""
import os
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import _base_voz as V  # noqa: E402

V.armar(tempfile.mkdtemp(prefix="voz_buscador_"))

from pos_core import db, products  # noqa: E402
from pos_core import voz_apodos as ap  # noqa: E402
from pos_core import voz_buscador as vb  # noqa: E402

fallos = []


def verificar(condicion, texto_ok, texto_falla):
    print("OK:" if condicion else "FALLA:", texto_ok if condicion else texto_falla)
    if not condicion:
        fallos.append(texto_falla)


indice = vb.indice_productos()


def entrada(nombre):
    return next(e for e in indice.entradas if e.nombre == nombre)


# --------------------------------------------------------------------- #
# Encontrar
# --------------------------------------------------------------------- #

PRIMERO = [
    ("la mayonesa natura de 475", "NATURA MAYO 475G."),
    ("la natura mayo de cuatrocientos setenta y cinco", "NATURA MAYO 475G."),
    ("mayonesa hellmanns de 237", "HELLMANN'S MAYO 237G."),
    ("la jelmans de 475", "HELLMANN'S MAYO 475G."),           # como lo escribe el celular
    ("la elmans de 475", "HELLMANN'S MAYO 475G."),
    ("la coca de litro y medio", "COCA COLA 1,5L."),
    ("la coca cola zero", "COCA COLA ZERO 1,5L."), ("la coca cola cero", "COCA COLA ZERO 1,5L."),
    ("el desodorante axe", "AXE DEO. BLACK 150ML."),
    ("las papas leis", "LAYS CLASICAS 85G."),
    ("playadito de kilo", "PLAYADITO 1KG."),
    ("playadito de medio kilo", "PLAYADITO 500G."),
    ("la crema de la serenísima", "LA SERENISIMA CREMA 200ML."),
    ("el papel family de noventa metros", "FAMILY 90M."),
    ("la virginia yerba", "LV YERBA 500G."),
    ("azúcar la providencia", "LA PROVIDENCIA AZUCAR 1KG."),
    ("los saphirus textil", "SAPHIRUS TEXTIL 250ML."),
    ("el té green hills", "GREEN HILLS TE 50U."),              # con tilde es la infusión...
    ("cuánto sale un te la virginia", "LV TE 25U."),            # ...y sin tilde, según cómo lo dijo
    ("el kinder bueno", "KINDER BUENO"),
    ("la caja de bon o bon", "BON O BON CAJA"),
    ("ensalada de atún la campagnola", "LC ENSALADA ATUN"),
    ("los ravioles don jaime de jamón y queso", "DON JAIME RAVIOLES J Y Q"),
    ("los ravioles don jaime de carne y verdura", "DON JAIME RAVIOLES C Y V"),
]
mal = [(f, n, [e.nombre for e in indice.candidatas([vb.mencion(f)])[:3]]) for f, n in PRIMERO
       if (indice.candidatas([vb.mencion(f)]) or [None])[0] is not entrada(n)]
verificar(not mal, f"encuentra primero lo que dijo ({len(PRIMERO)} frases)", f"no quedo primero: {mal}")

verificar(len(entrada("SAPHIRUS TEXTIL 250ML.").codigos) == 6,
          "seis codigos con el mismo nombre son un solo producto para la voz",
          f"SAPHIRUS quedo con {len(entrada('SAPHIRUS TEXTIL 250ML.').codigos)} codigos")
vacia = indice.candidatas([vb.mencion("bueno che y entonces te pregunto")])
verificar(vb.mencion("bueno che y entonces qué te queda").vacia, "una frase sin ningun nombre no nombra nada",
          f"trajo {vb.mencion('bueno che y entonces qué te queda')}")
verificar(vb.mencion("cuánto salen tres alfajores toddy").medidas == ()
          and vb.mencion("la salsa de cuatro quesos").medidas == (("", 4.0),)
          and vb.mencion("cuánto salen dos litros de coca").medidas == (("ml", 2000.0),),
          "\"tres alfajores\" es cuantos, no de que tamano", "una cantidad se tomo como medida, o al reves")
varias = indice.candidatas([vb.mencion("la spray de litro y medio"), vb.mencion("la sprite de litro y medio")])
verificar(entrada("SPRITE 1,5L.") in varias[:2], "la segunda lectura del celular tambien cuenta",
          f"sprite no quedo entre las dos primeras: {[e.nombre for e in varias[:4]]}")

# Las abreviaturas: la conocida ("REP.") es "repuesto" y nada más; la que no se
# sabe qué es ("ALIM.") se encuentra por cómo empieza.
otro = vb.Indice([vb._entrada(n) for n in ("GILLETTE REP. 2U.", "H2O SIN GAS. 500ML.", "ALIM. GATO", "VALERIANA REJILLA")])
encuentra = {f: [e.nombre for _, e in otro.puntuar(vb.mencion(f))] for f in
             ("un repasador", "el repuesto", "la gaseosa", "el alimento de gato")}
verificar(encuentra == {"un repasador": [], "el repuesto": ["GILLETTE REP. 2U."], "la gaseosa": [], "el alimento de gato": ["ALIM. GATO"]},
          "una abreviatura no trae cualquier cosa que empiece igual", f"trajo {encuentra}")

# --------------------------------------------------------------------- #
# ¿Alcanza con lo que dijo? Lo decide la PC, no la IA
# --------------------------------------------------------------------- #

MAYOS = ["NATURA MAYO 118G.", "NATURA MAYO 237G.", "NATURA MAYO 475G.", "NATURA MAYO 950G."]
CLARO = [
    ("la mayonesa natura de 475", ["NATURA MAYO 475G."], ["NATURA MAYO 475G."]),
    ("la mayonesa natura", ["NATURA MAYO 475G."], MAYOS),            # la IA eligió una sola: nadie puede saber el tamaño
    ("la mayonesa natura grande", ["NATURA MAYO 475G."], MAYOS),     # "la grande" de cuatro no alcanza
    ("la mayonesa natura más grande", ["NATURA MAYO 475G."], ["NATURA MAYO 950G."]),
    ("la mayonesa natura de medio kilo", ["NATURA MAYO 475G."], ["NATURA MAYO 475G."]),   # casi: lo aclara quien pregunta
    ("la mayonesa natura de 700", ["NATURA MAYO 950G."], MAYOS),                            # ni cerca
    ("la mostaza natura grande", ["NATURA MOSTAZA 500G."], ["NATURA MOSTAZA 500G."]),       # de dos, sí
    ("la coca de litro y medio", ["COCA COLA 1,5L."], ["COCA COLA 1,5L."]),                 # no la zero: eso no lo dijo
    ("la coca zero", ["COCA COLA ZERO 1,5L."], ["COCA COLA ZERO 1,5L."]),
    # La IA eligió la común y la lista tiene una que sí dice "zero": no coinciden, se pregunta.
    ("la coca zero", ["COCA COLA 1,5L."], ["COCA COLA 500ML.", "COCA COLA 1,5L.", "COCA COLA 2,25L.", "COCA COLA ZERO 1,5L."]),
    ("el papel higiénico family", ["FAMILY 90M."], ["FAMILY 30M.", "FAMILY 60M.", "FAMILY 90M."]),
    ("el papel higiénico family de 90", ["FAMILY 90M."], ["FAMILY 90M."]),
    ("los philip morris", ["PHILIP MORRIS BOX"], ["PHILIP MORRIS BOX", "PHILIP MORRIS BOX 20"]),
    ("philip morris box", ["PHILIP MORRIS BOX"], ["PHILIP MORRIS BOX"]),                    # el nombre completo
    ("la crema", ["ILOLAY CREMA 200ML."], ["ILOLAY CREMA 200ML.", "LA SERENISIMA CREMA 200ML."]),
    ("la crema ilolay", ["ILOLAY CREMA 200ML."], ["ILOLAY CREMA 200ML."]),
    ("la lavandina", ["AYUDIN 1L."], ["AYUDIN 1L.", "AYUDIN 2L."]),
    ("la gaseosa de lima limón", ["SPRITE 1,5L."], ["SPRITE 1,5L."]),                       # la entendió por el sentido
]
for frase, elegidas, espero in CLARO:
    quedan = [e.nombre for e in indice.aclarar(vb.mencion(frase), [entrada(n) for n in elegidas])]
    verificar(sorted(quedan) == sorted(espero), f"\"{frase}\": {'claro' if len(espero) == 1 else 'pregunta entre ' + str(len(espero))}",
              f"\"{frase}\" con {elegidas}: quedo {quedan} y tenia que quedar {espero}")

verificar(all(vb.solo_la_clase(vb.mencion(f)) for f in ("la yerba de medio kilo", "el papel higiénico", "las galletitas")),
          "\"la yerba\" dice que es, no cual", "una clase sin marca se tomo como un nombre")
verificar(not any(vb.solo_la_clase(vb.mencion(f)) for f in ("la yerba playadito", "la coca", "natura", "")),
          "con la marca, si dice cual", "una marca se tomo como una clase")

# --------------------------------------------------------------------- #
# La respuesta a "¿cuál?"
# --------------------------------------------------------------------- #

opciones = [entrada(n) for n in MAYOS]
RESPUESTAS = [
    ("la de 475", vb.ELEGIDA, ["NATURA MAYO 475G."]), ("cuatrocientos setenta y cinco", vb.ELEGIDA, ["NATURA MAYO 475G."]),
    ("la segunda", vb.ELEGIDA, ["NATURA MAYO 237G."]), ("la última", vb.ELEGIDA, ["NATURA MAYO 950G."]),
    ("la más grande", vb.ELEGIDA, ["NATURA MAYO 950G."]), ("la más chica", vb.ELEGIDA, ["NATURA MAYO 118G."]),
    ("la grande", vb.SIGUE, ["NATURA MAYO 475G.", "NATURA MAYO 950G."]),       # sigue la duda entre las dos de esa punta
    ("no, la de 950", vb.ELEGIDA, ["NATURA MAYO 950G."]), ("todas", vb.TODAS, MAYOS), ("las cuatro", vb.TODAS, MAYOS),
    ("ninguna", vb.NINGUNA, []), ("no", vb.NINGUNA, []), ("dejalo", vb.NINGUNA, []),
    ("sí", vb.SIGUE, MAYOS),                                                  # ¿sí a cuál?
    ("mejor la de 475", vb.ELEGIDA, ["NATURA MAYO 475G."]), ("poneme la de 237", vb.ELEGIDA, ["NATURA MAYO 237G."]),
    ("la primera no", vb.OTRA_COSA, []), ("la de 700", vb.OTRA_COSA, []),
    ("cuánto vendí hoy", vb.OTRA_COSA, []), ("la hellmanns", vb.OTRA_COSA, []), ("", vb.OTRA_COSA, []),
]
for texto, que, cuales in RESPUESTAS:
    dio, quedan = vb.leer_respuesta(indice, texto, opciones)
    verificar(dio == que and [e.nombre for e in quedan] == cuales, f"contesta \"{texto}\": {que}",
              f"a \"{texto}\" se le entendio {dio} {[e.nombre for e in quedan]}")
una = [entrada("NATURA MAYO 475G.")]
verificar(vb.leer_respuesta(indice, "sí, esa", una) == (vb.ELEGIDA, una) and vb.leer_respuesta(indice, "no", una)[0] == vb.NINGUNA,
          "con una sola opcion alcanza con si o no", "el si o el no a una sola opcion no se entendio")
boxes = [entrada("PHILIP MORRIS BOX"), entrada("PHILIP MORRIS BOX 20")]
verificar(vb.leer_respuesta(indice, "el común", boxes) == (vb.ELEGIDA, boxes[:1]), "\"el comun\" es el que no agrega nada",
          f"\"el comun\" dio {vb.leer_respuesta(indice, 'el común', boxes)}")

# --------------------------------------------------------------------- #
# Los apodos: se aprenden solo si alcanzan para saber cuál es
# --------------------------------------------------------------------- #

APODOS = [
    ("la mayonesa natura grande", "NATURA MAYO 475G.", True), ("la coca grande", "COCA COLA 2,25L.", True),
    ("la lavandina grande", "AYUDIN 2L.", True), ("la mayonesa natura de medio kilo", "NATURA MAYO 475G.", True),
    ("la gaseosa de lima limón", "SPRITE 1,5L.", True),
    ("la natura", "NATURA MAYO 475G.", False),               # la próxima puede querer otra
    ("la natura grande", "NATURA MAYO 950G.", False),        # o el aceite
    ("la mayonesa grande", "NATURA MAYO 950G.", False),      # o la Hellmann's
    ("el papel higiénico family", "FAMILY 90M.", False),     # falta el tamaño
    ("la mayonesa natura grande", "NATURA MAYO 118G.", False),       # "grande" y es la más chica: se confundió
    ("la natura de 475", "NATURA MAYO 475G.", False),        # ya lo dice el nombre
    ("la mayonesa natura más grande", "NATURA MAYO 950G.", False),   # mañana puede haber una más grande
]
for dicho, nombre, aprende in APODOS:
    numero = ap.aprender(indice, vb.mencion(dicho), entrada(nombre), usuario="prueba")
    verificar(bool(numero) == aprende, f"\"{dicho}\" -> {nombre}: {'se recuerda' if aprende else 'se vuelve a preguntar'}",
              f"\"{dicho}\" -> {nombre}: {'no se guardo' if aprende else 'se guardo y no alcanza'}")
    if numero:
        encontrado = ap.buscar(indice, [vb.mencion(dicho)])
        verificar(encontrado == (numero, entrada(nombre)), "   y la proxima vez se usa", f"\"{dicho}\" guardado y no se encontro")
        ap.olvidar(numero)
numero = ap.aprender(indice, vb.mencion("la mayonesa natura grande"), entrada("NATURA MAYO 475G."), usuario="prueba")
verificar(ap.buscar(indice, [vb.mencion("mayo natura grandota")])[1] is entrada("NATURA MAYO 475G."),
          "vale dicho de otra forma parecida", "\"mayo natura grandota\" no encontro el apodo")
verificar(ap.buscar(indice, [vb.mencion("la mayonesa natura chica")]) == (None, None)
          and ap.buscar(indice, [vb.mencion("la mayonesa hellmanns grande")]) == (None, None),
          "y no se usa para otra cosa", "el apodo de la grande salto con otra frase")
otra = ap.aprender(indice, vb.mencion("la mayonesa natura grande"), entrada("NATURA MAYO 950G."), usuario="prueba")
verificar(otra == numero and len(ap.listar()) == 1 and ap.listar()[0]["nombre"] == "NATURA MAYO 950G.",
          "elegir otra cambia el apodo, no suma uno", f"quedaron {ap.listar()}")

# --------------------------------------------------------------------- #
# El celular pega o separa las marcas
# --------------------------------------------------------------------- #

marcas = vb.Indice([vb._entrada(n) for n in (
    "BON O BON OBLEA", "DON SATUR", "RED BULL 355ML.", "BLANCAFLOR 0000", "ROSAMONTE 500G.", "COCA COLA 1,5L.", "QUESABORES",
    "CASINO 40 NAIPES", "COM-PRO DURAZNO S/A", "Q CREMA", "EIGHT", "RISKY DIT", "LA PAULINA QUESO", "GUANTE S", "SAL FINA")])
for dicho, esperado in (("el bonobon", "el bon o bon"), ("Los Bonobónes, ¿a cuánto?", "Los bon o bon, ¿a cuánto?"), ("donsatur", "don satur"),
                        ("un redbul de 355", "un red bull de 355"), ("La Cocacola de litro", "La coca cola de litro"),
                        ("la blanca flor cuatro ceros", "la blancaflor cuatro ceros"), ("Rosa Monte", "rosamonte"),
                        # Y lo que no: lo que ya está bien, y las palabras de preguntar.
                        ("el red bull", "el red bull"), ("la coca cola", "la coca cola"), ("¿qué sabores hay?", "¿qué sabores hay?"),
                        ("casi no queda", "casi no queda"), ("¿a cuánto la compro?", "¿a cuánto la compro?"), ("la crema", "la crema"),
                        ("precio de eight", "precio de eight"), ("los guantes", "los guantes"), ("rosa, monte", "rosa, monte"),
                        ("la mayo liviana", "la mayo liviana"), ("", "")):
    verificar(marcas.como_en_la_lista(dicho) == esperado, f"\"{dicho}\" -> \"{esperado}\"",
              f"\"{dicho}\" quedo \"{marcas.como_en_la_lista(dicho)}\" y no \"{esperado}\"")

# Y si en la lista está de las dos formas, son dos que se escuchan igual: se pregunta.
marcas = vb.Indice([vb._entrada(n) for n in ("SIN CULPA", "SINCULPA", "HELLMANN'S MAYO LIV. 237G.", "MAYOLIVA 237G.")])
for dicho in ("los sin culpa", "el sinculpa"):
    m = vb.mencion(marcas.como_en_la_lista(dicho))
    dio = [e.nombre for e in marcas.aclarar(m, [marcas.puntuar(m)[0][1]])]
    verificar(dio == ["SIN CULPA", "SINCULPA"], f"\"{dicho}\": las dos", f"\"{dicho}\" dio {dio}")
verificar(marcas.entradas[2].palabras != marcas.entradas[3].palabras and "mayo" in marcas.entradas[2].palabras,
          "\"MAYO LIV.\" es mayonesa liviana, y no MAYOLIVA", f"quedo {marcas.entradas[2].palabras}")

# --------------------------------------------------------------------- #
# El índice sigue a la base
# --------------------------------------------------------------------- #

verificar(vb.indice_productos() is indice, "sin cambios de nombre se usa el de memoria", "se rehizo sin que cambiara nada")
products.crear_producto(codigo="9001", nombre="NATURA GIRASOL 5L.", precio_venta=9000, stock_inicial=0, usuario="prueba")
nuevo = vb.indice_productos()
verificar(nuevo is not indice and any(e.nombre == "NATURA GIRASOL 5L." for e in nuevo.entradas),
          "un producto nuevo se encuentra enseguida", "el producto nuevo no aparece")
products.editar_ficha(codigo=V.codigo("NATURA MAYO 950G."), nombre="NATURA MAYONESA 1KG.", categoria="ALMACEN")
verificar(ap.listar()[0]["nombre"] == "NATURA MAYONESA 1KG.", "el apodo sigue al producto aunque le cambien el nombre",
          f"el apodo quedo en {ap.listar()}")
with db.transaction() as conn:
    conn.execute("UPDATE Productos SET activo = 0 WHERE codigo = ?", (V.codigo("NATURA MAYO 950G."),))
verificar(ap.listar() == [] and ap.buscar(vb.indice_productos(), [vb.mencion("la mayonesa natura grande")]) == (None, None),
          "un producto dado de baja no se ofrece ni por el apodo", "el apodo de un producto dado de baja sigue vivo")

# Sin las tablas nuevas (el servicio de stock, que las crea, todavía no arrancó).
with db.transaction() as conn:
    conn.execute("DROP TABLE Voz_Apodos")
indice = vb.indice_productos()
m = vb.mencion("la mostaza natura chica de siempre")
verificar(ap.buscar(indice, [m]) == (None, None) and ap.listar() == [] and ap.olvidar(1) is False
          and ap.aprender(indice, vb.mencion("la mayonesa natura grande"), entrada("NATURA MAYO 475G."), usuario="x") is None,
          "sin las tablas nuevas no recuerda, pero anda", "sin las tablas nuevas la busqueda falla")

print()
print("TODO OK" if not fallos else f"{len(fallos)} FALLAS")
raise SystemExit(1 if fallos else 0)

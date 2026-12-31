"""El idioma de la voz: lo que Leo dice y lo que escucha.

- Una medida se entiende dicha de cualquier forma: "medio kilo", "litro y
  medio", "dos y cuarto", "la de cuatro setenta y cinco".
- Y escrita como esté en la lista: "475G.", "1,5L.", "3OOML." (con la letra O).
- Los números que contesta van en palabras: "4.600" leído por una voz sintética
  puede salir "cuatro punto seiscientos", y ahí lo que se escucha es un precio
  equivocado.
- Un nombre de góndola se dice como lo diría una persona, y nunca queda vacío.
  Un número que es del nombre ("9 DE ORO", la harina "0000", "HEINEKEN 0%") se
  dice en su lugar: es lo que le confirma a Leo de cuál se está hablando.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pos_core import voz_texto as vt  # noqa: E402

fallos = []


def tabla(titulo, funcion, casos):
    """Cada caso: (entrada, lo que tiene que dar)."""
    mal = 0
    for entrada, espero in casos:
        try:
            dio = funcion(*entrada) if isinstance(entrada, tuple) else funcion(entrada)
        except Exception as e:  # noqa: BLE001
            dio = f"{type(e).__name__}: {e}"
        if dio != espero:
            mal += 1
            fallos.append(f"{titulo}: {entrada!r} dio {dio!r} y tenia que dar {espero!r}")
            print("FALLA:", fallos[-1])
    if not mal:
        print(f"OK: {titulo} ({len(casos)} casos)")


G, ML, U, SUELTA = "g", "ml", "u", vt.SUELTA

# --------------------------------------------------------------------- #
# Lo que dice Leo
# --------------------------------------------------------------------- #

tabla("la frase con los numeros en cifras", vt.frase_a_cifras, [
    ("la natura de cuatrocientos setenta y cinco", "la natura de 475"),
    ("la de cuatro setenta y cinco", "la de 475"),
    ("Coca de litro y medio", "coca de 1.5 litro"),
    ("la coca de dos y cuarto", "la coca de 2.25"),
    ("la coca de dos litros y cuarto", "la coca de 2.25 litros"),
    ("medio kilo de yerba", "0.5 kilo de yerba"),
    ("tres cuartos de kilo", "0.75 kilo"),
    ("un kilo y medio", "1.5 kilo"),
    ("uno coma cinco litros", "1.5 litros"),
    ("½ kilo", "0.5 kilo"),
    ("la yerba de kilo", "la yerba de 1 kilo"),
    ("una coca", "una coca"),                         # un artículo no es el número uno
    ("dame una coca de un litro", "dame una coca de 1 litro"),
    ("mil quinientos pesos", "1500 pesos"),
    ("$ 4.600", "4600"),                              # el punto es de miles
    ("la de 2.25", "la de 2.25"),                     # y acá no
    ("medios de pago", "medios de pago"),
    ("media docena de huevos", "6 unidades de huevos"),
    ("la harina cuatro ceros", "la harina 0000"), ("la harina tres cero", "la harina 000"),
    ("el shampoo dos en uno", "el shampoo 2 en 1"),
    ("la coca cola cero", "la coca cola cero"),       # no es un número: es cuál
    ("la coca 0 de litro y medio", "la coca cero de 1.5 litro"),
    ("la cerveza cero por ciento", "la cerveza 0 %"), ("cero coma cinco litros", "0.5 litros"),
    ("la oreo de ciento ochenta y dos coma cinco", "la oreo de 182.5"),
    ("la bolsa de ochenta por ciento diez", "la bolsa de 80 x 110"), ("la bolsa de 80% 10 cm", "la bolsa de 80 x 110 cm"),
    ("el águila setenta por ciento setenta gramos", "el aguila 70 % 70 gramos"),          # y esta no es una bolsa
    ("el secador número cuarenta", "el secador 40"),
    ("", ""),
])


def medidas(texto):
    return vt.separar_medidas(vt.frase_a_cifras(texto))[0]


tabla("medidas dichas", medidas, [
    ("la natura de 475", ((SUELTA, 475.0),)),
    ("la natura de 475 gramos", ((G, 475.0),)),
    ("la yerba de medio kilo", ((G, 500.0),)),
    ("la coca de litro y medio", ((ML, 1500.0),)),
    ("la coca de 2 litros y cuarto", ((ML, 2250.0),)),
    ("el queso de cuarto", ((SUELTA, 250.0),)),
    ("el papel de noventa metros", (("m", 90.0),)),
    ("la lampara de 9 watts", (("w", 9.0),)),
    ("el alcohol setenta por ciento", (("%", 70.0),)),
    ("la bolsa de 45 por 60", (("cm", "45x60"),)),
    ("la mayonesa natura", ()),
    ("la harina tres ceros", ((SUELTA, "000"),)),
    ("la coca cero", ()), ("la heineken cero por ciento", ()),
])
tabla("medidas escritas en la lista", lambda n: vt.separar_medidas(n)[0], [
    ("NATURA MAYO 475G.", ((G, 475.0),)),
    ("COCA COLA 1,5L.", ((ML, 1500.0),)),
    ("ALA 3OOML.", ((ML, 300.0),)),                   # con dos letras O en vez de ceros
    ("AXE 5Og", ((G, 50.0),)),
    ("PAÑALES XG X 24", ((U, 24.0),)),
    ("KNORR CALDO 12U.", ((U, 12.0),)),
    ("OREO", ()),
    ("7 UP", ((SUELTA, 7.0),)),
    ("CEPILLO X 2U.", ((U, 2.0),)),
    ("NATURA X 5LTS.", ((ML, 5000.0),)),
    ("BLANCAFLOR 0000", ((SUELTA, "0000"),)),
    ("AGUILA 70% 70G.", (("%", 70.0), (G, 70.0))),
    ("HEINEKEN 0% LATA", ()),
    ("TOALLITAS DESINF.24U", ((U, 24.0),)), ("PICKLES150G.", ((G, 150.0),)),      # quedó pegado
    ("FERRERO ROCHER T12", ((U, 12.0),)), ("PILAS 9V 1U.", (("v", 9.0), (U, 1.0))),
    ("NIVEA 50FPS. 200G.", (("fps", 50.0), (G, 200.0))), ("DURACELL D2 2U.", ((U, 2.0),)),
    ("PAÑALES M X 8", ((U, 8.0),)),
])
tabla("un nombre de la lista, con los numeros en cifras como la frase", vt.nombre_a_cifras, [
    ("DOS ANCLAS FINA", "2 ANCLAS FINA"), ("FANTOCHE TRES REGIONES", "FANTOCHE 3 REGIONES"), ("Dos Corazones", "2 Corazones"),
    ("NAZAR SECADOR N°40", "NAZAR SECADOR 40"), ("SECADOR Nº 40", "SECADOR 40"), ("NATURA MAYO 475G.", "NATURA MAYO 475G."),
    ("LOS DOS", "LOS DOS"), ("UN TOQUE", "UN TOQUE"),
])
tabla("las palabras de un nombre", lambda n: vt.palabras_del_nombre(vt.separar_medidas(n)[1]), [
    ("NATURA MAYO 475G.", ["natura", "mayo"]), ("BOLSAS AJO/AHU/PIC.", ["bolsas", "ajo", "ahu", "pic"]),
    ("GALLETITAS S/SAL", ["galletitas", "s/", "sal"]), ("RAVIOLES J Y Q", ["ravioles", "jyq"]),
    ("HEINEKEN 0% LATA", ["heineken", "cero", "lata"]), ("COCA COLA 0 1,5L.", ["coca", "cola", "cero"]),
    ("C.M.T SECADOR", ["cmt", "secador"]), ("O.B. 8U.", ["ob"]), ("PAÑALES M X 8", ["pañales", "m"]),
    ("ELEGANTE DH 20M.", ["elegante", "dh"]), ("H20H! 500ML.", ["h2oh"]),
])
tabla("las siglas, como las escriba el celular", lambda f: vt.palabras_del_nombre(vt.separar_medidas(vt.frase_a_cifras(f))[1]), [
    ("k b perfume", ["kb", "perfume"]), ("KB perfume", ["kb", "perfume"]), ("o b de ocho", ["ob", "de"]),
    ("la hache dos o", ["la", "h2o"]), ("la h2o h de medio", ["la", "h2oh", "de"]), ("la coca o b", ["la", "coca", "ob"]),
    ("elegante d h veinte metros", ["elegante", "dh"]), ("ravioles j y q", ["ravioles", "jyq"]),
])


def es_la_misma(dicha, escrita):
    return any(vt.misma_medida(d, e) for d in medidas(dicha) for e in vt.separar_medidas(escrita)[0])


tabla("la medida que dijo contra la que tiene el producto", es_la_misma, [
    (("la de 475", "NATURA MAYO 475G."), True),
    (("la de medio kilo", "NATURA MAYO 475G."), False),        # parecido no es igual: se pregunta
    (("la de medio kilo", "PLAYADITO 500G."), True),
    (("la de uno y medio", "COCA COLA 1,5L."), True),
    (("la de dos veinticinco", "COCA COLA 2,25L."), True),
    (("la de dos y cuarto", "COCA COLA 2250ML."), True),
    (("la de 237", "NATURA MAYO 475G."), False),
    (("la de 500 gramos", "COCA COLA 500ML."), False),          # gramos no son mililitros
    (("la de cinco", "AZUCAR 5KG."), True),
    (("la de 500", "NATURA X 5LTS."), False),                   # "dos veinticinco" son 2,25; 500 no son 5
    (("la de cien", "PLAYADITO 1KG."), False),
    (("la tres ceros", "BLANCAFLOR 000"), True),
    (("la cuatro ceros", "BLANCAFLOR 000"), False),
    (("el ferrero de doce", "FERRERO ROCHER T12"), True), (("el factor cincuenta", "NIVEA 50FPS. 200G."), True),
    (("la pila de nueve voltios", "ENERGIZER 9V 1U."), True), (("la de factor treinta", "NIVEA 50FPS. 200G."), False),
])

# --------------------------------------------------------------------- #
# Lo que escucha
# --------------------------------------------------------------------- #

tabla("la plata en palabras", vt.pesos_en_palabras, [
    (4600, "cuatro mil seiscientos pesos"),
    (1, "un peso"), (0, "cero pesos"), (21, "veintiún pesos"), (31, "treinta y un pesos"),
    (100, "cien pesos"), (101, "ciento un pesos"), (1000, "mil pesos"), (21000, "veintiún mil pesos"),
    (500000, "quinientos mil pesos"),
    (1000000, "un millón de pesos"), (1250000, "un millón doscientos cincuenta mil pesos"),
    (0.5, "cincuenta centavos"), (12.75, "doce pesos con setenta y cinco"),
    (2450.4, "dos mil cuatrocientos cincuenta pesos"),      # arriba de cien, los centavos son ruido
    (2450.6, "dos mil cuatrocientos cincuenta y un pesos"),
    (-300, "menos trescientos pesos"),
])
tabla("porcentajes", vt.porcentaje_en_palabras, [
    (40, "cuarenta por ciento"), (44.63, "cuarenta y cuatro coma seis por ciento"), (10.5, "diez coma cinco por ciento"),
    (0, "cero por ciento"), (21, "veintiuno por ciento"), (-3.2, "menos tres coma dos por ciento"),
])
tabla("cantidades", vt.cantidad_en_palabras, [
    (1, "una unidad"), (2, "dos unidades"), (21, "veintiuna unidades"), (200, "doscientas unidades"), (0, "cero unidades"),
    ((1, "producto", "productos", False), "un producto"), ((31, "producto", "productos", False), "treinta y un productos"),
])
tabla("decimales", vt.numero_en_palabras, [
    (1.05, "uno coma cero cinco"), (2.25, "dos coma veinticinco"), (3.0, "tres"), (-0.001, "cero"),
])
HOY = date(2026, 12, 30)
tabla("fechas", lambda d: vt.fecha_en_palabras(d, HOY), [
    (date(2026, 12, 20), "veinte de diciembre"), (date(2027, 1, 1), "primero de enero"),
    (date(2028, 3, 31), "treinta y uno de marzo de dos mil veintiocho"),
])
tabla("listas", vt.lista_en_palabras, [
    (["a", "b", "c"], "a, b y c"), (["a"], "a"), ([], ""), (["Natura", "Ilolay"], "Natura e Ilolay"),
    ((["siete", "ocho"], "o"), "siete u ocho"), (["pan", "hielo"], "pan y hielo"),
])
tabla("los nombres, dichos", vt.nombre_hablado, [
    ("NATURA MAYO 475G.", "Natura mayonesa, cuatrocientos setenta y cinco gramos"),
    ("NATURA X 5LTS.", "Natura, cinco litros"),                 # la equis es "por": no es del nombre
    ("COCA COLA 1,5L.", "Coca cola, un litro y medio"),
    ("COCA COLA 2,25L.", "Coca cola, dos litros y cuarto"),
    ("AXE DEO. BLACK 150ML.", "Axe desodorante black, ciento cincuenta mililitros"),
    ("DDL SANCOR 400G.", "Dulce de leche sancor, cuatrocientos gramos"),
    ("LV YERBA 500G.", "La Virginia yerba, quinientos gramos"),
    ("JABON ALA", "Jabón ala"),
    ("HEINEKEN 0% LATA", "Heineken cero por ciento lata"),
    ("BIZCOCHOS S/TACC", "Bizcochos sin TACC"),
    ("PLAYADITO 1KG.", "Playadito, un kilo"),
    ("475", "Cuatrocientos setenta y cinco"),
    ("9 DE ORO CLASICO", "Nueve de oro clásico"),
    ("BLANCAFLOR 000", "Blancaflor tres ceros"), ("BLANCAFLOR 0000", "Blancaflor cuatro ceros"),
    ("1882 FERNET 750ML.", "Mil ochocientos ochenta y dos fernet, setecientos cincuenta mililitros"),
    ("GILLETTE MACH 3 REP. 2U.", "Gillette mach tres repuesto, dos unidades"),
    ("AGUILA 70% 70G.", "Aguila setenta por ciento, setenta gramos"),
    ("SECADOR N°40", "Secador número cuarenta"), ("DOS ANCLAS FINA", "Dos anclas fina"), ("DR LEMON 1L.", "Doctor lemon, un litro"),
    ("MERMELADA S/A HIGO", "Mermelada sin azúcar higo"), ("PROTECTORES S/P 40U.", "Protectores sin perfume, cuarenta unidades"),
    ("LEIVA S/SAL", "Leiva sin sal"), ("O.B. 8U.", "O B, ocho unidades"), ("KB PERFUME", "K B perfume"),
    ("H20 1,5 SIN GAS", "H dos O uno coma cinco sin gas"), ("FERRERO ROCHER T12", "Ferrero rocher, doce unidades"),
    ("NIVEA 50FPS. 200G.", "Nivea, factor cincuenta, doscientos gramos"), ("ENERGIZER 9V 1U.", "Energizer, nueve voltios, una unidad"),
])

# --------------------------------------------------------------------- #
# Lo que lee en la pantalla
# --------------------------------------------------------------------- #

tabla("la plata en cifras", vt.pesos_en_cifras, [
    (4600, "$ 4.600"), (2450.5, "$ 2.450,50"), (0, "$ 0"), (None, "$ 0"), (-300, "-$ 300"), (1250000, "$ 1.250.000"),
])
tabla("porcentajes en cifras", vt.porcentaje_en_cifras, [
    (40, "40 %"), (44.63, "44,63 %"), (10.5, "10,5 %"), (0, "0 %"), (100, "100 %"), (-0.001, "0 %"), (12345.67, "12345,67 %"),
])
tabla("cantidades en cifras", vt.cantidad_en_cifras, [
    (1, "1 unidad"), (1200, "1.200 unidades"), (0, "0 unidades"), ((1, "producto", "productos"), "1 producto"),
])
tabla("los nombres, escritos", vt.nombre_en_cifras, [
    ("NATURA MAYO 475G.", "Natura mayonesa, 475 g"),
    ("COCA COLA 1,5L.", "Coca cola, 1,5 L"),
    ("KB PERFUME ROPA", "KB perfume ropa"),                  # para la voz, "K B"
    ("HEINEKEN 0% LATA", "Heineken 0% lata"), ("ALCOHOL 70 % 500ML.", "Alcohol 70%, 500 ml"),
    ("9 DE ORO CLASICO", "9 de oro clásico"), ("BLANCAFLOR 0000", "Blancaflor 0000"),
    ("GILLETTE MACH 3 REP. 2U.", "Gillette mach 3 repuesto, 2 u"), ("COCA COLA 0 1,5L.", "Coca cola 0, 1,5 L"),
    ("O.B. 8U.", "OB, 8 u"), ("H20 1,5 SIN GAS", "H2O 1,5 sin gas"), ("NIVEA 50FPS. 200G.", "Nivea, factor 50, 200 g"),
    ("LV TE 25U.", "La Virginia té, 25 u"),
    ("Mate cocido y té", "Mate cocido y té"),                # lo escribió Leo: queda como lo puso
    ("Yerba Mate 1kg", "Yerba Mate 1kg"),
    ("...", "..."),
])
frase = vt.nombre_en_frase("NATURA MAYO 475G.") + ": sale " + vt.pesos_en_frase(4600)
tabla("la misma frase, de las dos formas", lambda f: f(frase), [
    (vt.para_la_voz, "Natura mayonesa, cuatrocientos setenta y cinco gramos: sale cuatro mil seiscientos pesos"),
    (vt.para_la_pantalla, "Natura mayonesa, 475 g: sale $ 4.600"),
])
tabla("una lista de números, de las dos formas",
      lambda f: f(vt.lista_en_palabras([vt.numero_en_frase(7), vt.medida_en_frase(("g", 8.0))], "o")), [
          (vt.para_la_voz, "Siete u ocho gramos"), (vt.para_la_pantalla, "7 u 8 g"),
      ])
tabla("empezando con un número, de las dos formas", lambda f: f(vt.cantidad_en_frase(2, "producto", "productos", False)), [
    (vt.para_la_voz, "Dos productos"), (vt.para_la_pantalla, "2 productos"),
])
tabla("una fecha, de las dos formas", lambda f: f(vt.fecha_en_frase(date(2028, 3, 31), HOY)), [
    (vt.para_la_voz, "Treinta y uno de marzo de dos mil veintiocho"), (vt.para_la_pantalla, "31 de marzo de 2028"),
])

raros = [n for n in ("...", "-", "/", "%", "A", "1/2", "Ñ", "  X  ") if not vt.nombre_hablado(n).strip()]
if raros:
    fallos.append(f"nombres raros que quedan mudos: {raros}")
    print("FALLA:", fallos[-1])
else:
    print("OK: un nombre raro nunca queda mudo")

# Ningún número se dice con cifras: es lo que la voz leería mal.
con_cifras = [n for n in range(0, 3000, 7) if any(c.isdigit() for c in vt.pesos_en_palabras(n * 13.37))]
if con_cifras:
    fallos.append(f"importes que se dicen con cifras: {con_cifras[:5]}")
    print("FALLA:", fallos[-1])
else:
    print("OK: ningun importe se dice con cifras")

print()
print("TODO OK" if not fallos else f"{len(fallos)} FALLAS")
raise SystemExit(1 if fallos else 0)

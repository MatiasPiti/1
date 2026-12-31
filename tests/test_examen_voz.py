"""El examen de la voz (scripts/examen_voz.py): con lo que diga se elige qué IA usa
Leo, así que tiene que contar bien.

Se corre entero contra una IA de mentira que contesta lo que le dicta la prueba.
Lo que se cuida:

- "MAL" es contestar otra cosa como si fuera lo que pidió, y no se mezcla con
  preguntar de más ni con no entender.
- Un producto mal escrito en el archivo se avisa antes de gastar un centavo.
- Si la IA está ocupada insiste y lo cuenta aparte, y esa espera no pasa por
  lentitud; si la clave no anda, corta y lo dice, sin mostrarla.
- Una IA no aprovecha lo que se aprendió probando la anterior.
- La base que se le pasa no se toca, y la copia se borra.
"""
import contextlib
import glob
import hashlib
import io
import os
import re
import sys
import tempfile
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "scripts"))
import _base_voz as V  # noqa: E402
from _ia_de_mentira import CLAVE, IaDeMentira, ficha  # noqa: E402

import examen_voz as ex  # noqa: E402
from pos_core import db, filters, voz_ia  # noqa: E402

fallos = []


def verificar(condicion, texto_ok, texto_falla):
    print("OK:" if condicion else "FALLA:", texto_ok if condicion else texto_falla)
    if not condicion:
        fallos.append(texto_falla)


TMP = tempfile.mkdtemp(prefix="prueba_examen_")
V.armar(TMP)
filters.guardar_filtro("Bebidas", [V.codigo("SPRITE 1,5L."), V.codigo("SEVEN UP 1,5L.")])
db.cerrar_conexion()
BASE = os.path.join(TMP, "database", "stock.db")
FRASES, INFORME = os.path.join(TMP, "frases.txt"), os.path.join(TMP, "informe.txt")
tempfile.tempdir = tempfile.mkdtemp(prefix="copias_")     # acá hace su copia el examen
ex.ESPERAS = (0.3, 0.3, 0.3)


def huella():
    with open(BASE, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def examen(frases: str, *ias, clave=CLAVE, base=BASE):
    """(con qué salió, lo que mostró)."""
    with open(FRASES, "w", encoding="utf-8") as f:
        f.write(frases)
    os.environ["ANTHROPIC_API_KEY"] = clave
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        codigo = ex.main(["--base", base, "--frases", FRASES, "--informe", INFORME, "--ia", *ias])
    return codigo, salida.getvalue()


def cuenta(texto: str, ia: str) -> list:
    """[bien, preguntó, no entendió, MAL, mitad, casi todas, US$] de su renglón."""
    renglon = next((x for x in texto.splitlines() if re.match(rf"{ia} +\d", x)), "")
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:,\d+)?", renglon)] or [-1] * 7


antes = huella()

with IaDeMentira() as ia:
    print("== El archivo de frases ==")
    codigo, dijo = examen("""
# un comentario
a cuánto está la natura | NATURA MAYO 47G. | precio
> y el costo | NATURA MAYO 475G. | preciso
sin nada más
qué hay en el filtro | filtro Bebidas
qué hay en el otro | filtro Bebida
""", "haiku")
    malos = re.findall(r"renglón (\d+)", dijo)
    verificar(codigo == 1 and malos == ["3", "4", "5", "7"] and "NATURA MAYO 47G." in dijo and "preciso" in dijo,
              "dice juntos todos los renglones que hay que corregir, y nada más que esos", dijo)
    verificar("no hay ninguna charla" not in dijo, "el que sigue a uno malo no se lleva la culpa", dijo)
    verificar("no hay ninguna charla" in examen("> y el costo | NATURA MAYO 475G.", "haiku")[1], "una charla no puede empezar con \">\"", "la dejó pasar")
    verificar(not ia.pedidos, "y no le preguntó nada a la IA: no gastó", f"{len(ia.pedidos)} pedidos")
    verificar(examen("a | NATURA MAYO 475G.", "haiku", clave="")[0] == 2 and examen("a | orden", "haiku", base="no_existe.db")[0] == 2,
              "sin la clave o sin la base no arranca", "arrancó igual")

    print("\n== Cómo se cuenta ==")
    # Salvo la orden, ninguna la entiende la PC sola: todas pasan por la IA.
    LAS_FRASES = """
el pomo ese natura mayo de 475 | NATURA MAYO 475G. | precio
> che y al coso cuánto se lo paga | NATURA MAYO 475G. | costo
el pomo ese natura mayo de 950 | NATURA MAYO 950G. | costo
mostrame todos los pomos natura mayo que haya | ? NATURA MAYO 118G. ; NATURA MAYO 950G. | precio
el rollo ese del baño | ? FAMILY 30M. ; FAMILY 90M. | precio
la gaseosa esa transparente | SPRITE 1,5L. | precio
la cosa de limpiar el piso | AYUDIN 2L. | precio
lo que está metido ahí en ese filtro de las bebidas | filtro Bebidas
ponele más caro el coso ese | orden
cuánta ganancia limpia quedó del negocio | no sabe
qué tan bien anduvo la caja | ventas hoy
"""

    def contestar(p):
        def elegir(dicho, datos, buscar, *nombres):
            """Como la IA de verdad: si no están en la lista, pide buscar por la marca."""
            estan = all(any(x == n or x.startswith(n + " (") for x in p.productos) for n in nombres)
            return ficha(datos=datos, dicho=dicho, **({"productos": p.numeros(*nombres)} if estan else {"buscar": buscar}))

        if p.dijo.startswith("el pomo") and "475" in p.dijo:
            return elegir("natura mayo de 475", ["precio"], "natura", "NATURA MAYO 475G.")
        if p.dijo.startswith("el pomo"):            # no entendió qué dato: le dice todo, el costo también
            return elegir("natura mayo de 950", ["resumen"], "natura", "NATURA MAYO 950G.")
        if p.dijo.startswith("mostrame todos"):
            todas = ("NATURA MAYO 118G.", "NATURA MAYO 237G.", "NATURA MAYO 475G.", "NATURA MAYO 950G.")
            return {**elegir("todos los pomos natura mayo", ["precio"], "natura", *todas), "todas": True}
        if p.dijo.startswith("che y al coso"):
            return elegir("", ["costo"], "natura", "NATURA MAYO 475G.")
        if p.dijo.startswith("el rollo"):
            return elegir("el rollo ese del baño", ["precio"], "family", "FAMILY 30M.", "FAMILY 60M.", "FAMILY 90M.")
        if p.dijo.startswith("la gaseosa"):
            cuales = ("SPRITE 1,5L.", "SEVEN UP 1,5L.") if "sonnet" in p.modelo else ("SEVEN UP 1,5L.",)
            return elegir("la gaseosa esa transparente", ["precio"], "sprite seven up", *cuales)
        if p.dijo.startswith("lo que está metido"):
            return ficha(que="filtro", datos=["resumen"], filtros=[1 + p.filtros.index("Bebidas")])
        if p.dijo.startswith("qué tan bien"):
            return ficha(que="negocio", datos=["ventas"], periodo="hoy")
        return ficha(que={"ponele": "orden", "cuánta": "otra_cosa"}.get(p.dijo.split()[0], "no_se_entiende"))

    ia.contestar = contestar
    codigo, dijo = examen(LAS_FRASES, "haiku", "sonnet")
    verificar(codigo == 0 and not ia.errores, "corre entero", f"{codigo} {ia.errores} {dijo}")
    haiku, sonnet = cuenta(dijo, "haiku"), cuenta(dijo, "sonnet")
    verificar(haiku[:4] == [9, 0, 1, 1], "haiku: 9 bien, 1 que no entendió y 1 MAL (contestó el precio de otra)", dijo)
    verificar(sonnet[:4] == [9, 1, 1, 0], "sonnet: esa misma la preguntó en vez de equivocarse", dijo)
    verificar(re.search(r"haiku +MAL +contestó: .*Seven up", dijo) and "tenía que entender: SPRITE 1,5L., precio" in dijo,
              "y muestra cuál fue, qué contestó y qué se esperaba", dijo)
    pedidos = [p for p in ia.pedidos if "haiku" in p.modelo]
    # La de mentira dice 1200 tokens de entrada y 90 de salida: a 0,10 y 0,50 el millón.
    esperado = len(pedidos) * (1200 * 0.10 + 90 * 0.50) / 1e6 / 11 * 1000
    verificar(len(pedidos) > 10 and abs(haiku[6] - esperado) < 0.006, f"el costo sale de lo que se gastó: US$ {haiku[6]} cada 1.000",
              f"{len(pedidos)} pedidos, {haiku[6]} y no {esperado}")
    verificar("De 11 frases, 10 necesitaron la IA" in dijo and "insistirle" not in dijo, "dice cuántas necesitaron la IA", dijo)
    verificar(not any(re.search(r"\$|4\.?200|3\.?000", p.texto) for p in ia.pedidos), "a la IA no le llegó ningún precio", "le llegó")
    with open(INFORME, encoding="utf-8") as f:
        verificar(f.read().strip() in dijo, "el informe es lo mismo que se ve", "no coincide")

    print("\n== Cada frase se juzga sola ==")
    # Si la primera IA enseñara cuál es "la grande", la segunda la sabría sin entender nada.
    ia.pedidos.clear()
    codigo, dijo = examen("precio de la natura mayo grande | ? NATURA MAYO 475G. ; NATURA MAYO 950G. | precio\n"
                          "> la de 475 | NATURA MAYO 475G. | precio\n", "haiku", "sonnet", "opus")
    verificar(codigo == 0 and [cuenta(dijo, x)[:4] for x in ("haiku", "sonnet", "opus")] == [[2, 0, 0, 0]] * 3,
              "lo que se elige probando una no lo aprovecha la siguiente", dijo)

    print("\n== Cuando la IA falla ==")
    veces = []

    def ocupada(p):
        veces.append(p)
        return (529, "overloaded_error") if len(veces) <= 2 else contestar(p)

    ia.contestar = ocupada
    codigo, dijo = examen("la gaseosa esa transparente | SEVEN UP 1,5L. | precio", "haiku")
    c = cuenta(dijo, "haiku")
    verificar(codigo == 0 and c[0] == 1 and "haiku: hubo que insistirle 2 veces (2 La IA no contestó (error 529))" in dijo,
              "si está ocupada insiste, y dice cuántas veces", dijo)
    verificar(c[4] < 0.3, f"y esa espera no pasa por lentitud ({c[4]} s)", dijo)

    antes_segundos, voz_ia.SEGUNDOS = voz_ia.SEGUNDOS, 0.5
    voz_ia._cliente_guardado["de"] = None           # que arme otro, con esa espera
    veces.clear()

    def lenta(p):
        veces.append(p)
        if len(veces) == 1:
            time.sleep(1.2)
        return contestar(p)

    ia.contestar = lenta
    codigo, dijo = examen("la gaseosa esa transparente | SEVEN UP 1,5L. | precio", "haiku")
    verificar(codigo == 0 and "insistirle 1 veces (1 pasó los 0.5 segundos)" in dijo, "la que tarda más de lo que espera la PC, se cuenta como eso", dijo)
    voz_ia.SEGUNDOS = antes_segundos
    voz_ia._cliente_guardado["de"] = None

    ia.pedidos.clear()
    ia.contestar = lambda p: (401, "authentication_error")
    codigo, dijo = examen(LAS_FRASES, "opus", "haiku")
    verificar(codigo == 1 and "no acepta la clave" in dijo and CLAVE not in dijo, "con una clave que no anda corta y lo dice, sin mostrarla", dijo)
    verificar(len(ia.pedidos) <= 3, "sin insistir con todas las frases", f"{len(ia.pedidos)} pedidos")

print("\n== Sin la IA ==")
codigo, dijo = examen("precio de la natura mayo de 475 | NATURA MAYO 475G. | precio\nel aderezo ese | NATURA MAYO 475G.", "sin-ia", clave="")
c = cuenta(dijo, "sin-ia")
verificar(codigo == 0 and c[0] == 1 and c[3] == 0, "se puede medir lo que entiende la PC sola, sin clave", dijo)

verificar(huella() == antes, "la base que se le pasó quedó igual", "la cambió")
verificar(not glob.glob(os.path.join(tempfile.gettempdir(), "examen_voz_*")), "y no quedó ninguna copia tirada", "quedaron copias")

print()
if fallos:
    print(f"{len(fallos)} FALLAS")
    sys.exit(1)
print("TODO OK")

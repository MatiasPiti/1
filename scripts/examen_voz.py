#!/usr/bin/env python3
"""El examen de la voz: qué IA le entiende mejor a Leo, cuánto tarda y cuánto sale.

Le hace a cada IA las mismas preguntas, con el MISMO código que usa la PC del
local y los nombres de los productos de verdad, y muestra cuántas contestó bien,
en cuántas preguntó, en cuántas se equivocó, los segundos y el costo. Con eso se
elige (`ApiCelular.exe elegir-ia haiku|sonnet|opus`) mirando y no adivinando.

    ANTHROPIC_API_KEY=... python scripts/examen_voz.py --base stock_AAAA-MM-DD.db --frases frases.txt

--base es una copia de la base del local (las de C:\\SistemaDual\\backups\\). No se
toca: se trabaja sobre otra copia, que se borra al terminar. A la IA le llegan las
frases y nombres de productos, nunca un precio ni una venta. CUESTA PLATA (con 60
frases, centavos con Haiku y menos de US$ 2 con Opus). `--ia sin-ia` no gasta nada:
muestra lo que entiende la PC sola.

Las frases van en un archivo aparte, una por renglón. ESE ARCHIVO NO SE SUBE: el
repositorio es público, y ahí están los productos del cliente. Son tres columnas:

    # lo que dice Leo                 | lo que tiene que entender                 | qué dato
    a cuánto está la natura de medio  | NATURA MAYO 475G.                         | precio
    > y el costo                      | NATURA MAYO 475G.                         | costo
    la mayonesa natura                | ? NATURA MAYO 237G. ; NATURA MAYO 475G.   |
    cómo viene el filtro mayonesas    | filtro Mayonesas                          |
    cuánto vendí ayer                 | ventas ayer                               |
    subile 300 a la natura            | orden                                     |
    cuánto gané este año              | no sabe                                   |

- Con ">" adelante sigue la charla del renglón de arriba.
- "?" es que tiene que PREGUNTAR, y ofrecer por lo menos esos productos.
- El producto va escrito como en Otter. Si uno no existe avisa antes de gastar.
- El dato puede faltar: ahí solo se mira el producto.
"""
import argparse
import os
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from statistics import median

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pos_core import db, paths, voz_consultas, voz_ia  # noqa: E402
from pos_core import voz_buscador as vb  # noqa: E402
from pos_core import voz_respuestas as vr  # noqa: E402

# US$ por millón de tokens: (lo que se le manda, lo que contesta). De la lista de
# precios de Anthropic, diciembre de 2026.
PRECIOS = {"haiku": (0.10, 0.50), "sonnet": (2.00, 10.00), "opus": (4.00, 20.00)}
SIN_IA = "sin-ia"
BIEN, PREGUNTO, NO, MAL = "bien", "preguntó", "no entendió", "MAL"
ESPERAS = (15, 30, 60)          # si la IA no contesta (una cuenta nueva tiene poco margen por minuto)


class FraseMala(ValueError):
    """Un renglón del archivo que no se entiende: se avisa antes de gastar."""


@dataclass
class Frase:
    texto: str
    que: str                                        # producto | filtro | preguntar | negocio | orden | no
    entradas: list = field(default_factory=list)    # las que tiene que elegir (u ofrecer)
    dato: str = ""
    periodo: str = ""
    sigue: bool = False


@dataclass
class Nota:
    frase: Frase
    como: str
    detalle: str = ""
    segundos: float = 0.0
    tokens: tuple = (0, 0)
    con_ia: bool = False
    fallas: list = field(default_factory=list)      # las veces que la IA no contestó y hubo que insistir


def _clave(nombre: str) -> str:
    return voz_consultas._clave_de(nombre)


def leer_frases(texto: str, productos: vb.Indice, filtros: vb.Indice) -> list:
    """Las frases del archivo. FraseMala con TODOS los renglones que hay que
    corregir, no de a uno."""
    frases, males, hay_charla = [], [], False

    def buscar(indice, nombre):
        e = indice.por_clave.get(_clave(nombre))
        if e is None:
            raise FraseMala(f"no hay ninguno que se llame «{nombre}»")
        return e

    for n, renglon in enumerate(texto.lstrip("\ufeff").splitlines(), 1):
        if not renglon.strip() or renglon.lstrip().startswith("#"):
            continue
        partes = [p.strip() for p in renglon.split("|")] + ["", ""]
        dicho, espera, dato = partes[0], partes[1], partes[2]
        f = Frase(texto=dicho.lstrip("> ").strip(), que="", dato=dato, sigue=dicho.startswith(">"))
        primera, _, resto = espera.partition(" ")
        try:
            if not f.texto or not espera:
                raise FraseMala("falta la frase o lo que tiene que entender")
            if f.sigue and not hay_charla:
                raise FraseMala("no hay ninguna charla para seguir")
            hay_charla = True
            if espera.startswith("?"):
                f.que = "preguntar"
                f.entradas = [buscar(productos, x.strip()) for x in espera[1:].split(";") if x.strip()]
            elif espera in ("orden", "no sabe"):
                f.que = "orden" if espera == "orden" else "no"
            elif primera == "filtro":
                f.que, f.entradas = "filtro", [buscar(filtros, resto)]
            elif primera in vr.DATOS_NEGOCIO and (not resto or resto in vr.PERIODOS):
                f.que, f.dato, f.periodo = "negocio", primera, resto
            else:
                f.que, f.entradas = "producto", [buscar(productos, espera)]
            if f.que in ("producto", "preguntar") and dato and dato not in vr.DATOS_PRODUCTO:
                raise FraseMala(f"no existe el dato «{dato}»: puede ser {', '.join(vr.DATOS_PRODUCTO)}")
        except FraseMala as e:
            hay_charla = True               # el que sigue no tiene la culpa
            males.append(f"  renglón {n}: {e}")
            continue
        frases.append(f)
    if males:
        raise FraseMala("Hay renglones para corregir:\n" + "\n".join(males))
    if not frases:
        raise FraseMala("El archivo no tiene ninguna frase.")
    return frases


def calificar(f: Frase, r: dict, productos: vb.Indice) -> tuple:
    """(cómo estuvo, qué hizo). MAL es solo contestar otra cosa como si
    fuera la que pidió: es lo único que Leo puede no notar."""
    contexto, abrir = r["contexto"], r["abrir"] or {}
    ofrecidas = [o["codigo"] or o["filtro"] for o in r["opciones"]]

    def es(entrada, valor) -> bool:
        return valor is not None and (_clave(valor) == entrada.clave if entrada.es_filtro else valor in entrada.codigos)

    if r["estado"] == voz_consultas.PREGUNTA:
        hizo = f"preguntó: {r['leer']}"
        if f.que == "preguntar" and all(any(es(e, v) for v in ofrecidas) for e in f.entradas):
            return BIEN, hizo
        if f.que in ("producto", "filtro") and any(es(f.entradas[0], v) for v in ofrecidas):
            return PREGUNTO, hizo
        return NO, hizo
    if r["estado"] in (voz_consultas.NO_ENTENDI, voz_consultas.NO_SE):
        fue_orden = "no los hago por voz" in r["leer"]
        if (f.que == "orden" and fue_orden) or (f.que == "no" and not fue_orden):
            return BIEN, r["leer"]
        return NO, r["leer"]
    # Contestó algo.
    hizo = f"contestó: {r['leer']}"
    if f.que in ("producto", "preguntar") and not abrir and r["mostrar"]:
        # Una lista ("todas las natura"): si están las que esperaba, las tiene a la vista.
        mostradas = {_clave(x["etiqueta"]) for x in r["mostrar"]["renglones"]}
        if all(e.clave in mostradas for e in f.entradas):
            return (BIEN if f.que == "preguntar" else PREGUNTO), hizo
    if f.que == "negocio":
        bien = abrir.get("pantalla") == f.dato and (not f.periodo or contexto.get("periodo") == f.periodo)
    elif f.que == "producto":
        datos = contexto.get("datos") or ()
        dijo_el_dato = f.dato in datos or ("resumen" in datos and f.dato in vr._RESUMEN)
        bien = es(f.entradas[0], abrir.get("codigo")) and (not f.dato or dijo_el_dato)
    elif f.que == "filtro":
        bien = es(f.entradas[0], abrir.get("nombre"))
    else:
        bien = False
    return (BIEN if bien else MAL), hizo


class _Interprete:
    """La IA de esta corrida, por el mismo camino que en el local. Anota lo que
    gastó, y si no contesta espera y prueba de nuevo: eso no dice nada de cómo
    entiende. Se cuenta aparte, porque en el local ahí Leo se queda sin la IA."""

    def __init__(self, ia: str, clave: str):
        self.ia, self.clave = ia, clave
        self.usada, self.perdido, self.tokens, self.fallas = False, 0.0, [0, 0], []

    def __call__(self, texto, alternativas, productos, filtros, *, contexto="", preguntado=()):
        if self.ia == SIN_IA:
            raise voz_ia.IaNoDisponible("sin_clave", "Examen sin la IA.")
        pedido = voz_ia._pedido(texto, alternativas, productos, filtros, contexto, preguntado)
        for espera in (*ESPERAS, None):
            antes = time.monotonic()
            try:
                datos, entrada, salida = voz_ia.preguntar(pedido, self.clave, self.ia)
                break
            except voz_ia.IaNoDisponible as e:
                if e.motivo != "caida" or espera is None:
                    raise
                tardo = time.monotonic() - antes >= voz_ia.SEGUNDOS * 0.95
                self.fallas.append(f"pasó los {voz_ia.SEGUNDOS:g} segundos" if tardo else str(e))
                time.sleep(espera)
                self.perdido += time.monotonic() - antes
        self.usada = True
        self.tokens[0] += entrada
        self.tokens[1] += salida
        return voz_ia.leer_ficha(datos, productos, filtros)


def _charlar(ia: str, clave: str, charla: list, productos: vb.Indice, cortar: threading.Event) -> list:
    notas, contexto = [], None
    try:
        for f in charla:
            if cortar.is_set():
                break
            interprete = _Interprete(ia, clave)
            antes = time.monotonic()
            r = voz_consultas.consultar(f.texto, contexto=contexto, usuario="examen", interprete=interprete)
            segundos = time.monotonic() - antes - interprete.perdido
            contexto = r["contexto"]
            if ia != SIN_IA and r["aviso"] is not None:
                cortar.set()            # sin clave o sin saldo no tiene sentido seguir con las otras
                raise voz_ia.IaNoDisponible(r["aviso"]["motivo"], r["aviso"]["texto"])
            como, detalle = calificar(f, r, productos)
            notas.append(Nota(f, como, detalle, segundos, tuple(interprete.tokens), interprete.usada, interprete.fallas))
        return notas
    finally:
        db.cerrar_conexion()            # en Windows, con la base abierta no se puede borrar la copia


def examinar(ia: str, clave: str, frases: list, productos: vb.Indice, a_la_vez: int = 3) -> list:
    """Las notas de esa IA, en el orden de las frases."""
    charlas = []
    for f in frases:
        if f.sigue:
            charlas[-1].append(f)
        else:
            charlas.append([f])
    cortar = threading.Event()
    with ThreadPoolExecutor(a_la_vez) as ex:
        return [n for notas in ex.map(lambda c: _charlar(ia, clave, c, productos, cortar), charlas) for n in notas]


def _coma(numero: float, decimales: int) -> str:
    return f"{numero:.{decimales}f}".replace(".", ",")


def resumen(por_ia: dict) -> str:
    lineas = [f"{'':8}{'bien':>6}{'preguntó':>10}{'no entendió':>13}{'MAL':>5}   {'segundos*':>16}{'US$ cada 1.000':>17}"]
    for ia, notas in por_ia.items():
        cuantas = {k: sum(n.como == k for n in notas) for k in (BIEN, PREGUNTO, NO, MAL)}
        tardo = sorted(n.segundos for n in notas if n.con_ia) or [0.0]
        casi_todas = tardo[min(len(tardo) - 1, int(len(tardo) * 0.9))]
        p = PRECIOS.get(ia, (0, 0))
        costo = sum(n.tokens[0] * p[0] + n.tokens[1] * p[1] for n in notas) / 1e6 / len(notas) * 1000
        lineas.append(f"{ia:8}{cuantas[BIEN]:>6}{cuantas[PREGUNTO]:>10}{cuantas[NO]:>13}{cuantas[MAL]:>5}   "
                      f"{_coma(median(tardo), 1) + ' / ' + _coma(casi_todas, 1):>16}{_coma(costo, 2):>17}")
    con_ia = [sum(n.con_ia for n in notas) for ia, notas in por_ia.items() if ia != SIN_IA]
    lineas += ["", "* La mitad tardó menos que el primero, y 9 de cada 10 menos que el segundo. Es lo que piensa la",
               "  PC: falta lo que tarda el celular en escuchar y en empezar a hablar."]
    if con_ia:
        lineas.append(f"  De {len(next(iter(por_ia.values())))} frases, {max(con_ia)} necesitaron la IA; las otras las entendió la PC sola.")
    for ia, notas in por_ia.items():
        fallas = Counter(x for n in notas for x in n.fallas)
        if fallas:
            lineas.append(f"  {ia}: hubo que insistirle {sum(fallas.values())} veces (" +
                          ", ".join(f"{cuantas} {que.rstrip('.')}" for que, cuantas in fallas.most_common()) + ")")
    return "\n".join(lineas)


def _esperado(f: Frase) -> str:
    nombres = " ; ".join(e.nombre for e in f.entradas)
    que = {"producto": nombres, "filtro": f"el filtro {nombres}", "preguntar": f"que pregunte entre {nombres}",
           "negocio": " ".join(x for x in (f.dato, f.periodo) if x), "orden": "que es una orden",
           "no": "que no lo sabe"}[f.que]
    return que + (f", {f.dato}" if f.dato and f.que != "negocio" else "")


def detalle(por_ia: dict) -> str:
    lineas = []
    for i, primera in enumerate(next(iter(por_ia.values()))):
        distintas = [(ia, notas[i]) for ia, notas in por_ia.items() if notas[i].como != BIEN]
        if distintas:
            lineas += ["", f"«{primera.frase.texto}»  (tenía que entender: {_esperado(primera.frase)})"]
            lineas += [f"    {ia:8}{n.como:12} {n.detalle}" for ia, n in distintas]
    return "\n".join(lineas) if lineas else "\nTodas contestaron bien todo."


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--base", required=True, help="una copia de la base del local (.db)")
    p.add_argument("--frases", required=True, help="el archivo con las frases")
    p.add_argument("--ia", nargs="+", choices=[SIN_IA, *voz_ia.MODELOS], default=[SIN_IA, *voz_ia.MODELOS])
    p.add_argument("--a-la-vez", type=int, default=3)
    p.add_argument("--informe", help="guardar el resultado también acá")
    a = p.parse_args(argv)

    voz_ia.REINTENTOS = 0           # insiste el examen, y lo cuenta
    clave = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not clave and set(a.ia) != {SIN_IA}:
        print("Falta la clave de la IA, en la variable ANTHROPIC_API_KEY.")
        return 2
    if not os.path.isfile(a.base):
        print(f"No existe la base {a.base}")
        return 2
    tmp = tempfile.mkdtemp(prefix="examen_voz_")
    try:
        os.makedirs(os.path.join(tmp, "database"))
        shutil.copy(a.base, os.path.join(tmp, "database", "stock.db"))
        paths.set_base_override(tmp)
        db.preparar_base()
        # Cada frase se juzga sola: sin esa tabla no se aprende cómo llama a cada
        # producto, que ayudaría a la IA que se prueba después.
        db.get_connection().execute("DROP TABLE Voz_Apodos")
        productos, filtros = vb.indice_productos(), vb.indice_filtros()
        with open(a.frases, encoding="utf-8") as f:
            frases = leer_frases(f.read(), productos, filtros)
        titulo = f"EXAMEN DE LA VOZ: {len(frases)} frases, {len(productos.entradas)} nombres de productos"
        print(titulo, flush=True)
        por_ia = {}
        for ia in a.ia:
            print(f"  {ia}...", flush=True)
            por_ia[ia] = examinar(ia, clave, frases, productos, a.a_la_vez)
        texto = "\n".join([titulo, "", resumen(por_ia), "", "LO QUE NO SALIÓ COMO SE ESPERABA", detalle(por_ia), ""])
        print("\n" + texto)
        if a.informe:
            with open(a.informe, "w", encoding="utf-8") as f:
                f.write(texto)
        return 0
    except (FraseMala, voz_ia.IaNoDisponible, OSError) as e:
        print(e)
        return 1
    finally:
        db.cerrar_conexion()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

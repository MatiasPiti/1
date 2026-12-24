"""Formato de números para el panel de escritorio, igual que la app del
celular: plata con el símbolo adelante y punto de miles ("$ 2.500",
"$ 285,56"), porcentajes con coma ("10,5 %"). Sin tkinter, para poder
probarlo sin pantalla."""

import math
import re

_MILES = re.compile(r"^-?\d{1,3}(\.\d{3})+$")


def leer_numero(texto: str):
    """Acepta "2500", "2.500", "2500,50", "2.500,50" y "2500.50".
    Vacío -> None. Si no es un número, ValueError."""
    t = (texto or "").strip().replace("$", "").replace("%", "").replace(" ", "")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    elif _MILES.match(t):
        t = t.replace(".", "")  # "2.500" = dos mil quinientos, no 2,5
    valor = float(t)
    if not math.isfinite(valor):
        raise ValueError(texto)
    return valor


def _con_puntos(texto: str) -> str:
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def plata(valor: float) -> str:
    """$ 2.500 / $ 285,56 / -$ 50."""
    signo = "-" if valor < 0 else ""
    valor = round(abs(valor), 2)
    texto = f"{valor:,.0f}" if valor == int(valor) else f"{valor:,.2f}"
    return f"{signo}$ {_con_puntos(texto)}"


def numero_editable(valor: float) -> str:
    """Para precargar un campo: "2500", "285,56", "10,5" (sin miles)."""
    valor = round(valor, 2)
    if valor == int(valor):
        return str(int(valor))
    return f"{valor:.2f}".rstrip("0").replace(".", ",")


def porcentaje(valor: float) -> str:
    """21 % / 10,5 %."""
    return f"{numero_editable(valor)} %"

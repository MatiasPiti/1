"""Formato de números del panel de escritorio (igual que la app del celular)."""

import pytest

from apps.master_dueno.formato import leer_numero, numero_editable, plata, porcentaje


@pytest.mark.parametrize("texto, valor", [
    ("2500", 2500), ("2.500", 2500), ("2500,50", 2500.5), ("2.500,50", 2500.5), ("2500.50", 2500.5),
    ("$ 285,56", 285.56), ("10,5", 10.5), ("-5", -5), ("", None), ("  ", None),
])
def test_leer_numero(texto, valor):
    assert leer_numero(texto) == valor


@pytest.mark.parametrize("texto", ["abc", "nan", "inf", "1,2,3"])
def test_leer_numero_invalido(texto):
    with pytest.raises(ValueError):
        leer_numero(texto)


def test_formatos():
    assert plata(2500) == "$ 2.500"
    assert plata(285.56) == "$ 285,56"
    assert plata(2479.34) == "$ 2.479,34"
    assert plata(-50) == "-$ 50"
    assert numero_editable(2500) == "2500" and numero_editable(285.56) == "285,56"
    assert numero_editable(10.5) == "10,5"
    assert porcentaje(21) == "21 %" and porcentaje(10.5) == "10,5 %"

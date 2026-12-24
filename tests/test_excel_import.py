import json

import pytest

from pos_core import excel_import, sync_export
from pos_core.db import get_connection, transaction

# Los productos del fixture nacen con sincronizado = 1 (DEFAULT del schema):
# es el caso de un producto que ya viajó en una exportación anterior.
CODIGOS = ("7790001", "7790002", "7790003")


@pytest.fixture
def planilla(base):
    """CSV que actualiza un producto existente (precio 2500 -> 2700) y da
    de alta uno nuevo."""
    ruta = base / "carga.csv"
    ruta.write_text(
        "Código,Nombre,Precio Venta,Stock Inicial,Proveedor\n"
        "7790001,Yerba Mate 1kg,2700,0,Playadito SA\n"
        "7790099,Mate Cocido x25,1500,10,Taragüí\n",
        encoding="utf-8",
    )
    return str(ruta)


def _fila(codigo):
    return get_connection().execute(
        "SELECT precio_venta, proveedor, sincronizado FROM Productos WHERE codigo = ?",
        (codigo,)).fetchone()


def _banderas():
    return {c: _fila(c)["sincronizado"] for c in CODIGOS}


def _productos_exportados(ruta):
    with open(ruta, encoding="utf-8") as f:
        return {p["codigo"]: p for p in json.load(f)["productos"]}


def test_actualizar_desde_excel_en_usb_dueno_queda_pendiente_y_se_exporta(planilla):
    r = excel_import.cargar_masivo(planilla, usuario="test", origen="USB_DUENO")
    assert r == {"creados": 1, "actualizados": 1, "errores": []}
    assert _banderas() == {"7790001": 0, "7790002": 1, "7790003": 1}
    assert _fila("7790099")["sincronizado"] == 0

    exportados = _productos_exportados(sync_export.exportar_dueno())
    assert set(exportados) == {"7790001", "7790099"}
    assert exportados["7790001"]["precio_venta"] == 2700
    assert exportados["7790001"]["proveedor"] == "Playadito SA"

    # ya exportados: la próxima exportación no los repite
    assert _productos_exportados(sync_export.exportar_dueno()) == {}


@pytest.mark.parametrize("bandera", [0, 1])
@pytest.mark.parametrize("origen", [{"origen": "MAESTRO"}, {}], ids=["MAESTRO", "default"])
def test_en_el_maestro_actualizar_desde_excel_no_toca_la_bandera(planilla, bandera, origen):
    with transaction() as conn:
        conn.execute("UPDATE Productos SET sincronizado = ?", (bandera,))
    r = excel_import.cargar_masivo(planilla, usuario="test", **origen)
    assert r == {"creados": 1, "actualizados": 1, "errores": []}
    assert _fila("7790001")["precio_venta"] == 2700
    assert _banderas() == dict.fromkeys(CODIGOS, bandera)
    assert _fila("7790099")["sincronizado"] == 1  # alta en el Maestro: nada que exportar

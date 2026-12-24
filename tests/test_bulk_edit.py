import json
import math

import pytest

from pos_core import bulk_edit, reconciliation, sync_export
from pos_core.bulk_edit import PRECIO_MAX, calcular_nuevo_precio, redondear_a_centena_superior
from pos_core.db import get_connection, init_db, transaction


def test_regla_del_negocio_2500_mas_3_por_ciento_da_2600():
    assert calcular_nuevo_precio(2500, porcentaje=3) == 2600


def test_redondeo_siempre_hacia_arriba_y_respeta_multiplos():
    assert redondear_a_centena_superior(2501) == 2600
    assert redondear_a_centena_superior(2600) == 2600


def test_sin_redondeo_y_nunca_negativo():
    assert calcular_nuevo_precio(1000, monto_fijo=55.5, redondear=False) == 1055.5
    assert calcular_nuevo_precio(100, monto_fijo=-500) == 0


# ---------------------------- límites de precio ---------------------------- #

def _precio_y_version(codigo):
    r = get_connection().execute(
        "SELECT precio_venta, version FROM Productos WHERE codigo = ?", (codigo,)).fetchone()
    return r["precio_venta"], r["version"]


@pytest.mark.parametrize("kwargs", [
    {"precio_actual": math.inf, "porcentaje": 3},
    {"precio_actual": math.nan, "porcentaje": 3},
    {"precio_actual": 100, "porcentaje": math.nan},
    {"precio_actual": 100, "monto_fijo": math.inf, "redondear": False},
    {"precio_actual": 100, "monto_fijo": -math.inf},
    {"precio_actual": 0, "porcentaje": math.inf},
    {"precio_actual": PRECIO_MAX, "porcentaje": 1},
    {"precio_actual": 100, "monto_fijo": 1e300, "redondear": False},
])
def test_calcular_rechaza_precios_no_finitos_o_enormes(kwargs):
    precio = kwargs.pop("precio_actual")
    with pytest.raises(ValueError):
        calcular_nuevo_precio(precio, **kwargs)


def test_calcular_acepta_hasta_el_maximo():
    assert calcular_nuevo_precio(PRECIO_MAX - 100, monto_fijo=100) == PRECIO_MAX


@pytest.mark.parametrize("precio", [math.inf, -math.inf, math.nan, -1, PRECIO_MAX + 1, 1e300])
def test_fijar_precio_rechaza_invalidos(base, precio):
    antes = _precio_y_version("7790001")
    with pytest.raises(ValueError):
        bulk_edit.fijar_precio("7790001", precio, usuario="test")
    assert _precio_y_version("7790001") == antes


def test_fijar_precio_acepta_el_maximo(base):
    r = bulk_edit.fijar_precio("7790001", PRECIO_MAX, usuario="test")
    assert r["precio_nuevo"] == PRECIO_MAX
    assert _precio_y_version("7790001")[0] == PRECIO_MAX


def test_ajuste_masivo_no_aplica_a_medias(base):
    bulk_edit.fijar_precio("7790003", PRECIO_MAX * 0.6, usuario="test")
    codigos = ["7790001", "7790002", "7790003"]  # el inválido al final
    antes = {c: _precio_y_version(c) for c in codigos}
    with pytest.raises(ValueError, match="7790003"):
        bulk_edit.aplicar_ajuste_masivo(codigos, porcentaje=100, usuario="test")
    assert {c: _precio_y_version(c) for c in codigos} == antes


def test_ajuste_masivo_valido_sigue_informando_no_encontrados(base):
    r = bulk_edit.aplicar_ajuste_masivo(["7790001", "NOEXISTE"], porcentaje=3, usuario="test")
    assert r == [
        {"codigo": "7790001", "ok": True, "precio_anterior": 2500, "precio_nuevo": 2600},
        {"codigo": "NOEXISTE", "ok": False, "error": "no encontrado"},
    ]
    assert _precio_y_version("7790001")[0] == 2600


# ------------------- sincronización de precios (USB Dueño) ------------------- #
# Los productos del fixture nacen con sincronizado = 1 (DEFAULT del schema):
# es el caso de un producto que ya viajó en una exportación anterior.

CODIGOS = ("7790001", "7790002", "7790003")


def _banderas():
    return {c: get_connection().execute(
        "SELECT sincronizado FROM Productos WHERE codigo = ?", (c,)).fetchone()["sincronizado"]
        for c in CODIGOS}


def _productos_exportados(ruta):
    with open(ruta, encoding="utf-8") as f:
        return {p["codigo"]: p for p in json.load(f)["productos"]}


def test_ajuste_masivo_en_usb_dueno_queda_pendiente_y_se_exporta(base):
    r = bulk_edit.aplicar_ajuste_masivo(["7790001", "7790002"], porcentaje=3,
                                        usuario="test", origen="USB_DUENO")
    assert [x["precio_nuevo"] for x in r] == [2600, 4500]  # 4429 -> centena superior
    assert _banderas() == {"7790001": 0, "7790002": 0, "7790003": 1}

    exportados = _productos_exportados(sync_export.exportar_dueno())
    assert set(exportados) == {"7790001", "7790002"}
    assert exportados["7790001"]["precio_venta"] == 2600
    assert exportados["7790002"]["precio_venta"] == 4500

    # ya exportados: quedan marcados y la próxima exportación no los repite
    assert _banderas() == dict.fromkeys(CODIGOS, 1)
    assert _productos_exportados(sync_export.exportar_dueno()) == {}


def test_fijar_precio_en_usb_dueno_queda_pendiente_y_se_exporta(base):
    bulk_edit.fijar_precio("7790003", 1234.5, usuario="test", origen="USB_DUENO")
    assert _banderas() == {"7790001": 1, "7790002": 1, "7790003": 0}
    exportados = _productos_exportados(sync_export.exportar_dueno())
    assert set(exportados) == {"7790003"}
    assert exportados["7790003"]["precio_venta"] == 1234.5


@pytest.mark.parametrize("bandera", [0, 1])
@pytest.mark.parametrize("origen", [{"origen": "MAESTRO"}, {}], ids=["MAESTRO", "default"])
def test_en_el_maestro_los_precios_no_tocan_la_bandera(base, bandera, origen):
    with transaction() as conn:
        conn.execute("UPDATE Productos SET sincronizado = ?", (bandera,))
    bulk_edit.aplicar_ajuste_masivo(["7790001"], porcentaje=3, usuario="test", **origen)
    bulk_edit.fijar_precio("7790002", 5000, usuario="test", **origen)
    assert _precio_y_version("7790001")[0] == 2600
    assert _precio_y_version("7790002")[0] == 5000
    assert _banderas() == dict.fromkeys(CODIGOS, bandera)


def test_cambio_de_precio_en_usb_dueno_llega_al_maestro(base, monkeypatch):
    """Ida y vuelta completa: el USB Dueño tiene una copia ya sincronizada
    del catálogo, cambia un precio, exporta y el Maestro lo concilia."""
    columnas = "uuid_unico, codigo, nombre, precio_venta, stock, actualizado_en"
    catalogo = [tuple(r) for r in get_connection().execute(f"SELECT {columnas} FROM Productos")]

    usb = base / "usb_dueno"
    monkeypatch.setenv("SISTEMA_DUAL_BASE", str(usb))
    init_db()
    with transaction() as conn:
        conn.executemany(f"INSERT INTO Productos ({columnas}, origen, sincronizado) "
                         f"VALUES (?,?,?,?,?,?,'MAESTRO',1)", catalogo)
    bulk_edit.aplicar_ajuste_masivo(["7790001"], porcentaje=3, usuario="test", origen="USB_DUENO")
    ruta = sync_export.exportar_dueno()

    monkeypatch.setenv("SISTEMA_DUAL_BASE", str(base))
    analisis = reconciliation.analizar_export_dueno(ruta)
    assert analisis.precios_actualizados == 1
    assert _precio_y_version("7790001")[0] == 2500  # el dry-run no escribe
    resumen = reconciliation.aplicar_export_dueno(ruta, usuario_dev="test")
    assert resumen.precios_actualizados == 1 and resumen.errores == []
    assert _precio_y_version("7790001")[0] == 2600
    assert _precio_y_version("7790002")[0] == 4300

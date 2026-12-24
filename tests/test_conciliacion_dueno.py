"""Ida y vuelta USB Dueño -> Maestro de productos que NACEN en el USB.

El Maestro es la instalación del fixture `base`; el USB Dueño es otra
instalación con su propia stock.db en `base/usb_dueno`. Se pasa de una a
otra cambiando SISTEMA_DUAL_BASE, igual que cuando se enchufa el pendrive.
"""

import json

import pytest

from pos_core import excel_import, reconciliation, stock_service, sync_export
from pos_core.db import get_connection, init_db

# Stock de los productos del fixture en el Maestro: no los toca nadie.
MAESTRO_INTACTO = {"7790001": 20, "7790002": 3, "7790003": 50}


def _usar(monkeypatch, carpeta):
    monkeypatch.setenv("SISTEMA_DUAL_BASE", str(carpeta))


@pytest.fixture
def usb(base, monkeypatch):
    """USB Dueño con la base vacía, como queda al ejecutarlo por primera vez."""
    carpeta = base / "usb_dueno"
    _usar(monkeypatch, carpeta)
    init_db()
    _usar(monkeypatch, base)
    return carpeta


def _cargar_excel(carpeta, filas):
    ruta = carpeta / "alta.csv"
    ruta.write_text("Código,Nombre,Precio Venta,Stock Inicial\n" + "".join(f"{f}\n" for f in filas),
                    encoding="utf-8")
    r = excel_import.cargar_masivo(str(ruta), usuario="dueño", origen="USB_DUENO")
    assert r["errores"] == []


def _stock(codigo):
    fila = get_connection().execute("SELECT stock FROM Productos WHERE codigo = ?", (codigo,)).fetchone()
    return None if fila is None else fila["stock"]


def _contar(tabla, codigo):
    columna = "codigo" if tabla == "Productos" else "producto_codigo"
    return get_connection().execute(
        f"SELECT COUNT(*) FROM {tabla} WHERE {columna} = ?", (codigo,)).fetchone()[0]


def _stocks_del_maestro():
    return {c: _stock(c) for c in MAESTRO_INTACTO}


def test_producto_nuevo_por_excel_llega_al_maestro_con_el_mismo_stock(base, usb, monkeypatch):
    _usar(monkeypatch, usb)
    _cargar_excel(usb, ["X1,Nuevo,100,10"])
    uuid_usb = get_connection().execute(
        "SELECT uuid_unico FROM Productos WHERE codigo = 'X1'").fetchone()[0]
    assert _stock("X1") == 10
    ruta = sync_export.exportar_dueno()

    _usar(monkeypatch, base)
    analisis = reconciliation.analizar_export_dueno(ruta)
    assert analisis.productos_nuevos == 1
    assert analisis.movimientos_aplicados == 1
    assert analisis.errores == []
    assert any("X1" in d and "lo llevan a 10" in d for d in analisis.detalle)
    assert _stock("X1") is None  # el dry-run no escribe

    resumen = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert resumen.errores == []
    assert resumen.productos_nuevos == 1 and resumen.movimientos_aplicados == 1
    assert _stock("X1") == 10
    fila = get_connection().execute(
        "SELECT uuid_unico, origen FROM Productos WHERE codigo = 'X1'").fetchone()
    assert tuple(fila) == (uuid_usb, "USB_DUENO")
    movs = get_connection().execute(
        "SELECT tipo, cantidad, stock_resultante FROM Movimientos_Stock WHERE producto_codigo = 'X1'"
    ).fetchall()
    assert [tuple(m) for m in movs] == [("ENTRADA_EXCEL", 10, 10)]
    assert _stocks_del_maestro() == MAESTRO_INTACTO


def test_producto_nuevo_con_movimientos_posteriores(base, usb, monkeypatch):
    """El stock del JSON (12) ya incluye la entrada y la salida a mano: el
    Maestro lo reconstruye reproduciendo los tres movimientos en orden."""
    _usar(monkeypatch, usb)
    _cargar_excel(usb, ["X1,Nuevo,100,10"])
    stock_service.sumar_stock_manual("X1", 5, usuario="dueño", origen="USB_DUENO")
    stock_service.restar_stock_manual("X1", 3, usuario="dueño", origen="USB_DUENO")
    assert _stock("X1") == 12
    ruta = sync_export.exportar_dueno()

    _usar(monkeypatch, base)
    analisis = reconciliation.analizar_export_dueno(ruta)
    assert (analisis.productos_nuevos, analisis.movimientos_aplicados, analisis.errores) == (1, 3, [])

    resumen = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert resumen.errores == []
    assert _stock("X1") == 12
    resultantes = [r[0] for r in get_connection().execute(
        "SELECT stock_resultante FROM Movimientos_Stock WHERE producto_codigo = 'X1' ORDER BY id")]
    assert resultantes == [10, 15, 12]


def test_conciliar_el_mismo_json_dos_veces_no_duplica_nada(base, usb, monkeypatch):
    _usar(monkeypatch, usb)
    _cargar_excel(usb, ["X1,Nuevo,100,10", "X2,Otro,250,4"])
    stock_service.restar_stock_manual("X2", 1, usuario="dueño", origen="USB_DUENO")
    ruta = sync_export.exportar_dueno()

    _usar(monkeypatch, base)
    primero = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert primero.errores == []
    assert (primero.productos_nuevos, primero.movimientos_aplicados) == (2, 3)

    # el dry-run de un JSON ya aplicado no anuncia nada nuevo
    analisis = reconciliation.analizar_export_dueno(ruta)
    assert (analisis.productos_nuevos, analisis.movimientos_aplicados,
            analisis.movimientos_omitidos_duplicados) == (0, 0, 3)

    segundo = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert segundo.errores == []
    assert (segundo.productos_nuevos, segundo.movimientos_aplicados, segundo.precios_actualizados,
            segundo.movimientos_omitidos_duplicados) == (0, 0, 0, 3)
    assert (_stock("X1"), _stock("X2")) == (10, 3)
    assert (_contar("Productos", "X1"), _contar("Productos", "X2")) == (1, 1)
    assert (_contar("Movimientos_Stock", "X1"), _contar("Movimientos_Stock", "X2")) == (1, 2)
    assert _stocks_del_maestro() == MAESTRO_INTACTO


def test_producto_nuevo_con_stock_cero_entra_con_cero(base, usb, monkeypatch):
    _usar(monkeypatch, usb)
    _cargar_excel(usb, ["X1,Nuevo,100,0"])
    ruta = sync_export.exportar_dueno()

    _usar(monkeypatch, base)
    assert reconciliation.analizar_export_dueno(ruta).errores == []
    resumen = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert resumen.errores == [] and resumen.productos_nuevos == 1
    assert _stock("X1") == 0


def _sin_movimientos(ruta):
    """Simula un JSON que trae el producto pero no sus movimientos (editado
    a mano o de otra versión): el código actual no genera algo así."""
    with open(ruta, encoding="utf-8") as f:
        data = json.load(f)
    data["movimientos_stock"] = []
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(data, f)


def test_stock_que_ningun_movimiento_respalda_no_se_copia_y_se_avisa(base, usb, monkeypatch):
    _usar(monkeypatch, usb)
    _cargar_excel(usb, ["X1,Nuevo,100,7"])
    ruta = sync_export.exportar_dueno()
    _sin_movimientos(ruta)

    _usar(monkeypatch, base)
    analisis = reconciliation.analizar_export_dueno(ruta)
    assert analisis.productos_nuevos == 1
    assert len(analisis.errores) == 1
    assert "X1" in analisis.errores[0] and "stock 7" in analisis.errores[0]

    resumen = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert resumen.productos_nuevos == 1
    assert resumen.errores == analisis.errores
    assert _stock("X1") == 0
    assert _contar("Movimientos_Stock", "X1") == 0


# ------------------- carga del catálogo en el USB (regla 5) ------------------- #

def _cargar_catalogo_del_maestro_y_un_alta(base, usb, monkeypatch):
    """Como pide el README (C.3): al USB vacío se le carga por Excel la lista
    del Maestro con el stock de ese día, más un producto que no existe en el
    Maestro. Después el dueño mueve stock desde el USB."""
    _usar(monkeypatch, base)
    catalogo = [f"{r['codigo']},{r['nombre']},{r['precio_venta']},{r['stock']}"
                for r in get_connection().execute(
                    "SELECT codigo, nombre, precio_venta, stock FROM Productos ORDER BY codigo")]
    _usar(monkeypatch, usb)
    _cargar_excel(usb, catalogo + ["X1,Nuevo,100,10"])
    stock_service.restar_stock_manual("7790001", 3, usuario="dueño", origen="USB_DUENO")
    stock_service.sumar_stock_manual("7790002", 5, usuario="dueño", origen="USB_DUENO")
    ruta = sync_export.exportar_dueno()
    _usar(monkeypatch, base)
    return ruta


def test_la_carga_del_catalogo_en_el_usb_no_suma_stock_en_el_maestro(base, usb, monkeypatch):
    ruta = _cargar_catalogo_del_maestro_y_un_alta(base, usb, monkeypatch)
    # mientras el USB estaba afuera, en el Maestro se dieron de baja 2
    stock_service.restar_stock_manual("7790001", 2, usuario="dueño")

    analisis = reconciliation.analizar_export_dueno(ruta)
    assert analisis.errores == []
    assert analisis.productos_nuevos == 1
    assert analisis.movimientos_omitidos_carga_catalogo == 3
    assert analisis.movimientos_aplicados == 3  # alta de X1 + la baja y la entrada a mano

    resumen = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert resumen.errores == []
    assert (resumen.productos_nuevos, resumen.movimientos_aplicados,
            resumen.movimientos_omitidos_carga_catalogo) == (1, 3, 3)
    # solo los deltas reales: 20 - 2 (Maestro) - 3 (USB), 3 + 5, 50 sin tocar
    assert _stocks_del_maestro() == {"7790001": 15, "7790002": 8, "7790003": 50}
    assert _stock("X1") == 10
    excel = [r[0] for r in get_connection().execute(
        "SELECT producto_codigo FROM Movimientos_Stock WHERE tipo = 'ENTRADA_EXCEL'")]
    assert excel == ["X1"]


def test_la_carga_del_catalogo_conciliada_dos_veces_tampoco_suma(base, usb, monkeypatch):
    ruta = _cargar_catalogo_del_maestro_y_un_alta(base, usb, monkeypatch)
    reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    despues_del_primero = _stocks_del_maestro()

    segundo = reconciliation.aplicar_export_dueno(ruta, usuario_dev="dev")
    assert segundo.errores == []
    assert (segundo.productos_nuevos, segundo.movimientos_aplicados,
            segundo.movimientos_omitidos_duplicados, segundo.movimientos_omitidos_carga_catalogo) == (0, 0, 3, 3)
    assert _stocks_del_maestro() == despues_del_primero == {"7790001": 17, "7790002": 8, "7790003": 50}
    assert _stock("X1") == 10

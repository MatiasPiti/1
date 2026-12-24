"""Costos (costo sin IVA, IVA, ganancia) y alta de productos
(pos_core/costos.py). Usan la instalación aislada de conftest.py:
7790001 Yerba (precio 2500, stock 20), 7790002 Café (4300, stock 3),
7790003 Oreo (980, stock 50), todos sin costo cargado."""

import json
import math
import sqlite3

import pytest

from pos_core import costos, reconciliation, stock_service
from pos_core.bulk_edit import PRECIO_MAX, calcular_nuevo_precio
from pos_core.costos import ProductoExistenteError
from pos_core.db import get_connection, init_db, migrar_columnas
from pos_core.stock_service import ProductoNoEncontradoError


def _fila(codigo):
    return dict(get_connection().execute("SELECT * FROM Productos WHERE codigo = ?", (codigo,)).fetchone())


def _cargar_costo(codigo, costo_sin_iva, ganancia=40):
    costos.actualizar_costos(codigo, costo_sin_iva=costo_sin_iva, ganancia=ganancia, recalcular_precio=False)


# -------------------------------- cuentas -------------------------------- #

def test_precio_sugerido_como_el_sistema_viejo():
    # ARCOR JUGOS en MAS_STO.DBF: COS_SIV 236, IVA 21, COS_STO 285.56, POR 40, PRE 400
    assert costos.costo_con_iva(236, 21) == 285.56
    assert costos.precio_sugerido(236, 21, 40, redondear=False) == 399.78
    assert costos.precio_sugerido(236, 21, 40) == 400


def test_precio_sugerido_redondea_a_la_centena_superior():
    # GILLETTE VENUS: 1709,92 + 21 % = 2069; + 45 % = 3000,05 -> 3100
    assert costos.precio_sugerido(1709.92, 21, 45) == 3100
    assert costos.precio_sugerido(1000, 0, 30) == 1300
    assert costos.precio_sugerido(0, 21, 40) == 0


def test_redondeo_no_sube_una_centena_por_la_coma_flotante():
    # 3000 × 1,10 da 3300.0000000000005 en coma flotante: tiene que quedar 3300
    assert calcular_nuevo_precio(3000, porcentaje=10) == 3300
    assert calcular_nuevo_precio(1500, porcentaje=10) == 1700  # 1650 sí sube
    assert costos.precio_sugerido(2500, 0, 32) == 3300


def test_precio_sugerido_demasiado_alto():
    with pytest.raises(ValueError):
        costos.precio_sugerido(PRECIO_MAX, 21, 100)


# --------------------------------- alta ---------------------------------- #

def test_alta_con_costos_calcula_el_precio_y_registra_el_stock(base):
    p = costos.crear_producto(codigo=" 7791234 ", nombre="Jugo Arcor", costo_sin_iva=236, iva=21, ganancia=40,
                              stock_inicial=12, marca="Arcor", categoria="ALMACEN", usuario="dueño")
    assert p["codigo"] == "7791234" and p["nombre"] == "Jugo Arcor"
    assert p["precio_venta"] == 400 and p["precio_compra"] == 285.56
    assert (p["costo_sin_iva"], p["iva"], p["ganancia"]) == (236, 21, 40)
    assert p["stock"] == 12 and p["marca"] == "Arcor" and p["proveedor"] is None

    fila = _fila("7791234")
    assert fila["origen"] == "MAESTRO" and fila["sincronizado"] == 1 and fila["uuid_unico"]
    mov = get_connection().execute(
        "SELECT tipo, cantidad, stock_resultante, usuario FROM Movimientos_Stock WHERE producto_codigo = ?",
        ("7791234",)).fetchall()
    assert [tuple(m) for m in mov] == [("ENTRADA_MANUAL", 12, 12, "dueño")]


def test_alta_sin_stock_no_registra_movimiento(base):
    costos.crear_producto(codigo="NUEVO1", nombre="Sin stock", usuario="dueño")
    assert _fila("NUEVO1")["stock"] == 0
    assert get_connection().execute(
        "SELECT COUNT(*) FROM Movimientos_Stock WHERE producto_codigo = 'NUEVO1'").fetchone()[0] == 0


def test_alta_respeta_el_precio_que_eligio_el_dueno(base):
    p = costos.crear_producto(codigo="NUEVO2", nombre="Precio a mano", costo_sin_iva=236, ganancia=40,
                              precio_venta=450, usuario="dueño")
    assert p["precio_venta"] == 450 and p["precio_compra"] == 285.56


def test_alta_sin_redondeo(base):
    p = costos.crear_producto(codigo="NUEVO3", nombre="Exacto", costo_sin_iva=236, ganancia=40,
                              redondear=False, usuario="dueño")
    assert p["precio_venta"] == 399.78


def test_alta_desde_un_usb_queda_pendiente_de_exportar(base):
    costos.crear_producto(codigo="USB1", nombre="Del USB", stock_inicial=2, usuario="d", origen="USB_DUENO")
    fila = _fila("USB1")
    assert fila["origen"] == "USB_DUENO" and fila["sincronizado"] == 0
    mov = get_connection().execute(
        "SELECT origen, sincronizado FROM Movimientos_Stock WHERE producto_codigo = 'USB1'").fetchone()
    assert tuple(mov) == ("USB_DUENO", 0)


def test_alta_de_un_codigo_que_ya_existe(base):
    with pytest.raises(ProductoExistenteError, match="Yerba Mate 1kg"):
        costos.crear_producto(codigo="7790001", nombre="Otra", usuario="dueño")
    assert _fila("7790001")["nombre"] == "Yerba Mate 1kg"


@pytest.mark.parametrize("kwargs", [
    {"codigo": "", "nombre": "X"},
    {"codigo": "X1", "nombre": "   "},
    {"codigo": "X" * 51, "nombre": "X"},
    {"codigo": "X1", "nombre": "X", "costo_sin_iva": -1},
    {"codigo": "X1", "nombre": "X", "costo_sin_iva": math.nan},
    {"codigo": "X1", "nombre": "X", "iva": 101},
    {"codigo": "X1", "nombre": "X", "ganancia": -5},
    {"codigo": "X1", "nombre": "X", "ganancia": math.inf},
    {"codigo": "X1", "nombre": "X", "precio_venta": -1},
    {"codigo": "X1", "nombre": "X", "stock_inicial": -1},
    {"codigo": "X1", "nombre": "X", "stock_inicial": True},
    {"codigo": "X1", "nombre": "X", "stock_inicial": 2.5},
    {"codigo": "X1", "nombre": "X", "costo_sin_iva": PRECIO_MAX, "ganancia": 100},
])
def test_alta_rechaza_datos_invalidos_sin_escribir(base, kwargs):
    with pytest.raises(ValueError):
        costos.crear_producto(usuario="dueño", **kwargs)
    assert get_connection().execute("SELECT COUNT(*) FROM Productos").fetchone()[0] == 3


# ------------------------- edición de un producto ------------------------ #

def test_cambiar_la_ganancia_recalcula_el_precio(base):
    _cargar_costo("7790001", 1500)
    r = costos.actualizar_costos("7790001", ganancia=50)
    # 1500 + 21 % = 1815; + 50 % = 2722,50 -> 2800
    assert r["precio_anterior"] == 2500 and r["precio_nuevo"] == 2800
    assert r["ganancia_anterior"] == 40 and r["ganancia_nueva"] == 50
    fila = _fila("7790001")
    assert (fila["precio_venta"], fila["precio_compra"], fila["ganancia"]) == (2800, 1815, 50)


def test_cambiar_el_iva_conserva_el_costo_sin_iva(base):
    _cargar_costo("7790001", 1000, ganancia=0)
    r = costos.actualizar_costos("7790001", iva=10.5, recalcular_precio=False)
    fila = _fila("7790001")
    assert (fila["costo_sin_iva"], fila["iva"], fila["precio_compra"]) == (1000, 10.5, 1105)
    assert fila["precio_venta"] == 2500 and r["precio_nuevo"] == 2500


def test_sin_recalcular_el_precio_no_cambia(base):
    r = costos.actualizar_costos("7790001", costo_sin_iva=2000, recalcular_precio=False)
    assert r["precio_nuevo"] == 2500 and _fila("7790001")["precio_compra"] == 2420


def test_precio_a_mano_gana_sobre_el_sugerido(base):
    r = costos.actualizar_costos("7790001", costo_sin_iva=1000, ganancia=40, precio_venta=1999)
    assert r["precio_nuevo"] == 1999 and _fila("7790001")["precio_venta"] == 1999


def test_recalcular_sin_costo_nunca_pone_el_precio_en_cero(base):
    r = costos.actualizar_costos("7790001", ganancia=40)
    assert r["precio_nuevo"] == 2500 and "Sin costo" in r["aviso"]
    assert _fila("7790001")["precio_venta"] == 2500


def test_editar_costos_errores(base):
    with pytest.raises(ProductoNoEncontradoError):
        costos.actualizar_costos("NOEXISTE", ganancia=10)
    with pytest.raises(ValueError, match="nada para cambiar"):
        costos.actualizar_costos("7790001")
    antes = _fila("7790001")
    with pytest.raises(ValueError):
        costos.actualizar_costos("7790001", iva=-1)
    assert _fila("7790001") == antes


def test_editar_desde_un_usb_marca_pendiente_de_exportar(base):
    costos.actualizar_costos("7790001", costo_sin_iva=100, recalcular_precio=False, origen="USB_DUENO")
    assert _fila("7790001")["sincronizado"] == 0


# --------------------------- edición por filtro -------------------------- #

def test_vista_previa_por_filtro_no_escribe(base):
    _cargar_costo("7790001", 1500)
    _cargar_costo("7790002", 2000)
    antes = [_fila(c) for c in ("7790001", "7790002", "7790003")]
    vista = costos.previsualizar_costos_masivo(["7790001", "7790002", "7790003", "NOEXISTE"], ganancia=50)
    assert [v["codigo"] for v in vista] == ["7790001", "7790002", "7790003", "NOEXISTE"]
    assert vista[0]["precio_nuevo"] == 2800            # 1815 × 1,5 = 2722,5
    assert vista[1]["precio_nuevo"] == 3700            # 2420 × 1,5 = 3630
    assert vista[2]["precio_nuevo"] == 980 and "aviso" in vista[2]   # Oreo sin costo
    assert vista[3] == {"codigo": "NOEXISTE", "ok": False, "error": "no encontrado"}
    assert [_fila(c) for c in ("7790001", "7790002", "7790003")] == antes


def test_aplicar_por_filtro_sube_costos_y_recalcula(base):
    _cargar_costo("7790001", 1000, ganancia=40)
    r = costos.aplicar_costos_masivo(["7790001", "7790003"], costo_porcentaje=10)
    # 1000 + 10 % = 1100; + 21 % = 1331; + 40 % = 1863,4 -> 1900
    assert r[0]["costo_sin_iva_nuevo"] == 1100 and r[0]["precio_nuevo"] == 1900
    assert r[1]["precio_nuevo"] == 980 and "aviso" in r[1]
    fila = _fila("7790001")
    assert (fila["costo_sin_iva"], fila["precio_compra"], fila["precio_venta"]) == (1100, 1331, 1900)
    assert _fila("7790003")["precio_venta"] == 980


def test_aplicar_por_filtro_iva_y_ganancia_sin_tocar_precios(base):
    _cargar_costo("7790001", 1000)
    _cargar_costo("7790002", 2000)
    costos.aplicar_costos_masivo(["7790001", "7790002"], iva=10.5, ganancia=35, recalcular_precio=False)
    for codigo, costo, precio in [("7790001", 1105, 2500), ("7790002", 2210, 4300)]:
        fila = _fila(codigo)
        assert (fila["iva"], fila["ganancia"], fila["precio_compra"], fila["precio_venta"]) == \
            (10.5, 35, costo, precio)


def test_por_filtro_no_aplica_a_medias(base):
    _cargar_costo("7790001", 1000)
    _cargar_costo("7790003", PRECIO_MAX / 3)  # al final, y con +1000 % se pasa del máximo
    antes = [_fila(c) for c in ("7790001", "7790003")]
    with pytest.raises(ValueError, match="7790003"):
        costos.aplicar_costos_masivo(["7790001", "7790003"], costo_porcentaje=1000)
    assert [_fila(c) for c in ("7790001", "7790003")] == antes


def test_por_filtro_hay_que_indicar_algo_valido(base):
    with pytest.raises(ValueError, match="Indicá"):
        costos.previsualizar_costos_masivo(["7790001"])
    with pytest.raises(ValueError):
        costos.previsualizar_costos_masivo(["7790001"], costo_porcentaje=-101)
    with pytest.raises(ValueError):
        costos.previsualizar_costos_masivo(["7790001"], iva=math.nan)


# ------------------------ factura PDF y migración ------------------------ #

def test_factura_pdf_deja_costo_e_iva_coherentes(base):
    costos.actualizar_costos("7790002", iva=10.5, recalcular_precio=False)
    stock_service.sumar_stock_por_factura_pdf(
        [{"codigo": "7790002", "cantidad": 6, "precio_compra": 2210}], usuario="d", factura_nombre="f.pdf")
    fila = _fila("7790002")
    assert (fila["precio_compra"], fila["costo_sin_iva"], fila["iva"]) == (2210, 2000, 10.5)


def test_migracion_agrega_las_columnas_a_una_base_vieja(tmp_path, monkeypatch):
    monkeypatch.setenv("SISTEMA_DUAL_BASE", str(tmp_path))
    ruta = tmp_path / "vieja.db"
    with open("sql/schema.sql", encoding="utf-8") as f:
        esquema_viejo = "\n".join(l for l in f.read().splitlines()
                                 if not l.lstrip().startswith(("costo_sin_iva ", "iva ", "ganancia ")))
    con = sqlite3.connect(ruta)
    con.executescript(esquema_viejo)
    con.execute("INSERT INTO Productos (uuid_unico, codigo, nombre, precio_venta, precio_compra) "
                "VALUES ('u1', 'A', 'Con costo', 2000, 1210), ('u2', 'B', 'Sin costo', 500, 0)")
    con.commit()
    con.close()

    init_db(str(ruta))
    filas = {r["codigo"]: dict(r) for r in get_connection(str(ruta)).execute("SELECT * FROM Productos")}
    assert (filas["A"]["costo_sin_iva"], filas["A"]["iva"], filas["A"]["ganancia"]) == (1000, 21, 0)
    assert (filas["B"]["costo_sin_iva"], filas["B"]["precio_venta"]) == (0, 500)
    assert migrar_columnas(str(ruta)) == []   # idempotente


def test_conciliacion_trae_los_costos_de_un_producto_nuevo_del_usb(base, tmp_path):
    export = tmp_path / "SYNC_DATA" / "export_dueño.json"
    export.parent.mkdir()
    productos = [
        {"uuid_unico": "u-nuevo", "codigo": "USBN", "nombre": "Nuevo USB", "precio_venta": 400,
         "precio_compra": 285.56, "costo_sin_iva": 236, "iva": 21, "ganancia": 40,
         "actualizado_en": "2026-12-01T10:00:00.000"},
        # USB con la versión anterior: sin columnas de costo
        {"uuid_unico": "u-viejo", "codigo": "USBV", "nombre": "Viejo USB", "precio_venta": 300,
         "precio_compra": 121, "actualizado_en": "2026-12-01T10:00:00.000"},
    ]
    export.write_text(json.dumps({"productos": productos, "movimientos_stock": []}), encoding="utf-8")
    reconciliation.aplicar_export_dueno(str(export), usuario_dev="dev")
    assert (_fila("USBN")["costo_sin_iva"], _fila("USBN")["ganancia"]) == (236, 40)
    assert (_fila("USBV")["costo_sin_iva"], _fila("USBV")["iva"]) == (100, 21)


def test_resumen_costos_de_un_filtro():
    productos = [
        {"costo_sin_iva": 236, "precio_compra": 285.56, "precio_venta": 400, "stock": 10},
        {"costo_sin_iva": 1000, "precio_compra": 1210, "precio_venta": 1815, "stock": -2},  # negativo no suma
        {"costo_sin_iva": 0, "precio_compra": 0, "precio_venta": 900, "stock": 3},
    ]
    r = costos.resumen_costos(productos)
    assert r["productos"] == 3 and r["con_costo"] == 2
    assert r["margen_promedio"] == round(((400 / 285.56 - 1) * 100 + 50) / 2, 1)
    assert r["stock_a_costo"] == 2855.6
    assert r["stock_a_precio"] == 4000 + 2700
    assert costos.resumen_costos([])["margen_promedio"] is None

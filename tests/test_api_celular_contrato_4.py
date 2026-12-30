"""Lo que Leo hacía en la laptop y ahora también hace desde el celular (contrato 4).

Es la continuación de test_api_celular_contrato.py: aquella cuida que lo que ya
usaba la app siga contestando igual; esta, lo que se agregó en diciembre de
2026. Pega a cada ruta como lo haría el celular (desde una IP de Tailscale) y
mira el efecto con las funciones del Panel, de la Caja y del bot:

- cambiar el nombre o el rubro no toca NINGÚN precio (y se puede en un
  producto que está en $ 0), no pisa lo que cambiaron en la PC mientras
  tanto, y repetirlo tras un corte no es un error;
- el alta con costo y ganancia guarda los números que se vieron, también con
  IVA del 10,5 %, y cambiarle el costo después no lo pasa a 21 %;
- el ajuste sobre el costo o la ganancia da lo mismo que el del Panel, la
  vista previa es lo que se aplica, y repetirlo tras un corte no lo suma dos
  veces, tampoco cuando la venta quedó igual y lo que subió fue el costo;
- la oferta que muestra la app es la que cobra la Caja: la que dejaría el
  producto en $ 0 no se aplica, la nueva tapa a la vieja, y al cancelar se
  dice lo que se cobra AHORA (puede volver la de antes, no el precio de lista);
- crear dos veces la misma oferta tras un corte deja una sola;
- el umbral de un producto es el mismo que ve el Panel y el que usa el bot;
- lo que Leo anota en vencimientos lo ve el empleado del depósito, y al revés;
- lo que se quitó del carrito en la Caja se ve igual que en el Panel;
- con la base vieja o sin base, cada ruta nueva lo dice y no toca nada.

La forma de cada respuesta es la del contrato compartido con la app
(apps/movil_dueno/test/fixtures/contrato_api_celular_v4.json), que se escribe
con las respuestas REALES de esta misma prueba:

    venv/bin/python tests/test_api_celular_contrato_4.py --escribir

y después se ajusta la app hasta que `flutter test` vuelva a verde.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import _base_celular as B  # noqa: E402  (agrega la raíz del repo al path)

from pos_core import (acceso_celular, alerts, audit, bulk_edit, config, db, ofertas, panel_celular,  # noqa: E402
                      paths, precios, products, sales, stock_service, telegram_bot, vencimientos)

ESCRIBIR = "--escribir" in sys.argv
PIN_DEP = "730591"
HOY = date.today()
fallos = []


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)
    return condicion


def dia(n):
    return (HOY + timedelta(days=n)).isoformat()


RAIZ_TMP = tempfile.mkdtemp(prefix="api_celular_contrato4_")
TMP = os.path.join(RAIZ_TMP, "instalacion")
os.makedirs(TMP)
B.armar_base(TMP)
acceso_celular.definir_pin_dueno(B.PIN)
acceso_celular.definir_pin_deposito(PIN_DEP)
enviados = []
B.simular_telegram(enviados)


def usar_instalacion(tmp: str) -> str:
    db.cerrar_conexion()
    paths.set_base_override(tmp)
    ruta = os.path.join(tmp, "database", "stock.db")
    db.usar_solo_base_existente(ruta)
    panel_celular.olvidar_cache_columnas()
    return ruta


RUTA_DB = usar_instalacion(TMP)

from services import api_celular  # noqa: E402

api_celular.configurar_logs("servicio")
ejemplos = {}           # nombre -> {"metodo", "ruta", "status", "pedido"?, "respuestas": [...]}
textos = []


def pedir(c, metodo, ruta, *, ejemplo=None, esperado=200, json=None, headers=None):
    r = c.request(metodo, ruta, json=json, headers=headers if headers is not None else H)
    textos.append(r.text)
    if r.status_code != esperado:
        verificar(False, "", f"{metodo} {ruta} dio {r.status_code} (se esperaba {esperado}): {r.text[:300]}")
    if ejemplo:
        e = ejemplos.setdefault(ejemplo, {"metodo": metodo, "ruta": ruta, "status": r.status_code,
                                          **({"pedido": json} if json is not None else {}), "respuestas": []})
        if (e["metodo"], ruta_normalizada(e["ruta"]), e["status"]) != (metodo, ruta_normalizada(ruta), r.status_code):
            verificar(False, "", f"{ejemplo}: se pidió {metodo} {ruta} ({r.status_code}) y el ejemplo es de "
                                 f"{e['metodo']} {e['ruta']} ({e['status']})")
        e["respuestas"].append(r.json())
    return r


def ruta_normalizada(ruta: str) -> str:
    ruta = re.sub(r"^/api/(ficha|config/umbrales-propios)/.+$", r"/api/\1/{codigo}", ruta.split("?")[0])
    return re.sub(r"/\d+/(cancelar|resolver)$", r"/{id}/\1", ruta)


def fila(sql, params=()):
    con = sqlite3.connect(RUTA_DB)
    con.row_factory = sqlite3.Row
    try:
        r = con.execute(sql, params).fetchone()
        return dict(r) if r else None
    finally:
        con.close()


def producto_db(codigo) -> dict:
    return fila("SELECT * FROM Productos WHERE codigo = ?", (codigo,))


NUMEROS = ("costo_sin_iva", "precio_compra", "margen_ganancia", "precio_venta", "stock")


def numeros(codigo) -> tuple:
    p = producto_db(codigo)
    return tuple(p[c] for c in NUMEROS)


def en_la_pc(funcion, *a, **k):
    """Lo mismo, hecho desde el Panel o la Caja de la PC."""
    try:
        return funcion(*a, **k)
    finally:
        db.cerrar_conexion()


def cobra_la_caja(codigo) -> float:
    p = [x for x in en_la_pc(sales.buscar_productos, codigo) if x["codigo"] == codigo]
    return p[0]["precio_venta"] if p else None


def contar(tabla) -> int:
    return fila(f"SELECT COUNT(*) n FROM {tabla}")["n"]


app = api_celular.crear_app()
with B.cliente(app) as c:
    TOKEN = B.login(c)
    H = B.auth(TOKEN)

    # ================================================================= #
    # El nombre, el rubro y el subrubro
    # ================================================================= #
    antes = pedir(c, "GET", f"/api/productos/{B.YERBA}").json()
    vista = {k: antes[k] for k in ("nombre", "categoria", "subrubro")}
    precios_antes, version = numeros(B.YERBA), producto_db(B.YERBA)["version"]
    cambios_precio = contar("Cambios_Precio")
    nuevo = {"nombre": " Yerba Mate Suave 1kg ", "categoria": "ALMACEN", "subrubro": "YERBAS", "esperado": vista}
    r = pedir(c, "PUT", f"/api/ficha/{B.YERBA}", ejemplo="ficha_guardar", json=nuevo)
    p = producto_db(B.YERBA)
    verificar((p["nombre"], p["categoria"], p["subrubro"]) == ("Yerba Mate Suave 1kg", "ALMACEN", "YERBAS")
              and r.json()["nombre"] == "Yerba Mate Suave 1kg" and r.json()["subrubro"] == "YERBAS",
              "cambiar el nombre y el subrubro los guarda (sin los espacios de las puntas)", f"ficha: {p}")
    verificar(numeros(B.YERBA) == precios_antes and contar("Cambios_Precio") == cambios_precio
              and p["version"] == version + 1,
              "y no toca ningún precio ni el stock, ni le avisa al depósito un cambio de precio que no hubo",
              f"números: {precios_antes} -> {numeros(B.YERBA)}")
    verificar([x["codigo"] for x in en_la_pc(sales.buscar_productos, "Mate Suave")] == [B.YERBA],
              "la Caja ya lo encuentra por el nombre nuevo", "la Caja no lo encuentra")
    verificar(fila("SELECT COUNT(*) n FROM Detalle_Ventas WHERE producto_codigo = ? AND producto_nombre = "
                   "'Yerba Mate 1kg'", (B.YERBA,))["n"] == 2,
              "los tickets que ya se vendieron conservan el nombre de ese día", "se tocaron ventas viejas")
    r = pedir(c, "PUT", f"/api/ficha/{B.YERBA}", json=nuevo)
    verificar(producto_db(B.YERBA)["version"] == version + 1,
              "guardar lo mismo otra vez (se cortó la señal) no es un error ni vuelve a escribir",
              f"repetido: {r.status_code} {r.text}")
    # El Panel le cambió el rubro mientras el celular tenía la hoja abierta.
    en_la_pc(precios.actualizar_precios, codigo=B.YERBA, categoria="DESAYUNO", precio_final=3500)
    r = pedir(c, "PUT", f"/api/ficha/{B.YERBA}", ejemplo="error_409_ficha", esperado=409,
              json={"nombre": "Yerba Mate 1kg", "categoria": "ALMACEN", "subrubro": "YERBAS",
                    "esperado": {"nombre": "Yerba Mate Suave 1kg", "categoria": "ALMACEN", "subrubro": "YERBAS"}})
    verificar(r.json() == {"detail": "El rubro cambió mientras tanto: era «ALMACEN», ahora es «DESAYUNO». "
                                     "Revisalo de nuevo.", "codigo": "ficha_cambio", "campo": "categoria"}
              and producto_db(B.YERBA)["nombre"] == "Yerba Mate Suave 1kg",
              "si en la PC le cambiaron el rubro mientras tanto, 409 y no se pisa nada", f"409: {r.text}")
    r = pedir(c, "PUT", f"/api/ficha/{B.BOLSA}", ejemplo="ficha_guardar",
              json={"nombre": "Bolsa de regalo grande", "categoria": None, "subrubro": None,
                    "esperado": {"nombre": "Bolsa de regalo", "categoria": None, "subrubro": None}})
    verificar(producto_db(B.BOLSA)["nombre"] == "Bolsa de regalo grande" and producto_db(B.BOLSA)["precio_venta"] == 0,
              "a un producto en $ 0 también se le puede corregir el nombre (la hoja de precios no lo deja)",
              f"bolsa: {producto_db(B.BOLSA)}")
    r = pedir(c, "PUT", f"/api/ficha/{B.CAFE}", ejemplo="ficha_guardar",
              json={"nombre": "Café Molido 500g", "categoria": "ALMACEN", "subrubro": "CAFES",
                    "esperado": {"nombre": "Café Molido 500g", "categoria": "ALMACEN", "subrubro": None}})
    verificar(r.json()["oferta"]["descripcion"] == "Semana del café" and r.json()["precio_efectivo"] == 3870,
              "la respuesta es el producto entero, con la oferta que tiene puesta (la app lo muestra sin recargar)",
              f"café: {r.text[:300]}")
    pedir(c, "PUT", f"/api/ficha/{B.CHICLE}",
          json={"nombre": "Chicle de menta", "categoria": "", "subrubro": None,
                "esperado": {"nombre": "Chicle de menta", "categoria": "KIOSCO", "subrubro": None}})
    verificar(producto_db(B.CHICLE)["categoria"] is None, "un rubro que se borra en la pantalla queda vacío",
              f"chicle: {producto_db(B.CHICLE)['categoria']!r}")
    r = pedir(c, "PUT", f"/api/ficha/{B.CHICLE}", esperado=409,
              json={"nombre": "Chicle", "categoria": "GOLOSINAS", "subrubro": None,
                    "esperado": {"nombre": "Chicle de menta", "categoria": "KIOSCO", "subrubro": None}})
    verificar("era «KIOSCO», ahora está vacío" in r.json()["detail"], "y el aviso lo dice en castellano",
              f"vacío: {r.text}")
    en_la_pc(precios.actualizar_precios, codigo=B.CHICLE, categoria="KIOSCO", precio_final=300)
    huella = B.volcado_base(RUTA_DB)
    sin_rubro = {"nombre": "Chicle", "subrubro": None, "esperado": vista}
    r = pedir(c, "PUT", f"/api/ficha/{B.CHICLE}", esperado=422, json=sin_rubro)
    verificar(r.json().get("campo") == "categoria" and B.volcado_base(RUTA_DB) == huella,
              "una app que se olvida de mandar el rubro no lo borra: 422", f"sin rubro: {r.text}")
    for malo, campo in (({"nombre": "   "}, "nombre"), ({"nombre": "x" * 121}, "nombre"),
                        ({"categoria": "x" * 81}, "categoria"), ({"esperado": {"nombre": "x"}}, "esperado.categoria")):
        r = pedir(c, "PUT", f"/api/ficha/{B.CHICLE}", esperado=422, json=dict(nuevo, **malo))
        verificar(r.json().get("campo") == campo, f"un dato mal armado en «{campo}» da 422", f"{malo}: {r.text}")
    for codigo in ("0000000", B.INACTIVO):
        r = pedir(c, "PUT", f"/api/ficha/{codigo}", esperado=404, json=nuevo)
        verificar(r.json().get("codigo") == "no_existe", f"un código que no está ({codigo}) da 404", r.text)
    verificar(B.volcado_base(RUTA_DB) == huella, "y nada de eso escribió en la base", "se escribió algo")

    # ================================================================= #
    # Alta con costo y ganancia
    # ================================================================= #
    r = pedir(c, "POST", "/api/precios/recalcular", ejemplo="recalcular_iva",
              json={"cambio": "costo_sin_iva", "costo_sin_iva": "1.000", "precio_costo": None, "margen": "30",
                    "precio_final": None, "iva": 10.5})
    calculado = r.json()
    verificar(calculado == {"costo_sin_iva": 1000.0, "precio_costo": 1105.0, "margen": 30.0, "precio_final": 1436.5},
              "con el IVA del 10,5 % que se eligió en el alta, 1.000 + 30 % da $ 1.436,50", f"recalcular: {calculado}")
    alta = {"codigo": "7790300", "nombre": "Pan lactal 500g", "precio_venta": calculado["precio_final"],
            "stock_inicial": 6, "marca": None, "proveedor": None, "categoria": "PANIFICADOS",
            "costo_sin_iva": calculado["costo_sin_iva"], "precio_costo": calculado["precio_costo"],
            "margen": calculado["margen"]}
    r = pedir(c, "POST", "/api/productos", ejemplo="alta_con_costos", json=alta)
    verificar(numeros("7790300") == (1000.0, 1105.0, 30.0, 1436.5, 6)
              and (r.json()["costo_sin_iva"], r.json()["precio_compra"], r.json()["margen_ganancia"])
              == (1000.0, 1105.0, 30.0),
              "el producto nace con su costo y su ganancia, y la respuesta los trae (así la app sabe que se guardaron)",
              f"alta: {numeros('7790300')} {r.text[:300]}")
    r = pedir(c, "POST", "/api/productos", esperado=409, json=alta)
    verificar(r.json()["producto"]["precio_compra"] == 1105.0 and r.json()["producto"]["stock"] == 6,
              "repetir el alta da 409 con el producto y sus costos (la app ve que es el que mandó)", r.text[:200])
    # Sin costos: lo de siempre.
    pedir(c, "POST", "/api/productos", ejemplo="alta_con_costos",
          json={"codigo": "7790301", "nombre": "Sin costo", "precio_venta": 900, "marca": "Fargo",
                "proveedor": "Distribuidora Sur"})
    verificar(numeros("7790301") == (0, 0, 0, 900, 0), "sin costos, el alta sigue siendo la de siempre",
              f"{numeros('7790301')}")
    # Un solo costo: el otro sale con el IVA general; y un % que no explica el
    # precio no se guarda (va el real).
    pedir(c, "POST", "/api/productos",
          json={"codigo": "7790302", "nombre": "Un costo solo", "precio_venta": 2420, "costo_sin_iva": 1000,
                "margen": 10})
    verificar(numeros("7790302") == (1000, 1210, 100, 2420, 0),
              "con el costo sin IVA solo, el otro sale con el 21 % y la ganancia guardada es la real (100 %, no 10 %)",
              f"{numeros('7790302')}")
    n = contar("Productos")
    for malo, campo in (({"costo_sin_iva": "1.500"}, "costo_sin_iva"), ({"precio_costo": -1}, "precio_costo"),
                        ({"margen": -100}, "margen"), ({"margen": "30"}, "margen")):
        r = pedir(c, "POST", "/api/productos", esperado=422, json=dict(alta, codigo="7790303", **malo))
        verificar(r.json().get("campo") == campo, f"{campo} = {list(malo.values())[0]!r} da 422 sin crear nada", r.text)
    verificar(contar("Productos") == n, "y no se creó ninguno de más", "se creó un producto")

    # Cambiarle el costo a un producto del 10,5 % desde la hoja de precios.
    pedido = {"cambio": "costo_sin_iva", "costo_sin_iva": 1100, "precio_costo": 1105, "margen": 30,
              "precio_final": 1436.5}
    r = pedir(c, "POST", "/api/precios/recalcular", ejemplo="recalcular_iva", json=dict(pedido, codigo="7790300"))
    verificar(r.json()["precio_costo"] == 1215.5 and r.json()["precio_final"] == 1580.15,
              "a un producto del 10,5 % se le puede cambiar el costo sin que pase a 21 %", f"{r.json()}")
    verificar(pedir(c, "POST", "/api/precios/recalcular", json=pedido).json()["precio_costo"] == 1331.0
              and pedir(c, "POST", "/api/precios/recalcular", json=dict(pedido, codigo=B.ALFAJOR)).json()
              == pedir(c, "POST", "/api/precios/recalcular", json=dict(pedido, codigo="0000000")).json()
              == pedir(c, "POST", "/api/precios/recalcular", json=pedido).json(),
              "sin el código, o con uno sin costo cargado o que no existe, va el 21 % de siempre", "IVA por defecto")
    r = pedir(c, "POST", "/api/precios/recalcular", esperado=422, json=dict(pedido, iva=101))
    verificar(r.json().get("campo") == "iva", "un IVA de más de 100 % da 422", r.text)

    # ================================================================= #
    # Ajuste sobre el costo o la ganancia
    # ================================================================= #
    en_la_pc(precios.actualizar_precios, codigo=B.FIDEOS, costo_sin_iva=2000, precio_costo=2420, margen=21,
             precio_final=3000)
    lista = [B.YERBA, B.FIDEOS, B.CAFE, B.ALFAJOR, B.BOLSA, "0000000"]
    huella = B.volcado_base(RUTA_DB)
    r = pedir(c, "POST", "/api/ajustes/previsualizar", ejemplo="ajuste_previsualizar",
              json={"codigos": lista, "sobre": "costo", "porcentaje": 10, "monto_fijo": None, "redondear": True})
    vista = {x["codigo"]: x for x in r.json()}
    del_panel = {x["codigo"]: x for x in en_la_pc(bulk_edit.previsualizar_ajuste, lista, porcentaje=10, sobre="costo")}
    verificar(B.volcado_base(RUTA_DB) == huella, "la vista previa no escribe nada", "la vista previa escribió")
    iguales = all(vista[cod].get(k) == v for cod, x in del_panel.items() for k, v in x.items())
    verificar(iguales and [x["codigo"] for x in r.json()] == lista,
              "la vista previa del celular es la misma que la del Panel, producto por producto",
              f"celular {vista}\nPanel {del_panel}")
    y, a = vista[B.YERBA], vista[B.ALFAJOR]
    verificar(y["costo_nuevo"] == 2662 and y["margen_nuevo"] == y["margen_anterior"] == 44.63
              and y["precio_nuevo"] == 3900 and y["nombre"] == "Yerba Mate Suave 1kg",
              "sobre el costo: suben el costo y la venta, y la ganancia que ve Leo queda igual (44,63 %)", f"yerba: {y}")
    verificar(a["nota"] and "sin precio de costo" in a["nota"] and a["costo_nuevo"] == 0,
              "un producto sin costo cargado lo dice (se ajustó la venta)", f"alfajor: {a}")
    verificar(vista[B.CAFE]["en_oferta"] is True and y["en_oferta"] is False,
              "avisa cuáles están en oferta (la Caja cobra la oferta, no el precio nuevo)", f"café: {vista[B.CAFE]}")
    verificar(vista["0000000"] == {"codigo": "0000000", "nombre": None, "ok": False, "error": "no encontrado"},
              "un código que ya no existe viene con su error y sin nombre", f"{vista['0000000']}")

    # Mientras Leo miraba la vista previa, una factura le cambió el costo al café.
    en_la_pc(stock_service.sumar_stock_por_factura_pdf, [{"codigo": B.CAFE, "cantidad": 1, "precio_compra": 3200}],
             usuario="Panel", factura_nombre="en_la_pc.pdf")
    cafe = numeros(B.CAFE)
    vistos = [{"codigo": x["codigo"], "precio": x["precio_anterior"], "costo": x["costo_anterior"]}
              for x in vista.values() if x["ok"]]
    pedido = {"productos": vistos, "sobre": "costo", "porcentaje": 10, "monto_fijo": None, "redondear": True}
    r = pedir(c, "POST", "/api/ajustes/aplicar", ejemplo="ajuste_aplicar", json=pedido)
    hecho = {x["codigo"]: x for x in r.json()}
    verificar(all(hecho[cod] == vista[cod] for cod in (B.YERBA, B.FIDEOS, B.ALFAJOR, B.BOLSA)),
              "lo que se aplica es exactamente lo que mostró la vista previa", f"aplicado {hecho}")
    verificar(numeros(B.YERBA)[:4] == (2200, 2662, 44.63, 3900), "y así quedó guardado", f"{numeros(B.YERBA)}")
    verificar(hecho[B.CAFE]["ok"] is False and "costo cambió" in hecho[B.CAFE]["error"]
              and hecho[B.CAFE]["nombre"] == "Café Molido 500g" and numeros(B.CAFE) == cafe,
              "al que una factura le cambió el costo mientras tanto no se lo toca, y se dice cuál es",
              f"café: {hecho[B.CAFE]}")

    # Repetir tras un corte. Los fideos son el caso caro: su venta ya estaba
    # redondeada para arriba, así que solo subió el costo (la venta quedó igual).
    f = hecho[B.FIDEOS]
    foto = {cod: (numeros(cod), producto_db(cod)["version"]) for cod in lista[:-1]}
    r = pedir(c, "POST", "/api/ajustes/aplicar", ejemplo="ajuste_aplicar", json=pedido)
    rep = {x["codigo"]: x for x in r.json()}
    verificar(all(rep[cod]["ok"] is False for cod in (B.YERBA, B.FIDEOS, B.ALFAJOR))
              and foto == {cod: (numeros(cod), producto_db(cod)["version"]) for cod in lista[:-1]},
              "repetir el aumento tras un corte no lo suma dos veces en ninguno", f"repetido: {rep}")
    en_la_pc(precios.actualizar_precios, codigo=B.FIDEOS, costo_sin_iva=2000, precio_costo=2420, margen=21,
             precio_final=3000)
    un_poco = {"productos": [{"codigo": B.FIDEOS, "precio": 3000, "costo": 2420}], "sobre": "costo", "porcentaje": 1}
    r = pedir(c, "POST", "/api/ajustes/aplicar", json=un_poco)
    verificar(r.json()[0]["precio_nuevo"] == 3000 and r.json()[0]["costo_nuevo"] == 2444.2,
              "con +1 % el costo sube y la venta queda igual (ya estaba redondeada)", f"{r.json()}")
    r = pedir(c, "POST", "/api/ajustes/aplicar", json=un_poco)
    verificar(r.json()[0]["ok"] is False and producto_db(B.FIDEOS)["precio_compra"] == 2444.2,
              "y ahí repetir tampoco sube el costo dos veces (mirando solo la venta, lo subía)", f"{r.json()}")

    r = pedir(c, "POST", "/api/ajustes/previsualizar",
              json={"codigos": [B.YERBA], "sobre": "ganancia", "monto_fijo": 300})
    g = r.json()[0]
    verificar(g["precio_nuevo"] == 4200 and g["costo_nuevo"] == g["costo_anterior"] == 2662
              and g["margen_nuevo"] == round((4200 / 2662 - 1) * 100, 2),
              "sobre la ganancia: el costo no se mueve, sube la venta y la ganancia pasa a ser la real", f"{g}")
    r = pedir(c, "POST", "/api/ajustes/previsualizar",
              json={"codigos": [B.CHICLE, B.YERBA], "sobre": "ganancia", "monto_fijo": -500, "redondear": False})
    verificar(r.json()[0]["ok"] is False and "$ 0" in r.json()[0]["error"] and r.json()[1]["ok"] is True,
              "un producto que quedaría en $ 0 no se toca, y los demás sí", f"{r.json()}")
    for malo, campo, status in (({"sobre": "venta"}, "sobre", 422), ({"sobre": None}, "sobre", 422),
                                ({"porcentaje": 10, "monto_fijo": 5}, "porcentaje", 422), ({}, "porcentaje", 422),
                                ({"porcentaje": 501}, "porcentaje", 422), ({"porcentaje": 0}, None, 400),
                                ({"monto_fijo": "1.500"}, "monto_fijo", 422)):
        r = pedir(c, "POST", "/api/ajustes/previsualizar", esperado=status,
                  json=dict({"codigos": [B.YERBA], "sobre": "costo"}, **malo))
        verificar(r.json().get("codigo") == "dato_invalido" and (campo is None or r.json().get("campo") == campo),
                  f"un ajuste con {malo or 'ni porcentaje ni monto'} se rechaza ({status})", r.text)
    r = pedir(c, "POST", "/api/ajustes/previsualizar", esperado=422, json={"codigos": [B.YERBA], "porcentaje": 10})
    verificar(r.json().get("campo") == "sobre", "sin decir si es costo o ganancia no se adivina: 422", r.text)

    # ================================================================= #
    # La misma ganancia para todos
    # ================================================================= #
    huella = B.volcado_base(RUTA_DB)
    pedido = {"codigos": [B.YERBA, B.CAFE, B.ALFAJOR, "0000000"], "margen": 50}
    r = pedir(c, "POST", "/api/ganancia/previsualizar", ejemplo="ganancia_previsualizar", json=pedido)
    vista = {x["codigo"]: x for x in r.json()}
    verificar(B.volcado_base(RUTA_DB) == huella and vista[B.YERBA]["precio_nuevo"] == 4000
              and vista[B.YERBA]["margen_nuevo"] == 50 and vista[B.YERBA]["costo_nuevo"] == 2662,
              "50 % para todos: la yerba (costo $ 2.662) pasa a $ 4.000, sin escribir todavía", f"{vista[B.YERBA]}")
    verificar(vista[B.ALFAJOR]["ok"] is False and "costo" in vista[B.ALFAJOR]["error"]
              and vista[B.ALFAJOR]["nombre"] == "Alfajor Triple",
              "uno sin costo cargado no se puede (no hay de dónde sacar la ganancia) y lo dice", f"{vista[B.ALFAJOR]}")
    r = pedir(c, "POST", "/api/ganancia/aplicar", ejemplo="ganancia_aplicar", json=pedido)
    verificar({x["codigo"]: x for x in r.json()} == vista and numeros(B.YERBA)[:4] == (2200, 2662, 50, 4000),
              "aplicarla deja lo que mostró la vista previa", f"{r.json()}")
    foto = numeros(B.YERBA), producto_db(B.YERBA)["version"]
    r = pedir(c, "POST", "/api/ganancia/aplicar", json=pedido)
    verificar((numeros(B.YERBA), producto_db(B.YERBA)["version"]) == foto and r.json()[0]["sin_cambio"] is True,
              "repetirla no cambia nada", f"{r.json()[0]}")
    for malo in (-100, 1001, "1.500"):
        r = pedir(c, "POST", "/api/ganancia/aplicar", esperado=422, json=dict(pedido, margen=malo))
        verificar(r.json().get("campo") == "margen", f"una ganancia de {malo!r} da 422", r.text)

    # ================================================================= #
    # Ofertas
    # ================================================================= #
    r = pedir(c, "GET", "/api/ofertas", ejemplo="ofertas")
    activas = {o["codigo"]: o for o in r.json()}
    verificar(set(activas) == {B.CAFE, B.COCA} and all(o["vigente"] and o["estado"] == "ACTIVA" for o in r.json())
              and all(o["precio_que_cobra"] == cobra_la_caja(cod) for cod, o in activas.items()),
              "la lista trae las ofertas del Panel, y el precio de cada una es el que cobra la Caja", f"{r.json()}")
    verificar(activas[B.CAFE]["dias_restantes"] == 7 and activas[B.CAFE]["descripcion"] == "Semana del café"
              and activas[B.COCA]["precio_normal"] == 2500 and activas[B.COCA]["precio_con_descuento"] == 2000,
              "con cuántos días le quedan, contados con la fecha de la PC", f"{activas}")

    huella = B.volcado_base(RUTA_DB)
    r = pedir(c, "POST", "/api/ofertas/previsualizar", ejemplo="oferta_previsualizar",
              json={"codigo": B.RAROS, "tipo_descuento": "PORCENTAJE", "valor": 20, "dias": 7})
    v = r.json()
    verificar(v["precio_normal"] == 900 and v["precio_con_descuento"] == 720 and v["fecha_fin"] == dia(7)
              and v["oferta_actual"] is None and v["bajo_costo"] is False and v["no_baja"] is False,
              "20 % por 7 días a las galletitas de $ 900: quedarían en $ 720 hasta dentro de 7 días", f"{v}")
    r = pedir(c, "POST", "/api/ofertas/previsualizar", ejemplo="oferta_previsualizar",
              json={"codigo": B.CAFE, "tipo_descuento": "MONTO_FIJO", "valor": 2000, "dias": 3})
    v = r.json()
    verificar(v["bajo_costo"] is True and v["oferta_actual"]["id"] == activas[B.CAFE]["id"]
              and v["precio_que_cobra"] == activas[B.CAFE]["precio_que_cobra"],
              "avisa que queda por debajo del costo y que ya hay otra oferta vigente", f"{v}")
    r = pedir(c, "POST", "/api/ofertas/previsualizar",
              json={"codigo": B.RAROS, "tipo_descuento": "PRECIO_FIJO", "valor": 950, "dias": 3})
    verificar(r.json()["no_baja"] is True, "avisa que un «precio fijo» de $ 950 a algo de $ 900 no es una rebaja",
              f"{r.json()}")
    verificar(B.volcado_base(RUTA_DB) == huella, "y ninguna vista previa crea la oferta", "se escribió algo")

    pedido = {"codigo": B.RAROS, "tipo_descuento": "PORCENTAJE", "valor": 20, "dias": 7, "descripcion": " Finde ",
              "precio_normal": 900}
    r = pedir(c, "POST", "/api/ofertas", ejemplo="oferta_crear", json=pedido)
    creada = r.json()
    guardada = fila("SELECT * FROM Ofertas WHERE id = ?", (creada["id"],))
    verificar(cobra_la_caja(B.RAROS) == 720 == creada["precio_que_cobra"] and creada["vigente"] is True
              and guardada["creado_por"] == "dueño (celular)" and guardada["descripcion"] == "Finde"
              and producto_db(B.RAROS)["precio_venta"] == 900,
              "creada desde el celular, la Caja cobra $ 720 y el precio normal no se toca", f"{creada} {guardada}")
    en_el_panel = [o["id"] for o in en_la_pc(ofertas.listar_ofertas)]
    verificar(creada["id"] in en_el_panel, "y se ve en el Panel", f"{en_el_panel}")
    n = contar("Ofertas")
    r = pedir(c, "POST", "/api/ofertas", ejemplo="oferta_crear", json=pedido)
    verificar(r.json()["repetida"] is True and r.json()["id"] == creada["id"] and contar("Ofertas") == n,
              "crearla otra vez (se cortó la señal) devuelve la misma: no quedan dos", f"{r.json()}")
    en_la_pc(precios.actualizar_precios, codigo=B.RAROS, precio_final=1000)
    r = pedir(c, "POST", "/api/ofertas", esperado=409, json=dict(pedido, valor=30))
    verificar(r.json().get("codigo") == "precio_cambio" and contar("Ofertas") == n,
              "si el precio cambió después de la vista previa, 409 y no se crea", r.text)
    en_la_pc(precios.actualizar_precios, codigo=B.RAROS, precio_final=900)

    # Una más nueva encima: manda la nueva, y al cancelarla vuelve la de antes.
    r = pedir(c, "POST", "/api/ofertas", json=dict(pedido, valor=50, descripcion=""))
    nueva = r.json()
    estado = {o["id"]: o for o in pedir(c, "GET", "/api/ofertas").json()}
    verificar(cobra_la_caja(B.RAROS) == 450 and estado[nueva["id"]]["vigente"] is True
              and estado[creada["id"]]["vigente"] is False and estado[creada["id"]]["estado"] == "ACTIVA"
              and estado[creada["id"]]["precio_que_cobra"] == 450,
              "con dos ofertas en fecha manda la más nueva, y la de abajo dice que no es la que se cobra", f"{estado}")
    r = pedir(c, "POST", f"/api/ofertas/{nueva['id']}/cancelar", ejemplo="oferta_cancelar", json={})
    verificar(r.json()["precio_que_cobra"] == 720 == cobra_la_caja(B.RAROS) and r.json()["estado"] == "CANCELADA",
              "al cancelarla vuelve la de antes ($ 720), no el precio de lista: la respuesta lo dice", f"{r.json()}")
    r = pedir(c, "POST", f"/api/ofertas/{creada['id']}/cancelar", json={})
    verificar(r.json()["precio_que_cobra"] == 900 == cobra_la_caja(B.RAROS), "y cancelando también esa, $ 900",
              f"{r.json()}")
    r = pedir(c, "POST", f"/api/ofertas/{creada['id']}/cancelar", ejemplo="oferta_cancelar", json={})
    verificar(r.json()["repetida"] is True, "cancelar dos veces no es un error", f"{r.json()}")
    r = pedir(c, "POST", "/api/ofertas/99999/cancelar", ejemplo="error_404_oferta", esperado=404, json={})
    verificar(r.json()["codigo"] == "oferta_no_existe", "una que no existe da 404", r.text)

    # Una oferta que quedó más grande que el precio (se lo bajaron después): la
    # Caja cobra el precio de lista, y la app no puede decir "$ 0".
    r = pedir(c, "POST", "/api/ofertas", json={"codigo": B.CHICLE, "tipo_descuento": "MONTO_FIJO", "valor": 200,
                                               "dias": 5, "precio_normal": 300})
    imposible = r.json()["id"]
    en_la_pc(precios.actualizar_precios, codigo=B.CHICLE, precio_final=150)
    p = pedir(c, "GET", f"/api/productos/{B.CHICLE}").json()
    o = {x["id"]: x for x in pedir(c, "GET", "/api/ofertas", ejemplo="ofertas").json()}[imposible]
    verificar(cobra_la_caja(B.CHICLE) == 150 == p["precio_efectivo"] and p["oferta"] is None
              and o["vigente"] is False and o["precio_con_descuento"] == 0 and o["precio_que_cobra"] == 150,
              "una oferta que dejaría el producto en $ 0 no se aplica: la app muestra $ 150, lo que cobra la Caja",
              f"caja {cobra_la_caja(B.CHICLE)}, producto {p['precio_efectivo']} {p['oferta']}, oferta {o}")
    con = sqlite3.connect(RUTA_DB)      # simula: una que terminó hace 3 días
    con.execute("UPDATE Ofertas SET fecha_inicio = ?, fecha_fin = ? WHERE id = ?", (dia(-10), dia(-3), imposible))
    con.commit()
    con.close()
    r = pedir(c, "GET", "/api/ofertas?filtro=anteriores", ejemplo="ofertas_anteriores")
    verificar({(o["id"], o["estado"]) for o in r.json()}
              == {(nueva["id"], "CANCELADA"), (creada["id"], "CANCELADA"), (imposible, "VENCIDA")}
              and [o["dias_restantes"] for o in r.json() if o["id"] == imposible] == [-3],
              "las canceladas y las vencidas van en «anteriores»", f"{r.json()}")
    verificar({o["codigo"] for o in pedir(c, "GET", "/api/ofertas").json()} == {B.CAFE, B.COCA}
              and len(pedir(c, "GET", "/api/ofertas?limite=1").json()) == 1,
              "y salen de las activas", "activas")
    pedir(c, "GET", "/api/ofertas?filtro=todas", esperado=422)

    n = contar("Ofertas")
    for malo, status, codigo_error in (
            ({"tipo_descuento": "2X1"}, 422, "dato_invalido"), ({"valor": 0}, 422, "dato_invalido"),
            ({"valor": "1.500"}, 422, "dato_invalido"), ({"dias": 0}, 422, "dato_invalido"),
            ({"dias": 366}, 422, "dato_invalido"), ({"valor": 100}, 400, "dato_invalido"),
            ({"tipo_descuento": "MONTO_FIJO", "valor": 900}, 400, "dato_invalido"),
            ({"codigo": "0000000"}, 404, "no_existe"), ({"codigo": B.INACTIVO}, 404, "no_existe")):
        for ruta in ("/api/ofertas/previsualizar", "/api/ofertas"):
            r = pedir(c, "POST", ruta, esperado=status, json=dict(pedido, **malo))
            verificar(r.json().get("codigo") == codigo_error, f"{ruta} con {malo} da {status} {codigo_error}", r.text)
    verificar(contar("Ofertas") == n, "y ninguna de esas quedó creada", "se creó una oferta mal armada")

    # ================================================================= #
    # El umbral de un producto
    # ================================================================= #
    r = pedir(c, "GET", "/api/config/umbrales-propios", ejemplo="umbrales_propios")
    del_panel = en_la_pc(alerts.listar_umbrales_por_producto)
    verificar(r.json()["total"] == len(del_panel) == 3
              and [x["codigo"] for x in r.json()["lista"]] == [x["codigo"] for x in del_panel]
              and [x["codigo"] for x in r.json()["lista"] if not x["activo"]] == [B.RAROS],
              "los productos con umbral propio son los del Panel (y se ve cuál está apagado)", f"{r.json()}")
    r = pedir(c, "GET", "/api/config/umbrales-propios?q=chicle")
    verificar([x["codigo"] for x in r.json()["lista"]] == [B.CHICLE] and r.json()["total"] == 3,
              "se pueden buscar por nombre o código, y el total sigue siendo el de todos", f"{r.json()}")
    verificar(pedir(c, "GET", "/api/config/umbrales-propios?q=50%25_").json()["lista"][0]["codigo"] == B.RAROS
              and pedir(c, "GET", "/api/config/umbrales-propios?q=%25").json()["lista"][0]["codigo"] == B.RAROS,
              "un '%' o un '_' en la búsqueda son letras, no comodines", "comodines")

    def avisos_del_bot() -> set:
        en_la_pc(config.actualizar_config_dict, {"telegram": {"habilitado": "true"}})
        with db.transaction() as conn:
            conn.execute("DELETE FROM Alertas_Enviadas")
        enviados.clear()
        en_la_pc(telegram_bot.revisar_umbrales_y_alertar)
        return {m.group(1) for t in enviados for m in [re.search(r"\(([^()]+)\) tiene", t)] if m}

    stock = producto_db(B.YERBA)["stock"]
    r = pedir(c, "PUT", f"/api/config/umbrales-propios/{B.YERBA}", ejemplo="umbral_propio_guardar",
              json={"stock_minimo": stock, "stock_maximo": 0})
    verificar(r.json()["umbral_propio"] is True and r.json()["stock_minimo"] == stock and B.YERBA in avisos_del_bot(),
              "ponerle un umbral a un producto: el bot avisa con ese", f"{r.json()}")
    r = pedir(c, "PUT", f"/api/config/umbrales-propios/{B.YERBA}", json={"stock_minimo": 0, "stock_maximo": 0})
    verificar(r.json()["umbral_propio"] is True and B.YERBA not in avisos_del_bot(),
              "con 0 y 0 ese producto no avisa más, aunque el general siga en 20/20", f"{r.json()}")
    r = pedir(c, "DELETE", f"/api/config/umbrales-propios/{B.YERBA}", ejemplo="umbral_propio_quitar")
    verificar(r.json()["umbral_propio"] is False and (r.json()["stock_minimo"], r.json()["stock_maximo"]) == (20, 20)
              and B.YERBA in avisos_del_bot() and len(en_la_pc(alerts.listar_umbrales_por_producto)) == 3,
              "sacárselo lo devuelve al general, sin tocar el de los demás", f"{r.json()}")
    pedir(c, "DELETE", f"/api/config/umbrales-propios/{B.YERBA}")       # repetirlo no es un error
    # El café, que está en oferta: la respuesta trae el producto entero.
    r = pedir(c, "PUT", f"/api/config/umbrales-propios/{B.CAFE}", ejemplo="umbral_propio_guardar",
              json={"stock_minimo": 7, "stock_maximo": 90})
    r2 = pedir(c, "DELETE", f"/api/config/umbrales-propios/{B.CAFE}", ejemplo="umbral_propio_quitar")
    verificar((r.json()["stock_minimo"], r.json()["stock_maximo"]) == (7, 90) and r.json()["oferta"]
              and r2.json()["umbral_propio"] is False and r2.json()["oferta"],
              "cambiar un umbral que ya estaba lo pisa (no deja dos), y la oferta del producto sigue",
              f"{r.json()} {r2.json()}")
    en_la_pc(alerts.set_umbral_producto, B.CAFE, 5, 0)
    n = contar("Configuracion_Alertas")
    for metodo, cuerpo in (("PUT", {"stock_minimo": 1, "stock_maximo": 1}), ("DELETE", None)):
        r = pedir(c, metodo, "/api/config/umbrales-propios/0000000", esperado=404, json=cuerpo)
        verificar(r.json()["codigo"] == "no_existe", f"{metodo} con un código que no existe da 404", r.text)
    verificar(contar("Configuracion_Alertas") == n, "y no deja un umbral configurado para nadie", "quedó una fila")
    pedir(c, "PUT", f"/api/config/umbrales-propios/{B.YERBA}", esperado=422, json={"stock_minimo": -1, "stock_maximo": 0})

    # ================================================================= #
    # Vencimientos: los mismos que ve el empleado
    # ================================================================= #
    hd = B.auth(c.post("/api/deposito/auth/login", json={"pin": PIN_DEP}).json()["token"])
    norte = c.post("/api/deposito/depositos", headers=hd,
                   json={"nombre": "Galpón Norte", "operacion": "op-crear-0001"}).json()["id"]
    r = pedir(c, "GET", "/api/vencimientos")
    verificar(r.json()["lista"] == [] and r.json()["dias_aviso"] == 14, "sin nada anotado, la lista viene vacía",
              r.text)
    pedido = {"codigo": B.YERBA, "fecha": dia(5), "cantidad": 6, "deposito_id": norte, "nota": "Las de arriba",
              "operacion": "op-leo-0001"}
    r = pedir(c, "POST", "/api/vencimientos", ejemplo="vencimiento_anotar", json=pedido)
    r2 = pedir(c, "POST", "/api/vencimientos", ejemplo="vencimiento_anotar", json=pedido)
    verificar(r.json()["usuario"] == "dueño (celular)" and r2.json()["repetida"] is True
              and r2.json()["cantidad"] == 6, "Leo anota desde el celular; repetirlo tras un corte no lo suma",
              f"{r.text} {r2.text}")
    pedir(c, "POST", "/api/vencimientos", ejemplo="vencimiento_anotar",
          json={"codigo": B.CAFE, "fecha": dia(-2), "operacion": "op-leo-0002"})
    lista_leo = pedir(c, "GET", "/api/vencimientos", ejemplo="vencimientos").json()
    lista_empleado = c.get("/api/deposito/vencimientos", headers=hd).json()
    verificar(lista_leo == lista_empleado and [x["codigo"] for x in lista_leo["lista"]] == [B.CAFE, B.YERBA],
              "los dos ven lo mismo: lo que anotó Leo le aparece al empleado", f"{lista_leo} / {lista_empleado}")
    vid = lista_leo["lista"][0]["id"]
    r = pedir(c, "POST", f"/api/vencimientos/{vid}/resolver", ejemplo="vencimiento_resolver",
              json={"motivo": "Se tiró o se devolvió"})
    verificar(r.json()["resuelto_por"] == "dueño (celular)" and r.json()["repetida"] is False,
              "darlo por resuelto queda firmado", r.text)
    pedir(c, "POST", f"/api/vencimientos/{vid}/resolver", ejemplo="vencimiento_resolver", json={"motivo": "Otra"})
    r = pedir(c, "PUT", "/api/config/vencimientos", ejemplo="vencimientos_dias", json={"dias_aviso": 3})
    verificar(r.json()["dias_aviso"] == 3 and r.json()["por_vencer"] == 0
              and c.get("/api/deposito/vencimientos", headers=hd).json()["dias_aviso"] == 3,
              "los días de aviso que elige Leo valen también para la app del empleado", r.text)
    en_la_pc(vencimientos.definir_dias_aviso, 14, usuario="Leo")
    r = pedir(c, "POST", f"/api/vencimientos/{lista_leo['lista'][1]['id']}/resolver", ejemplo="vencimiento_resolver",
              json={})
    verificar(r.json()["resolucion"] == "Resuelto" and r.json()["resuelto"] is True
              and r.json()["deposito"] == "Galpón Norte", "el motivo es opcional", r.text)
    r = pedir(c, "GET", "/api/vencimientos?filtro=resueltos", ejemplo="vencimientos")
    verificar(len(r.json()["lista"]) == 2 and pedir(c, "GET", "/api/vencimientos").json()["lista"] == [],
              "lo resuelto sale de los pendientes y queda en «resueltos»", r.text)
    for metodo, ruta, cuerpo, status, codigo_error in (
            ("PUT", "/api/config/vencimientos", {"dias_aviso": 0}, 422, "dato_invalido"),
            ("PUT", "/api/config/vencimientos", {"dias_aviso": "14"}, 422, "dato_invalido"),
            ("POST", "/api/vencimientos", dict(pedido, fecha="2026-02-30", operacion="op-leo-0003"), 400, "dato_invalido"),
            ("POST", "/api/vencimientos", dict(pedido, codigo="0000000", operacion="op-leo-0004"), 404, "no_existe"),
            ("POST", "/api/vencimientos/9999/resolver", {}, 404, "vencimiento_no_existe"),
            ("GET", "/api/vencimientos?filtro=todo", None, 422, "dato_invalido")):
        r = pedir(c, metodo, ruta, esperado=status, json=cuerpo)
        verificar(r.json().get("codigo") == codigo_error, f"{metodo} {ruta} con {cuerpo} da {status} {codigo_error}",
                  r.text)

    # ================================================================= #
    # Lo que se quitó del carrito en la Caja
    # ================================================================= #
    r = pedir(c, "GET", "/api/lineas-eliminadas")
    verificar(r.json() == {"total": 0, "hoy": {"lineas": 0, "importe": 0}, "lista": []},
              "si no se quitó nada, viene vacío", r.text)
    en_la_pc(audit.registrar_linea_eliminada, codigo=B.FIDEOS, nombre="Fideos Guisero 500g", cantidad=2,
             precio_unitario=3000, usuario="El Galpón Del Nono")
    en_la_pc(audit.registrar_linea_eliminada, codigo=B.COCA, nombre="Coca Cola 2,25 L", cantidad=1,
             precio_unitario=2000, usuario="El Galpón Del Nono")
    con = sqlite3.connect(RUTA_DB)      # simula: la de los fideos fue ayer
    con.execute("UPDATE Lineas_Eliminadas SET fecha_hora = ? WHERE producto_codigo = ?",
                (f"{dia(-1)}T20:15:00.000", B.FIDEOS))
    con.commit()
    con.close()
    r = pedir(c, "GET", "/api/lineas-eliminadas", ejemplo="lineas_eliminadas")
    j, del_panel = r.json(), en_la_pc(audit.listar_lineas_eliminadas)
    verificar(j["total"] == 2 and j["hoy"] == {"lineas": 1, "importe": 2000}
              and [(x["fecha_hora"], x["codigo"], x["subtotal"]) for x in j["lista"]]
              == [(x["fecha_hora"], x["producto_codigo"], x["subtotal"]) for x in del_panel],
              "lo que se quitó del carrito se ve igual que en el Panel, con lo de hoy sumado", f"{j}")
    verificar(len(pedir(c, "GET", "/api/lineas-eliminadas?limite=1").json()["lista"]) == 1, "y con su límite", "límite")

    # ================================================================= #
    # Cada escritura queda anotada
    # ================================================================= #
    for h in __import__("logging").getLogger("api_celular.cambios").handlers:
        h.flush()
    with open(os.path.join(TMP, "logs", "api_celular_cambios.log"), encoding="utf-8") as f:
        anotados = [json.loads(x) for x in f if x.strip()]
    acciones = {x["accion"] for x in anotados}
    esperadas = {"ficha_guardar", "producto_alta", "ajuste_aplicar", "ganancia_aplicar", "oferta_crear",
                 "oferta_cancelar", "umbral_propio_guardar", "umbral_propio_quitar", "vencimiento_anotar",
                 "vencimiento_resolver", "vencimientos_dias_aviso"}
    ficha = next(x for x in anotados if x["accion"] == "ficha_guardar")
    verificar(esperadas <= acciones and ficha["antes"]["nombre"] == "Yerba Mate 1kg"
              and ficha["despues"]["nombre"] == "Yerba Mate Suave 1kg" and ficha["usuario"] == "dueño",
              "cada cambio queda en api_celular_cambios.log con el antes, el después y quién",
              f"faltan {esperadas - acciones}; {ficha}")

# ===================================================================== #
# Con la base vieja, y sin base: se dice y no se toca nada
# ===================================================================== #
VISTA = {"nombre": "x", "categoria": None, "subrubro": None}
OFERTA = {"codigo": B.CAFE, "tipo_descuento": "PORCENTAJE", "valor": 5, "dias": 2}
AJUSTE = {"sobre": "costo", "porcentaje": 5}
PEDIDOS = [
    ("PUT", f"/api/ficha/{B.CAFE}", dict(VISTA, esperado=VISTA)),
    ("POST", "/api/ajustes/previsualizar", dict(AJUSTE, codigos=[B.CAFE])),
    ("POST", "/api/ajustes/aplicar", dict(AJUSTE, productos=[{"codigo": B.CAFE, "precio": 1, "costo": 1}])),
    ("POST", "/api/ganancia/previsualizar", {"codigos": [B.CAFE], "margen": 30}),
    ("POST", "/api/ganancia/aplicar", {"codigos": [B.CAFE], "margen": 30}),
    ("GET", "/api/ofertas", None), ("POST", "/api/ofertas/previsualizar", OFERTA),
    ("POST", "/api/ofertas", dict(OFERTA, precio_normal=1)), ("POST", "/api/ofertas/1/cancelar", {}),
    ("GET", "/api/config/umbrales-propios", None),
    ("PUT", f"/api/config/umbrales-propios/{B.CAFE}", {"stock_minimo": 1, "stock_maximo": 1}),
    ("DELETE", f"/api/config/umbrales-propios/{B.CAFE}", None),
    ("GET", "/api/vencimientos", None),
    ("POST", "/api/vencimientos", {"codigo": B.CAFE, "fecha": dia(5), "operacion": "op-vieja-0001"}),
    ("POST", "/api/vencimientos/1/resolver", {}), ("PUT", "/api/config/vencimientos", {"dias_aviso": 9}),
    ("GET", "/api/lineas-eliminadas", None),
]


def rutas_nuevas(app) -> set:
    """Las rutas de Leo que no están en el contrato 3: si se agrega una, esta
    prueba obliga a sumarla a PEDIDOS. Las de la voz las mira
    test_api_celular_contrato_5.py."""
    from fastapi.routing import APIRoute
    todas = {(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods}
    viejas = {("GET", "/api/depositos"), ("GET", "/api/depositos/movimientos"), ("GET", "/api/depositos/{deposito_id}")}
    del_3 = B.cargar_fixture(3)["ejemplos"].values()
    conocidas = {(e["metodo"], re.sub(r"^(/api/(?:productos|precios))/\d+$", r"\1/{codigo:path}",
                                      re.sub(r"^/api/filtros/.+$", "/api/filtros/{nombre:path}",
                                             e["ruta"].split("?")[0]))) for e in del_3}
    return {x for x in todas if not x[1].startswith(("/api/deposito/", "/api/voz/"))} - viejas - conocidas


def con_forma(ruta: str) -> str:
    ruta = re.sub(r"^/api/(ficha|config/umbrales-propios)/.+$", r"/api/\1/{codigo:path}", ruta)
    ruta = re.sub(r"^/api/ofertas/\d+/", "/api/ofertas/{oferta_id}/", ruta)
    return re.sub(r"^/api/vencimientos/\d+/", "/api/vencimientos/{vencimiento_id}/", ruta)


probadas = {(m, con_forma(ruta)) for m, ruta, _ in PEDIDOS}
verificar(rutas_nuevas(app) == probadas, f"las {len(PEDIDOS)} rutas nuevas se prueban con la base vieja y sin base",
          f"sin probar: {rutas_nuevas(app) - probadas}; de más: {probadas - rutas_nuevas(app)}")

VIEJA = os.path.join(RAIZ_TMP, "vieja")
db.cerrar_conexion()
B.copiar_instalacion(TMP, VIEJA)
con = sqlite3.connect(os.path.join(VIEJA, "database", "stock.db"))
con.execute("ALTER TABLE Productos DROP COLUMN subrubro")
con.commit()
con.close()
ruta_vieja = usar_instalacion(VIEJA)
app = api_celular.crear_app()
with B.cliente(app) as c:
    huella, malos = B.volcado_base(ruta_vieja), []
    for metodo, ruta, cuerpo in PEDIDOS:
        r = c.request(metodo, ruta, headers=H, json=cuerpo)
        if r.status_code != 503 or r.json().get("codigo") != "base_desactualizada":
            malos.append((metodo, ruta, r.status_code, r.text[:120]))
    verificar(not malos and B.volcado_base(ruta_vieja) == huella,
              "con una base sin migrar, cada una da 503 base_desactualizada y no toca nada", f"{malos}")

# Sin las tablas de los vencimientos (una PC que no pasó por el Actualizador):
# solo los vencimientos dicen que falta actualizar.
SIN_VENC = os.path.join(RAIZ_TMP, "sin_vencimientos")
usar_instalacion(TMP)
B.copiar_instalacion(TMP, SIN_VENC)
con = sqlite3.connect(os.path.join(SIN_VENC, "database", "stock.db"))
for tabla in db.TABLAS_VENCIMIENTOS:
    con.execute(f"DROP TABLE {tabla}")
con.commit()
con.close()
usar_instalacion(SIN_VENC)
app = api_celular.crear_app()
with B.cliente(app) as c:
    estados = {(m, ruta): c.request(m, ruta, headers=H, json=cuerpo).status_code for m, ruta, cuerpo in PEDIDOS}
    de_vencimientos = {k for k in estados if "vencimientos" in k[1]}
    verificar({k for k, v in estados.items() if v == 503} == de_vencimientos and len(de_vencimientos) == 4,
              "sin las tablas de los vencimientos, solo eso pide actualizar: lo demás de Leo anda", f"{estados}")

VACIA = os.path.join(RAIZ_TMP, "vacia")
os.makedirs(VACIA)
shutil.copytree(os.path.join(TMP, "api_celular"), os.path.join(VACIA, "api_celular"))
usar_instalacion(VACIA)
app = api_celular.crear_app()
with B.cliente(app) as c:
    malos = [(m, ruta) for m, ruta, cuerpo in PEDIDOS
             if c.request(m, ruta, headers=H, json=cuerpo).json().get("codigo") != "base_no_disponible"]
    verificar(not malos and not os.path.exists(os.path.join(VACIA, "database")),
              "sin base, cada una da 503 base_no_disponible y no crea una vacía", f"{malos}")
db.cerrar_conexion()
api_celular.cerrar_logs()

# ===================================================================== #
# La forma: el contrato compartido con la app
# ===================================================================== #
filtrados = [t[:200] for t in textos if B.TOKEN_REMOTO in t or "BOT-DE-PRUEBA" in t]
verificar(not filtrados, f"ninguna de las {len(textos)} respuestas trae un token (regla 4)", f"{filtrados}")


# Lo que en ESA respuesta no puede venir con nada: se dice a mano (y no "lo que
# salió null"), así un dato que la prueba no llegó a ejercitar lleno salta.
SIEMPRE_NULL = [
    "alta_con_costos.oferta", "alta_con_costos.subrubro",              # recién nace: el alta no los pide
    "ganancia_previsualizar[].nota", "ganancia_aplicar[].nota",        # las notas son del ajuste al costo
    "vencimiento_anotar.resolucion", "vencimiento_anotar.resuelto_en",  # recién anotado
    "vencimiento_anotar.resuelto_por",
]


def anulables_de(ejemplos: dict) -> dict:
    """Lo que alguna respuesta trajo en null, con el tipo que tiene cuando viene."""
    muestras = B.Contrato({"ejemplos": ejemplos}).tipos
    return {ruta: f"{sorted(tipos - {'null'})[0]}|null" for ruta, tipos in muestras.items()
            if "null" in tipos and tipos - {"null"}}


if ESCRIBIR and not fallos:
    with open(B.ruta_fixture(4), "w", encoding="utf-8") as f:
        json.dump({"descripcion": "Ejemplos REALES de lo que la API del celular agregó en el contrato 4 (lo de "
                                  "antes está en contrato_api_celular_v3.json). Lo escribe "
                                  "tests/test_api_celular_contrato_4.py --escribir; lo leen esa prueba y "
                                  "test/contrato_4_test.dart. No se edita a mano.",
                   "contrato": 4, "firma": api_celular.FIRMA, "ejemplos": ejemplos,
                   "tipos_anulables": anulables_de(ejemplos), "siempre_null": SIEMPRE_NULL},
                  f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"Escrito {B.ruta_fixture(4)} ({len(ejemplos)} ejemplos)")

contrato = B.Contrato(B.cargar_fixture(4))
fx = contrato.fixture
verificar(fx["contrato"] == 4 <= api_celular.CONTRATO and fx["firma"] == api_celular.FIRMA,
          "la API sigue cumpliendo el contrato 4", f"{fx['contrato']} {fx['firma']}")
errores = contrato.errores_del_fixture()
verificar(not errores, "el fixture del contrato 4 es válido (cada anulable aparece lleno y vacío)", f"{errores}")
verificar(set(fx["ejemplos"]) == set(ejemplos), f"se compararon los {len(ejemplos)} ejemplos",
          f"solo en el fixture {set(fx['ejemplos']) - set(ejemplos)}, solo en la prueba {set(ejemplos) - set(fx['ejemplos'])}")
errores = []
for nombre, e in ejemplos.items():
    en_fx = fx["ejemplos"].get(nombre, {})
    if (e["metodo"], ruta_normalizada(e["ruta"]), e["status"]) != (
            en_fx.get("metodo"), ruta_normalizada(en_fx.get("ruta", "")), en_fx.get("status")):
        errores.append(f"{nombre}: {e['metodo']} {e['ruta']} {e['status']} contra {en_fx.get('ruta')}")
    if set(e.get("pedido") or {}) != set(en_fx.get("pedido") or {}):
        errores.append(f"{nombre}: el pedido lleva {sorted(e.get('pedido') or {})}")
    for respuesta in e["respuestas"]:
        errores += contrato.comparar(respuesta, nombre)
verificar(not errores, "todas las respuestas reales tienen la forma del contrato 4",
          "no cumplen el contrato:\n    " + "\n    ".join(sorted(set(errores))))

db.usar_solo_base_existente(None)
shutil.rmtree(RAIZ_TMP, ignore_errors=True)
print()
if fallos:
    print(f"=== {len(fallos)} FALLA(S) API CELULAR (CONTRATO 4) ===")
    for x in fallos:
        print(" -", x[:600])
    sys.exit(1)
print("=== API CELULAR (CONTRATO 4) OK ===")

"""La API del celular para los vencimientos, del lado del empleado del depósito.

Levanta la API de verdad (la misma ApiCelular que usa Leo, puerto 8766) sobre
una base armada con main y mira, por HTTP:

- Que el empleado anote una fecha (opcional: cantidad y depósito también) y
  la vea en la lista para avisar con lo que le falta, contado con la fecha
  de la PC; y que el número de operación haga seguro reintentar.
- Que los datos mal armados se rechacen con el código que la app explica
  (422 si viene mal armado, 400 si la fecha no existe, 404 si el producto o
  la fecha anotada no existen).
- Que resolver deje de avisar y repetirlo no cambie nada.
- Que Leo, con SU token, no entre a estas rutas: desde el contrato 4 tiene
  las suyas (/api/vencimientos, ver test_api_celular_contrato_4.py), sobre los
  mismos datos.
- Que los días de aviso los elija solo Leo: el empleado los ve, no los cambia.
- Que con una base sin las tablas de los vencimientos SOLO esto diga "falta
  actualizar la PC" (503): cargar mercadería y lo de Leo siguen andando.
- Que lo que anota Leo en el Panel le llegue al empleado.
"""
import os
import sqlite3
import sys
import tempfile
from datetime import date, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import _base_celular as B  # noqa: E402  (agrega la raíz del repo al path)
from pos_core import acceso_celular, db, paths, vencimientos  # noqa: E402

fallos = []
PIN_DEP = "730591"
HOY = date.today()


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)
    return condicion


def dia(n):
    return (HOY + timedelta(days=n)).isoformat()


RAIZ_TMP = tempfile.mkdtemp(prefix="api_vencimientos_")
TMP = os.path.join(RAIZ_TMP, "instalacion")
os.makedirs(TMP)
B.armar_base(TMP)
acceso_celular.definir_pin_dueno(B.PIN)
acceso_celular.definir_pin_deposito(PIN_DEP)

from services import api_celular  # noqa: E402

api_celular.configurar_logs("servicio")

app = api_celular.crear_app()
with B.cliente(app) as c:
    r = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP})
    h = B.auth(r.json()["token"])
    hl = B.auth(B.login(c))
    norte = c.post("/api/deposito/depositos", headers=h,
                   json={"nombre": "Galpón Norte", "operacion": "op-crear-0001"}).json()["id"]

    r = c.get("/api/deposito/vencimientos", headers=h)
    verificar(r.status_code == 200 and r.json()["lista"] == [] and r.json()["dias_aviso"] == 14
              and r.json()["hoy"] == HOY.isoformat() and r.json()["vencidos"] == 0,
              "sin nada anotado: lista vacía, avisa con 14 días y dice la fecha de la PC", f"vacía: {r.status_code} {r.text}")

    cuerpo = {"codigo": B.YERBA, "fecha": dia(10), "cantidad": 24, "deposito_id": norte,
              "operacion": "op-venc-0001"}
    r = c.post("/api/deposito/vencimientos", headers=h, json=cuerpo)
    r2 = c.post("/api/deposito/vencimientos", headers=h, json=cuerpo)
    verificar(r.status_code == 200 and r.json()["estado"] == "por_vencer" and r.json()["dias_restantes"] == 10
              and r.json()["deposito"] == "Galpón Norte" and r.json()["usuario"] == "depósito (celular)"
              and r2.json()["repetida"] is True and r2.json()["cantidad"] == 24,
              "el empleado anota que 24 vencen en 10 días; repetirlo con la misma operación no los suma",
              f"anotar: {r.status_code} {r.text} / {r2.text}")
    venc_id = r.json()["id"]
    r = c.post("/api/deposito/vencimientos", headers=h,
               json={"codigo": B.CAFE, "fecha": dia(-1), "operacion": "op-venc-0002"})
    verificar(r.status_code == 200 and r.json()["estado"] == "vencido" and r.json()["deposito"] is None
              and r.json()["cantidad"] is None,
              "sin cantidad ni depósito también se anota (queda en el local)", f"mínimo: {r.status_code} {r.text}")
    r = c.post("/api/deposito/vencimientos", headers=h,
               json={"codigo": B.FIDEOS, "fecha": dia(40), "cantidad": 6, "operacion": "op-venc-0003"})

    r = c.get("/api/deposito/vencimientos", headers=h)
    j = r.json()
    verificar([x["codigo"] for x in j["lista"]] == [B.CAFE, B.YERBA] and j["vencidos"] == 1 and j["por_vencer"] == 1
              and j["pendientes"] == 3,
              "la lista para avisar trae lo vencido y lo por vencer (lo de dentro de 40 días no)", f"avisar: {j}")
    r = c.get("/api/deposito/vencimientos", headers=h, params={"filtro": "pendientes", "deposito_id": norte})
    verificar([x["codigo"] for x in r.json()["lista"]] == [B.YERBA], "se puede pedir lo de un depósito",
              f"por depósito: {r.text}")
    r = c.get("/api/deposito/vencimientos", headers=h, params={"filtro": "todo"})
    verificar(r.status_code == 422, "un filtro que no existe da 422", f"filtro malo: {r.status_code}")

    for malo, campo in (({"fecha": "20/12/2026"}, "fecha"), ({"cantidad": "3"}, "cantidad"),
                        ({"cantidad": 0}, "cantidad"), ({"operacion": "corta"}, "operacion"),
                        ({"deposito_id": "1"}, "deposito_id")):
        r = c.post("/api/deposito/vencimientos", headers=h, json={**cuerpo, "operacion": "op-venc-0099", **malo})
        verificar(r.status_code == 422 and r.json().get("campo") == campo,
                  f"un dato mal armado en «{campo}» ({list(malo.values())[0]!r}) da 422 sin anotar nada",
                  f"{malo}: {r.status_code} {r.text}")
    r = c.post("/api/deposito/vencimientos", headers=h, json=dict(cuerpo, fecha="2026-02-30", operacion="op-venc-0098"))
    verificar(r.status_code == 400 and r.json()["codigo"] == "dato_invalido" and "calendario" in r.json()["detail"],
              "una fecha que no existe da 400 con un texto que se entiende", f"30/2: {r.status_code} {r.text}")
    r = c.post("/api/deposito/vencimientos", headers=h, json=dict(cuerpo, codigo="NO-EXISTE", operacion="op-venc-0097"))
    verificar(r.status_code == 404 and r.json()["codigo"] == "no_existe", "un código que no existe da 404 no_existe",
              f"no existe: {r.status_code} {r.text}")
    r = c.post("/api/deposito/vencimientos", headers=h, json=dict(cuerpo, deposito_id=999, operacion="op-venc-0096"))
    verificar(r.status_code == 404 and r.json()["codigo"] == "deposito_no_existe",
              "un depósito que no existe da 404 deposito_no_existe", f"depósito: {r.status_code} {r.text}")
    r = c.post("/api/deposito/vencimientos", headers=h, json=dict(cuerpo, codigo=B.CAFE, operacion="op-venc-0001"))
    verificar(r.status_code == 409 and r.json()["codigo"] == "operacion_usada",
              "una operación usada para otra cosa da 409 operacion_usada", f"op usada: {r.status_code} {r.text}")

    r = c.post(f"/api/deposito/vencimientos/{venc_id}/resolver", headers=h, json={"motivo": "Se pasó al local"})
    r2 = c.post(f"/api/deposito/vencimientos/{venc_id}/resolver", headers=h, json={"motivo": "Otra cosa"})
    verificar(r.status_code == 200 and r.json()["resuelto"] is True and r.json()["resolucion"] == "Se pasó al local"
              and r2.json()["repetida"] is True and r2.json()["resolucion"] == "Se pasó al local",
              "resolver deja anotado por qué, y repetirlo no lo pisa", f"resolver: {r.text} / {r2.text}")
    verificar(venc_id not in [x["id"] for x in c.get("/api/deposito/vencimientos", headers=h).json()["lista"]],
              "lo resuelto deja de avisar", "sigue en la lista")
    r = c.post("/api/deposito/vencimientos/9999/resolver", headers=h, json={})
    verificar(r.status_code == 404 and r.json()["codigo"] == "vencimiento_no_existe",
              "resolver uno que no existe da 404 vencimiento_no_existe", f"{r.status_code} {r.text}")

    for metodo, url in (("GET", "/api/deposito/vencimientos"), ("POST", "/api/deposito/vencimientos"),
                        ("POST", f"/api/deposito/vencimientos/{venc_id}/resolver")):
        r = c.request(metodo, url, headers=hl, json=cuerpo if metodo == "POST" else None)
        verificar(r.status_code == 401, f"Leo con su token no entra a {metodo} {url} (tiene las suyas)",
                  f"Leo en {url}: {r.status_code}")
    r = c.put("/api/config/vencimientos", headers=h, json={"dias_aviso": 90})
    verificar(r.status_code == 401 and c.get("/api/deposito/vencimientos", headers=h).json()["dias_aviso"] == 14,
              "el empleado no puede cambiar con cuántos días se avisa (eso lo elige Leo)",
              f"días de aviso con el token del empleado: {r.status_code} {r.text}")

    # Lo que Leo anota en el Panel (directo en pos_core), con los días que eligió.
    vencimientos.definir_dias_aviso(60, usuario="Leo")
    vencimientos.anotar(B.ALFAJOR, dia(50), cantidad=12, usuario="Leo")
    db.cerrar_conexion()
    j = c.get("/api/deposito/vencimientos", headers=h).json()
    verificar(j["dias_aviso"] == 60 and B.ALFAJOR in [x["codigo"] for x in j["lista"]]
              and B.FIDEOS in [x["codigo"] for x in j["lista"]],
              "si Leo pone 60 días en el Panel, el celular avisa lo de dentro de 40 y 50 días (y ve lo que anotó Leo)",
              f"con 60 días: {j}")

db.cerrar_conexion()
with open(os.path.join(TMP, "logs", "api_celular_cambios.log"), encoding="utf-8") as f:
    cambios_log = f.read()
verificar("vencimiento_anotar" in cambios_log and "vencimiento_resolver" in cambios_log,
          "anotar y resolver quedan en api_celular_cambios.log", "log de cambios")

# ===================================================================== #
# Base sin las tablas de los vencimientos: solo esto pide actualizar
# ===================================================================== #
VIEJA = os.path.join(RAIZ_TMP, "vieja")
os.makedirs(os.path.join(VIEJA, "database"))
con = sqlite3.connect(os.path.join(VIEJA, "database", "stock.db"))
con.executescript(db._schema_sql().split("-- VENCIMIENTOS (diciembre")[0])
con.close()
with open(os.path.join(VIEJA, "config.ini"), "w", encoding="utf-8") as f:
    f.write(B.CONFIG_INI)
db.cerrar_conexion()
paths.set_base_override(VIEJA)
db.usar_solo_base_existente(os.path.join(VIEJA, "database", "stock.db"))
from pos_core import panel_celular  # noqa: E402
panel_celular.olvidar_cache_columnas()
acceso_celular.definir_pin_dueno(B.PIN)
acceso_celular.definir_pin_deposito(PIN_DEP)
from pos_core import products  # noqa: E402
products.crear_producto(codigo="L1", nombre="LECHE", precio_venta=1500, usuario="t")
db.cerrar_conexion()
app = api_celular.crear_app()
with B.cliente(app) as c:
    h = B.auth(c.post("/api/deposito/auth/login", json={"pin": PIN_DEP}).json()["token"])
    r = c.get("/api/deposito/vencimientos", headers=h)
    verificar(r.status_code == 503 and r.json()["codigo"] == "base_desactualizada"
              and "vencimientos" in r.json()["detail"],
              "con la base sin las tablas, los vencimientos dicen que falta actualizar la PC (503, no 500)",
              f"vencimientos en base vieja: {r.status_code} {r.text}")
    r = c.post("/api/deposito/depositos", headers=h, json={"nombre": "Galpón", "operacion": "op-crear-0001"})
    r2 = c.post(f"/api/deposito/depositos/{r.json().get('id')}/movimiento", headers=h,
                json={"codigo": "L1", "accion": "sumar", "cantidad": 3, "operacion": "op-sumar-0001"})
    verificar(r.status_code == 200 and r2.status_code == 200,
              "pero el empleado sigue creando depósitos y cargando mercadería", f"depósito: {r.text} / {r2.text}")
    r = c.get("/api/dashboard", headers=B.auth(B.login(c)))
    verificar(r.status_code == 200, "y la app de Leo anda", f"dashboard: {r.status_code}")
db.cerrar_conexion()

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

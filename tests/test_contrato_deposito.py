"""La API del depósito contesta lo que la app "Otter Depósito" espera.

El archivo apps/movil_deposito/test/fixtures/contrato_deposito_v1.json tiene
un ejemplo REAL de cada respuesta que usa la app del empleado (las buenas y
los errores que la app explica). Lo leen dos lados:

- esta prueba, que levanta la API de verdad, pide todo de nuevo y compara la
  FORMA de cada respuesta (claves y tipos) con el archivo;
- test/contrato_test.dart de la app, que parsea cada ejemplo con modelos.dart.

Si la API cambia un campo y la app no, se rompe en el celular del empleado y
acá no se ve: por eso las dos puntas miran el mismo archivo. Cuando el cambio
es a propósito, se regenera con

    venv/bin/python tests/test_contrato_deposito.py --escribir

y se ajusta modelos.dart hasta que `flutter test` vuelva a verde.
"""
import json
import os
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import _base_celular as B  # noqa: E402  (agrega la raíz del repo al path)

FIXTURE = os.path.join(B.RAIZ, "apps", "movil_deposito", "test", "fixtures", "contrato_deposito_v1.json")
PIN_DEP = "730591"
fallos = []


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)
    return condicion


def forma(valor):
    """La forma de un JSON: claves y tipos (null vale como comodín)."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        return "bool"
    if isinstance(valor, (int, float)):
        return "number"
    if isinstance(valor, str):
        return "string"
    if isinstance(valor, list):
        formas = [forma(v) for v in valor]
        return ["lista", formas[0] if formas else None]
    if isinstance(valor, dict):
        return {k: forma(v) for k, v in sorted(valor.items())}
    return type(valor).__name__


def diferencias(real, esperada, ruta="") -> list:
    if real is None or esperada is None:
        return []
    if isinstance(esperada, dict):
        if not isinstance(real, dict):
            return [f"{ruta or '.'}: vino {real!r} y el contrato dice un objeto"]
        salida = []
        faltan, sobran = sorted(set(esperada) - set(real)), sorted(set(real) - set(esperada))
        if faltan or sobran:
            salida.append(f"{ruta or '.'}: faltan {faltan}, sobran {sobran}")
        for k in set(esperada) & set(real):
            salida += diferencias(real[k], esperada[k], f"{ruta}.{k}")
        return salida
    if isinstance(esperada, list):
        if not isinstance(real, list):
            return [f"{ruta}: vino {real!r} y el contrato dice una lista"]
        return diferencias(real[1], esperada[1], f"{ruta}[]")
    return [] if real == esperada else [f"{ruta}: vino {real} y el contrato dice {esperada}"]


# --------------------------------------------------------------------- #
# Una sesión de verdad del empleado, anotando cada respuesta
# --------------------------------------------------------------------- #
from pos_core import acceso_celular, depositos  # noqa: E402

TMP = tempfile.mkdtemp(prefix="contrato_deposito_")
B.armar_base(TMP)
acceso_celular.definir_pin_dueno(B.PIN)

from services import api_celular  # noqa: E402

api_celular.configurar_logs("servicio")
ejemplos = {}


def anotar(nombre, respuesta, status=200):
    if respuesta.status_code != status:
        fallos.append(f"{nombre}: dio {respuesta.status_code} y se esperaba {status}: {respuesta.text[:300]}")
        print("FALLA:", fallos[-1])
        return None
    cuerpo = respuesta.json()
    ejemplos.setdefault(nombre, {"status": status, "respuestas": []})["respuestas"].append(cuerpo)
    return cuerpo


app = api_celular.crear_app()
with B.cliente(app) as c:
    anotar("salud", c.get("/api/salud"))
    anotar("estado", c.get("/api/deposito/estado"))                       # sin PIN todavía
    acceso_celular.definir_pin_deposito(PIN_DEP)
    anotar("estado", c.get("/api/deposito/estado"))
    anotar("error", c.post("/api/deposito/auth/login", json={"pin": "999999"}), 401)
    app.state.bloqueo.registrar_exito(B.IP_CELULAR)
    token = anotar("login", c.post("/api/deposito/auth/login", json={"pin": PIN_DEP}))["token"]
    h = B.auth(token)
    anotar("error", c.get("/api/deposito/depositos", headers={"Authorization": "Bearer x"}), 401)

    anotar("depositos", c.get("/api/deposito/depositos", headers=h))      # vacía
    norte = anotar("deposito_resumen", c.post("/api/deposito/depositos", headers=h,
                                              json={"nombre": "Galpón Norte", "operacion": "op-crear-0001"}))["id"]
    sur = anotar("deposito_resumen", c.post("/api/deposito/depositos", headers=h,
                                            json={"nombre": "Depósito Sur", "operacion": "op-crear-0002"}))["id"]
    anotar("deposito_resumen", c.put(f"/api/deposito/depositos/{sur}", headers=h,
                                     json={"nombre": "Depósito Sur (ruta 33)", "operacion": "op-renom-0001"}))
    anotar("error", c.post("/api/deposito/depositos", headers=h,
                           json={"nombre": "galpon norte", "operacion": "op-crear-0003"}), 409)

    mov = {"codigo": B.YERBA, "accion": "sumar", "cantidad": 24, "operacion": "op-sumar-0001"}
    anotar("resultado", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h, json=mov))
    anotar("resultado", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h, json=mov))   # repetida
    anotar("resultado", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
                               json={"codigo": B.CAFE, "accion": "corregir", "cantidad": 6, "esperado": 0,
                                     "operacion": "op-corr-0001"}))
    anotar("error", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
                           json={"codigo": B.YERBA, "accion": "corregir", "cantidad": 3, "esperado": 1,
                                 "operacion": "op-corr-0002"}), 409)
    anotar("error", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
                           json={"codigo": B.CAFE, "accion": "restar", "cantidad": 50,
                                 "operacion": "op-rest-0001"}), 409)
    anotar("error", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
                           json={"codigo": "NO-EXISTE", "accion": "sumar", "cantidad": 1,
                                 "operacion": "op-sumar-0009"}), 404)
    anotar("error", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
                           json={"codigo": B.YERBA, "accion": "sumar", "cantidad": "3",
                                 "operacion": "op-sumar-0010"}), 422)

    anotar("traspaso", c.post(f"/api/deposito/depositos/{norte}/traspaso", headers=h,
                              json={"codigo": B.YERBA, "cantidad": 4, "destino": "local",
                                    "operacion": "op-local-0001"}))
    anotar("traspaso", c.post(f"/api/deposito/depositos/{norte}/traspaso", headers=h,
                              json={"codigo": B.YERBA, "cantidad": 10, "destino": sur, "operacion": "op-tras-0001"}))

    anotar("resultado", c.post(f"/api/deposito/depositos/{sur}/alta", headers=h,
                               json={"codigo": "7799001", "nombre": "Galletitas del depósito", "precio_venta": 1350.0,
                                     "cantidad": 48, "categoria": "ALMACEN", "operacion": "op-alta-0001"}))
    anotar("error", c.post(f"/api/deposito/depositos/{sur}/alta", headers=h,
                           json={"codigo": B.YERBA, "nombre": "Otra", "precio_venta": 10.0, "cantidad": 1,
                                 "operacion": "op-alta-0002"}), 409)

    anotar("depositos", c.get("/api/deposito/depositos", headers=h))
    anotar("deposito", c.get(f"/api/deposito/depositos/{norte}", headers=h))
    anotar("error", c.get("/api/deposito/depositos/999", headers=h), 404)
    anotar("movimientos", c.get(f"/api/deposito/depositos/{norte}/movimientos", headers=h))
    anotar("catalogo", c.get("/api/deposito/productos", headers=h, params={"q": "a"}))
    anotar("producto", c.get(f"/api/deposito/productos/{B.YERBA}", headers=h))
    anotar("valores", c.get("/api/deposito/catalogo/valores", headers=h, params={"campo": "categoria"}))

    anotar("error", c.delete(f"/api/deposito/depositos/{norte}", headers=h,
                             params={"operacion": "op-elim-0001"}), 409)
    anotar("resultado", c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
                               json={"codigo": B.CAFE, "accion": "corregir", "cantidad": 0, "esperado": 6,
                                     "operacion": "op-corr-0003"}))
    anotar("quitado", c.post(f"/api/deposito/depositos/{norte}/quitar", headers=h,
                             json={"codigo": B.CAFE, "operacion": "op-quit-0001"}))

    anotar("cambios", c.get("/api/deposito/cambios-precio", headers=h))   # sin cursor
    cursor = depositos.ultimo_cambio_de_precio()
    hl = B.auth(B.login(c))
    for codigo, nuevo in ((B.FIDEOS, 3300), (B.ALFAJOR, 900)):
        vista = c.get(f"/api/precios/{codigo}", headers=hl).json()
        c.put(f"/api/precios/{codigo}", headers=hl, json={"precio_final": nuevo, "esperado": vista["crudos"]})
    anotar("cambios", c.get("/api/deposito/cambios-precio", headers=h, params={"desde": cursor}))
    anotar("cambios", c.get("/api/deposito/cambios-precio", headers=h, params={"desde": cursor + 999}))
    anotar("historial", c.get("/api/deposito/cambios-precio/historial", headers=h))

    # Vencimientos (opcionales): la lista vacía, anotar (con y sin cantidad y
    # depósito, repetida, junta), la lista con cada estado, resolver y errores.
    from datetime import date, timedelta
    hoy = date.today()
    anotar("vencimientos", c.get("/api/deposito/vencimientos", headers=h))
    venc = {"codigo": B.YERBA, "fecha": (hoy + timedelta(days=10)).isoformat(), "cantidad": 12,
            "deposito_id": norte, "nota": "Tanda del lunes", "operacion": "op-venc-0001"}
    venc_id = anotar("vencimiento", c.post("/api/deposito/vencimientos", headers=h, json=venc))["id"]
    anotar("vencimiento", c.post("/api/deposito/vencimientos", headers=h, json=venc))            # repetida
    anotar("vencimiento", c.post("/api/deposito/vencimientos", headers=h,
                                 json=dict(venc, cantidad=6, nota=None, operacion="op-venc-0002")))  # junta
    anotar("vencimiento", c.post("/api/deposito/vencimientos", headers=h,
                                 json={"codigo": B.CAFE, "fecha": (hoy - timedelta(days=3)).isoformat(),
                                       "operacion": "op-venc-0003"}))
    anotar("vencimiento", c.post("/api/deposito/vencimientos", headers=h,
                                 json={"codigo": B.FIDEOS, "fecha": (hoy + timedelta(days=60)).isoformat(),
                                       "cantidad": 3, "operacion": "op-venc-0004"}))
    anotar("vencimientos", c.get("/api/deposito/vencimientos", headers=h))
    anotar("vencimientos", c.get("/api/deposito/vencimientos", headers=h, params={"filtro": "pendientes"}))
    anotar("vencimiento", c.post(f"/api/deposito/vencimientos/{venc_id}/resolver", headers=h,
                                 json={"motivo": "Se vendió o pasó al local"}))
    anotar("vencimientos", c.get("/api/deposito/vencimientos", headers=h, params={"filtro": "resueltos"}))
    anotar("error", c.post("/api/deposito/vencimientos", headers=h,
                           json=dict(venc, fecha="2026-02-30", operacion="op-venc-0005")), 400)
    anotar("error", c.post("/api/deposito/vencimientos/9999/resolver", headers=h, json={}), 404)

    acceso_celular.quitar_acceso_deposito()
    anotar("error", c.post("/api/deposito/auth/login", json={"pin": PIN_DEP}), 403)
    anotar("estado", c.get("/api/deposito/estado"))

# --------------------------------------------------------------------- #
# Escribir o comparar
# --------------------------------------------------------------------- #
contenido = {
    "descripcion": "Ejemplos REALES de cada respuesta de la API del depósito (services/api_celular.py, "
                   "rutas /api/deposito/...). Lo escribe tests/test_contrato_deposito.py --escribir; lo leen esa "
                   "prueba y test/contrato_test.dart. No se edita a mano.",
    "firma": api_celular.FIRMA,
    "version": 1,
    "ejemplos": ejemplos,
}
if "--escribir" in sys.argv:
    os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
    with open(FIXTURE, "w", encoding="utf-8") as f:
        json.dump(contenido, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print(f"Escrito {FIXTURE} ({len(ejemplos)} ejemplos)")
else:
    with open(FIXTURE, encoding="utf-8") as f:
        guardado = json.load(f)
    verificar(guardado.get("firma") == api_celular.FIRMA and guardado.get("version") == 1,
              "el contrato es el de la API del celular, versión 1", f"cabecera del contrato: {guardado.get('firma')}")
    faltan = sorted(set(guardado["ejemplos"]) - set(ejemplos))
    sobran = sorted(set(ejemplos) - set(guardado["ejemplos"]))
    verificar(not faltan and not sobran, f"están los {len(ejemplos)} ejemplos del contrato",
              f"ejemplos que faltan {faltan} / que no están en el contrato {sobran}")
    for nombre, real in sorted(ejemplos.items()):
        esperado = guardado["ejemplos"].get(nombre)
        if esperado is None:
            continue
        errores = []
        formas_esperadas = [forma(r) for r in esperado["respuestas"]]
        for respuesta in real["respuestas"]:
            # Cada respuesta tiene que tener la forma de ALGUNO de los ejemplos guardados con ese nombre.
            candidatas = [diferencias(forma(respuesta), f) for f in formas_esperadas]
            if all(candidatas):
                errores.append(min(candidatas, key=len))
        verificar(not errores and real["status"] == esperado["status"],
                  f"«{nombre}» tiene la forma del contrato",
                  f"«{nombre}» cambió de forma: {errores[:3]} (status {real['status']} vs {esperado['status']}). "
                  f"Si es a propósito: --escribir y ajustar modelos.dart")

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

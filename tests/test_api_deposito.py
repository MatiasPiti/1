"""La API del celular para el empleado del depósito: entra a lo suyo y a nada más.

El empleado de Leo usa la app "Otter Depósito" contra la MISMA API del celular
que usa Leo (ApiCelular, puerto 8766), con un PIN propio. Lo que esta prueba
cuida, levantando la API de verdad sobre una base armada con main:

- Que el token del empleado NO entre a ninguna ruta de Leo (ventas, costos,
  precios, Telegram, facturas) y el de Leo no entre a las del depósito. Se
  prueba pegándole a TODAS las rutas que tenga la app (una ruta nueva entra
  sola a la prueba) y leyendo qué sesión pide cada una.
- Que los dos PIN no puedan ser iguales: con el mismo, el empleado entraría a
  la app de Leo (el APK es público).
- Que quitarle el acceso lo deje afuera AL INSTANTE, sin tocar a Leo.
- Que el empleado nunca vea costos ni márgenes.
- Que repetir una carga tras un corte no sume dos veces, por HTTP.
- Que el cambio de precio que hace Leo le llegue al empleado.
- Que con una base sin las tablas del depósito lo de Leo siga andando.
- Los verbos de consola: definir-pin-deposito y quitar-acceso-deposito.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

if len(sys.argv) >= 2 and sys.argv[1] == "--cli":
    # Un verbo de ApiCelular.exe como lo corre Windows, con getpass simulado
    # (las respuestas vienen en OTTER_PRUEBA_PINES, separadas por comas).
    import getpass
    _respuestas = [p for p in os.environ.get("OTTER_PRUEBA_PINES", "").split(",") if p]

    def _getpass(prompt=""):
        print(prompt, end="")
        if not _respuestas:
            raise EOFError
        return _respuestas.pop(0)

    getpass.getpass = _getpass
    from services import api_celular_servicio
    sys.exit(api_celular_servicio.main(sys.argv[2:]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _base_celular as B  # noqa: E402
from pos_core import paths  # noqa: E402

fallos = []
PIN_DEP = "730591"
PIN_DEP_2 = "918273"
COSTOS = {"precio_compra", "costo_sin_iva", "margen_ganancia"}


def verificar(condicion, texto_ok, texto_falla):
    if condicion:
        print("OK:", texto_ok)
    else:
        print("FALLA:", texto_falla)
        fallos.append(texto_falla)
    return condicion


def claves(valor):
    """Todas las claves de un JSON, a cualquier profundidad."""
    salida = set()
    if isinstance(valor, dict):
        for k, v in valor.items():
            salida.add(k)
            salida |= claves(v)
    elif isinstance(valor, list):
        for v in valor:
            salida |= claves(v)
    return salida


from pos_core import acceso_celular, db, depositos, sales  # noqa: E402

RAIZ_TMP = tempfile.mkdtemp(prefix="api_deposito_")
TMP = os.path.join(RAIZ_TMP, "instalacion")
os.makedirs(TMP)
B.armar_base(TMP)
RUTA_DB = os.path.join(TMP, "database", "stock.db")
acceso_celular.definir_pin_dueno(B.PIN)

from services import api_celular  # noqa: E402

api_celular.configurar_logs("servicio")


def usar_instalacion(tmp):
    db.cerrar_conexion()
    paths.set_base_override(tmp)
    db.usar_solo_base_existente(os.path.join(tmp, "database", "stock.db"))


def correr_cli(base, *args, pines=""):
    entorno = dict(os.environ, OTTER_PRUEBA_PINES=pines)
    argumentos = [sys.executable, os.path.abspath(__file__), "--cli", *args, "--base", base]
    return subprocess.run(argumentos, capture_output=True, text=True, timeout=180, env=entorno, input="", cwd=RAIZ)


def stock_local(codigo):
    con = sqlite3.connect(RUTA_DB)
    try:
        return con.execute("SELECT stock FROM Productos WHERE codigo = ?", (codigo,)).fetchone()[0]
    finally:
        con.close()


# ===================================================================== #
# Sin PIN del depósito
# ===================================================================== #
app = api_celular.crear_app()
with B.cliente(app) as c:
    r = c.get("/api/deposito/estado")
    verificar(r.status_code == 200 and r.json()["disponible"] is False and r.json()["motivo"] == "pin_no_definido",
              "sin PIN del depósito, /api/deposito/estado dice que falta definirlo (sin pedir sesión)",
              f"estado sin PIN: {r.status_code} {r.text}")
    r = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP})
    verificar(r.status_code == 503 and r.json()["codigo"] == "pin_no_definido",
              "sin PIN del depósito el login da 503 pin_no_definido", f"login sin PIN: {r.status_code} {r.text}")

# ===================================================================== #
# Los dos PIN no pueden ser iguales
# ===================================================================== #
try:
    acceso_celular.definir_pin_deposito(B.PIN)
    igual = True
except acceso_celular.PinEnUsoError as e:
    igual = False
    texto = str(e)
verificar(not igual and "Leo" not in texto and "dueño" not in texto,
          "el PIN del depósito no puede ser el de Leo, y el aviso no dice de quién es",
          f"PIN igual al de Leo aceptado={igual}")
acceso_celular.definir_pin_deposito(PIN_DEP)
con = sqlite3.connect(RUTA_DB)
hash_leo = con.execute("SELECT pin_hash FROM Usuarios WHERE nombre = 'dueño'").fetchone()[0]
con.close()
try:
    acceso_celular.definir_pin_dueno(PIN_DEP)
    igual = True
except acceso_celular.PinEnUsoError:
    igual = False
con = sqlite3.connect(RUTA_DB)
hash_leo_despues = con.execute("SELECT pin_hash FROM Usuarios WHERE nombre = 'dueño'").fetchone()[0]
fila_dep = con.execute("SELECT pin_hash, activo FROM Accesos_Deposito").fetchall()
con.close()
verificar(not igual and hash_leo == hash_leo_despues,
          "y Leo no puede ponerse el PIN del depósito (su PIN no cambia)", f"Leo con el PIN del depósito: {igual}")
verificar(len(fila_dep) == 1 and fila_dep[0][0].startswith("pbkdf2_sha256$600000$") and fila_dep[0][1] == 1,
          "el PIN del depósito se guarda como el de Leo (PBKDF2 de 600.000 vueltas), en su propia tabla",
          f"Accesos_Deposito: {fila_dep}")

# ===================================================================== #
# Login de cada uno, y cada token solo en lo suyo
# ===================================================================== #
app = api_celular.crear_app()
with B.cliente(app) as c:
    verificar(c.get("/api/deposito/estado").json()["disponible"] is True,
              "con el PIN definido, el depósito queda disponible", "estado con PIN")
    r = c.post("/api/deposito/auth/login", json={"pin": B.PIN})
    verificar(r.status_code == 401, "el PIN de Leo no abre la app del depósito", f"login dep con PIN de Leo: {r.status_code}")
    r = c.post("/api/auth/login", json={"pin": PIN_DEP})
    verificar(r.status_code == 401, "el PIN del depósito no abre la app de Leo", f"login Leo con PIN dep: {r.status_code}")
    app.state.bloqueo.registrar_exito(B.IP_CELULAR)
    r = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP})
    verificar(r.status_code == 200 and r.json()["usuario"] == "depósito"
              and r.json()["nombre_local"] == B.NOMBRE_LOCAL,
              "el empleado entra con su PIN y la app sabe a qué local entró", f"login dep: {r.status_code} {r.text}")
    token_dep = r.json()["token"]
    token_leo = B.login(c)
    verificar(acceso_celular.validar_token(token_dep) is None and acceso_celular.validar_token_deposito(token_leo) is None
              and acceso_celular.validar_token(token_leo) and acceso_celular.validar_token_deposito(token_dep),
              "cada validador acepta solo su token (el del empleado nunca pasa por el de Leo)", "validadores cruzados")

    # La matriz: TODAS las rutas de la app, con el token del otro.
    from fastapi.routing import APIRoute
    PUBLICAS = {("GET", "/api/salud"), ("POST", "/api/auth/login"), ("GET", "/api/deposito/estado"),
                ("POST", "/api/deposito/auth/login")}
    dep_id = depositos.crear_deposito("Galpón de la matriz", usuario="prueba")["id"]

    def llamadas(dependant):
        for d in dependant.dependencies:
            yield getattr(d.call, "__name__", "")
            yield from llamadas(d)

    rutas, mal_declaradas, entran = 0, [], []
    for ruta in app.routes:
        if not isinstance(ruta, APIRoute):
            continue
        for metodo in sorted(ruta.methods):
            if (metodo, ruta.path) in PUBLICAS:
                continue
            rutas += 1
            es_dep = ruta.path.startswith("/api/deposito/")
            nombres = set(llamadas(ruta.dependant))
            if es_dep != ("autenticar_deposito" in nombres) or es_dep == ("autenticar" in nombres):
                mal_declaradas.append(f"{metodo} {ruta.path}: {sorted(nombres)}")
            url = (ruta.path.replace("{codigo:path}", B.YERBA).replace("{nombre:path}", "Almacen")
                   .replace("{deposito_id}", str(dep_id)).replace("{vencimiento_id}", "1")
                   .replace("{oferta_id}", "1").replace("{apodo_id}", "1").replace("{numero}", "muestra"))
            if "{" in url:
                mal_declaradas.append(f"{metodo} {url}: la prueba no sabe qué poner en el hueco")
            if metodo == "DELETE":
                url += "?operacion=op-matriz-0001&huella=" + "0" * 64
            for quien, token in (("del otro", token_leo if es_dep else token_dep), ("sin sesión", None)):
                cabeceras = B.auth(token) if token else {}
                r = c.request(metodo, url, headers=cabeceras, json={} if metodo in ("POST", "PUT") else None)
                if r.status_code != 401:
                    entran.append(f"{metodo} {url} con el token {quien}: {r.status_code}")
    verificar(rutas >= 40 and not mal_declaradas,
              f"cada una de las {rutas} rutas con sesión pide la de Leo o la del depósito, nunca las dos ni ninguna",
              f"rutas mal declaradas: {mal_declaradas}")
    verificar(not entran, "el token del empleado rebota en TODAS las rutas de Leo, y el de Leo en las del depósito",
              f"entran donde no deben: {entran[:10]}")

    # ================================================================= #
    # El día del empleado, por HTTP
    # ================================================================= #
    h = B.auth(token_dep)
    r = c.post("/api/deposito/depositos", headers=h, json={"nombre": "Galpón Norte", "operacion": "op-crear-0001"})
    verificar(r.status_code == 200 and r.json()["nombre"] == "Galpón Norte" and r.json()["repetida"] is False,
              "el empleado crea un depósito", f"crear: {r.status_code} {r.text}")
    norte = r.json()["id"]
    r = c.post("/api/deposito/depositos", headers=h, json={"nombre": "Galpón Norte", "operacion": "op-crear-0001"})
    verificar(r.status_code == 200 and r.json()["repetida"] is True and r.json()["id"] == norte,
              "crearlo de nuevo con la misma operación (señal cortada) devuelve el mismo, sin duplicar",
              f"crear repetido: {r.status_code} {r.text}")
    r = c.post("/api/deposito/depositos", headers=h, json={"nombre": "galpon norte", "operacion": "op-crear-0002"})
    verificar(r.status_code == 409 and r.json()["codigo"] == "deposito_existe",
              "otro con el mismo nombre da 409 deposito_existe", f"nombre repetido: {r.status_code} {r.text}")

    local_antes = stock_local(B.YERBA)
    cuerpo = {"codigo": B.YERBA, "accion": "sumar", "cantidad": 12, "operacion": "op-sumar-0001"}
    r = c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h, json=cuerpo)
    r2 = c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h, json=cuerpo)
    verificar(r.status_code == 200 and r.json()["cantidad"] == 12 and r2.json()["repetida"] is True
              and r2.json()["cantidad"] == 12 and stock_local(B.YERBA) == local_antes,
              "sumar 12 dos veces con la misma operación deja 12 en el depósito y el local igual",
              f"sumar: {r.text} / {r2.text} / local {stock_local(B.YERBA)}")
    for malo, campo in (({"cantidad": "12"}, "cantidad"), ({"cantidad": 2.5}, "cantidad"),
                        ({"operacion": "corta"}, "operacion"), ({"operacion": "con espacios 123"}, "operacion"),
                        ({"accion": "borrar"}, "accion")):
        r = c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h, json=dict(cuerpo, **malo))
        verificar(r.status_code == 422 and r.json().get("campo") == campo,
                  f"un dato mal armado en «{campo}» ({list(malo.values())[0]!r}) da 422 sin tocar nada",
                  f"{malo}: {r.status_code} {r.text}")
    r = c.post(f"/api/deposito/depositos/{norte}/movimiento", headers=h,
               json={"codigo": B.YERBA, "accion": "corregir", "cantidad": 20, "esperado": 5,
                     "operacion": "op-corr-0001"})
    verificar(r.status_code == 409 and r.json()["codigo"] == "cantidad_cambio" and r.json()["actual"] == 12,
              "corregir con una cantidad vieja da 409 cantidad_cambio con la que hay", f"corregir: {r.text}")

    r = c.post(f"/api/deposito/depositos/{norte}/traspaso", headers=h,
               json={"codigo": B.YERBA, "cantidad": 5, "destino": "local", "operacion": "op-local-0001"})
    verificar(r.status_code == 200 and r.json()["destino"]["stock_local"] == local_antes + 5
              and stock_local(B.YERBA) == local_antes + 5 and "ventas_pendientes" in r.json(),
              "pasar 5 al local los suma al stock de la Caja (y avisa lo que el servicio todavía va a descontar)",
              f"al local: {r.status_code} {r.text}")
    r = c.post(f"/api/deposito/depositos/{norte}/traspaso", headers=h,
               json={"codigo": B.YERBA, "cantidad": 50, "destino": "local", "operacion": "op-local-0002"})
    verificar(r.status_code == 409 and r.json()["codigo"] == "stock_insuficiente" and r.json()["disponible"] == 7,
              "pasar más de lo que hay da 409 con lo disponible", f"de más: {r.status_code} {r.text}")
    r = c.post(f"/api/deposito/depositos/{norte}/traspaso", headers=h,
               json={"codigo": B.YERBA, "cantidad": 1, "destino": 0, "operacion": "op-local-0003"})
    verificar(r.status_code == 422, "un destino 0 se rechaza", f"destino 0: {r.status_code}")

    r = c.post(f"/api/deposito/depositos/{norte}/alta", headers=h,
               json={"codigo": B.YERBA, "nombre": "Otra yerba", "precio_venta": 100.0, "cantidad": 3,
                     "operacion": "op-alta-0001"})
    verificar(r.status_code == 409 and r.json()["codigo"] == "producto_existe"
              and r.json()["producto"]["codigo"] == B.YERBA and not (claves(r.json()) & COSTOS),
              "dar de alta un código que ya existe da 409 con el producto (sin costos) para sumarlo",
              f"alta existente: {r.status_code} {r.text}")
    for precio in (0, -10, "1.500"):
        r = c.post(f"/api/deposito/depositos/{norte}/alta", headers=h,
                   json={"codigo": "7799001", "nombre": "Nuevo", "precio_venta": precio, "cantidad": 1,
                         "operacion": "op-alta-0002"})
        verificar(r.status_code == 422, f"un producto nuevo a precio {precio!r} no se da de alta",
                  f"precio {precio!r}: {r.status_code} {r.text}")
    r = c.post(f"/api/deposito/depositos/{norte}/alta", headers=h,
               json={"codigo": "7799001", "nombre": "Galletitas del depósito", "precio_venta": 1350.0,
                     "cantidad": 48, "categoria": "ALMACEN", "operacion": "op-alta-0003"})
    caja = sales.buscar_productos("7799001")
    verificar(r.status_code == 200 and r.json()["cantidad"] == 48 and caja and caja[0]["precio_venta"] == 1350.0,
              "el producto nuevo queda con 48 en el depósito y la Caja lo cobra al instante",
              f"alta: {r.status_code} {r.text} caja={caja}")

    respuestas = [c.get("/api/deposito/depositos", headers=h).json(),
                  c.get(f"/api/deposito/depositos/{norte}", headers=h).json(),
                  c.get("/api/deposito/productos", headers=h, params={"q": "yerba"}).json(),
                  c.get(f"/api/deposito/productos/{B.YERBA}", headers=h).json(),
                  c.get(f"/api/deposito/depositos/{norte}/movimientos", headers=h).json()]
    verificar(all(isinstance(x, (list, dict)) for x in respuestas) and not (claves(respuestas) & COSTOS),
              "nada de lo que ve el empleado trae costos ni márgenes", f"costos a la vista: {claves(respuestas) & COSTOS}")
    verificar(respuestas[2] and respuestas[2][0]["codigo"] == B.YERBA and respuestas[3]["total_depositos"] == 7,
              "el empleado encuentra un producto por nombre y ve cuánto hay en los depósitos",
              f"búsqueda: {respuestas[2][:1]} {respuestas[3]}")

    # ================================================================= #
    # Leo ve lo mismo (solo mirar) desde su app, con SU sesión
    # ================================================================= #
    hl = B.auth(token_leo)
    r_leo = c.get("/api/depositos", headers=hl)
    verificar(r_leo.status_code == 200 and r_leo.json() == respuestas[0],
              "la app de Leo ve los mismos depósitos que el empleado", f"Leo /api/depositos: {r_leo.status_code} {r_leo.text[:200]}")
    r_leo = c.get(f"/api/depositos/{norte}", headers=hl)
    verificar(r_leo.status_code == 200 and r_leo.json() == respuestas[1],
              "y lo que hay adentro de cada uno", f"Leo /api/depositos/id: {r_leo.status_code}")
    r_leo = c.get("/api/depositos/movimientos", headers=hl)
    verificar(r_leo.status_code == 200 and r_leo.json()[0]["usuario"] == "depósito (celular)" and r_leo.json()[0]["tipo"] == "ALTA",
              "y lo último que hizo el empleado, firmado por él", f"Leo movimientos: {r_leo.status_code} {r_leo.text[:200]}")
    verificar(c.get("/api/depositos", headers=h).status_code == 401
              and c.get("/api/depositos/999", headers=hl).json().get("codigo") == "deposito_no_existe",
              "el empleado no entra por las rutas de Leo, y un depósito que no existe da deposito_no_existe",
              "rutas de Leo para depósitos")

    # ================================================================= #
    # El cambio de precio de Leo le llega al empleado
    # ================================================================= #
    r = c.get("/api/deposito/cambios-precio", headers=h)
    cursor = r.json()["ultimo_id"]
    verificar(r.status_code == 200 and r.json()["cambios"] == [],
              "la primera vez la app solo toma el punto de partida", f"sin cursor: {r.text}")
    vista = c.get(f"/api/precios/{B.FIDEOS}", headers=hl).json()
    r = c.put(f"/api/precios/{B.FIDEOS}", headers=hl, json={"precio_final": 3300, "esperado": vista["crudos"]})
    verificar(r.status_code == 200, "Leo cambia el precio de los fideos desde su celular", f"PUT precio: {r.text}")
    r = c.get("/api/deposito/cambios-precio", headers=h, params={"desde": cursor})
    cambios = r.json()["cambios"]
    verificar(len(cambios) == 1 and cambios[0]["codigo"] == B.FIDEOS and cambios[0]["antes"] == 3000
              and cambios[0]["despues"] == 3300 and cambios[0]["subio"] is True and cambios[0]["porcentaje"] == 10.0,
              "el empleado ve el aviso: qué producto, de cuánto a cuánto, y que subió",
              f"cambios: {r.text}")
    historial = c.get("/api/deposito/cambios-precio/historial", headers=h).json()
    verificar(historial and historial[0]["codigo"] == B.FIDEOS, "y queda en el historial", f"historial: {historial}")

    # ================================================================= #
    # Quitarle el acceso: afuera al instante, Leo sigue
    # ================================================================= #
    verificar(acceso_celular.quitar_acceso_deposito() is True, "se le puede quitar el acceso", "quitar acceso")
    r = c.get("/api/deposito/depositos", headers=h)
    verificar(r.status_code == 401, "con el acceso quitado, su sesión abierta deja de servir en el pedido siguiente",
              f"sesión después de quitar: {r.status_code}")
    r = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP})
    verificar(r.status_code == 403 and r.json()["codigo"] == "acceso_quitado",
              "y su PIN tampoco: dice que le quitaron el acceso", f"login quitado: {r.status_code} {r.text}")
    verificar(c.get("/api/deposito/estado").json()["motivo"] == "acceso_quitado"
              and c.get("/api/auth/yo", headers=hl).status_code == 200,
              "el estado lo dice, y Leo sigue adentro como si nada", "estado quitado / Leo")
    acceso_celular.definir_pin_deposito(PIN_DEP_2)
    r = c.get("/api/deposito/depositos", headers=h)
    r2 = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP})
    r3 = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP_2})
    verificar(r.status_code == 401 and r2.status_code == 401 and r3.status_code == 200
              and c.get("/api/auth/yo", headers=hl).status_code == 200,
              "con un PIN nuevo vuelve a entrar; el token y el PIN viejos no, y Leo nunca se enteró",
              f"PIN nuevo: viejo token {r.status_code}, viejo PIN {r2.status_code}, nuevo {r3.status_code}")
    app.state.bloqueo.registrar_exito(B.IP_CELULAR)

db.cerrar_conexion()
with open(os.path.join(TMP, "logs", "api_celular_cambios.log"), encoding="utf-8") as f:
    cambios_log = f.read()
verificar("deposito_sumar" in cambios_log and "deposito_traspaso" in cambios_log and "deposito_alta" in cambios_log
          and "depósito" in cambios_log,
          "cada cosa que hace el empleado queda en api_celular_cambios.log, firmada", "log de cambios del depósito")
verificar(PIN_DEP not in cambios_log and PIN_DEP_2 not in cambios_log and token_dep not in cambios_log,
          "y el log no lleva su PIN ni su sesión", "el log de cambios tiene un PIN o un token")

# ===================================================================== #
# Base sin las tablas del depósito: lo de Leo anda igual
# ===================================================================== #
VIEJA = os.path.join(RAIZ_TMP, "vieja")
os.makedirs(os.path.join(VIEJA, "database"))
con = sqlite3.connect(os.path.join(VIEJA, "database", "stock.db"))
con.executescript(db._schema_sql().split("-- DEPÓSITOS (app")[0])
con.close()
with open(os.path.join(VIEJA, "config.ini"), "w", encoding="utf-8") as f:
    f.write(B.CONFIG_INI)
usar_instalacion(VIEJA)
from pos_core import panel_celular  # noqa: E402
panel_celular.olvidar_cache_columnas()
acceso_celular.definir_pin_dueno(B.PIN)
verificar(acceso_celular.estado_pin_deposito() == "base_desactualizada" and acceso_celular.es_pin_del_deposito(PIN_DEP)
          is False, "en una base vieja el depósito dice 'base_desactualizada' y no rompe el PIN de Leo",
          f"estado en base vieja: {acceso_celular.estado_pin_deposito()}")
app = api_celular.crear_app()
with B.cliente(app) as c:
    tok = B.login(c)
    r = c.get("/api/dashboard", headers=B.auth(tok))
    verificar(r.status_code == 200, "con la base sin las tablas del depósito, la app de Leo anda",
              f"dashboard en base vieja: {r.status_code} {r.text[:200]}")
    r = c.get("/api/depositos", headers=B.auth(tok))
    verificar(r.status_code == 503 and r.json()["codigo"] == "base_desactualizada",
              "la pantalla de depósitos de Leo dice que hay que actualizar la PC (503, no 500)",
              f"Leo /api/depositos en base vieja: {r.status_code} {r.text}")
    r = c.get("/api/deposito/estado")
    verificar(r.json()["motivo"] == "base_desactualizada" and "Actualizador" in r.json()["detalle"],
              "y la del depósito dice que hay que actualizar la PC", f"estado: {r.text}")
    r = c.post("/api/deposito/auth/login", json={"pin": PIN_DEP})
    verificar(r.status_code == 503 and r.json()["codigo"] == "base_desactualizada",
              "su login da 503 base_desactualizada (no 500)", f"login en base vieja: {r.status_code} {r.text}")
db.cerrar_conexion()

# ===================================================================== #
# Verbos de consola
# ===================================================================== #
usar_instalacion(TMP)
db.cerrar_conexion()
p = correr_cli(TMP, "definir-pin-deposito", "123456")
verificar(p.returncode == 2 and "No escribas el PIN" in p.stdout and "definir-pin-deposito" in p.stdout,
          "definir-pin-deposito con el PIN como argumento sale con 2", f"{p.returncode} {p.stdout}")
p = correr_cli(TMP, "definir-pin-deposito", pines=f"{B.PIN},264801,264801")
verificar(p.returncode == 0 and acceso_celular.TEXTO_PIN_EN_USO in p.stdout and "PIN guardado" in p.stdout,
          "por consola, el PIN de Leo se rechaza sin decir de quién es y el siguiente se guarda",
          f"{p.returncode} {p.stdout}")
usar_instalacion(TMP)
verificar(acceso_celular.verificar_pin_deposito("264801") == "depósito", "el PIN definido por consola anda",
          "PIN de consola")
db.cerrar_conexion()
p = correr_cli(TMP, "quitar-acceso-deposito")
usar_instalacion(TMP)
verificar(p.returncode == 0 and "ya no entra" in p.stdout and acceso_celular.estado_pin_deposito() == "quitado",
          "quitar-acceso-deposito lo deja afuera y dice que lo saquen también de Tailscale",
          f"{p.returncode} {p.stdout}")
db.cerrar_conexion()
p = correr_cli(VIEJA, "definir-pin-deposito", pines="264801,264801")
verificar(p.returncode == 2 and "todavía no tiene lo de los depósitos" in p.stdout,
          "en una base vieja definir-pin-deposito no guarda nada y dice qué hacer", f"{p.returncode} {p.stdout}")
p = correr_cli(TMP, "diagnostico")
verificar("PIN del celular del depósito" in p.stdout and "264801" not in p.stdout,
          "el diagnóstico tiene la fila del PIN del depósito (sin mostrar el PIN)", f"diagnóstico: {p.stdout[-800:]}")

if fallos:
    print(f"\n{len(fallos)} FALLA(S)")
    sys.exit(1)
print("\nTodo OK")

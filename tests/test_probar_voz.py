"""Probar la voz en el celular de Matías contra su laptop (scripts/probar_voz.py), sin
tocar el local. Lo que se cuida:

- La base que se le pasa no cambia, y la prueba arranca con esos productos y con las
  tablas de la voz (la copia del local puede ser de antes de que existieran).
- El PIN de Leo que viene en esa copia NO sirve en la prueba: hay que inventar otro.
- La app dice "PRUEBA en la laptop", no el nombre del negocio.
- Lo que no es una base, o el puerto ocupado, se dice antes de armar nada.
- En Windows no hace nada: en la PC del local saldría el cartel del firewall.
- Y arrancada de verdad contesta, y se corta con Ctrl+C.
"""
import contextlib
import getpass
import hashlib
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path[:0] = [AQUI, os.path.join(RAIZ, "scripts")]
import _base_voz as V  # noqa: E402

import probar_voz as pv  # noqa: E402
from pos_core import acceso_celular, db, paths  # noqa: E402
from services import api_celular_cli  # noqa: E402

PIN_DE_LEO, PIN_DE_PRUEBA = "271828", "482915"
fallos = []


def verificar(condicion, texto_ok, texto_falla=""):
    print("OK:" if condicion else "FALLA:", texto_ok if condicion else f"{texto_ok}: {texto_falla}")
    if not condicion:
        fallos.append(texto_ok)


def huella(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def probar(*args, pines=()):
    """(con qué salió, lo que mostró, con qué prendió la API o None)."""
    pines, prendida, mostro = list(pines), [], io.StringIO()
    antes = getpass.getpass, api_celular_cli.consola
    getpass.getpass = lambda pregunta="": pines.pop(0)          # si pide un PIN de más, revienta
    api_celular_cli.consola = lambda args: prendida.append(args) or 0
    try:
        with contextlib.redirect_stdout(mostro):
            salio = pv.main(["--carpeta", PRUEBA, *args])
    finally:
        getpass.getpass, api_celular_cli.consola = antes
        db.cerrar_conexion()
    return salio, mostro.getvalue(), prendida[0] if prendida else None


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


TMP = tempfile.mkdtemp(prefix="prueba_probar_")
PRUEBA = os.path.join(TMP, "prueba")
try:
    # Como el respaldo del local: con sus productos, el PIN de Leo y sin las tablas de la voz.
    local = os.path.join(TMP, "local")
    V.armar(local)
    acceso_celular.definir_pin_dueno(PIN_DE_LEO)
    for tabla in db.TABLAS_VOZ:
        db.get_connection().execute(f"DROP TABLE {tabla}")
    db.get_connection().commit()
    db.cerrar_conexion()
    copia = os.path.join(TMP, "stock_2026-12-30.db")
    shutil.copy(os.path.join(local, "database", "stock.db"), copia)
    antes = huella(copia)

    sistema, os.name = os.name, "nt"
    try:
        salio, mostro, prendida = probar("--base", copia)
    finally:
        os.name = sistema
    verificar(salio == 2 and prendida is None and not os.path.exists(PRUEBA), "en Windows no hace nada", mostro)
    if os.name != "nt":
        nada = os.path.join(TMP, "nada.db")
        with open(nada, "w", encoding="utf-8") as f:
            f.write("no soy una base")
        for mala in (nada, os.path.join(TMP, "no_existe.db")):
            salio, mostro, prendida = probar("--base", mala)
            verificar(salio == 2 and prendida is None and not os.path.exists(PRUEBA) and not os.path.exists(nada + "-wal"),
                      f"{os.path.basename(mala)}: lo dice y no arma nada", mostro)
        with socket.socket() as ocupado:
            ocupado.bind(("0.0.0.0", 0))
            ocupado.listen(1)
            salio, mostro, prendida = probar("--base", copia, "--puerto", str(ocupado.getsockname()[1]))
            verificar(salio == 1 and "ocupado" in mostro and not os.path.exists(PRUEBA),
                      "con el puerto ocupado lo dice y no arma nada", mostro)

        salio, mostro, prendida = probar("--base", copia, "--puerto", "18766", pines=[PIN_DE_PRUEBA] * 2)
        verificar(salio == 0 and prendida == ["--puerto", "18766"], "con la copia del local, prende la API", mostro)
        verificar(huella(copia) == antes, "la base que se le pasa no cambia")
        paths.set_base_override(PRUEBA)
        tablas = {f[0] for f in db.get_connection().execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        cuantos = pv.cuantos_productos(os.path.join(PRUEBA, "database", "stock.db"))
        verificar(set(db.TABLAS_VOZ) <= tablas and cuantos == pv.cuantos_productos(copia) > 40,
                  "tiene los productos de la copia y las tablas de la voz", str((cuantos, tablas)))
        verificar(acceso_celular.verificar_pin(PIN_DE_PRUEBA) and not acceso_celular.verificar_pin(PIN_DE_LEO),
                  "entra el PIN de la prueba y no el de Leo")
        verificar(PIN_DE_PRUEBA not in mostro, "el PIN no se muestra", mostro)
        db.get_connection().execute("UPDATE Productos SET nombre = 'SIGO ACA' WHERE codigo = '2000'")
        db.get_connection().commit()
        db.cerrar_conexion()

        salio, mostro, prendida = probar()                      # sin pines: si los pide, revienta
        paths.set_base_override(PRUEBA)
        sigue = db.get_connection().execute("SELECT nombre FROM Productos WHERE codigo = '2000'").fetchone()[0]
        db.cerrar_conexion()
        verificar(salio == 0 and prendida == ["--puerto", "8766"] and sigue == "SIGO ACA",
                  "sin --base sigue con la prueba armada, sin pedir el PIN", mostro + sigue)

        # De verdad: el programa entero, como lo corre Matías.
        puerto = puerto_libre()
        p = subprocess.Popen([sys.executable, os.path.join(RAIZ, "scripts", "probar_voz.py"), "--carpeta", PRUEBA,
                              "--puerto", str(puerto)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            salud, hasta = None, time.time() + 40
            while salud is None and time.time() < hasta and p.poll() is None:
                try:
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                            f"http://127.0.0.1:{puerto}/api/salud", timeout=5) as r:
                        salud = json.load(r)
                except OSError:
                    time.sleep(0.2)
            p.send_signal(signal.SIGINT)
            salida, _ = p.communicate(timeout=30)
        finally:
            p.kill()
        verificar(bool(salud) and salud["nombre_local"] == pv.NOMBRE and salud["login_disponible"] and salud["contrato"] >= 5,
                  "prendida de verdad contesta, y dice que es la prueba", f"{salud} {salida}")
        verificar(p.returncode == 0 and "Traceback" not in salida, "se corta con Ctrl+C", f"{p.returncode} {salida}")

        shutil.rmtree(PRUEBA)
        salio, mostro, prendida = probar(pines=[PIN_DE_PRUEBA] * 2)
        verificar(salio == 0 and prendida and pv.cuantos_productos(os.path.join(PRUEBA, "database", "stock.db")) > 40,
                  "sin ninguna base arma una con productos inventados", mostro)
finally:
    db.cerrar_conexion()
    shutil.rmtree(TMP, ignore_errors=True)

print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLAS")
sys.exit(1 if fallos else 0)

#!/usr/bin/env python3
"""Probar la app de Leo y la voz en un celular contra ESTA laptop: nada llega al local.

    python scripts/probar_voz.py                                 con productos inventados
    python scripts/probar_voz.py --base stock_AAAA-MM-DD.db      con una copia de la base del local

Arma una instalación de prueba en ~/otter-prueba-voz, con su propia base y su propio PIN, y deja
andando ahí la API del celular (la misma que corre en la PC del local) hasta Ctrl+C. La base que se
le pasa no se toca: trabaja sobre otra copia. Sin --base sigue con la prueba que ya esté armada.

Los pasos completos, con la app y el celular: scripts/probar_voz_PASOS.txt
"""
import argparse
import os
import shutil
import sqlite3
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from pos_core import acceso_celular, config, db, paths, voz_ia  # noqa: E402
from services import api_celular, api_celular_cli  # noqa: E402

CARPETA = os.path.join(os.path.expanduser("~"), "otter-prueba-voz")
# Lo muestra la app al conectarse: que no se pueda confundir con el local.
NOMBRE = "PRUEBA en la laptop"


def cuantos_productos(ruta: str) -> int:
    """Los productos de una base de Otter; 0 si no es una."""
    if not os.path.isfile(ruta):
        return 0
    try:
        con = sqlite3.connect(ruta)
        try:
            return con.execute("SELECT COUNT(*) FROM Productos WHERE activo = 1").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error:
        return 0


def preparar(carpeta: str, copia: str = None) -> str:
    """Deja lista la base de la prueba y devuelve dónde quedó."""
    base = os.path.join(carpeta, "database", "stock.db")
    paths.set_base_override(carpeta)
    if copia:
        os.makedirs(os.path.dirname(base), exist_ok=True)
        for resto in (base + "-wal", base + "-shm"):        # los de la prueba anterior
            if os.path.exists(resto):
                os.remove(resto)
        shutil.copy(copia, base)
    elif not os.path.isfile(base):
        sys.path.insert(0, os.path.join(RAIZ, "tests"))
        import _base_voz                                     # el catálogo inventado de las pruebas
        _base_voz.armar(carpeta)
    db.preparar_base()                                       # la copia del local no tiene las tablas de la voz
    db.cerrar_conexion()
    config.actualizar_config_dict({"general": {"nombre_local": NOMBRE}})
    return base


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--base", help="una copia de la base del local (.db); sin esto, productos inventados")
    p.add_argument("--carpeta", default=CARPETA, help="dónde se arma la prueba")
    p.add_argument("--puerto", type=int, default=8766)
    a = p.parse_args(argv)
    if os.name == "nt":
        # En la PC del local saldría el cartel del firewall, y un "Cancelar" ahí bloquea la API de verdad.
        print("Esto es para la laptop con Linux: en la PC del local, la app la atiende el servicio.")
        return 2
    if a.base and not cuantos_productos(a.base):
        print(f"{a.base} no es una base de Otter con productos: tiene que ser una copia de las de "
              "C:\\SistemaDual\\backups.")
        return 2
    try:
        api_celular.socket_de_escucha(a.puerto, "0.0.0.0").close()
    except OSError:
        print(f"El puerto {a.puerto} está ocupado: ¿quedó otra prueba abierta en otra consola?")
        return 1
    try:
        base = preparar(a.carpeta, a.base)
        if acceso_celular.estado_pin() != "definido":
            print("Inventá un PIN para la prueba (que no sea el de Leo):")
            if api_celular_cli.definir_pin([]) != 0:
                return 1
        print(f"\nPRUEBA con {cuantos_productos(base)} productos, en {a.carpeta}. Nada de esto llega al local.")
        if not voz_ia.leer_config().get("clave_ia"):
            print("La voz arranca SIN la IA: entiende menos y pregunta más.")
        print("En el celular, la dirección de esta laptop se copia de la app de Tailscale.\n")
        return api_celular_cli.consola(["--puerto", str(a.puerto)])
    except (OSError, sqlite3.Error) as e:
        print(f"No se pudo armar la prueba: {e}")
        return 1
    finally:
        db.cerrar_conexion()


if __name__ == "__main__":
    sys.exit(main())

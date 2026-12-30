"""Cómo llama Leo a cada producto (tabla Voz_Apodos).

"La mayonesa natura grande" puede ser la de 475 o la de 950: la primera vez se
le pregunta, y lo que elige se guarda para no preguntárselo más. No es un
aprendizaje de la IA: es una lista que Leo ve en la app y de la que puede
borrar lo que quiera.

Se guarda solo si con eso ALCANZA para saber cuál es la próxima vez. Si dijo "la
natura de 475" y eligió la de 475 no hay nada que aprender: lo dice el nombre. Si
dijo "la natura" a secas, o "la natura grande" (que puede ser la mayonesa o el
aceite), tampoco: la próxima vez puede querer otra, y se vuelve a preguntar.

Si las tablas de la voz todavía no están (el servicio de stock, que las crea, no
arrancó después de actualizar), todo contesta "no hay nada guardado": la voz anda
igual, preguntando.
"""

import logging
import sqlite3
from datetime import datetime

from pos_core import voz_buscador as vb
from pos_core import voz_texto as vt
from pos_core.db import get_connection, transaction

log = logging.getLogger("api_celular")

MAX_APODOS = 2000


def clave(indice: vb.Indice, m: vb.Mencion, e: vb.Entrada):
    """Lo que dijo Leo con cada palabra cambiada por la del nombre que le
    corresponde, y marcado lo que el nombre no explica: "la mayonesa natura
    grande" -> "#1 mayo natura". Así vale también "la mayo natura grandota".

    None si no hay nada que aprender: el nombre explica todo lo que dijo, o lo
    que dijo no alcanza para saber el tamaño."""
    if m.superlativa or m.vacia:
        return None                 # "la más grande" es la que sea hoy la más grande
    if m.relativa is None and not m.medidas and len(indice.familia(e)) > 1:
        return None                 # "el papel higiénico family": hay de 30, 60 y 90
    emparejadas = indice.empareja(m, e)
    partes, algo_nuevo = set(), False
    for p in m.palabras:
        if p in emparejadas:
            partes.add(emparejadas[p])
        else:
            partes.add(f"#{vb.RELATIVAS[p]}" if p in vb.RELATIVAS else p)
            algo_nuevo = True
    for medida in m.medidas:
        if not any(vt.misma_medida(medida, x) for x in e.medidas):
            unidad, valor = medida
            partes.add(f"{valor}{unidad}" if isinstance(valor, str) else f"{valor:g}{unidad}")
            algo_nuevo = True
    return " ".join(sorted(partes)) if algo_nuevo else None


def _sin_tabla(e: sqlite3.OperationalError) -> bool:
    return "no such table" in str(e).lower()


def _filas() -> list:
    try:
        return get_connection().execute(
            """SELECT a.id, a.clave, a.dicho, a.creado_en, p.codigo, p.nombre FROM Voz_Apodos a
               JOIN Productos p ON p.uuid_unico = a.producto_uuid AND p.activo = 1
               ORDER BY a.id DESC LIMIT ?""", (MAX_APODOS,)).fetchall()
    except sqlite3.OperationalError as e:
        if _sin_tabla(e):
            return []
        raise


def buscar(indice: vb.Indice, menciones: list):
    """(id del apodo, entrada) si Leo ya dijo cuál es, o (None, None)."""
    for fila in _filas():
        e = indice.por_codigo.get(fila["codigo"])
        if e is not None and any(clave(indice, m, e) == fila["clave"] for m in menciones):
            return fila["id"], e
    return None, None


def aprender(indice: vb.Indice, m: vb.Mencion, e: vb.Entrada, *, usuario: str):
    """Guarda que así llama Leo a ese producto. El id, o None si no había nada
    que aprender (o no se pudo guardar: contestarle es más importante)."""
    k = clave(indice, m, e)
    if k is None or not e.codigos or indice.contradice(m, e) or indice.hay_rivales(m, e):
        return None
    try:
        with transaction() as conn:
            fila = conn.execute("SELECT uuid_unico, nombre FROM Productos WHERE codigo = ?", (e.codigos[0],)).fetchone()
            if fila is None:
                return None
            conn.execute(
                """INSERT INTO Voz_Apodos (clave, dicho, producto_uuid, producto_nombre, usuario, creado_en)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(clave) DO UPDATE SET dicho = excluded.dicho, producto_uuid = excluded.producto_uuid,
                       producto_nombre = excluded.producto_nombre, usuario = excluded.usuario,
                       creado_en = excluded.creado_en""",
                (k, m.texto.strip()[:120], fila["uuid_unico"], fila["nombre"], usuario,
                 datetime.now().isoformat(timespec="milliseconds")))
            return conn.execute("SELECT id FROM Voz_Apodos WHERE clave = ?", (k,)).fetchone()["id"]
    except sqlite3.Error as error:
        if not (isinstance(error, sqlite3.OperationalError) and _sin_tabla(error)):
            log.warning("No se pudo guardar cómo llama Leo a un producto: %s", error)
        return None


def listar() -> list:
    """Para la pantalla de la app, del último que se aprendió para atrás."""
    return [{"id": f["id"], "dicho": f["dicho"], "codigo": f["codigo"], "nombre": f["nombre"],
             "creado_en": f["creado_en"]} for f in _filas()]


def olvidar(apodo_id: int) -> bool:
    """False si ya no estaba."""
    try:
        with transaction() as conn:
            return conn.execute("DELETE FROM Voz_Apodos WHERE id = ?", (int(apodo_id),)).rowcount > 0
    except sqlite3.OperationalError as e:
        if _sin_tabla(e):
            return False
        raise

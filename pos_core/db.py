"""Capa de acceso a datos: conexión SQLite + helpers transaccionales.

Todo cambio de stock o dinero pasa por `transaction()`, que abre con
BEGIN IMMEDIATE (toma el lock de escritura de entrada, en vez de esperar a
la primera escritura real) y hace ROLLBACK automático ante cualquier
excepción. Esto es lo que nos da el "casi 0% de error" pedido: o se aplica
completo, o no se aplica nada.
"""

import os
import pathlib
import re
import sqlite3
import threading
from contextlib import contextmanager

from pos_core.paths import db_path

_SCHEMA_CACHE = None
_local = threading.local()
# Ruta absoluta de la base para los procesos que NUNCA la tienen que crear
# (la API del celular). None = el comportamiento de siempre.
_SOLO_EXISTENTE = None
_PALABRAS_RESERVADAS_SQL = {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}


def _schema_sql() -> str:
    """DDL completo del esquema, leído de sql/schema.sql.

    Se prueban varias ubicaciones porque el archivo vive en un lugar
    distinto según cómo esté corriendo el programa: empaquetado con
    PyInstaller va adonde apunta get_resource_path() (que resuelve
    sys._MEIPASS), mientras que en desarrollo está al lado del paquete
    pos_core. Si esto no encuentra el archivo, NADA arranca (ni la Caja ni
    el Dueño pueden crear su base), así que el error tiene que decir
    exactamente dónde se buscó en vez de un FileNotFoundError pelado.
    """
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is not None:
        return _SCHEMA_CACHE

    from pos_core.paths import get_resource_path

    raiz_proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidatos = [
        get_resource_path(os.path.join("sql", "schema.sql")),
        os.path.join(raiz_proyecto, "sql", "schema.sql"),
    ]
    for schema_file in candidatos:
        try:
            with open(schema_file, "r", encoding="utf-8") as f:
                _SCHEMA_CACHE = f.read()
                return _SCHEMA_CACHE
        except OSError:
            continue

    raise FileNotFoundError(
        "No se encontró sql/schema.sql (necesario para crear/actualizar la base). "
        f"Se buscó en: {candidatos}")


def _uri_solo_existente(ruta: str) -> str:
    # mode=rw: si el archivo no existe SQLite falla en vez de crearlo. La ruta
    # va como URI (as_uri escapa espacios, '#' y '?', que en una URI cortan).
    return pathlib.Path(ruta).absolute().as_uri() + "?mode=rw"


def usar_solo_base_existente(ruta) -> None:
    """Para procesos que NUNCA tienen que crear la base (ApiCelular).

    Desde que se llama, get_connection() SIN path usa esta ruta (sin pasar
    por db_path(), que crea database\\) y la abre con mode=rw: si el archivo
    no existe, sqlite3.OperationalError ("unable to open database file") en
    vez de crear una base vacía. Una API instalada en la carpeta equivocada
    que "anda" contra una base vacía es la misma trampa que la regla 2: sin
    ningún error, y sin mostrar nunca una venta del negocio.

    Los PRAGMA y el cache por hilo quedan iguales. None la apaga (lo usan
    las pruebas). Las apps y el StockService no la llaman: para ellos
    get_connection no cambia en nada.
    """
    global _SOLO_EXISTENTE
    _SOLO_EXISTENTE = os.path.abspath(ruta) if ruta else None


def get_connection(path: str = None) -> sqlite3.Connection:
    """Conexión SQLite por hilo (sqlite3 no es thread-safe entre hilos
    compartiendo una misma conexión sin check_same_thread=False + locks).
    El servicio oculto de stock corre en su propio hilo/proceso, así que
    cada hilo obtiene su propia conexión."""
    solo_existente = _SOLO_EXISTENTE if path is None else None
    path = path or solo_existente or db_path()
    if not hasattr(_local, "conn") or getattr(_local, "conn_path", None) != path:
        if solo_existente:
            conn = sqlite3.connect(_uri_solo_existente(path), uri=True, timeout=30,
                                   isolation_level=None)
        else:
            conn = sqlite3.connect(path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 30000")
        _local.conn = conn
        _local.conn_path = path
    return _local.conn


def cerrar_conexion() -> None:
    """Cierra y olvida la conexión de este hilo.

    Hace falta antes de REEMPLAZAR el archivo de la base (restaurar una
    copia). En Windows, mover o pisar un archivo que sigue abierto falla
    con un error de archivo en uso, así que sin esto la restauración se
    cae justo el día que hace falta que funcione. Es seguro llamarla
    aunque no haya conexión abierta.
    """
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    for atributo in ("conn", "conn_path"):
        if hasattr(_local, atributo):
            delattr(_local, atributo)


def init_db(path: str = None) -> None:
    """Crea el archivo .db y todas las tablas si no existen. Segura de
    llamar en cada arranque (idempotente)."""
    conn = get_connection(path)
    conn.executescript(_schema_sql())


@contextmanager
def transaction(path: str = None):
    """Context manager transaccional.

    Uso:
        with transaction() as conn:
            conn.execute("UPDATE Productos SET stock = stock - ? WHERE id = ?", (1, pid))
            conn.execute("INSERT INTO Movimientos_Stock (...) VALUES (...)")
        # commit automático al salir sin excepciones; ROLLBACK si hubo error.
    """
    conn = get_connection(path)
    if conn.in_transaction:
        # SQLite no admite BEGIN anidado. Si esto pasa es un error de
        # programación (una función transaccional llamando a otra), y hay
        # que verlo con ese nombre y no como un "cannot start a transaction
        # within a transaction" suelto en medio de un cobro.
        raise RuntimeError(
            "transaction() anidada: ya hay una transacción abierta en este hilo. "
            "Las funciones que abren transacción no pueden llamarse entre sí.")

    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        try:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
        except sqlite3.Error:
            # Ante un error de disco/IO, SQLite puede haber abortado la
            # transacción por su cuenta; el ROLLBACK entonces falla. Ese
            # fallo secundario no debe tapar la excepción original, que es
            # la que explica qué pasó de verdad.
            pass
        raise
    else:
        try:
            conn.execute("COMMIT")
        except Exception:
            # Un COMMIT que falla (disco lleno, un error de E/S) puede dejar
            # la transacción ABIERTA. Si se deja así, toda transacción
            # siguiente de este hilo revienta con "transaction() anidada" y la
            # Caja no puede cobrar más hasta que la cierran y la abren: un
            # error de un instante convertido en la caja trabada. Se deshace
            # y recién ahí se avisa del error original.
            try:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise


def integrity_check(path: str = None) -> str:
    conn = get_connection(path)
    row = conn.execute("PRAGMA integrity_check").fetchone()
    return row[0] if row else "unknown"


def _columnas_por_tabla_en_schema() -> dict:
    """Parsea sql/schema.sql y devuelve {tabla: {columna: 'definición SQL completa'}}
    a partir de cada CREATE TABLE IF NOT EXISTS. Sirve de única fuente de verdad
    para detectar columnas nuevas que una base ya instalada todavía no tiene."""
    sql_sin_comentarios = re.sub(r"--[^\n]*", "", _schema_sql())

    tablas = {}
    for match in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)\s*\((.*?)\)\s*;",
                              sql_sin_comentarios, re.DOTALL):
        tabla, cuerpo = match.group(1), match.group(2)

        partes, actual, nivel = [], [], 0
        for ch in cuerpo:
            if ch == "(":
                nivel += 1
            elif ch == ")":
                nivel -= 1
            if ch == "," and nivel == 0:
                partes.append("".join(actual))
                actual = []
            else:
                actual.append(ch)
        partes.append("".join(actual))

        columnas = {}
        for parte in partes:
            parte = parte.strip()
            if not parte:
                continue
            primer_token = parte.split(None, 1)[0]
            if primer_token.upper() in _PALABRAS_RESERVADAS_SQL:
                continue  # es una restricción de tabla (PRIMARY KEY, CHECK, etc.), no una columna
            columnas[primer_token] = parte
        tablas[tabla] = columnas
    return tablas


# Las tablas que solo usa la app del depósito. La API del celular NO las
# exige para lo de Leo: con una base que todavía no las tiene (el servicio
# de stock, que las crea, no arrancó después de actualizar), la app de Leo
# tiene que seguir andando y solo la del depósito decir "falta actualizar".
TABLAS_DEPOSITO = ("Depositos", "Stock_Deposito", "Movimientos_Deposito", "Accesos_Deposito",
                   "Cambios_Precio")

# Las de los vencimientos (pos_core/vencimientos.py). Mismo criterio: ni la
# app de Leo ni el resto de la del depósito las exigen. Si el servicio de
# stock todavía no las creó, solo la pantalla de vencimientos dice "falta
# actualizar la PC"; cargar mercadería sigue andando.
TABLAS_VENCIMIENTOS = ("Vencimientos", "Operaciones_Vencimientos", "Ajustes_Vencimientos")

# Las de la voz (pos_core/voz_apodos.py y voz_ia.py). Sin ellas la voz contesta
# igual: lo único que no hace es acordarse de cómo llama Leo a cada producto.
TABLAS_VOZ = ("Voz_Apodos", "Voz_Uso")

# Lo que la API del celular NO le exige a la base para lo de Leo.
TABLAS_OPCIONALES = TABLAS_DEPOSITO + TABLAS_VENCIMIENTOS + TABLAS_VOZ


def columnas_faltantes(path: str, *, solo=None, excluir=()) -> list:
    """Lo que le falta a una base ya instalada para estar al día con
    sql/schema.sql: ['Tabla'] si falta la tabla entera, ['Tabla.columna']
    si falta una columna. Vacía = al día.

    `solo` mira únicamente esas tablas y `excluir` saltea esas (las usa la
    API del celular con TABLAS_OPCIONALES).

    SOLO LEE, y nunca crea nada: si el archivo no está lanza
    FileNotFoundError ANTES de conectar (sqlite3.connect lo crearía). Abre
    su propia conexión (no la del hilo) con mode=rw y la cierra al terminar.
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    conn = sqlite3.connect(_uri_solo_existente(path), uri=True, timeout=5)
    try:
        faltan = []
        for tabla, columnas in _columnas_por_tabla_en_schema().items():
            if (solo is not None and tabla not in solo) or tabla in excluir:
                continue
            existentes = {row[1] for row in conn.execute(f"PRAGMA table_info({tabla})")}
            if not existentes:
                faltan.append(tabla)
                continue
            faltan.extend(f"{tabla}.{col}" for col in columnas if col not in existentes)
        return faltan
    finally:
        conn.close()


def _quitar_clausula_default(definicion: str) -> str:
    """Saca la cláusula DEFAULT ... de una definición de columna,
    respetando paréntesis anidados (p.ej. DEFAULT (strftime(...)))."""
    match = re.search(r"\bDEFAULT\b", definicion, re.IGNORECASE)
    if not match:
        return definicion
    inicio = match.start()
    resto = definicion[match.end():].lstrip()
    consumido = len(definicion[match.end():]) - len(resto)
    fin = match.end() + consumido

    if resto.startswith("("):
        nivel, i = 0, 0
        for i, ch in enumerate(resto):
            if ch == "(":
                nivel += 1
            elif ch == ")":
                nivel -= 1
                if nivel == 0:
                    break
        fin += i + 1
    else:
        # DEFAULT <literal-de-una-palabra> (número, 'texto', CURRENT_TIMESTAMP, etc.)
        token = re.match(r"\S+", resto)
        fin += len(token.group()) if token else 0

    return (definicion[:inicio] + definicion[fin:]).strip()


def aplicar_migraciones(path: str = None) -> list:
    """Pone al día una base ya instalada (potencialmente de una versión
    vieja del programa) con el esquema actual: crea tablas faltantes
    (CREATE TABLE IF NOT EXISTS, ya idempotente) y agrega columnas nuevas
    a tablas existentes vía ALTER TABLE ADD COLUMN, algo que CREATE TABLE
    IF NOT EXISTS no hace por sí solo. Pensado para el USB de
    Mantenimiento: así una instalación vieja no necesita reinstalarse
    entera para recibir cambios de estructura.

    Devuelve la lista de cambios aplicados (vacía si ya estaba al día).
    """
    conn = get_connection(path)
    conn.executescript(_schema_sql())

    cambios = []
    for tabla, columnas in _columnas_por_tabla_en_schema().items():
        existentes = {row[1] for row in conn.execute(f"PRAGMA table_info({tabla})")}
        for nombre_col, definicion in columnas.items():
            if nombre_col in existentes:
                continue
            try:
                conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {definicion}")
                cambios.append(f"{tabla}.{nombre_col} agregada")
            except sqlite3.OperationalError as e:
                if "non-constant default" not in str(e):
                    cambios.append(f"{tabla}.{nombre_col}: no se pudo agregar automáticamente ({e})")
                    continue
                # SQLite no permite ALTER TABLE ADD COLUMN con un DEFAULT
                # calculado (p.ej. strftime('now')); se agrega sin ese
                # DEFAULT en vez de dejar la columna afuera del todo — las
                # filas existentes quedan con NULL ahí, pero las filas
                # nuevas que inserte la app siguen completando el valor
                # ellas mismas.
                # sin DEFAULT no se puede sostener tampoco un NOT NULL (las
                # filas ya existentes no tendrían con qué llenarlo).
                sin_default = re.sub(r"\bNOT\s+NULL\b", "", _quitar_clausula_default(definicion),
                                      flags=re.IGNORECASE).strip()
                try:
                    conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {sin_default}")
                    cambios.append(f"{tabla}.{nombre_col} agregada (sin su valor por defecto "
                                    f"automático, que SQLite no admite agregar después de creada "
                                    f"la tabla; las filas existentes quedan con NULL ahí)")
                except sqlite3.OperationalError as e2:
                    cambios.append(f"{tabla}.{nombre_col}: no se pudo agregar automáticamente ({e2})")

    _mudar_cooldown_de_alertas(conn, cambios)
    return cambios


def _mudar_cooldown_de_alertas(conn, cambios: list) -> None:
    """Pasa el "última alerta enviada" a su tabla propia.

    Antes vivía en Configuracion_Alertas, mezclado con los umbrales, y por
    eso mandar una alerta le creaba al producto un umbral propio que tapaba
    al global para siempre. Se copia el dato para no perder el cooldown y
    que al actualizar no salga una tanda de alertas repetidas.

    Las filas de umbrales NO se borran acá: algunas pueden ser umbrales que
    el dueño puso a propósito, y este código no tiene forma de distinguir
    unas de otras. Para limpiar las que se crearon solas está el botón
    "Quitar TODOS los umbrales propios" del Panel, que es una decisión de
    una persona y no un efecto secundario de actualizar.
    """
    try:
        columnas = {row[1] for row in conn.execute("PRAGMA table_info(Configuracion_Alertas)")}
        if "ultima_alerta_enviada" not in columnas:
            return
        movidas = conn.execute(
            """INSERT OR IGNORE INTO Alertas_Enviadas (producto_codigo, ultima_alerta_enviada)
               SELECT producto_codigo, ultima_alerta_enviada
               FROM Configuracion_Alertas
               WHERE producto_codigo IS NOT NULL AND ultima_alerta_enviada IS NOT NULL"""
        ).rowcount
        if movidas:
            cambios.append(f"Alertas_Enviadas: se mudaron {movidas} marcas de última alerta "
                            f"(antes vivían mezcladas con los umbrales)")
        conn.commit()
    except sqlite3.Error as e:
        # Regla 6: una base que no se puede migrar tiene que poder abrir igual.
        cambios.append(f"Alertas_Enviadas: no se pudo mudar el cooldown ({e})")


def preparar_base(path: str = None) -> list:
    """Lo que corre cada app al arrancar: crear la base si no está y, si ya
    existe pero es de una versión anterior, ponerla al día.

    init_db() sola NO alcanza: hace CREATE TABLE IF NOT EXISTS, así que
    sobre una tabla que ya existe no agrega las columnas nuevas. En un
    pendrive de emergencia reusado (base armada antes de un cambio de
    esquema, ejecutable nuevo encima) eso se traduce en una app que abre
    y vende bien, y recién revienta más tarde en la pantalla que usa la
    columna nueva: pasó con subrubro/costo_sin_iva/margen_ganancia, donde
    la pantalla de precios tiraba "no such column: subrubro".

    Si la migración falla, el error NO se propaga: ante la duda la app
    abre igual (una base sin poner al día vende; una app que no arranca a
    las 8 de la mañana, no). Devuelve los cambios aplicados, o [] si no
    hubo ninguno o si la migración no pudo correr.
    """
    init_db(path)
    try:
        return aplicar_migraciones(path)
    except Exception:
        return []

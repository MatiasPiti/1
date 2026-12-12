"""Vencimientos: qué productos vencen y cuándo, para sacarlos a tiempo.

Lo pidió Matías (12/12/2026). Todo es OPCIONAL: un producto sin fecha
anotada sigue exactamente igual que siempre, y ninguna pantalla obliga a
cargar una. Quién ve qué:

- El empleado del depósito anota la fecha desde su app ("Otter Depósito",
  rutas /api/deposito/vencimientos...) cuando llega la mercadería, y le
  salta un AVISO con la app abierta cuando algo entra en los días de
  anticipación (14 por defecto: dos semanas) o ya venció.
- Leo lo ve SOLO en la pestaña "Vencimientos" del Panel y del Dueño Remoto:
  sin Telegram ni carteles. Desde ahí elige con cuántos días de anticipación
  avisar, y también puede anotar una fecha o darla por resuelta.

Cómo está hecho, y por qué:

- Una fila por tanda, no una fecha por producto: la leche que entró el
  lunes y la que entró el jueves vencen distinto. Anotar otra vez el mismo
  producto con la misma fecha y en el mismo lugar se JUNTA con la que ya
  estaba (le suma la cantidad) en vez de duplicar la fila y el aviso.
- El producto va por uuid_unico, como en los depósitos: la reimportación de
  la lista le puede cambiar el código y por código se perdería la fecha.
- Cada anotación del celular trae un número de operación: reintentar tras un
  corte no anota ni suma dos veces (tabla Operaciones_Vencimientos).
- La cuenta de "cuántos días faltan" usa la fecha de la PC del local, no la
  del celular: el empleado y Leo ven lo mismo.
- Darlo por resuelto no borra nada: la fila queda con quién y por qué ("Se
  vendió", "Se tiró", "Se anotó mal"), y Leo lo ve en "Resueltos".
- No toca el stock de ningún lado: es una anotación aparte. Sacar lo vencido
  de un depósito sigue siendo "Salieron" en la app (ese sí resta).

Cada función que escribe es UNA transacción (db.transaction).
"""

import calendar
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta

from pos_core.db import TABLAS_VENCIMIENTOS, columnas_faltantes, get_connection, transaction
from pos_core.depositos import ErrorDeposito

DIAS_AVISO_POR_DEFECTO = 14
MINIMO_DIAS_AVISO = 1
MAXIMO_DIAS_AVISO = 365
MAXIMA_CANTIDAD = 100000
LARGO_MAXIMO_NOTA = 200
LARGO_MAXIMO_RESOLUCION = 80
# Una fecha de hace más de un año, o de dentro de más de 10, es un error de
# tipeo (2062 por 2026) y no un vencimiento de verdad.
DIAS_ATRAS_MAXIMO = 366
ANIOS_ADELANTE_MAXIMO = 10

VENCIDO, POR_VENCER, MAS_ADELANTE = "vencido", "por_vencer", "mas_adelante"
FILTROS = ("avisar", "pendientes", "resueltos")

_RE_OPERACION = re.compile(r"[A-Za-z0-9-]{8,64}")


# --------------------------------------------------------------------- #
# Errores (el texto es para mostrar tal cual; `codigo` es el del contrato).
# Heredan de ErrorDeposito: la API del celular ya los contesta con su
# código (404 si no existe, 409 lo demás).
# --------------------------------------------------------------------- #

class VencimientoNoExisteError(ErrorDeposito):
    codigo = "vencimiento_no_existe"


class OperacionUsadaError(ErrorDeposito):
    """El número de operación ya se usó para anotar OTRA cosa (un error de la app)."""
    codigo = "operacion_usada"


# --------------------------------------------------------------------- #
# Ayudantes
# --------------------------------------------------------------------- #

def _ahora() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def tablas_listas(ruta: str) -> bool:
    """La base ya tiene las tablas de los vencimientos. Solo lee; nunca crea.
    FileNotFoundError si la base no está."""
    return not columnas_faltantes(ruta, solo=TABLAS_VENCIMIENTOS)


def _sin_tabla(e: sqlite3.OperationalError) -> bool:
    return "no such table" in str(e)


def _a_fecha(valor) -> date:
    """'YYYY-MM-DD' (lo que manda el celular) o un date. ValueError si no."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        raise ValueError("La fecha de vencimiento tiene que ser año-mes-día (por ejemplo 2026-12-20).")
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise ValueError(f"La fecha {texto} no existe en el calendario.") from None


def leer_fecha(texto, hoy: date = None) -> date:
    """La fecha como la escribe una persona en el Panel: 20/12/2026, 20/12/26,
    20-12-2026, 2026-12-20, 20/12 (sin año: la próxima vez que llega ese
    día; si ya pasó hace más de un mes, la del año que viene) o 03/2027
    (solo mes y año, como viene en muchos envases: el último día de ese mes).
    ValueError con el texto para mostrar si no se entiende.

    La app del depósito lee la fecha con la misma regla (leerFecha, en
    apps/movil_deposito/lib/pantallas/vencimientos.dart): si cambia una,
    cambiar la otra."""
    hoy = hoy or date.today()
    t = str(texto or "").strip()
    if not t:
        raise ValueError("Escribí la fecha de vencimiento (por ejemplo 20/12/2026).")
    sin_anio = False
    solo_mes = re.fullmatch(r"(\d{1,2})[/.-](\d{4})", t)
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", t):
        anio, mes, dia = (int(x) for x in t.split("-"))
    elif solo_mes:
        # Solo con el año entero: "03/27" sigue leyéndose día/mes (y da error,
        # no existe el mes 27). Adivinar ahí puede anotar otra fecha sin avisar.
        mes, anio = int(solo_mes.group(1)), int(solo_mes.group(2))
        if not 1 <= mes <= 12:
            raise ValueError(f"La fecha «{t}» no existe en el calendario.")
        dia = calendar.monthrange(anio, mes)[1]
    else:
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2}|\d{4}))?", t)
        if not m:
            raise ValueError(f"No entiendo la fecha «{t}»: escribila como día/mes/año (20/12/2026).")
        dia, mes = int(m.group(1)), int(m.group(2))
        if m.group(3) is None:
            anio, sin_anio = hoy.year, True
        else:
            anio = int(m.group(3))
            anio += 2000 if anio < 100 else 0
    try:
        fecha = date(anio, mes, dia)
    except ValueError:
        raise ValueError(f"La fecha «{t}» no existe en el calendario.") from None
    if sin_anio and fecha < hoy - timedelta(days=30):
        try:
            fecha = date(anio + 1, mes, dia)
        except ValueError:   # 29/2 sin año, y el año que viene no es bisiesto
            pass
    return fecha


def _validar_fecha(valor, hoy: date) -> date:
    fecha = _a_fecha(valor)
    if fecha < hoy - timedelta(days=DIAS_ATRAS_MAXIMO):
        raise ValueError(f"La fecha {fecha.strftime('%d/%m/%Y')} es de hace más de un año: revisala.")
    try:
        tope = hoy.replace(year=hoy.year + ANIOS_ADELANTE_MAXIMO)
    except ValueError:   # 29 de febrero
        tope = hoy + timedelta(days=365 * ANIOS_ADELANTE_MAXIMO)
    if fecha > tope:
        raise ValueError(f"La fecha {fecha.strftime('%d/%m/%Y')} es de dentro de más de "
                         f"{ANIOS_ADELANTE_MAXIMO} años: revisala.")
    return fecha


def _cantidad(valor):
    if valor is None:
        return None
    # bool es int en Python: True no puede valer 1 unidad.
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValueError("La cantidad tiene que ser un número entero (o dejarla vacía).")
    if valor < 1 or valor > MAXIMA_CANTIDAD:
        raise ValueError(f"La cantidad tiene que ser de 1 a {MAXIMA_CANTIDAD} (o dejarla vacía).")
    return valor


def _texto(valor, largo: int):
    return (str(valor).strip()[:largo] or None) if valor else None


def _operacion(operacion):
    if operacion is None:
        return None
    operacion = str(operacion).strip()
    if not _RE_OPERACION.fullmatch(operacion):
        raise ValueError("El número de operación no tiene el formato esperado.")
    return operacion


def estado_de(dias_restantes: int, dias_aviso: int) -> str:
    """vencido (ya pasó la fecha), por_vencer (faltan `dias_aviso` días o
    menos, incluido el mismo día) o mas_adelante."""
    if dias_restantes < 0:
        return VENCIDO
    if dias_restantes <= dias_aviso:
        return POR_VENCER
    return MAS_ADELANTE


def texto_faltan(dias_restantes: int) -> str:
    """Para mostrar: "Venció hace 3 días", "Vence hoy", "Faltan 5 días"..."""
    if dias_restantes < -1:
        return f"Venció hace {-dias_restantes} días"
    if dias_restantes == -1:
        return "Venció ayer"
    if dias_restantes == 0:
        return "Vence hoy"
    if dias_restantes == 1:
        return "Vence mañana"
    return f"Faltan {dias_restantes} días"


# --------------------------------------------------------------------- #
# Días de anticipación (Ajustes_Vencimientos)
# --------------------------------------------------------------------- #

def dias_aviso() -> int:
    """Con cuántos días de anticipación se avisa. 14 si nunca se cambió, o si
    la base todavía no tiene la tabla (nunca frena a nadie por esto)."""
    try:
        fila = get_connection().execute(
            "SELECT valor FROM Ajustes_Vencimientos WHERE clave = 'dias_aviso'").fetchone()
    except sqlite3.OperationalError as e:
        if _sin_tabla(e):
            return DIAS_AVISO_POR_DEFECTO
        raise
    try:
        dias = int(fila["valor"]) if fila else DIAS_AVISO_POR_DEFECTO
    except (TypeError, ValueError):
        return DIAS_AVISO_POR_DEFECTO
    return dias if MINIMO_DIAS_AVISO <= dias <= MAXIMO_DIAS_AVISO else DIAS_AVISO_POR_DEFECTO


def definir_dias_aviso(dias, *, usuario: str) -> int:
    """Lo elige Leo desde el Panel. Devuelve el valor guardado."""
    if isinstance(dias, str) and dias.strip().isdigit():
        dias = int(dias.strip())
    if isinstance(dias, bool) or not isinstance(dias, int) or not MINIMO_DIAS_AVISO <= dias <= MAXIMO_DIAS_AVISO:
        raise ValueError(f"Los días de anticipación tienen que ser de {MINIMO_DIAS_AVISO} a {MAXIMO_DIAS_AVISO}.")
    with transaction() as conn:
        conn.execute(
            """INSERT INTO Ajustes_Vencimientos (clave, valor, actualizado_por, actualizado_en)
               VALUES ('dias_aviso', ?, ?, ?)
               ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, actualizado_por = excluded.actualizado_por,
                                                actualizado_en = excluded.actualizado_en""",
            (str(dias), usuario, _ahora()))
    return dias


# --------------------------------------------------------------------- #
# Lectura
# --------------------------------------------------------------------- #

_SQL_ITEM = """
SELECT v.*, COALESCE(p.codigo, v.producto_codigo) AS codigo_actual,
       COALESCE(p.nombre, v.producto_nombre) AS nombre_actual,
       COALESCE(p.activo, 0) AS producto_activo, d.nombre AS deposito_nombre
FROM Vencimientos v
LEFT JOIN Productos p ON p.uuid_unico = v.producto_uuid
LEFT JOIN Depositos d ON d.id = v.deposito_id
"""


def _item(f, hoy: date, dias: int) -> dict:
    fecha = date.fromisoformat(f["fecha_vencimiento"])
    faltan = (fecha - hoy).days
    return {"id": f["id"], "codigo": f["codigo_actual"], "nombre": f["nombre_actual"],
            "fecha": f["fecha_vencimiento"], "dias_restantes": faltan, "estado": estado_de(faltan, dias),
            "cantidad": f["cantidad"], "deposito_id": f["deposito_id"],
            # None = en el local (o no se dijo dónde).
            "deposito": f["deposito_nombre"] if f["deposito_id"] is not None else None,
            "nota": f["nota"], "usuario": f["usuario"], "creado_en": f["creado_en"],
            "resuelto": bool(f["resuelto"]), "resolucion": f["resolucion"], "resuelto_por": f["resuelto_por"],
            "resuelto_en": f["resuelto_en"], "producto_activo": bool(f["producto_activo"])}


def _item_de(conn, vencimiento_id: int, hoy: date) -> dict:
    fila = conn.execute(_SQL_ITEM + " WHERE v.id = ?", (vencimiento_id,)).fetchone()
    if fila is None:
        raise VencimientoNoExisteError("Esa fecha de vencimiento ya no está anotada: volvé a la lista.")
    return _item(fila, hoy, _dias_aviso_en(conn))


def _dias_aviso_en(conn) -> int:
    fila = conn.execute("SELECT valor FROM Ajustes_Vencimientos WHERE clave = 'dias_aviso'").fetchone()
    try:
        dias = int(fila["valor"]) if fila else DIAS_AVISO_POR_DEFECTO
    except (TypeError, ValueError):
        return DIAS_AVISO_POR_DEFECTO
    return dias if MINIMO_DIAS_AVISO <= dias <= MAXIMO_DIAS_AVISO else DIAS_AVISO_POR_DEFECTO


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def listar(filtro: str = "avisar", *, deposito_id: int = None, q: str = "", limite: int = 500,
           hoy: date = None) -> list:
    """Las fechas anotadas.

    - "avisar": las que hay que mirar ya (vencidas y las que vencen dentro de
      los días de anticipación), de la más urgente a la menos.
    - "pendientes": todas las que no se dieron por resueltas, por fecha.
    - "resueltos": las resueltas, de la última que se resolvió para atrás.

    `deposito_id` las de un depósito; `q` busca por código o nombre.
    """
    if filtro not in FILTROS:
        raise ValueError(f"Filtro inválido: tiene que ser {', '.join(FILTROS)}.")
    hoy = hoy or date.today()
    conn = get_connection()
    dias = _dias_aviso_en(conn)
    condiciones, params = [], []
    if filtro == "resueltos":
        condiciones.append("v.resuelto = 1")
        orden = "v.resuelto_en DESC, v.id DESC"
    else:
        condiciones.append("v.resuelto = 0")
        orden = "v.fecha_vencimiento, v.id"
        if filtro == "avisar":
            condiciones.append("v.fecha_vencimiento <= ?")
            params.append((hoy + timedelta(days=dias)).isoformat())
    if deposito_id is not None:
        condiciones.append("v.deposito_id = ?")
        params.append(deposito_id)
    termino = (q or "").strip()
    if termino:
        like = f"%{_escapar_like(termino)}%"
        condiciones.append("(COALESCE(p.codigo, v.producto_codigo) LIKE ? ESCAPE '\\' "
                           "OR COALESCE(p.nombre, v.producto_nombre) LIKE ? ESCAPE '\\')")
        params += [like, like]
    sql = _SQL_ITEM + " WHERE " + " AND ".join(condiciones) + f" ORDER BY {orden} LIMIT ?"
    return [_item(f, hoy, dias) for f in conn.execute(sql, params + [int(limite)]).fetchall()]


def resumen(hoy: date = None) -> dict:
    """Cuántas hay que mirar: lo que muestra la tarjeta de la app del
    depósito y el título de la pestaña del Panel."""
    hoy = hoy or date.today()
    conn = get_connection()
    dias = _dias_aviso_en(conn)
    r = conn.execute(
        """SELECT COALESCE(SUM(fecha_vencimiento < ?), 0) AS vencidos,
                  COALESCE(SUM(fecha_vencimiento >= ? AND fecha_vencimiento <= ?), 0) AS por_vencer,
                  COUNT(*) AS pendientes
           FROM Vencimientos WHERE resuelto = 0""",
        (hoy.isoformat(), hoy.isoformat(), (hoy + timedelta(days=dias)).isoformat())).fetchone()
    return {"dias_aviso": dias, "hoy": hoy.isoformat(), "vencidos": r["vencidos"],
            "por_vencer": r["por_vencer"], "pendientes": r["pendientes"]}


def vista(filtro: str = "avisar", *, deposito_id: int = None, q: str = "", limite: int = 500,
          hoy: date = None) -> dict:
    """El resumen y la lista juntos (lo que pide la app del depósito)."""
    hoy = hoy or date.today()
    return dict(resumen(hoy=hoy), lista=listar(filtro, deposito_id=deposito_id, q=q, limite=limite, hoy=hoy))


# --------------------------------------------------------------------- #
# Escritura
# --------------------------------------------------------------------- #

def anotar(codigo: str, fecha, *, usuario: str, cantidad: int = None, deposito_id: int = None,
           nota: str = None, operacion: str = None, hoy: date = None) -> dict:
    """Anota que `cantidad` (opcional) de un producto vence en `fecha`, en un
    depósito o en el local (`deposito_id` None).

    Si ya hay una anotación SIN resolver del mismo producto, con la misma
    fecha y en el mismo lugar, se junta con esa (se suman las cantidades) y
    vuelve con "junto": True: dos avisos de lo mismo no le sirven a nadie.
    Con `operacion` (el celular), repetirla no anota ni suma de nuevo:
    vuelve con "repetida": True.
    """
    from pos_core.depositos import _deposito, _producto
    hoy = hoy or date.today()
    fecha = _validar_fecha(fecha, hoy)
    cantidad = _cantidad(cantidad)
    nota = _texto(nota, LARGO_MAXIMO_NOTA)
    operacion = _operacion(operacion)
    with transaction() as conn:
        if operacion is not None:
            hecha = conn.execute("SELECT vencimiento_id FROM Operaciones_Vencimientos WHERE operacion = ?",
                                 (operacion,)).fetchone()
            if hecha is not None:
                item = _item_de(conn, hecha["vencimiento_id"], hoy)
                previa = conn.execute("SELECT producto_uuid FROM Vencimientos WHERE id = ?",
                                      (hecha["vencimiento_id"],)).fetchone()
                mismo = conn.execute("SELECT 1 FROM Productos WHERE uuid_unico = ? AND codigo = ?",
                                     (previa["producto_uuid"], (codigo or "").strip())).fetchone()
                if not mismo or item["fecha"] != fecha.isoformat() or item["deposito_id"] != deposito_id:
                    raise OperacionUsadaError("Ese número de operación ya se usó para otra cosa. Probá de nuevo.")
                return dict(item, repetida=True, junto=False)
        # Un producto dado de baja también: su mercadería puede seguir en el galpón.
        producto = _producto(conn, codigo, solo_activos=False)
        if deposito_id is not None:
            _deposito(conn, deposito_id)
        igual = conn.execute(
            """SELECT id, cantidad, nota FROM Vencimientos
               WHERE producto_uuid = ? AND fecha_vencimiento = ? AND resuelto = 0
                 AND deposito_id IS ? ORDER BY id LIMIT 1""",
            (producto["uuid_unico"], fecha.isoformat(), deposito_id)).fetchone()
        if igual is not None:
            vencimiento_id = igual["id"]
            # Sin cantidad en alguna de las dos: no se sabe cuántos son en total,
            # así que queda la que se sabía (o ninguna).
            if cantidad is not None and igual["cantidad"] is not None:
                total = igual["cantidad"] + cantidad
                if total > MAXIMA_CANTIDAD:
                    raise ValueError(f"Juntas pasarían de {MAXIMA_CANTIDAD} unidades: revisá la cantidad.")
                conn.execute("UPDATE Vencimientos SET cantidad = ? WHERE id = ?", (total, vencimiento_id))
            if nota and not igual["nota"]:
                conn.execute("UPDATE Vencimientos SET nota = ? WHERE id = ?", (nota, vencimiento_id))
            junto = True
        else:
            cur = conn.execute(
                """INSERT INTO Vencimientos (uuid_unico, producto_uuid, producto_codigo, producto_nombre,
                                             fecha_vencimiento, cantidad, deposito_id, nota, usuario, creado_en)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), producto["uuid_unico"], producto["codigo"], producto["nombre"],
                 fecha.isoformat(), cantidad, deposito_id, nota, usuario, _ahora()))
            vencimiento_id = cur.lastrowid
            junto = False
        if operacion is not None:
            conn.execute("INSERT INTO Operaciones_Vencimientos (operacion, vencimiento_id, fecha_hora) VALUES (?,?,?)",
                         (operacion, vencimiento_id, _ahora()))
        return dict(_item_de(conn, vencimiento_id, hoy), repetida=False, junto=junto)


def resolver(vencimiento_id: int, *, usuario: str, motivo: str = None, hoy: date = None) -> dict:
    """Da por resuelta una fecha anotada (se vendió, se tiró, se anotó mal):
    deja de avisar. No borra la fila. Resolver una que ya estaba resuelta no
    cambia nada y vuelve con "repetida": True (un reintento tras un corte)."""
    if isinstance(vencimiento_id, bool) or not isinstance(vencimiento_id, int):
        raise VencimientoNoExisteError("Esa fecha de vencimiento no existe.")
    hoy = hoy or date.today()
    motivo = _texto(motivo, LARGO_MAXIMO_RESOLUCION) or "Resuelto"
    with transaction() as conn:
        item = _item_de(conn, vencimiento_id, hoy)
        if item["resuelto"]:
            return dict(item, repetida=True)
        conn.execute("UPDATE Vencimientos SET resuelto = 1, resuelto_por = ?, resuelto_en = ?, resolucion = ? "
                     "WHERE id = ?", (usuario, _ahora(), motivo, vencimiento_id))
        return dict(_item_de(conn, vencimiento_id, hoy), repetida=False)

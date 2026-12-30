"""API de la app del celular ("Panel Dueño", Android), puerto 8766.

Corre como servicio de Windows propio (ApiCelular.exe, ver
services/api_celular_servicio.py), aparte del StockService y de la API
remota del 8765, que no se tocan. Es una capa fina HTTP/JSON sobre pos_core:
no escribe SQL (las lecturas nuevas están en pos_core/panel_celular.py) y
las escrituras pasan por las mismas funciones que usa el Panel.

Reglas que esto cuida (ver la espec y CLAUDE.md):
- Regla 1: solo se entra por Tailscale. Además del firewall, el primer
  middleware exige que la IP de origen Y la local sean de Tailscale y
  distintas entre sí; desde la propia PC solo se ve /api/salud.
- Nunca crea la base ni corre migraciones: abre todo con
  db.usar_solo_base_existente (mode=rw) y si falta la base lo dice en
  /api/salud y contesta 503, sin caerse.
- Nada de monitor de Telegram (lo sigue haciendo el StockService).
- Regla 4: nunca devuelve ni loguea el token del bot, el PIN ni la sesión.

FastAPI, pydantic y uvicorn se importan recién en crear_app() /
iniciar_servidor(): el servicio queda Running al instante aunque esas
importaciones tarden, y los verbos de consola no las necesitan.
"""

import functools
import ipaddress
import json
import logging
import math
import os
import re
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.request
from collections import deque
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from logging.handlers import RotatingFileHandler

from pos_core import acceso_celular, config, db, panel_celular, paths, registro

FIRMA = "otter-api-celular"
# 3: alta de productos (POST /api/productos, /api/catalogo/valores) y filtros
# guardados (/api/filtros). Todo lo del 2 sigue igual: una app de contrato 2
# anda contra esta API, y una app nueva contra una PC de contrato 2 recibe
# "ruta_inexistente" solo en lo nuevo.
# 4: lo que Leo hacía en la laptop y le faltaba en el celular. El nombre y el
# rubro de un producto (/api/ficha), el costo y la ganancia en el alta, el
# ajuste sobre el costo o la ganancia (/api/ajustes), la misma ganancia para
# todos (/api/ganancia), ofertas (/api/ofertas), el umbral de un producto
# (/api/config/umbrales-propios), vencimientos (/api/vencimientos) y lo que se
# quitó del carrito (/api/lineas-eliminadas). Lo del 3 sigue igual, ruta por
# ruta: lo nuevo va en rutas nuevas. Las dos excepciones son datos OPCIONALES
# de pedidos que ya existían (los costos en POST /api/productos, y el IVA y el
# código en POST /api/precios/recalcular): una PC de contrato 3 los ignora sin
# avisar, así que la app los ofrece solo si la PC dice contrato 4.
# 5: la voz (/api/voz/...). Leo pregunta hablando y la PC contesta con lo que hay
# en la base. De solo lectura, y toda en rutas nuevas: lo del 4 sigue igual.
CONTRATO = 5
VERSION_API = "2.5.0"
PUERTO_POR_DEFECTO = 8766
SERVICIO = "SistemaDualApiCelular"

ORIGEN = "MAESTRO"
PATRON_SIN_ESPACIOS = r"^\S+$"   # el código de un producto nuevo (la cámara nunca lee espacios)
LIMITE_JSON = 1024 * 1024
LIMITE_PDF = 20 * 1024 * 1024
RUTA_ANALIZAR = "/api/facturas/analizar"

LIMITE_CONTEXTO_VOZ = 20_000    # el hilo de la charla que va y viene con cada pregunta (lo más largo son ~8.000)

log = logging.getLogger("api_celular")
log_cambios = logging.getLogger("api_celular.cambios")
log_voz = logging.getLogger("api_celular.voz")

REDES_TAILSCALE = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))

TEXTO_BASE_NO = ("La API no encuentra la base del negocio: ApiCelular tiene que estar en "
                 "C:\\SistemaDual\\ApiCelular.")
TEXTO_BASE_VIEJA = ("La base del negocio tiene una versión vieja: abrí la Caja una vez o corré el "
                    "Actualizador. No se tocó nada.")
TEXTO_BASE_OCUPADA = "La base está ocupada: no se aplicó nada. Probá de nuevo."
TEXTO_SECRETO = ("El archivo de seguridad de la API está dañado: hay que revisarlo en la PC "
                 "(no se regeneró nada).")
TEXTO_SESION = "Sesión vencida o inválida. Ingresá el PIN de nuevo."
TEXTO_DEPOSITO_BASE_VIEJA = ("La PC del local todavía no tiene lo de los depósitos: hay que correr el Actualizador "
                             "(o abrir la Caja una vez). No se tocó nada.")
TEXTO_VENCIMIENTOS_BASE_VIEJA = ("La PC del local todavía no tiene lo de los vencimientos: hay que correr el "
                                 "Actualizador (o abrir la Caja una vez). Lo demás anda igual.")
TEXTOS_PIN_DEPOSITO = {
    "no_definido": "Todavía no hay PIN para el celular del depósito: lo define Leo en la PC del local "
                   "(menú Inicio > Otter > «Otter - PIN del depósito»).",
    "quitado": "A este celular le quitaron el acceso al depósito. Si es un error, hablá con Leo.",
    "anulado": "El PIN del depósito quedó anulado: hay que definir uno nuevo en la PC del local.",
    "secreto_perdido": "Se perdió el secreto de la API: hay que volver a definir el PIN del depósito en la PC.",
    "base_desactualizada": TEXTO_DEPOSITO_BASE_VIEJA,
}
TEXTO_RED = "Solo se aceptan conexiones por Tailscale."
TEXTO_INTERNO = "Error inesperado en la PC: quedó anotado en el log."
TEXTOS_PIN = {
    "no_definido": "Todavía no hay PIN para el celular: hay que definirlo en la PC del local.",
    "anulado": "El PIN viejo quedó anulado: hay que definir uno nuevo en la PC del local.",
    "secreto_perdido": "Se perdió el secreto de la API: hay que volver a definir el PIN en la PC del local.",
}


# --------------------------------------------------------------------- #
# Logs
# --------------------------------------------------------------------- #

# El tapado de secretos vive en pos_core.registro: lo usa también el log del
# servicio de stock. Se deja el nombre acá porque es por donde se lo busca.
FormatterQueTapa = registro.FormatterQueTapa


_handlers_propios = []


def configurar_logs(modo: str = "servicio") -> None:
    """Logs rotativos en <base>/logs.

    modo "servicio" (también consola): api_celular.log (2 MB x 5),
    api_celular_cambios.log (1 MB x 10) y api_celular_voz.log (1 MB x 3). modo
    "cli": api_celular_cli.log (1 MB x 3) y NADA más: en Windows rotar un
    archivo que otro proceso tiene abierto falla y el archivo crece sin
    límite, así que la consola y el servicio nunca comparten archivo.
    """
    carpeta = paths.logs_dir()
    raiz = logging.getLogger()
    cerrar_logs()

    formato = FormatterQueTapa("%(asctime)s %(levelname)s %(message)s")
    if modo == "cli":
        principal = RotatingFileHandler(os.path.join(carpeta, "api_celular_cli.log"),
                                        maxBytes=1024 * 1024, backupCount=3, encoding="utf-8")
    else:
        principal = RotatingFileHandler(os.path.join(carpeta, "api_celular.log"),
                                        maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8")
    principal.setFormatter(formato)
    raiz.addHandler(principal)
    raiz.setLevel(logging.INFO)
    _handlers_propios.append((raiz, principal))
    # uvicorn y uvicorn.error van al mismo archivo (propagan a la raíz). El
    # access log de uvicorn queda apagado: incluye la query string.
    for nombre in ("uvicorn", "uvicorn.error"):
        logging.getLogger(nombre).propagate = True
    for nombre in ("httpx", "httpx2"):          # el de la librería de la IA
        logging.getLogger(nombre).setLevel(logging.WARNING)

    log_cambios.propagate = log_voz.propagate = False
    if modo != "cli":
        for lg, archivo, cuantos in ((log_cambios, "api_celular_cambios.log", 10), (log_voz, "api_celular_voz.log", 3)):
            handler = RotatingFileHandler(os.path.join(carpeta, archivo), maxBytes=1024 * 1024, backupCount=cuantos,
                                          encoding="utf-8")
            handler.setFormatter(FormatterQueTapa("%(message)s"))
            lg.addHandler(handler)
            lg.setLevel(logging.INFO)
            _handlers_propios.append((lg, handler))


def cerrar_logs() -> None:
    """Suelta los archivos de log (la autoprueba borra su carpeta al final, y
    en Windows no se puede borrar un archivo abierto)."""
    for logger, handler in _handlers_propios:
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass
    _handlers_propios.clear()


_anotados = {}
_lock_anotados = threading.Lock()
_reloj_anotar = time.monotonic


def _anotar_cada_hora(clave: str, texto: str, nivel: int = logging.WARNING) -> bool:
    """Errores que se repiten (bind, hilo caído, autochequeo, config): una
    línea por hora por tipo, con la cuenta. Sin esto un puerto ocupado
    escribiría una línea por minuto para siempre."""
    with _lock_anotados:
        ahora = _reloj_anotar()
        ultima, cuenta = _anotados.get(clave, (None, 0))
        if ultima is not None and ahora - ultima < 3600:
            _anotados[clave] = (ultima, cuenta + 1)
            return False
        _anotados[clave] = (ahora, 0)
    log.log(nivel, texto + (f" (se repitió {cuenta} veces desde la anotación anterior)" if cuenta else ""))
    return True


# --------------------------------------------------------------------- #
# Errores
# --------------------------------------------------------------------- #

class ErrorApi(Exception):
    """Un error con su forma del contrato: {"detail", "codigo", ...extra}."""

    def __init__(self, status: int, codigo: str, detalle: str, **extra):
        super().__init__(detalle)
        self.status, self.codigo, self.detalle, self.extra = status, codigo, detalle, extra

    def contenido(self) -> dict:
        return {"detail": self.detalle, "codigo": self.codigo, **self.extra}


def _no_existe(codigo: str) -> ErrorApi:
    return ErrorApi(404, "no_existe", f"Producto con código '{codigo}' no existe o está inactivo")


def _filtro_no_existe(nombre: str) -> ErrorApi:
    return ErrorApi(404, "filtro_no_existe", f"El filtro «{nombre}» no existe: lo borraron desde otro lado.")


def _numero_ar(valor: float) -> str:
    """2420 -> '2.420'; 2479.34 -> '2.479,34' (a la argentina, como la app)."""
    valor = round(float(valor), 2)
    entero, centavos = divmod(round(abs(valor) * 100), 100)
    texto = f"{int(entero):,}".replace(",", ".")
    if centavos:
        texto += f",{int(centavos):02d}"
    return ("-" if valor < 0 else "") + texto


_NOMBRE_CAMPO_PRECIO = {"costo_sin_iva": "El costo sin IVA", "precio_compra": "El precio de costo",
                        "margen_ganancia": "El % de ganancia", "precio_venta": "El precio final"}


def texto_precio_cambio(campo: str, antes: float, ahora: float) -> str:
    if campo == "margen_ganancia":
        valores = f"era {_numero_ar(antes)} %, ahora es {_numero_ar(ahora)} %"
    else:
        valores = f"era $ {_numero_ar(antes)}, ahora es $ {_numero_ar(ahora)}"
    return f"{_NOMBRE_CAMPO_PRECIO.get(campo, campo)} cambió mientras tanto: {valores}. Revisalo de nuevo."


_NOMBRE_CAMPO_FICHA = {"nombre": "El nombre", "categoria": "El rubro", "subrubro": "El subrubro"}


def texto_ficha_cambio(campo: str, antes: str, ahora: str) -> str:
    era = f"era «{antes}»" if antes else "estaba vacío"
    es = f"ahora es «{ahora}»" if ahora else "ahora está vacío"
    return f"{_NOMBRE_CAMPO_FICHA.get(campo, campo)} cambió mientras tanto: {era}, {es}. Revisalo de nuevo."


def _texto_numero(valor) -> str:
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor)


def traducir_error_validacion(errores: list) -> tuple:
    """(status, contenido) para un error de pydantic. NUNCA devuelve el valor
    recibido (el campo "input" de pydantic podría traer el PIN)."""
    if any(e.get("type") == "extra_forbidden" for e in errores):
        return 422, {"detail": "El token y el chat del bot se cargan en el Panel de la PC.",
                     "codigo": "solo_en_la_pc"}
    e = errores[0] if errores else {}
    tipo, ctx = e.get("type", ""), e.get("ctx") or {}
    loc = [str(x) for x in e.get("loc", ())]
    campo = ".".join(loc[1:]) if len(loc) > 1 and loc[0] in ("body", "query", "path", "header") else ".".join(loc)
    if tipo == "missing":
        mensaje = "falta"
    elif tipo == "greater_than":
        mensaje = f"tiene que ser mayor a {_texto_numero(ctx.get('gt'))}"
    elif tipo == "greater_than_equal":
        mensaje = f"tiene que ser mayor o igual a {_texto_numero(ctx.get('ge'))}"
    elif tipo == "less_than":
        mensaje = f"tiene que ser menor a {_texto_numero(ctx.get('lt'))}"
    elif tipo == "less_than_equal":
        mensaje = f"tiene que ser menor o igual a {_texto_numero(ctx.get('le'))}"
    elif tipo in ("int_parsing", "int_type", "int_from_float"):
        mensaje = "tiene que ser un número entero"
    elif tipo in ("float_parsing", "float_type", "finite_number"):
        mensaje = "tiene que ser un número"
    elif tipo in ("string_too_short", "string_too_long", "too_short", "too_long"):
        mensaje = "largo inválido"
    elif tipo == "literal_error":
        mensaje = "valor no permitido"
    elif tipo == "string_pattern_mismatch":
        mensaje = "no puede tener espacios" if ctx.get("pattern") == PATRON_SIN_ESPACIOS else "formato inválido"
    elif tipo in ("bool_parsing", "bool_type"):
        mensaje = "tiene que ser verdadero o falso"
    elif tipo == "value_error":
        mensaje = str(e.get("msg", "")).replace("Value error, ", "", 1) or "valor inválido"
    else:
        mensaje = "valor inválido"
    return 422, {"detail": f"Dato inválido en «{campo}»: {mensaje}", "codigo": "dato_invalido", "campo": campo}


# --------------------------------------------------------------------- #
# Middlewares ASGI puros (no dependen de FastAPI)
# --------------------------------------------------------------------- #

async def _responder_json(send, status: int, contenido: dict) -> None:
    cuerpo = json.dumps(contenido, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(cuerpo)).encode("ascii"))]})
    await send({"type": "http.response.body", "body": cuerpo})


def _ip(texto):
    """ip_address o None. Una IPv6 que es una IPv4 mapeada se desarma."""
    try:
        ip = ipaddress.ip_address(str(texto).split("%", 1)[0])
    except (ValueError, TypeError):
        return None
    if ip.version == 6 and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def es_tailscale(ip) -> bool:
    return ip is not None and any(ip.version == red.version and ip in red for red in REDES_TAILSCALE)


def es_loopback(ip) -> bool:
    return ip is not None and ip.is_loopback


def _ip_cliente(scope) -> str:
    cliente = scope.get("client")
    return str(cliente[0]) if cliente else "-"


class FiltroRedMiddleware:
    """Primera barrera de la regla 1, en el código (las otras dos son la
    regla de firewall atada a la placa de Tailscale y la app).

    Pasa solo si la IP de origen Y la local están en el rango de Tailscale y
    son DISTINTAS: una conexión de la PC a su propia 100.x llega con origen
    == destino, y así entraría un `tailscale serve` o un `funnel` montado
    encima (que la publicaría en internet). Desde loopback solo GET
    /api/salud: por ahí entran serve/funnel, y el autochequeo y el watchdog
    solo necesitan la salud. No hay ninguna clave de config que lo afloje.
    """

    def __init__(self, app, permitir_loopback_total: bool = False):
        self.app = app
        self.permitir_loopback_total = permitir_loopback_total

    def _pasa(self, scope) -> bool:
        cliente, servidor = scope.get("client") or (None,), scope.get("server") or (None,)
        c, s = _ip(cliente[0]), _ip(servidor[0])
        if c is not None and es_loopback(c):
            return self.permitir_loopback_total or (scope.get("method") == "GET"
                                                     and scope.get("path") == "/api/salud")
        if c is not None and s is not None and c == s:
            return False
        return c is not None and s is not None and es_tailscale(c) and es_tailscale(s)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        if self._pasa(scope):
            await self.app(scope, receive, send)
            return
        ip = _ip_cliente(scope)
        _anotar_cada_hora(f"red:{ip}", f"RECHAZO de red ip={ip} {scope.get('method')} {scope.get('path')}",
                          logging.INFO)
        await _responder_json(send, 403, {"detail": TEXTO_RED, "codigo": "red_no_permitida"})


class LogPedidosMiddleware:
    """Una línea por pedido, sin query string ni cuerpos ni encabezados."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inicio, estado = time.perf_counter(), {"status": 500}

        async def send_registrando(mensaje):
            if mensaje["type"] == "http.response.start":
                estado["status"] = mensaje["status"]
            await send(mensaje)

        try:
            await self.app(scope, receive, send_registrando)
        finally:
            log.info("PEDIDO ip=%s sesion=%s %s %s %s %dms", _ip_cliente(scope), scope.get("otter_sesion") or "-",
                     scope.get("method"), scope.get("path"), estado["status"],
                     (time.perf_counter() - inicio) * 1000)


_CLASE_CUERPO_GRANDE = []


def _cuerpo_demasiado_grande(detalle: str):
    """HTTPException a propósito: FastAPI convierte cualquier otra excepción
    al leer el cuerpo en un 400 genérico, y deja pasar las HTTPException."""
    if not _CLASE_CUERPO_GRANDE:
        from starlette.exceptions import HTTPException

        class CuerpoDemasiadoGrande(HTTPException):
            otter_413 = True

        _CLASE_CUERPO_GRANDE.append(CuerpoDemasiadoGrande)
    return _CLASE_CUERPO_GRANDE[0](status_code=413, detail=detalle)


class LimiteCuerpoMiddleware:
    """Corta con 413 un cuerpo más grande que el límite de la ruta ANTES de
    que llegue a memoria o a disco. Mira el Content-Length declarado y además
    cuenta los bytes que llegan (un envío chunked tampoco lo esquiva)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("path") == RUTA_ANALIZAR:
            limite, detalle = LIMITE_PDF, "El PDF supera los 20 MB."
        else:
            limite, detalle = LIMITE_JSON, "El pedido es demasiado grande."
        for nombre, valor in scope.get("headers", []):
            if nombre.lower() == b"content-length":
                try:
                    declarado = int(valor)
                except ValueError:
                    continue
                if declarado > limite:
                    await _responder_json(send, 413, {"detail": detalle, "codigo": "demasiado_grande"})
                    return
        recibidos, iniciada = 0, False

        async def receive_con_limite():
            nonlocal recibidos
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                recibidos += len(mensaje.get("body", b""))
                if recibidos > limite:
                    raise _cuerpo_demasiado_grande(detalle)
            return mensaje

        async def send_registrando(mensaje):
            nonlocal iniciada
            if mensaje["type"] == "http.response.start":
                iniciada = True
            await send(mensaje)

        try:
            await self.app(scope, receive_con_limite, send_registrando)
        except Exception as e:
            if not getattr(e, "otter_413", False) or iniciada:
                raise
            await _responder_json(send, 413, {"detail": detalle, "codigo": "demasiado_grande"})


class CapturaErroresMiddleware:
    """Cualquier excepción que no tenga manejador propio: 500 con texto fijo
    y el traceback (tapado) solo en el log. Va adentro de los demás
    middlewares para que el log de pedidos lo registre como cualquier otro."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        iniciada = False

        async def send_registrando(mensaje):
            nonlocal iniciada
            if mensaje["type"] == "http.response.start":
                iniciada = True
            await send(mensaje)

        try:
            await self.app(scope, receive, send_registrando)
        except Exception:
            log.exception("ERROR atendiendo %s %s", scope.get("method"), scope.get("path"))
            if not iniciada:
                await _responder_json(send, 500, {"detail": TEXTO_INTERNO, "codigo": "error_interno"})


# --------------------------------------------------------------------- #
# Bloqueo por intentos de PIN
# --------------------------------------------------------------------- #

MAX_INTENTOS_PIN = 5
BLOQUEO_SEGUNDOS = 300
VENTANA_FALLOS_GLOBALES = 300
MAX_FALLOS_GLOBALES = 20


class BloqueoIntentos:
    """5 fallas desde una IP la bloquean 5 minutos; más de 20 fallas en 5
    minutos sumando todas las IPs bloquean TODOS los logins 5 minutos. Vive
    en memoria: reiniciar el servicio lo limpia."""

    def __init__(self, reloj=time.time):
        self._reloj = reloj
        self._lock = threading.Lock()
        self._fallos, self._bloqueado_hasta = {}, {}
        self._fallos_globales = deque()
        self._bloqueo_global_hasta = 0.0

    def segundos_restantes(self, ip: str) -> int:
        with self._lock:
            hasta = max(self._bloqueado_hasta.get(ip, 0), self._bloqueo_global_hasta)
            return max(0, math.ceil(hasta - self._reloj()))

    def registrar_fallo(self, ip: str) -> dict:
        with self._lock:
            ahora = self._reloj()
            self._fallos[ip] = self._fallos.get(ip, 0) + 1
            fallos, bloqueo_ip, bloqueo_global = self._fallos[ip], False, False
            if self._fallos[ip] >= MAX_INTENTOS_PIN:
                self._bloqueado_hasta[ip] = ahora + BLOQUEO_SEGUNDOS
                self._fallos[ip] = 0
                bloqueo_ip = True
            self._fallos_globales.append(ahora)
            while self._fallos_globales and self._fallos_globales[0] <= ahora - VENTANA_FALLOS_GLOBALES:
                self._fallos_globales.popleft()
            if len(self._fallos_globales) > MAX_FALLOS_GLOBALES:
                self._bloqueo_global_hasta = ahora + BLOQUEO_SEGUNDOS
                self._fallos_globales.clear()
                bloqueo_global = True
            return {"fallos": fallos, "bloqueo_ip": bloqueo_ip, "bloqueo_global": bloqueo_global}

    def registrar_exito(self, ip: str) -> None:
        with self._lock:
            self._fallos.pop(ip, None)
            self._bloqueado_hasta.pop(ip, None)


# --------------------------------------------------------------------- #
# Estado que muestra /api/salud
# --------------------------------------------------------------------- #

def compilado() -> str:
    """version.txt al lado del exe (lo escribe compilar_api_celular.bat)."""
    if not getattr(sys, "frozen", False):
        return "desarrollo"
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "version.txt"),
                  "r", encoding="utf-8-sig") as f:
            texto = f.read().strip()
    except OSError:
        texto = ""
    return texto[:40] or "desconocido"


def _ahora_texto() -> str:
    return datetime.now().isoformat(timespec="seconds")


class EstadoApi:
    """Lo que muestra /api/salud. Lo refresca el Supervisor (cada 15 s) o la
    prueba a mano. salud NUNCA lo calcula en el pedido: así contesta aunque
    la base o los hilos estén trabados."""

    def __init__(self):
        self._lock = threading.Lock()
        self._compilado = compilado()
        self._datos = {"compilado": self._compilado, "nombre_local": "", "estado_al": _ahora_texto(),
                       "pin_configurado": False, "login_disponible": False, "motivo": "base_no_disponible",
                       "base_ok": False, "base_detalle": "todavía no se revisó", "estado_pin": "base_no_disponible"}

    def refrescar(self) -> None:
        """Nunca lanza."""
        try:
            base = panel_celular.estado_base()
            if base["motivo"] == "base_no_disponible":
                estado_pin = "base_no_disponible"
            else:
                estado_pin = acceso_celular.estado_pin()
            if not base["ok"]:
                motivo = base["motivo"]
            elif estado_pin == "secreto_ilegible":
                motivo = "secreto_ilegible"
            elif estado_pin == "base_no_disponible":
                motivo = "base_no_disponible"
            elif estado_pin != "definido":
                motivo = "pin_no_definido"
            else:
                motivo = None
            datos = {"compilado": self._compilado, "nombre_local": panel_celular.nombre_local_real(),
                     "estado_al": _ahora_texto(), "pin_configurado": estado_pin == "definido",
                     "login_disponible": motivo is None, "motivo": motivo, "base_ok": bool(base["ok"]),
                     "base_detalle": base["detalle"], "estado_pin": estado_pin}
            with self._lock:
                self._datos = datos
        except Exception:
            log.exception("No se pudo refrescar el estado de /api/salud")
        finally:
            db.cerrar_conexion()

    def instantanea(self) -> dict:
        with self._lock:
            return dict(self._datos, refrescado_en=self._datos["estado_al"])


def salud(estado: EstadoApi) -> dict:
    d = estado.instantanea()
    return {"ok": True, "servicio": FIRMA, "contrato": CONTRATO, "version_api": VERSION_API,
            "compilado": d["compilado"], "nombre_local": d["nombre_local"], "hora_servidor": _ahora_texto(),
            "estado_al": d["estado_al"], "pin_configurado": d["pin_configurado"],
            "login_disponible": d["login_disponible"], "motivo": d["motivo"],
            "base": {"ok": d["base_ok"], "detalle": d["base_detalle"]}}


# --------------------------------------------------------------------- #
# La app
# --------------------------------------------------------------------- #

def con_base(funcion):
    """Cierra la conexión SQLite del hilo al terminar CADA pedido, en el
    mismo hilo (una dependencia con yield puede cerrarse en otro hilo del
    pool). Así la API no queda con stock.db abierta frente a una
    restauración de arranque.py, que en Windows no puede pisar un archivo
    abierto."""
    @functools.wraps(funcion)
    def envoltura(*args, **kwargs):
        try:
            return funcion(*args, **kwargs)
        finally:
            db.cerrar_conexion()
    return envoltura


@contextmanager
def _como_dato_invalido():
    """Las validaciones de pos_core (ValueError) son un 400 con su texto."""
    from pos_core.precios import PrecioCambiadoError
    from pos_core.products import FichaCambiadaError
    try:
        yield
    except (PrecioCambiadoError, FichaCambiadaError):
        raise       # también son ValueError, pero son un 409 con su propio texto
    except ValueError as e:
        raise ErrorApi(400, "dato_invalido", str(e)) from e


def _sin_repetir(codigos: list) -> list:
    vistos, salida = set(), []
    for c in codigos:
        if c not in vistos:
            vistos.add(c)
            salida.append(c)
    return salida


def _finito_o_none(valor):
    return valor if isinstance(valor, (int, float)) and math.isfinite(valor) else None


def crear_app(estado: EstadoApi = None, permitir_loopback_total: bool = False):
    """La app FastAPI. `permitir_loopback_total` es SOLO para la autoprueba y
    las pruebas (deja entrar a todo desde 127.0.0.1): ninguna clave de config
    lo activa."""
    from typing import Annotated, Any, Dict, List, Literal, Optional, Union

    import anyio.to_thread
    from fastapi import Depends, FastAPI, Query, Request
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse, Response
    from pydantic import AfterValidator, BaseModel, ConfigDict, Field
    from starlette.concurrency import run_in_threadpool
    from starlette.exceptions import HTTPException as StarletteHTTPException
    from starlette.middleware import Middleware

    from pos_core import (alerts, bulk_edit, depositos, filters, ofertas, precios, products, stock_service,
                          vencimientos, voz_apodos, voz_consultas, voz_ia, voz_microsoft)

    db.usar_solo_base_existente(panel_celular.ruta_base_datos())
    estado = estado or EstadoApi()

    @asynccontextmanager
    async def lifespan(_app):
        # 8 hilos: una factura grande o un ajuste de 2000 productos no pueden
        # tomar la PC entera (la caja corre al lado).
        anyio.to_thread.current_default_thread_limiter().total_tokens = 8
        await anyio.to_thread.run_sync(estado.refrescar)
        yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan, middleware=[
        Middleware(FiltroRedMiddleware, permitir_loopback_total=permitir_loopback_total),
        Middleware(LogPedidosMiddleware),
        Middleware(LimiteCuerpoMiddleware),
        Middleware(CapturaErroresMiddleware),
    ])
    app.state.estado = estado

    # ------------------------------------------------------------------ #
    # Manejo de errores
    # ------------------------------------------------------------------ #

    async def _de_error_api(_req, exc: ErrorApi):
        return JSONResponse(status_code=exc.status, content=exc.contenido())

    async def _de_http(_req, exc):
        if getattr(exc, "otter_413", False):
            return JSONResponse(status_code=413, content={"detail": exc.detail, "codigo": "demasiado_grande"})
        if exc.status_code in (404, 405):
            return JSONResponse(status_code=404, content={
                "detail": "Esa función no existe en la PC del local: hay que actualizarla.",
                "codigo": "ruta_inexistente"})
        return JSONResponse(status_code=400, content={"detail": "El pedido está mal armado.",
                                                      "codigo": "dato_invalido"})

    async def _de_validacion(_req, exc):
        status, contenido = traducir_error_validacion(exc.errors())
        return JSONResponse(status_code=status, content=contenido)

    async def _de_no_encontrado(_req, exc):
        return JSONResponse(status_code=404, content={"detail": str(exc), "codigo": "no_existe"})

    async def _de_stock_insuficiente(_req, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc), "codigo": "stock_insuficiente"})

    async def _de_precio_cambiado(_req, exc):
        return JSONResponse(status_code=409, content={
            "detail": texto_precio_cambio(exc.campo, exc.antes, exc.ahora), "codigo": "precio_cambio",
            "campo": exc.campo})

    async def _de_ficha_cambiada(_req, exc):
        return JSONResponse(status_code=409, content={
            "detail": texto_ficha_cambio(exc.campo, exc.antes, exc.ahora), "codigo": "ficha_cambio",
            "campo": exc.campo})

    async def _de_sqlite(_req, exc):
        texto = str(exc).lower()
        if "unable to open database file" in texto:
            return JSONResponse(status_code=503, content={"detail": TEXTO_BASE_NO, "codigo": "base_no_disponible"})
        if "locked" in texto or "busy" in texto:
            return JSONResponse(status_code=503, content={"detail": TEXTO_BASE_OCUPADA, "codigo": "base_ocupada"})
        raise exc

    async def _de_runtime(_req, exc):
        if str(exc).startswith("No se pudo aplicar el movimiento de stock tras"):
            return JSONResponse(status_code=503, content={"detail": TEXTO_BASE_OCUPADA, "codigo": "base_ocupada"})
        raise exc

    async def _de_config_ilegible(_req, _exc):
        return JSONResponse(status_code=503, content={"detail": "No se pudo leer config.ini en la PC: no se tocó nada.",
                                                      "codigo": "config_ilegible"})

    async def _de_secreto(_req, _exc):
        return JSONResponse(status_code=503, content={"detail": TEXTO_SECRETO, "codigo": "secreto_ilegible"})

    async def _de_pdf(_req, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc), "codigo": "pdf_danado"})

    async def _de_deposito(_req, exc):
        # Lo que no existe (el depósito, o el producto en ese depósito) es 404;
        # lo demás (nombre repetido, con mercadería, la cantidad cambió, no
        # alcanza, operación usada) es un 409 que la app explica tal cual.
        no_existe = isinstance(exc, (depositos.DepositoNoExisteError, depositos.NoEstaEnDepositoError,
                                     vencimientos.VencimientoNoExisteError))
        return JSONResponse(status_code=404 if no_existe else 409,
                            content={"detail": str(exc), "codigo": exc.codigo, **exc.extra})

    for clase, manejador in (
            (ErrorApi, _de_error_api), (StarletteHTTPException, _de_http),
            (RequestValidationError, _de_validacion),
            (stock_service.ProductoNoEncontradoError, _de_no_encontrado),
            (stock_service.StockInsuficienteError, _de_stock_insuficiente),
            (precios.PrecioCambiadoError, _de_precio_cambiado),
            (products.FichaCambiadaError, _de_ficha_cambiada), (sqlite3.Error, _de_sqlite),
            (RuntimeError, _de_runtime), (config.ConfigIlegibleError, _de_config_ilegible),
            (acceso_celular.SecretoIlegibleError, _de_secreto), (panel_celular.PdfInvalidoError, _de_pdf),
            (depositos.ErrorDeposito, _de_deposito)):
        app.add_exception_handler(clase, manejador)

    # ------------------------------------------------------------------ #
    # Dependencias
    # ------------------------------------------------------------------ #

    def base_lista() -> bool:
        """Antes de cualquier cosa que toque la base (FastAPI resuelve las
        dependencias ANTES de entrar al endpoint, así que el chequeo vive acá)."""
        try:
            if not os.path.isfile(panel_celular.ruta_base_datos()):
                raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)
            try:
                ok = panel_celular.columnas_ok()
            except (FileNotFoundError, sqlite3.DatabaseError):
                raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)
            if not ok:
                raise ErrorApi(503, "base_desactualizada", TEXTO_BASE_VIEJA)
            return True
        finally:
            db.cerrar_conexion()

    def autenticar(request: Request, _base: bool = Depends(base_lista)) -> dict:
        try:
            tipo, _, token = request.headers.get("authorization", "").partition(" ")
            if tipo.lower() != "bearer" or not token.strip():
                raise ErrorApi(401, "sesion_invalida", TEXTO_SESION)
            sesion = acceso_celular.validar_token(token.strip())
            if not sesion:
                raise ErrorApi(401, "sesion_invalida", TEXTO_SESION)
            request.scope["otter_sesion"] = sesion["sid"]
            return sesion
        finally:
            db.cerrar_conexion()

    # Lo del depósito tiene su propio chequeo de base: lo de Leo no exige sus
    # tablas (panel_celular.columnas_ok las saltea). Se cachea solo el "sí",
    # como columnas_ok: apenas el servicio de stock las crea, anda.
    cache_tablas_deposito = {"ruta": None, "hasta": 0.0}

    def base_deposito_lista(_base: bool = Depends(base_lista)) -> bool:
        try:
            ruta = panel_celular.ruta_base_datos()
            if cache_tablas_deposito["ruta"] == ruta and time.monotonic() < cache_tablas_deposito["hasta"]:
                return True
            try:
                listas = depositos.tablas_listas(ruta)
            except (FileNotFoundError, sqlite3.DatabaseError):
                raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)
            if not listas:
                raise ErrorApi(503, "base_desactualizada", TEXTO_DEPOSITO_BASE_VIEJA)
            cache_tablas_deposito["ruta"], cache_tablas_deposito["hasta"] = ruta, time.monotonic() + 600
            return True
        finally:
            db.cerrar_conexion()

    def autenticar_deposito(request: Request, _base: bool = Depends(base_deposito_lista)) -> dict:
        """La sesión del empleado del depósito. Es la ÚNICA que entra a
        /api/deposito/... y no entra a nada más: autenticar() (la de Leo)
        rechaza su token, y esta rechaza el de Leo."""
        try:
            tipo, _, token = request.headers.get("authorization", "").partition(" ")
            if tipo.lower() != "bearer" or not token.strip():
                raise ErrorApi(401, "sesion_invalida", TEXTO_SESION)
            sesion = acceso_celular.validar_token_deposito(token.strip())
            if not sesion:
                raise ErrorApi(401, "sesion_invalida", TEXTO_SESION)
            request.scope["otter_sesion"] = sesion["sid"]
            return sesion
        finally:
            db.cerrar_conexion()

    def _quien(sesion: dict) -> str:
        return acceso_celular.autor(sesion["usuario"])

    def _cambio(request, sesion, accion, codigo, antes, despues, resultado="ok"):
        try:
            log_cambios.info(json.dumps({
                "fecha": datetime.now().isoformat(timespec="milliseconds"), "ip": _ip_cliente(request.scope),
                "sesion": sesion["sid"], "usuario": sesion["usuario"], "accion": accion, "codigo": codigo,
                "antes": antes, "despues": despues, "resultado": resultado}, ensure_ascii=False, default=str))
        except Exception:
            log.exception("No se pudo anotar el cambio %s", accion)

    # ------------------------------------------------------------------ #
    # Modelos de entrada
    # ------------------------------------------------------------------ #

    Monto = Annotated[float, Field(ge=-1e9, le=1e9, allow_inf_nan=False)]
    MontoPositivo = Annotated[float, Field(gt=0, le=1e9, allow_inf_nan=False)]
    MontoNoNegativo = Annotated[float, Field(ge=0, le=1e9, allow_inf_nan=False)]
    # Estrictos: solo números. A un "1.500" en texto pydantic lo leería 1,5. Van
    # así en todo lo que escribe precios desde el contrato 4.
    MontoEstricto = Annotated[float, Field(ge=-1e9, le=1e9, allow_inf_nan=False, strict=True)]
    PorcentajeDeAjuste = Annotated[float, Field(ge=-90, le=500, allow_inf_nan=False, strict=True)]
    Codigo = Annotated[str, Field(min_length=1, max_length=64)]
    Cantidad = Annotated[int, Field(ge=1, le=100000)]
    Umbral = Annotated[int, Field(ge=0, le=100000)]
    TextoNumero = Union[Monto, Annotated[str, Field(max_length=32)], None]

    class LoginIn(BaseModel):
        pin: str = Field(min_length=1, max_length=32)

    class MovimientoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        cantidad: Cantidad
        operacion: Literal["sumar", "restar"]
        motivo: Optional[Annotated[str, Field(max_length=200)]] = None

    class LectorIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        operacion: Literal["sumar", "restar"]

    class RecalcularIn(BaseModel):
        cambio: Literal["costo_sin_iva", "precio_costo", "margen", "precio_final"]
        costo_sin_iva: TextoNumero = None
        precio_costo: TextoNumero = None
        margen: TextoNumero = None
        precio_final: TextoNumero = None
        # El IVA con el que se pasa de un costo al otro: el que se eligió en el
        # alta, o el del producto que se está editando (`codigo`). Sin ninguno
        # de los dos, el general (21 %), como siempre.
        iva: Optional[Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]] = None
        codigo: Optional[Codigo] = None

    class EsperadoIn(BaseModel):
        costo_sin_iva: Monto
        precio_compra: Monto
        margen_ganancia: Monto
        precio_venta: Monto

    class GuardarPreciosIn(BaseModel):
        costo_sin_iva: Optional[MontoNoNegativo] = None
        precio_costo: Optional[MontoNoNegativo] = None
        margen: Optional[Annotated[float, Field(gt=-100, le=10000, allow_inf_nan=False)]] = None
        precio_final: MontoPositivo
        esperado: EsperadoIn

    class AjusteIn(BaseModel):
        codigos: List[Codigo] = Field(min_length=1, max_length=5000)
        porcentaje: Optional[Annotated[float, Field(ge=-90, le=500, allow_inf_nan=False)]] = None
        monto_fijo: Optional[Monto] = None
        redondear: bool = True

    class AplicarAjusteIn(AjusteIn):
        esperados: Dict[str, Monto]

    class AjusteCostosIn(BaseModel):
        # Como en el Panel, hay que decir QUÉ se mueve: "costo" (subió el
        # proveedor: suben el costo y la venta, la ganancia queda igual) o
        # "ganancia" (el costo queda igual: sube la venta). No hay valor por
        # defecto a propósito: adivinarlo deja la mitad de los números mal.
        codigos: List[Codigo] = Field(min_length=1, max_length=5000)
        sobre: Literal["costo", "ganancia"]
        porcentaje: Optional[PorcentajeDeAjuste] = None
        monto_fijo: Optional[MontoEstricto] = None
        redondear: bool = True

    class ProductoVistoIn(BaseModel):
        # Lo que Leo estaba viendo de cada uno. Van los dos: con "costo" la
        # venta puede quedar igual por el redondeo mientras el costo sí sube, y
        # mirando solo la venta, repetir tras un corte lo subía dos veces.
        codigo: Codigo
        precio: MontoEstricto
        costo: MontoEstricto

    class AplicarAjusteCostosIn(BaseModel):
        productos: List[ProductoVistoIn] = Field(min_length=1, max_length=5000)
        sobre: Literal["costo", "ganancia"]
        porcentaje: Optional[PorcentajeDeAjuste] = None
        monto_fijo: Optional[MontoEstricto] = None
        redondear: bool = True

    class GananciaIn(BaseModel):
        codigos: List[Codigo] = Field(min_length=1, max_length=5000)
        margen: Annotated[float, Field(gt=-100, le=1000, allow_inf_nan=False, strict=True)]
        redondear: bool = True

    class TelegramIn(BaseModel):
        # Solo se puede prender y apagar el bot desde el celular: el token y
        # el chat no se tipean en un celular (regla 4), y una sesión robada
        # no puede desviar las alertas a otro chat.
        model_config = ConfigDict(extra="forbid")
        habilitado: bool

    class UmbralesIn(BaseModel):
        stock_minimo: Umbral
        stock_maximo: Umbral

    class ItemFacturaIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        cantidad: Cantidad
        precio_compra: Optional[MontoPositivo] = None

    class AplicarFacturaIn(BaseModel):
        factura_nombre: str = Field(min_length=1, max_length=200)
        items: List[ItemFacturaIn] = Field(min_length=1, max_length=500)
        forzar: bool = False

    CodigoNuevo = Annotated[str, Field(min_length=1, max_length=64, pattern=PATRON_SIN_ESPACIOS)]
    TextoOpcional = Optional[Annotated[str, Field(max_length=80)]]
    ListaCodigos = Annotated[List[Codigo], Field(min_length=1, max_length=filters.MAXIMO_CODIGOS)]

    class ProductoNuevoIn(BaseModel):
        # Lo mismo que el alta del Panel (Código, Nombre, Precio, Stock inicial,
        # Proveedor, Marca, Categoría y, desde el contrato 4, los costos y la
        # ganancia, que son opcionales).
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: CodigoNuevo
        nombre: Annotated[str, Field(min_length=1, max_length=120)]
        # Números de verdad (strict): un "1.500" mandado como texto se leería
        # 1,5 y el producto quedaría a $ 1,50 en la Caja.
        precio_venta: Annotated[float, Field(ge=0, le=1e9, allow_inf_nan=False, strict=True)]
        stock_inicial: Annotated[int, Field(ge=0, le=100000, strict=True)] = 0
        marca: TextoOpcional = None
        proveedor: TextoOpcional = None
        categoria: TextoOpcional = None
        costo_sin_iva: Optional[Annotated[float, Field(ge=0, le=1e9, allow_inf_nan=False, strict=True)]] = None
        precio_costo: Optional[Annotated[float, Field(ge=0, le=1e9, allow_inf_nan=False, strict=True)]] = None
        margen: Optional[Annotated[float, Field(gt=-100, le=10000, allow_inf_nan=False, strict=True)]] = None

    class FichaVistaIn(BaseModel):
        # Lo que había guardado, tal como lo mostró la app. Sin límite corto: un
        # nombre viejo larguísimo tiene que poder corregirse.
        nombre: Annotated[str, Field(max_length=1000)]
        categoria: Optional[Annotated[str, Field(max_length=1000)]]
        subrubro: Optional[Annotated[str, Field(max_length=1000)]]

    class FichaIn(BaseModel):
        # Los tres son obligatorios (el rubro y el subrubro pueden venir en
        # null): acá vacío es "dejalo vacío", y un campo que la app se olvidó de
        # mandar no puede borrar un rubro.
        model_config = ConfigDict(str_strip_whitespace=True)
        nombre: Annotated[str, Field(min_length=1, max_length=120)]
        categoria: TextoOpcional
        subrubro: TextoOpcional
        esperado: FichaVistaIn

    class OfertaIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        tipo_descuento: Literal[ofertas.TIPOS_DESCUENTO]
        valor: Annotated[float, Field(gt=0, le=1e9, allow_inf_nan=False, strict=True)]
        dias: Annotated[int, Field(ge=1, le=365, strict=True)]

    class OfertaNuevaIn(OfertaIn):
        descripcion: Annotated[str, Field(max_length=80)] = ""
        precio_normal: MontoEstricto        # el precio de venta de la vista previa

    class FiltroNuevoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        nombre: Annotated[str, Field(min_length=1, max_length=filters.LARGO_MAXIMO_NOMBRE)]
        codigos: ListaCodigos

    class FiltroCambioIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigos: ListaCodigos
        huella: Annotated[str, Field(min_length=64, max_length=64)]

    # Depósito. El número de operación lo genera el celular para cada cosa que
    # manda: si reintenta tras un corte, la PC lo reconoce y no aplica dos veces.
    Operacion = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")]
    NombreDeposito = Annotated[str, Field(min_length=1, max_length=depositos.LARGO_MAXIMO_NOMBRE)]
    # strict: un "12" mandado como texto, o 12.5, no pueden volverse unidades.
    CantidadDeposito = Annotated[int, Field(ge=0, le=depositos.MAXIMO_EN_DEPOSITO, strict=True)]

    class DepositoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        nombre: NombreDeposito
        operacion: Operacion

    class MovimientoDepositoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        accion: Literal["sumar", "restar", "corregir"]
        cantidad: CantidadDeposito
        esperado: Optional[CantidadDeposito] = None
        motivo: Optional[Annotated[str, Field(max_length=200)]] = None
        operacion: Operacion

    class TraspasoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        cantidad: Annotated[int, Field(ge=1, le=depositos.MAXIMA_CANTIDAD, strict=True)]
        destino: Union[Literal["local"], Annotated[int, Field(ge=1, strict=True)]]
        operacion: Operacion

    class QuitarDelDepositoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        operacion: Operacion

    class AltaEnDepositoIn(BaseModel):
        # El alta de Leo (ProductoNuevoIn) con dos diferencias: el precio es
        # obligatorio y MAYOR a 0 (el empleado no cambia precios después, y un
        # producto a $ 0 se cobraría a $ 0 en la Caja), y la cantidad va al
        # depósito, no al local.
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: CodigoNuevo
        nombre: Annotated[str, Field(min_length=1, max_length=120)]
        precio_venta: Annotated[float, Field(gt=0, le=1e9, allow_inf_nan=False, strict=True)]
        cantidad: Annotated[int, Field(ge=0, le=depositos.MAXIMA_CANTIDAD, strict=True)] = 0
        marca: TextoOpcional = None
        proveedor: TextoOpcional = None
        categoria: TextoOpcional = None
        operacion: Operacion

    # Vencimientos (opcionales): la fecha va como año-mes-día; pos_core
    # revisa que exista en el calendario y que no sea un error de tipeo.
    class VencimientoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        codigo: Codigo
        fecha: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
        cantidad: Optional[Annotated[int, Field(ge=1, le=vencimientos.MAXIMA_CANTIDAD, strict=True)]] = None
        deposito_id: Optional[Annotated[int, Field(ge=1, strict=True)]] = None
        nota: Optional[Annotated[str, Field(max_length=vencimientos.LARGO_MAXIMO_NOTA)]] = None
        operacion: Operacion

    class ResolverVencimientoIn(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        motivo: Optional[Annotated[str, Field(max_length=vencimientos.LARGO_MAXIMO_RESOLUCION)]] = None

    class DiasAvisoIn(BaseModel):
        dias_aviso: Annotated[int, Field(ge=vencimientos.MINIMO_DIAS_AVISO, le=vencimientos.MAXIMO_DIAS_AVISO,
                                         strict=True)]

    # La voz. El contexto lo arma la PC y el celular lo devuelve como vino: acá
    # solo se le pone un límite, y pos_core revisa lo que trae adentro.
    def _contexto_corto(contexto):
        if contexto is not None and len(json.dumps(contexto, ensure_ascii=False)) > LIMITE_CONTEXTO_VOZ:
            raise ValueError("demasiado largo")
        return contexto

    ContextoDeVoz = Annotated[Optional[Dict[str, Any]], AfterValidator(_contexto_corto)]
    LoQueDijo = Annotated[str, Field(min_length=1, max_length=2000)]

    class ConsultaDeVozIn(BaseModel):
        # alternativas: las otras lecturas que dio el celular de lo mismo.
        model_config = ConfigDict(str_strip_whitespace=True)
        texto: LoQueDijo
        alternativas: Annotated[List[LoQueDijo], Field(max_length=10)] = []
        contexto: ContextoDeVoz = None

    class ElegirEnVozIn(BaseModel):
        # Tocó un botón de los que ofreció la pregunta: uno de los dos.
        codigo: Optional[Codigo] = None
        filtro: Optional[Annotated[str, Field(min_length=1, max_length=200)]] = None
        contexto: ContextoDeVoz = None

    class NoEraEseIn(BaseModel):
        apodo_id: Optional[Annotated[int, Field(ge=1, strict=True)]] = None
        contexto: ContextoDeVoz = None

    # ------------------------------------------------------------------ #
    # Endpoints
    # ------------------------------------------------------------------ #

    bloqueo = BloqueoIntentos()
    app.state.bloqueo = bloqueo
    lock_login = threading.Lock()
    semaforo_analisis = threading.Semaphore(1)
    lock_factura = threading.Lock()
    lock_probar = threading.Lock()
    ultimo_probar = [float("-inf")]

    @app.get("/api/salud")
    async def ver_salud():
        # async y sin tocar la base ni el pool de hilos: el autochequeo mide
        # solo el bucle de eventos y la pila HTTP. Con los 8 hilos ocupados
        # contesta igual al instante (una salud "def" tardaba 5,5 s).
        return salud(estado)

    @app.post("/api/auth/login")
    @con_base
    def login(datos: LoginIn, request: Request, _base: bool = Depends(base_lista)):
        ip = _ip_cliente(request.scope)
        with lock_login:
            # El bloqueo se mira ANTES de calcular el PBKDF2: así no sirve
            # para tirar la CPU de la PC de la caja.
            restante = bloqueo.segundos_restantes(ip)
            if restante:
                raise ErrorApi(429, "demasiados_intentos",
                               f"Demasiados intentos. Probá de nuevo en {math.ceil(restante / 60)} min.",
                               reintentar_en_s=restante)
            estado_pin = acceso_celular.estado_pin()
            if estado_pin == "secreto_ilegible":
                raise ErrorApi(503, "secreto_ilegible", TEXTO_SECRETO)
            if estado_pin == "base_no_disponible":
                raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)
            if estado_pin != "definido":
                raise ErrorApi(503, "pin_no_definido", TEXTOS_PIN.get(estado_pin, TEXTOS_PIN["no_definido"]))
            usuario = acceso_celular.verificar_pin(datos.pin)
            if usuario is None:
                r = bloqueo.registrar_fallo(ip)
                log.warning("LOGIN FALLIDO ip=%s (%d/%d)", ip, r["fallos"], MAX_INTENTOS_PIN)
                if r["bloqueo_ip"]:
                    log.warning("BLOQUEO ip=%s 5 min", ip)
                if r["bloqueo_global"]:
                    log.warning("BLOQUEO GLOBAL: todos los logins frenados 5 min")
                raise ErrorApi(401, "pin_incorrecto", "PIN incorrecto.")
            bloqueo.registrar_exito(ip)
            emitido = acceso_celular.emitir_token(usuario)
        request.scope["otter_sesion"] = emitido["sid"]
        log.info("LOGIN OK ip=%s sesion=%s", ip, emitido["sid"])
        return {"token": emitido["token"], "usuario": usuario, "expira": emitido["expira"]}

    @app.get("/api/auth/yo")
    def yo(sesion: dict = Depends(autenticar)):
        return {"usuario": sesion["usuario"]}

    @app.get("/api/dashboard")
    @con_base
    def dashboard(periodo_top: str = Query("historico", max_length=20), sesion: dict = Depends(autenticar)):
        with _como_dato_invalido():
            return panel_celular.resumen_dashboard(periodo_top)

    @app.get("/api/productos")
    @con_base
    def productos(q: str = Query("", max_length=200), campo: Optional[str] = Query(None, max_length=20),
                  valor: str = Query("", max_length=200), limite: int = Query(200, ge=1, le=2000),
                  sesion: dict = Depends(autenticar)):
        with _como_dato_invalido():
            return panel_celular.buscar_productos(q, campo=campo or None, valor=valor, limite=limite)

    @app.get("/api/productos/{codigo:path}")
    @con_base
    def producto(codigo: str, sesion: dict = Depends(autenticar)):
        codigo = codigo.strip()
        p = panel_celular.obtener_producto(codigo)
        if p is None:
            raise _no_existe(codigo)
        return dict(p, movimientos=panel_celular.movimientos(codigo, 15))

    @app.post("/api/productos")
    @con_base
    def alta_producto(datos: ProductoNuevoIn, request: Request, sesion: dict = Depends(autenticar)):
        nuevo = {"nombre": datos.nombre, "precio_venta": datos.precio_venta, "stock_inicial": datos.stock_inicial,
                 "marca": datos.marca or None, "proveedor": datos.proveedor or None,
                 "categoria": datos.categoria or None, "costo_sin_iva": datos.costo_sin_iva,
                 "precio_costo": datos.precio_costo, "margen": datos.margen}
        try:
            # La misma función que el Panel: el stock inicial queda como una
            # ENTRADA_MANUAL firmada "dueño (celular)", con su uuid_unico.
            products.crear_producto(codigo=datos.codigo, usuario=acceso_celular.autor(sesion["usuario"]),
                                    origen=ORIGEN, **nuevo)
        except products.ProductoExistenteError as e:
            # Repetir el alta tras un "incierto" con datos móviles cae acá: con
            # el producto en la respuesta, la app ve que es el que mandó.
            existente = panel_celular.obtener_producto(datos.codigo)
            _cambio(request, sesion, "producto_alta", datos.codigo, None, nuevo, "ya_existia")
            if existente is None:
                raise ErrorApi(409, "producto_existe",
                               f"Ya hay un producto con el código {datos.codigo}, pero está dado de baja: revisalo "
                               f"en el Panel de la PC.", producto=None) from e
            raise ErrorApi(409, "producto_existe",
                           f"Ya hay un producto con el código {datos.codigo}: «{existente['nombre']}».",
                           producto=existente) from e
        except ValueError as e:
            raise ErrorApi(400, "dato_invalido", str(e)) from e
        _cambio(request, sesion, "producto_alta", datos.codigo, None, nuevo)
        p = panel_celular.obtener_producto(datos.codigo)
        if p is None:      # lo dieron de baja en el Panel en ese mismo instante
            raise _no_existe(datos.codigo)
        return dict(p, movimientos=panel_celular.movimientos(datos.codigo, 15))

    @app.put("/api/ficha/{codigo:path}")
    @con_base
    def guardar_ficha(codigo: str, datos: FichaIn, request: Request, sesion: dict = Depends(autenticar)):
        # El nombre, el rubro y el subrubro. Va aparte de la hoja de precios
        # para que corregir un nombre nunca vuelva a escribir un precio (y se
        # pueda también en un producto que está en $ 0).
        codigo = codigo.strip()
        antes = panel_celular.obtener_producto(codigo)
        if antes is None:
            raise _no_existe(codigo)
        with _como_dato_invalido():
            products.editar_ficha(codigo=codigo, nombre=datos.nombre, categoria=datos.categoria,
                                  subrubro=datos.subrubro, esperado=datos.esperado.model_dump())
        despues = panel_celular.obtener_producto(codigo)
        if despues is None:
            raise _no_existe(codigo)
        _cambio(request, sesion, "ficha_guardar", codigo, {c: antes[c] for c in products.CAMPOS_FICHA},
                {c: despues[c] for c in products.CAMPOS_FICHA})
        return despues

    @app.get("/api/catalogo/valores")
    @con_base
    def catalogo_valores(campo: str = Query(..., max_length=20), q: str = Query("", max_length=80),
                         limite: int = Query(20, ge=1, le=100), sesion: dict = Depends(autenticar)):
        with _como_dato_invalido():
            return panel_celular.valores_catalogo(campo, q, limite)

    @app.get("/api/movimientos")
    @con_base
    def ver_movimientos(limite: int = Query(30, ge=1, le=500), codigo: Optional[str] = Query(None, max_length=64),
                        sesion: dict = Depends(autenticar)):
        return panel_celular.movimientos((codigo or "").strip() or None, limite)

    def _resultado_stock(codigo: str, stock_nuevo: int) -> dict:
        p = panel_celular.obtener_producto(codigo) or {}
        return {"codigo": codigo, "nombre": p.get("nombre", ""), "stock_nuevo": stock_nuevo,
                "stock_minimo": p.get("stock_minimo", 0), "stock_maximo": p.get("stock_maximo", 0),
                # Lo que el StockService todavía va a descontar de este producto:
                # con el catálogo en 0, cargar 12 puede quedar en 6 a los 5 s.
                "ventas_pendientes": panel_celular.ventas_pendientes_de_descontar(codigo)}

    @app.post("/api/stock/movimiento")
    @con_base
    def stock_movimiento(datos: MovimientoIn, request: Request, sesion: dict = Depends(autenticar)):
        quien = acceso_celular.autor(sesion["usuario"])
        motivo = (datos.motivo or "").strip()
        if datos.operacion == "sumar":
            nuevo = stock_service.sumar_stock_manual(datos.codigo, datos.cantidad, usuario=quien,
                                                     motivo=motivo or "Alta manual", origen=ORIGEN)
            antes = nuevo - datos.cantidad
        else:
            nuevo = stock_service.restar_stock_manual(datos.codigo, datos.cantidad, usuario=quien,
                                                      motivo=motivo or "Baja manual", origen=ORIGEN)
            antes = nuevo + datos.cantidad
        _cambio(request, sesion, "stock_movimiento", datos.codigo, antes, nuevo)
        return _resultado_stock(datos.codigo, nuevo)

    @app.post("/api/stock/lector")
    @con_base
    def stock_lector(datos: LectorIn, request: Request, sesion: dict = Depends(autenticar)):
        quien = acceso_celular.autor(sesion["usuario"])
        if datos.operacion == "sumar":
            nuevo = stock_service.sumar_stock_manual(datos.codigo, 1, usuario=quien,
                                                     motivo="Lector de código de barras", origen=ORIGEN)
            antes = nuevo - 1
        else:
            nuevo = stock_service.restar_stock_por_lector(datos.codigo, usuario=quien, origen=ORIGEN)
            antes = nuevo + 1
        _cambio(request, sesion, "stock_lector", datos.codigo, antes, nuevo)
        return _resultado_stock(datos.codigo, nuevo)

    @app.get("/api/precios/{codigo:path}")
    @con_base
    def ver_precios(codigo: str, sesion: dict = Depends(autenticar)):
        p = panel_celular.precios_para_pantalla(codigo.strip())
        if p is None:
            raise _no_existe(codigo.strip())
        return p

    @app.post("/api/precios/recalcular")
    @con_base
    def recalcular(datos: RecalcularIn, sesion: dict = Depends(autenticar)):
        # El cálculo lo hace siempre el servidor, con la misma función que el
        # Panel ("1.500" se lee a la argentina). No escribe nada.
        iva = datos.iva
        if iva is None and datos.codigo:
            # Un producto cargado con 10,5 % no puede pasar a 21 % porque Leo le
            # cambió el costo desde el celular.
            iva = panel_celular.iva_del_producto(datos.codigo)
        r = precios.recalcular(costo_sin_iva=datos.costo_sin_iva, precio_costo=datos.precio_costo,
                               margen=datos.margen, precio_final=datos.precio_final, cambio=datos.cambio,
                               iva=precios.IVA_POR_DEFECTO if iva is None else iva)
        return {clave: _finito_o_none(r.get(clave)) for clave in ("costo_sin_iva", "precio_costo", "margen",
                                                                   "precio_final")}

    @app.put("/api/precios/{codigo:path}")
    @con_base
    def guardar_precios(codigo: str, datos: GuardarPreciosIn, request: Request,
                        sesion: dict = Depends(autenticar)):
        antes = panel_celular.precios_para_pantalla(codigo.strip())
        if antes is None:
            raise _no_existe(codigo.strip())
        with _como_dato_invalido():
            # Se guardan EXACTAMENTE los valores que vio el dueño (null = no
            # tocar, como el Panel), y solo si los 4 guardados siguen siendo
            # los que vio: una factura aplicada mientras tanto da 409.
            precios.actualizar_precios(
                codigo=antes["codigo"], costo_sin_iva=datos.costo_sin_iva, precio_costo=datos.precio_costo,
                margen=datos.margen, precio_final=datos.precio_final,
                usuario=acceso_celular.autor(sesion["usuario"]), origen=ORIGEN,
                esperado=datos.esperado.model_dump())
        despues = panel_celular.precios_para_pantalla(antes["codigo"])
        _cambio(request, sesion, "precio_guardar", antes["codigo"], antes["crudos"], despues["crudos"])
        return {"antes": antes, "despues": despues}

    def _uno_solo(datos) -> None:
        if (datos.porcentaje is None) == (datos.monto_fijo is None):
            raise ErrorApi(422, "dato_invalido",
                           "Dato inválido en «porcentaje»: poné el porcentaje o el monto fijo (uno solo)",
                           campo="porcentaje")

    @app.post("/api/precios/previsualizar")
    @con_base
    def previsualizar(datos: AjusteIn, sesion: dict = Depends(autenticar)):
        _uno_solo(datos)
        with _como_dato_invalido():
            return panel_celular.previsualizar_ajuste(_sin_repetir(datos.codigos), porcentaje=datos.porcentaje,
                                                      monto_fijo=datos.monto_fijo, redondear=datos.redondear)

    @app.post("/api/precios/aplicar")
    @con_base
    def aplicar_precios(datos: AplicarAjusteIn, request: Request, sesion: dict = Depends(autenticar)):
        _uno_solo(datos)
        codigos = _sin_repetir(datos.codigos)
        if set(datos.esperados) != set(codigos):
            raise ErrorApi(422, "dato_invalido", "Dato inválido en «esperados»: tienen que ser los mismos códigos "
                                                 "de la vista previa", campo="esperados")
        with _como_dato_invalido():
            vista = panel_celular.previsualizar_ajuste(codigos, porcentaje=datos.porcentaje,
                                                       monto_fijo=datos.monto_fijo, redondear=datos.redondear)
        en_cero = sum(1 for v in vista if v.get("ok") and v["queda_en_cero"])
        if en_cero:
            raise ErrorApi(400, "queda_en_cero", f"{en_cero} producto(s) quedarían en $ 0. Sacalos de la lista "
                                                 f"o cambiá el ajuste.")
        with _como_dato_invalido():
            resultado = bulk_edit.aplicar_ajuste_masivo(
                codigos, porcentaje=datos.porcentaje, monto_fijo=datos.monto_fijo, redondear=datos.redondear,
                usuario=acceso_celular.autor(sesion["usuario"]), origen=ORIGEN, esperados=datos.esperados)
        aplicados = sum(1 for r in resultado if r.get("ok"))
        _cambio(request, sesion, "precios_ajuste", None,
                {"porcentaje": datos.porcentaje, "monto_fijo": datos.monto_fijo, "redondear": datos.redondear,
                 "codigos": len(codigos)}, {"ok": aplicados, "error": len(resultado) - aplicados})
        return resultado

    # ------------------------------------------------------------------ #
    # Ajuste sobre el costo o la ganancia, y la misma ganancia para todos: lo
    # que Leo tiene en la pestaña Filtros de la laptop (pos_core/bulk_edit.py).
    # La vista previa y lo aplicado salen de la misma cuenta y contestan la
    # misma forma. /api/precios/previsualizar y /aplicar (la venta a secas)
    # siguen para las apps que todavía no se actualizaron.
    # ------------------------------------------------------------------ #

    def _anotar_ajuste(request, sesion, accion, pedido: dict, resultado: list) -> None:
        bien = [r for r in resultado if r.get("ok")]
        _cambio(request, sesion, accion, None, dict(pedido, codigos=len(resultado)),
                {"ok": len(bien), "sin_cambio": sum(1 for r in bien if r["sin_cambio"]),
                 "error": len(resultado) - len(bien)})

    @app.post("/api/ajustes/previsualizar")
    @con_base
    def previsualizar_ajuste(datos: AjusteCostosIn, sesion: dict = Depends(autenticar)):
        _uno_solo(datos)
        with _como_dato_invalido():
            return panel_celular.filas_de_ajuste(bulk_edit.previsualizar_ajuste(
                _sin_repetir(datos.codigos), porcentaje=datos.porcentaje, monto_fijo=datos.monto_fijo,
                redondear=datos.redondear, sobre=datos.sobre))

    @app.post("/api/ajustes/aplicar")
    @con_base
    def aplicar_ajuste(datos: AplicarAjusteCostosIn, request: Request, sesion: dict = Depends(autenticar)):
        _uno_solo(datos)
        vistos = {p.codigo: p for p in datos.productos}
        with _como_dato_invalido():
            resultado = bulk_edit.aplicar_ajuste_masivo(
                list(vistos), porcentaje=datos.porcentaje, monto_fijo=datos.monto_fijo, redondear=datos.redondear,
                sobre=datos.sobre, usuario=_quien(sesion), origen=ORIGEN,
                esperados={codigo: p.precio for codigo, p in vistos.items()},
                costos_esperados={codigo: p.costo for codigo, p in vistos.items()})
        _anotar_ajuste(request, sesion, "ajuste_aplicar",
                       {"sobre": datos.sobre, "porcentaje": datos.porcentaje, "monto_fijo": datos.monto_fijo,
                        "redondear": datos.redondear}, resultado)
        return panel_celular.filas_de_ajuste(resultado)

    @app.post("/api/ganancia/previsualizar")
    @con_base
    def previsualizar_ganancia(datos: GananciaIn, sesion: dict = Depends(autenticar)):
        with _como_dato_invalido():
            return panel_celular.filas_de_ajuste(bulk_edit.previsualizar_ganancia(
                _sin_repetir(datos.codigos), margen=datos.margen, redondear=datos.redondear))

    @app.post("/api/ganancia/aplicar")
    @con_base
    def aplicar_ganancia(datos: GananciaIn, request: Request, sesion: dict = Depends(autenticar)):
        # Sin "lo que estaba viendo": repetirlo deja los mismos números (no es
        # "sumale 10 %", es "que todos ganen 40 %").
        with _como_dato_invalido():
            resultado = bulk_edit.fijar_ganancia(_sin_repetir(datos.codigos), margen=datos.margen,
                                                 redondear=datos.redondear, usuario=_quien(sesion), origen=ORIGEN)
        _anotar_ajuste(request, sesion, "ganancia_aplicar", {"margen": datos.margen, "redondear": datos.redondear},
                       resultado)
        return panel_celular.filas_de_ajuste(resultado)

    # ------------------------------------------------------------------ #
    # Ofertas: las mismas del Panel (tabla Ofertas). El precio normal nunca se
    # toca: la Caja calcula el descuento mientras la oferta está en fecha.
    # ------------------------------------------------------------------ #

    @app.get("/api/ofertas")
    @con_base
    def ver_ofertas(filtro: Literal[panel_celular.FILTROS_OFERTAS] = Query("activas"),
                    limite: int = Query(200, ge=1, le=1000), sesion: dict = Depends(autenticar)):
        return panel_celular.ofertas_para_pantalla(filtro, limite)

    @app.post("/api/ofertas/previsualizar")
    @con_base
    def previsualizar_oferta(datos: OfertaIn, sesion: dict = Depends(autenticar)):
        if panel_celular.obtener_producto(datos.codigo) is None:
            raise _no_existe(datos.codigo)
        with _como_dato_invalido():
            return panel_celular.previsualizar_oferta(datos.codigo, tipo_descuento=datos.tipo_descuento,
                                                      valor=datos.valor, dias=datos.dias)

    def _oferta_o_404(oferta_id: int) -> dict:
        o = panel_celular.oferta_para_pantalla(oferta_id)
        if o is None:
            raise ErrorApi(404, "oferta_no_existe", "Esa oferta no existe: volvé a la lista.")
        return o

    @app.post("/api/ofertas")
    @con_base
    def crear_oferta(datos: OfertaNuevaIn, request: Request, sesion: dict = Depends(autenticar)):
        if panel_celular.obtener_producto(datos.codigo) is None:
            raise _no_existe(datos.codigo)
        with _como_dato_invalido():
            r = ofertas.crear_oferta_sin_repetir(
                codigo=datos.codigo, tipo_descuento=datos.tipo_descuento, valor=datos.valor, dias=datos.dias,
                descripcion=datos.descripcion, usuario=_quien(sesion), precio_esperado=datos.precio_normal)
        _cambio(request, sesion, "oferta_crear", datos.codigo, None,
                {"id": r["id"], "tipo": datos.tipo_descuento, "valor": datos.valor, "dias": datos.dias},
                "repetida" if r["repetida"] else "ok")
        return dict(_oferta_o_404(r["id"]), repetida=r["repetida"])

    @app.post("/api/ofertas/{oferta_id}/cancelar")
    @con_base
    def cancelar_oferta(oferta_id: int, request: Request, sesion: dict = Depends(autenticar)):
        # La respuesta trae lo que la Caja cobra AHORA: si abajo de esta había
        # otra oferta en fecha, vuelve esa y no el precio de lista.
        antes = _oferta_o_404(oferta_id)
        repetida = antes["estado"] == "CANCELADA"
        if not repetida:
            ofertas.cancelar_oferta(oferta_id)
        despues = _oferta_o_404(oferta_id)
        _cambio(request, sesion, "oferta_cancelar", antes["codigo"], antes["precio_que_cobra"],
                despues["precio_que_cobra"], "repetida" if repetida else "ok")
        return dict(despues, repetida=repetida)

    # ------------------------------------------------------------------ #
    # Filtros guardados: los mismos del Panel (tabla Filtros_Guardados)
    # ------------------------------------------------------------------ #

    @app.get("/api/filtros")
    @con_base
    def ver_filtros(sesion: dict = Depends(autenticar)):
        return panel_celular.listar_filtros()

    @app.get("/api/filtros/{nombre:path}")
    @con_base
    def ver_filtro(nombre: str, sesion: dict = Depends(autenticar)):
        f = panel_celular.ver_filtro(nombre)
        if f is None:
            raise _filtro_no_existe(nombre)
        return f

    def _guardado(nombre: str) -> dict:
        r = panel_celular.resumen_filtro(nombre)
        if r is None:      # lo borraron justo después de guardarlo
            raise _filtro_no_existe(nombre)
        return r

    @app.post("/api/filtros")
    @con_base
    def crear_filtro(datos: FiltroNuevoIn, request: Request, sesion: dict = Depends(autenticar)):
        # Crear NO pisa: el Panel guarda encima de uno con el mismo nombre, y
        # desde el celular eso se llevaría puesto un filtro armado en la PC.
        try:
            hecho = filters.crear_filtro_manual(datos.nombre, datos.codigos)
        except filters.FiltroExistenteError as e:
            raise ErrorApi(409, "filtro_existe", str(e)) from e
        except ValueError as e:
            raise ErrorApi(400, "dato_invalido", str(e)) from e
        _cambio(request, sesion, "filtro_crear", None, None, {"nombre": hecho["nombre"], "codigos": len(datos.codigos)})
        return _guardado(hecho["nombre"])

    @app.put("/api/filtros/{nombre:path}")
    @con_base
    def cambiar_filtro(nombre: str, datos: FiltroCambioIn, request: Request, sesion: dict = Depends(autenticar)):
        # Solo si sigue siendo el que se cargó (huella): si lo guardaron desde
        # el Panel mientras tanto, 409 y no se pisa nada.
        try:
            hecho = filters.reemplazar_filtro_manual(nombre, datos.codigos, datos.huella)
        except filters.FiltroNoExisteError as e:
            raise _filtro_no_existe(nombre) from e
        except filters.FiltroCambiadoError as e:
            raise ErrorApi(409, "filtro_cambio", str(e)) from e
        except ValueError as e:
            raise ErrorApi(400, "dato_invalido", str(e)) from e
        _cambio(request, sesion, "filtro_cambiar", None, {"nombre": nombre, "huella": datos.huella},
                {"codigos": len(datos.codigos), "huella": hecho["huella"]})
        return _guardado(hecho["nombre"])

    @app.delete("/api/filtros/{nombre:path}")
    @con_base
    def borrar_filtro(nombre: str, request: Request, huella: str = Query(..., min_length=64, max_length=64),
                      sesion: dict = Depends(autenticar)):
        try:
            filters.eliminar_filtro(nombre, huella_esperada=huella)
        except filters.FiltroNoExisteError as e:
            raise _filtro_no_existe(nombre) from e
        except filters.FiltroCambiadoError as e:
            raise ErrorApi(409, "filtro_cambio", str(e)) from e
        _cambio(request, sesion, "filtro_borrar", None, {"nombre": nombre, "huella": huella}, None)
        return {"nombre": nombre, "borrado": True}

    @app.get("/api/alertas")
    @con_base
    def alertas(limite: int = Query(1000, ge=1, le=5000), sesion: dict = Depends(autenticar)):
        return panel_celular.listar_alertas(limite)

    def _config_alertas() -> dict:
        return {"telegram": panel_celular.config_telegram_visible(), **panel_celular.resumen_umbrales()}

    @app.get("/api/config/alertas")
    @con_base
    def config_alertas(sesion: dict = Depends(autenticar)):
        return _config_alertas()

    @app.put("/api/config/telegram")
    @con_base
    def guardar_telegram(datos: TelegramIn, request: Request, sesion: dict = Depends(autenticar)):
        # Es el ÚNICO lugar donde la API escribe config.ini. Se lee estricto:
        # con el archivo ilegible no se toca nada (guardar encima pisaría el
        # config real con valores por defecto).
        previo = config.cargar_config(estricto=True)
        antes = previo.get("telegram", "habilitado", fallback="false").lower() == "true"
        config.actualizar_config_dict({"telegram": {"habilitado": "true" if datos.habilitado else "false"}})
        real = config.cargar_config(estricto=True).get("telegram", "habilitado", fallback="false").lower() == "true"
        _cambio(request, sesion, "telegram_habilitado", None, antes, real,
                "ok" if real == datos.habilitado else "config_cambio")
        if real != datos.habilitado:
            raise ErrorApi(409, "config_cambio", "Otro programa guardó la configuración al mismo tiempo. "
                                                 "Probá de nuevo.")
        return _config_alertas()

    @app.post("/api/config/telegram/probar")
    def probar_telegram(sesion: dict = Depends(autenticar)):
        with lock_probar:
            if time.monotonic() - ultimo_probar[0] < 30:
                raise ErrorApi(429, "ocupado", "Esperá unos segundos antes de probar de nuevo.")
            ultimo_probar[0] = time.monotonic()
        try:
            from pos_core import telegram_bot
            r = telegram_bot.probar_envio()
            ok, detalle = bool(r.get("ok")), str(r.get("detalle", ""))
        except Exception as e:
            # Solo el nombre del error: el mensaje puede traer la URL de
            # Telegram, que lleva el token del bot (regla 4).
            log.warning("Probar Telegram falló: %s", type(e).__name__)
            ok, detalle = False, "No se pudo probar el envío: quedó anotado en el log de la PC."
        return {"ok": ok, "enviado": ok, "detalle": detalle}

    @app.put("/api/config/umbrales")
    @con_base
    def guardar_umbrales(datos: UmbralesIn, request: Request, sesion: dict = Depends(autenticar)):
        antes = panel_celular.resumen_umbrales()["umbral_global"]
        with _como_dato_invalido():
            alerts.set_umbral_global(datos.stock_minimo, datos.stock_maximo)
        resumen = panel_celular.resumen_umbrales()
        _cambio(request, sesion, "umbral_global_guardar", None, antes, resumen["umbral_global"])
        return resumen

    @app.delete("/api/config/umbral-global")
    @con_base
    def quitar_umbral_global(request: Request, sesion: dict = Depends(autenticar)):
        # Borra SOLO el global: los umbrales por producto no se tocan. "Quitar
        # TODOS los propios" no está en el celular a propósito (es destructivo
        # y ya se confundieron los dos botones): queda en el Panel.
        antes = panel_celular.resumen_umbrales()["umbral_global"]
        borradas = alerts.quitar_umbral_global()
        resumen = panel_celular.resumen_umbrales()
        _cambio(request, sesion, "umbral_global_quitar", None, antes, resumen["umbral_global"])
        return {"borradas": borradas, **resumen}

    @app.get("/api/config/umbrales-propios")
    @con_base
    def ver_umbrales_propios(q: str = Query("", max_length=200), limite: int = Query(500, ge=1, le=5000),
                             sesion: dict = Depends(autenticar)):
        return panel_celular.umbrales_propios(q, limite)

    def _umbral_de(p: dict):
        return {"propio": p["umbral_propio"], "stock_minimo": p["stock_minimo"], "stock_maximo": p["stock_maximo"]}

    @app.put("/api/config/umbrales-propios/{codigo:path}")
    @con_base
    def guardar_umbral_propio(codigo: str, datos: UmbralesIn, request: Request, sesion: dict = Depends(autenticar)):
        # set_umbral_producto no mira si el producto existe: un código mal
        # escrito quedaría configurado para nadie, sin que nada lo diga.
        antes = panel_celular.obtener_producto(codigo)
        if antes is None:
            raise _no_existe(codigo.strip())
        with _como_dato_invalido():
            alerts.set_umbral_producto(antes["codigo"], datos.stock_minimo, datos.stock_maximo)
        despues = panel_celular.obtener_producto(antes["codigo"]) or antes
        _cambio(request, sesion, "umbral_propio_guardar", antes["codigo"], _umbral_de(antes), _umbral_de(despues))
        return despues

    @app.delete("/api/config/umbrales-propios/{codigo:path}")
    @con_base
    def quitar_umbral_propio(codigo: str, request: Request, sesion: dict = Depends(autenticar)):
        # De a uno: el producto vuelve a seguir al umbral global. "Quitar TODOS
        # los propios" queda en el Panel, como siempre.
        antes = panel_celular.obtener_producto(codigo)
        if antes is None:
            raise _no_existe(codigo.strip())
        alerts.quitar_umbral_producto(antes["codigo"])
        despues = panel_celular.obtener_producto(antes["codigo"]) or antes
        _cambio(request, sesion, "umbral_propio_quitar", antes["codigo"], _umbral_de(antes), _umbral_de(despues))
        return despues

    # ------------------------------------------------------------------ #
    # Lo que se quitó del carrito en la Caja antes de cobrar (la pestaña
    # Auditoría del Panel). Solo mirar.
    # ------------------------------------------------------------------ #

    @app.get("/api/lineas-eliminadas")
    @con_base
    def ver_lineas_eliminadas(limite: int = Query(200, ge=1, le=2000), sesion: dict = Depends(autenticar)):
        return panel_celular.lineas_eliminadas(limite)

    def _analizar_en_hilo(ruta: str, nombre: str) -> dict:
        try:
            return panel_celular.analizar_factura(ruta, nombre)
        finally:
            db.cerrar_conexion()

    @app.post(RUTA_ANALIZAR)
    async def analizar_factura(request: Request, sesion: dict = Depends(autenticar)):
        # Un análisis por vez: leer un PDF y emparejar por nombre es lo más
        # pesado que hace la API, y la caja corre en la misma PC.
        if not semaforo_analisis.acquire(blocking=False):
            raise ErrorApi(429, "ocupado", "Ya se está leyendo otra factura: probá en un minuto.")
        ruta = None
        try:
            # El formulario se lee recién acá: DESPUÉS de validar la sesión.
            formulario = await request.form(max_files=1, max_fields=10)
            try:
                archivo = formulario.get("archivo")
                if archivo is None or not hasattr(archivo, "read"):
                    raise ErrorApi(422, "dato_invalido", "Dato inválido en «archivo»: falta", campo="archivo")
                contenido = await archivo.read()
                nombre = os.path.basename((archivo.filename or "").replace("\\", "/")).strip()[:200] or "factura.pdf"
            finally:
                await formulario.close()
            # Los lectores de PDF aceptan basura antes del encabezado: se busca
            # en los primeros 1024 bytes, no solo al principio.
            if b"%PDF-" not in contenido[:1024]:
                raise ErrorApi(415, "no_es_pdf", "El archivo no es un PDF.")
            fd, ruta = tempfile.mkstemp(prefix="otter_celular_", suffix=".pdf")
            with os.fdopen(fd, "wb") as f:
                f.write(contenido)
            return await run_in_threadpool(_analizar_en_hilo, ruta, nombre)
        finally:
            semaforo_analisis.release()
            if ruta:
                try:
                    os.remove(ruta)
                except OSError:
                    pass

    @app.post("/api/facturas/aplicar")
    @con_base
    def aplicar_factura(datos: AplicarFacturaIn, request: Request, sesion: dict = Depends(autenticar)):
        # De a una: chequear "ya se cargó" y aplicar no se pueden cruzar con
        # otro pedido de la propia API.
        if not lock_factura.acquire(timeout=30):
            raise ErrorApi(429, "ocupado", "Ya se está cargando otra factura: probá en un minuto.")
        try:
            items = [{"codigo": it.codigo, "cantidad": it.cantidad, "precio_compra": it.precio_compra}
                     for it in datos.items]
            nombre = datos.factura_nombre.strip() or "factura.pdf"
            if not datos.forzar:
                # Aplicarla dos veces suma el stock dos veces, y tras un
                # "incierto" con datos móviles es lo primero que uno hace.
                repetida = panel_celular.factura_ya_aplicada(nombre, items)
                if repetida:
                    raise ErrorApi(409, "factura_ya_aplicada",
                                   f"Esta factura ya se cargó hace {repetida['hace_min']} min "
                                   f"({repetida['renglones_iguales']} renglones iguales). Si es otra factura "
                                   f"con el mismo nombre, tocá «Cargar igual».",
                                   hace_min=repetida["hace_min"], renglones_iguales=repetida["renglones_iguales"])
            resultado = stock_service.sumar_stock_por_factura_pdf(
                items, usuario=acceso_celular.autor(sesion["usuario"]), factura_nombre=nombre, origen=ORIGEN)
        finally:
            lock_factura.release()
        aplicados = sum(1 for r in resultado if r.get("ok"))
        _cambio(request, sesion, "factura_aplicar", None, {"nombre": nombre, "renglones": len(items),
                                                           "forzar": datos.forzar},
                {"ok": aplicados, "error": len(resultado) - aplicados})
        return resultado

    # ------------------------------------------------------------------ #
    # Depósitos para LEO: solo mirar (la app de Leo, con SU sesión). Los
    # maneja el empleado; Leo ve qué hay y lo último que pasó. Misma forma
    # que las rutas del empleado (la app de Leo usa los mismos modelos).
    # "movimientos" va antes que "{deposito_id}": si no, se leería como un id.
    # ------------------------------------------------------------------ #

    def _depositos_o_503():
        try:
            if not depositos.tablas_listas(panel_celular.ruta_base_datos()):
                raise ErrorApi(503, "base_desactualizada", TEXTO_DEPOSITO_BASE_VIEJA)
        except (FileNotFoundError, sqlite3.DatabaseError):
            raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)

    @app.get("/api/depositos")
    @con_base
    def depositos_para_leo(sesion: dict = Depends(autenticar)):
        _depositos_o_503()
        return depositos.listar_depositos()

    @app.get("/api/depositos/movimientos")
    @con_base
    def depositos_movimientos_para_leo(limite: int = Query(50, ge=1, le=500), sesion: dict = Depends(autenticar)):
        _depositos_o_503()
        return depositos.movimientos(limite=limite)

    @app.get("/api/depositos/{deposito_id}")
    @con_base
    def deposito_para_leo(deposito_id: int, sesion: dict = Depends(autenticar)):
        _depositos_o_503()
        d = depositos.obtener_deposito(deposito_id)
        if d is None:
            raise ErrorApi(404, "deposito_no_existe", "Ese depósito no existe: lo eliminaron desde el celular del depósito.")
        return dict(d, lista=depositos.productos_del_deposito(deposito_id))

    # ------------------------------------------------------------------ #
    # Depósito: la app "Otter Depósito" del empleado de Leo
    #
    # Todo bajo /api/deposito/ y con autenticar_deposito: el empleado no ve
    # ventas, costos, márgenes, Telegram ni facturas, y no cambia precios.
    # La lógica vive en pos_core/depositos.py.
    # ------------------------------------------------------------------ #

    @app.get("/api/deposito/estado")
    @con_base
    def deposito_estado():
        """Si la app del depósito puede entrar, sin sesión (como /api/salud):
        la app lo pregunta antes de pedir el PIN, para decir QUÉ falta."""
        ruta = panel_celular.ruta_base_datos()
        if not os.path.isfile(ruta):
            return {"disponible": False, "motivo": "base_no_disponible", "detalle": TEXTO_BASE_NO}
        try:
            listas = depositos.tablas_listas(ruta)
        except (FileNotFoundError, sqlite3.DatabaseError):
            return {"disponible": False, "motivo": "base_no_disponible", "detalle": TEXTO_BASE_NO}
        if not listas:
            return {"disponible": False, "motivo": "base_desactualizada", "detalle": TEXTO_DEPOSITO_BASE_VIEJA}
        estado_pin = acceso_celular.estado_pin_deposito()
        if estado_pin == "definido":
            return {"disponible": True, "motivo": None, "detalle": ""}
        if estado_pin == "secreto_ilegible":
            return {"disponible": False, "motivo": "secreto_ilegible", "detalle": TEXTO_SECRETO}
        if estado_pin == "base_no_disponible":
            return {"disponible": False, "motivo": "base_no_disponible", "detalle": TEXTO_BASE_NO}
        motivo = "acceso_quitado" if estado_pin == "quitado" else "pin_no_definido"
        return {"disponible": False, "motivo": motivo,
                "detalle": TEXTOS_PIN_DEPOSITO.get(estado_pin, TEXTOS_PIN_DEPOSITO["no_definido"])}

    @app.post("/api/deposito/auth/login")
    @con_base
    def deposito_login(datos: LoginIn, request: Request, _base: bool = Depends(base_deposito_lista)):
        ip = _ip_cliente(request.scope)
        with lock_login:
            # El mismo bloqueo que el login de Leo: probar PINs acá frena igual.
            restante = bloqueo.segundos_restantes(ip)
            if restante:
                raise ErrorApi(429, "demasiados_intentos",
                               f"Demasiados intentos. Probá de nuevo en {math.ceil(restante / 60)} min.",
                               reintentar_en_s=restante)
            estado_pin = acceso_celular.estado_pin_deposito()
            if estado_pin == "secreto_ilegible":
                raise ErrorApi(503, "secreto_ilegible", TEXTO_SECRETO)
            if estado_pin == "base_no_disponible":
                raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)
            if estado_pin == "quitado":
                raise ErrorApi(403, "acceso_quitado", TEXTOS_PIN_DEPOSITO["quitado"])
            if estado_pin != "definido":
                raise ErrorApi(503, "pin_no_definido",
                               TEXTOS_PIN_DEPOSITO.get(estado_pin, TEXTOS_PIN_DEPOSITO["no_definido"]))
            usuario = acceso_celular.verificar_pin_deposito(datos.pin)
            if usuario is None:
                r = bloqueo.registrar_fallo(ip)
                log.warning("LOGIN DEPOSITO FALLIDO ip=%s (%d/%d)", ip, r["fallos"], MAX_INTENTOS_PIN)
                if r["bloqueo_ip"]:
                    log.warning("BLOQUEO ip=%s 5 min", ip)
                if r["bloqueo_global"]:
                    log.warning("BLOQUEO GLOBAL: todos los logins frenados 5 min")
                raise ErrorApi(401, "pin_incorrecto", "PIN incorrecto.")
            bloqueo.registrar_exito(ip)
            emitido = acceso_celular.emitir_token(usuario, rol=acceso_celular.ROL_TOKEN_DEPOSITO)
        request.scope["otter_sesion"] = emitido["sid"]
        log.info("LOGIN DEPOSITO OK ip=%s sesion=%s", ip, emitido["sid"])
        return {"token": emitido["token"], "usuario": usuario, "expira": emitido["expira"],
                "nombre_local": panel_celular.nombre_local_real()}

    @app.get("/api/deposito/auth/yo")
    def deposito_yo(sesion: dict = Depends(autenticar_deposito)):
        return {"usuario": sesion["usuario"]}

    @app.get("/api/deposito/depositos")
    @con_base
    def deposito_listar(sesion: dict = Depends(autenticar_deposito)):
        return depositos.listar_depositos()

    @app.post("/api/deposito/depositos")
    @con_base
    def deposito_crear(datos: DepositoIn, request: Request, sesion: dict = Depends(autenticar_deposito)):
        with _como_dato_invalido():
            r = depositos.crear_deposito(datos.nombre, usuario=_quien(sesion), operacion=datos.operacion)
        _cambio(request, sesion, "deposito_crear", None, None, {"id": r["id"], "nombre": r["nombre"]},
                "repetida" if r["repetida"] else "ok")
        return r

    @app.put("/api/deposito/depositos/{deposito_id}")
    @con_base
    def deposito_renombrar(deposito_id: int, datos: DepositoIn, request: Request,
                           sesion: dict = Depends(autenticar_deposito)):
        antes = depositos.obtener_deposito(deposito_id)
        with _como_dato_invalido():
            r = depositos.renombrar_deposito(deposito_id, datos.nombre, usuario=_quien(sesion),
                                             operacion=datos.operacion)
        _cambio(request, sesion, "deposito_renombrar", None, antes and antes["nombre"], r["nombre"],
                "repetida" if r["repetida"] else "ok")
        return r

    @app.delete("/api/deposito/depositos/{deposito_id}")
    @con_base
    def deposito_eliminar(deposito_id: int, request: Request,
                          operacion: str = Query(..., min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$"),
                          sesion: dict = Depends(autenticar_deposito)):
        with _como_dato_invalido():
            r = depositos.eliminar_deposito(deposito_id, usuario=_quien(sesion), operacion=operacion)
        _cambio(request, sesion, "deposito_eliminar", None, {"id": deposito_id, "nombre": r["nombre"]}, None,
                "repetida" if r["repetida"] else "ok")
        return r

    @app.get("/api/deposito/depositos/{deposito_id}")
    @con_base
    def deposito_ver(deposito_id: int, q: str = Query("", max_length=200),
                     limite: int = Query(500, ge=1, le=5000), sesion: dict = Depends(autenticar_deposito)):
        d = depositos.obtener_deposito(deposito_id)
        if d is None:
            raise ErrorApi(404, "deposito_no_existe", "Ese depósito no existe: lo eliminaron desde otro celular.")
        return dict(d, lista=depositos.productos_del_deposito(deposito_id, q=q, limite=limite))

    @app.get("/api/deposito/depositos/{deposito_id}/movimientos")
    @con_base
    def deposito_movimientos(deposito_id: int, limite: int = Query(50, ge=1, le=500),
                             codigo: Optional[str] = Query(None, max_length=64),
                             sesion: dict = Depends(autenticar_deposito)):
        return depositos.movimientos(deposito_id=deposito_id, codigo=(codigo or "").strip() or None, limite=limite)

    @app.post("/api/deposito/depositos/{deposito_id}/movimiento")
    @con_base
    def deposito_mover(deposito_id: int, datos: MovimientoDepositoIn, request: Request,
                       sesion: dict = Depends(autenticar_deposito)):
        with _como_dato_invalido():
            r = depositos.mover(deposito_id, datos.codigo, accion=datos.accion, cantidad=datos.cantidad,
                                esperado=datos.esperado, motivo=datos.motivo, usuario=_quien(sesion),
                                operacion=datos.operacion)
        _cambio(request, sesion, f"deposito_{datos.accion}", r["codigo"], r["antes"],
                {"deposito": deposito_id, "cantidad": r["cantidad"]}, "repetida" if r["repetida"] else "ok")
        return r

    @app.post("/api/deposito/depositos/{deposito_id}/traspaso")
    @con_base
    def deposito_traspaso(deposito_id: int, datos: TraspasoIn, request: Request,
                          sesion: dict = Depends(autenticar_deposito)):
        with _como_dato_invalido():
            r = depositos.traspasar(deposito_id, datos.codigo, datos.cantidad, destino=datos.destino,
                                    usuario=_quien(sesion), operacion=datos.operacion)
        if datos.destino == depositos.LOCAL:
            # Lo que el StockService todavía va a descontar de este producto
            # (ventas con el local en 0): pasar 12 puede quedar en 6 a los 5 s.
            r["ventas_pendientes"] = panel_celular.ventas_pendientes_de_descontar(r["codigo"])
        _cambio(request, sesion, "deposito_traspaso", r["codigo"], {"deposito": deposito_id},
                {"cantidad": datos.cantidad, "destino": datos.destino}, "repetida" if r["repetida"] else "ok")
        return r

    @app.post("/api/deposito/depositos/{deposito_id}/quitar")
    @con_base
    def deposito_quitar(deposito_id: int, datos: QuitarDelDepositoIn, request: Request,
                        sesion: dict = Depends(autenticar_deposito)):
        with _como_dato_invalido():
            r = depositos.quitar_del_deposito(deposito_id, datos.codigo, usuario=_quien(sesion),
                                              operacion=datos.operacion)
        _cambio(request, sesion, "deposito_quitar", r["codigo"], {"deposito": deposito_id}, None,
                "repetida" if r["repetida"] else "ok")
        return r

    @app.post("/api/deposito/depositos/{deposito_id}/alta")
    @con_base
    def deposito_alta(deposito_id: int, datos: AltaEnDepositoIn, request: Request,
                      sesion: dict = Depends(autenticar_deposito)):
        nuevo = {"nombre": datos.nombre, "precio_venta": datos.precio_venta, "cantidad": datos.cantidad,
                 "marca": datos.marca or None, "proveedor": datos.proveedor or None,
                 "categoria": datos.categoria or None}
        try:
            r = depositos.alta_producto(deposito_id, codigo=datos.codigo, usuario=_quien(sesion),
                                        operacion=datos.operacion, **nuevo)
        except products.ProductoExistenteError as e:
            # El código ya está en el sistema: la app ofrece sumarlo al depósito.
            existente = depositos.stock_de_producto(datos.codigo)
            _cambio(request, sesion, "deposito_alta", datos.codigo, None, nuevo, "ya_existia")
            if existente is None or not existente["activo"]:
                raise ErrorApi(409, "producto_existe",
                               f"Ya hay un producto con el código {datos.codigo}, pero está dado de baja: "
                               f"avisale a Leo.", producto=None) from e
            raise ErrorApi(409, "producto_existe",
                           f"Ya hay un producto con el código {datos.codigo}: «{existente['nombre']}».",
                           producto=existente) from e
        except ValueError as e:
            raise ErrorApi(400, "dato_invalido", str(e)) from e
        _cambio(request, sesion, "deposito_alta", r["codigo"], None, dict(nuevo, deposito=deposito_id),
                "repetida" if r["repetida"] else "ok")
        return r

    @app.get("/api/deposito/productos")
    @con_base
    def deposito_buscar(q: str = Query("", max_length=200), limite: int = Query(50, ge=1, le=500),
                        sesion: dict = Depends(autenticar_deposito)):
        # Sin costos ni márgenes: solo lo que el empleado necesita para cargar.
        return depositos.buscar_catalogo(q, limite=limite)

    @app.get("/api/deposito/productos/{codigo:path}")
    @con_base
    def deposito_producto(codigo: str, sesion: dict = Depends(autenticar_deposito)):
        p = depositos.stock_de_producto(codigo.strip())
        if p is None:
            raise _no_existe(codigo.strip())
        return p

    @app.get("/api/deposito/catalogo/valores")
    @con_base
    def deposito_catalogo_valores(campo: str = Query(..., max_length=20), q: str = Query("", max_length=80),
                                  limite: int = Query(20, ge=1, le=100),
                                  sesion: dict = Depends(autenticar_deposito)):
        with _como_dato_invalido():
            return panel_celular.valores_catalogo(campo, q, limite)

    @app.get("/api/deposito/cambios-precio")
    @con_base
    def deposito_cambios_precio(desde: Optional[int] = Query(None, ge=-1), limite: int = Query(100, ge=1, le=500),
                                sesion: dict = Depends(autenticar_deposito)):
        return depositos.cambios_de_precio(desde, limite=limite)

    @app.get("/api/deposito/cambios-precio/historial")
    @con_base
    def deposito_historial_precios(limite: int = Query(100, ge=1, le=500),
                                   antes_de: Optional[int] = Query(None, ge=1),
                                   q: str = Query("", max_length=200),
                                   sesion: dict = Depends(autenticar_deposito)):
        return depositos.historial_cambios_de_precio(limite=limite, antes_de_id=antes_de, q=q)

    # ------------------------------------------------------------------ #
    # Vencimientos: el empleado anota cuándo vence lo que llegó y la app le
    # avisa (con la app abierta) lo que entra en los días de anticipación.
    # Todo opcional. Una PC con la base sin estas tablas contesta 503 SOLO
    # acá: el resto anda igual. La lógica vive en pos_core/vencimientos.py.
    # Leo tiene las mismas (/api/vencimientos, con SU sesión) y además elige
    # con cuántos días de anticipación se avisa, como en el Panel.
    # ------------------------------------------------------------------ #

    cache_tablas_vencimientos = {"ruta": None, "hasta": 0.0}

    def _vencimientos_o_503():
        ruta = panel_celular.ruta_base_datos()
        if cache_tablas_vencimientos["ruta"] == ruta and time.monotonic() < cache_tablas_vencimientos["hasta"]:
            return
        try:
            listas = vencimientos.tablas_listas(ruta)
        except (FileNotFoundError, sqlite3.DatabaseError):
            raise ErrorApi(503, "base_no_disponible", TEXTO_BASE_NO)
        if not listas:
            raise ErrorApi(503, "base_desactualizada", TEXTO_VENCIMIENTOS_BASE_VIEJA)
        cache_tablas_vencimientos["ruta"], cache_tablas_vencimientos["hasta"] = ruta, time.monotonic() + 600

    @app.get("/api/deposito/vencimientos")
    @con_base
    def deposito_vencimientos(filtro: Literal["avisar", "pendientes", "resueltos"] = Query("avisar"),
                              deposito_id: Optional[int] = Query(None, ge=1), q: str = Query("", max_length=200),
                              limite: int = Query(500, ge=1, le=2000), sesion: dict = Depends(autenticar_deposito)):
        _vencimientos_o_503()
        return vencimientos.vista(filtro, deposito_id=deposito_id, q=q, limite=limite)

    def _anotar_vencimiento(datos: VencimientoIn, request: Request, sesion: dict) -> dict:
        _vencimientos_o_503()
        with _como_dato_invalido():
            r = vencimientos.anotar(datos.codigo, datos.fecha, cantidad=datos.cantidad, deposito_id=datos.deposito_id,
                                    nota=datos.nota or None, usuario=_quien(sesion), operacion=datos.operacion)
        _cambio(request, sesion, "vencimiento_anotar", r["codigo"], None,
                {"fecha": r["fecha"], "cantidad": datos.cantidad, "deposito": datos.deposito_id},
                "repetida" if r["repetida"] else ("junto" if r["junto"] else "ok"))
        return r

    def _resolver_vencimiento(vencimiento_id: int, datos: ResolverVencimientoIn, request: Request,
                              sesion: dict) -> dict:
        _vencimientos_o_503()
        with _como_dato_invalido():
            r = vencimientos.resolver(vencimiento_id, usuario=_quien(sesion), motivo=datos.motivo)
        _cambio(request, sesion, "vencimiento_resolver", r["codigo"], {"fecha": r["fecha"]}, r["resolucion"],
                "repetida" if r["repetida"] else "ok")
        return r

    @app.post("/api/deposito/vencimientos")
    @con_base
    def deposito_anotar_vencimiento(datos: VencimientoIn, request: Request,
                                    sesion: dict = Depends(autenticar_deposito)):
        return _anotar_vencimiento(datos, request, sesion)

    @app.post("/api/deposito/vencimientos/{vencimiento_id}/resolver")
    @con_base
    def deposito_resolver_vencimiento(vencimiento_id: int, datos: ResolverVencimientoIn, request: Request,
                                      sesion: dict = Depends(autenticar_deposito)):
        return _resolver_vencimiento(vencimiento_id, datos, request, sesion)

    # Los de Leo. Siguen siendo un apartado para mirar cuando él quiera: sin
    # Telegram y sin cartel al abrir la app (lo pidió Matías el 12/12/2026).

    @app.get("/api/vencimientos")
    @con_base
    def ver_vencimientos(filtro: Literal["avisar", "pendientes", "resueltos"] = Query("avisar"),
                         q: str = Query("", max_length=200), limite: int = Query(500, ge=1, le=2000),
                         sesion: dict = Depends(autenticar)):
        _vencimientos_o_503()
        return vencimientos.vista(filtro, q=q, limite=limite)

    @app.post("/api/vencimientos")
    @con_base
    def anotar_vencimiento(datos: VencimientoIn, request: Request, sesion: dict = Depends(autenticar)):
        return _anotar_vencimiento(datos, request, sesion)

    @app.post("/api/vencimientos/{vencimiento_id}/resolver")
    @con_base
    def resolver_vencimiento(vencimiento_id: int, datos: ResolverVencimientoIn, request: Request,
                             sesion: dict = Depends(autenticar)):
        return _resolver_vencimiento(vencimiento_id, datos, request, sesion)

    @app.put("/api/config/vencimientos")
    @con_base
    def guardar_dias_aviso(datos: DiasAvisoIn, request: Request, sesion: dict = Depends(autenticar)):
        # Cambia también cuándo le avisa la app del depósito al empleado.
        _vencimientos_o_503()
        antes = vencimientos.dias_aviso()
        with _como_dato_invalido():
            vencimientos.definir_dias_aviso(datos.dias_aviso, usuario=_quien(sesion))
        resumen = vencimientos.resumen()
        _cambio(request, sesion, "vencimientos_dias_aviso", None, antes, resumen["dias_aviso"])
        return resumen

    # ------------------------------------------------------------------ #
    # La voz (contrato 5): Leo pregunta hablando. El celular manda el texto y
    # la PC contesta con la frase para decir y la tarjeta para mostrar. NO
    # cambia nada del negocio; lo único que se guarda es cómo llama a cada
    # producto. Si la IA no puede contestar no es un error: viene en `aviso`.
    # Solo con la sesión de Leo. La lógica vive en pos_core/voz_consultas.py.
    # ------------------------------------------------------------------ #

    def _contestar_voz(sesion: dict, pedido: dict, contestar) -> dict:
        antes = time.monotonic()
        r = contestar()
        # Qué escuchó el celular y a qué producto fue: con eso se ve si entiende
        # mal una marca. Queda en la PC, y sin los números que se contestaron.
        try:
            log_voz.info(json.dumps({
                "fecha": datetime.now().isoformat(timespec="milliseconds"), "sesion": sesion["sid"], **pedido,
                "estado": r["estado"], "producto": r["contexto"]["codigo"], "filtro": r["contexto"]["filtro"],
                "negocio": r["contexto"]["negocio"], "datos": r["contexto"]["datos"], "opciones": len(r["opciones"]),
                "ia": r["aviso"]["motivo"] if r["aviso"] else None,
                "segundos": round(time.monotonic() - antes, 2)}, ensure_ascii=False))
        except Exception:
            log.exception("No se pudo anotar lo que se preguntó por voz")
        return dict(r, audio=voz_microsoft.guardar(r["decir"]) if voz_microsoft.disponible() else None)

    @app.post("/api/voz/consulta")
    @con_base
    def voz_consulta(datos: ConsultaDeVozIn, sesion: dict = Depends(autenticar)):
        return _contestar_voz(sesion, {"dijo": datos.texto, "o": datos.alternativas},
                              lambda: voz_consultas.consultar(datos.texto, alternativas=datos.alternativas,
                                                              contexto=datos.contexto, usuario=_quien(sesion)))

    @app.post("/api/voz/elegir")
    @con_base
    def voz_elegir(datos: ElegirEnVozIn, sesion: dict = Depends(autenticar)):
        if (datos.codigo is None) == (datos.filtro is None):
            raise ErrorApi(400, "dato_invalido", "Falta decir cuál se eligió: un producto o un filtro.")
        return _contestar_voz(sesion, {"eligio": datos.codigo or datos.filtro},
                              lambda: voz_consultas.elegir(codigo=datos.codigo, filtro=datos.filtro,
                                                           contexto=datos.contexto, usuario=_quien(sesion)))

    @app.post("/api/voz/no-era-ese")
    @con_base
    def voz_no_era_ese(datos: NoEraEseIn, sesion: dict = Depends(autenticar)):
        era = (datos.contexto or {}).get("codigo")
        return _contestar_voz(sesion, {"no_era": str(era)[:64] if era else None},
                              lambda: voz_consultas.no_era_ese(contexto=datos.contexto, apodo_id=datos.apodo_id,
                                                               usuario=_quien(sesion)))

    @app.get("/api/voz/estado")
    @con_base
    def voz_estado(sesion: dict = Depends(autenticar)):
        cfg = voz_ia.leer_config()
        return {"ia": {"cargada": bool(cfg["clave_ia"]), "consultas_hoy": voz_ia.consultas_de_hoy(),
                       "tope_diario": cfg["tope_diario"], "consultas_mes": voz_ia.uso_del_mes()["consultas"]},
                "voces": voz_microsoft.voces(), "apodos": len(voz_apodos.listar())}

    @app.get("/api/voz/apodos")
    @con_base
    def voz_ver_apodos(sesion: dict = Depends(autenticar)):
        return voz_apodos.listar()

    @app.delete("/api/voz/apodos/{apodo_id}")
    @con_base
    def voz_olvidar_apodo(apodo_id: int, request: Request, sesion: dict = Depends(autenticar)):
        # Repetirlo tras un corte no es un error: "borrado": false es que ya no estaba.
        antes = next((a for a in voz_apodos.listar() if a["id"] == apodo_id), None)
        borrado = voz_apodos.olvidar(apodo_id)
        if borrado:
            _cambio(request, sesion, "voz_olvidar", antes["codigo"] if antes else None, antes and antes["dicho"], None)
        return {"id": apodo_id, "borrado": borrado}

    @app.get("/api/voz/audio/{numero}")
    def voz_audio(numero: str, voz: Literal[tuple(voz_microsoft.VOCES)] = Query(...),
                  sesion: dict = Depends(autenticar)):
        # Solo se lee en voz alta lo que armó la PC (o la muestra): el celular
        # no manda el texto. No toca la base.
        texto = voz_microsoft.texto_de(numero)
        if texto is None:
            raise ErrorApi(404, "audio_no_existe", "Esa respuesta ya no está para escucharla.")
        try:
            sonido = voz_microsoft.hablar(texto, voz)
        except voz_microsoft.VozNoDisponible as e:
            raise ErrorApi(503, "voz_no_disponible", str(e), motivo=e.motivo) from None
        return Response(content=sonido, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    return app


# --------------------------------------------------------------------- #
# Servidor (uvicorn en un hilo) y supervisión
# --------------------------------------------------------------------- #

def socket_de_escucha(puerto: int, host: str = "0.0.0.0") -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows: nadie más puede compartir el puerto.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif os.name != "nt":
            # Linux (pruebas): reusar un puerto con conexiones en TIME_WAIT;
            # igual falla si alguien ESCUCHA ahí. En Windows NUNCA
            # SO_REUSEADDR: ahí deja robar el puerto.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, puerto))
        s.listen(64)
    except BaseException:
        s.close()
        raise
    return s


class Servidor:
    """uvicorn corriendo en un hilo daemon llamado ApiCelular."""

    def __init__(self, app, sock: socket.socket, puerto: int):
        import uvicorn
        configuracion = uvicorn.Config(
            app, log_config=None, access_log=False, http="h11", loop="asyncio", ws="none", lifespan="on",
            # proxy_headers=False es OBLIGATORIO: con el valor por defecto
            # uvicorn le cree a X-Forwarded-For si viene de 127.0.0.1, y un
            # proxy local haría pasar cualquier cosa por una IP de Tailscale.
            proxy_headers=False, server_header=False, timeout_keep_alive=5, limit_concurrency=32,
            timeout_graceful_shutdown=5)
        self.puerto = puerto
        self.sock = sock
        self.server = uvicorn.Server(configuracion)
        self.hilo = threading.Thread(target=self._correr, name="ApiCelular", daemon=True)
        self.hilo.start()

    def _correr(self):
        try:
            self.server.run(sockets=[self.sock])
        except BaseException:
            log.exception("El servidor HTTP terminó con un error")
        finally:
            try:
                self.sock.close()
            except OSError:
                pass

    @property
    def iniciado(self) -> bool:
        return bool(getattr(self.server, "started", False))

    @property
    def vivo(self) -> bool:
        return self.hilo.is_alive()

    def esperar_inicio(self, timeout: float = 15) -> bool:
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            if self.iniciado:
                return True
            if not self.vivo:
                return False
            time.sleep(0.05)
        return self.iniciado

    def detener(self, espera_s: float = 8) -> None:
        self.server.should_exit = True
        self.hilo.join(espera_s)
        try:
            self.sock.close()
        except OSError:
            pass


def iniciar_servidor(puerto: int, *, host: str = "0.0.0.0", app=None) -> Servidor:
    """Abre el socket (OSError si el puerto está tomado) y arranca uvicorn.
    Lo usan igual el servicio, la consola, la autoprueba y las pruebas: lo
    que se prueba es lo que corre."""
    sock = socket_de_escucha(puerto, host)
    try:
        return Servidor(app if app is not None else crear_app(), sock, puerto)
    except BaseException:
        sock.close()
        raise


def _quien_escucha(puerto: int) -> str:
    try:
        from pos_core import servicio_windows
        return servicio_windows.quien_escucha(puerto) or ""
    except Exception:
        return ""


def _pedir_salud(puerto: int, timeout: float = 10):
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with abridor.open(f"http://127.0.0.1:{puerto}/api/salud", timeout=timeout) as r:
        return json.loads(r.read(65536).decode("utf-8"))


class Supervisor:
    """Mantiene la API escuchando sin morirse nunca (D5).

    - Puerto tomado: reintenta cada 60 s, sin matar el proceso (un servicio
      que muere por eso entra en ciclo de reinicios y termina Stopped, que
      confunde el diagnóstico).
    - Hilo de uvicorn caído: lo relanza con espera creciente.
    - Config: relee [api_celular] cada 30 s (apagarla no exige reiniciar).
    - Autochequeo (solo en modo servicio): si 3 veces seguidas no contesta
      su propia /api/salud, sale con os._exit(3) y actúa el SCM. Cubre el
      "proceso vivo pero colgado" que ningún reintento de Windows ve.
    """

    ESPERAS_RELANZAR = (5, 10, 20, 40, 60)

    def __init__(self, *, autochequeo: bool, estado: EstadoApi, intervalo_config_s=30, reintento_bind_s=60,
                 intervalo_estado_s=15, intervalo_autochequeo_s=60, fallas_para_salir=3,
                 reloj=time.monotonic, host: str = "0.0.0.0", permitir_loopback_total: bool = False):
        self.autochequeo = autochequeo
        self.estado = estado
        self.intervalo_config_s = intervalo_config_s
        self.reintento_bind_s = reintento_bind_s
        self.intervalo_estado_s = intervalo_estado_s
        self.intervalo_autochequeo_s = intervalo_autochequeo_s
        self.fallas_para_salir = fallas_para_salir
        self.host = host
        self.permitir_loopback_total = permitir_loopback_total
        self._reloj = reloj
        self._salir = os._exit
        self.servidor = None
        self._cfg = None
        self._prox_estado = self._prox_config = self._prox_bind = self._prox_chequeo = float("-inf")
        self._prox_relanzar = float("-inf")
        self._intentos_relanzar = 0
        self._arranco_en = None
        self._fallas_chequeo = 0
        self._detenido = False
        self._lock = threading.Lock()

    @property
    def puerto(self):
        return self._cfg["puerto"] if self._cfg else None

    def _parar(self) -> None:
        if self.servidor is not None:
            try:
                self.servidor.detener()
            except Exception:
                log.exception("No se pudo parar el servidor")
            self.servidor = None
            self._arranco_en = None

    def _arrancar(self, ahora: float) -> None:
        puerto = self._cfg["puerto"]
        try:
            app = crear_app(estado=self.estado, permitir_loopback_total=self.permitir_loopback_total)
            self.servidor = iniciar_servidor(puerto, host=self.host, app=app)
            self._arranco_en = ahora
            self._fallas_chequeo = 0
            self._prox_chequeo = ahora + self.intervalo_autochequeo_s
            log.info("API del celular escuchando en el puerto %s (base: %s)", puerto, panel_celular.ruta_base_datos())
        except OSError as e:
            self._prox_bind = ahora + self.reintento_bind_s
            quien = _quien_escucha(puerto)
            _anotar_cada_hora("bind", f"No se pudo escuchar en el {puerto} ({type(e).__name__}: {e})"
                                      + (f"; lo tiene {quien}" if quien else "") + ": se reintenta cada minuto")

    def paso(self) -> None:
        """Una vuelta de supervisión. NUNCA lanza."""
        with self._lock:
            if self._detenido:
                return   # SvcStop ya pidió parar: no se vuelve a levantar nada
            try:
                self._paso()
            except Exception:
                log.exception("Error en la supervisión de la API del celular")

    def _paso(self) -> None:
        ahora = self._reloj()
        if ahora >= self._prox_estado:
            self._prox_estado = ahora + self.intervalo_estado_s
            self.estado.refrescar()

        if ahora >= self._prox_config:
            self._prox_config = ahora + self.intervalo_config_s
            leido = config.leer_config_celular()
            if leido["leido"]:
                self._cfg = leido
            elif self._cfg is None:
                _anotar_cada_hora("config", "No se pudo leer config.ini: la API del celular no escucha hasta "
                                            "poder leerlo")
            else:
                _anotar_cada_hora("config", "No se pudo leer config.ini: se sigue con lo último leído")

        cfg = self._cfg
        if cfg is None or not cfg["habilitado"]:
            if self.servidor is not None:
                log.info("[api_celular] habilitado no es true: la API deja de escuchar")
            self._parar()
            if cfg is not None:
                _anotar_cada_hora("apagada", "La API del celular está apagada a propósito "
                                             "([api_celular] habilitado = false)", logging.INFO)
            return
        if cfg["puerto"] == cfg["puerto_remoto"]:
            self._parar()
            _anotar_cada_hora("puerto_remoto", f"[api_celular] puerto = [remoto] puerto ({cfg['puerto']}): no se "
                                               f"escucha, el puerto es del Dueño Remoto")
            return
        if self.servidor is not None and self.servidor.puerto != cfg["puerto"]:
            log.info("Cambió el puerto de la API del celular: %s -> %s", self.servidor.puerto, cfg["puerto"])
            self._parar()

        if self.servidor is not None and not self.servidor.vivo:
            espera = self.ESPERAS_RELANZAR[min(self._intentos_relanzar, len(self.ESPERAS_RELANZAR) - 1)]
            _anotar_cada_hora("hilo", f"El hilo del servidor HTTP se cayó: se relanza en {espera} s")
            self.servidor = None
            self._arranco_en = None
            self._prox_relanzar = ahora + espera
            self._intentos_relanzar += 1

        if self.servidor is None:
            if ahora >= self._prox_bind and ahora >= self._prox_relanzar:
                self._arrancar(ahora)
            return

        # Un servidor que anduvo bien un rato vuelve a empezar la escalera de esperas.
        if self._arranco_en is not None and ahora - self._arranco_en >= 120 and self.servidor.iniciado:
            self._intentos_relanzar = 0

        if self.autochequeo and self.servidor.iniciado and ahora >= self._prox_chequeo:
            self._prox_chequeo = ahora + self.intervalo_autochequeo_s
            try:
                bien = _pedir_salud(self.servidor.puerto).get("servicio") == FIRMA
            except Exception:
                bien = False
            if bien:
                self._fallas_chequeo = 0
            else:
                self._fallas_chequeo += 1
                _anotar_cada_hora("autochequeo", f"El autochequeo de /api/salud falló "
                                                 f"({self._fallas_chequeo}/{self.fallas_para_salir})")
                if self._fallas_chequeo >= self.fallas_para_salir:
                    log.error("La API no contesta su propia /api/salud %s veces seguidas: el proceso sale "
                              "para que Windows lo reinicie", self._fallas_chequeo)
                    for h in logging.getLogger().handlers:
                        try:
                            h.flush()
                        except Exception:
                            pass
                    self._salir(3)

    def detener(self, espera_s: float = 8) -> None:
        with self._lock:
            self._detenido = True
            if self.servidor is not None:
                try:
                    self.servidor.detener(espera_s)
                except Exception:
                    log.exception("No se pudo parar el servidor")
                self.servidor = None

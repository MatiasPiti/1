"""Un servidor local que se hace pasar por la IA, y otro por la voz de Microsoft
(no es una prueba: no empieza con test_, así correr_todos.py no lo corre solo).

La voz se prueba con la librería de verdad y la red de verdad (127.0.0.1): lo
único de mentira es quién contesta. Cada prueba le dice qué contestar, y queda
guardado TODO lo que se le mandó: así se comprueba que a la IA no le llega un
precio, un costo ni la clave en un lugar donde no va.
"""
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pos_core import voz_ia, voz_microsoft  # noqa: E402

# Una prueba no sale nunca a internet: fuera del `with`, a donde se llama no hay nadie.
voz_ia.URL_BASE = voz_microsoft.URL = "http://127.0.0.1:9"

CLAVE = "sk-ant-" + "DE-PRUEBA-" * 3       # no es una clave: tiene la forma, nada más
CLAVE_MICROSOFT = "PRUEBA" * 6

FICHA_VACIA = {"que": "producto", "datos": [], "dicho": "", "productos": [], "filtros": [], "todas": False, "no_tiene": "",
               "periodo": "ninguno", "buscar": ""}


def ficha(**cambios) -> dict:
    """La ficha que devolvería la IA."""
    assert set(cambios) <= set(FICHA_VACIA), cambios
    return {**FICHA_VACIA, **cambios}


class Pedido:
    """Lo que recibió la IA, ya leído."""

    def __init__(self, ruta: str, cabeceras: dict, cuerpo: dict):
        self.ruta, self.cabeceras, self.cuerpo = ruta, cabeceras, cuerpo
        self.modelo = cuerpo.get("model")
        self.instrucciones = cuerpo.get("system") or ""
        self.texto = "".join(m["content"] for m in cuerpo.get("messages", []) if isinstance(m.get("content"), str))
        self.dijo = self._linea("DIJO")
        self.alternativas = [a.strip() for a in self._linea("TAMBIÉN PUDO HABER DICHO").split("|") if a.strip()]
        self.contexto = self._linea("VENÍAN HABLANDO DE")
        self.preguntado = [int(n) for n in re.findall(r"\d+", self._linea("SE LE ACABA DE PREGUNTAR CUÁL DE ESTOS"))]
        self.productos = self._lista("PRODUCTOS")
        self.filtros = self._lista("FILTROS")

    def _linea(self, titulo: str) -> str:
        m = re.search(rf"^{titulo}: (.*)$", self.texto, re.M)
        return m.group(1) if m else ""

    def _lista(self, titulo: str) -> list:
        m = re.search(rf"^{titulo}\n((?:\d+\. .*\n?)*)", self.texto, re.M)
        return [re.sub(r"^\d+\. ", "", x) for x in m.group(1).splitlines()] if m else []

    def numero(self, nombre: str) -> int:
        """El número de ese producto en la lista que se le mandó (el nombre va
        con su rubro entre paréntesis)."""
        for i, x in enumerate(self.productos, 1):
            if x == nombre or x.startswith(nombre + " ("):
                return i
        raise AssertionError(f"{nombre!r} no está entre lo que se le mandó a la IA: {self.productos}")

    def numeros(self, *nombres) -> list:
        return [self.numero(n) for n in nombres]


class IaDeMentira:
    """with IaDeMentira() as ia: ia.contestar = lambda pedido: ficha(...)

    Lo que devuelve `contestar` puede ser: una ficha (dict), un texto crudo
    (str), o una tupla (código HTTP, tipo de error[, código de error])."""

    def __init__(self):
        self.pedidos, self.contestar = [], lambda pedido: ficha(que="no_se_entiende")
        self.motivo_de_corte = "end_turn"
        self.demora = None              # threading.Event: contesta recién cuando se la suelta
        ia = self

        class _Atiende(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)
                pedido = Pedido(self.path, {k.lower(): v for k, v in self.headers.items()}, json.loads(self.rfile.read(largo)))
                ia.pedidos.append(pedido)
                if ia.demora is not None:
                    ia.demora.wait(30)
                try:
                    respuesta = ia.contestar(pedido)
                except AssertionError as e:         # que se vea en la prueba, y no como "la IA no contestó"
                    ia.errores.append(str(e))
                    respuesta = (500, "api_error")
                if isinstance(respuesta, tuple):
                    estado, tipo, *codigo = respuesta
                    error = {"type": tipo, "message": "mensaje de prueba"}
                    if codigo:
                        error["details"] = {"error_code": codigo[0]}
                    cuerpo = {"type": "error", "error": error, "request_id": "req_prueba"}
                else:
                    texto = respuesta if isinstance(respuesta, str) else json.dumps(respuesta, ensure_ascii=False)
                    estado, cuerpo = 200, {
                        "id": "msg_prueba", "type": "message", "role": "assistant", "model": pedido.modelo,
                        "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": texto}],
                        "stop_reason": ia.motivo_de_corte, "stop_sequence": None,
                        "usage": {"input_tokens": 1200, "output_tokens": 90}}
                datos = json.dumps(cuerpo).encode("utf-8")
                try:
                    self.send_response(estado)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(datos)))
                    self.end_headers()
                    self.wfile.write(datos)
                except OSError:
                    pass                            # el que preguntaba se cansó de esperar

        self.errores = []
        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Atiende)
        self._servidor.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._servidor.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        self._antes, voz_ia.URL_BASE = voz_ia.URL_BASE, self.url
        return self

    def __exit__(self, *_):
        voz_ia.URL_BASE = self._antes
        if self.demora is not None:
            self.demora.set()
        self._servidor.shutdown()
        self._servidor.server_close()

    @property
    def ultimo(self) -> Pedido:
        return self.pedidos[-1]


class VozDeMentira:
    """with VozDeMentira() as voz: contesta un "mp3" con lo que le mandaron a
    leer. voz.estado = 429 para que se niegue."""

    def __init__(self):
        self.pedidos, self.estado = [], 200
        voz = self

        class _Atiende(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_POST(self):
                cuerpo = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
                voz.pedidos.append(({k.lower(): v for k, v in self.headers.items()}, cuerpo))
                datos = b"ID3" + cuerpo.encode("utf-8") if voz.estado == 200 else b""
                self.send_response(voz.estado)
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Atiende)
        self._servidor.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._servidor.server_address[1]}/{{region}}/v1"

    def __enter__(self):
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        self._antes, voz_microsoft.URL = voz_microsoft.URL, self.url
        return self

    def __exit__(self, *_):
        voz_microsoft.URL = self._antes
        self._servidor.shutdown()
        self._servidor.server_close()

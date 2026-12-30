"""La voz argentina para las respuestas: Elena o Tomás, de Microsoft. OPCIONAL.

Sin clave cargada (que es como sale de fábrica) la app habla con la voz del
propio celular. Con la clave, la PC le pide a Microsoft que lea la respuesta y le
pasa el sonido al celular.

La clave se carga en la PC (`ApiCelular.exe definir-voz-microsoft`) y vive en
api_celular\\voz.json, al lado de la de la IA. El celular no la ve nunca.

A diferencia de la IA, Microsoft SÍ recibe la respuesta entera, con el precio
adentro: es lo que tiene que leer. Y solo eso: el celular no puede mandar a leer
cualquier texto, pide por número una de las últimas respuestas que armó la PC.

Si Microsoft no contesta, o se acabó lo gratis del mes, `hablar` lanza
VozNoDisponible y la app lo dice con la voz del celular: una respuesta no se
queda muda por esto.
"""

import logging
import re
import secrets
import threading
from collections import OrderedDict
from xml.sax.saxutils import escape

import requests

from pos_core import voz_ia

log = logging.getLogger("api_celular")

VOCES = {"elena": ("Elena", "es-AR-ElenaNeural"), "tomas": ("Tomás", "es-AR-TomasNeural")}
URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"      # las pruebas la cambian
FORMATO = "audio-24khz-48kbitrate-mono-mp3"
SEGUNDOS = (2.0, 5.0)           # para conectar y para que conteste
MAX_GUARDADAS = 60
MAX_AUDIO = 4 * 1024 * 1024

# Para elegir la voz escuchándola, sin tener que preguntar nada.
MUESTRA = "muestra"
TEXTO_MUESTRA = "Hola. Mayonesa Natura de cuatrocientos setenta y cinco gramos: sale cuatro mil quinientos pesos."


class VozNoDisponible(Exception):
    """Microsoft no pudo leer la respuesta. El texto nunca trae la clave."""

    def __init__(self, motivo: str, texto: str):
        super().__init__(texto)
        self.motivo = motivo


def validar_clave(clave: str) -> str:
    clave = (clave or "").strip()
    if not re.fullmatch(r"[0-9A-Za-z]{32,128}", clave):
        raise ValueError("Eso no parece una clave de Microsoft: son 32 letras y números, o más, sin espacios. Copiala entera.")
    return clave


def validar_region(region: str) -> str:
    """"brazilsouth". También se acepta "Brazil South", como la escribe la página."""
    region = re.sub(r"\s+", "", (region or "")).lower()
    if not re.fullmatch(r"[a-z]{3,30}[0-9]?", region):
        raise ValueError("Esa región no es válida: es una palabra, como brazilsouth o eastus.")
    return region


def disponible() -> bool:
    config = voz_ia.leer_config()
    return bool(config["clave_microsoft"] and config["region_microsoft"])


def voces() -> list:
    """Las que puede elegir Leo en la app. Vacía si no hay clave."""
    return [{"id": i, "nombre": nombre} for i, (nombre, _) in VOCES.items()] if disponible() else []


# --------------------------------------------------------------------- #
# Las últimas respuestas, por número
# --------------------------------------------------------------------- #

_candado = threading.Lock()
_respuestas = OrderedDict()
_sesion = requests.Session()        # queda conectada: la segunda respuesta sale más rápido que la primera


def guardar(texto: str) -> str:
    """El número con el que el celular va a pedir el sonido de esa respuesta."""
    numero = secrets.token_hex(8)
    with _candado:
        _respuestas[numero] = texto
        while len(_respuestas) > MAX_GUARDADAS:
            _respuestas.popitem(last=False)
    return numero


def texto_de(numero: str):
    if numero == MUESTRA:
        return TEXTO_MUESTRA
    with _candado:
        return _respuestas.get(numero)


# --------------------------------------------------------------------- #
# Pedirle que lo lea
# --------------------------------------------------------------------- #

def hablar(texto: str, voz: str, *, clave: str = None, region: str = None) -> bytes:
    """El mp3 con esa voz. VozNoDisponible si hoy no se puede. La clave y la
    región se pasan solo para probarlas antes de guardarlas."""
    if clave is None:
        config = voz_ia.leer_config()
        clave, region = config["clave_microsoft"], config["region_microsoft"]
    if not clave or not region:
        raise VozNoDisponible("sin_clave", "La voz de Microsoft no está cargada en la PC.")
    nombre = VOCES[voz][1]
    pedido = (f'<speak version="1.0" xml:lang="es-AR"><voice name="{nombre}">{escape(texto)}</voice></speak>')
    try:
        r = _sesion.post(URL.format(region=region), data=pedido.encode("utf-8"), timeout=SEGUNDOS, headers={
            "Ocp-Apim-Subscription-Key": clave, "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": FORMATO})
    except requests.RequestException as e:
        # Solo el nombre: el mensaje trae la dirección entera.
        log.warning("No se pudo hablar con la voz de Microsoft: %s", type(e).__name__)
        raise VozNoDisponible("caida", "La PC del local no pudo hablar con la voz de Microsoft.") from None
    if r.status_code in (401, 403):
        log.warning("La voz de Microsoft rechazó la clave (%s)", r.status_code)
        raise VozNoDisponible("clave", "Microsoft no acepta la clave o la región cargadas en la PC.")
    if r.status_code == 429:
        log.warning("La voz de Microsoft llegó al límite (429)")
        raise VozNoDisponible("limite", "La cuenta de Microsoft llegó a su límite: por ahora no lee más.")
    if r.status_code != 200 or not r.content or len(r.content) > MAX_AUDIO:
        log.warning("La voz de Microsoft contestó %s con %s bytes", r.status_code, len(r.content or b""))
        raise VozNoDisponible("caida", f"La voz de Microsoft no contestó bien (error {r.status_code}).")
    return r.content

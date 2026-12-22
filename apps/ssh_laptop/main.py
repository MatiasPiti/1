"""OtterSSH: deja el SSH de soporte andando en la laptop de Leo, desde un pendrive, en un botón.

El 13/12/2026 el SSH de la laptop quedó a medias y cada paso costó un comando y una foto (ver
scripts/ssh_soporte.ps1). Esto lo hace todo junto: corre scripts/ssh_soporte.ps1, que instala o
repara lo que falte, instala la llave de Matías y PRUEBA de verdad que se pueda entrar, correr
comandos y pasar archivos por sftp (y si el sftp falla, prueba los arreglos conocidos).

Va en un pendrive, con dos cosas al lado del .exe:
  - la llave PÚBLICA de Matías (otter_soporte.pub, de ~/.ssh en su laptop): con ella se entra sin
    contraseña y anda la actualización por SSH. Es pública: no es un secreto.
  - opcional, el .msi oficial de OpenSSH (OpenSSH-Win64-*.msi), por si a esa compu le falta y
    Windows Update no anda. Solo se instala si está firmado por Microsoft.

Igual que OtterBlindaje, EJECUTA el .ps1 en vez de reimplementarlo (una sola fuente de verdad), y
el .ps1 usa otter_remoto.ps1 para instalar la llave (el mismo código que ya anduvo en el local).
Nada de lo que muestra o guarda trae IPs.

`OtterSSH.exe --autoprueba <informe> [--llave <archivo.pub>]`: lo mismo sin ventana, para el CI.
Sale con el código del script (0 = todo en SI).
"""

import glob
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from apps.theme import COLORS, aplicar_tema, ajustar_ventana, habilitar_copiar_pegar_global
from pos_core.diagnostico_conexion import tapar
from pos_core.paths import get_resource_path

NOMBRE_INFORME = "otter_ssh_laptop.txt"
USUARIO = "otter_soporte"


def carpeta_del_programa() -> str:
    """Donde está el .exe (el pendrive). Corriendo desde el repo, la carpeta de trabajo."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.getcwd()


def buscar_script(nombre: str) -> str:
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for candidato in (get_resource_path(os.path.join("scripts", nombre)),
                      os.path.join(raiz, "scripts", nombre)):
        if os.path.isfile(candidato):
            return candidato
    return ""


def buscar_llave(carpeta: str):
    """(ruta, aviso). Prefiere otter_soporte.pub; si no, la única .pub que haya. Con varias no
    adivina: instalar la llave equivocada deja afuera a Matías sin que nadie se dé cuenta."""
    exacta = os.path.join(carpeta, "otter_soporte.pub")
    if os.path.isfile(exacta):
        return exacta, ""
    todas = sorted(glob.glob(os.path.join(carpeta, "*.pub")))
    if len(todas) == 1:
        return todas[0], ""
    if len(todas) > 1:
        return "", "hay varias .pub al lado del programa: dejá solo otter_soporte.pub"
    return "", ""


def buscar_msi(carpeta: str) -> str:
    todas = sorted(glob.glob(os.path.join(carpeta, "OpenSSH-Win64*.msi")))
    return todas[-1] if todas else ""


def _decodificar(crudo: bytes) -> str:
    for codificacion in ("utf-8", "cp1252", "cp850"):
        try:
            return crudo.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return crudo.decode("utf-8", errors="replace")


def comando_powershell(llave: str = "", msi: str = "") -> list:
    script = buscar_script("ssh_soporte.ps1")
    if not script or not buscar_script("otter_remoto.ps1"):
        return []
    comando = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script]
    if llave:
        comando += ["-LlavePublica", llave]
    if msi:
        comando += ["-Msi", msi]
    return comando


def correr(comando: list, avisar) -> dict:
    """Corre el script y le pasa cada línea (ya tapada) a `avisar`. Nunca lanza.

    Devuelve {"codigo", "resultado", "nombre", "lineas"}. Las líneas RESULTADO= y
    NOMBRE_TAILSCALE= se leen y no se muestran: son para el programa.
    """
    salida = {"codigo": None, "resultado": "", "nombre": "", "lineas": []}
    if not comando:
        linea = "No se encontraron los scripts adentro del programa (ssh_soporte.ps1 y otter_remoto.ps1)."
        salida["lineas"].append(linea)
        avisar(linea)
        return salida
    try:
        proceso = subprocess.Popen(comando, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        linea = f"No se pudo lanzar PowerShell: {e}"
        salida["lineas"].append(linea)
        avisar(linea)
        return salida
    for crudo in iter(proceso.stdout.readline, b""):
        texto = tapar(_decodificar(crudo).rstrip("\r\n"))
        if texto.startswith("RESULTADO="):
            salida["resultado"] = texto.split("=", 1)[1].strip()
            continue
        if texto.startswith("NOMBRE_TAILSCALE="):
            salida["nombre"] = texto.split("=", 1)[1].strip()
            continue
        salida["lineas"].append(texto)
        avisar(texto)
    proceso.stdout.close()
    salida["codigo"] = proceso.wait()
    return salida


def veredicto(salida: dict) -> tuple:
    """(texto grande, ¿bien?)."""
    if salida["resultado"] == "OK":
        texto = "LISTO: el SSH de esta laptop quedó andando. Matías ya puede entrar desde su casa."
        if salida["nombre"]:
            texto += f"\nNombre de esta compu en Tailscale: {salida['nombre']}"
        return texto, True
    if salida["resultado"] == "SIN_ADMIN":
        return ("Falta permiso de administrador: cerrá esta ventana y abrilo con botón derecho -> "
                "\"Ejecutar como administrador\". No se cambió nada."), False
    return ("Quedó algo sin resolver (las filas con NO, arriba). Sacale una foto a esta pantalla y "
            "mandásela a Matías: no tiene direcciones ni claves."), False


def texto_informe(salida: dict) -> str:
    cuando = datetime.now().strftime("%d/%m/%Y %H:%M")
    grande, _ = veredicto(salida)
    return tapar(f"Otter - SSH de soporte de esta laptop ({cuando})\n\n{grande}\n\n"
                 + "\n".join(salida["lineas"]) + "\n")


def guardar_informe(texto: str, ruta: str = "") -> str:
    try:
        if not ruta:
            from pos_core.paths import carpeta_escritorio
            ruta = os.path.join(carpeta_escritorio(), NOMBRE_INFORME)
        with open(ruta, "w", encoding="utf-8-sig") as f:
            f.write(texto)
        return ruta
    except Exception:
        return ""


class AppSSH(tk.Tk):

    def __init__(self, carpeta: str = "", ejecutor=None, ruta_informe: str = ""):
        super().__init__()
        aplicar_tema(self)
        self.title("Otter - SSH de soporte de esta laptop")
        self._carpeta = carpeta or carpeta_del_programa()
        self._ejecutor = ejecutor or correr
        self._ruta_informe = ruta_informe
        self._cola = queue.Queue()
        self.trabajando = False
        self.salida = None
        self.llave, aviso_llave = buscar_llave(self._carpeta)
        self.msi = buscar_msi(self._carpeta)
        self._armar(aviso_llave)
        ajustar_ventana(self, 900, 640, minimo=(640, 460))
        habilitar_copiar_pegar_global(self)
        self._latido = self.after(100, self._bombear)

    def destroy(self):
        # Sin esto, el latido pendiente queda llamando a una ventana que ya no existe.
        try:
            self.after_cancel(self._latido)
        except Exception:
            pass
        super().destroy()

    def _armar(self, aviso_llave: str):
        marco = ttk.Frame(self, padding=16)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text="SSH de soporte de esta laptop", style="Header.TLabel").pack(anchor="w")
        ttk.Label(marco, text=("Deja esta laptop lista para que Matías la mantenga desde su casa, solo "
                               "por Tailscale (nunca abierta a internet), y lo prueba al final."),
                  wraplength=840, justify="left").pack(anchor="w", pady=(4, 6))
        if self.llave:
            llave = f"Llave de Matías: {os.path.basename(self.llave)} (se instala)."
        else:
            llave = aviso_llave or ("No hay llave de Matías (.pub) al lado del programa: se configura igual, "
                                    "pero para entrar va a hacer falta la contraseña.")
        self.lbl_llave = ttk.Label(marco, text=llave, wraplength=840, justify="left",
                                   foreground=COLORS["text"] if self.llave else COLORS["warning"])
        self.lbl_llave.pack(anchor="w")
        # El botón y el veredicto van antes que la consola: con pack, lo primero tiene su lugar.
        self.boton = ttk.Button(marco, text="CONFIGURAR Y PROBAR EL SSH", style="Accent.TButton",
                                command=self.empezar)
        self.boton.pack(anchor="w", pady=(10, 8))
        self.lbl_veredicto = tk.Label(marco, text="", font=("Segoe UI", 13, "bold"), wraplength=840,
                                      justify="left", anchor="w", bg=COLORS["bg"], fg=COLORS["text"])
        self.lbl_veredicto.pack(fill="x", pady=(0, 6))
        caja = ttk.Frame(marco)
        caja.pack(fill="both", expand=True)
        self.texto = tk.Text(caja, height=16, wrap="word", bg="#1e1e1e", fg="#d4d4d4",
                             insertbackground="#d4d4d4", font=("Consolas", 9))
        barra = ttk.Scrollbar(caja, command=self.texto.yview)
        self.texto.config(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.texto.pack(side="left", fill="both", expand=True)

    def empezar(self):
        if self.trabajando:
            return
        self.trabajando = True
        self.salida = None
        self.boton.state(["disabled"])
        self.texto.delete("1.0", "end")
        self.lbl_veredicto.config(text="Trabajando (puede tardar unos minutos). No cierres esta ventana.",
                                  fg=COLORS["text"])
        comando = comando_powershell(self.llave, self.msi)
        threading.Thread(target=self._trabajar, args=(comando,), daemon=True).start()

    def _trabajar(self, comando):
        try:
            salida = self._ejecutor(comando, lambda linea: self._cola.put(("linea", linea)))
        except Exception as e:
            salida = {"codigo": None, "resultado": "", "nombre": "", "lineas": [f"Error inesperado: {e}"]}
        self._cola.put(("fin", salida))

    def _bombear(self):
        try:
            while True:
                tipo, dato = self._cola.get_nowait()
                if tipo == "linea":
                    self.texto.insert("end", dato + "\n")
                    self.texto.see("end")
                else:
                    self._terminar(dato)
        except queue.Empty:
            pass
        self._latido = self.after(100, self._bombear)

    def _terminar(self, salida):
        self.salida = salida
        grande, bien = veredicto(salida)
        ruta = guardar_informe(texto_informe(salida), self._ruta_informe)
        if ruta:
            grande += f"\n(Quedó una copia en el Escritorio: {NOMBRE_INFORME})"
        self.lbl_veredicto.config(text=grande, fg=COLORS["success"] if bien else COLORS["danger"])
        self.trabajando = False
        self.boton.config(text="PROBAR DE NUEVO")
        self.boton.state(["!disabled"])


def autoprueba(argumentos: list) -> int:
    ruta = argumentos[0]
    llave = ""
    if "--llave" in argumentos:
        i = argumentos.index("--llave")
        llave = argumentos[i + 1] if i + 1 < len(argumentos) else ""
    salida = correr(comando_powershell(llave, buscar_msi(carpeta_del_programa())), lambda _l: None)
    guardar_informe(texto_informe(salida) + f"\nRESULTADO={salida['resultado']}\n", ruta)
    return salida["codigo"] if isinstance(salida["codigo"], int) else 3


def main():
    argumentos = sys.argv[1:]
    if argumentos[:1] == ["--autoprueba"] and len(argumentos) >= 2:
        sys.exit(autoprueba(argumentos[1:]))
    from pos_core import arranque
    app = arranque.construir_avisando("Otter - SSH de soporte", AppSSH,
                                      "Qué hacer:\n1. Sacale una foto a este cartel.\n2. Mandásela a Matías.")
    app.mainloop()


if __name__ == "__main__":
    main()

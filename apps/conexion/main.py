"""OtterConexion: por qué el Dueño Remoto no conecta, y arreglarlo si se puede.

Para la laptop de Leo (o la de cualquier dueño con el Dueño Remoto). Un botón: revisa la conexión
guardada, internet, Tailscale (instalado, el servicio, si está conectado, si perdió la sesión), si
la PC del local está conectada, si contesta el servicio de stock y si acepta el token, y si un proxy
de Windows se lleva la conexión. Lo que se puede arreglar desde la laptop lo arregla; lo que no,
dice qué hacer, en castellano, en una línea grande. Al final vuelve a probar la conexión: el "anda"
o "no anda" es una conexión de verdad, no una suposición.

La lógica vive en pos_core/diagnostico_conexion.py (probada en Linux con un Windows de mentira);
esto es solo la ventana. El informe se guarda en el Escritorio (otter_revision_conexion.txt), sin
IPs, sin el token y sin la cuenta de Tailscale: se puede mandar por WhatsApp.

Se compila --onefile y pide administrador (--uac-admin): es UN archivo que Leo baja del Release de
GitHub (sin iniciar sesión, el repo es público) justo cuando no tiene conexión con el local, así
que no puede depender de Tailscale ni del pendrive. Arrancar el servicio de Tailscale pide
administrador.

`OtterConexion.exe --autoprueba <archivo>`: revisa SIN arreglar nada, escribe el informe en ese
archivo y sale (0 si pudo). Lo usa el CI para saber que el .exe arranca.
"""

import os
import queue
import sys
import threading
import traceback
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from apps.theme import COLORS, aplicar_tema, ajustar_ventana, habilitar_copiar_pegar_global
from pos_core import diagnostico_conexion as dc

NOMBRE_INFORME = "otter_revision_conexion.txt"
TITULO = "Otter - Revisar la conexión con el local"

_COLOR_ESTADO = {dc.BIEN: COLORS["success"], dc.ARREGLADO: COLORS["accent"], dc.MAL: COLORS["danger"],
                 dc.OJO: COLORS["warning"], dc.SIN_REVISAR: COLORS["muted"]}


def es_administrador() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def carpeta_del_programa() -> str:
    """Dónde está este .exe (si quedó al lado del Dueño Remoto, se mira primero ahí)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return ""


def guardar_informe(informe, carpeta: str = "") -> str:
    """Escribe el informe y devuelve la ruta, o "" si no se pudo (no frena nada)."""
    try:
        if not carpeta:
            from pos_core.paths import carpeta_escritorio
            carpeta = carpeta_escritorio()
        ruta = os.path.join(carpeta, NOMBRE_INFORME)
        with open(ruta, "w", encoding="utf-8-sig") as f:
            f.write(informe.texto())
        return ruta
    except Exception:
        return ""


class AppConexion(tk.Tk):

    def __init__(self, sistema=None, carpeta_dueno: str = "", carpeta_informe: str = ""):
        super().__init__()
        aplicar_tema(self)
        self.title(TITULO)
        self._sistema = sistema or dc.SistemaWindows()
        self._carpeta_dueno = carpeta_dueno
        self._carpeta_informe = carpeta_informe
        self._cola = queue.Queue()
        self.informe = None
        self.ruta_informe = ""
        self.trabajando = False
        self._armar()
        ajustar_ventana(self, 860, 600, minimo=(640, 460))
        habilitar_copiar_pegar_global(self)
        self._latido = self.after(100, self._bombear)

    def destroy(self):
        # Sin esto, el latido pendiente queda llamando a una ventana que ya no existe.
        try:
            self.after_cancel(self._latido)
        except Exception:
            pass
        super().destroy()

    def _armar(self):
        marco = ttk.Frame(self, padding=16)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text="Revisar la conexión con el local", style="Header.TLabel").pack(anchor="w")
        ttk.Label(marco, text="Revisa por qué el Dueño Remoto no entra y arregla lo que se pueda "
                              "desde esta laptop. Tarda menos de un minuto.",
                  wraplength=780, justify="left").pack(anchor="w", pady=(4, 8))
        if os.name == "nt" and not es_administrador():
            ttk.Label(marco, text="Abrilo con botón derecho -> \"Ejecutar como administrador\": si no, "
                                  "revisa pero no puede arreglar todo.",
                      foreground=COLORS["warning"], wraplength=780, justify="left").pack(anchor="w")

        # El veredicto y el botón van ANTES que la tabla: con pack, lo que se arma primero tiene su
        # lugar asegurado (la lección de la Caja). En una pantalla chica se achica la tabla.
        self.boton = ttk.Button(marco, text="REVISAR Y ARREGLAR", style="Accent.TButton",
                                command=self.empezar)
        self.boton.pack(anchor="w", pady=(8, 8))
        self.lbl_veredicto = tk.Label(marco, text="", font=("Segoe UI", 14, "bold"), wraplength=800,
                                      justify="left", anchor="w", bg=COLORS["bg"], fg=COLORS["text"])
        self.lbl_veredicto.pack(fill="x", pady=(0, 4))
        self.lbl_informe = ttk.Label(marco, text="", style="Muted.TLabel", wraplength=800, justify="left")
        self.lbl_informe.pack(anchor="w", pady=(0, 8))

        tabla = ttk.Frame(marco)
        tabla.pack(fill="both", expand=True)
        self.grilla = ttk.Treeview(tabla, columns=("resultado", "paso", "detalle"), show="headings", height=10)
        for col, titulo, ancho in (("resultado", "Resultado", 110), ("paso", "Qué se revisó", 240),
                                   ("detalle", "Detalle", 460)):
            self.grilla.heading(col, text=titulo)
            self.grilla.column(col, width=ancho, anchor="w", stretch=(col == "detalle"))
        barra = ttk.Scrollbar(tabla, orient="vertical", command=self.grilla.yview)
        self.grilla.configure(yscrollcommand=barra.set)
        self.grilla.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        for estado, color in _COLOR_ESTADO.items():
            self.grilla.tag_configure(estado, foreground=color)

    # --- el trabajo va en un hilo; Tk se toca solo desde acá (ver CLAUDE.md) --------------------
    def empezar(self):
        if self.trabajando:
            return
        self.trabajando = True
        self.informe = None
        self.boton.state(["disabled"])
        self.grilla.delete(*self.grilla.get_children())
        self.lbl_veredicto.config(text="Revisando...", fg=COLORS["text"])
        self.lbl_informe.config(text="")
        threading.Thread(target=self._trabajar, daemon=True).start()

    def _trabajar(self):
        try:
            informe = dc.revisar(self._sistema, carpeta_del_programa=carpeta_del_programa(),
                                 carpeta_dueno=self._carpeta_dueno,
                                 avisar=lambda paso: self._cola.put(("paso", paso)))
            self._cola.put(("fin", informe))
        except Exception:
            self._cola.put(("error", traceback.format_exc()))

    def _bombear(self):
        try:
            while True:
                tipo, dato = self._cola.get_nowait()
                if tipo == "paso":
                    self.grilla.insert("", "end", values=(dato.estado, dato.nombre, dato.detalle),
                                       tags=(dato.estado,))
                elif tipo == "fin":
                    self._terminar(dato)
                else:
                    self.lbl_veredicto.config(text="La revisión falló. Sacale una foto a esta pantalla "
                                                   "y mandásela a Matías.", fg=COLORS["danger"])
                    self.lbl_informe.config(text=dc.tapar(dato.strip().splitlines()[-1]))
                    self._listo()
        except queue.Empty:
            pass
        self._latido = self.after(100, self._bombear)

    def _terminar(self, informe):
        self.informe = informe
        self.lbl_veredicto.config(text=informe.que_hacer,
                                  fg=COLORS["success"] if informe.conecta else COLORS["danger"])
        self.ruta_informe = guardar_informe(informe, self._carpeta_informe)
        if self.ruta_informe:
            self.lbl_informe.config(text=f"Quedó guardado en el Escritorio: {NOMBRE_INFORME} "
                                         "(se puede mandar: no tiene direcciones ni claves).")
        self._listo()

    def _listo(self):
        self.trabajando = False
        self.boton.config(text="REVISAR DE NUEVO")
        self.boton.state(["!disabled"])


def autoprueba(ruta: str) -> int:
    """Sin ventana y sin arreglar nada: que el .exe arranca y la revisión corre entera."""
    try:
        informe = dc.revisar(dc.SistemaWindows(), carpeta_del_programa=carpeta_del_programa(),
                             arreglar=False)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(informe.texto())
        return 0
    except Exception:
        try:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("FALLO\n" + traceback.format_exc())
        except Exception:
            pass
        return 1


def main():
    argumentos = sys.argv[1:]
    if argumentos[:1] == ["--autoprueba"] and len(argumentos) >= 2:
        sys.exit(autoprueba(argumentos[1]))
    from pos_core import arranque
    pasos = ("Qué hacer:\n1. Sacale una foto a este cartel.\n2. Mandásela a Matías.")
    app = arranque.construir_avisando("Otter - Revisar la conexión", AppConexion, pasos)
    app.mainloop()


if __name__ == "__main__":
    main()

"""USB Dueño - Sistema Portátil de Emergencia (Panel de Control completo).

Reutiliza la app completa del Panel del Dueño Maestro (dashboard, stock,
filtros/bulk, PDF, Excel, alertas) parcheando el ORIGEN a 'USB_DUENO' para
que cada movimiento quede marcado como pendiente de sincronizar, agrega
el cartel rojo de emergencia y el botón "Preparar sincronización", y
deshabilita el atajo Ctrl+Shift+M: el módulo de conciliación SOLO corre
en el Sistema Maestro (sección 5 del spec).
"""

import os
import sys
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import apps.master_dueno.main as maestro_mod
from pos_core.db import preparar_base
from pos_core import arranque
from pos_core import sync_export

maestro_mod.ORIGEN = "USB_DUENO"
maestro_mod.USUARIO = os.environ.get("USERNAME", "dueño_emergencia")


class AppUsbDueno(maestro_mod.AppDueno):
    # Los depósitos viven solo en la base del Maestro: acá la pestaña saldría vacía.
    MUESTRA_DEPOSITOS = False
    # Lo mismo con los vencimientos: lo que se anotara en el pendrive no le
    # llegaría al empleado ni volvería al local.
    MUESTRA_VENCIMIENTOS = False

    def __init__(self):
        super().__init__()
        self.title("Otter Dueño (Emergencia)")

        # el módulo oculto de conciliación es exclusivo del Sistema Maestro
        self.unbind_all("<Control-Shift-M>")

        primer_hijo = self.winfo_children()[0]
        banner = tk.Label(self, text="⚠ MODO EMERGENCIA PORTÁTIL - DATOS NO SINCRONIZADOS ⚠",
                           bg="#c0392b", fg="white", font=("", 12, "bold"), pady=6)
        banner.pack(fill="x", before=primer_hijo)

        boton_sync = tk.Button(self, text="Preparar sincronización", command=self._preparar_sync,
                                bg="#2c3e50", fg="white", pady=4)
        boton_sync.pack(fill="x", before=primer_hijo)

    def _preparar_sync(self):
        try:
            ruta = sync_export.exportar_dueno()
        except Exception as e:
            messagebox.showerror("Error exportando", str(e))
            return
        messagebox.showinfo("Sincronización preparada",
                             f"Se generó:\n{ruta}\n\n"
                             f"Llevá el USB a la PC del desarrollador y usá Ctrl+Shift+M "
                             f"en el Sistema Maestro para conciliar.")


def _unica_instancia(nombre_app: str, titulo: str) -> bool:
    """Avisa y devuelve False si la app ya está abierta sobre esta base.

    Dos ventanas iguales no rompen nada (la base aguanta varios procesos),
    pero el cajero escanea en una, mira la otra y cree que el sistema
    perdió los productos. Ante cualquier duda deja abrir: ver
    pos_core/instancia_unica.py.
    """
    try:
        from pos_core import instancia_unica
        libre = instancia_unica.tomar(nombre_app)
    except Exception:
        return True   # ni siquiera esto puede impedir que la app abra
    if libre:
        return True
    from tkinter import messagebox
    import tkinter as tk
    aviso = tk.Tk()
    aviso.withdraw()
    messagebox.showwarning(
        "Ya está abierto",
        f"{titulo} ya está abierto en esta computadora.\n\n"
        "Buscalo en la barra de tareas (abajo). Si no aparece, cerrá esta "
        "ventana, esperá unos segundos y volvé a abrirlo.")
    aviso.destroy()
    return False


def _preparar():
    # crea la base si falta y, si el pendrive trae una de una versión
    # anterior, le agrega las columnas nuevas antes de abrir
    preparar_base()
    if not _unica_instancia("usb_dueno", "el Panel del Dueño del USB"):
        raise SystemExit(0)


if __name__ == "__main__":
    # Si algo de esto falla, el .exe está compilado sin consola: sin este
    # envoltorio el cajero hace doble clic y no pasa NADA, sin un cartel
    # que diga por qué (ver pos_core/arranque.py).
    arranque.iniciar("el Panel del Dueño del USB", _preparar, lambda: AppUsbDueno())

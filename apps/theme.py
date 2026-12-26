"""Tema visual compartido por las 5 apps: minimalista, con acentos de
color, pensado para verse bien tanto en la Caja como en el Panel del
Dueño. Un solo lugar para no repetir estilos en cada app.

Uso: `from apps.theme import aplicar_tema; aplicar_tema(self)` como
primera línea del __init__ de la ventana principal.
"""

import os
import sys
import unicodedata
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

NOMBRE_PRODUCTO = "Otter"
_ICONO_RUTA = os.path.join("apps", "assets", "logo_otter_128.png")
_icono_cache = None  # PhotoImage: hay que mantener una referencia viva o Tk la descarta

COLORS = {
    "bg": "#F6F7FB",
    "surface": "#FFFFFF",
    "border": "#E3E6ED",
    "text": "#1F2430",
    "muted": "#6B7280",
    "accent": "#4F46E5",
    "accent_dark": "#4338CA",
    "accent_light": "#E7E5FF",
    "success": "#16A34A",
    "success_light": "#DCFCE7",
    "danger": "#DC2626",
    "danger_dark": "#B91C1C",
    "warning": "#D97706",
    "stripe": "#F1F2F7",
    # Colores que el Panel del Dueño tenía escritos a mano. Viven acá para
    # que el tema Otter (el del Dueño Remoto, abajo) los pueda cambiar; en
    # este tema son los de siempre, así el Panel del local se ve igual.
    "on_accent": "#FFFFFF",
    "estado_ok": "#27ae60",
    "estado_aviso": "#d68910",
    "estado_peligro": "#c0392b",
    "estado_neutro": "#7f8c8d",
    "alerta_bg": "#c0392b",
    "alerta_text": "#FFFFFF",
    "header_bg": "#FFFFFF",
    "vencido_bg": "#FDE2E2",
    "por_vencer_bg": "#FEF3C7",
}

# ---------------------------------------------------------------------- #
# Tema "Otter" del Dueño Remoto (pedido de Matías, 26/12/2026): "una estética
# más agradable a la vista, similar pero no igual a la versión de celular, con
# el modo oscuro por defecto". Los colores son los de la app del celular
# (apps/movil_comun/lib/tema.dart: el caramelo, la crema y el carbón del logo),
# pasados a escritorio: sin bordes redondeados (ttk no los tiene) y con la
# letra y los espacios de siempre, para que todo siga entrando en 1366x768.
#
# Solo lo usa el Dueño Remoto (apps/dueno_remoto). La Caja, el Panel del local,
# el del pendrive y las herramientas siguen con COLORS: aplicar_tema(root) sin
# paleta es exactamente lo de antes.
#
# Cada clave de una paleta Otter está en la otra (el cambio de modo en vivo
# repinta por CLAVE, ver pintar()). Lo cuida tests/test_dueno_remoto_tema.py,
# que además mide el contraste de cada texto sobre su fondo.
# ---------------------------------------------------------------------- #
OTTER_OSCURO = {
    "bg": "#17181A",            # carbón del traje
    "header_bg": "#1F2023",
    "surface": "#212226",
    "stripe": "#1B1C1F",
    "elevated": "#2B2C31",
    "hover": "#34363C",
    "field": "#26272C",
    "border": "#3A3B41",
    "text": "#ECE6DC",
    "muted": "#A9A296",
    "accent": "#D9A86C",        # caramelo claro
    "accent_dark": "#E6BD88",   # al pasar el mouse: en oscuro se aclara
    "accent_light": "#4A3826",  # fondo de lo elegido
    "on_accent": "#2B1A0C",
    "selected_text": "#FBEBD5",
    "success": "#8BC48A",
    "success_light": "#22362A",
    "danger": "#EE8A84",
    "danger_dark": "#F4A9A4",
    "danger_btn": "#A8433A",
    "danger_btn_hover": "#BC5348",
    "on_danger": "#FFFFFF",
    "warning": "#E3B65C",
    "estado_ok": "#8BC48A",
    "estado_aviso": "#E3B65C",
    "estado_peligro": "#EE8A84",
    "estado_neutro": "#A9A296",
    "alerta_bg": "#7C2B25",
    "alerta_text": "#FFE6E1",
    "vencido_bg": "#3E2325",
    "por_vencer_bg": "#3A3120",
}

OTTER_CLARO = {
    "bg": "#FAF6EF",            # crema clara
    "header_bg": "#F6EEE2",
    "surface": "#FFFFFF",
    "stripe": "#FBF7F1",
    "elevated": "#F3E9DA",
    "hover": "#EADCC6",
    "field": "#FFFDF9",
    "border": "#E2D4BF",
    "text": "#2A211A",
    "muted": "#6E604F",
    "accent": "#8F6234",        # caramelo (un poco más oscuro que el del celular: letra blanca encima)
    "accent_dark": "#774F27",
    "accent_light": "#F2E2C9",
    "on_accent": "#FFFFFF",
    "selected_text": "#3D2A17",
    "success": "#2F7D3A",
    "success_light": "#E3F1E1",
    "danger": "#B3362A",
    "danger_dark": "#962B21",
    "danger_btn": "#B3362A",
    "danger_btn_hover": "#962B21",
    "on_danger": "#FFFFFF",
    "warning": "#9A6408",
    "estado_ok": "#2A7034",
    "estado_aviso": "#9A6408",
    "estado_peligro": "#B3362A",
    "estado_neutro": "#6E604F",
    "alerta_bg": "#B3362A",
    "alerta_text": "#FFFFFF",
    "vencido_bg": "#FBE3E0",
    "por_vencer_bg": "#FBF0D5",
}

PALETAS_OTTER = {"oscuro": OTTER_OSCURO, "claro": OTTER_CLARO}
TEMA_POR_DEFECTO = "oscuro"

FONT_FAMILY = "Segoe UI"


def set_icon(root: tk.Misc) -> None:
    """Pone el logo de Otter como ícono de la ventana (esquina y barra de
    tareas). Si por algún motivo no se encuentra el archivo, la app sigue
    funcionando igual sin ícono — nunca debe romper el arranque por esto.
    """
    global _icono_cache
    try:
        from pos_core.paths import get_resource_path
        if _icono_cache is None:
            _icono_cache = tk.PhotoImage(file=get_resource_path(_ICONO_RUTA))
        root.iconphoto(True, _icono_cache)
    except Exception:
        pass


def ruta_recurso(relativa: str) -> str:
    """Un archivo de apps/assets: el empaquetado en el .exe y, si no está
    (corriendo desde el código), el del repo."""
    try:
        from pos_core.paths import get_resource_path
        ruta = get_resource_path(relativa)
        if os.path.isfile(ruta):
            return ruta
    except Exception:
        pass
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), relativa)


def paleta_de(widget: tk.Misc) -> dict:
    """Los colores de la ventana de `widget`: la paleta Otter si se eligió
    (Dueño Remoto), si no COLORS, los de siempre."""
    try:
        return getattr(widget._root(), "_paleta", None) or COLORS
    except Exception:
        return COLORS


def es_tema_otter(widget: tk.Misc) -> bool:
    return paleta_de(widget) is not COLORS


def pintar(widget: tk.Misc, **roles) -> None:
    """Colores de la paleta para un widget de tk (los de ttk los pone el
    estilo), recordando qué CLAVE usó cada opción: pintar(lbl, bg="bg",
    fg="danger"). Así, al pasar de modo oscuro a claro, cambiar_paleta()
    sabe con qué volver a pintarlo. Llamarla de nuevo cambia solo las
    opciones que se le pasan (un aviso que pasa de rojo a verde)."""
    guardados = dict(getattr(widget, "_roles_color", {}))
    guardados.update(roles)
    widget._roles_color = guardados
    p = paleta_de(widget)
    widget.configure(**{opcion: p[clave] for opcion, clave in roles.items()})


def pintar_etiqueta(widget: tk.Misc, etiqueta: str, **roles) -> None:
    """Lo mismo que pintar() para una etiqueta de un Treeview o de un Text
    (las filas estriadas, un vencido en rojo)."""
    tabla = {k: dict(v) for k, v in getattr(widget, "_roles_etiquetas", {}).items()}
    tabla.setdefault(etiqueta, {}).update(roles)
    widget._roles_etiquetas = tabla
    p = paleta_de(widget)
    widget.tag_configure(etiqueta, **{opcion: p[clave] for opcion, clave in roles.items()})


# Lo que se repinta de un widget de tk que nadie pintó con pintar() (los que
# arma Tk o una librería: el desplegable de un Combobox, el lienzo del
# gráfico). Con pintar() manda lo de pintar(), que va después.
_POR_CLASE = {
    "Tk": {"background": "bg"},
    "Toplevel": {"background": "bg"},
    "Frame": {"background": "bg"},
    "Canvas": {"background": "bg"},
    "Label": {"background": "bg"},
    "Listbox": {"background": "field", "foreground": "text",
                "selectbackground": "accent_light", "selectforeground": "selected_text"},
    "Text": {"background": "surface", "foreground": "text", "insertbackground": "text"},
    "Entry": {"background": "field", "foreground": "text", "insertbackground": "text"},
    "Menu": {"background": "surface", "foreground": "text",
             "activebackground": "accent_light", "activeforeground": "selected_text"},
}


def _repintar(widget: tk.Misc, p: dict) -> None:
    if not isinstance(widget, ttk.Widget):
        por_clase = _POR_CLASE.get(widget.winfo_class())
        if por_clase:
            try:
                widget.configure(**{op: p[clave] for op, clave in por_clase.items()})
            except tk.TclError:
                pass
    roles = getattr(widget, "_roles_color", None)
    if roles:
        widget.configure(**{op: p[clave] for op, clave in roles.items()})
    for etiqueta, r in getattr(widget, "_roles_etiquetas", {}).items():
        widget.tag_configure(etiqueta, **{op: p[clave] for op, clave in r.items()})
    if isinstance(widget, ttk.Combobox):
        # El desplegable es un tk.Listbox que arma Tk: el estilo no lo alcanza.
        try:
            lista = widget.tk.eval(f"ttk::combobox::PopdownWindow {widget}") + ".f.l"
            for op, clave in _POR_CLASE["Listbox"].items():
                widget.tk.call(lista, "configure", f"-{op}", p[clave])
        except tk.TclError:
            pass
    for hijo in widget.winfo_children():
        _repintar(hijo, p)


def cambiar_paleta(root: tk.Misc, paleta: dict) -> None:
    """Pasa una ventana abierta a otra paleta (modo oscuro <-> claro), sin
    cerrarla: lo de ttk lo cambia el estilo; lo de tk, _repintar()."""
    raiz = root._root()
    aplicar_tema(raiz, paleta)
    _repintar(raiz, paleta)
    for ventana in [raiz] + [w for w in raiz.winfo_children() if isinstance(w, tk.Toplevel)]:
        _barra_de_titulo(ventana, paleta is OTTER_OSCURO, ya_visible=True)


def _barra_de_titulo(ventana: tk.Misc, oscura: bool, ya_visible: bool = False) -> None:
    """En Windows 10 y 11, la barra de título (la de cerrar y minimizar) del
    color del modo: si no, queda una barra blanca arriba de la ventana
    oscura. En otro sistema, o si Windows no lo deja, no hace nada: es solo
    dibujo y nunca puede impedir que la ventana abra."""
    if sys.platform != "win32":
        return

    def _poner():
        try:
            import ctypes
            hwnd = int(ventana.wm_frame(), 16)
            valor = ctypes.c_int(1 if oscura else 0)
            # 20 es el número del atributo en Windows 11 y en el 10 desde
            # 2020; 19, en los Windows 10 anteriores.
            for atributo in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, atributo, ctypes.byref(valor), ctypes.sizeof(valor)) == 0:
                    break
            if ya_visible:
                # Windows no la repinta hasta que algo cambia en la ventana.
                ventana.wm_attributes("-alpha", 0.99)
                ventana.wm_attributes("-alpha", 1.0)
        except Exception:
            pass

    if ya_visible:
        _poner()
    else:
        # Recién creada, Windows todavía no le armó el marco: después de que
        # se muestre.
        try:
            ventana.after(80, _poner)
        except Exception:
            pass


def aplicar_tema(root: tk.Misc, paleta: dict = None) -> ttk.Style:
    """El tema de la ventana. Sin `paleta`, la que ya tenga la ventana
    principal (así una ventanita del Dueño Remoto no lo devuelve al tema de
    siempre: el estilo de ttk es uno solo para todas las ventanas)."""
    raiz = root._root()
    if paleta is None:
        paleta = getattr(raiz, "_paleta", None) or COLORS
    raiz._paleta = paleta
    if paleta is not COLORS:
        return _aplicar_tema_otter(root, paleta)

    root.configure(background=COLORS["bg"])
    set_icon(root)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")  # base que sí respeta colores custom en Windows
    except tk.TclError:
        pass

    base_font = (FONT_FAMILY, 10)
    root.option_add("*Font", base_font)

    style.configure(".", background=COLORS["bg"], foreground=COLORS["text"], font=base_font)
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Card.TFrame", background=COLORS["surface"])

    style.configure("TLabelframe", background=COLORS["bg"], bordercolor=COLORS["border"], relief="solid")
    style.configure("TLabelframe.Label", background=COLORS["bg"], foreground=COLORS["muted"],
                     font=(FONT_FAMILY, 9, "bold"))

    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("Header.TLabel", background=COLORS["bg"], foreground=COLORS["text"],
                     font=(FONT_FAMILY, 13, "bold"))
    style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=(FONT_FAMILY, 9))
    style.configure("Total.TLabel", background=COLORS["bg"], foreground=COLORS["accent"],
                     font=(FONT_FAMILY, 22, "bold"))
    style.configure("Success.TLabel", background=COLORS["bg"], foreground=COLORS["success"],
                     font=(FONT_FAMILY, 10, "bold"))

    style.configure("TButton", background=COLORS["surface"], foreground=COLORS["text"],
                     bordercolor=COLORS["border"], focuscolor=COLORS["accent"], padding=(12, 7))
    style.map("TButton", background=[("active", COLORS["stripe"])])

    # El anillo de foco va en blanco y el fondo se oscurece: el de TButton es
    # del color del acento, o sea invisible sobre este botón, y en Precios se
    # llega a GUARDAR CAMBIOS con Enter: hay que VER que está ahí antes del
    # Enter que guarda.
    style.configure("Accent.TButton", background=COLORS["accent"], foreground="#FFFFFF",
                     focuscolor="#FFFFFF", padding=(18, 9), font=(FONT_FAMILY, 10, "bold"))
    style.map("Accent.TButton", background=[("active", COLORS["accent_dark"]),
                                            ("focus", COLORS["accent_dark"])])

    style.configure("Danger.TButton", background=COLORS["danger"], foreground="#FFFFFF", padding=(12, 7))
    style.map("Danger.TButton", background=[("active", COLORS["danger_dark"])])

    style.configure("TEntry", fieldbackground=COLORS["surface"], bordercolor=COLORS["border"], padding=6)
    style.configure("TCombobox", fieldbackground=COLORS["surface"], padding=4)

    style.configure("Treeview", background=COLORS["surface"], fieldbackground=COLORS["surface"],
                     foreground=COLORS["text"], rowheight=27, borderwidth=0)
    style.configure("Treeview.Heading", background=COLORS["accent"], foreground="#FFFFFF",
                     font=(FONT_FAMILY, 9, "bold"), relief="flat", padding=(8, 6))
    style.map("Treeview.Heading", background=[("active", COLORS["accent_dark"])])
    style.map("Treeview", background=[("selected", COLORS["accent_light"])],
              foreground=[("selected", COLORS["accent_dark"])])

    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
    style.configure("TNotebook.Tab", background=COLORS["stripe"], foreground=COLORS["muted"],
                     padding=(16, 9), font=(FONT_FAMILY, 10))
    style.map("TNotebook.Tab", background=[("selected", COLORS["surface"])],
              foreground=[("selected", COLORS["accent"])])

    style.configure("TCheckbutton", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("TSeparator", background=COLORS["border"])
    return style


def _aplicar_tema_otter(root: tk.Misc, p: dict) -> ttk.Style:
    """El tema del Dueño Remoto (ver OTTER_OSCURO). Los tamaños de letra y
    los espacios son los del tema de siempre: lo que entraba en la pantalla
    de la laptop sigue entrando."""
    root.configure(background=p["bg"])
    set_icon(root)
    if isinstance(root, (tk.Tk, tk.Toplevel)):
        _barra_de_titulo(root, p is OTTER_OSCURO)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")  # base que sí respeta colores custom en Windows
    except tk.TclError:
        pass

    base_font = (FONT_FAMILY, 10)
    # La letra por tipo de widget, y no con "*Font" como el tema de siempre:
    # "*Font" también le pone la letra a cada ttk.Label, que así ignora la de
    # su estilo (en el tema de siempre los Header.TLabel no salen ni más
    # grandes ni en negrita). Acá los títulos se ven como títulos.
    for clase in ("Label", "Text", "Listbox", "Entry", "Button", "Menu", "Checkbutton",
                  "Radiobutton", "TEntry", "TCombobox", "TSpinbox", "TCombobox*Listbox"):
        root.option_add(f"*{clase}.Font", base_font)
    # Los widgets de tk que se creen de acá en adelante (el desplegable de un
    # Combobox, una lista, un cartelito) nacen con los colores de la paleta.
    for patron, clave in (("*TCombobox*Listbox.background", "field"),
                          ("*TCombobox*Listbox.foreground", "text"),
                          ("*TCombobox*Listbox.selectBackground", "accent_light"),
                          ("*TCombobox*Listbox.selectForeground", "selected_text"),
                          ("*Listbox.background", "field"), ("*Listbox.foreground", "text"),
                          ("*Listbox.selectBackground", "accent_light"),
                          ("*Listbox.selectForeground", "selected_text"),
                          ("*Text.background", "surface"), ("*Text.foreground", "text"),
                          ("*Text.insertBackground", "text"),
                          ("*Label.background", "bg"), ("*Label.foreground", "text"),
                          ("*Canvas.background", "bg"), ("*Toplevel.background", "bg"),
                          ("*Menu.background", "surface"), ("*Menu.foreground", "text"),
                          ("*Menu.activeBackground", "accent_light"),
                          ("*Menu.activeForeground", "selected_text")):
        root.option_add(patron, p[clave])

    style.configure(".", background=p["bg"], foreground=p["text"], font=base_font,
                     bordercolor=p["border"], lightcolor=p["bg"], darkcolor=p["bg"],
                     troughcolor=p["bg"], focuscolor=p["accent"], fieldbackground=p["field"],
                     selectbackground=p["accent_light"], selectforeground=p["selected_text"],
                     insertcolor=p["text"], arrowcolor=p["muted"])
    style.map(".", foreground=[("disabled", p["muted"])])

    style.configure("TFrame", background=p["bg"])
    style.configure("Card.TFrame", background=p["surface"])
    style.configure("Encabezado.TFrame", background=p["header_bg"])
    style.configure("Encabezado.TLabel", background=p["header_bg"], foreground=p["text"])
    style.configure("Titulo.TLabel", background=p["header_bg"], foreground=p["accent"],
                     font=(FONT_FAMILY, 15, "bold"))
    style.configure("Subtitulo.TLabel", background=p["header_bg"], foreground=p["muted"],
                     font=(FONT_FAMILY, 10))

    style.configure("TLabelframe", background=p["bg"], bordercolor=p["border"],
                     lightcolor=p["bg"], darkcolor=p["bg"], relief="solid")
    style.configure("TLabelframe.Label", background=p["bg"], foreground=p["accent"],
                     font=(FONT_FAMILY, 9, "bold"))

    style.configure("TLabel", background=p["bg"], foreground=p["text"])
    style.configure("Header.TLabel", background=p["bg"], foreground=p["text"],
                     font=(FONT_FAMILY, 13, "bold"))
    style.configure("Muted.TLabel", background=p["bg"], foreground=p["muted"], font=base_font)
    style.configure("Total.TLabel", background=p["bg"], foreground=p["accent"],
                     font=(FONT_FAMILY, 22, "bold"))
    style.configure("Success.TLabel", background=p["bg"], foreground=p["success"],
                     font=(FONT_FAMILY, 10, "bold"))

    style.configure("TButton", background=p["elevated"], foreground=p["text"],
                     bordercolor=p["border"], lightcolor=p["elevated"], darkcolor=p["elevated"],
                     focuscolor=p["accent"], padding=(12, 7))
    style.map("TButton", background=[("disabled", p["elevated"]), ("pressed", p["border"]),
                                     ("active", p["hover"])],
              lightcolor=[("active", p["hover"])], darkcolor=[("active", p["hover"])])

    # Como en el tema de siempre: con foco, el anillo es del color de la
    # letra y el fondo cambia (en Precios se llega a GUARDAR CAMBIOS con
    # Enter: hay que VER que está ahí antes del Enter que guarda).
    style.configure("Accent.TButton", background=p["accent"], foreground=p["on_accent"],
                     bordercolor=p["accent"], lightcolor=p["accent"], darkcolor=p["accent"],
                     focuscolor=p["on_accent"], padding=(18, 9), font=(FONT_FAMILY, 10, "bold"))
    # Apagado (GUARDAR CAMBIOS sin producto cargado) no puede ser caramelo
    # con letra gris: no se lee. Va como un botón común apagado.
    style.map("Accent.TButton",
              background=[("disabled", p["elevated"]), ("active", p["accent_dark"]),
                          ("focus", p["accent_dark"])],
              foreground=[("disabled", p["muted"])],
              bordercolor=[("disabled", p["border"])],
              lightcolor=[("disabled", p["elevated"]), ("active", p["accent_dark"]),
                          ("focus", p["accent_dark"])],
              darkcolor=[("disabled", p["elevated"]), ("active", p["accent_dark"]),
                         ("focus", p["accent_dark"])])

    style.configure("Danger.TButton", background=p["danger_btn"], foreground=p["on_danger"],
                     bordercolor=p["danger_btn"], lightcolor=p["danger_btn"],
                     darkcolor=p["danger_btn"], focuscolor=p["on_danger"], padding=(12, 7))
    style.map("Danger.TButton",
              background=[("disabled", p["elevated"]), ("active", p["danger_btn_hover"])],
              foreground=[("disabled", p["muted"])],
              bordercolor=[("disabled", p["border"])],
              lightcolor=[("disabled", p["elevated"]), ("active", p["danger_btn_hover"])],
              darkcolor=[("disabled", p["elevated"]), ("active", p["danger_btn_hover"])])

    style.configure("Encabezado.TButton", background=p["header_bg"], foreground=p["text"],
                     bordercolor=p["border"], lightcolor=p["header_bg"], darkcolor=p["header_bg"],
                     focuscolor=p["accent"], padding=(12, 5))
    style.map("Encabezado.TButton", background=[("active", p["hover"])],
              lightcolor=[("active", p["hover"])], darkcolor=[("active", p["hover"])])

    style.configure("TEntry", fieldbackground=p["field"], foreground=p["text"],
                     bordercolor=p["border"], lightcolor=p["field"], darkcolor=p["field"],
                     insertcolor=p["text"], padding=6)
    style.map("TEntry", bordercolor=[("focus", p["accent"])], lightcolor=[("focus", p["accent"])],
              fieldbackground=[("readonly", p["elevated"]), ("disabled", p["elevated"])],
              foreground=[("disabled", p["muted"])])
    for nombre in ("TCombobox", "TSpinbox"):
        style.configure(nombre, fieldbackground=p["field"], foreground=p["text"],
                         background=p["elevated"], bordercolor=p["border"], lightcolor=p["field"],
                         darkcolor=p["field"], arrowcolor=p["text"], insertcolor=p["text"], padding=4)
        style.map(nombre, bordercolor=[("focus", p["accent"])], lightcolor=[("focus", p["accent"])],
                  fieldbackground=[("readonly", p["field"]), ("disabled", p["elevated"])],
                  background=[("active", p["hover"])],
                  foreground=[("disabled", p["muted"])])

    style.configure("Treeview", background=p["surface"], fieldbackground=p["surface"],
                     foreground=p["text"], rowheight=27, borderwidth=0, bordercolor=p["border"],
                     lightcolor=p["surface"], darkcolor=p["surface"])
    style.configure("Treeview.Heading", background=p["elevated"], foreground=p["text"],
                     bordercolor=p["border"], lightcolor=p["elevated"], darkcolor=p["elevated"],
                     font=(FONT_FAMILY, 9, "bold"), relief="flat", padding=(8, 6))
    style.map("Treeview.Heading", background=[("active", p["hover"])])
    style.map("Treeview", background=[("selected", p["accent_light"])],
              foreground=[("selected", p["selected_text"])])

    # La pestaña elegida tiene el fondo del contenido (se ve "pegada" a lo de
    # abajo) y la letra en caramelo; las otras, más apagadas.
    style.configure("TNotebook", background=p["bg"], borderwidth=0, bordercolor=p["border"],
                     lightcolor=p["bg"], darkcolor=p["bg"])
    style.configure("TNotebook.Tab", background=p["header_bg"], foreground=p["muted"],
                     bordercolor=p["header_bg"], lightcolor=p["header_bg"],
                     padding=(14, 8), font=(FONT_FAMILY, 10))
    style.map("TNotebook.Tab",
              background=[("selected", p["bg"]), ("active", p["hover"])],
              foreground=[("selected", p["accent"]), ("active", p["text"])],
              bordercolor=[("selected", p["border"])],
              lightcolor=[("selected", p["bg"])])

    for nombre in ("TCheckbutton", "TRadiobutton"):
        style.configure(nombre, background=p["bg"], foreground=p["text"],
                         indicatorbackground=p["field"], indicatorforeground=p["accent"],
                         upperbordercolor=p["border"], lowerbordercolor=p["border"])
        style.map(nombre, background=[("active", p["bg"])],
                  indicatorbackground=[("pressed", p["elevated"]), ("selected", p["field"])])
    style.configure("TSeparator", background=p["border"])
    for nombre in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar"):
        style.configure(nombre, background=p["elevated"], troughcolor=p["bg"], bordercolor=p["bg"],
                         lightcolor=p["elevated"], darkcolor=p["elevated"], arrowcolor=p["muted"],
                         gripcount=0)
        style.map(nombre, background=[("active", p["hover"])])
    style.configure("TProgressbar", background=p["accent"], troughcolor=p["elevated"],
                     bordercolor=p["border"], lightcolor=p["accent"], darkcolor=p["accent"])
    return style


def estriar_treeview(tree: ttk.Treeview) -> None:
    """Colores alternados por fila (ttk no lo hace solo)."""
    pintar_etiqueta(tree, "odd", background="stripe")
    pintar_etiqueta(tree, "even", background="surface")


def tag_fila(indice: int) -> str:
    return "odd" if indice % 2 else "even"


# Etiqueta de la fila elegida. ttk no deja cambiar la letra de la fila
# seleccionada desde el estilo (solo colores), así que se le pone y se le
# saca esta etiqueta cada vez que cambia la selección.
TAG_ELEGIDA = "elegida"


def _fuente_negrita(widget: tk.Misc):
    """La letra de las grillas, en negrita. Una sola por ventana principal
    (cada tkfont.Font es un objeto de Tk: crear una por grilla las juntaría)."""
    raiz = widget._root()
    fuente = getattr(raiz, "_fuente_fila_elegida", None)
    if fuente is None:
        estilo = ttk.Style(widget)
        descripcion = estilo.lookup("Treeview", "font") or estilo.lookup(".", "font") or "TkDefaultFont"
        try:
            fuente = tkfont.Font(root=raiz, font=descripcion)
        except tk.TclError:
            fuente = tkfont.nametofont("TkDefaultFont").copy()
        fuente.configure(weight="bold")
        raiz._fuente_fila_elegida = fuente
    return fuente


def marcar_elegidas(tree: ttk.Treeview) -> None:
    """Pone en negrita las filas seleccionadas y saca la negrita de las demás."""
    elegidas = set(tree.selection())
    for fila in getattr(tree, "_filas_en_negrita", set()) - elegidas:
        if tree.exists(fila):
            tree.item(fila, tags=[t for t in tree.item(fila, "tags") if t != TAG_ELEGIDA])
    for fila in elegidas:
        etiquetas = list(tree.item(fila, "tags"))
        if TAG_ELEGIDA not in etiquetas:
            tree.item(fila, tags=etiquetas + [TAG_ELEGIDA])
    tree._filas_en_negrita = elegidas


def resaltar_seleccion(tree: ttk.Treeview) -> None:
    """Lo elegido en una grilla se ve en NEGRITA, además del color.

    Pedido de Leo (24/12/2026): "en todo apartado que tenga formato de menú,
    el producto seleccionado en negrita para una mejor visualidad". El
    resaltado de color solo, en la pantalla de la laptop y con las filas
    estriadas, se pierde. Se puede llamar más de una vez sobre la misma
    grilla (no duplica nada)."""
    if getattr(tree, "_resalta_seleccion", False):
        return
    tree._resalta_seleccion = True
    tree._filas_en_negrita = set()
    tree.tag_configure(TAG_ELEGIDA, font=_fuente_negrita(tree))
    tree.bind("<<TreeviewSelect>>", lambda e: marcar_elegidas(tree), add="+")


class ListaElegible(ttk.Treeview):
    """Una lista de nombres, como un tk.Listbox, donde lo elegido se ve en
    NEGRITA. Un tk.Listbox no puede: no deja cambiar la letra de un renglón
    solo. Responde a la parte de tk.Listbox que usa el Panel (insert("end",
    ...), delete(0, "end"), get(i), curselection(), selection_set(i),
    selection_clear(), size()), así quien la usa no cambia.

    El texto de cada renglón se guarda también acá: un Treeview devuelve los
    valores convertidos ("007" vuelve como el número 7), y el nombre de un
    filtro tiene que volver exactamente como se escribió."""

    def __init__(self, master, height: int = 8, **kwargs):
        super().__init__(master, columns=("nombre",), show="", height=height,
                         selectmode="browse", **kwargs)
        self.column("nombre", anchor="w")
        self._textos = []
        estriar_treeview(self)
        resaltar_seleccion(self)

    def insert(self, index, *textos):
        if index not in ("end", len(self._textos)):
            raise ValueError("ListaElegible solo agrega al final")
        for texto in textos:
            n = len(self._textos)
            self._textos.append(texto)
            super().insert("", "end", iid=str(n), values=(texto,), tags=(tag_fila(n),))

    def delete(self, first, last=None):
        def _pos(i):
            return len(self._textos) - 1 if i == "end" else int(i)
        primero, ultimo = _pos(first), _pos(first if last is None else last)
        quedan = self._textos[:primero] + self._textos[ultimo + 1:]
        hijos = self.get_children()
        if hijos:
            super().delete(*hijos)
        self._textos = []
        self._filas_en_negrita = set()
        self.insert("end", *quedan)

    def get(self, first, last=None):
        return self._textos[int(first)]

    def size(self) -> int:
        return len(self._textos)

    def curselection(self) -> tuple:
        return tuple(sorted(int(i) for i in self.selection()))

    def selection_set(self, *items):
        super().selection_set(*[str(i) for i in items])
        if items:
            self.see(str(items[0]))

    def selection_clear(self, first=None, last=None):
        elegidas = self.selection()
        if elegidas:
            self.selection_remove(*elegidas)


def resaltar_seleccion_en(widget: tk.Misc) -> None:
    """resaltar_seleccion() en todas las grillas que haya adentro de widget."""
    if isinstance(widget, ttk.Treeview):
        resaltar_seleccion(widget)
    for hijo in widget.winfo_children():
        resaltar_seleccion_en(hijo)


def celda_texto(parent, texto: str, *, font, color: str, bg: str, anchor: str = "w") -> tk.Entry:
    """Celda de una grilla armada a mano (carrito, etc.) que SE PUEDE
    seleccionar con el mouse y copiar (Ctrl+C / clic derecho): un
    tk.Entry de solo lectura en vez de un tk.Label, que visualmente se
    ve idéntico pero sí permite arrastrar el mouse sobre el texto.
    """
    justify = {"w": "left", "e": "right", "center": "center"}.get(anchor, "left")
    entry = tk.Entry(parent, font=font, fg=color, bg=bg, readonlybackground=bg,
                      relief="flat", bd=0, justify=justify, highlightthickness=0)
    entry.insert(0, texto)
    entry.config(state="readonly")
    habilitar_menu_contextual(entry)
    return entry


def _seleccionar_todo(widget) -> None:
    try:
        if isinstance(widget, tk.Text):
            widget.tag_add("sel", "1.0", "end")
        else:
            widget.select_range(0, "end")
    except tk.TclError:
        pass


def habilitar_menu_contextual(widget) -> None:
    """Clic derecho con Cortar/Copiar/Pegar/Seleccionar todo sobre un
    Entry/Combobox/Text — Tkinter no lo agrega solo como sí hacen los
    controles nativos de Windows. Ctrl+C/Ctrl+V ya andan por default en
    estos widgets; esto suma la opción visible de clic derecho."""
    menu = tk.Menu(widget, tearoff=0)
    menu.add_command(label="Cortar", command=lambda: widget.event_generate("<<Cut>>"))
    menu.add_command(label="Copiar", command=lambda: widget.event_generate("<<Copy>>"))
    menu.add_command(label="Pegar", command=lambda: widget.event_generate("<<Paste>>"))
    menu.add_separator()
    menu.add_command(label="Seleccionar todo", command=lambda: _seleccionar_todo(widget))

    def _mostrar(event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    widget.bind("<Button-3>", _mostrar)


def _sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto))
                   if unicodedata.category(c) != "Mn").lower().strip()


def _columnas_de(tree: ttk.Treeview) -> list:
    try:
        return [str(c) for c in tree.tk.splitlist(tree.cget("columns"))]
    except Exception:
        return []


def _titulo_de_columna(tree: ttk.Treeview, columna: str) -> str:
    try:
        return str(tree.heading(columna).get("text", "") or columna)
    except Exception:
        return columna


def columna_de_codigo(tree: ttk.Treeview):
    """(índice, título) de la columna que tiene el código del producto, o
    (None, None) si esta grilla no muestra ninguno.

    Se busca por el id de la columna y, si no, por el título que se ve en
    pantalla. El título es texto NUESTRO (no de Windows), así que esto no
    es el mismo error que buscar "Index" en la salida de powercfg: acá no
    depende del idioma del sistema. El fallback existe para que una grilla
    nueva con otro id ("cod_producto", "barra") siga funcionando sola.
    """
    for indice, columna in enumerate(_columnas_de(tree)):
        if _sin_acentos(columna) in ("codigo", "cod", "cod_producto", "barra"):
            return indice, _titulo_de_columna(tree, columna)
    for indice, columna in enumerate(_columnas_de(tree)):
        if _sin_acentos(_titulo_de_columna(tree, columna)).startswith("codigo"):
            return indice, _titulo_de_columna(tree, columna)
    return None, None


def avisar_copiado(widget: tk.Misc, texto: str, ms: int = 1200) -> None:
    """Cartelito junto al puntero que dice QUÉ se copió y se va solo.

    Copiar al portapapeles no tiene ninguna señal en pantalla: sin esto
    uno no sabe si agarró el código, si agarró la fila entera o si no
    agarró nada, y lo termina pegando en otro lado para averiguarlo.
    """
    try:
        globo = tk.Toplevel(widget)
        globo.overrideredirect(True)
        try:
            globo.attributes("-topmost", True)
        except tk.TclError:
            pass   # en algunos entornos no existe; el cartel sirve igual
        colores = paleta_de(widget)
        tk.Label(globo, text=texto, bg=colores["accent"], fg=colores["on_accent"],
                 font=("Segoe UI", 10, "bold"), padx=10, pady=5).pack()
        globo.geometry(f"+{widget.winfo_pointerx() + 14}+{widget.winfo_pointery() + 14}")

        def _cerrar():
            try:
                if globo.winfo_exists():
                    globo.destroy()
            except tk.TclError:
                pass   # la ventana madre se cerró antes: no hay nada que hacer

        globo.after(ms, _cerrar)
    except Exception:
        pass   # un cartel que no se puede dibujar nunca puede romper la app


def habilitar_copiar_treeview(tree: ttk.Treeview) -> None:
    """Clic derecho sobre una grilla (Treeview) para copiar lo que se ve.

    Un ttk.Treeview no deja seleccionar texto letra por letra: no se puede
    pintar el código de un producto con el mouse y hacer Ctrl+C como en
    cualquier otro lado. Antes lo único que había era "copiar la fila
    entera", y pegar `7790001<TAB>YERBA PLAYADITO<TAB>$3500.00` donde hacía
    falta SOLO el código obliga a limpiarlo a mano cada vez.

    Ahora hay tres cosas, de lo más usado a lo menos:
      - Copiar código (también con Ctrl+C): el código solo, de todas las
        filas seleccionadas, una por línea.
      - Copiar esta celda: el valor exacto de la celda donde se hizo clic
        derecho, sirva para el nombre, el precio o lo que sea.
      - Copiar fila(s): lo que hacía antes, separado por tabulaciones para
        pegar en Excel.
    """
    ultimo_clic = {"columna": None}

    def _filas_elegidas():
        sel = list(tree.selection())
        if sel:
            return sel
        actual = tree.focus()
        return [actual] if actual else []

    def _valor(fila, indice):
        try:
            valores = tree.item(fila, "values")
        except tk.TclError:
            return None
        if indice is None or indice < 0 or indice >= len(valores):
            return None
        return str(valores[indice]).strip() or None

    def _al_portapapeles(texto: str, aviso: str):
        try:
            tree.clipboard_clear()
            tree.clipboard_append(texto)
        except tk.TclError:
            return
        avisar_copiado(tree, aviso)

    def _copiar_filas(event=None):
        filas = _filas_elegidas()
        if not filas:
            return "break"
        lineas = ["\t".join(str(v) for v in tree.item(f, "values")) for f in filas]
        _al_portapapeles("\n".join(lineas),
                          "Copiada la fila entera" if len(filas) == 1
                          else f"Copiadas {len(filas)} filas")
        return "break"

    def _copiar_codigo(event=None):
        indice, _titulo = columna_de_codigo(tree)
        filas = _filas_elegidas()
        if indice is None or not filas:
            # Esta grilla no muestra código (o no hay nada elegido): antes
            # que no hacer nada al apretar Ctrl+C, se copia la fila.
            return _copiar_filas()
        codigos = [c for c in (_valor(f, indice) for f in filas) if c]
        if not codigos:
            return "break"
        _al_portapapeles("\n".join(codigos),
                          f"Copiado: {codigos[0]}" if len(codigos) == 1
                          else f"Copiados {len(codigos)} códigos")
        return "break"

    def _copiar_celda():
        filas = _filas_elegidas()
        indice = ultimo_clic["columna"]
        if not filas or indice is None:
            return
        valor = _valor(filas[0], indice)
        if valor:
            _al_portapapeles(valor, f"Copiado: {valor}")

    menu = tk.Menu(tree, tearoff=0)
    menu.add_command(label="Copiar código        Ctrl+C", command=_copiar_codigo)
    menu.add_command(label="Copiar esta celda", command=_copiar_celda)
    menu.add_separator()
    menu.add_command(label="Copiar fila(s) seleccionada(s)", command=_copiar_filas)
    ITEM_CODIGO, ITEM_CELDA = 0, 1

    def _mostrar(event):
        fila = tree.identify_row(event.y)
        if fila and fila not in tree.selection():
            tree.selection_set(fila)
            tree.focus(fila)

        # Qué columna se clickeó: identify_column devuelve "#1", "#2"...
        # sobre las columnas de datos, y "#0" sobre la del árbol (que estas
        # grillas no usan, van con show="headings").
        ultimo_clic["columna"] = None
        try:
            cual = tree.identify_column(event.x)
            if cual and cual.startswith("#") and int(cual[1:]) > 0:
                ultimo_clic["columna"] = int(cual[1:]) - 1
        except (ValueError, tk.TclError):
            pass

        indice_codigo, _ = columna_de_codigo(tree)
        try:
            menu.entryconfig(ITEM_CODIGO,
                             state="normal" if (indice_codigo is not None and fila) else "disabled")
            columnas = _columnas_de(tree)
            if ultimo_clic["columna"] is not None and fila and ultimo_clic["columna"] < len(columnas):
                titulo = _titulo_de_columna(tree, columnas[ultimo_clic["columna"]])
                menu.entryconfig(ITEM_CELDA, state="normal",
                                 label=f"Copiar solo «{titulo}»")
            else:
                menu.entryconfig(ITEM_CELDA, state="disabled", label="Copiar esta celda")
        except tk.TclError:
            pass

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    tree.bind("<Button-3>", _mostrar)
    # Ctrl+C con la grilla enfocada: el atajo que uno ya tiene en los dedos.
    # Mayúscula incluida porque con Bloq Mayús Tk manda <Control-C>.
    tree.bind("<Control-c>", _copiar_codigo)
    tree.bind("<Control-C>", _copiar_codigo)


def habilitar_copiar_pegar_global(root: tk.Misc) -> None:
    """Recorre TODOS los widgets ya construidos de una ventana y les
    agrega los menús de arriba según el tipo — Entry/Combobox/Text
    reciben Cortar/Copiar/Pegar, los Treeview reciben Copiar fila.
    Se llama una sola vez, al final de armar cada ventana (o Toplevel).
    """
    def _recorrer(widget):
        clase = widget.winfo_class()
        if clase in ("TEntry", "Entry", "TCombobox"):
            habilitar_menu_contextual(widget)
        elif clase == "Text":
            habilitar_menu_contextual(widget)
        elif clase == "Treeview":
            habilitar_copiar_treeview(widget)
        for hijo in widget.winfo_children():
            _recorrer(hijo)

    _recorrer(root)


def abrir_dialogo_impresora(parent: tk.Misc) -> tk.Toplevel:
    """Diálogo para elegir a qué impresora de Windows van los tickets de
    venta. Se guarda en config.ini (portable, propio de cada instalación:
    Maestro y cada USB pueden apuntar a una impresora distinta) y queda
    ahí hasta que alguien lo vuelva a cambiar — no hay que elegirla en
    cada venta. Devuelve el Toplevel para que quien lo abra pueda, por
    ejemplo, atar la devolución del foco a su cierre."""
    from pos_core import config, ticket_printer

    PREDETERMINADA = "(Predeterminada de Windows)"

    # La config se lee ANTES de crear la ventana. Si config.ini está mal
    # formado, cargar_config lanza: hecho después, quedaba una ventanita
    # vacía con el teclado y el mouse capturados (grab_set) y la Caja de
    # atrás sin responder hasta que alguien la cerrara.
    try:
        actual = config.cargar_config().get("impresora", "nombre", fallback="")
    except Exception:
        actual = ""

    top = tk.Toplevel(parent)
    aplicar_tema(top)
    top.title("Configurar impresora de tickets")
    top.geometry("440x260")
    top.transient(parent)
    top.grab_set()

    ttk.Label(top, text="Impresora para los tickets de venta:", style="Header.TLabel"
              ).pack(anchor="w", padx=16, pady=(16, 6))

    impresoras = [PREDETERMINADA] + ticket_printer.listar_impresoras()
    seleccion = tk.StringVar(value=actual if actual in impresoras else PREDETERMINADA)
    combo = ttk.Combobox(top, textvariable=seleccion, values=impresoras, state="readonly", width=48)
    combo.pack(padx=16, fill="x")

    if len(impresoras) == 1:
        ttk.Label(top, text="No se detectó ninguna impresora instalada en este sistema (o no es "
                             "Windows): mientras tanto se va a usar la predeterminada.",
                  style="Muted.TLabel", wraplength=400, justify="left").pack(padx=16, pady=(8, 0), anchor="w")

    def _probar():
        from tkinter import messagebox
        texto = ("PRUEBA DE IMPRESION\nOTTER\n" + "-" * 32 +
                 "\nSi ve este texto, la\nimpresora quedo bien\nconfigurada.\n\n\n")
        elegida = seleccion.get()
        nombre = None if elegida == PREDETERMINADA else elegida
        enviado, detalle = ticket_printer.imprimir_ticket(texto, venta_uuid="prueba", nombre_impresora=nombre)
        if enviado:
            messagebox.showinfo("Prueba enviada", f"Se envió la prueba a: {detalle}")
        else:
            messagebox.showwarning("No se pudo imprimir",
                                    f"No se pudo enviar a esa impresora; se guardó como archivo:\n{detalle}")

    def _guardar():
        from tkinter import messagebox
        elegida = seleccion.get()
        # Se escribe SOLO la clave de impresora, sobre la config recién
        # releída: guardar el `cfg` cargado al abrir el diálogo pisaría
        # cualquier otro cambio hecho mientras esta ventana estuvo abierta
        # (por ejemplo el token de ARCA o el del bot de Telegram).
        try:
            config.actualizar_config_dict(
                {"impresora": {"nombre": "" if elegida == PREDETERMINADA else elegida}})
        except Exception as e:
            # Sin esto el botón "Guardar" no hacía nada y no decía nada.
            messagebox.showerror(
                "No se pudo guardar",
                f"No se pudo guardar la impresora: el archivo config.ini no se puede leer "
                f"({type(e).__name__}).\n\nAvisale a Matías. Mientras tanto la Caja sigue "
                f"vendiendo y los tickets se guardan en la carpeta 'tickets'.", parent=top)
            return
        messagebox.showinfo("Impresora configurada",
                             f"A partir de ahora los tickets se imprimen en:\n{elegida}\n\n"
                             f"Esto queda guardado — no hace falta elegirla de nuevo.")
        top.destroy()

    botones = ttk.Frame(top)
    botones.pack(fill="x", padx=16, pady=16, side="bottom")
    ttk.Button(botones, text="Imprimir prueba", command=_probar).pack(side="left")
    ttk.Button(botones, text="Cancelar", command=top.destroy).pack(side="right")
    ttk.Button(botones, text="Guardar", style="Accent.TButton", command=_guardar).pack(side="right", padx=6)

    return top


# ====================================================================== #
# Tamaño y posición de ventanas
#
# El problema real que resuelve esto: en la PC del cliente (pantalla de
# 1366x768) la ventana del Panel del Dueño pedía 760px de alto + la barra
# de título, y el resultado quedaba TAPADO por la barra de tareas de
# Windows — botones importantes de cada pestaña caían abajo del todo y no
# se podían tocar. Ahora ninguna ventana se pide más grande que el área
# realmente usable del escritorio.
# ====================================================================== #
def area_util_pantalla(root: tk.Misc) -> tuple:
    """(x, y, ancho, alto) del escritorio SIN la barra de tareas.

    En Windows se le pregunta al sistema por el "work area" real (que ya
    descuenta la barra de tareas, esté donde esté: abajo, arriba o al
    costado). Si eso falla — o no es Windows — se cae a la pantalla
    completa menos un margen prudente, que es peor pero nunca rompe.
    """
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        SPI_GETWORKAREA = 0x0030
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            ancho = rect.right - rect.left
            alto = rect.bottom - rect.top
            if ancho > 200 and alto > 200:      # sanidad: valores absurdos se descartan
                return (rect.left, rect.top, ancho, alto)
    except Exception:
        pass
    return (0, 0, root.winfo_screenwidth(), max(root.winfo_screenheight() - 48, 200))


def ajustar_ventana(root: tk.Misc, ancho: int, alto: int, *,
                    minimo: tuple = (860, 520), margen: int = 8) -> None:
    """Da a la ventana el tamaño pedido, pero nunca más que la pantalla.

    `ancho`/`alto` son el tamaño IDEAL (el que se veía bien en el equipo
    de desarrollo). Si el escritorio del cliente es más chico, se recorta
    a lo que entra y la ventana queda centrada dentro del área usable.

    `minimo` es hasta dónde se puede encoger antes de que la ventana deje
    de tener sentido; si ni eso entra, gana la pantalla — más vale una
    ventana apretada que una con los botones abajo de la barra de tareas.
    """
    x0, y0, area_ancho, area_alto = area_util_pantalla(root)

    ancho_final = min(ancho, area_ancho - margen * 2)
    alto_final = min(alto, area_alto - margen * 2)
    ancho_final = max(ancho_final, min(minimo[0], area_ancho))
    alto_final = max(alto_final, min(minimo[1], area_alto))

    x = x0 + max((area_ancho - ancho_final) // 2, 0)
    y = y0 + max((area_alto - alto_final) // 2, 0)
    root.geometry(f"{int(ancho_final)}x{int(alto_final)}+{int(x)}+{int(y)}")
    try:
        root.minsize(min(minimo[0], area_ancho), min(minimo[1], area_alto))
    except Exception:
        pass


def enlazar_rueda_mouse(canvas: tk.Canvas, widget: tk.Misc = None) -> None:
    """Hace que la rueda del mouse desplace ese canvas.

    Tk no lo trae de fábrica y además el evento es distinto según el
    sistema: Windows manda <MouseWheel> con un `delta`, y X11 (Linux, y
    los tests) manda Button-4/Button-5. Se atan los tres.

    Se ata con bind_all mientras el puntero está ENCIMA del área: si se
    atara al canvas nada más, la rueda no haría nada al estar el puntero
    sobre una fila (que es un widget hijo, no el canvas).
    """
    objetivo = widget or canvas

    def _scroll(event):
        if not canvas.winfo_exists():
            return
        if getattr(event, "num", None) == 4:
            canvas.yview_scroll(-2, "units")
        elif getattr(event, "num", None) == 5:
            canvas.yview_scroll(2, "units")
        elif getattr(event, "delta", 0):
            # En Windows delta es múltiplo de 120; en Mac es chico.
            pasos = -1 * int(event.delta / 120) if abs(event.delta) >= 120 else -1 * int(event.delta)
            canvas.yview_scroll(pasos * 2, "units")

    def _entrar(_e=None):
        canvas.bind_all("<MouseWheel>", _scroll)
        canvas.bind_all("<Button-4>", _scroll)
        canvas.bind_all("<Button-5>", _scroll)

    def _salir(_e=None):
        canvas.unbind_all("<MouseWheel>")
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")

    objetivo.bind("<Enter>", _entrar, add="+")
    objetivo.bind("<Leave>", _salir, add="+")
    canvas.bind("<Destroy>", _salir, add="+")


class MarcoDesplazable(ttk.Frame):
    """Contenedor con scroll vertical automático.

    Se usa para el contenido de cada pestaña del Panel del Dueño: si la
    pantalla del cliente es chica, en vez de que los controles de abajo
    queden fuera de alcance, aparece una barra a la derecha y se llega a
    todo. Si el contenido entra, la barra ni se muestra.

    El contenido va adentro de `.interior` (un ttk.Frame normal).
    """

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self._canvas = tk.Canvas(self, highlightthickness=0)
        pintar(self._canvas, bg="bg")
        self._vsb = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._on_scroll_set)

        self._canvas.pack(side="left", fill="both", expand=True)
        # La barra se empaqueta/despaqueta sola según haga falta (_on_scroll_set).
        self._barra_visible = False

        self.interior = ttk.Frame(self._canvas)
        self._ventana = self._canvas.create_window((0, 0), window=self.interior, anchor="nw")

        self._alto_aplicado = None
        self.interior.bind("<Configure>", self._on_interior)
        self._canvas.bind("<Configure>", self._on_canvas)
        enlazar_rueda_mouse(self._canvas, self)

    def _on_interior(self, _event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._ajustar_alto()

    def _on_canvas(self, event):
        # El contenido tiene que ocupar TODO el ancho del canvas: si no,
        # cualquier hijo empaquetado con fill="x" se queda del ancho de su
        # propio contenido y la pestaña se ve angosta y desalineada.
        self._canvas.itemconfigure(self._ventana, width=event.width)
        self._ajustar_alto()

    def _ajustar_alto(self):
        """El contenido ocupa, como mínimo, todo el alto visible.

        Sin esto, meter una pestaña adentro de un canvas le sacaría el
        `expand=True` a sus hijos: una lista que hoy crece hasta el fondo
        de la ventana pasaría a quedarse de su alto natural, con un
        hueco vacío abajo en cualquier pantalla grande. Forzando el alto
        de la ventana del canvas al mayor entre "lo que el contenido
        pide" y "lo que se ve", en pantallas grandes todo sigue
        expandiéndose igual que antes, y en pantallas chicas aparece la
        barra y se llega a todo.
        """
        if not self._canvas.winfo_exists():
            return
        natural = self.interior.winfo_reqheight()
        visible = self._canvas.winfo_height()
        alto = max(natural, visible)
        # Sin este guard, cambiar el alto vuelve a disparar <Configure>
        # del interior y se entra en un bucle de redibujado.
        if alto != self._alto_aplicado:
            self._alto_aplicado = alto
            self._canvas.itemconfigure(self._ventana, height=alto)

    def _on_scroll_set(self, primero, ultimo):
        hace_falta = not (float(primero) <= 0.0 and float(ultimo) >= 1.0)
        if hace_falta and not self._barra_visible:
            self._vsb.pack(side="right", fill="y")
            self._barra_visible = True
        elif not hace_falta and self._barra_visible:
            self._vsb.pack_forget()
            self._barra_visible = False
        self._vsb.set(primero, ultimo)

    def ver_widget(self, widget: tk.Misc) -> None:
        """Desplaza lo justo para que `widget` quede a la vista."""
        try:
            if not (widget.winfo_exists() and self._canvas.winfo_exists()):
                return
            self._canvas.update_idletasks()
            alto_total = max(self.interior.winfo_height(), 1)
            arriba = widget.winfo_rooty() - self.interior.winfo_rooty()
            abajo = arriba + widget.winfo_height()
            vista_alto = self._canvas.winfo_height()
            vista_arriba = self._canvas.canvasy(0)
            vista_abajo = vista_arriba + vista_alto
            if arriba < vista_arriba:
                self._canvas.yview_moveto(max(arriba - 8, 0) / alto_total)
            elif abajo > vista_abajo:
                self._canvas.yview_moveto(max(abajo - vista_alto + 8, 0) / alto_total)
        except Exception:
            pass   # que no se vea perfecto nunca puede romper la pantalla


def buscar_con_pausa(widget: tk.Misc, entrada: tk.Misc, accion, espera_ms: int = 250):
    """Ata un buscador que espera a que el usuario TERMINE de escribir.

    Sin esto, cada tecla dispara la búsqueda y el redibujado de la lista
    entera: con el catálogo real (4.587 productos) eso son ~67 ms por
    letra, y escribir "COCA COLA" se siente pegajoso, como si la máquina
    no diera abasto. Con una pausa de 250 ms se busca UNA sola vez, al
    terminar la palabra, y la escritura va fluida.

    Se cancela el temporizador anterior en cada tecla, así que solo corre
    la búsqueda de lo último que se escribió.
    """
    estado = {"pendiente": None}

    def _al_teclear(_event=None):
        if estado["pendiente"] is not None:
            try:
                widget.after_cancel(estado["pendiente"])
            except Exception:
                pass
        estado["pendiente"] = widget.after(espera_ms, _correr)

    def _correr():
        estado["pendiente"] = None
        if widget.winfo_exists():
            accion()

    def _ahora(_event=None):
        """Enter no espera: si ya apretó Enter, quiere el resultado ya."""
        if estado["pendiente"] is not None:
            try:
                widget.after_cancel(estado["pendiente"])
            except Exception:
                pass
            estado["pendiente"] = None
        _correr()

    entrada.bind("<KeyRelease>", _al_teclear, add="+")
    entrada.bind("<Return>", _ahora, add="+")
    # Se devuelven los dos handlers para poder probar la lógica de la
    # pausa sin depender de que el entorno de tests entregue eventos de
    # teclado reales (Xvfb no entrega <KeyRelease>).
    return {"al_teclear": _al_teclear, "ahora": _ahora}


def agregar_scroll_vertical(tree: tk.Misc) -> ttk.Scrollbar:
    """Le pone barra de scroll vertical a un Treeview ya creado y empaquetado.

    Los Treeview de Tk se desplazan con la rueda y las flechas, pero sin
    barra visible no hay nada que le diga al dueño que la lista sigue
    para abajo: con 4.587 productos, ver 8 y creer que son todos es un
    problema de verdad. La barra se ata al mismo padre, a la derecha.

    Devuelve la barra (normalmente no hace falta guardarla).
    """
    padre = tree.master
    barra = ttk.Scrollbar(padre, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=barra.set)

    # Se reempaqueta el árbol para que la barra quede al costado y no
    # encima: el orden de pack importa, y el Treeview ya venía empaquetado
    # ocupando todo el ancho.
    try:
        info = tree.pack_info()
        relleno_y = info.get("pady", 0)
        tree.pack_forget()
        barra.pack(side="right", fill="y", pady=relleno_y)
        tree.pack(side="left", fill="both", expand=True, pady=relleno_y)
    except Exception:
        # Si por lo que sea no estaba empaquetado con pack, se deja la
        # lista como estaba: perder la barra es mucho mejor que romper
        # la pantalla entera.
        barra.destroy()
        return None
    return barra

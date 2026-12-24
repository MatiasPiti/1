"""Tema visual compartido por las 5 apps: minimalista, con acentos de
color, pensado para verse bien tanto en la Caja como en el Panel del
Dueño. Un solo lugar para no repetir estilos en cada app.

Uso: `from apps.theme import aplicar_tema; aplicar_tema(self)` como
primera línea del __init__ de la ventana principal.
"""

import os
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
}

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


def aplicar_tema(root: tk.Misc) -> ttk.Style:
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


def estriar_treeview(tree: ttk.Treeview) -> None:
    """Colores alternados por fila (ttk no lo hace solo)."""
    tree.tag_configure("odd", background=COLORS["stripe"])
    tree.tag_configure("even", background=COLORS["surface"])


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
        tk.Label(globo, text=texto, bg=COLORS["accent"], fg="white",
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
        self._canvas = tk.Canvas(self, bg=COLORS["bg"], highlightthickness=0)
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

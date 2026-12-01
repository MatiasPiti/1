"""Carrito de la Caja: grilla, edición de cantidad y manejo por teclado.

Lo comparten la Caja Maestra (apps/master_caja) y la Caja del USB de
emergencia (apps/usb_caja), que son gemelas en todo lo que hace al cobro.
Está acá y no duplicado en cada una para que no se separen con el tiempo:
si mañana se corrige algo del carrito, se corrige en los dos lados a la
vez (el mismo criterio por el que CODIGO_SIN_BARRA vive en pos_core).

Qué aporta:

- La grilla del carrito, armada a mano con Labels porque un Treeview no
  deja poner en negrita una sola columna de la fila (el nombre y el
  subtotal tienen que leerse desde el otro lado del mostrador).
- Edición de la CANTIDAD en el lugar: se toca la celda (o se para en la
  línea con las flechas y se aprieta Enter), se borra lo que hay y se
  escribe la cantidad nueva. Evita tener que escanear diez veces el mismo
  producto.
- Manejo por teclado de toda la pantalla: la caja se tiene que poder usar
  sin mouse. Tres zonas (buscador, resultados y carrito); las flechas se
  mueven dentro de la zona y saltan a la siguiente al llegar al borde, y
  Enter siempre confirma la acción de la zona donde uno está parado.
- Varias ventas abiertas a la vez, en pestañas arriba del carrito (F6 abre
  otra, F7 pasa de una a otra). Ver "Pestañas", más abajo.

Quien lo use tiene que aportar: self.buscador, self.resultados, y los
métodos _on_buscar(), _abrir_historial(), _configurar_impresora() y
_usuario_origen(); llamar a _init_carrito() antes de armar la pantalla, y
armarla con _armar_pie(), _armar_pestanas_de_venta() y
_armar_grilla_carrito().
"""

import itertools
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from apps.theme import COLORS, celda_texto, enlazar_rueda_mouse
# El módulo entero también: area_util_pantalla se busca en el momento (las
# pruebas la reemplazan para simular la pantalla del local).
from apps import theme

# Color del código y del precio unitario en las filas del carrito. Para
# cambiarlo, alcanza con este valor (después hay que recompilar la Caja).
AZUL_FILAS = "#1D4ED8"

# Tamaños de letra de las dos Cajas (la del local y la del pendrive), todos
# acá. Grandes a propósito: la pantalla se lee desde el teclado y desde el
# otro lado del mostrador, también por gente que ve poco. Si se agrandan más,
# tests/test_caja_legible.py avisa si el total o los botones de cobrar dejan
# de entrar en la pantalla del local (1366x768).
LETRA = "Segoe UI"
LETRA_BUSCADOR = (LETRA, 15)
LETRA_RESULTADOS = (LETRA, 12)
ALTO_FILA_RESULTADOS = 32
LETRA_ENCABEZADO_CARRITO = (LETRA, 11, "bold")
LETRA_TOTAL_TITULO = (LETRA, 13, "bold")
LETRA_TOTAL = (LETRA, 34, "bold")
LETRA_BOTON = (LETRA, 12)
LETRA_BOTON_FUERTE = (LETRA, 12, "bold")
LETRA_AYUDA = (LETRA, 10)
LETRA_PESTANA = (LETRA, 12, "bold")
MEDIOS_DE_PAGO = ["EFECTIVO", "TARJETA", "TRANSFERENCIA", "MIXTO"]

# Clave única de cada venta abierta (pestaña), ver CarritoTecladoMixin._venta_vacia.
_CLAVES_DE_VENTA = itertools.count(1)

from pos_core import audit
from pos_core.precios import leer_numero


def pedir_importe(parent, titulo: str = "Artículo sin código", texto: str = "Importe a cobrar:"):
    """El importe de un artículo sin código, leído a la argentina: "1.500"
    es mil quinientos y "1.500,50" lleva centavos. simpledialog.askfloat lo
    leía 1,5 y se cobraban $ 1,50. None si el cajero cancela."""
    escrito = ""
    while True:
        respuesta = simpledialog.askstring(titulo, texto, parent=parent, initialvalue=escrito)
        if respuesta is None:
            return None
        importe = leer_numero(respuesta)
        if importe is not None and importe >= 0.01:
            return round(importe, 2)
        messagebox.showwarning(titulo, "Escribí el importe con números: 1500, 1.500 o 1.500,50.", parent=parent)
        escrito = respuesta


class CarritoTecladoMixin:

    # ------------------------------------------------------------------ #
    # Pantalla: letra grande y la barra de cobro (las dos Cajas)
    # ------------------------------------------------------------------ #
    def _preparar_pantalla_de_caja(self):
        """Los estilos con letra grande de la Caja.

        Son estilos propios ("Caja.*") y no los de siempre a propósito: los
        de siempre los usa también el Panel del Dueño, y ahí la letra grande
        no entra en las pestañas. Se llama después de aplicar_tema().
        """
        estilo = ttk.Style(self)
        estilo.configure("Caja.TButton", font=LETRA_BOTON, padding=(14, 8))
        estilo.configure("Caja.Fuerte.TButton", font=LETRA_BOTON_FUERTE, padding=(14, 8))
        estilo.configure("Caja.Accent.TButton", font=LETRA_BOTON_FUERTE, padding=(18, 8))
        estilo.configure("Caja.Treeview", font=LETRA_RESULTADOS, rowheight=ALTO_FILA_RESULTADOS)
        estilo.configure("Caja.Treeview.Heading", font=(LETRA, 11, "bold"))
        estilo.configure("Caja.TLabel", font=LETRA_BOTON, background=COLORS["surface"])
        estilo.configure("Caja.Muted.TLabel", font=LETRA_AYUDA)
        # La lista que se despliega al elegir el medio de pago.
        self.option_add("*TCombobox*Listbox.font", LETRA_BOTON)

    def _maximizar(self):
        """Abre maximizada: con la letra grande, en la pantalla del local
        (1366x768) cada centímetro cuenta, y sin maximizar la parte de abajo
        quedaba detrás de la barra de tareas. Se llama al final del __init__,
        DESPUÉS de ajustar_ventana, que deja el tamaño para cuando se la
        achica. En Linux no existe "zoomed" (las pruebas): queda como estaba.
        """
        try:
            self.state("zoomed")
        except tk.TclError:
            pass

    def _armar_pie(self, botones_cobro: list, ayuda: str):
        """Abajo de todo: la barra con el total y los botones de cobrar, y la
        línea de ayuda del teclado.

        Se arma ANTES que el resto de la pantalla, a propósito: con pack, lo
        que se arma primero tiene su lugar asegurado y lo que se arma después
        se achica si no entra. Antes esta barra se armaba al final, y con la
        ventana del tamaño que toma en el local (1366x768) el TOTAL A PAGAR
        salía cortado por la mitad. Ahora lo que se achica es el carrito, que
        tiene barra para moverse.

        `botones_cobro`: [(texto, comando, estilo), ...] para la fila de
        arriba. Abajo van siempre el medio de pago y "Quitar línea".
        """
        self.lbl_ayuda = ttk.Label(self, style="Caja.Muted.TLabel", text=ayuda)
        self.lbl_ayuda.pack(side="bottom", fill="x", padx=16, pady=(0, 6))
        # Si no entra en una línea (la ventana sin maximizar), que siga abajo
        # en vez de cortarse.
        self.lbl_ayuda.bind("<Configure>",
                            lambda e: self.lbl_ayuda.configure(wraplength=max(e.width - 4, 200)))

        pie = ttk.Frame(self, padding=(16, 10), style="Card.TFrame")
        pie.pack(side="bottom", fill="x")

        total_box = tk.Frame(pie, bg=COLORS["accent"])
        total_box.pack(side="left")
        tk.Label(total_box, text="TOTAL A PAGAR", bg=COLORS["accent"], fg="white",
                 font=LETRA_TOTAL_TITULO).pack(anchor="w", padx=20, pady=(8, 0))
        self.lbl_total = tk.Label(total_box, text="$0.00", bg=COLORS["accent"], fg="white",
                                  font=LETRA_TOTAL)
        self.lbl_total.pack(anchor="w", padx=20, pady=(0, 8))

        # A la derecha, en dos filas: arriba cobrar, abajo el medio de pago y
        # "Quitar línea". En una sola fila no entran con la letra grande.
        acciones = ttk.Frame(pie, style="Card.TFrame")
        acciones.pack(side="right")
        fila_cobro = ttk.Frame(acciones, style="Card.TFrame")
        fila_cobro.pack(side="top", anchor="e")
        self.botones_cobro = []
        for texto, comando, estilo in botones_cobro:
            boton = ttk.Button(fila_cobro, text=texto, style=estilo, command=comando)
            boton.pack(side="left", padx=(8, 0))
            self.botones_cobro.append(boton)

        fila_otros = ttk.Frame(acciones, style="Card.TFrame")
        fila_otros.pack(side="top", fill="x", pady=(10, 0))
        self.boton_quitar = ttk.Button(fila_otros, text="Quitar línea (Supr)", style="Caja.TButton",
                                       command=self._quitar_linea)
        self.boton_quitar.pack(side="right", padx=(12, 0))
        ttk.Label(fila_otros, text="Pago:", style="Caja.TLabel").pack(side="left", padx=(8, 6))
        self.metodo_pago = ttk.Combobox(fila_otros, values=MEDIOS_DE_PAGO, state="readonly",
                                        width=15, font=LETRA_BOTON)
        self.metodo_pago.set("EFECTIVO")
        self.metodo_pago.pack(side="left")

    # ------------------------------------------------------------------ #
    # Estado inicial (llamar desde el __init__ de la ventana)
    # ------------------------------------------------------------------ #
    def _init_carrito(self):
        # Cada línea lleva un id propio ("_id") y TODO se referencia por ese
        # id, nunca por el código del producto. El motivo: el código NO es
        # único dentro del carrito — todos los "artículo sin código" usan el
        # mismo código reservado, y son líneas distintas a propósito (dos
        # caramelos de precio distinto). Cuando esto se manejaba por código,
        # quitar uno de esos artículos borraba TODOS los sueltos del ticket
        # y se cobraba de menos sin que nadie lo notara.
        self.carrito = []          # list[{_id,codigo,nombre,cantidad,precio_unitario}]
        self.carrito_seleccionado = None   # el _id de la línea elegida
        self.zona = "buscador"     # "buscador" | "resultados" | "carrito"
        self._editor_cantidad = None
        self._editor_linea_id = None
        # Los ids no vuelven a 1 después de cobrar: con varias ventas abiertas
        # a la vez (pestañas), así no se repiten nunca entre una y otra.
        if getattr(self, "_proximo_id_linea", None) is None:
            self._proximo_id_linea = 1
        # Varias ventas a la vez (ver "Pestañas" más abajo). La activa vive en
        # self.carrito / self.carrito_seleccionado / self.metodo_pago, como
        # siempre; las demás esperan guardadas en self._ventas.
        if getattr(self, "_ventas", None) is None:
            self._venta_activa = self._venta_vacia(numero=1)
            self._ventas = [self._venta_activa]
        else:
            # Se acaba de cobrar la activa: que su copia guardada no siga
            # apuntando a las líneas ya cobradas (volver a esta pestaña nunca
            # puede traerlas de vuelta y cobrarlas otra vez).
            self._venta_activa["carrito"] = self.carrito
            self._venta_activa["seleccionado"] = None

    def _confirmar_edicion_pendiente(self):
        """Si quedó un campo de cantidad abierto, lo confirma AHORA.

        Se llama antes de cobrar. El caso real: el cajero escribe la
        cantidad nueva y va directo al botón COBRAR sin apretar Enter. Que
        el valor tecleado se aplique dependería del orden en que Tk entrega
        el FocusOut del campo y el clic del botón; en vez de confiar en ese
        orden, se cierra la edición explícitamente y se cobra siempre con
        lo que el cajero dejó escrito.
        """
        if self._editor_cantidad is not None:
            self._confirmar_cantidad(self._editor_linea_id, self._editor_cantidad.get())

    # ------------------------------------------------------------------ #
    # Cobrar una sola vez
    # ------------------------------------------------------------------ #
    def _cobro_unico(self, cobrar):
        """Corre `cobrar` (registra la venta, imprime y muestra el cartel)
        y, mientras no termine, ignora cualquier otro pedido de cobro.

        El carrito de una venta sigue cargado hasta que se cierra el cartel
        de "Venta cobrada". Si en ese rato se atiende un segundo F5/F12 —una
        tecla apretada dos veces, o apretada de nuevo porque la pantalla
        quedó quieta mientras contestaba ARCA— la misma venta se registraba
        otra vez: dos tickets, dos descuentos de stock y, con F12, dos
        facturas. La caja no cobraba dos veces al cliente, pero el arqueo no
        cerraba y la factura de más solo se anula con una nota de crédito.

        La marca se baja SIEMPRE (finally): si quedara puesta por un error,
        la caja no cobraría más, que es peor que cualquier otra cosa.
        """
        if getattr(self, "_cobro_en_curso", False):
            return
        self._cobro_en_curso = True
        try:
            cobrar()
        finally:
            self._cobro_en_curso = False

    def _preguntar_imprimir(self, titulo: str, mensaje: str) -> bool:
        """El cartel de "Venta cobrada", que además pregunta si se imprime el
        ticket. Devuelve True si el cajero eligió imprimir.

        Es UN solo cartel (el de siempre, con una pregunta más) para no sumarle
        un paso a cada venta. Se maneja con teclado, como toda la Caja:
        flechas izquierda/derecha para elegir, Enter para confirmar, S o N
        directo, y Esc es "no".

        Arranca marcado en NO a propósito: si el cajero escanea el producto
        siguiente con el cartel todavía abierto, el lector manda números y un
        Enter, y ese Enter no puede gastar papel. Si el cliente pide el ticket
        después, se reimprime desde "Historial de hoy".

        Los botones se ven SIEMPRE, sea cual sea el largo del mensaje. El cartel
        es modal: si los botones quedan fuera de la pantalla, la Caja no
        responde a ningún clic y parece trabada. Pasó (Leo, 1/12/2026): con el
        catálogo en stock 0 cada producto le sumaba un renglón de "Stock
        insuficiente" y pasados los 10 productos los botones quedaban debajo de
        la barra de tareas. Por eso la pregunta y los botones se arman ANTES que
        el mensaje (con pack, lo último es lo que se achica) y el cartel se
        recorta al alto de la pantalla: si un mensaje no entra, lo que se corta
        es el final del mensaje, nunca los botones.
        """
        ventana = tk.Toplevel(self)
        ventana.title(titulo)
        ventana.transient(self)
        ventana.resizable(False, False)
        ventana.configure(bg=COLORS["surface"])
        marco = tk.Frame(ventana, bg=COLORS["surface"], padx=24, pady=18)
        marco.pack(fill="both", expand=True)
        tk.Label(marco, text=titulo, font=(LETRA, 16, "bold"), bg=COLORS["surface"],
                 fg=COLORS["text"]).pack(side="top", anchor="w")
        # De abajo hacia arriba y antes que el mensaje: la ayuda, los botones y
        # la pregunta tienen su lugar asegurado (ver el docstring).
        tk.Label(marco, text="←  →  elegir   ·   Enter confirmar   ·   S sí   ·   N o Esc no",
                 font=LETRA_AYUDA, bg=COLORS["surface"], fg=COLORS["muted"]
                 ).pack(side="bottom", anchor="w")
        fila = tk.Frame(marco, bg=COLORS["surface"])
        fila.pack(side="bottom", fill="x", pady=(12, 6))
        tk.Label(marco, text="¿Imprimir el ticket?", font=(LETRA, 18, "bold"),
                 bg=COLORS["surface"], fg=COLORS["text"]).pack(side="bottom", anchor="w")
        # El mensaje, último: si no entra, se corta su final (anclado arriba).
        tk.Label(marco, text=mensaje, font=(LETRA, 12), bg=COLORS["surface"], fg=COLORS["text"],
                 justify="left", wraplength=620, anchor="nw"
                 ).pack(side="top", anchor="w", fill="both", expand=True, pady=(6, 14))

        opciones = [(False, "NO  (N)"), (True, "SÍ, IMPRIMIR  (S)")]
        botones = []
        estado = {"marcado": 0, "elegido": False}

        def pintar():
            for i, b in enumerate(botones):
                if i == estado["marcado"]:
                    b.config(bg=COLORS["accent"], fg="white", relief="solid", bd=3)
                else:
                    b.config(bg=COLORS["stripe"], fg=COLORS["text"], relief="flat", bd=3)

        def marcar(i):
            estado["marcado"] = i
            pintar()
            return "break"

        def elegir(valor):
            estado["elegido"] = valor
            ventana.destroy()
            return "break"

        for i, (valor, texto) in enumerate(opciones):
            b = tk.Label(fila, text=texto, font=(LETRA, 16, "bold"), padx=26, pady=12,
                         cursor="hand2")
            b.pack(side="left", padx=(0, 14))
            b.bind("<Button-1>", lambda e, v=valor: elegir(v))
            botones.append(b)
        pintar()

        for tecla in ("<Left>", "<Up>"):
            ventana.bind(tecla, lambda e: marcar(0))
        for tecla in ("<Right>", "<Down>"):
            ventana.bind(tecla, lambda e: marcar(1))
        for tecla in ("<Return>", "<KP_Enter>"):
            ventana.bind(tecla, lambda e: elegir(opciones[estado["marcado"]][0]))
        for tecla in ("<s>", "<S>"):
            ventana.bind(tecla, lambda e: elegir(True))
        for tecla in ("<n>", "<N>", "<Escape>"):
            ventana.bind(tecla, lambda e: elegir(False))
        ventana.protocol("WM_DELETE_WINDOW", lambda: elegir(False))

        self._ubicar_cartel_en_pantalla(ventana)
        try:
            ventana.grab_set()
        except tk.TclError:
            pass    # sin grab el cartel anda igual; no puede trabar la Caja
        ventana.focus_force()
        self.wait_window(ventana)
        return estado["elegido"]

    # Lo que Windows le suma a un cartel por fuera de lo que mide Tk: la barra
    # de título (31 px al 100 %, 39 al 125 %) y el borde de abajo.
    _MARCO_CARTEL = 48

    def _ubicar_cartel_en_pantalla(self, ventana):
        """Pone el cartel centrado sobre la Caja, pero siempre ENTERO adentro
        de lo que se ve de la pantalla (sin la barra de tareas). Si mide más
        que eso se le recorta el alto, y lo que se achica es el final del
        mensaje, no los botones (ver _preguntar_imprimir). Ante cualquier
        error queda donde quedaba antes: ubicar el cartel no puede impedir
        cobrar."""
        ventana.update_idletasks()
        ancho, alto = ventana.winfo_reqwidth(), ventana.winfo_reqheight()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - ancho) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - alto) // 3)
        try:
            x0, y0, ancho_area, alto_area = theme.area_util_pantalla(self)
            alto = min(alto, max(alto_area - self._MARCO_CARTEL, 200))
            y = max(y0, min(y, y0 + alto_area - self._MARCO_CARTEL - alto))
            x = max(x0, min(x, x0 + ancho_area - ancho))
            ventana.geometry(f"{ancho}x{alto}+{x}+{y}")
        except Exception:
            ventana.geometry(f"+{x}+{y}")

    def _carrito_cobrado(self):
        """La venta ya quedó registrada: se vacía el carrito y se vuelve al
        buscador. Se llama desde un `finally`, así que corre aunque falle la
        impresión o el cartel: un carrito que queda cargado después de
        cobrar es una venta que se puede registrar de nuevo con un F5."""
        self._init_carrito()
        self._refrescar_grilla_carrito()
        self.buscador.delete(0, "end")
        self._ir_a_buscador()

    def _nueva_linea(self, codigo: str, nombre: str, precio: float, cantidad: int = 1) -> dict:
        linea = {"_id": self._proximo_id_linea, "codigo": codigo, "nombre": nombre,
                 "cantidad": cantidad, "precio_unitario": precio}
        self._proximo_id_linea += 1
        return linea

    def _linea(self, linea_id):
        return next((i for i in self.carrito if i.get("_id") == linea_id), None)

    def _asegurar_ids(self):
        """Le pone "_id" a cualquier línea del carrito que no lo tenga.

        Toda línea creada acá nace con su id (ver _nueva_linea), pero el
        carrito es una lista pública: la arma también quien restaura un
        ticket pendiente o quien escriba código nuevo mañana. Si una línea
        llegara sin id, la grilla se caía con KeyError en pleno cobro y la
        caja quedaba trabada con el cliente adelante. Antes que eso,
        completamos el id que falta y seguimos vendiendo.
        """
        for linea in self.carrito:
            if not linea.get("_id"):
                linea["_id"] = self._proximo_id_linea
                self._proximo_id_linea += 1

    # ------------------------------------------------------------------ #
    # Grilla del carrito
    # ------------------------------------------------------------------ #
    def _armar_grilla_carrito(self, parent):
        contenedor = tk.Frame(parent, bg=COLORS["surface"])
        contenedor.pack(fill="both", expand=True, pady=(0, 4))

        canvas = tk.Canvas(contenedor, bg=COLORS["surface"], highlightthickness=1,
                            highlightbackground=COLORS["border"])
        # Barra ancha a propósito: en el mostrador se agarra con el mouse
        # a las apuradas, y una barra fina de 10px es difícil de pegarle.
        vsb = tk.Scrollbar(contenedor, orient="vertical", command=canvas.yview, width=18)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.carrito_canvas = canvas
        self.carrito_grid = tk.Frame(canvas, bg=COLORS["surface"], takefocus=True)
        self._ventana_grid = canvas.create_window((0, 0), window=self.carrito_grid, anchor="nw")
        self.carrito_grid.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        # La grilla tiene que ocupar todo el ancho del canvas; si no, las
        # columnas quedan apretadas a la izquierda con un hueco blanco al
        # costado y el SUBTOTAL no se lee desde el otro lado del mostrador.
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(self._ventana_grid, width=e.width))
        self.carrito_grid.grid_columnconfigure(1, weight=1)
        enlazar_rueda_mouse(canvas, contenedor)

        encabezados = [("CÓDIGO", "w"), ("PRODUCTO", "w"), ("CANT.", "center"),
                        ("P. UNIT.", "e"), ("SUBTOTAL", "e")]
        for col, (texto, anchor) in enumerate(encabezados):
            tk.Label(self.carrito_grid, text=texto, bg=COLORS["accent"], fg="white",
                     font=LETRA_ENCABEZADO_CARRITO, padx=10, pady=8, anchor=anchor
                     ).grid(row=0, column=col, sticky="nsew")

    # Cómo se dibuja el carrito, y por qué así:
    #
    # Antes, cada refresco destruía TODAS las celdas y las volvía a crear.
    # Con un ticket de 30 líneas eso son 150 widgets destruidos y 150
    # creados por cada tecla: 61 ms por escaneo y 103 ms por flecha, que
    # es exactamente la sensación de "la caja va pegajosa".
    #
    # Ahora se reusan las celdas que ya existen y solo se toca lo que
    # cambió: mover la selección pasa a ser cambiar el color de dos filas.
    # OJO: esto es solo dibujo. La plata sale siempre de `self.carrito` y
    # el total se recalcula acá de cero en cada pasada, así que un error
    # de dibujo no puede hacer que se cobre distinto.
    # El precio por unidad va grande y en negrita para que se lea (pedido de
    # Matías, 23/11/2026), pero el subtotal sigue siendo el más grande de la
    # fila (18 contra 15) y de otro color: es el que se cobra, y no se tienen
    # que confundir. Si se agranda uno, que el otro siga por encima
    # (tests/test_caja_legible.py lo controla).
    _COLUMNAS_CARRITO = (
        (LETRA, 12), (LETRA, 15, "bold"), (LETRA, 14, "bold"),
        (LETRA, 15, "bold"), (LETRA, 18, "bold"),
    )
    # Ancho de cada columna, en letras; el nombre se queda con todo lo que
    # sobra. Sin esto cada celda pedía 20 letras (lo que trae Tk de fábrica):
    # las columnas de números se comían el lugar del nombre ("FIDEOS
    # MATARAZZO TIRAI", "SERENISIMA LECHE ENTER"), y con la letra más grande
    # se lo comían todavía más. Los de plata entran con siete cifras y centavos.
    _ANCHOS_CARRITO = (14, 10, 4, 11, 12)

    def _textos_de_linea(self, item, subtotal):
        return (item["codigo"], item["nombre"].upper(), str(item["cantidad"]),
                f"${item['precio_unitario']:.2f}", f"${subtotal:.2f}")

    def _escribir_celda(self, celda, texto):
        # `celda` es un tk.Entry de solo lectura (ver celda_texto en
        # apps/theme.py): no tiene la opción "text" de un Label, así que
        # config(text=...) no hace nada (o tira TclError según la versión
        # de Tk) y la celda queda en blanco para siempre. Hay que abrirla,
        # reescribirla y volver a cerrarla.
        celda.config(state="normal")
        celda.delete(0, "end")
        celda.insert(0, texto)
        celda.config(state="readonly")

    def _crear_fila_carrito(self, item, bg):
        # El código y el precio unitario iban en gris (COLORS["muted"]), y en la
        # fila rayada y en la seleccionada se confundían con el fondo: contraste
        # 4,3 y 3,9. Con AZUL_FILAS quedan en 6,0 y 5,4 y se leen de lejos.
        colores = (AZUL_FILAS, COLORS["text"], COLORS["text"],
                   AZUL_FILAS, COLORS["accent"])
        anclas = ("w", "w", "center", "e", "e")
        widgets = []
        for col in range(5):
            celda = celda_texto(self.carrito_grid, "", font=self._COLUMNAS_CARRITO[col],
                                 color=colores[col], bg=bg, anchor=anclas[col])
            celda.config(width=self._ANCHOS_CARRITO[col])
            celda.bind("<Button-1>", lambda e, i=item["_id"]: self._seleccionar_linea(i), add="+")
            if col == 2:
                # La columna CANT. se edita tocándola.
                celda.config(cursor="xterm")
                celda.bind("<Button-1>", lambda e, i=item["_id"]: self._editar_cantidad(i), add="+")
            widgets.append(celda)
        return widgets

    def _refrescar_grilla_carrito(self, mostrar_linea_id=None):
        """Redibuja el carrito. `mostrar_linea_id` es la línea que hay que
        dejar A LA VISTA aunque no sea la seleccionada: es el caso del
        escaneo, que agrega abajo del todo sin mover la selección."""
        self._asegurar_ids()
        if self._editor_cantidad is not None:
            # Se está editando una cantidad: redibujar ahora destruiría el
            # campo con lo que el cajero está tecleando.
            return sum(i["cantidad"] * i["precio_unitario"] for i in self.carrito)

        if not hasattr(self, "_filas_carrito"):
            self._filas_carrito = {}

        # 1) Sacar de la pantalla las líneas que ya no están en el carrito.
        ids_vigentes = {i["_id"] for i in self.carrito}
        for linea_id in list(self._filas_carrito):
            if linea_id not in ids_vigentes:
                for w in self._filas_carrito[linea_id]["widgets"]:
                    w.destroy()
                del self._filas_carrito[linea_id]

        total = 0.0
        celda_de_la_seleccionada = None
        celda_a_mostrar = None
        for fila, item in enumerate(self.carrito, start=1):
            subtotal = item["cantidad"] * item["precio_unitario"]
            total += subtotal
            seleccionada = item.get("_id") == self.carrito_seleccionado
            bg = COLORS["accent_light"] if seleccionada else (
                COLORS["stripe"] if fila % 2 == 0 else COLORS["surface"])
            textos = self._textos_de_linea(item, subtotal)

            estado = self._filas_carrito.get(item["_id"])
            if estado is None:
                estado = {"widgets": self._crear_fila_carrito(item, bg),
                          "textos": None, "bg": None, "fila": None}
                self._filas_carrito[item["_id"]] = estado

            if estado["fila"] != fila:
                for col, celda in enumerate(estado["widgets"]):
                    celda.grid(row=fila, column=col, sticky="nsew", ipady=4,
                               padx=(10 if col == 0 else 0, 10))
                estado["fila"] = fila
            if estado["textos"] != textos:
                for col, celda in enumerate(estado["widgets"]):
                    if estado["textos"] is None or estado["textos"][col] != textos[col]:
                        self._escribir_celda(celda, textos[col])
                estado["textos"] = textos
            if estado["bg"] != bg:
                for celda in estado["widgets"]:
                    # readonlybackground es lo que realmente se pinta en un
                    # Entry readonly; "bg" solo, sin esto, no se ve.
                    celda.config(bg=bg, readonlybackground=bg)
                estado["bg"] = bg

            if seleccionada:
                celda_de_la_seleccionada = estado["widgets"][0]
            if item.get("_id") == mostrar_linea_id:
                celda_a_mostrar = estado["widgets"][0]

        self.lbl_total.config(text=f"${total:.2f}")
        # La línea pedida manda sobre la seleccionada: si el cajero acaba de
        # escanear, lo que tiene que ver es lo que acaba de agregar. Se elige
        # una sola y se desplaza una sola vez, para no mover la pantalla dos
        # veces en el mismo refresco.
        objetivo = celda_a_mostrar if celda_a_mostrar is not None else celda_de_la_seleccionada
        if objetivo is not None:
            self._asegurar_linea_visible(objetivo)
        # El total de la pestaña activa también se ve en su pestaña.
        self._pintar_pestanas()
        return total

    def _asegurar_linea_visible(self, celda):
        """Desplaza el carrito para que la línea elegida se vea siempre.

        Sin esto, en un ticket largo el cajero bajaba con la flecha, la
        selección seguía moviéndose pero la pantalla se quedaba arriba:
        terminaba editando o borrando una línea que no estaba viendo.
        """
        canvas = getattr(self, "carrito_canvas", None)
        if canvas is None:
            return
        try:
            if not (canvas.winfo_exists() and celda.winfo_exists()):
                return
            canvas.update_idletasks()
            # La región desplazable la actualiza el <Configure> de la grilla,
            # que llega por la cola de eventos. Al agregar una línea puede no
            # haber llegado todavía: con la región vieja (más corta que el
            # contenido) el desplazamiento se queda corto y la línea nueva
            # sigue sin verse. Se recalcula acá, que es cuando hace falta.
            canvas.configure(scrollregion=canvas.bbox("all"))
            alto_total = max(self.carrito_grid.winfo_height(), 1)
            arriba = celda.winfo_y()
            abajo = arriba + celda.winfo_height()
            alto_vista = canvas.winfo_height()
            vista_arriba = canvas.canvasy(0)
            vista_abajo = vista_arriba + alto_vista

            # El encabezado es fijo arriba de la grilla: se deja su alto de
            # aire para que la fila elegida no quede justo debajo de él.
            margen = 4
            if arriba < vista_arriba + margen:
                canvas.yview_moveto(max(arriba - margen, 0) / alto_total)
            elif abajo > vista_abajo - margen:
                canvas.yview_moveto(max(abajo + margen - alto_vista, 0) / alto_total)
        except Exception:
            pass   # que no se vea la fila nunca puede impedir cobrar

    def _seleccionar_linea(self, linea_id):
        self.zona = "carrito"
        self.carrito_seleccionado = linea_id
        self._refrescar_grilla_carrito()

    # ------------------------------------------------------------------ #
    # Edición de la cantidad dentro del carrito
    # ------------------------------------------------------------------ #
    def _editar_cantidad_seleccionada(self):
        if self.carrito_seleccionado:
            self._editar_cantidad(self.carrito_seleccionado)

    def _editar_cantidad(self, linea_id):
        """Cambia la celda de CANT. por un campo con la cantidad actual ya
        seleccionada: se escribe la nueva encima (o se borra y se escribe),
        Enter confirma y Escape cancela."""
        if self._editor_cantidad is not None:
            return
        idx = next((n for n, i in enumerate(self.carrito) if i.get("_id") == linea_id), None)
        if idx is None:
            return

        self.zona = "carrito"
        self.carrito_seleccionado = linea_id
        self._refrescar_grilla_carrito()

        item = self.carrito[idx]
        entry = tk.Entry(self.carrito_grid, width=6, justify="center",
                          font=self._COLUMNAS_CARRITO[2], relief="solid", bd=2,
                          bg="white", fg=COLORS["text"], insertbackground=COLORS["text"])
        entry.insert(0, str(item["cantidad"]))
        entry.select_range(0, "end")
        entry.grid(row=idx + 1, column=2, sticky="nsew", padx=2, pady=2)
        entry.focus_set()
        self._editor_cantidad = entry
        self._editor_linea_id = linea_id

        entry.bind("<Return>", lambda e: self._confirmar_cantidad(linea_id, entry.get()))
        entry.bind("<KP_Enter>", lambda e: self._confirmar_cantidad(linea_id, entry.get()))
        entry.bind("<Escape>", lambda e: self._cerrar_editor_cantidad())
        entry.bind("<FocusOut>", lambda e: self._confirmar_cantidad(linea_id, entry.get()))

    def _cerrar_editor_cantidad(self):
        editor, self._editor_cantidad = self._editor_cantidad, None
        self._editor_linea_id = None
        if editor is not None:
            editor.destroy()
        self._refrescar_grilla_carrito()
        self.carrito_grid.focus_set()
        return "break"

    def _confirmar_cantidad(self, linea_id, texto):
        if self._editor_cantidad is None:
            return "break"
        self._cerrar_editor_cantidad()

        item = self._linea(linea_id)
        if item is None:
            return "break"

        texto = (texto or "").strip()
        if not texto:
            return "break"  # se dejó vacío: se conserva la cantidad anterior
        try:
            nueva = int(texto)
        except ValueError:
            messagebox.showwarning("Cantidad inválida",
                                    f"'{texto}' no es un número entero de unidades.")
            return "break"
        if nueva <= 0:
            messagebox.showinfo(
                "Para sacar el producto, usá 'Quitar línea'",
                "La cantidad tiene que ser 1 o más.\n\n"
                "Si querés sacar el producto del carrito, seleccionalo y usá "
                "'Quitar línea' (tecla Supr).")
            return "break"

        anterior = item["cantidad"]
        if nueva == anterior:
            return "break"

        if nueva < anterior:
            # Bajar la cantidad saca mercadería del ticket igual que quitar
            # la línea entera, así que se audita igual (misma protección
            # anti-robo): queda registrada la diferencia que se sacó.
            usuario, origen = self._usuario_origen()
            try:
                audit.registrar_linea_eliminada(
                    codigo=item["codigo"], nombre=item["nombre"],
                    cantidad=anterior - nueva, precio_unitario=item["precio_unitario"],
                    usuario=usuario, origen=origen)
            except Exception:
                pass  # la auditoría nunca debe bloquear el trabajo del cajero

        item["cantidad"] = nueva
        self._refrescar_grilla_carrito()
        return "break"

    # ------------------------------------------------------------------ #
    # Navegación por teclado
    # ------------------------------------------------------------------ #
    def _configurar_teclado_carrito(self):
        self.bind("<Down>", self._tecla_abajo)
        self.bind("<Up>", self._tecla_arriba)
        self.bind("<Return>", self._tecla_enter)
        self.bind("<KP_Enter>", self._tecla_enter)
        self.bind("<Delete>", self._tecla_suprimir)
        self.bind("<Escape>", lambda e: self._ir_a_buscador())
        self.bind("<F2>", lambda e: self._enfocar_metodo_pago())
        self.bind("<F3>", lambda e: self._abrir_historial())
        self.bind("<F4>", lambda e: self._configurar_impresora())
        # Varias ventas a la vez (pestañas, ver más abajo).
        self.bind("<F6>", self._nueva_venta)
        self.bind("<F7>", self._venta_siguiente)

        # El buscador tiene su propio Enter (buscar/escanear); el de la
        # ventana no debe dispararse además.
        self.buscador.bind("<Return>", self._on_buscar)
        self.buscador.bind("<FocusIn>", lambda e: setattr(self, "zona", "buscador"))
        self.resultados.bind("<Double-1>", self._agregar_al_carrito)
        self.resultados.bind("<FocusIn>", lambda e: setattr(self, "zona", "resultados"))

    def _ir_a_buscador(self):
        self.zona = "buscador"
        self.buscador.focus_set()
        return "break"

    def _volver_del_dialogo(self):
        """Devuelve el teclado al buscador después de cerrar una ventanita.

        Se difiere con after(0) porque en el momento del <Destroy> la
        ventana todavía existe y el foco puede volver a irse a ella. Y
        además de mover el foco resetea `self.zona`: si no, las flechas
        seguían navegando la zona en la que estaba antes de abrir el
        diálogo, y el cajero terminaba moviéndose "a ciegas" — justo lo
        que rompe el uso sin mouse.
        """
        def _hacerlo():
            if not self.winfo_exists():
                return
            try:
                self.focus_force()   # traer la ventana principal al frente
            except Exception:
                pass
            self._ir_a_buscador()
        self.after(0, _hacerlo)

    def _enfocar_metodo_pago(self):
        self.metodo_pago.focus_set()
        return "break"

    def _ir_a_resultados(self):
        hijos = self.resultados.get_children()
        if not hijos:
            return False
        self.zona = "resultados"
        self.resultados.focus_set()
        actual = self.resultados.focus() or hijos[0]
        self.resultados.selection_set(actual)
        self.resultados.focus(actual)
        return True

    def _ir_a_carrito(self):
        if not self.carrito:
            return False
        self.zona = "carrito"
        if self.carrito_seleccionado not in [i.get("_id") for i in self.carrito]:
            self.carrito_seleccionado = self.carrito[0]["_id"]
        self.carrito_grid.focus_set()
        self._refrescar_grilla_carrito()
        return True

    def _indice_seleccionado(self):
        for idx, item in enumerate(self.carrito):
            if item.get("_id") == self.carrito_seleccionado:
                return idx
        return None

    def _mover_carrito(self, delta: int):
        if not self.carrito:
            return
        idx = self._indice_seleccionado()
        nuevo = 0 if idx is None else idx + delta
        if nuevo < 0:
            # Arriba del todo del carrito: se vuelve a la lista de arriba.
            if not self._ir_a_resultados():
                self._ir_a_buscador()
            return
        nuevo = min(nuevo, len(self.carrito) - 1)
        self.carrito_seleccionado = self.carrito[nuevo]["_id"]
        self._refrescar_grilla_carrito()

    def _tecla_abajo(self, event=None):
        if self._editor_cantidad is not None:
            return None
        if self.zona == "buscador":
            if not self._ir_a_resultados():
                self._ir_a_carrito()
            return "break"
        if self.zona == "resultados":
            hijos = self.resultados.get_children()
            actual = self.resultados.focus()
            if not hijos or (actual and hijos.index(actual) == len(hijos) - 1):
                if self._ir_a_carrito():
                    return "break"
            return None  # el Treeview mueve su propia selección
        if self.zona == "carrito":
            self._mover_carrito(1)
            return "break"
        return None

    def _tecla_arriba(self, event=None):
        if self._editor_cantidad is not None:
            return None
        if self.zona == "resultados":
            hijos = self.resultados.get_children()
            actual = self.resultados.focus()
            if not hijos or (actual and hijos.index(actual) == 0):
                return self._ir_a_buscador()
            return None
        if self.zona == "carrito":
            self._mover_carrito(-1)
            return "break"
        return None

    def _tecla_enter(self, event=None):
        if self._editor_cantidad is not None:
            return None
        if self.zona == "resultados":
            self._agregar_al_carrito()
            return "break"
        if self.zona == "carrito":
            self._editar_cantidad_seleccionada()
            return "break"
        return None

    def _tecla_suprimir(self, event=None):
        if self.zona == "carrito" and self._editor_cantidad is None:
            self._quitar_linea()
            return "break"
        return None

    # ------------------------------------------------------------------ #
    def _quitar_linea(self):
        if not self.carrito_seleccionado:
            messagebox.showinfo("Elegí un producto",
                                 "Elegí una línea del carrito (con las flechas ↑↓ o haciendo clic) "
                                 "y después presioná 'Quitar línea' o la tecla Supr.")
            return
        idx = self._indice_seleccionado()
        item = self._linea(self.carrito_seleccionado)
        # Se saca SOLO esa línea, por su id. Filtrar por código borraría de
        # paso todas las demás líneas que compartan el código.
        self.carrito = [i for i in self.carrito if i.get("_id") != self.carrito_seleccionado]
        # Queda seleccionada la línea que ocupó su lugar, para poder seguir
        # borrando con Supr sin volver a elegir con el mouse.
        if self.carrito:
            self.carrito_seleccionado = self.carrito[min(idx or 0, len(self.carrito) - 1)]["_id"]
        else:
            self.carrito_seleccionado = None
        self._refrescar_grilla_carrito()

        if item:
            usuario, origen = self._usuario_origen()
            try:
                audit.registrar_linea_eliminada(
                    codigo=item["codigo"], nombre=item["nombre"], cantidad=item["cantidad"],
                    precio_unitario=item["precio_unitario"], usuario=usuario, origen=origen)
            except Exception:
                pass  # la auditoría nunca debe bloquear el trabajo del cajero

        # Si quedan líneas se sigue en el carrito (para borrar varias
        # seguidas con Supr); si quedó vacío, el foco vuelve al buscador,
        # que es donde tiene que estar esperando el próximo escaneo.
        if self.carrito:
            self.carrito_grid.focus_set()
        else:
            self._ir_a_buscador()

    def _agregar_producto(self, codigo: str, nombre: str, precio: float):
        from pos_core.sales import CODIGO_SIN_BARRA
        # Escanear dos veces el mismo producto suma cantidad en la misma
        # línea. Los "artículo sin código" son la excepción: comparten el
        # código reservado pero cada uno tiene su propio importe, así que
        # nunca se fusionan (ver _agregar_linea_libre).
        if codigo != CODIGO_SIN_BARRA:
            for item in self.carrito:
                if item["codigo"] == codigo:
                    item["cantidad"] += 1
                    linea = item
                    break
            else:
                linea = self._nueva_linea(codigo, nombre, precio)
                self.carrito.append(linea)
        else:
            linea = self._nueva_linea(codigo, nombre, precio)
            self.carrito.append(linea)
        # Se pide mostrar la línea tocada: la nueva queda abajo del todo y
        # en un ticket largo el cajero no la veía; y si se le sumó cantidad
        # a una línea que quedó arriba fuera de vista, tampoco veía subir
        # la cantidad — escaneaba a ciegas creyendo que no había leído.
        self._refrescar_grilla_carrito(mostrar_linea_id=linea.get("_id"))
        # Un clic (doble clic en resultados, clic en una celda del carrito)
        # le saca el foco del teclado al buscador; si no se lo devolvemos,
        # el próximo código escaneado no llega a ningún lado.
        self._ir_a_buscador()

    def _agregar_al_carrito(self, event=None):
        # Con el mouse la fila queda en selection(); moviéndose con las
        # flechas queda en focus(). Se aceptan las dos.
        sel = self.resultados.selection()
        fila = sel[0] if sel else self.resultados.focus()
        if not fila:
            return
        codigo, nombre, precio = self.resultados.item(fila, "values")
        nombre = nombre.replace("  🔥 OFERTA", "")
        self._agregar_producto(codigo, nombre, float(precio))

    # ------------------------------------------------------------------ #
    # Pestañas: varias ventas abiertas a la vez
    #
    # Pedido de Matías (1/12/2026): tener más de una venta abierta y poder
    # usarlas a la vez. El caso del mostrador: un cliente va a buscar algo que
    # se olvidó y el de atrás quiere pagar una sola cosa. Con una sola venta
    # había que cobrarle al primero a medias o sacarle todo.
    #
    # Cómo está hecho, y por qué así:
    # - La pestaña ACTIVA vive donde vivió siempre el carrito (self.carrito,
    #   self.carrito_seleccionado y el combo del medio de pago): el cobro, el
    #   teclado y la grilla no cambiaron. Las otras esperan guardadas en
    #   self._ventas; al cambiar de pestaña se guarda la activa y se carga la
    #   otra, y la grilla se redibuja de cero.
    # - Es UNA ventana con pestañas, no dos Cajas abiertas: el candado de
    #   instancia única sigue (pos_core/instancia_unica.py), porque con dos
    #   ventanas iguales se escanea en una y se mira la otra. Acá la activa
    #   está siempre pintada y lo que se escanea va siempre a esa.
    # - Cobrar cobra solo la activa, y la deja vacía y activa: NO salta sola a
    #   otra venta abierta, porque el escaneo del cliente siguiente caería en
    #   el ticket de otro.
    # - Una pestaña vacía que se deja (al pasar a otra) se cierra sola: no
    #   tiene nada que perder, y así no se acumulan.
    # - Descartar una venta con productos pregunta (arranca en NO: el Enter del
    #   lector no puede tirar una venta) y deja cada línea en
    #   Lineas_Eliminadas, como "Quitar línea": si no, cerrar la pestaña sería
    #   la forma de sacar productos sin que quede registro.
    # ------------------------------------------------------------------ #
    MAX_VENTAS_ABIERTAS = 6

    def _venta_vacia(self, numero: int) -> dict:
        # "clave" identifica la pestaña en pantalla. No se usa id(): Python
        # recicla los id de lo que ya se borró, y una pestaña nueva podía
        # quedar atada a los widgets de una cerrada.
        return {"clave": next(_CLAVES_DE_VENTA), "numero": numero, "carrito": [],
                "seleccionado": None, "metodo_pago": MEDIOS_DE_PAGO[0]}

    def _carrito_de(self, venta: dict) -> list:
        return self.carrito if venta is self._venta_activa else venta["carrito"]

    def _guardar_venta_activa(self):
        venta = self._venta_activa
        venta["carrito"] = self.carrito
        venta["seleccionado"] = self.carrito_seleccionado
        metodo = getattr(self, "metodo_pago", None)
        if metodo is not None:
            venta["metodo_pago"] = metodo.get() or MEDIOS_DE_PAGO[0]

    def _activar_venta(self, venta: dict):
        """Pone `venta` en pantalla. No guarda la anterior: eso lo hace
        quien llama (o no, si la está descartando)."""
        self._venta_activa = venta
        self.carrito = venta["carrito"]
        self.carrito_seleccionado = venta["seleccionado"]
        if getattr(self, "metodo_pago", None) is not None:
            self.metodo_pago.set(venta["metodo_pago"])
        # Las celdas en pantalla son de la otra venta. El refresco ya saca las
        # líneas que no están en el carrito (y los ids no se repiten entre
        # ventas), pero se sacan todas igual: cambiar de venta pasa poco, y
        # así ninguna celda vieja puede quedar con el texto de otro ticket.
        for estado in getattr(self, "_filas_carrito", {}).values():
            for w in estado["widgets"]:
                w.destroy()
        self._filas_carrito = {}
        if getattr(self, "carrito_canvas", None) is not None:
            self.carrito_canvas.yview_moveto(0)
        # Al volver a una venta que esperaba, se ve lo último que se le cargó.
        ultima = self.carrito[-1]["_id"] if self.carrito else None
        self._refrescar_grilla_carrito(mostrar_linea_id=ultima)
        self._ir_a_buscador()

    def _ir_a_venta(self, venta: dict):
        """Pasa a otra pestaña. La que se deja queda guardada tal cual (una
        cantidad a medio escribir se aplica antes); si estaba vacía, se
        cierra."""
        if venta is self._venta_activa or venta not in self._ventas:
            return
        if getattr(self, "_cobro_en_curso", False):
            return
        self._confirmar_edicion_pendiente()
        self._guardar_venta_activa()
        anterior = self._venta_activa
        if not anterior["carrito"] and len(self._ventas) > 1:
            self._ventas.remove(anterior)
        self._activar_venta(venta)

    def _venta_siguiente(self, event=None):
        """F7: a la pestaña de la derecha (de la última, a la primera)."""
        if len(self._ventas) > 1:
            i = self._ventas.index(self._venta_activa)
            self._ir_a_venta(self._ventas[(i + 1) % len(self._ventas)])
        return "break"

    def _nueva_venta(self, event=None):
        """F6 / "+ Nueva venta": abre otra venta y pasa a ella. La de ahora
        queda guardada como está, para seguirla después."""
        if getattr(self, "_cobro_en_curso", False):
            return "break"
        self._confirmar_edicion_pendiente()
        if not self.carrito:
            # La venta de ahora ya está vacía: ES la nueva. Abrir otra igual
            # al lado solo sumaría una pestaña vacía.
            self._ir_a_buscador()
            return "break"
        if len(self._ventas) >= self.MAX_VENTAS_ABIERTAS:
            messagebox.showinfo(
                "Muchas ventas abiertas",
                f"Ya hay {len(self._ventas)} ventas abiertas.\n\n"
                "Cobrá o descartá alguna antes de abrir otra.", parent=self)
            self._ir_a_buscador()
            return "break"
        usados = {v["numero"] for v in self._ventas}
        nueva = self._venta_vacia(next(n for n in range(1, len(usados) + 2) if n not in usados))
        self._ventas.append(nueva)
        self._ventas.sort(key=lambda v: v["numero"])
        self._ir_a_venta(nueva)
        return "break"

    def _descartar_venta(self, venta: dict):
        """La × de una pestaña: descarta esa venta sin cobrarla. Con
        productos pregunta antes y deja cada línea en la auditoría. La única
        pestaña no se descarta (no tiene ×)."""
        if getattr(self, "_cobro_en_curso", False) or venta not in self._ventas:
            return
        if len(self._ventas) < 2:
            return
        self._confirmar_edicion_pendiente()
        self._guardar_venta_activa()
        lineas = venta["carrito"]
        if lineas:
            total = sum(round(i["cantidad"] * i["precio_unitario"], 2) for i in lineas)
            unidades = sum(i["cantidad"] for i in lineas)
            if not messagebox.askyesno(
                    "Descartar la venta",
                    f"¿Descartar la Venta {venta['numero']} sin cobrarla?\n\n"
                    f"Tiene {unidades} {'producto' if unidades == 1 else 'productos'} por "
                    f"${total:.2f}. Se sacan todos, igual que con «Quitar línea».",
                    default="no", parent=self):
                self._ir_a_buscador()
                return
            self._auditar_lineas_descartadas(lineas)
        venta["carrito"] = []
        i = self._ventas.index(venta)
        self._ventas.remove(venta)
        if venta is self._venta_activa:
            self._activar_venta(self._ventas[max(i - 1, 0)])
        else:
            self._pintar_pestanas()
            self._ir_a_buscador()

    def _auditar_lineas_descartadas(self, lineas: list):
        usuario, origen = self._usuario_origen()
        for item in lineas:
            try:
                audit.registrar_linea_eliminada(
                    codigo=item["codigo"], nombre=item["nombre"], cantidad=item["cantidad"],
                    precio_unitario=item["precio_unitario"], usuario=usuario, origen=origen)
            except Exception:
                pass  # la auditoría nunca debe bloquear el trabajo del cajero

    def _al_cerrar_caja(self):
        """La X de la ventana. Con ventas sin cobrar pregunta antes (con
        varias pestañas es fácil olvidarse de una que quedó esperando) y, si
        se cierra igual, sus líneas quedan en la auditoría como "Quitar
        línea". Ante cualquier error, cierra: que falle cerrando."""
        if getattr(self, "_cobro_en_curso", False):
            return      # primero se contesta el cartel de "Venta cobrada"
        try:
            self._confirmar_edicion_pendiente()
            self._guardar_venta_activa()
            pendientes = [v for v in self._ventas if v["carrito"]]
            if pendientes:
                detalle = "\n".join(
                    f"- Venta {v['numero']}: ${sum(round(i['cantidad'] * i['precio_unitario'], 2) for i in v['carrito']):.2f}"
                    for v in pendientes)
                if not messagebox.askyesno(
                        "Hay ventas sin cobrar",
                        f"Todavía no se cobró:\n{detalle}\n\n¿Cerrar la Caja igual? Se pierden.",
                        default="no", parent=self):
                    self._ir_a_buscador()
                    return
                for venta in pendientes:
                    self._auditar_lineas_descartadas(venta["carrito"])
        except Exception:
            pass
        self.destroy()

    def _armar_pestanas_de_venta(self, parent):
        """La fila de pestañas arriba del carrito, donde decía "Carrito": una
        por venta abierta (la activa, pintada), "+ Nueva venta (F6)" y, con
        más de una, el recordatorio de F7. Ocupa lo mismo que el título de
        antes: el carrito no pierde líneas a la vista."""
        fila = tk.Frame(parent, bg=COLORS["bg"])
        # Sin aire abajo: las pestañas van pegadas al carrito (como pestañas)
        # y la fila ocupa justo lo que ocupaba "Carrito" con su margen.
        fila.pack(fill="x")
        self._fila_pestanas = tk.Frame(fila, bg=COLORS["bg"])
        self._fila_pestanas.pack(side="left")
        self.boton_nueva_venta = tk.Label(fila, text="+  Nueva venta (F6)", font=LETRA_PESTANA,
                                          bg=COLORS["bg"], fg=COLORS["accent"], bd=0, padx=10,
                                          pady=2, cursor="hand2")
        self.boton_nueva_venta.pack(side="left")
        self.boton_nueva_venta.bind("<Button-1>", lambda e: self._nueva_venta())
        self._ayuda_pestanas = tk.Label(fila, text="F7: pasar a la otra venta", font=LETRA_AYUDA,
                                        bg=COLORS["bg"], fg=COLORS["muted"])
        self._forma_pestanas = None
        self.protocol("WM_DELETE_WINDOW", self._al_cerrar_caja)
        self._pintar_pestanas()

    def _texto_pestana(self, venta: dict) -> str:
        carrito = self._carrito_de(venta)
        if not carrito:
            return f"Venta {venta['numero']}"
        total = sum(round(i["cantidad"] * i["precio_unitario"], 2) for i in carrito)
        return f"Venta {venta['numero']}  ·  ${total:.2f}"

    def _pintar_pestanas(self):
        """Dibuja las pestañas. Se llama en cada refresco del carrito, así
        que solo rearma los widgets si cambió cuáles hay o cuál es la activa;
        si no, solo actualiza el total de cada una."""
        fila = getattr(self, "_fila_pestanas", None)
        if fila is None:
            return
        varias = len(self._ventas) > 1
        forma = (tuple(v["clave"] for v in self._ventas), self._venta_activa["clave"])
        if forma != self._forma_pestanas:
            for w in fila.winfo_children():
                w.destroy()
            self.etiquetas_pestanas = {}
            for venta in self._ventas:
                activa = venta is self._venta_activa
                bg = COLORS["accent"] if activa else COLORS["accent_light"]
                fg = "white" if activa else COLORS["accent_dark"]
                pestana = tk.Frame(fila, bg=bg, cursor="hand2")
                pestana.pack(side="left", padx=(0, 6))
                # bd=0 y poco relleno: la fila mide lo mismo que el título
                # "Carrito" que reemplazó, y el carrito no pierde líneas.
                etiqueta = tk.Label(pestana, font=LETRA_PESTANA, bg=bg, fg=fg, bd=0, padx=12,
                                    pady=2, cursor="hand2")
                etiqueta.pack(side="left")
                for w in (pestana, etiqueta):
                    w.bind("<Button-1>", lambda e, v=venta: self._ir_a_venta(v))
                if varias:
                    cruz = tk.Label(pestana, text="×", font=LETRA_PESTANA, bg=bg, fg=fg, bd=0,
                                    padx=8, pady=2, cursor="hand2")
                    cruz.pack(side="left")
                    cruz.bind("<Button-1>", lambda e, v=venta: self._descartar_venta(v))
                self.etiquetas_pestanas[venta["clave"]] = etiqueta
            if varias:
                self._ayuda_pestanas.pack(side="right")
            else:
                self._ayuda_pestanas.pack_forget()
            self._forma_pestanas = forma
        for venta in self._ventas:
            etiqueta = self.etiquetas_pestanas.get(venta["clave"])
            texto = self._texto_pestana(venta)
            if etiqueta is not None and etiqueta.cget("text") != texto:
                etiqueta.config(text=texto)

    TEXTO_AYUDA_TECLADO = (
        "Teclado:  ↑↓ moverse   ·   Enter: agregar / editar cantidad   ·   Supr: quitar línea   "
        "·   Esc: volver al buscador   ·   F2 pago   ·   F3 historial   ·   F4 impresora")

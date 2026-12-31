"""Panel del Dueño - Maestro (PC fija o PC del dueño).

Acceso total: dashboard, stock (manual/PDF/lector), filtros + edición
masiva, carga Excel inicial, configuración de alertas de Telegram, y el
módulo oculto de sincronización/conciliación (Ctrl+Shift+M) para cuando
se conecta un USB de emergencia.

Todo el acceso a datos pasa por `self.backend` (ver
pos_core/dueno_backend.py) en vez de importar los módulos de pos_core
directamente: así el mismo código de esta ventana sirve sin cambios para
el Maestro local (LocalBackend, el uso de siempre) y para el Dueño
Remoto (RemoteBackend, ver apps/dueno_remoto/main.py) que habla con el
Maestro por HTTP a través de una VPN privada tipo Tailscale.
"""

import math
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from pos_core.db import preparar_base
from pos_core import arranque
from pos_core.dueno_backend import LocalBackend, RemoteError
from pos_core.precios import leer_numero
from pos_core.vencimientos import leer_fecha, texto_faltan
from pos_core import bulk_edit as bulk_edit_core
from pos_core import arca
from apps.theme import (aplicar_tema, estriar_treeview, tag_fila,
                         habilitar_copiar_pegar_global, ajustar_ventana, MarcoDesplazable,
                         buscar_con_pausa, agregar_scroll_vertical, resaltar_seleccion_en,
                         ListaElegible, PALETAS_OTTER, cambiar_paleta, paleta_de, pintar,
                         pintar_etiqueta, ruta_recurso)
from apps.master_dueno.cadena_costos import CadenaCostos, encadenar_enter, texto_plata, texto_iva

USUARIO = os.environ.get("USERNAME", "dueño")
ORIGEN = "MAESTRO"


def _leer_entero(texto):
    """El entero que se tipeó en un campo de cantidad, o None si no lo es."""
    try:
        return int((texto or "").strip())
    except ValueError:
        return None


class AppDueno(tk.Tk):
    # La pestaña Depósitos (lo que carga el empleado desde su celular). El
    # Panel del pendrive de emergencia la apaga: su base no tiene esos datos.
    MUESTRA_DEPOSITOS = True
    # La pestaña Vencimientos (lo que vence pronto). Igual que Depósitos: el
    # Panel del pendrive no la tiene (lo que se anotara ahí no llega a nadie).
    MUESTRA_VENCIMIENTOS = True

    def __init__(self, backend=None, tema=None, guardar_tema=None):
        """tema: None es el de siempre (el Panel del local y el del pendrive);
        "oscuro" o "claro" es el tema Otter que usa el Dueño Remoto (ver
        apps/theme.py), con un botón arriba para pasar de uno a otro.
        guardar_tema(tema) guarda esa elección para la próxima vez."""
        super().__init__()
        self.tema = tema if tema in PALETAS_OTTER else None
        self._guardar_tema = guardar_tema
        aplicar_tema(self, PALETAS_OTTER[self.tema] if self.tema else None)
        self.backend = backend or LocalBackend()
        self.es_remoto = not isinstance(self.backend, LocalBackend)
        self.title("Otter Dueño")
        # Tamaño ideal, recortado a lo que entre en la pantalla del cliente:
        # en un monitor de 1366x768 pedir 760 de alto dejaba la fila de
        # botones de cada pestaña TAPADA por la barra de tareas.
        ajustar_ventana(self, 1180, 760)

        # Estado del filtro que se está armando/editando en la pestaña de
        # Filtros: lista ordenada de códigos elegidos a mano por el dueño.
        self.filtro_codigos = []
        self.filtro_nombres = {}  # codigo -> (nombre, precio_venta), cache para no reconsultar la DB
        # codigo -> precio de costo que se está viendo. Viaja con el ajuste
        # masivo junto con el precio: con "sobre el costo" la venta puede no
        # cambiar (ya estaba redondeada) y sin el costo repetir lo sumaba dos veces.
        self.filtro_costos = {}
        # codigo -> la fila completa del producto (los cuatro números de la
        # cadena de costos), para el apartado de costos de la pestaña Filtros.
        self.filtro_datos = {}

        if self.es_remoto:
            self._armar_encabezado()

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.nb = nb

        # Cada pestaña va adentro de un MarcoDesplazable: si la pantalla
        # del cliente es chica, aparece una barra a la derecha y se llega
        # a todo, en vez de quedar controles cortados fuera de alcance.
        # En pantallas grandes se comporta igual que antes (el contenido
        # se expande hasta el fondo).
        self.tab_dashboard = MarcoDesplazable(nb)
        self.tab_stock = MarcoDesplazable(nb)
        self.tab_bulk = MarcoDesplazable(nb)
        self.tab_ofertas = MarcoDesplazable(nb)
        self.tab_pdf = MarcoDesplazable(nb)
        self.tab_excel = MarcoDesplazable(nb)
        self.tab_arca = MarcoDesplazable(nb)
        self.tab_alertas = MarcoDesplazable(nb)
        self.tab_auditoria = MarcoDesplazable(nb)
        self.tab_depositos = MarcoDesplazable(nb) if self.MUESTRA_DEPOSITOS else None
        self.tab_vencimientos = MarcoDesplazable(nb) if self.MUESTRA_VENCIMIENTOS else None

        nb.add(self.tab_dashboard, text="Dashboard")
        nb.add(self.tab_stock, text="Stock")
        nb.add(self.tab_bulk, text="Filtros / Edición Masiva")
        nb.add(self.tab_ofertas, text="Ofertas")
        nb.add(self.tab_pdf, text="Facturas PDF")
        nb.add(self.tab_excel, text="Carga Excel")
        nb.add(self.tab_arca, text="Facturación ARCA")
        nb.add(self.tab_alertas, text="Alertas")
        nb.add(self.tab_auditoria, text="Auditoría")
        if self.tab_depositos is not None:
            nb.add(self.tab_depositos, text="Depósitos")
        if self.tab_vencimientos is not None:
            nb.add(self.tab_vencimientos, text="Vencimientos")

        # Cada pestaña se arma de forma aislada: varias consultan datos al
        # armarse, y en modo remoto esa consulta puede fallar (el local
        # apagado, sin VPN, etc.). Si eso tirara la excepción hacia arriba,
        # la ventana entera no llegaría a abrir NUNCA — justo cuando más
        # falta hace el cartel rojo de "sin conexión". Con esto, una
        # pestaña que no pudo cargar avisa dentro de sí misma y el resto
        # del panel abre igual; el botón "Actualizar" de cada pestaña
        # vuelve a intentarlo cuando la conexión vuelve.
        for armar, tab, nombre in (
            (self._armar_dashboard, self.tab_dashboard, "Dashboard"),
            (self._armar_stock, self.tab_stock, "Stock"),
            (self._armar_bulk, self.tab_bulk, "Filtros / Edición Masiva"),
            (self._armar_ofertas, self.tab_ofertas, "Ofertas"),
            (self._armar_pdf, self.tab_pdf, "Facturas PDF"),
            (self._armar_excel, self.tab_excel, "Carga Excel"),
            (self._armar_arca, self.tab_arca, "Facturación ARCA"),
            (self._armar_alertas, self.tab_alertas, "Alertas"),
            (self._armar_auditoria, self.tab_auditoria, "Auditoría"),
            *([(self._armar_depositos, self.tab_depositos, "Depósitos")] if self.tab_depositos is not None else []),
            *([(self._armar_vencimientos, self.tab_vencimientos, "Vencimientos")]
              if self.tab_vencimientos is not None else []),
        ):
            try:
                armar(tab.interior)
            except Exception as e:
                ttk.Label(tab.interior, text=f"No se pudo cargar «{nombre}»:\n{e}\n\n"
                                     f"Cerrá y volvé a abrir el panel cuando haya conexión.",
                          justify="left", wraplength=700).pack(padx=20, pady=20, anchor="w")
        habilitar_copiar_pegar_global(self)
        # Lo elegido en cualquier lista se ve en negrita (pedido de Leo,
        # 24/12/2026). Como la línea de arriba: solo alcanza a las grillas que
        # ya existen, así que va después de armar todas las pestañas.
        resaltar_seleccion_en(self)

        nb.bind("<<NotebookTabChanged>>", self._on_cambio_pestana)

        if not self.es_remoto:
            # Módulo oculto de sincronización/conciliación (desarrollador):
            # necesita el USB físico insertado en ESTA pc, no tiene sentido
            # en modo remoto.
            self.bind_all("<Control-Shift-M>", self._abrir_panel_sync)

            # Bot de Telegram: revisa umbrales cada 5 minutos mientras el
            # panel esté abierto (independiente del monitoreo 24/7 que corre
            # en el servicio oculto de stock en el Maestro). En modo remoto
            # ya lo hace el Maestro por su cuenta; correrlo también acá
            # sería redundante (y no tendría base de datos local que mirar).
            self._iniciar_monitor_alertas()
        else:
            self._verificar_conexion_periodica()

    def report_callback_exception(self, exc, val, tb):
        """Un botón que falla por la conexión no puede fallar en silencio.

        Los .exe no tienen consola: un error que nadie ataja en un botón se
        pierde y en pantalla no pasa NADA. En el Dueño Remoto eso es lo que
        se veía cada vez que se cortaba la conexión en medio de una acción
        (guardar un filtro, cancelar una oferta, refrescar una lista): el
        dueño apretaba, no pasaba nada, y apretaba de nuevo. Ahora un error
        de conexión que nadie atajó se muestra. El resto sigue como siempre.
        """
        if isinstance(val, RemoteError):
            import time
            # Como mucho un cartel cada 3 segundos: un buscador que falla a
            # cada tecla no puede tapar la pantalla de carteles.
            if time.monotonic() - getattr(self, "_ultimo_aviso_conexion", -1e9) > 3:
                try:
                    messagebox.showwarning(
                        "No se pudo completar la acción",
                        f"{val}\n\nFijate el cartel de arriba: cuando vuelva a estar en verde, "
                        f"probá de nuevo.")
                finally:
                    self._ultimo_aviso_conexion = time.monotonic()
            return
        super().report_callback_exception(exc, val, tb)

    def _verificar_conexion_periodica(self):
        # Nunca asumas que lo que ves está actualizado: si se corta la
        # conexión con el local (wifi, datos móviles, lo que sea), esto lo
        # deja bien claro en vez de mostrar datos viejos como si fueran en
        # vivo. Apenas vuelve la conexión, el cartel se pone verde solo —
        # no hace falta "sincronizar" nada, es la misma base de datos.
        #
        # El chequeo (HTTP con timeout de varios segundos) se hace en un
        # hilo aparte: si se hiciera en el hilo de Tk, una conexión lenta
        # o caída (wifi, datos móviles) congelaría toda la ventana varios
        # segundos cada 15 segundos.
        import threading

        # El hilo NO toca Tk. Deja el resultado en un atributo y lo recoge
        # el hilo de Tk. Antes hacía self.after(0, ...) desde el hilo, y
        # eso tira "main thread is not in main loop" si el chequeo termina
        # antes de que arranque el mainloop — justo lo que pasa con el
        # PRIMER chequeo al abrir la ventana. La excepción se tragaba en
        # silencio y el cartel quedaba en blanco los primeros 15 segundos,
        # que es exactamente cuando el dueño mira si hay conexión.
        self._generacion_conexion = getattr(self, "_generacion_conexion", 0) + 1
        generacion = self._generacion_conexion
        # El de ESTE chequeo: uno viejo que contesta tarde no puede pasar por
        # el de ahora (diría "conectado" con la conexión ya cortada).
        resultado = []

        def _chequear():
            try:
                conectado = self.backend.verificar_conexion()
            except Exception:
                # Ante cualquier problema inesperado se muestra "sin
                # conexión", que es lo honesto: nunca dejar el cartel
                # clavado en verde mostrando datos viejos como si fueran
                # de ahora.
                conectado = False
            resultado.append(conectado)

        threading.Thread(target=_chequear, daemon=True).start()
        self.after(200, lambda: self._recoger_resultado_conexion(generacion, resultado))
        self.after(15000, self._verificar_conexion_periodica)

    def _recoger_resultado_conexion(self, generacion, resultado):
        """Corre en el hilo de Tk: espera el resultado del chequeo y pinta."""
        if not self.winfo_exists():
            return
        if generacion != getattr(self, "_generacion_conexion", generacion):
            return   # ya arrancó un chequeo más nuevo; este sobra
        if not resultado:
            self.after(200, lambda: self._recoger_resultado_conexion(generacion, resultado))
            return
        self._actualizar_cartel_conexion(resultado[0])

    # ------------------------------------------------------------------ #
    # Encabezado del Dueño Remoto: el logo, la conexión y el modo oscuro
    # ------------------------------------------------------------------ #
    TEXTO_CONECTANDO = "Conectando con el local…"
    TEXTO_CONECTADO = "Conectado con el local en vivo"
    TEXTO_SIN_CONEXION = "Sin conexión con el local"
    TEXTO_FRANJA_SIN_CONEXION = ("Sin conexión con el local: lo que ves puede estar desactualizado. "
                                 "Cuando vuelva, esto se va solo.")

    def _armar_encabezado(self):
        """La franja de arriba del Dueño Remoto.

        Antes era una franja de color entera, gris, verde o roja. Ahora la
        conexión es un punto con su texto a la derecha, y la franja roja
        aparece SOLO cuando se corta: es lo que tiene que saltar a la vista
        (lo que se ve puede ser de antes). Arranca en "conectando" y no en
        blanco: el primer chequeo viaja por red y tarda.
        """
        enc = ttk.Frame(self, style="Encabezado.TFrame", padding=(14, 6, 10, 6))
        enc.pack(fill="x")
        self.encabezado = enc
        try:
            self._logo_chico = tk.PhotoImage(file=ruta_recurso(os.path.join("apps", "assets", "logo_otter_36.png")))
            ttk.Label(enc, image=self._logo_chico, style="Encabezado.TLabel").pack(side="left", padx=(0, 8))
        except Exception:
            pass    # sin el logo el panel abre igual
        ttk.Label(enc, text="Otter", style="Titulo.TLabel").pack(side="left")
        ttk.Label(enc, text="Panel del dueño", style="Subtitulo.TLabel").pack(side="left", padx=(10, 0), pady=(4, 0))

        if self.tema:
            self.btn_tema = ttk.Button(enc, text="", style="Encabezado.TButton", command=self._alternar_tema)
            self.btn_tema.pack(side="right", padx=(14, 0))
            self._rotular_boton_tema()
        self.lbl_conexion = ttk.Label(enc, text=self.TEXTO_CONECTANDO, style="Encabezado.TLabel")
        self.lbl_conexion.pack(side="right")
        self._punto_conexion = tk.Label(enc, text="●", font=("Segoe UI", 12), padx=0, pady=0)
        pintar(self._punto_conexion, bg="header_bg", fg="estado_neutro")
        self._punto_conexion.pack(side="right", padx=(0, 6))

        self._franja_sin_conexion = tk.Label(self, text=self.TEXTO_FRANJA_SIN_CONEXION,
                                             font=("Segoe UI", 11, "bold"), pady=6)
        pintar(self._franja_sin_conexion, bg="alerta_bg", fg="alerta_text")

    def _rotular_boton_tema(self):
        self.btn_tema.config(text="Modo claro" if self.tema == "oscuro" else "Modo oscuro")

    def _alternar_tema(self):
        """Pasa de oscuro a claro (o al revés) con el panel abierto, y lo
        guarda para la próxima vez. Que no se pueda guardar no frena nada:
        queda así hasta cerrar."""
        self.tema = "claro" if self.tema == "oscuro" else "oscuro"
        cambiar_paleta(self, PALETAS_OTTER[self.tema])
        self._rotular_boton_tema()
        self._dibujar_grafico()
        if self._guardar_tema:
            try:
                self._guardar_tema(self.tema)
            except Exception:
                pass

    def _actualizar_cartel_conexion(self, conectado: bool):
        if not self.winfo_exists():
            return
        if conectado:
            self.lbl_conexion.config(text=self.TEXTO_CONECTADO)
            pintar(self._punto_conexion, fg="estado_ok")
            self._franja_sin_conexion.pack_forget()
        else:
            self.lbl_conexion.config(text=self.TEXTO_SIN_CONEXION)
            pintar(self._punto_conexion, fg="estado_peligro")
            if not self._franja_sin_conexion.winfo_ismapped():
                self._franja_sin_conexion.pack(fill="x", after=self.encabezado)

    def _iniciar_monitor_alertas(self):
        # El bot es "best effort": si falla al iniciar (falta una librería,
        # lo que sea), el Panel del Dueño tiene que abrir igual.
        self._monitor_alertas = None
        try:
            from pos_core.telegram_bot import MonitorAlertas
            self._monitor_alertas = MonitorAlertas(intervalo_segundos=300)
            self._monitor_alertas.start()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Dashboard
    # ------------------------------------------------------------------ #
    def _armar_dashboard(self, frame):
        top = ttk.Frame(frame, padding=(4, 4, 4, 12))
        top.pack(fill="x")
        ttk.Button(top, text="Actualizar", command=lambda: self._refrescar_dashboard()).pack(side="left")

        self.lbl_resumen = ttk.Label(top, text="", style="Header.TLabel")
        self.lbl_resumen.pack(side="left", padx=20)

        metodos = ttk.LabelFrame(frame, text="Dinero movido hoy por método de pago", padding=10)
        metodos.pack(fill="x", pady=(0, 10))
        self.tree_metodos_pago = ttk.Treeview(
            metodos, columns=("metodo", "cantidad", "total"), show="headings", height=4)
        self.tree_metodos_pago.heading("metodo", text="Método")
        self.tree_metodos_pago.heading("cantidad", text="Ventas")
        self.tree_metodos_pago.heading("total", text="Total")
        self.tree_metodos_pago.column("metodo", width=160)
        self.tree_metodos_pago.column("cantidad", width=100, anchor="center")
        self.tree_metodos_pago.column("total", width=140, anchor="e")
        estriar_treeview(self.tree_metodos_pago)
        self.tree_metodos_pago.pack(fill="x")

        self.chart_frame = ttk.Frame(frame, style="Card.TFrame")
        self.chart_frame.pack(fill="both", expand=True)
        self._refrescar_dashboard()

    def _refrescar_dashboard(self):
        resumen = self.backend.reports.resumen_dashboard()
        self.lbl_resumen.config(
            text=f"Ventas de hoy: {resumen['ventas_hoy']}   ·   Total: ${resumen['total_hoy']:.2f}")

        for row in self.tree_metodos_pago.get_children():
            self.tree_metodos_pago.delete(row)
        for i, m in enumerate(self.backend.reports.totales_por_metodo_pago()):
            self.tree_metodos_pago.insert("", "end", values=(m["metodo_pago"], m["cantidad"],
                                                               f"${m['total']:.2f}"), tags=(tag_fila(i),))

        self._top_productos = resumen["top_productos"]
        self._dibujar_grafico()

    def _dibujar_grafico(self):
        """El gráfico del Dashboard con lo último que se trajo, en los
        colores de ahora (cambiar de modo lo redibuja sin volver a pedir
        nada al local)."""
        if not hasattr(self, "chart_frame") or not self.chart_frame.winfo_exists():
            return
        top_productos = getattr(self, "_top_productos", [])
        for w in self.chart_frame.winfo_children():
            w.destroy()
        self._figura = None
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure

            colores = paleta_de(self)
            fig = Figure(figsize=(9, 5), dpi=100, facecolor=colores["surface"])
            ax = fig.add_subplot(111, facecolor=colores["surface"])
            nombres = [r["producto_nombre"][:18] for r in top_productos] or ["(sin ventas aún)"]
            cantidades = [r["cant"] for r in top_productos] or [0]
            ax.barh(nombres, cantidades, color=colores["accent"])
            ax.set_title("Productos más vendidos (histórico)", color=colores["text"])
            ax.tick_params(colors=colores["text"])
            for spine in ax.spines.values():
                spine.set_color(colores["border"])
            ax.invert_yaxis()
            fig.tight_layout()
            FigureCanvasTkAgg(fig, master=self.chart_frame).get_tk_widget().pack(fill="both", expand=True)
            self._figura = fig
        except ImportError:
            ttk.Label(self.chart_frame, text="(instalá matplotlib para ver gráficos: pip install matplotlib)",
                      style="Muted.TLabel").pack(pady=20)

    # ------------------------------------------------------------------ #
    # Stock manual / lector
    # ------------------------------------------------------------------ #
    def _armar_stock(self, frame):
        self._armar_precios(frame)

        alta = ttk.LabelFrame(frame, text="Alta de producto nuevo (no registrado antes)", padding=12)
        alta.pack(fill="x", pady=(0, 10))
        fila_datos = ttk.Frame(alta)
        fila_datos.pack(fill="x")
        ttk.Label(fila_datos, text="Código:").grid(row=0, column=0, sticky="w")
        self.alta_codigo = ttk.Entry(fila_datos, width=16)
        self.alta_codigo.grid(row=0, column=1, padx=4)
        ttk.Label(fila_datos, text="Nombre:").grid(row=0, column=2, sticky="w")
        self.alta_nombre = ttk.Entry(fila_datos, width=30)
        self.alta_nombre.grid(row=0, column=3, padx=4)
        ttk.Label(fila_datos, text="Stock inicial:").grid(row=0, column=4, sticky="w")
        self.alta_stock = ttk.Entry(fila_datos, width=8)
        self.alta_stock.insert(0, "0")
        self.alta_stock.grid(row=0, column=5, padx=4)
        self.lbl_alta_codigo = ttk.Label(fila_datos, text="", style="Muted.TLabel")
        self.lbl_alta_codigo.grid(row=1, column=0, columnspan=6, sticky="w", pady=(2, 0))

        # Los costos, como en la hoja de Precios (pedido de Leo, 24/12/2026:
        # cargarlos ya en el alta, sin ir después a Precios). Son opcionales:
        # con el precio de venta alcanza, como siempre.
        fila_costos = ttk.Frame(alta)
        fila_costos.pack(fill="x", pady=(8, 0))
        self.alta_costos = CadenaCostos(fila_costos)
        # El precio de venta de la cadena ES el campo de siempre del alta.
        self.alta_precio = self.alta_costos.entradas["precio_final"]
        ttk.Label(fila_costos, text="(los costos son opcionales: con el precio de venta alcanza)",
                  style="Muted.TLabel").grid(row=2, column=0, columnspan=5, sticky="w", padx=4)

        fila_mas = ttk.Frame(alta)
        fila_mas.pack(fill="x", pady=(8, 0))
        ttk.Label(fila_mas, text="Proveedor:").grid(row=0, column=0, sticky="w")
        self.alta_proveedor = ttk.Entry(fila_mas, width=16)
        self.alta_proveedor.grid(row=0, column=1, padx=4)
        ttk.Label(fila_mas, text="Marca:").grid(row=0, column=2, sticky="w")
        self.alta_marca = ttk.Entry(fila_mas, width=16)
        self.alta_marca.grid(row=0, column=3, padx=4)
        ttk.Label(fila_mas, text="Categoría:").grid(row=0, column=4, sticky="w")
        self.alta_categoria = ttk.Entry(fila_mas, width=16)
        self.alta_categoria.grid(row=0, column=5, padx=4)
        self.btn_alta = ttk.Button(fila_mas, text="Agregar producto", style="Accent.TButton",
                                   command=self._crear_producto_nuevo)
        self.btn_alta.grid(row=0, column=6, padx=(12, 4))
        self._preparar_campo_codigo(self.alta_codigo, self.alta_nombre, self.lbl_alta_codigo)
        # Enter pasa de campo, como en Precios: nombre, stock, los costos y el
        # precio, y en "Agregar producto" un Enter más da el alta. (El Enter
        # del lector en el código pasa al nombre y nunca da de alta nada.)
        encadenar_enter([self.alta_nombre, self.alta_stock, *self.alta_costos.orden()], self.btn_alta,
                        al_pasar=lambda campo: self._recalcular_si_es_costo(self.alta_costos, campo))

        form = ttk.LabelFrame(frame, text="Movimiento manual de stock", padding=12)
        form.pack(fill="x", pady=(0, 10))

        ttk.Label(form, text="Código:").grid(row=0, column=0, sticky="w")
        self.stock_codigo = ttk.Entry(form, width=25)
        self.stock_codigo.grid(row=0, column=1, padx=6)

        ttk.Label(form, text="Cantidad:").grid(row=0, column=2, sticky="w")
        self.stock_cantidad = ttk.Entry(form, width=10)
        self.stock_cantidad.insert(0, "1")
        self.stock_cantidad.grid(row=0, column=3, padx=6)

        ttk.Button(form, text="+ Sumar (Entrada)", command=self._sumar_stock).grid(row=0, column=4, padx=4)
        ttk.Button(form, text="− Restar (Salida)", style="Danger.TButton", command=self._restar_stock
                   ).grid(row=0, column=5, padx=4)
        self.lbl_stock_codigo = ttk.Label(form, text="", style="Muted.TLabel")
        self.lbl_stock_codigo.grid(row=1, column=0, columnspan=6, sticky="w", pady=(6, 0))
        self._preparar_campo_codigo(self.stock_codigo, self.stock_cantidad, self.lbl_stock_codigo)

        lector = ttk.LabelFrame(frame, text="Lector USB (foco acá y escaneá para restar 1 unidad)", padding=12)
        lector.pack(fill="x", pady=(0, 10))
        self.lector_entry = ttk.Entry(lector, width=40, font=("Segoe UI", 13))
        self.lector_entry.pack(side="left", padx=6, ipady=2)
        self.lector_entry.bind("<Return>", self._on_lectura_scanner)
        ttk.Button(lector, text="Enfocar lector", command=lambda: self.lector_entry.focus_set()
                   ).pack(side="left")

        stock_actual = ttk.LabelFrame(frame, text="Stock actual", padding=12)
        stock_actual.pack(fill="both", expand=True)

        buscador_fila = ttk.Frame(stock_actual)
        buscador_fila.pack(fill="x", pady=(0, 8))
        ttk.Label(buscador_fila, text="Buscar:").pack(side="left")
        self.stock_actual_buscar = ttk.Entry(buscador_fila)
        self.stock_actual_buscar.pack(side="left", fill="x", expand=True, padx=6)
        self._pausa_stock = buscar_con_pausa(self, self.stock_actual_buscar,
                                              self._refrescar_stock_actual)

        self.tree_stock_actual = ttk.Treeview(
            stock_actual, columns=("codigo", "nombre", "stock"), show="headings", height=16)
        self.tree_stock_actual.heading("codigo", text="Código")
        self.tree_stock_actual.heading("nombre", text="Nombre")
        self.tree_stock_actual.heading("stock", text="Stock actual")
        self.tree_stock_actual.column("codigo", width=130)
        self.tree_stock_actual.column("nombre", width=420)
        self.tree_stock_actual.column("stock", width=110, anchor="center")
        estriar_treeview(self.tree_stock_actual)
        self.tree_stock_actual.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_stock_actual)

        self._refrescar_stock_actual()


    # ------------------------------------------------------------------ #
    # Actualización de precios (lo que antes era editar el Excel a mano)
    # ------------------------------------------------------------------ #
    # Campos calculados: Costo S/IVA -> Precio Costo -> % Ganancia ->
    # Precio Venta Final. Solo el precio final es obligatorio; el resto es
    # opcional y se deduce (ver pos_core/precios.py, que tiene la lógica y
    # sus tests). Lo que se recalcula depende de qué campo tocó el dueño,
    # que es lo único que no obliga a adivinar qué quiso hacer.
    # ------------------------------------------------------------------ #
    CAMPOS_PRECIO = (
        ("costo_sin_iva", "Costo S/IVA:"),
        ("precio_costo", "Precio Costo:"),
        ("margen", "% Ganancia:"),
        ("precio_final", "Precio Venta Final:"),
    )

    def _armar_precios(self, frame):
        caja = ttk.LabelFrame(frame, text="Actualización de precios", padding=12)
        caja.pack(fill="x", pady=(0, 10))

        # --- buscador / lector ---
        fila_buscar = ttk.Frame(caja)
        fila_buscar.pack(fill="x", pady=(0, 8))
        ttk.Label(fila_buscar, text="Escaneá o buscá (código o nombre):").pack(side="left")
        self.precio_buscar = ttk.Entry(fila_buscar, font=("Segoe UI", 12), width=34)
        self.precio_buscar.pack(side="left", padx=8, ipady=3)
        self.precio_buscar.bind("<Return>", self._buscar_para_precios)
        ttk.Button(fila_buscar, text="Buscar", command=self._buscar_para_precios).pack(side="left")
        ttk.Button(fila_buscar, text="Limpiar", command=self._limpiar_precios).pack(side="left", padx=6)

        # En su propia fila y a lo ancho: es el cartel que confirma QUÉ se
        # escaneó y qué se guardó, así que no puede quedar cortado por un
        # nombre largo (que es justo lo que pasa con los nombres reales).
        self.lbl_precio_estado = ttk.Label(caja, text="", style="Muted.TLabel", anchor="w")
        self.lbl_precio_estado.pack(fill="x", pady=(0, 6))

        # --- lista de coincidencias (solo aparece si hay varias) ---
        self.marco_candidatos = ttk.Frame(caja)
        self.tree_candidatos = ttk.Treeview(
            self.marco_candidatos, columns=("codigo", "nombre", "precio", "costo"),
            show="headings", height=5)
        for col, txt, ancho in (("codigo", "Código", 130), ("nombre", "Nombre", 360),
                                 ("precio", "Precio venta", 120), ("costo", "Precio costo", 120)):
            self.tree_candidatos.heading(col, text=txt)
            self.tree_candidatos.column(col, width=ancho,
                                         anchor="e" if col in ("precio", "costo") else "w")
        estriar_treeview(self.tree_candidatos)
        self.tree_candidatos.pack(fill="x")
        agregar_scroll_vertical(self.tree_candidatos)
        self.tree_candidatos.bind("<Double-1>", self._elegir_candidato)
        self.tree_candidatos.bind("<Return>", self._elegir_candidato)

        # --- datos del producto ---
        datos = ttk.Frame(caja)
        datos.pack(fill="x")

        ttk.Label(datos, text="Código:").grid(row=0, column=0, sticky="w", pady=3)
        self.precio_codigo = ttk.Entry(datos, width=18, state="readonly")
        self.precio_codigo.grid(row=0, column=1, sticky="w", padx=(4, 16))

        ttk.Label(datos, text="Nombre:").grid(row=0, column=2, sticky="w", pady=3)
        self.precio_nombre = ttk.Entry(datos, width=44)
        self.precio_nombre.grid(row=0, column=3, columnspan=3, sticky="w", padx=4)

        ttk.Label(datos, text="Rubro:").grid(row=1, column=0, sticky="w", pady=3)
        self.precio_rubro = ttk.Combobox(datos, width=16)
        self.precio_rubro.grid(row=1, column=1, sticky="w", padx=(4, 16))

        ttk.Label(datos, text="Subrubro:").grid(row=1, column=2, sticky="w", pady=3)
        self.precio_subrubro = ttk.Combobox(datos, width=16)
        self.precio_subrubro.grid(row=1, column=3, sticky="w", padx=4)

        # --- los cuatro números ---
        self.entradas_precio = {}
        for i, (clave, etiqueta) in enumerate(self.CAMPOS_PRECIO):
            destacado = clave == "precio_final"
            ttk.Label(datos, text=etiqueta,
                      style="Header.TLabel" if destacado else "TLabel"
                      ).grid(row=2 + i, column=0, sticky="w", pady=3)
            entrada = ttk.Entry(datos, width=14,
                                 font=("Segoe UI", 13, "bold") if destacado else ("Segoe UI", 11))
            entrada.grid(row=2 + i, column=1, sticky="w", padx=(4, 16), pady=2)
            # Se recalcula al salir del campo o al apretar Enter, nunca a
            # cada tecla: ver números cambiar solos mientras se escribe es
            # exactamente lo que hace que una pantalla se sienta rota.
            entrada.bind("<FocusOut>", lambda e, c=clave: self._recalcular_precios(c))
            entrada.bind("<FocusIn>", lambda e, c=clave: self._anotar_texto_precio(c))
            self.entradas_precio[clave] = entrada
        self._texto_precio_visto = {}

        ttk.Label(datos, text="(opcional — con el precio final alcanza)", style="Muted.TLabel"
                  ).grid(row=2, column=2, columnspan=2, sticky="w", padx=4)

        self.lbl_precio_anterior = ttk.Label(datos, text="", style="Muted.TLabel")
        self.lbl_precio_anterior.grid(row=3, column=2, columnspan=2, sticky="w", padx=4)
        self.lbl_precio_actualizado = ttk.Label(datos, text="", style="Muted.TLabel")
        self.lbl_precio_actualizado.grid(row=4, column=2, columnspan=2, sticky="w", padx=4)

        botones = ttk.Frame(caja)
        botones.pack(fill="x", pady=(10, 0))
        self.btn_guardar_precio = ttk.Button(botones, text="GUARDAR CAMBIOS",
                                              style="Accent.TButton", command=self._guardar_precios)
        self.btn_guardar_precio.pack(side="left")
        ttk.Label(botones, text="Enter pasa al campo siguiente; en GUARDAR CAMBIOS, Enter guarda. "
                                "Después escaneá el próximo, no hace falta limpiar.",
                  style="Muted.TLabel").pack(side="left", padx=12)
        self._encadenar_enter_precios()

        self._producto_en_precios = None
        self._mostrar_candidatos([])
        self._precios_habilitar(False)

    def _encadenar_enter_precios(self):
        """Enter completa el campo y pasa al siguiente, hasta GUARDAR CAMBIOS.

        Pedido de Leo: cargar Costo, Enter, el próximo número, Enter... sin
        tocar el mouse, y en el botón un Enter más guarda. Va también el Enter
        del teclado numérico (KP_Enter), que es donde se tipean los precios y
        que Tk trata como otra tecla. Un ttk.Button no se aprieta con Enter
        (solo con la barra), así que se le enseña acá.
        """
        orden = [self.precio_nombre, self.precio_rubro, self.precio_subrubro]
        orden += [self.entradas_precio[c] for c, _ in self.CAMPOS_PRECIO]
        orden.append(self.btn_guardar_precio)
        for actual, siguiente in zip(orden, orden[1:]):
            clave = next((c for c, e in self.entradas_precio.items() if e is actual), None)
            manejador = (lambda e, c=clave, s=siguiente: self._enter_en_precio(c, s))
            for tecla in ("<Return>", "<KP_Enter>"):
                actual.bind(tecla, manejador)

        def _guardar_con_enter(event=None):
            self.btn_guardar_precio.invoke()   # invoke() no hace nada si está deshabilitado
            return "break"
        for tecla in ("<Return>", "<KP_Enter>"):
            self.btn_guardar_precio.bind(tecla, _guardar_con_enter)
        self.precio_buscar.bind("<KP_Enter>", self._buscar_para_precios)

    def _enter_en_precio(self, clave, siguiente):
        # Se recalcula ANTES de moverse, así el campo siguiente ya muestra el
        # número deducido (el FocusOut lo volvería a hacer, con el mismo
        # resultado: es la misma cuenta sobre los mismos valores).
        if clave is not None:
            self._recalcular_precios(clave)
        siguiente.focus_set()
        if isinstance(siguiente, ttk.Entry):   # Combobox también es un Entry
            siguiente.selection_range(0, "end")   # tipear reemplaza lo que había
        return "break"

    # ---------------- helpers de la sección de precios ---------------- #
    def _precios_habilitar(self, habilitado: bool):
        estado = "normal" if habilitado else "disabled"
        for entrada in self.entradas_precio.values():
            entrada.config(state=estado)
        for w in (self.precio_nombre, self.precio_rubro, self.precio_subrubro,
                  self.btn_guardar_precio):
            w.config(state=estado)

    def _mostrar_candidatos(self, candidatos: list):
        for fila in self.tree_candidatos.get_children():
            self.tree_candidatos.delete(fila)
        if not candidatos:
            self.marco_candidatos.pack_forget()
            return
        for i, p in enumerate(candidatos):
            self.tree_candidatos.insert(
                "", "end", iid=p["codigo"],
                values=(p["codigo"], p["nombre"], f"${(p.get('precio_venta') or 0):.2f}",
                        # Sin costo cargado va una raya, no "$0.00": un 0 parece
                        # un dato real (misma convención que los campos de abajo).
                        f"${float(p['precio_compra']):.2f}" if p.get("precio_compra") else "—"),
                tags=(tag_fila(i),))
        self.marco_candidatos.pack(fill="x", pady=(0, 8))

    def _texto_precio(self, valor):
        return "" if valor in (None, "") else f"{float(valor):.2f}"

    def _buscar_para_precios(self, event=None):
        termino = self.precio_buscar.get().strip()
        if not termino:
            return "break"
        try:
            res = self.backend.precios.buscar_para_precios(termino)
        except RemoteError as e:
            messagebox.showerror("Sin conexión", str(e))
            return "break"
        if res.get("producto"):
            self._cargar_producto_en_precios(res["producto"])
        elif res.get("candidatos"):
            self._mostrar_candidatos(res["candidatos"])
            self.lbl_precio_estado.config(
                text=f"{len(res['candidatos'])} coincidencias — elegí una de la lista")
            self._precios_habilitar(False)
        else:
            self._mostrar_candidatos([])
            self._precios_habilitar(False)
            self.lbl_precio_estado.config(text="No se encontró ningún producto con eso.")
        return "break"

    def _elegir_candidato(self, event=None):
        seleccion = self.tree_candidatos.selection() or self.tree_candidatos.focus()
        codigo = seleccion[0] if isinstance(seleccion, tuple) and seleccion else seleccion
        if not codigo:
            return "break"
        try:
            self._cargar_producto_en_precios(self.backend.precios.obtener_para_precios(codigo))
        except Exception as e:
            messagebox.showerror("No se pudo abrir el producto", str(e))
        return "break"

    def _cargar_producto_en_precios(self, producto: dict):
        """Deja la pantalla con los datos guardados hoy de ese producto."""
        self._producto_en_precios = producto
        self._mostrar_candidatos([])
        self._precios_habilitar(True)

        self.precio_codigo.config(state="normal")
        self.precio_codigo.delete(0, "end")
        self.precio_codigo.insert(0, producto["codigo"])
        self.precio_codigo.config(state="readonly")

        self.precio_nombre.delete(0, "end")
        self.precio_nombre.insert(0, producto.get("nombre") or "")

        try:
            self.precio_rubro["values"] = self.backend.precios.listar_rubros()
            self.precio_subrubro["values"] = self.backend.precios.listar_subrubros()
        except Exception:
            pass    # el desplegable es una comodidad, no puede frenar la carga
        self.precio_rubro.set(producto.get("categoria") or "")
        self.precio_subrubro.set(producto.get("subrubro") or "")

        valores = {
            "costo_sin_iva": producto.get("costo_sin_iva"),
            "precio_costo": producto.get("precio_compra"),
            "margen": producto.get("margen_ganancia"),
            "precio_final": producto.get("precio_venta"),
        }
        for clave, entrada in self.entradas_precio.items():
            entrada.delete(0, "end")
            valor = valores.get(clave)
            # Un 0 guardado es "nunca se cargó": se muestra vacío para que
            # el dueño vea de un vistazo qué falta, en vez de un 0.00 que
            # parece un dato real.
            if valor not in (None, "") and float(valor) != 0:
                entrada.insert(0, self._texto_precio(valor))
            self._texto_precio_visto[clave] = entrada.get().strip()

        self.lbl_precio_anterior.config(
            text=f"Precio actual: ${float(producto.get('precio_venta') or 0):.2f}")
        actualizado = (producto.get("actualizado_en") or "")[:16].replace("T", " ")
        self.lbl_precio_actualizado.config(
            text=f"Última actualización: {actualizado}" if actualizado else "")
        self.lbl_precio_estado.config(text=f"✔ {producto.get('nombre') or ''}")

        self.precio_buscar.delete(0, "end")
        self.entradas_precio["precio_final"].focus_set()
        self.entradas_precio["precio_final"].selection_range(0, "end")

    def _anotar_texto_precio(self, clave: str):
        self._texto_precio_visto[clave] = self.entradas_precio[clave].get().strip()

    def _recalcular_precios(self, campo_cambiado: str):
        """Completa los otros tres números a partir del que se acaba de tocar.

        Solo si el campo CAMBIÓ desde que se entró en él. Con los costos del
        sistema viejo cargados, pasar por un campo sin tocarlo (con Enter o
        Tab) recalculaba la cadena entera y el precio final quedaba con
        centavos que nadie puso ($4601 pasaba a $4600.73): el sistema viejo
        guarda el precio redondo, no la cuenta exacta.
        """
        if self._producto_en_precios is None:
            return
        entrada = self.entradas_precio[campo_cambiado]
        if entrada.get().strip() == self._texto_precio_visto.get(campo_cambiado):
            return
        actuales = {c: e.get() for c, e in self.entradas_precio.items()}
        try:
            from pos_core import precios as _precios
            resultado = _precios.recalcular(
                costo_sin_iva=actuales["costo_sin_iva"], precio_costo=actuales["precio_costo"],
                margen=actuales["margen"], precio_final=actuales["precio_final"],
                cambio=campo_cambiado)
        except Exception:
            return   # un número raro nunca puede trabar la pantalla
        for clave, entrada in self.entradas_precio.items():
            valor = resultado.get(clave)
            texto = self._texto_precio(valor)
            # Se reescribe siempre el campo tocado (así el dueño VE cómo se
            # interpretó lo que escribió: "1.500" queda "1500.00" y se nota
            # al instante si se entendió mal) y los que cambiaron de valor.
            if entrada.get().strip() != texto and (clave == campo_cambiado or texto):
                entrada.delete(0, "end")
                if texto:
                    entrada.insert(0, texto)
        # Lo que quedó es lo "visto": volver a salir del campo no recalcula de nuevo.
        for clave, e in self.entradas_precio.items():
            self._texto_precio_visto[clave] = e.get().strip()

    def _guardar_precios(self):
        if self._producto_en_precios is None:
            return
        try:
            guardado = self.backend.precios.actualizar_precios(
                codigo=self._producto_en_precios["codigo"],
                nombre=self.precio_nombre.get(),
                categoria=self.precio_rubro.get(),
                subrubro=self.precio_subrubro.get(),
                costo_sin_iva=self.entradas_precio["costo_sin_iva"].get(),
                precio_costo=self.entradas_precio["precio_costo"].get(),
                margen=self.entradas_precio["margen"].get(),
                precio_final=self.entradas_precio["precio_final"].get(),
                usuario=USUARIO, origen=ORIGEN)
        except Exception as e:
            messagebox.showerror("No se pudo guardar", str(e))
            return

        self._producto_en_precios = guardado
        self.lbl_precio_estado.config(
            text=f"✔ Guardado: {guardado['nombre']} → ${float(guardado['precio_venta']):.2f}")
        self.lbl_precio_anterior.config(text=f"Precio actual: ${float(guardado['precio_venta']):.2f}")
        actualizado = (guardado.get("actualizado_en") or "")[:16].replace("T", " ")
        self.lbl_precio_actualizado.config(text=f"Última actualización: {actualizado}")
        self._refrescar_stock_actual()
        # Listo para el siguiente: el dueño escanea y sigue, sin tocar nada.
        self.precio_buscar.focus_set()

    def _limpiar_precios(self):
        self._producto_en_precios = None
        self._mostrar_candidatos([])
        self.precio_codigo.config(state="normal")
        self.precio_codigo.delete(0, "end")
        self.precio_codigo.config(state="readonly")
        self.precio_nombre.delete(0, "end")
        self.precio_rubro.set("")
        self.precio_subrubro.set("")
        for entrada in self.entradas_precio.values():
            entrada.delete(0, "end")
        self.lbl_precio_estado.config(text="")
        self.lbl_precio_anterior.config(text="")
        self.lbl_precio_actualizado.config(text="")
        self._precios_habilitar(False)
        self.precio_buscar.delete(0, "end")
        self.precio_buscar.focus_set()


    # ------------------------------------------------------------------ #
    # Lector de código de barras en TODO campo de código del panel
    #
    # Un lector USB es un teclado: escribe el código y manda Enter. Sin
    # esto, ese Enter no hacía nada y el dueño tenía que soltar el lector
    # e ir al mouse en cada producto. Ahora el Enter avanza solo al campo
    # siguiente (nunca dispara la acción: un escaneo de más no puede
    # sumar stock ni crear una oferta sin que el dueño lo confirme) y, de
    # paso, muestra el nombre del producto para que se vea al instante si
    # se escaneó el que se quería.
    # ------------------------------------------------------------------ #
    def _preparar_campo_codigo(self, entrada, siguiente=None, etiqueta=None):
        def _al_escanear(_event=None):
            codigo = entrada.get().strip()
            if codigo and etiqueta is not None:
                etiqueta.config(text=self._nombre_de_codigo(codigo))
            if siguiente is not None:
                siguiente.focus_set()
                try:
                    siguiente.selection_range(0, "end")
                except Exception:
                    pass    # los Combobox no tienen selection_range
            return "break"

        entrada.bind("<Return>", _al_escanear)
        entrada.bind("<KP_Enter>", _al_escanear)
        if etiqueta is not None:
            entrada.bind("<FocusOut>",
                          lambda e: etiqueta.config(text=self._nombre_de_codigo(entrada.get().strip())))

    def _nombre_de_codigo(self, codigo: str) -> str:
        """Nombre del producto de ese código, para mostrar al lado del campo."""
        if not codigo:
            return ""
        try:
            res = self.backend.precios.buscar_para_precios(codigo)
        except Exception:
            return ""     # sin conexión el campo sigue andando, solo sin ayuda
        producto = res.get("producto")
        if producto and producto.get("codigo") == codigo:
            return f"✔ {producto['nombre']}"
        return "— sin producto con ese código —"

    def _on_cambio_pestana(self, event=None):
        if self.nb.select() == str(self.tab_stock):
            self._refrescar_stock_actual()
        elif self.tab_depositos is not None and self.nb.select() == str(self.tab_depositos):
            self._refrescar_depositos()
        elif self.tab_vencimientos is not None and self.nb.select() == str(self.tab_vencimientos):
            self._refrescar_vencimientos()

    def _refrescar_stock_actual(self):
        for row in self.tree_stock_actual.get_children():
            self.tree_stock_actual.delete(row)
        termino = self.stock_actual_buscar.get().strip()
        rows = self.backend.products.listar_stock(termino or None)
        for i, r in enumerate(rows):
            self.tree_stock_actual.insert("", "end", values=(r["codigo"], r["nombre"], r["stock"]),
                                           tags=(tag_fila(i),))

    def _cantidad_de_stock(self):
        """La cantidad tipeada en la pestaña Stock, o None (ya avisado) si no
        es un entero. Antes el cartel mostraba el error de Python tal cual:
        "invalid literal for int() with base 10: '1.000'"."""
        cantidad = _leer_entero(self.stock_cantidad.get())
        if cantidad is None:
            messagebox.showerror(
                "Cantidad inválida",
                "Poné la cantidad en números enteros, sin puntos ni comas (por ejemplo 12).")
        return cantidad

    def _sumar_stock(self):
        cantidad = self._cantidad_de_stock()
        if cantidad is None:
            return
        try:
            self.backend.stock_service.sumar_stock_manual(
                self.stock_codigo.get().strip(), cantidad,
                usuario=USUARIO, origen=ORIGEN)
            self._refrescar_stock_actual()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _restar_stock(self):
        cantidad = self._cantidad_de_stock()
        if cantidad is None:
            return
        try:
            self.backend.stock_service.restar_stock_manual(
                self.stock_codigo.get().strip(), cantidad,
                usuario=USUARIO, origen=ORIGEN)
            self._refrescar_stock_actual()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _on_lectura_scanner(self, event=None):
        codigo = self.lector_entry.get().strip()
        self.lector_entry.delete(0, "end")
        if not codigo:
            return
        try:
            self.backend.stock_service.restar_stock_por_lector(codigo, usuario=USUARIO, origen=ORIGEN)
            self._refrescar_stock_actual()
        except Exception as e:
            messagebox.showerror("Error con el lector", f"{codigo}: {e}")

    @staticmethod
    def _recalcular_si_es_costo(cadena, campo):
        clave = cadena.clave_de(campo)
        if clave is not None:
            cadena.recalcular(clave)

    def _dar_de_alta(self, *, codigo, nombre, stock_texto, cadena, proveedor="", marca="",
                     categoria="", parent=None):
        """El alta, con los costos de la cadena. Devuelve True si se creó (y ya
        avisó); False si no (y ya dijo por qué). La usan el alta de la pestaña
        Stock y el alta desde Filtros al escanear un código que no existe."""
        cadena.recalcular()     # el último número pudo quedar sin "salir" del campo
        malos = cadena.ilegibles()
        # "1.500" es mil quinientos (como en la pestaña Precios), no 1,5.
        valores = cadena.valores()
        precio = valores["precio_final"] if valores["precio_final"] is not None else 0.0
        stock_inicial = _leer_entero(stock_texto or "0")
        if malos or stock_inicial is None:
            que = ", ".join(malos + ([] if stock_inicial is not None else ["Stock inicial"]))
            messagebox.showerror("Error", f"Precio y stock inicial tienen que ser números (revisá: {que}).",
                                 parent=parent or self)
            return False
        extras = {}
        if cadena.hay_costos():
            # Solo si se cargó alguno: un alta sin costos tiene que seguir
            # andando contra una PC del local que todavía no los conoce.
            extras = {"costo_sin_iva": valores["costo_sin_iva"], "precio_costo": valores["precio_costo"],
                      "margen": valores["margen"]}
        try:
            self.backend.products.crear_producto(
                codigo=codigo, nombre=nombre, precio_venta=precio, stock_inicial=stock_inicial,
                proveedor=proveedor, marca=marca, categoria=categoria,
                usuario=USUARIO, origen=ORIGEN, **extras)
        except (ValueError, RemoteError) as e:
            texto = str(e)
            if extras and ("unexpected keyword" in texto or "argumento inesperado" in texto):
                texto = ("La PC del local todavía no tiene esta versión: no sabe guardar los costos "
                         "en el alta. Hay que correr el Actualizador ahí. Mientras tanto, dá de alta "
                         "el producto sin costos y cargáselos en Precios.")
            messagebox.showerror("No se pudo crear el producto", texto, parent=parent or self)
            return False
        return True

    def _crear_producto_nuevo(self):
        codigo = self.alta_codigo.get().strip()
        if not self._dar_de_alta(codigo=codigo, nombre=self.alta_nombre.get(),
                                 stock_texto=self.alta_stock.get(), cadena=self.alta_costos,
                                 proveedor=self.alta_proveedor.get().strip(),
                                 marca=self.alta_marca.get().strip(),
                                 categoria=self.alta_categoria.get().strip()):
            return
        for entry in (self.alta_codigo, self.alta_nombre, self.alta_proveedor,
                      self.alta_marca, self.alta_categoria):
            entry.delete(0, "end")
        self.alta_costos.limpiar()
        self.alta_stock.delete(0, "end")
        self.alta_stock.insert(0, "0")
        self.lbl_alta_codigo.config(text="")
        self._refrescar_stock_actual()
        messagebox.showinfo("Producto creado", "El producto nuevo ya está disponible en la Caja.")
        self.alta_codigo.focus_set()

    # ------------------------------------------------------------------ #
    # Filtros 100% manuales (el dueño elige producto por producto) +
    # edición masiva sobre el filtro armado/cargado
    # ------------------------------------------------------------------ #
    def _armar_bulk(self, frame):
        guardados = ttk.LabelFrame(frame, text="Filtros guardados", padding=10)
        guardados.pack(fill="x", pady=(0, 10))

        # Buscador: al traer los grupos del sistema viejo la lista pasó de un
        # puñado de filtros a ~700 (uno por producto que tiene varios códigos
        # de barras). Desplazar 700 entradas para encontrar "SAPHIRUS" no es
        # viable, así que se escribe y quedan los que coinciden.
        buscador = ttk.Frame(guardados)
        buscador.pack(fill="x", pady=(0, 8))
        ttk.Label(buscador, text="Buscar:").pack(side="left", padx=(0, 6))
        self.buscar_filtro = ttk.Entry(buscador)
        self.buscar_filtro.pack(side="left", fill="x", expand=True)
        self.buscar_filtro.bind("<KeyRelease>", lambda e: self._refrescar_lista_filtros())
        self.cuenta_filtros = ttk.Label(buscador, text="", style="Muted.TLabel")
        self.cuenta_filtros.pack(side="left", padx=(8, 0))

        fila = ttk.Frame(guardados)
        fila.pack(fill="x")
        # Una lista que muestra el filtro elegido en negrita (un tk.Listbox no
        # puede: no deja cambiar la letra de un renglón solo).
        self.lista_filtros = ListaElegible(fila, height=6)
        self.lista_filtros.pack(side="left", fill="x", expand=True, padx=(0, 10))
        agregar_scroll_vertical(self.lista_filtros)
        # Doble clic = cargar: con la lista larga, ir hasta el botón cada vez
        # es una vuelta de más.
        self.lista_filtros.bind("<Double-Button-1>", lambda e: self._cargar_filtro_guardado())
        ttk.Button(fila, text="Cargar", command=self._cargar_filtro_guardado).pack(side="left", padx=2)
        ttk.Button(fila, text="Nuevo (vaciar)", command=self._nuevo_filtro).pack(side="left", padx=2)
        ttk.Button(fila, text="Eliminar", style="Danger.TButton", command=self._eliminar_filtro_guardado
                   ).pack(side="left", padx=2)
        self._refrescar_lista_filtros()

        picker = ttk.Frame(frame)
        picker.pack(fill="both", expand=True, pady=(0, 10))

        izq = ttk.LabelFrame(picker, text="Todos los productos  (doble clic = agregar)", padding=8)
        izq.pack(side="left", fill="both", expand=True, padx=(0, 6))
        buscador_fila = ttk.Frame(izq)
        buscador_fila.pack(fill="x", pady=(0, 6))
        self.picker_buscar = ttk.Entry(buscador_fila)
        self.picker_buscar.pack(side="left", fill="x", expand=True)
        self._pausa_picker = buscar_con_pausa(self, self.picker_buscar,
                                               self._refrescar_picker_todos)
        # height es el MÍNIMO, no el tamaño fijo: con fill/expand estas dos
        # listas crecen solas cuando hay lugar. Se dejan bajas a propósito
        # para que en la pantalla del cliente (1366x768) la fila de
        # "Aplicar %" — que es el punto de esta pestaña — entre sin tener
        # que scrollear.
        self.picker_todos = ttk.Treeview(izq, columns=("codigo", "nombre"), show="headings", height=8)
        self.picker_todos.heading("codigo", text="Código")
        self.picker_todos.heading("nombre", text="Nombre")
        self.picker_todos.column("codigo", width=110)
        self.picker_todos.column("nombre", width=260)
        estriar_treeview(self.picker_todos)
        self.picker_todos.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.picker_todos)
        self.picker_todos.bind("<Double-1>", self._agregar_a_filtro)

        der = ttk.LabelFrame(picker, text="En este filtro  (doble clic = quitar)", padding=8)
        der.pack(side="left", fill="both", expand=True, padx=(6, 0))
        # Escanear suma el producto al filtro, sin buscarlo en la lista de la
        # izquierda; si el código no existe, se ofrece darlo de alta (pedido
        # de Leo, 24/12/2026).
        escaneo_fila = ttk.Frame(der)
        escaneo_fila.pack(fill="x", pady=(0, 6))
        ttk.Label(escaneo_fila, text="Escaneá para agregar:").pack(side="left")
        self.filtro_escaneo = ttk.Entry(escaneo_fila, width=18)
        self.filtro_escaneo.pack(side="left", padx=6)
        for tecla in ("<Return>", "<KP_Enter>"):
            self.filtro_escaneo.bind(tecla, self._escanear_para_filtro)
        self.lbl_filtro_escaneo = ttk.Label(escaneo_fila, text="", style="Muted.TLabel")
        self.lbl_filtro_escaneo.pack(side="left", fill="x", expand=True)
        self.bulk_tree = ttk.Treeview(der, columns=("codigo", "nombre", "precio"), show="headings", height=8)
        for col, txt, w in [("codigo", "Código", 100), ("nombre", "Nombre", 220), ("precio", "Precio", 90)]:
            self.bulk_tree.heading(col, text=txt)
            self.bulk_tree.column(col, width=w)
        estriar_treeview(self.bulk_tree)
        self.bulk_tree.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.bulk_tree)
        self.bulk_tree.bind("<Double-1>", self._quitar_de_filtro)

        guardar_fila = ttk.Frame(frame)
        guardar_fila.pack(fill="x", pady=(0, 10))
        ttk.Label(guardar_fila, text="Nombre del filtro:").pack(side="left")
        self.nombre_filtro = ttk.Entry(guardar_fila, width=30)
        self.nombre_filtro.pack(side="left", padx=6)
        ttk.Button(guardar_fila, text="Guardar filtro", style="Accent.TButton",
                   command=self._guardar_filtro_actual).pack(side="left")

        acciones = ttk.LabelFrame(frame, text="Aplicar a los productos del filtro (o a los que selecciones)",
                                   padding=10)
        acciones.pack(fill="x")
        ttk.Label(acciones, text="% (ej. 3 o -5):").grid(row=0, column=0)
        self.bulk_pct = ttk.Entry(acciones, width=8)
        self.bulk_pct.grid(row=0, column=1, padx=4)
        ttk.Button(acciones, text="Aplicar %", style="Accent.TButton", command=self._aplicar_bulk_pct
                   ).grid(row=0, column=2, padx=8)

        ttk.Label(acciones, text="$ fijo (ej. 100 o -50):").grid(row=0, column=3)
        self.bulk_fijo = ttk.Entry(acciones, width=8)
        self.bulk_fijo.grid(row=0, column=4, padx=4)
        ttk.Button(acciones, text="Aplicar $", command=self._aplicar_bulk_fijo).grid(row=0, column=5, padx=8)

        self._armar_costos_filtro(frame)
        self._refrescar_picker_todos()

    def _refrescar_picker_todos(self):
        termino = self.picker_buscar.get().strip()
        for row in self.picker_todos.get_children():
            self.picker_todos.delete(row)
        rows = self.backend.products.listar_para_filtro(termino or None)
        for i, p in enumerate(rows):
            self.filtro_nombres[p["codigo"]] = (p["nombre"], p["precio_venta"])
            self.filtro_costos[p["codigo"]] = p.get("precio_compra")
            self.picker_todos.insert("", "end", values=(p["codigo"], p["nombre"]), tags=(tag_fila(i),))

    def _refrescar_bulk_tree(self):
        for row in self.bulk_tree.get_children():
            self.bulk_tree.delete(row)
        for i, codigo in enumerate(self.filtro_codigos):
            nombre, precio = self.filtro_nombres.get(codigo, ("?", 0))
            self.bulk_tree.insert("", "end", values=(codigo, nombre, f"{precio:.2f}"), tags=(tag_fila(i),))
        if hasattr(self, "tree_costos"):
            self._refrescar_costos_filtro()

    def _anotar_producto(self, p: dict):
        """Lo que se sabe de un producto del filtro, de una fila completa."""
        self.filtro_datos[p["codigo"]] = dict(p)
        self.filtro_nombres[p["codigo"]] = (p["nombre"], p["precio_venta"])
        self.filtro_costos[p["codigo"]] = p.get("precio_compra")

    def _completar_datos(self, codigos):
        """Trae la fila completa (con los costos) de los que todavía no la
        tienen: la lista de la izquierda trae solo nombre, precio y costo."""
        faltan = [c for c in codigos if "margen_ganancia" not in self.filtro_datos.get(c, {})]
        if not faltan:
            return
        try:
            filas = self.backend.filters.aplicar_filtro({"tipo": "manual", "codigos": faltan})
        except Exception:
            return    # sin conexión, el apartado de costos muestra lo que se sabe
        for p in filas:
            self._anotar_producto(p)

    def _agregar_a_filtro(self, event=None):
        sel = self.picker_todos.selection()
        if not sel:
            return
        codigo = str(self.picker_todos.item(sel[0], "values")[0])
        if codigo not in self.filtro_codigos:
            self.filtro_codigos.append(codigo)
            self._completar_datos([codigo])
            self._refrescar_bulk_tree()

    def _quitar_de_filtro(self, event=None):
        sel = self.bulk_tree.selection()
        if not sel:
            return
        codigo = self.bulk_tree.item(sel[0], "values")[0]
        self.filtro_codigos = [c for c in self.filtro_codigos if c != codigo]
        self._refrescar_bulk_tree()

    def _nuevo_filtro(self):
        self.filtro_codigos = []
        self.nombre_filtro.delete(0, "end")
        self._refrescar_bulk_tree()

    def _refrescar_lista_filtros(self):
        termino = self.buscar_filtro.get().strip().lower()
        self.lista_filtros.delete(0, "end")
        todos = self.backend.filters.listar_filtros_guardados()
        mostrados = [f for f in todos if not termino or termino in f["nombre"].lower()]
        for f in mostrados:
            self.lista_filtros.insert("end", f["nombre"])
        # Decir cuántos hay y cuántos se están viendo: si no, con el buscador
        # puesto parece que se perdieron filtros.
        self.cuenta_filtros.config(
            text=f"{len(mostrados)} de {len(todos)}" if termino else f"{len(todos)} filtros")

    def _cargar_filtro_guardado(self):
        sel = self.lista_filtros.curselection()
        if not sel:
            return
        nombre = self.lista_filtros.get(sel[0])
        guardados = {f["nombre"]: f["definicion"] for f in self.backend.filters.listar_filtros_guardados()}
        definicion = guardados.get(nombre)
        if definicion is None:
            return
        try:
            productos = self.backend.filters.aplicar_filtro(definicion)
        except Exception as e:
            messagebox.showerror("Error cargando filtro", str(e))
            return
        self.filtro_codigos = [p["codigo"] for p in productos]
        for p in productos:
            self._anotar_producto(p)
        self.nombre_filtro.delete(0, "end")
        self.nombre_filtro.insert(0, nombre)
        self._refrescar_bulk_tree()

    def _eliminar_filtro_guardado(self):
        sel = self.lista_filtros.curselection()
        if not sel:
            return
        nombre = self.lista_filtros.get(sel[0])
        if not messagebox.askyesno("Confirmar", f"¿Eliminar el filtro '{nombre}'?"):
            return
        self.backend.filters.eliminar_filtro(nombre)
        self._refrescar_lista_filtros()

    def _guardar_filtro_actual(self):
        nombre = self.nombre_filtro.get().strip()
        if not nombre:
            messagebox.showwarning("Falta el nombre", "Ponele un nombre al filtro antes de guardarlo.")
            return
        if not self.filtro_codigos:
            messagebox.showwarning("Filtro vacío", "Agregá al menos un producto (doble clic en la lista de la izquierda).")
            return
        self.backend.filters.guardar_filtro_manual(nombre, self.filtro_codigos)
        self._refrescar_lista_filtros()
        messagebox.showinfo("Guardado", f"Filtro '{nombre}' guardado con {len(self.filtro_codigos)} productos.")

    def _codigos_seleccionados(self):
        sel = self.bulk_tree.selection()
        if sel:
            return [self.bulk_tree.item(i, "values")[0] for i in sel]
        return list(self.filtro_codigos)

    def _aplicar_bulk_pct(self):
        codigos = self._codigos_seleccionados()
        if not codigos:
            messagebox.showwarning("Nada para aplicar", "Agregá productos al filtro primero.")
            return
        # "10,5" es diez y medio: acá se escribe con coma, y float() a secas lo
        # rechazaba con un "Porcentaje inválido" que no decía por qué. El punto
        # se deja como decimal (no como separador de miles): en un porcentaje
        # nadie escribe "1.500", y leerlo como mil quinientos por ciento sería
        # el peor error posible de esta pantalla.
        try:
            pct = float(self.bulk_pct.get().strip().replace(",", "."))
            if not math.isfinite(pct):
                raise ValueError
        except ValueError:
            messagebox.showerror("Porcentaje inválido",
                                 "Poné el porcentaje en números (por ejemplo 10 o 10,5; "
                                 "con un menos adelante para bajar).")
            return
        if pct == 0:
            messagebox.showwarning("Nada para aplicar", "Un 0 % no cambia ningún precio.")
            return
        if pct <= -100:
            messagebox.showerror("Porcentaje inválido", "Bajar el 100 % o más deja los precios en $ 0.")
            return
        self._aplicar_bulk(codigos, porcentaje=pct)

    def _aplicar_bulk_fijo(self):
        codigos = self._codigos_seleccionados()
        if not codigos:
            messagebox.showwarning("Nada para aplicar", "Agregá productos al filtro primero.")
            return
        monto = leer_numero(self.bulk_fijo.get())   # "1.000" son mil pesos, no uno
        if monto is None:
            messagebox.showerror("Error", "Monto inválido")
            return
        if monto == 0:
            messagebox.showwarning("Nada para aplicar", "Un ajuste de $ 0 no cambia ningún precio.")
            return
        self._aplicar_bulk(codigos, monto_fijo=monto)

    def _precios_en_pantalla(self, codigos):
        """{código: precio que muestra la grilla del filtro}, o None si de
        alguno no se sabe (ahí no se manda nada y queda como siempre)."""
        esperados = {}
        for codigo in codigos:
            dato = self.filtro_nombres.get(codigo)
            if dato is None:
                return None
            esperados[codigo] = dato[1]
        return esperados

    def _costos_en_pantalla(self, codigos):
        """{código: precio de costo que se estaba viendo}, o None si de alguno
        no se sabe (un local viejo no lo manda): ahí el freno mira solo el precio."""
        costos = {}
        for codigo in codigos:
            costo = self.filtro_costos.get(codigo)
            if costo is None:
                return None
            costos[codigo] = float(costo)
        return costos

    @staticmethod
    def _avisos_del_ajuste(vista) -> list:
        """Lo que el dueño tiene que saber ANTES de aplicar, a partir de la vista
        previa (que es la misma cuenta que aplicar). Vacío = nada raro."""
        def ejemplos(filas):
            return "; ".join(f"{f.get('nombre') or f['codigo']}: ${f['precio_anterior']:.0f} -> "
                             f"${f['precio_nuevo']:.0f}" for f in filas[:3])
        ok = [f for f in vista if f.get("ok")]
        avisos = []
        de_mas = [f for f in ok if f.get("sube_de_mas")]
        if de_mas:
            avisos.append(f"{len(de_mas)} suben MÁS DEL DOBLE de lo pedido por el redondeo a la "
                          f"centena (por ejemplo {ejemplos(de_mas)}).")
        sin_cambio = [f for f in ok if f.get("sin_cambio")]
        if sin_cambio:
            avisos.append(f"{len(sin_cambio)} no cambian: la rebaja es más chica que el redondeo a la "
                          f"centena (por ejemplo {ejemplos(sin_cambio)}).")
        bajo = [f for f in ok if f.get("bajo_costo")]
        if bajo:
            avisos.append(f"{len(bajo)} quedan POR DEBAJO DEL COSTO: se venderían a pérdida "
                          f"(por ejemplo {ejemplos(bajo)}).")
        no = [f for f in vista if not f.get("ok")]
        if no:
            motivos = "; ".join(f"{f.get('nombre') or f['codigo']}: {f.get('error', '')}" for f in no[:3])
            avisos.append(f"{len(no)} no se van a tocar ({motivos}).")
        return avisos

    def _confirmar_avisos_del_ajuste(self, codigos, sobre, ajuste) -> bool:
        """Muestra los avisos de la vista previa y pregunta si se aplica igual.
        Sin vista previa (un local viejo, un corte) se sigue como siempre: no
        puede ser lo que frene un ajuste."""
        try:
            vista = self.backend.bulk_edit.previsualizar_ajuste(codigos, sobre=sobre, **ajuste)
        except Exception:
            return True
        avisos = self._avisos_del_ajuste(vista)
        if not avisos:
            return True
        return messagebox.askyesno("Antes de aplicar",
                                   "Ojo con esto:\n\n" + "\n\n".join(avisos) + "\n\n¿Aplicar igual?")

    # Las dos opciones de la ventanita de "¿qué se ajusta?", en el orden en que
    # aparecen. El texto dice qué le pasa a cada número, que es lo que el
    # dueño tiene que poder decidir sin saber cómo se guarda.
    OPCIONES_AJUSTE = (
        (bulk_edit_core.SOBRE_COSTO,
         "Precio de costo  —  subió el proveedor: sube el costo y el precio de venta, "
         "la ganancia queda igual"),
        (bulk_edit_core.SOBRE_GANANCIA,
         "Ganancia  —  el costo queda igual: sube el precio de venta y la ganancia"),
    )

    def _elegir_que_se_ajusta(self, ajuste_texto: str):
        """Ventanita que pregunta si el ajuste va al costo o a la ganancia.

        Se maneja con teclado: flechas para elegir, Enter para confirmar,
        Escape para no hacer nada. Devuelve SOBRE_COSTO, SOBRE_GANANCIA o
        None si se canceló (y entonces no se toca ningún precio).
        """
        ventana = tk.Toplevel(self)
        ventana.title("¿Qué se ajusta?")
        ventana.transient(self)
        ventana.resizable(False, False)
        marco = ttk.Frame(ventana, padding=14)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text=f"¿A qué le aplicás {ajuste_texto}?",
                  style="Header.TLabel").pack(anchor="w", pady=(0, 8))
        lista = tk.Listbox(marco, height=len(self.OPCIONES_AJUSTE), width=92,
                           font=("Segoe UI", 11), activestyle="none",
                           exportselection=False)
        for _, texto in self.OPCIONES_AJUSTE:
            lista.insert("end", texto)
        lista.pack(fill="x")
        lista.selection_set(0)
        lista.activate(0)
        ttk.Label(marco, text="Flechas para elegir  ·  Enter para confirmar  ·  Esc para cancelar",
                  style="Muted.TLabel").pack(anchor="w", pady=(8, 0))

        elegido = {"valor": None}

        def mover(paso):
            actual = (lista.curselection() or (0,))[0]
            nuevo = max(0, min(lista.size() - 1, actual + paso))
            lista.selection_clear(0, "end")
            lista.selection_set(nuevo)
            lista.activate(nuevo)
            return "break"

        def confirmar(event=None):
            sel = lista.curselection()
            if sel:
                elegido["valor"] = self.OPCIONES_AJUSTE[sel[0]][0]
            ventana.destroy()
            return "break"

        def cancelar(event=None):
            ventana.destroy()
            return "break"

        lista.bind("<Up>", lambda e: mover(-1))
        lista.bind("<Down>", lambda e: mover(1))
        lista.bind("<Return>", confirmar)
        lista.bind("<KP_Enter>", confirmar)
        lista.bind("<Double-1>", confirmar)
        ventana.bind("<Escape>", cancelar)
        ventana.protocol("WM_DELETE_WINDOW", cancelar)

        ventana.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - ventana.winfo_reqwidth()) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - ventana.winfo_reqheight()) // 3)
        ventana.geometry(f"+{x}+{y}")
        try:
            ventana.grab_set()
        except tk.TclError:
            pass    # sin grab la ventana anda igual; no puede trabar el Panel
        lista.focus_force()
        self.wait_window(ventana)
        return elegido["valor"]

    def _aplicar_bulk(self, codigos, **ajuste):
        """Aplica el ajuste mandando, con cada código, el precio que el dueño
        está VIENDO en la grilla.

        Un producto cuyo precio guardado ya no es ese no se toca. Es lo que
        hace seguro repetir: desde el Dueño Remoto, un aumento sobre un grupo
        grande (ALMACEN son más de mil productos) puede tardar más que la
        espera de la conexión; el Panel avisaba "sin conexión" —o no avisaba
        nada— mientras el local seguía aplicando, y apretar de nuevo le sumaba
        el aumento OTRA VEZ a lo que ya había subido. La app del celular ya
        trabajaba así; el Panel no.
        """
        if ajuste.get("porcentaje") is not None:
            ajuste_texto = f"el {ajuste['porcentaje']:+g} %".replace(".", ",")
        else:
            ajuste_texto = f"los ${ajuste['monto_fijo']:+.2f}"
        sobre = self._elegir_que_se_ajusta(f"{ajuste_texto} a {len(codigos)} productos")
        if sobre is None:
            return      # canceló: no se toca nada
        if not self._confirmar_avisos_del_ajuste(codigos, sobre, ajuste):
            return      # vio los avisos y no quiso: no se toca nada
        try:
            resultados = self.backend.bulk_edit.aplicar_ajuste_masivo(
                codigos, usuario=USUARIO, origen=ORIGEN,
                esperados=self._precios_en_pantalla(codigos),
                costos_esperados=self._costos_en_pantalla(codigos), sobre=sobre, **ajuste)
        except Exception as e:
            # No se refresca la grilla a propósito: mientras muestre los
            # precios (y costos) de ANTES, repetir no puede sumar el ajuste dos
            # veces. Por eso el cartel dice que NO se recargue: con "sobre el
            # costo" el precio de venta puede no haber cambiado aunque el costo
            # sí, y mirando la grilla no hay forma de darse cuenta.
            messagebox.showerror(
                "No se pudo confirmar el cambio",
                f"{e}\n\n"
                "No se sabe si el cambio llegó a aplicarse (puede estar aplicándose todavía).\n\n"
                "Esperá un minuto y apretá Aplicar de nuevo, con el mismo número y SIN volver a "
                "cargar el filtro: lo que ya se haya aplicado no se toca dos veces, y el cartel "
                "dice cuáles ya estaban.")
            return
        self._mostrar_resultado_bulk(resultados)

    def _mostrar_resultado_bulk(self, resultados):
        ok = [r for r in resultados if r["ok"]]
        fallidos = [r for r in resultados if not r["ok"]]
        cambiados = [r for r in ok if not r.get("sin_cambio")]

        def _linea(r):
            linea = f"{r['codigo']}: venta ${r['precio_anterior']:.2f} -> ${r['precio_nuevo']:.2f}"
            if r.get("costo_nuevo") and r.get("costo_anterior") != r.get("costo_nuevo"):
                linea += f"  (costo ${r['costo_anterior']:.2f} -> ${r['costo_nuevo']:.2f})"
            if "margen_nuevo" in r and abs((r.get("margen_anterior") or 0) - (r["margen_nuevo"] or 0)) >= 0.01:
                linea += f"  (ganancia {r.get('margen_anterior') or 0:g} % -> {r['margen_nuevo']:g} %)"
            return linea
        detalle = "\n".join(_linea(r) for r in cambiados)
        # Lo que el dueño tiene que saber va arriba, antes de la lista.
        notas = []
        sin_costo = sum(1 for r in ok if r.get("nota"))
        if sin_costo:
            # Que se note: el dueño eligió "costo" y a estos no había costo que subirles.
            notas.append(f"{sin_costo} no tenían precio de costo cargado: a esos se les "
                         f"ajustó el precio de venta.")
        sin_cambio = sum(1 for r in ok if r.get("sin_cambio"))
        if sin_cambio:
            notas.append(f"{sin_cambio} quedaron igual: la rebaja era más chica que el redondeo "
                         f"a la centena.")
        bajo_costo = sum(1 for r in ok if r.get("bajo_costo"))
        if bajo_costo:
            notas.append(f"{bajo_costo} quedaron POR DEBAJO DEL COSTO (se venden a pérdida).")
        corregidos = sum(1 for r in ok if r.get("margen_corregido"))
        if corregidos:
            notas.append(f"{corregidos} tenían el % de ganancia desactualizado (no coincidía con el "
                         f"precio): ahora dice el real.")
        if notas:
            detalle = "\n".join(notas) + "\n\n" + detalle
        for r in ok:
            if r["codigo"] in self.filtro_nombres:
                nombre, _ = self.filtro_nombres[r["codigo"]]
                self.filtro_nombres[r["codigo"]] = (nombre, r["precio_nuevo"])
            if "costo_nuevo" in r:
                self.filtro_costos[r["codigo"]] = r["costo_nuevo"]
            self._anotar_resultado_en_costos(r)

        if fallidos:
            # Los que no se tocaron se releen, así la grilla muestra lo que
            # hay guardado de verdad y no el precio viejo que causó el rechazo.
            try:
                actuales = self.backend.filters.aplicar_filtro(
                    {"tipo": "manual", "codigos": [r["codigo"] for r in fallidos]})
                for p in actuales:
                    self._anotar_producto(p)
            except Exception:
                pass    # sin conexión la grilla queda como estaba; el cartel avisa igual
        self._refrescar_bulk_tree()

        if not fallidos:
            messagebox.showinfo("Edición masiva aplicada",
                                 f"{len(cambiados)} productos actualizados.\n\n{detalle[:1500]}")
            return
        # Antes los que fallaban no aparecían en ningún lado: el cartel decía
        # solo cuántos se habían actualizado.
        no_tocados = "\n".join(f"{r['codigo']}: {r.get('error', '')}" for r in fallidos[:15])
        if len(fallidos) > 15:
            no_tocados += f"\n... y {len(fallidos) - 15} más."
        messagebox.showwarning(
            "Edición masiva: hubo productos que NO se tocaron",
            f"{len(cambiados)} productos actualizados.\n"
            f"{len(fallidos)} NO se tocaron:\n\n{no_tocados}\n\n"
            "Si dice que el precio cambió mientras tanto, puede que el cambio ya estuviera "
            "aplicado. La lista ahora muestra el precio guardado: fijate antes de aplicar de nuevo."
            + (f"\n\nActualizados:\n{detalle[:800]}" if ok else ""))

    # ------------------------------------------------------------------ #
    # Filtros: escanear para agregar (y dar de alta lo que no existe) y el
    # apartado de costos del filtro. Pedidos de Leo del 24/12/2026.
    # ------------------------------------------------------------------ #
    def _escanear_para_filtro(self, event=None):
        """Lo escaneado se suma al filtro. Si el código no existe, se abre el
        alta con ese código ya puesto; nunca se crea nada sin que Leo lo vea."""
        codigo = self.filtro_escaneo.get().strip()
        self.filtro_escaneo.delete(0, "end")
        if not codigo:
            return "break"
        if codigo in self.filtro_codigos:
            nombre = self.filtro_nombres.get(codigo, ("?", 0))[0]
            self.lbl_filtro_escaneo.config(text=f"Ya estaba en el filtro: {nombre}")
            self._mostrar_en_filtro(codigo)
            return "break"
        try:
            res = self.backend.precios.buscar_para_precios(codigo)
        except Exception as e:
            self.lbl_filtro_escaneo.config(text=f"No se pudo buscar: {e}")
            return "break"
        producto = res.get("producto")
        # buscar_para_precios resuelve también una coincidencia por nombre:
        # acá solo vale el código exacto.
        if producto and producto.get("codigo") == codigo:
            self._sumar_al_filtro(producto)
        else:
            self.lbl_filtro_escaneo.config(text=f"— {codigo} no está cargado —")
            self._alta_desde_filtro(codigo)
        return "break"

    def _sumar_al_filtro(self, producto: dict):
        self._anotar_producto(producto)
        if producto["codigo"] not in self.filtro_codigos:
            self.filtro_codigos.append(producto["codigo"])
        self._refrescar_bulk_tree()
        self._mostrar_en_filtro(producto["codigo"])
        self.lbl_filtro_escaneo.config(
            text=f"✔ {producto['nombre']} (son {len(self.filtro_codigos)} en el filtro)")
        self.filtro_escaneo.focus_set()

    def _mostrar_en_filtro(self, codigo: str):
        """Deja a la vista el renglón de ese código en "En este filtro"."""
        for fila in self.bulk_tree.get_children():
            if str(self.bulk_tree.item(fila, "values")[0]) == codigo:
                self.bulk_tree.see(fila)
                return

    def _alta_desde_filtro(self, codigo: str):
        """Ventanita de alta para un código escaneado que no existe: nombre,
        stock y los costos (como el alta de la pestaña Stock). Al darlo de
        alta se suma al filtro. Esc o Cancelar no crean nada."""
        ventana = tk.Toplevel(self)
        ventana.title("Producto nuevo")
        ventana.transient(self)
        ventana.resizable(False, False)
        marco = ttk.Frame(ventana, padding=14)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text=f"El código {codigo} no está cargado. Dalo de alta y se suma al filtro.",
                  style="Header.TLabel").pack(anchor="w", pady=(0, 10))
        datos = ttk.Frame(marco)
        datos.pack(fill="x")
        ttk.Label(datos, text="Nombre:").grid(row=0, column=0, sticky="w")
        nombre = ttk.Entry(datos, width=34)
        nombre.grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(datos, text="Stock inicial:").grid(row=0, column=2, sticky="w", padx=(10, 0))
        stock = ttk.Entry(datos, width=8)
        stock.insert(0, "0")
        stock.grid(row=0, column=3, sticky="w", padx=4)
        numeros = ttk.Frame(marco)
        numeros.pack(fill="x", pady=(10, 0))
        cadena = CadenaCostos(numeros)
        ttk.Label(numeros, text="(los costos son opcionales: con el precio de venta alcanza)",
                  style="Muted.TLabel").grid(row=2, column=0, columnspan=5, sticky="w", padx=4)
        botones = ttk.Frame(marco)
        botones.pack(fill="x", pady=(12, 0))

        def dar_de_alta():
            if not self._dar_de_alta(codigo=codigo, nombre=nombre.get(), stock_texto=stock.get(),
                                     cadena=cadena, parent=ventana):
                return
            ventana.destroy()
            try:
                producto = self.backend.precios.buscar_para_precios(codigo).get("producto")
            except Exception:
                producto = None
            if producto and producto.get("codigo") == codigo:
                self._sumar_al_filtro(producto)
            else:
                # Se creó pero no se pudo releer (un corte justo ahí): se suma
                # igual con lo que se escribió; al cargar el filtro se completa.
                self.filtro_codigos.append(codigo)
                self.filtro_nombres[codigo] = (nombre.get().strip(), cadena.valores()["precio_final"] or 0)
                self._refrescar_bulk_tree()
            self._refrescar_picker_todos()

        def cancelar(event=None):
            ventana.destroy()
            self.filtro_escaneo.focus_set()
            return "break"

        boton = ttk.Button(botones, text="Dar de alta y sumar al filtro", style="Accent.TButton",
                           command=dar_de_alta)
        boton.pack(side="left")
        ttk.Button(botones, text="Cancelar", command=cancelar).pack(side="left", padx=8)
        encadenar_enter([nombre, stock, *cadena.orden()], boton,
                        al_pasar=lambda campo: self._recalcular_si_es_costo(cadena, campo))
        ventana.bind("<Escape>", cancelar)
        ventana.protocol("WM_DELETE_WINDOW", cancelar)
        # Para las pruebas (y para quien lea esto): lo que hay adentro.
        ventana.nombre, ventana.stock, ventana.cadena, ventana.boton = nombre, stock, cadena, boton
        self._ventana_alta_filtro = ventana
        try:
            ventana.grab_set()
        except tk.TclError:
            pass    # sin grab la ventana anda igual; no puede trabar el Panel
        nombre.focus_force()
        return ventana

    # Columnas del apartado de costos: lo que Leo quiere ver de cada producto.
    COLUMNAS_COSTOS = (
        ("codigo", "Código", 110, "w"), ("nombre", "Nombre", 250, "w"),
        ("costo_sin_iva", "Costo S/IVA", 95, "e"), ("iva", "IVA", 55, "e"),
        ("precio_costo", "Precio costo", 95, "e"), ("margen", "% Ganancia", 85, "e"),
        ("gana", "Gana $", 80, "e"), ("precio_venta", "Precio venta", 100, "e"),
    )

    def _armar_costos_filtro(self, frame):
        caja = ttk.LabelFrame(frame, text="Costos del filtro (IVA y ganancia)  —  elegí un producto "
                                          "para cambiarle los números", padding=10)
        caja.pack(fill="both", expand=True, pady=(10, 0))
        self.lbl_costos_resumen = ttk.Label(caja, text="", anchor="w")
        self.lbl_costos_resumen.pack(fill="x", pady=(0, 6))

        marco_lista = ttk.Frame(caja)
        marco_lista.pack(fill="both", expand=True)
        self.tree_costos = ttk.Treeview(marco_lista, columns=[c[0] for c in self.COLUMNAS_COSTOS],
                                        show="headings", height=7, selectmode="browse")
        for col, titulo, ancho, lado in self.COLUMNAS_COSTOS:
            self.tree_costos.heading(col, text=titulo)
            self.tree_costos.column(col, width=ancho, anchor=lado)
        estriar_treeview(self.tree_costos)
        pintar_etiqueta(self.tree_costos, "perdida", foreground="danger")
        self.tree_costos.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_costos)
        self.tree_costos.bind("<<TreeviewSelect>>", self._elegir_costo_filtro, add="+")
        # Enter en la lista lleva al primer número del elegido: todo con teclado.
        for tecla in ("<Return>", "<KP_Enter>"):
            self.tree_costos.bind(tecla, lambda e: self._ir_a_editar_costo())

        editar = ttk.Frame(caja)
        editar.pack(fill="x", pady=(8, 0))
        self.lbl_costo_elegido = ttk.Label(editar, text="", style="Header.TLabel")
        self.lbl_costo_elegido.grid(row=0, column=0, columnspan=7, sticky="w", pady=(0, 4))
        self.filtro_cadena = CadenaCostos(editar, fila=1)
        self.btn_guardar_costo = ttk.Button(editar, text="Guardar en este producto", style="Accent.TButton",
                                            command=self._guardar_costo_filtro)
        self.btn_guardar_costo.grid(row=2, column=5, padx=(12, 4))
        encadenar_enter(self.filtro_cadena.orden(), self.btn_guardar_costo,
                        al_pasar=lambda campo: self._recalcular_si_es_costo(self.filtro_cadena, campo))

        todos = ttk.Frame(caja)
        todos.pack(fill="x", pady=(12, 0))
        ttk.Label(todos, text="Misma ganancia para todo el filtro:").pack(side="left")
        self.filtro_ganancia_todos = ttk.Entry(todos, width=8)
        self.filtro_ganancia_todos.pack(side="left", padx=(6, 2))
        ttk.Label(todos, text="%").pack(side="left")
        ttk.Button(todos, text="Aplicar ganancia", command=self._fijar_ganancia_filtro
                   ).pack(side="left", padx=8)
        ttk.Label(todos, text="(o a los que selecciones en «En este filtro»; los que no tienen costo "
                              "no se tocan)", style="Muted.TLabel").pack(side="left")

        self._costo_elegido = None
        self._elegir_costo_filtro()

    def _fila_de(self, codigo: str) -> dict:
        """Los números de un producto del filtro. El precio y el costo salen
        de lo mismo que muestra "En este filtro" (y que viaja con el ajuste
        masivo como lo que el dueño está viendo); el resto, de la fila completa."""
        fila = dict(self.filtro_datos.get(codigo) or {"codigo": codigo})
        if codigo in self.filtro_nombres:
            fila["nombre"], fila["precio_venta"] = self.filtro_nombres[codigo]
        if self.filtro_costos.get(codigo) is not None:
            fila["precio_compra"] = self.filtro_costos[codigo]
        return fila

    @staticmethod
    def _plata_o_raya(valor) -> str:
        """Sin dato (o en 0, "nunca se cargó") va una raya, no "0.00"."""
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            return "—"
        return f"{numero:.2f}" if numero else "—"

    def _refrescar_costos_filtro(self):
        from pos_core import precios as precios_core
        elegido = self.tree_costos.selection()
        for fila in self.tree_costos.get_children():
            self.tree_costos.delete(fila)
        filas, vistos = [], set()
        for codigo in self.filtro_codigos:
            if codigo in vistos:
                continue
            vistos.add(codigo)
            filas.append(self._fila_de(codigo))
        for i, f in enumerate(filas):
            costo = float(f.get("precio_compra") or 0)
            venta = float(f.get("precio_venta") or 0)
            iva = precios_core.iva_implicito(f.get("costo_sin_iva"), f.get("precio_compra"))
            margen = f.get("margen_ganancia")
            etiquetas = [tag_fila(i)]
            if costo > 0 and venta < costo - 0.005:
                etiquetas.append("perdida")
            self.tree_costos.insert("", "end", iid=f["codigo"], tags=etiquetas, values=(
                f["codigo"], f.get("nombre") or "?",
                self._plata_o_raya(f.get("costo_sin_iva")),
                f"{iva:g} %" if iva is not None else "—",
                self._plata_o_raya(costo),
                f"{float(margen):.2f} %" if costo > 0 and margen is not None else "—",
                f"{venta - costo:.2f}" if costo > 0 else "—",
                f"{venta:.2f}"))
        r = precios_core.resumen_costos(filas)
        partes = [f"{r['productos']} producto{'' if r['productos'] == 1 else 's'} en el filtro"]
        if r["productos"]:
            partes.append(f"{r['con_costo']} con costo cargado")
            if r["productos"] > r["con_costo"]:
                partes.append(f"{r['productos'] - r['con_costo']} sin costo")
            if r["ganancia_promedio"] is not None:
                partes.append(f"ganancia real promedio {r['ganancia_promedio']:g} %")
            if r["bajo_costo"]:
                partes.append(f"{r['bajo_costo']} POR DEBAJO DEL COSTO (en rojo)")
        self.lbl_costos_resumen.config(text="  ·  ".join(partes))
        # El que estaba elegido sigue elegido (y en negrita) después de guardar.
        if elegido and self.tree_costos.exists(elegido[0]):
            self.tree_costos.selection_set(elegido[0])
            self.tree_costos.see(elegido[0])

    def _elegir_costo_filtro(self, event=None):
        """Carga los números del producto elegido para cambiarlos."""
        sel = self.tree_costos.selection()
        if not sel:
            self._costo_elegido = None
            self.filtro_cadena.limpiar()
            self.filtro_cadena.habilitar(False)
            self.btn_guardar_costo.config(state="disabled")
            self.lbl_costo_elegido.config(text="Elegí un producto de la lista para ver y cambiar sus costos.")
            return
        codigo = sel[0]
        fila = self._fila_de(codigo)
        # Un refresco que vuelve a elegir el mismo producto no pisa lo que se
        # estaba escribiendo si los números guardados no cambiaron.
        if self._costo_elegido is not None and self._costo_elegido.get("codigo") == codigo \
                and self._costo_elegido == fila:
            return
        self._costo_elegido = fila
        self.filtro_cadena.habilitar(True)
        self.filtro_cadena.cargar(fila)
        self.btn_guardar_costo.config(state="normal")
        self.lbl_costo_elegido.config(text=f"{fila.get('nombre') or '?'}   ({codigo})")

    def _ir_a_editar_costo(self):
        if self._costo_elegido is None:
            return "break"
        campo = self.filtro_cadena.entradas["costo_sin_iva"]
        campo.focus_set()
        campo.selection_range(0, "end")
        return "break"

    def _guardar_costo_filtro(self):
        fila = self._costo_elegido
        if fila is None:
            return
        from pos_core import precios as precios_core
        cadena = self.filtro_cadena
        cadena.recalcular()
        malos = cadena.ilegibles()
        if malos:
            messagebox.showerror("No se pudo guardar", f"Revisá: {', '.join(malos)} (tiene que ser un número).")
            return
        valores = cadena.valores()
        codigo = fila["codigo"]
        # Lo que se estaba viendo: si otro (una factura, el celular, otra
        # pantalla) lo cambió mientras tanto, no se pisa (ver actualizar_precios).
        esperado = {c: float(fila.get(c) or 0) for c in precios_core.CAMPOS_ESPERADO}
        try:
            guardado = self.backend.precios.actualizar_precios(
                codigo=codigo, costo_sin_iva=valores["costo_sin_iva"],
                precio_costo=valores["precio_costo"], margen=valores["margen"],
                precio_final=valores["precio_final"], usuario=USUARIO, origen=ORIGEN,
                esperado=esperado)
        except Exception as e:
            if "cambió mientras tanto" in str(e):
                self.filtro_datos.pop(codigo, None)
                self.filtro_costos.pop(codigo, None)
                self._completar_datos([codigo])
                self._costo_elegido = None
                self._refrescar_bulk_tree()
                messagebox.showwarning(
                    "Cambió mientras tanto",
                    "Ese producto cambió mientras lo tenías abierto (una factura, el celular u otra "
                    "pantalla). No se guardó nada: se recargó con lo que hay guardado ahora. "
                    "Revisalo y guardá de nuevo.")
                return
            messagebox.showerror("No se pudo guardar", str(e))
            return
        self._anotar_producto(guardado)
        self._costo_elegido = None     # que se recargue con lo guardado
        self._refrescar_bulk_tree()
        self.lbl_costo_elegido.config(
            text=f"✔ Guardado: {guardado['nombre']} -> $ {float(guardado['precio_venta']):.2f}")
        self.tree_costos.focus_set()

    def _anotar_resultado_en_costos(self, r: dict):
        """Lo que dejó un ajuste masivo, en la fila completa del producto
        (la misma cuenta que hizo el local: el costo sin IVA sube en la misma
        proporción que el costo)."""
        datos = self.filtro_datos.get(r["codigo"])
        if datos is None:
            return
        datos["precio_venta"] = r.get("precio_nuevo", datos.get("precio_venta"))
        if "costo_nuevo" in r:
            anterior = float(r.get("costo_anterior") or 0)
            nuevo = float(r["costo_nuevo"] or 0)
            sin_iva = float(datos.get("costo_sin_iva") or 0)
            if anterior > 0 and sin_iva > 0 and abs(nuevo - anterior) >= 0.005:
                datos["costo_sin_iva"] = round(sin_iva * nuevo / anterior, 2)
            datos["precio_compra"] = nuevo
        if "margen_nuevo" in r:
            datos["margen_ganancia"] = r["margen_nuevo"]

    def _fijar_ganancia_filtro(self):
        codigos = self._codigos_seleccionados()
        if not codigos:
            messagebox.showwarning("Nada para aplicar", "Agregá productos al filtro primero.")
            return
        # Como el % del ajuste masivo: "40,5" es cuarenta y medio, y el punto
        # es decimal (nadie escribe "1.500 %").
        try:
            margen = float(self.filtro_ganancia_todos.get().strip().replace(",", "."))
            if not math.isfinite(margen):
                raise ValueError
        except ValueError:
            messagebox.showerror("Ganancia inválida", "Poné la ganancia en números (por ejemplo 40 o 40,5).")
            return
        if margen <= -100:
            messagebox.showerror("Ganancia inválida", "Una ganancia de -100 % o menos deja los precios en $ 0.")
            return
        try:
            vista = self.backend.bulk_edit.previsualizar_ganancia(codigos, margen=margen)
        except Exception as e:
            texto = str(e)
            if "no permitida" in texto or "has no attribute" in texto:
                texto = ("La PC del local todavía no tiene esta versión: hay que correr el Actualizador "
                         "ahí. Mientras tanto, la ganancia se cambia producto por producto (arriba) "
                         "o en Precios.")
            messagebox.showerror("No se pudo calcular", texto)
            return
        ok = [f for f in vista if f.get("ok")]
        if not ok:
            messagebox.showwarning(
                "Nada para aplicar",
                f"Ninguno de los {len(codigos)} tiene precio de costo cargado: sin costo no hay ganancia "
                f"que poner. Cargáselo en la lista de costos (o en Precios).")
            return
        cambian = [f for f in ok if not f.get("sin_cambio")]
        ejemplos = "\n".join(f"  {f.get('nombre') or f['codigo']}: $ {f['precio_anterior']:.0f} -> "
                             f"$ {f['precio_nuevo']:.0f}" for f in cambian[:5])
        partes = [f"Poner {margen:g} % de ganancia a {len(ok)} productos. El precio de venta sale del "
                  f"costo y se redondea para arriba a la centena, como en la edición masiva."]
        if ejemplos:
            partes.append(f"Por ejemplo:\n{ejemplos}")
        sin_costo = [f for f in vista if not f.get("ok")]
        if sin_costo:
            partes.append(f"{len(sin_costo)} no tienen precio de costo cargado: no se tocan.")
        de_mas = [f for f in ok if f.get("sube_de_mas")]
        if de_mas:
            partes.append(f"{len(de_mas)} suben MÁS DEL DOBLE de lo que daría la cuenta, por el redondeo "
                          f"a la centena (productos baratos).")
        bajo = [f for f in ok if f.get("bajo_costo")]
        if bajo:
            partes.append(f"{len(bajo)} quedan POR DEBAJO DEL COSTO (ganancia negativa).")
        if not messagebox.askyesno("Misma ganancia para el filtro", "\n\n".join(partes) + "\n\n¿Aplicar?"):
            return
        try:
            resultados = self.backend.bulk_edit.fijar_ganancia(codigos, margen=margen,
                                                              usuario=USUARIO, origen=ORIGEN)
        except Exception as e:
            # Poner una ganancia fija dos veces deja los mismos números: acá
            # repetir sí es seguro (no como "sumale un %").
            messagebox.showerror("No se pudo confirmar el cambio",
                                 f"{e}\n\nNo se sabe si llegó a aplicarse. Repetirlo es seguro: poner "
                                 f"la misma ganancia otra vez deja los mismos números.")
            return
        self._mostrar_resultado_bulk(resultados)

    # ------------------------------------------------------------------ #
    # PDF
    # ------------------------------------------------------------------ #
    def _armar_pdf(self, frame):
        ttk.Button(frame, text="Subir factura PDF...", style="Accent.TButton",
                   command=self._subir_pdf).pack(pady=(0, 10), anchor="w")
        self.pdf_log = tk.Text(frame, height=25, relief="flat", highlightthickness=1, padx=8, pady=8)
        pintar(self.pdf_log, bg="surface", fg="text", insertbackground="text", highlightbackground="border")
        self.pdf_log.pack(fill="both", expand=True)

    def _subir_pdf(self):
        ruta = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")])
        if not ruta:
            return
        try:
            resultado = self.backend.subir_y_llamar("pdf_import", "parsear_factura_pdf", ruta)
        except Exception as e:
            messagebox.showerror("Error leyendo el PDF", str(e))
            return

        if resultado["es_pdf_escaneado"]:
            messagebox.showwarning(
                "PDF sin texto (posible imagen escaneada)",
                "No se pudo extraer texto del PDF. Puede ser una imagen escaneada.\n"
                "Cargá los ítems manualmente desde la pestaña 'Stock'.")
            return

        self.pdf_log.delete("1.0", "end")
        items = resultado["items"]
        self.pdf_log.insert("end", f"Ítems detectados: {len(items)}\n")
        for i in items:
            self.pdf_log.insert("end", f"  {i['codigo']} | {i['nombre']} | x{i['cantidad']} | ${i['precio_compra']}\n")
        if resultado["lineas_no_reconocidas"]:
            self.pdf_log.insert("end", f"\nLíneas NO reconocidas ({len(resultado['lineas_no_reconocidas'])}), "
                                        f"revisar/cargar manualmente:\n")
            for l in resultado["lineas_no_reconocidas"]:
                self.pdf_log.insert("end", f"  ? {l}\n")

        if not items:
            return

        # Ítems que la factura no identifica con un código conocido: se
        # resuelven por nombre, pero SIEMPRE confirmados por una persona.
        try:
            pendientes = self.backend.pdf_import.resolver_por_nombre(items)
        except Exception as e:
            self.pdf_log.insert("end", f"\n(No se pudo buscar por nombre: {e})\n")
            pendientes = []

        if pendientes:
            resueltos = self._resolver_items_por_nombre(pendientes)
            if resueltos is None:
                self.pdf_log.insert("end", "\nCarga cancelada.\n")
                return
            for indice, codigo in resueltos.items():
                items[indice]["codigo"] = codigo
            # Lo que quedó sin emparejar no se aplica: se avisa para
            # cargarlo a mano, nunca se descarta en silencio.
            indices_sin_resolver = [p["indice"] for p in pendientes
                                     if p["indice"] not in resueltos]
            for indice in sorted(indices_sin_resolver, reverse=True):
                self.pdf_log.insert(
                    "end", f"  SIN CARGAR (sin producto elegido): {items[indice]['nombre']}\n")
            items = [it for n, it in enumerate(items) if n not in indices_sin_resolver]

        if items and messagebox.askyesno("Confirmar", f"¿Aplicar {len(items)} ítems al stock?"):
            resultados = self.backend.stock_service.sumar_stock_por_factura_pdf(
                items, usuario=USUARIO, factura_nombre=os.path.basename(ruta), origen=ORIGEN)
            fallidos = [r for r in resultados if not r["ok"]]
            self.pdf_log.insert("end", f"\nAplicado. Fallos: {len(fallidos)}\n")
            for r in fallidos:
                self.pdf_log.insert("end", f"  ERROR {r['codigo']}: {r['error']}\n")

    def _resolver_items_por_nombre(self, pendientes: list):
        """Pantalla de confirmación: por cada ítem de la factura que no se
        pudo identificar por código, muestra a qué producto del catálogo se
        parece y deja elegir.

        Devuelve {indice_del_item: codigo_elegido}, o None si se cancela.
        Un ítem sin producto elegido simplemente no se carga.
        """
        top = tk.Toplevel(self)
        aplicar_tema(top)
        top.title("Emparejar productos de la factura")
        top.geometry("980x620")
        top.transient(self)
        top.grab_set()

        ttk.Label(top, text="Estos ítems de la factura no traen un código conocido",
                  style="Header.TLabel").pack(anchor="w", padx=16, pady=(16, 4))
        ttk.Label(top, wraplength=940, justify="left", style="Muted.TLabel",
                  text="Se buscó el producto por su nombre. Revisá cada fila: las marcadas como "
                       "SEGURA ya vienen con el producto elegido; las demás hay que elegirlas a "
                       "mano. Lo que dejes en «(no cargar)» no se suma al stock."
                  ).pack(anchor="w", padx=16, pady=(0, 10))

        cont = ttk.Frame(top)
        cont.pack(fill="both", expand=True, padx=16)
        canvas = tk.Canvas(cont, highlightthickness=0)
        vsb = ttk.Scrollbar(cont, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        filas = ttk.Frame(canvas)
        canvas.create_window((0, 0), window=filas, anchor="nw")
        filas.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))

        SIN_CARGAR = "(no cargar)"
        seleccion = {}

        encabezados = ["Nombre en la factura", "Cant.", "Certeza", "Producto del catálogo"]
        for col, txt in enumerate(encabezados):
            ttk.Label(filas, text=txt, style="Header.TLabel").grid(
                row=0, column=col, sticky="w", padx=6, pady=(0, 6))

        for fila, p in enumerate(pendientes, start=1):
            ttk.Label(filas, text=p["nombre_factura"][:42]).grid(row=fila, column=0, sticky="w", padx=6, pady=3)
            ttk.Label(filas, text=str(p["cantidad"])).grid(row=fila, column=1, sticky="w", padx=6)
            color = {"SEGURA": "estado_ok", "POSIBLE": "estado_aviso"}.get(p["confianza"], "estado_peligro")
            certeza = tk.Label(filas, text=p["confianza"], font=("Segoe UI", 9, "bold"))
            pintar(certeza, fg=color)
            certeza.grid(row=fila, column=2, sticky="w", padx=6)

            opciones = [SIN_CARGAR] + [f"{c['nombre']}  ·  {c['codigo']}" for c in p["candidatos"]]
            var = tk.StringVar()
            # Solo lo marcado como SEGURA viene pre-elegido; el resto queda
            # en "(no cargar)" para que nada entre sin que alguien lo mire.
            if p["confianza"] == "SEGURA" and p["elegido"]:
                var.set(f"{p['elegido']['nombre']}  ·  {p['elegido']['codigo']}")
            else:
                var.set(SIN_CARGAR)
            combo = ttk.Combobox(filas, textvariable=var, values=opciones, state="readonly", width=52)
            combo.grid(row=fila, column=3, sticky="w", padx=6)
            seleccion[p["indice"]] = var

        resultado = {}
        cancelado = {"si": False}

        def _aceptar():
            for indice, var in seleccion.items():
                texto = var.get()
                if texto and texto != SIN_CARGAR and "  ·  " in texto:
                    resultado[indice] = texto.rsplit("  ·  ", 1)[1].strip()
            top.destroy()

        def _cancelar():
            cancelado["si"] = True
            top.destroy()

        botones = ttk.Frame(top)
        botones.pack(fill="x", padx=16, pady=12)
        ttk.Button(botones, text="Confirmar y cargar", style="Accent.TButton",
                   command=_aceptar).pack(side="right")
        ttk.Button(botones, text="Cancelar", command=_cancelar).pack(side="right", padx=8)
        habilitar_copiar_pegar_global(top)

        self.wait_window(top)
        return None if cancelado["si"] else resultado

    # ------------------------------------------------------------------ #
    # Excel
    # ------------------------------------------------------------------ #
    def _armar_excel(self, frame):
        # Bloque de arriba: reimportar la lista del sistema viejo sin
        # romper lo que ya está cargado. Va separado de "Subir Excel/CSV"
        # a propósito: ese es la carga inicial (crea productos), este
        # actualiza precios sobre un catálogo que ya existe y tiene
        # filtros, ofertas y proveedores cargados encima.
        caja = ttk.LabelFrame(frame, text="Actualizar la lista de precios (del sistema viejo)",
                               padding=12)
        caja.pack(fill="x", pady=(0, 12))
        ttk.Label(
            caja, justify="left", style="Muted.TLabel",
            text="Actualiza SOLO el precio de los productos que ya están cargados. No pisa el\n"
                  "nombre ni el proveedor, y no toca el stock. Si a un producto le cambió el\n"
                  "código de barras, lo reconoce por el nombre y arrastra el código nuevo a los\n"
                  "filtros guardados, las ofertas y los umbrales de alerta.\n"
                  "Ensayá primero: el ensayo no modifica nada.").pack(anchor="w", pady=(0, 10))
        fila = ttk.Frame(caja)
        fila.pack(anchor="w")
        ttk.Button(fila, text="1. Ensayar (no toca nada)", style="Accent.TButton",
                   command=self._ensayar_lista_precios).pack(side="left")
        ttk.Button(fila, text="2. Actualizar los precios...",
                   command=self._aplicar_lista_precios).pack(side="left", padx=8)

        ttk.Label(frame, text="Carga inicial — columnas esperadas: Código | Nombre | Precio Venta | Stock Inicial | Proveedor",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 8))
        botones = ttk.Frame(frame)
        botones.pack(pady=(0, 8), anchor="w")
        ttk.Button(botones, text="Subir Excel/CSV...",
                   command=self._subir_excel).pack(side="left")
        ttk.Button(botones, text="Exportar lista de precios (Excel)",
                   command=self._exportar_precios).pack(side="left", padx=8)
        self.excel_log = tk.Text(frame, height=25, relief="flat", highlightthickness=1, padx=8, pady=8)
        pintar(self.excel_log, bg="surface", fg="text", insertbackground="text", highlightbackground="border")
        self.excel_log.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ #
    # Reimportar la lista de precios (ver pos_core/actualizacion_precios.py)
    # ------------------------------------------------------------------ #
    def _elegir_lista(self):
        return filedialog.askopenfilename(
            title="Elegí el Excel de la lista de precios",
            filetypes=[("Excel/CSV", "*.xlsx *.xlsm *.csv")])

    def _mostrar_informe(self, informe: str, nombre_archivo: str) -> str:
        """Lo deja en pantalla y lo guarda en el Escritorio. Guardarlo
        importa: el informe lista productos uno por uno y no entra en una
        foto, pero el archivo se puede mandar entero."""
        self.excel_log.delete("1.0", "end")
        self.excel_log.insert("end", informe)
        try:
            from pos_core.paths import carpeta_escritorio
            destino = os.path.join(carpeta_escritorio(), nombre_archivo)
            with open(destino, "w", encoding="utf-8") as f:
                f.write(informe)
            return destino
        except Exception as e:
            # Que no se pueda escribir el archivo no puede tapar el
            # informe, que ya está en pantalla.
            self.excel_log.insert("end", f"\n\n(No se pudo guardar el informe en el Escritorio: {e})")
            return ""

    def _ensayar_lista_precios(self):
        ruta = self._elegir_lista()
        if not ruta:
            return
        try:
            plan = self.backend.subir_y_llamar("actualizacion_precios", "analizar", ruta)
        except Exception as e:
            messagebox.showerror("No se pudo ensayar", str(e))
            return
        destino = self._mostrar_informe(plan["informe"], "otter_ensayo_precios.txt")
        messagebox.showinfo(
            "Ensayo terminado — no se modificó nada",
            f"Cambian de precio: {len(plan['actualizan'])}\n"
            f"Cambian de código de barras: {len(plan['recodifican'])}\n"
            f"Productos nuevos: {len(plan['nuevos'])}\n"
            f"Sin resolver (hay que mirarlos): {len(plan['ambiguos'])}\n\n"
            f"El detalle completo está acá abajo"
            + (f" y en:\n{destino}" if destino else "."))

    def _aplicar_lista_precios(self):
        ruta = self._elegir_lista()
        if not ruta:
            return
        # Se ensaya SIEMPRE antes de aplicar, aunque el dueño ya haya
        # apretado "Ensayar": así la confirmación dice lo que va a pasar
        # con el archivo que acaba de elegir, y no con otro de antes.
        try:
            plan = self.backend.subir_y_llamar("actualizacion_precios", "analizar", ruta)
        except Exception as e:
            messagebox.showerror("No se pudo leer el archivo", str(e))
            return
        self._mostrar_informe(plan["informe"], "otter_ensayo_precios.txt")
        if not messagebox.askyesno(
                "Confirmar",
                f"Se van a actualizar {len(plan['actualizan'])} precios.\n"
                f"{len(plan['recodifican'])} productos cambian de código de barras.\n"
                f"Se van a crear {len(plan['nuevos'])} productos nuevos.\n"
                f"{len(plan['ambiguos'])} quedan SIN TOCAR porque no se pudo resolver.\n\n"
                f"Los filtros guardados no se borran: los códigos que cambien se arrastran solos.\n\n"
                f"¿Aplico?"):
            return
        try:
            hecho = self.backend.subir_y_llamar("actualizacion_precios", "aplicar", ruta,
                                                  usuario=USUARIO, origen=ORIGEN)
        except Exception as e:
            messagebox.showerror("Error actualizando precios", str(e))
            return
        destino = self._mostrar_informe(hecho["informe"], "otter_actualizacion_precios.txt")
        messagebox.showinfo(
            "Precios actualizados",
            f"Precios actualizados: {hecho['precios']}\n"
            f"Códigos de barras cambiados: {hecho['recodificados']}\n"
            f"Productos creados: {hecho['creados']}\n"
            f"Filtros actualizados: {', '.join(hecho['filtros']) or 'ninguno'}\n"
            f"Errores: {len(hecho['errores'])}"
            + (f"\n\nInforme completo en:\n{destino}" if destino else ""))

    def _subir_excel(self):
        ruta = filedialog.askopenfilename(filetypes=[("Excel/CSV", "*.xlsx *.xlsm *.csv")])
        if not ruta:
            return
        try:
            resultado = self.backend.subir_y_llamar("excel_import", "cargar_masivo", ruta,
                                                      usuario=USUARIO, origen=ORIGEN)
        except Exception as e:
            messagebox.showerror("Error cargando archivo", str(e))
            return
        self.excel_log.delete("1.0", "end")
        self.excel_log.insert("end", f"Creados: {resultado['creados']}  Actualizados: {resultado['actualizados']}\n")
        for e in resultado["errores"]:
            self.excel_log.insert("end", f"  Fila {e['fila']}: {e['error']}\n")

    def _exportar_precios(self):
        ruta = filedialog.asksaveasfilename(
            title="Guardar lista de precios", defaultextension=".xlsx",
            initialfile="Otter_Lista_Precios.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not ruta:
            return
        try:
            cantidad = self.backend.llamar_y_descargar("excel_import", "exportar_lista_precios", ruta)
        except Exception as e:
            messagebox.showerror("Error exportando", str(e))
            return
        messagebox.showinfo(
            "Lista de precios exportada",
            f"Se exportaron {cantidad} productos a:\n{ruta}\n\n"
            f"Llevá ese archivo a cada USB de emergencia y cargalo desde 'Carga Excel' "
            f"(en USB_Dueño) para actualizar sus precios.")

    # ------------------------------------------------------------------ #
    # Facturación ARCA: configuración de credenciales + qué se cobró
    # con factura y qué se cobró sin facturar (ver apps/master_caja,
    # botones/atajos F12 "Cobrar y facturar" y F5 "Cobrar sin facturar").
    # ------------------------------------------------------------------ #
    def _armar_arca(self, frame):
        cfg = self.backend.config.obtener_config_dict("arca").get("arca", {})
        form = ttk.LabelFrame(frame, text="Configuración de ARCA (ex AFIP)", padding=12)
        form.pack(fill="x", pady=(0, 10))

        ttk.Label(form, text="CUIT:").grid(row=0, column=0, sticky="w")
        self.arca_cuit = ttk.Entry(form, width=20)
        self.arca_cuit.insert(0, cfg.get("cuit", ""))
        self.arca_cuit.grid(row=0, column=1, sticky="w", padx=6)

        ttk.Label(form, text="Punto de venta:").grid(row=0, column=2, sticky="w")
        self.arca_pto_venta = ttk.Entry(form, width=10)
        self.arca_pto_venta.insert(0, cfg.get("punto_venta", ""))
        self.arca_pto_venta.grid(row=0, column=3, sticky="w", padx=6)

        ttk.Label(form, text="Tipo de comprobante:").grid(row=1, column=0, sticky="w")
        self.arca_tipo = ttk.Combobox(form, values=["B", "C"], state="readonly", width=6)
        self.arca_tipo.set(cfg.get("tipo_comprobante", "B") or "B")
        self.arca_tipo.grid(row=1, column=1, sticky="w", padx=6)

        ttk.Label(form, text="Ambiente:").grid(row=1, column=2, sticky="w")
        self.arca_ambiente = ttk.Combobox(form, values=["homologacion", "produccion"],
                                           state="readonly", width=14)
        self.arca_ambiente.set(cfg.get("ambiente", "homologacion") or "homologacion")
        self.arca_ambiente.grid(row=1, column=3, sticky="w", padx=6)

        ttk.Label(form, text="Certificado (.crt/.pem):").grid(row=2, column=0, sticky="w")
        self.arca_cert = ttk.Entry(form, width=48)
        self.arca_cert.insert(0, cfg.get("certificado_path", ""))
        self.arca_cert.grid(row=2, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Button(form, text="Elegir...",
                   command=lambda: self._elegir_archivo_arca(self.arca_cert)).grid(row=2, column=3, sticky="w")

        ttk.Label(form, text="Clave privada (.key/.pem):").grid(row=3, column=0, sticky="w")
        self.arca_clave = ttk.Entry(form, width=48)
        self.arca_clave.insert(0, cfg.get("clave_privada_path", ""))
        self.arca_clave.grid(row=3, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Button(form, text="Elegir...",
                   command=lambda: self._elegir_archivo_arca(self.arca_clave)).grid(row=3, column=3, sticky="w")

        self.arca_habilitado = tk.BooleanVar(
            value=cfg.get("habilitado", "false").strip().lower() in ("true", "1", "si", "sí"))
        ttk.Checkbutton(form, text="Habilitado (si está destildado, F12 en la Caja avisa y no intenta facturar)",
                         variable=self.arca_habilitado).grid(row=4, column=1, columnspan=3, sticky="w", pady=(6, 0))

        ttk.Button(form, text="Guardar configuración", style="Accent.TButton",
                   command=self._guardar_config_arca).grid(row=5, column=1, pady=(10, 0), sticky="w")
        ttk.Label(form, text="El certificado y la clave los genera tu cliente desde el portal de ARCA "
                              "(no algo que este programa pueda crear). Antes de una factura real, "
                              "probar a fondo en ambiente 'homologacion'.",
                  style="Muted.TLabel", wraplength=680, justify="left").grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(8, 0))

        resumen = ttk.LabelFrame(frame, text="Qué se cobró hoy con factura y qué sin facturar", padding=12)
        resumen.pack(fill="both", expand=True)

        barra = ttk.Frame(resumen)
        barra.pack(fill="x", pady=(0, 6))
        ttk.Button(barra, text="Actualizar", command=self._refrescar_resumen_arca).pack(side="left")
        ttk.Button(barra, text="Reintentar facturación de la venta seleccionada",
                   command=self._reintentar_facturacion).pack(side="left", padx=8)
        self.lbl_resumen_arca = ttk.Label(barra, text="", style="Header.TLabel")
        self.lbl_resumen_arca.pack(side="left", padx=16)

        self.tree_arca = ttk.Treeview(
            resumen, columns=("hora", "total", "facturada", "comprobante", "cae", "error"),
            show="headings", height=14)
        for col, txt, w in [("hora", "Hora", 90), ("total", "Total", 90), ("facturada", "Facturada", 80),
                             ("comprobante", "Comprobante", 130), ("cae", "CAE", 140), ("error", "Motivo", 220)]:
            self.tree_arca.heading(col, text=txt)
            self.tree_arca.column(col, width=w, anchor="e" if col == "total" else "w")
        estriar_treeview(self.tree_arca)
        self.tree_arca.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_arca)

        self._refrescar_resumen_arca()

    def _elegir_archivo_arca(self, entry: ttk.Entry):
        ruta = filedialog.askopenfilename(filetypes=[("Certificados/claves", "*.crt *.pem *.key"),
                                                       ("Todos los archivos", "*.*")])
        if ruta:
            entry.delete(0, "end")
            entry.insert(0, ruta)

    def _guardar_config_arca(self):
        self.backend.config.actualizar_config_dict({"arca": {
            "cuit": self.arca_cuit.get().strip(),
            "punto_venta": self.arca_pto_venta.get().strip(),
            "tipo_comprobante": self.arca_tipo.get(),
            "ambiente": self.arca_ambiente.get(),
            "certificado_path": self.arca_cert.get().strip(),
            "clave_privada_path": self.arca_clave.get().strip(),
            "habilitado": "true" if self.arca_habilitado.get() else "false",
        }})
        messagebox.showinfo("Configuración guardada", "La configuración de ARCA quedó guardada.")

    def _refrescar_resumen_arca(self):
        for row in self.tree_arca.get_children():
            self.tree_arca.delete(row)
        resumen = self.backend.sales.resumen_facturacion()
        for v in resumen["ventas"]:
            hora = v["fecha_hora"][11:19] if len(v["fecha_hora"]) >= 19 else v["fecha_hora"]
            comprobante = f"{v['tipo_comprobante']} Nº {v['numero_comprobante']}" if v["facturada"] else ""
            self.tree_arca.insert("", "end", iid=v["uuid_unico"], values=(
                hora, f"${v['total']:.2f}", "Sí" if v["facturada"] else "No",
                comprobante, v.get("cae") or "", v.get("arca_error") or ""))
        self.lbl_resumen_arca.config(
            text=f"Facturado hoy: {len(resumen['facturadas'])} venta(s) por ${resumen['total_facturado']:.2f}   |   "
                 f"Sin facturar: {len(resumen['sin_facturar'])} venta(s) por ${resumen['total_sin_facturar']:.2f}")

    def _reintentar_facturacion(self):
        sel = self.tree_arca.selection()
        if not sel:
            messagebox.showinfo("Elegí una venta", "Hacé clic sobre una venta sin facturar de la lista.")
            return
        venta_uuid = sel[0]
        from pos_core import arca
        try:
            self.backend.sales.facturar_venta_arca(venta_uuid)
        except (arca.ArcaError, RemoteError) as e:
            messagebox.showwarning("No se pudo facturar", str(e))
            self._refrescar_resumen_arca()
            return
        messagebox.showinfo("Facturada", "La venta se facturó correctamente con ARCA.")
        self._refrescar_resumen_arca()

    # ------------------------------------------------------------------ #
    # Alertas: Telegram + umbral global + umbral personalizado por producto
    # ------------------------------------------------------------------ #
    def _armar_alertas(self, frame):
        cfg = self.backend.config.obtener_config_dict("telegram").get("telegram", {})
        form = ttk.LabelFrame(frame, text="Configuración del Bot de Telegram", padding=12)
        form.pack(fill="x", pady=(0, 10))

        # El token va TAPADO. No es paranoia: el bot_token del cliente ya se
        # filtró una vez por una captura de pantalla de esta misma pestaña
        # (regla 4), y el dueño abre el Panel con gente al lado del
        # mostrador. El valor real sigue adentro del campo —"show" solo
        # cambia cómo se dibuja—, así que guardar no lo pierde.
        ttk.Label(form, text="Bot Token:").grid(row=0, column=0, sticky="w")
        self.tg_token = ttk.Entry(form, width=50, show="•")
        self.tg_token.insert(0, cfg.get("bot_token", ""))
        self.tg_token.grid(row=0, column=1, padx=6)
        self.tg_ver_token = tk.BooleanVar(value=False)
        ttk.Checkbutton(form, text="Mostrar", variable=self.tg_ver_token,
                        command=lambda: self.tg_token.config(
                            show="" if self.tg_ver_token.get() else "•")
                        ).grid(row=0, column=2, sticky="w")

        ttk.Label(form, text="Chat ID por defecto:").grid(row=1, column=0, sticky="w")
        self.tg_chat = ttk.Entry(form, width=30)
        self.tg_chat.insert(0, cfg.get("chat_id_default", ""))
        self.tg_chat.grid(row=1, column=1, sticky="w", padx=6)

        self.tg_habilitado = tk.BooleanVar(value=cfg.get("habilitado", "false") == "true")
        ttk.Checkbutton(form, text="Habilitado", variable=self.tg_habilitado).grid(row=2, column=1, sticky="w")

        botones_tg = ttk.Frame(form)
        botones_tg.grid(row=3, column=1, pady=(8, 0), sticky="w")
        ttk.Button(botones_tg, text="Guardar", style="Accent.TButton",
                   command=self._guardar_config_telegram).pack(side="left")
        # Sin esto, la única forma de saber si el bot quedó bien configurado
        # era esperar a que un producto cruzara un umbral — y si no llegaba
        # nada, no había manera de distinguir "el token está mal" de "no hay
        # internet" o de "todavía ningún producto califica".
        ttk.Button(botones_tg, text="Probar (manda un mensaje)",
                   command=self._probar_telegram).pack(side="left", padx=8)

        umbrales = ttk.LabelFrame(frame, text="Umbral global por defecto (aplica a todo producto sin umbral propio)",
                                   padding=12)
        umbrales.pack(fill="x", pady=(0, 10))
        ttk.Label(umbrales, text="Poné 0 para no recibir ese aviso. Con 0 y 0 no llega ninguna alerta.",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=5, sticky="w", pady=(6, 0))
        ttk.Label(umbrales, text="Stock mínimo (stoploss):").grid(row=0, column=0)
        self.um_min = ttk.Entry(umbrales, width=8)
        self.um_min.grid(row=0, column=1, padx=4)
        ttk.Label(umbrales, text="Stock máximo (sobre-stock):").grid(row=0, column=2)
        self.um_max = ttk.Entry(umbrales, width=8)
        self.um_max.grid(row=0, column=3, padx=4)
        # Los campos arrancan con lo que HAY configurado, no en blanco. En
        # blanco el dueño no podía ver qué estaba puesto, y apretar Guardar
        # sin escribir nada lo dejaba en 0/0 — apagaba todas las alertas —
        # sin decir una palabra.
        self._cargar_umbral_global()
        ttk.Button(umbrales, text="Guardar umbrales globales", command=self._guardar_umbrales
                   ).grid(row=0, column=4, padx=8)
        # Sacar el global de la base, sin tocar NINGÚN umbral por producto.
        # Los que tienen umbral propio siguen avisando igual: el suyo nunca
        # dependió del global.
        ttk.Button(umbrales, text="Quitar el umbral global", style="Danger.TButton",
                   command=self._quitar_umbral_global).grid(row=0, column=5, padx=4)

        # El título lleva el contador: con miles de filas (lo que dejaban las
        # versiones anteriores) hay que poder ver el número de un vistazo,
        # porque ese número es la explicación de por qué el global no aplica.
        self.marco_umbrales_propios = ttk.LabelFrame(
            frame, text="Umbral personalizado por producto (pisa el global)", padding=12)
        personalizado = self.marco_umbrales_propios
        personalizado.pack(fill="both", expand=True)
        fila = ttk.Frame(personalizado)
        fila.pack(fill="x", pady=(0, 8))
        ttk.Label(fila, text="Código:").pack(side="left")
        self.um_prod_codigo = ttk.Entry(fila, width=18)
        self.um_prod_codigo.pack(side="left", padx=4)
        ttk.Label(fila, text="Mínimo:").pack(side="left", padx=(10, 0))
        self.um_prod_min = ttk.Entry(fila, width=8)
        self.um_prod_min.pack(side="left", padx=4)
        self._preparar_campo_codigo(self.um_prod_codigo, self.um_prod_min)
        ttk.Label(fila, text="Máximo:").pack(side="left", padx=(10, 0))
        self.um_prod_max = ttk.Entry(fila, width=8)
        self.um_prod_max.pack(side="left", padx=4)
        ttk.Button(fila, text="Guardar umbral de este producto", style="Accent.TButton",
                   command=self._guardar_umbral_producto).pack(side="left", padx=10)
        ttk.Button(fila, text="Quitar umbral propio", style="Danger.TButton",
                   command=self._quitar_umbral_producto).pack(side="left")
        # Sacarlos de a uno no es viable cuando hay miles: las versiones
        # anteriores le creaban un umbral propio a cada producto que
        # disparaba una alerta, y con el catálogo en stock 0 eso es el
        # catálogo entero.
        ttk.Button(fila, text="Quitar TODOS los umbrales propios", style="Danger.TButton",
                   command=self._quitar_todos_los_umbrales).pack(side="left", padx=10)

        self.tree_umbrales = ttk.Treeview(personalizado, columns=("codigo", "nombre", "min", "max"),
                                           show="headings", height=8)
        for col, txt, w in [("codigo", "Código", 110), ("nombre", "Nombre", 280),
                             ("min", "Mínimo", 90), ("max", "Máximo", 90)]:
            self.tree_umbrales.heading(col, text=txt)
            self.tree_umbrales.column(col, width=w)
        estriar_treeview(self.tree_umbrales)
        self.tree_umbrales.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_umbrales)
        self.tree_umbrales.bind("<Double-1>", self._cargar_umbral_seleccionado)

        self._refrescar_umbrales_producto()

    def _guardar_config_telegram(self):
        habilitado = self.tg_habilitado.get()
        token = self.tg_token.get().strip()
        chat = self.tg_chat.get().strip()
        self.backend.config.actualizar_config_dict({"telegram": {
            "bot_token": token,
            "chat_id_default": chat,
            "habilitado": "true" if habilitado else "false",
        }})
        # Decir si va a mandar o no. "Guardado" a secas dejaba creer que el
        # bot quedaba andando aunque estuviera destildado o sin token.
        if not habilitado:
            estado = "El bot quedó APAGADO: no se va a mandar ninguna alerta."
        elif not token or not chat:
            estado = ("El bot quedó tildado pero le falta el "
                      + ("Bot Token" if not token else "Chat ID")
                      + ": así no puede mandar nada.")
        else:
            estado = ("El bot quedó ENCENDIDO. Apretá 'Probar' para confirmar que llega "
                      "el mensaje antes de confiar en las alertas.")
        messagebox.showinfo("Configuración de Telegram guardada", estado)

    def _probar_telegram(self):
        """Guarda lo que está escrito y manda un mensaje de prueba de verdad."""
        self.backend.config.actualizar_config_dict({"telegram": {
            "bot_token": self.tg_token.get().strip(),
            "chat_id_default": self.tg_chat.get().strip(),
            "habilitado": "true" if self.tg_habilitado.get() else "false",
        }})
        try:
            r = self.backend.telegram_bot.probar_envio()
        except Exception as e:
            messagebox.showerror("No se pudo probar", str(e))
            return
        if r.get("ok"):
            messagebox.showinfo("Mensaje enviado", r.get("detalle", ""))
        else:
            messagebox.showwarning("No se pudo mandar", r.get("detalle", ""))

    def _cargar_umbral_global(self):
        """Pone en los campos el umbral que está configurado ahora."""
        try:
            actual = self.backend.alerts.obtener_umbral_global()
        except Exception:
            return   # sin conexión: mejor vacío que un número inventado
        for campo, clave in ((self.um_min, "stock_minimo"), (self.um_max, "stock_maximo")):
            campo.delete(0, "end")
            campo.insert(0, str(actual.get(clave, 0)))

    def _guardar_umbrales(self):
        minimo = _leer_entero(self.um_min.get() or "0")
        maximo = _leer_entero(self.um_max.get() or "0")
        if minimo is None or maximo is None:
            messagebox.showerror("Error", "Mínimo/Máximo tienen que ser números enteros.")
            return
        try:
            self.backend.alerts.set_umbral_global(minimo, maximo)
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self._cargar_umbral_global()
        # Se dice QUÉ quedó guardado: apagar las alertas sin querer no puede
        # pasar en silencio, y encenderlas tampoco.
        if not minimo and not maximo:
            detalle = "No va a llegar ninguna alerta de stock."
        elif not minimo:
            detalle = f"Solo va a avisar por sobre-stock (a partir de {maximo}). Por stock bajo, no."
        elif not maximo:
            detalle = f"Solo va a avisar por stock bajo (cuando quede en {minimo} o menos). Por sobre-stock, no."
        else:
            detalle = (f"Va a avisar cuando un producto quede en {minimo} o menos, "
                       f"y cuando llegue a {maximo} o más.")
        messagebox.showinfo("Umbral global guardado",
                             f"Mínimo: {minimo}    Máximo: {maximo}\n\n{detalle}")

    def _quitar_umbral_global(self):
        """Borra el umbral global y deja intactos todos los personalizados."""
        propios = len(self.backend.alerts.listar_umbrales_por_producto())
        actual = self.backend.alerts.obtener_umbral_global()
        detalle = (f"El umbral global de hoy (mínimo {actual['stock_minimo']}, "
                   f"máximo {actual['stock_maximo']}) se va a borrar.\n\n"
                   f"Los productos SIN umbral propio dejan de avisar.\n")
        if propios:
            detalle += (f"Los {propios} producto(s) CON umbral propio siguen avisando igual: "
                        f"no se les toca nada.\n")
        else:
            detalle += "Ningún producto tiene umbral propio, así que no va a avisar ninguno.\n"
        if not messagebox.askyesno("Quitar el umbral global", detalle + "\n¿Seguimos?"):
            return
        try:
            quitados = self.backend.alerts.quitar_umbral_global()
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self._cargar_umbral_global()
        self._refrescar_umbrales_producto()
        messagebox.showinfo(
            "Umbral global quitado",
            f"Listo ({quitados} fila(s)).\n\n"
            + (f"Siguen avisando los {propios} producto(s) con umbral propio."
               if propios else "No va a llegar ninguna alerta de stock."))

    def _quitar_todos_los_umbrales(self):
        """Deja a TODOS los productos siguiendo el umbral global.

        Se pregunta antes y se dice cuántos son: esto borra configuración
        del cliente, y aunque casi siempre sean filas que se crearon solas,
        alguna pudo haberla puesto el dueño a mano.
        """
        cuantos = len(self.backend.alerts.listar_umbrales_por_producto())
        if not cuantos:
            messagebox.showinfo("No hay nada que quitar",
                                 "Ningún producto tiene umbral propio: todos ya siguen el umbral global.")
            return
        if not messagebox.askyesno(
                "Quitar todos los umbrales propios",
                f"Hay {cuantos} producto(s) con umbral propio, y ese umbral le gana al global.\n\n"
                f"¿Quitarlos todos para que pasen a seguir el umbral global?\n\n"
                f"Esto no borra productos ni stock. Solo saca los umbrales."):
            return
        try:
            quitados = self.backend.alerts.quitar_todos_los_umbrales_propios()
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self._refrescar_umbrales_producto()
        messagebox.showinfo(
            "Listo",
            f"Se quitaron {quitados} umbral(es) propio(s).\n\n"
            f"Ahora todos los productos siguen el umbral global de arriba. "
            f"Si ahí está en 0 y 0, no va a llegar ninguna alerta.")

    def _refrescar_umbrales_producto(self):
        for row in self.tree_umbrales.get_children():
            self.tree_umbrales.delete(row)
        propios = self.backend.alerts.listar_umbrales_por_producto()
        for i, u in enumerate(propios):
            self.tree_umbrales.insert("", "end", values=(u["codigo"], u["nombre"], u["stock_minimo"], u["stock_maximo"]),
                                       tags=(tag_fila(i),))
        titulo = "Umbral personalizado por producto (pisa el global)"
        if propios:
            titulo += f" — {len(propios)} producto(s) NO siguen el umbral global"
        else:
            titulo += " — ninguno: todos siguen el umbral global"
        self.marco_umbrales_propios.config(text=titulo)

    def _guardar_umbral_producto(self):
        codigo = self.um_prod_codigo.get().strip()
        if not codigo:
            messagebox.showwarning("Falta el código", "Ingresá el código del producto.")
            return
        try:
            minimo = int(self.um_prod_min.get() or 0)
            maximo = int(self.um_prod_max.get() or 0)
        except ValueError:
            messagebox.showerror("Error", "Mínimo/Máximo tienen que ser números enteros.")
            return
        try:
            self.backend.alerts.set_umbral_producto(codigo, minimo, maximo)
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        self._refrescar_umbrales_producto()
        messagebox.showinfo("Guardado", f"Umbral propio de '{codigo}' guardado (mín. {minimo} / máx. {maximo}).")

    def _quitar_umbral_producto(self):
        # Antes, con el campo vacío o con un código que no tenía umbral
        # propio, esto no hacía nada Y no decía nada: el dueño apretaba y no
        # pasaba nada en pantalla, sin saber si había funcionado.
        codigo = self.um_prod_codigo.get().strip()
        if not codigo:
            messagebox.showwarning("Falta el código",
                                    "Escribí el código, o hacé doble clic en una fila de la lista.")
            return
        antes = {u["codigo"] for u in self.backend.alerts.listar_umbrales_por_producto()}
        if codigo not in antes:
            messagebox.showinfo("No tenía umbral propio",
                                 f"'{codigo}' ya sigue el umbral global: no hay nada que quitarle.")
            return
        self.backend.alerts.quitar_umbral_producto(codigo)
        self._refrescar_umbrales_producto()
        messagebox.showinfo("Listo", f"'{codigo}' vuelve a seguir el umbral global.")

    def _cargar_umbral_seleccionado(self, event=None):
        sel = self.tree_umbrales.selection()
        if not sel:
            return
        codigo, _nombre, minimo, maximo = self.tree_umbrales.item(sel[0], "values")
        self.um_prod_codigo.delete(0, "end")
        self.um_prod_codigo.insert(0, codigo)
        self.um_prod_min.delete(0, "end")
        self.um_prod_min.insert(0, minimo)
        self.um_prod_max.delete(0, "end")
        self.um_prod_max.insert(0, maximo)

    # ------------------------------------------------------------------ #
    # Ofertas / promociones temporales. El precio "de lista" nunca se
    # toca: mientras la oferta está vigente el precio efectivo se calcula
    # al vuelo (ver pos_core.ofertas), así que al vencer la duración en
    # días, la Caja vuelve sola a cobrar el precio normal sin que nadie
    # tenga que "deshacer" nada.
    # ------------------------------------------------------------------ #
    def _armar_ofertas(self, frame):
        form = ttk.LabelFrame(frame, text="Crear oferta / promoción", padding=12)
        form.pack(fill="x", pady=(0, 10))

        ttk.Label(form, text="Código de producto:").grid(row=0, column=0, sticky="w")
        self.oferta_codigo = ttk.Entry(form, width=16)
        self.oferta_codigo.grid(row=0, column=1, padx=4)
        self.lbl_oferta_codigo = ttk.Label(form, text="", style="Muted.TLabel")
        self.lbl_oferta_codigo.grid(row=2, column=0, columnspan=6, sticky="w", pady=(6, 0))

        ttk.Label(form, text="Tipo de descuento:").grid(row=0, column=2, sticky="w")
        self.oferta_tipo = ttk.Combobox(
            form, state="readonly", width=22,
            values=["% de descuento", "$ fijo de descuento", "Precio fijo promocional"])
        self.oferta_tipo.current(0)
        self.oferta_tipo.grid(row=0, column=3, padx=4)

        ttk.Label(form, text="Valor:").grid(row=0, column=4, sticky="w")
        self.oferta_valor = ttk.Entry(form, width=10)
        self.oferta_valor.grid(row=0, column=5, padx=4)
        self._preparar_campo_codigo(self.oferta_codigo, self.oferta_valor, self.lbl_oferta_codigo)

        ttk.Label(form, text="Duración (días):").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.oferta_dias = ttk.Entry(form, width=8)
        self.oferta_dias.insert(0, "7")
        self.oferta_dias.grid(row=1, column=1, padx=4, pady=(6, 0))

        ttk.Label(form, text="Detalles de la promoción:").grid(row=1, column=2, sticky="w", pady=(6, 0))
        self.oferta_descripcion = ttk.Entry(form, width=40)
        self.oferta_descripcion.grid(row=1, column=3, columnspan=2, sticky="ew", padx=4, pady=(6, 0))

        ttk.Button(form, text="Crear oferta", style="Accent.TButton",
                   command=self._crear_oferta_nueva).grid(row=1, column=5, padx=4, pady=(6, 0))

        listado = ttk.LabelFrame(frame, text="Ofertas (activas, programadas, vencidas y canceladas)", padding=10)
        listado.pack(fill="both", expand=True)
        self.tree_ofertas = ttk.Treeview(
            listado, columns=("producto", "descuento", "descripcion", "desde", "hasta", "estado"),
            show="headings", height=14)
        for col, txt, w in [("producto", "Producto", 180), ("descuento", "Descuento", 130),
                             ("descripcion", "Detalles", 220), ("desde", "Desde", 90),
                             ("hasta", "Hasta", 90), ("estado", "Estado", 100)]:
            self.tree_ofertas.heading(col, text=txt)
            self.tree_ofertas.column(col, width=w)
        estriar_treeview(self.tree_ofertas)
        self.tree_ofertas.pack(fill="both", expand=True, pady=(0, 8))
        barra = agregar_scroll_vertical(self.tree_ofertas)

        # Abajo de la lista y no a su derecha: la lista va empaquetada a la
        # izquierda (por la barra), y lo que se empaqueta después le queda al
        # costado, cortado.
        ttk.Button(listado, text="Cancelar oferta seleccionada", style="Danger.TButton",
                   command=self._cancelar_oferta_seleccionada
                   ).pack(side="bottom", anchor="w", **({"before": barra} if barra else {}))

        self._refrescar_ofertas()

    def _tipo_descuento_interno(self) -> str:
        return {"% de descuento": "PORCENTAJE", "$ fijo de descuento": "MONTO_FIJO",
                "Precio fijo promocional": "PRECIO_FIJO"}[self.oferta_tipo.get()]

    def _crear_oferta_nueva(self):
        # Un precio fijo de "1.500" es mil quinientos: con float() quedaba en
        # 1,5 y la Caja cobraba $ 1,50 toda la semana de la oferta.
        valor = leer_numero(self.oferta_valor.get())
        try:
            dias = int(self.oferta_dias.get())
        except ValueError:
            dias = None
        if valor is None or dias is None:
            messagebox.showerror("Error", "Valor y duración tienen que ser números.")
            return
        try:
            vence = self.backend.ofertas.crear_oferta(
                codigo=self.oferta_codigo.get().strip(), tipo_descuento=self._tipo_descuento_interno(),
                valor=valor, descripcion=self.oferta_descripcion.get().strip(),
                dias=dias, usuario=USUARIO)
        except (ValueError, RemoteError) as e:
            messagebox.showerror("No se pudo crear la oferta", str(e))
            return
        self.oferta_codigo.delete(0, "end")
        self.oferta_valor.delete(0, "end")
        self.oferta_descripcion.delete(0, "end")
        self._refrescar_ofertas()
        messagebox.showinfo("Oferta creada", f"Vigente hasta el {vence}. Después, el precio vuelve solo a la normalidad.")

    def _refrescar_ofertas(self):
        for row in self.tree_ofertas.get_children():
            self.tree_ofertas.delete(row)
        etiquetas_tipo = {"PORCENTAJE": "%", "MONTO_FIJO": "$ desc.", "PRECIO_FIJO": "precio $"}
        for i, o in enumerate(self.backend.ofertas.listar_ofertas()):
            descuento = f"{o['valor']} {etiquetas_tipo[o['tipo_descuento']]} (-> ${o['precio_con_descuento']:.2f})"
            self.tree_ofertas.insert(
                "", "end", iid=str(o["id"]),
                values=(o["producto_nombre"], descuento, o["descripcion"] or "",
                        o["fecha_inicio"], o["fecha_fin"], o["estado"]),
                tags=(tag_fila(i),))

    def _cancelar_oferta_seleccionada(self):
        sel = self.tree_ofertas.selection()
        if not sel:
            messagebox.showinfo("Elegí una oferta", "Hacé clic sobre una oferta de la lista.")
            return
        if not messagebox.askyesno("Confirmar", "¿Cancelar esta oferta? El producto vuelve al precio normal ya mismo."):
            return
        self.backend.ofertas.cancelar_oferta(int(sel[0]))
        self._refrescar_ofertas()

    # ------------------------------------------------------------------ #
    # Auditoría anti-robo: cada "Quitar línea" hecho en cualquier Caja.
    # Solo visible acá, en el Panel del Dueño.
    # ------------------------------------------------------------------ #
    def _armar_auditoria(self, frame):
        top = ttk.Frame(frame, padding=(0, 0, 0, 10))
        top.pack(fill="x")
        self.lbl_contador_eliminadas = ttk.Label(top, text="", style="Header.TLabel")
        self.lbl_contador_eliminadas.pack(side="left")
        ttk.Button(top, text="Actualizar", command=self._refrescar_auditoria).pack(side="right")

        self.tree_auditoria = ttk.Treeview(
            frame, columns=("fecha", "codigo", "producto", "cant", "precio", "subtotal", "usuario"),
            show="headings", height=20)
        for col, txt, w in [("fecha", "Fecha y hora", 160), ("codigo", "Código", 100),
                             ("producto", "Producto", 240), ("cant", "Cant.", 60),
                             ("precio", "P. Unit.", 90), ("subtotal", "Subtotal", 100),
                             ("usuario", "Usuario", 120)]:
            self.tree_auditoria.heading(col, text=txt)
            self.tree_auditoria.column(col, width=w)
        estriar_treeview(self.tree_auditoria)
        self.tree_auditoria.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_auditoria)

        self._refrescar_auditoria()

    def _refrescar_auditoria(self):
        for row in self.tree_auditoria.get_children():
            self.tree_auditoria.delete(row)
        registros = self.backend.audit.listar_lineas_eliminadas()
        self.lbl_contador_eliminadas.config(
            text=f"Líneas quitadas del carrito (total histórico): {len(registros)}")
        for i, r in enumerate(registros):
            fecha = r["fecha_hora"][:19].replace("T", " ")
            self.tree_auditoria.insert(
                "", "end",
                values=(fecha, r["producto_codigo"], r["producto_nombre"], r["cantidad"],
                        f"${r['precio_unitario']:.2f}", f"${r['subtotal']:.2f}", r["usuario"]),
                tags=(tag_fila(i),))

    # ------------------------------------------------------------------ #
    # Depósitos: lo que el empleado carga desde la app "Otter Depósito"
    # ------------------------------------------------------------------ #
    def _armar_depositos(self, frame):
        """Solo para mirar: los depósitos, qué hay en cada uno y lo último que
        hizo el empleado. Lo que hay en un depósito NO es el stock de la Caja
        (ese es el de la pestaña Stock): llega al local cuando el empleado lo
        pasa desde su celular."""
        top = ttk.Frame(frame, padding=(0, 0, 0, 6))
        top.pack(fill="x")
        ttk.Label(top, text="Depósitos (los maneja el empleado desde su celular)",
                  style="Header.TLabel").pack(side="left")
        ttk.Button(top, text="Actualizar", command=self._refrescar_depositos).pack(side="right")
        self.lbl_depositos_aviso = ttk.Label(
            frame, text="Lo que hay en un depósito no es el stock de la Caja: llega al local cuando el "
                        "empleado lo pasa desde su celular.", wraplength=900, justify="left")
        self.lbl_depositos_aviso.pack(fill="x", pady=(0, 8))

        arriba = ttk.Frame(frame)
        arriba.pack(fill="both", expand=True)
        izq = ttk.Frame(arriba)
        izq.pack(side="left", fill="y", padx=(0, 10))
        ttk.Label(izq, text="Depósitos").pack(anchor="w")
        self.tree_depositos = ttk.Treeview(izq, columns=("nombre", "productos", "unidades"), show="headings",
                                           height=10, selectmode="browse")
        for col, txt, w in (("nombre", "Depósito", 200), ("productos", "Productos", 80),
                            ("unidades", "Unidades", 80)):
            self.tree_depositos.heading(col, text=txt)
            self.tree_depositos.column(col, width=w)
        estriar_treeview(self.tree_depositos)
        self.tree_depositos.pack(fill="y", expand=True)
        agregar_scroll_vertical(self.tree_depositos)
        self.tree_depositos.bind("<<TreeviewSelect>>", lambda _e: self._refrescar_productos_deposito())

        der = ttk.Frame(arriba)
        der.pack(side="left", fill="both", expand=True)
        self.lbl_deposito_elegido = ttk.Label(der, text="Elegí un depósito para ver qué tiene")
        self.lbl_deposito_elegido.pack(anchor="w")
        self.tree_deposito_productos = ttk.Treeview(
            der, columns=("codigo", "producto", "cantidad", "local"), show="headings", height=10)
        for col, txt, w in (("codigo", "Código", 120), ("producto", "Producto", 300),
                            ("cantidad", "En el depósito", 110), ("local", "En el local", 90)):
            self.tree_deposito_productos.heading(col, text=txt)
            self.tree_deposito_productos.column(col, width=w)
        estriar_treeview(self.tree_deposito_productos)
        self.tree_deposito_productos.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_deposito_productos)

        ttk.Label(frame, text="Lo último que pasó en los depósitos").pack(anchor="w", pady=(10, 0))
        self.tree_deposito_movs = ttk.Treeview(
            frame, columns=("fecha", "deposito", "codigo", "producto", "que", "queda", "usuario"),
            show="headings", height=8)
        for col, txt, w in (("fecha", "Fecha y hora", 140), ("deposito", "Depósito", 150), ("codigo", "Código", 110),
                            ("producto", "Producto", 220), ("que", "Qué pasó", 220), ("queda", "Quedó", 60),
                            ("usuario", "Quién", 130)):
            self.tree_deposito_movs.heading(col, text=txt)
            self.tree_deposito_movs.column(col, width=w)
        estriar_treeview(self.tree_deposito_movs)
        self.tree_deposito_movs.pack(fill="both", expand=True)
        agregar_scroll_vertical(self.tree_deposito_movs)
        self._refrescar_depositos()

    _TEXTO_MOVIMIENTO = {
        "ENTRADA": "Llegaron {n}", "SALIDA": "Salieron {n}", "CORRECCION": "Conteo",
        "ALTA": "Producto nuevo con {n}", "QUITAR": "Sacado de la lista", "AL_LOCAL": "Pasaron {n} al local",
        "TRASPASO_SALIDA": "Pasaron {n} a «{destino}»", "TRASPASO_ENTRADA": "Llegaron {n} de «{destino}»",
        "CREAR": "Depósito creado", "RENOMBRAR": "Nombre cambiado", "ELIMINAR": "Depósito eliminado",
    }

    def _refrescar_depositos(self):
        for tree in (self.tree_depositos, self.tree_deposito_productos, self.tree_deposito_movs):
            for row in tree.get_children():
                tree.delete(row)
        try:
            lista = self.backend.depositos.listar_depositos()
            movimientos = self.backend.depositos.movimientos(limite=50)
        except Exception as e:
            # El local todavía no tiene lo de los depósitos (un StockService
            # viejo contesta "función no permitida", o la base no tiene las
            # tablas): se dice acá, sin cartel ni traceback.
            texto = str(e)
            if "no permitida" in texto or "no such table" in texto or "has no attribute" in texto:
                texto = ("La PC del local todavía no tiene lo de los depósitos: hay que correr el "
                         "Actualizador ahí.")
            self.lbl_depositos_aviso.config(text=texto)
            return
        self._depositos_por_iid = {}
        for i, d in enumerate(lista):
            iid = self.tree_depositos.insert("", "end", values=(d["nombre"], d["productos_con_stock"], d["unidades"]),
                                             tags=(tag_fila(i),))
            self._depositos_por_iid[iid] = d
        if not lista:
            self.lbl_deposito_elegido.config(text="Todavía no hay depósitos: los crea el empleado desde su celular.")
        for i, m in enumerate(movimientos):
            que = self._TEXTO_MOVIMIENTO.get(m["tipo"], m["tipo"]).format(n=m["cantidad"], destino=m["destino"] or "")
            if m["tipo"] in ("SALIDA", "CORRECCION") and m["detalle"]:
                que += f" ({m['detalle']})"
            self.tree_deposito_movs.insert(
                "", "end", tags=(tag_fila(i),),
                values=((m["fecha_hora"] or "")[:16].replace("T", " "), m["deposito"] or "", m["codigo"] or "",
                        m["nombre"] or "", que, "" if m["cantidad_resultante"] is None else m["cantidad_resultante"],
                        m["usuario"]))
        hijos = self.tree_depositos.get_children()
        if hijos:
            self.tree_depositos.selection_set(hijos[0])
            self._refrescar_productos_deposito()

    def _refrescar_productos_deposito(self):
        for row in self.tree_deposito_productos.get_children():
            self.tree_deposito_productos.delete(row)
        elegido = self.tree_depositos.selection()
        d = getattr(self, "_depositos_por_iid", {}).get(elegido[0]) if elegido else None
        if d is None:
            return
        try:
            productos = self.backend.depositos.productos_del_deposito(d["id"])
        except Exception as e:
            self.lbl_deposito_elegido.config(text=str(e))
            return
        self.lbl_deposito_elegido.config(text=f"«{d['nombre']}»: {d['unidades']} unidades")
        for i, p in enumerate(productos):
            self.tree_deposito_productos.insert(
                "", "end", values=(p["codigo"], p["nombre"], p["cantidad"], p["stock_local"]), tags=(tag_fila(i),))

    # ------------------------------------------------------------------ #
    # Vencimientos: lo que vence pronto (pos_core/vencimientos.py)
    # ------------------------------------------------------------------ #
    _FILTROS_VENCIMIENTOS = (("avisar", "Vencidos y por vencer"), ("pendientes", "Todos los anotados"),
                             ("resueltos", "Resueltos"))
    _LUGAR_LOCAL = "En el local"

    def _armar_vencimientos(self, frame):
        """Para Leo, todo acá y en ningún otro lado (lo pidió Matías): ni
        Telegram ni carteles. Al empleado sí le salta el aviso en la app del
        depósito. Anotar una fecha es opcional: lo normal es que lo haga el
        empleado cuando llega la mercadería, pero Leo también puede."""
        top = ttk.Frame(frame, padding=(0, 0, 0, 6))
        top.pack(fill="x")
        ttk.Label(top, text="Vencimientos", style="Header.TLabel").pack(side="left")
        ttk.Button(top, text="Actualizar", command=self._refrescar_vencimientos).pack(side="right")
        self.lbl_venc_resumen = tk.Label(frame, text="", font=("Segoe UI", 12, "bold"), anchor="w")
        pintar(self.lbl_venc_resumen, bg="bg", fg="text")
        self.lbl_venc_resumen.pack(fill="x")
        self.lbl_venc_aviso = ttk.Label(
            frame, text="Las fechas las anota el empleado desde su celular cuando llega la mercadería (también "
                        "podés anotarlas acá). Al empleado le aparece un aviso en la app del depósito; acá solo "
                        "se ve en esta pestaña, sin mensajes de Telegram. Anotar una fecha es opcional.",
            wraplength=900, justify="left", style="Muted.TLabel")
        self.lbl_venc_aviso.pack(fill="x", pady=(2, 8))

        ajuste = ttk.LabelFrame(frame, text="Aviso", padding=10)
        ajuste.pack(fill="x", pady=(0, 8))
        ttk.Label(ajuste, text="Avisar con").pack(side="left")
        self.venc_dias = ttk.Spinbox(ajuste, from_=1, to=365, width=5)
        self.venc_dias.set("14")
        self.venc_dias.pack(side="left", padx=4)
        ttk.Label(ajuste, text="días de anticipación (de entrada, 14: dos semanas)").pack(side="left")
        ttk.Button(ajuste, text="Guardar", command=self._guardar_dias_vencimiento).pack(side="left", padx=10)

        form = ttk.LabelFrame(frame, text="Anotar una fecha de vencimiento (opcional)", padding=10)
        form.pack(fill="x", pady=(0, 8))
        ttk.Label(form, text="Código:").grid(row=0, column=0, sticky="w")
        self.venc_codigo = ttk.Entry(form, width=16)
        self.venc_codigo.grid(row=0, column=1, padx=4)
        ttk.Label(form, text="Vence (día/mes/año):").grid(row=0, column=2, sticky="w")
        self.venc_fecha = ttk.Entry(form, width=12)
        self.venc_fecha.grid(row=0, column=3, padx=4)
        ttk.Label(form, text="Cantidad (opcional):").grid(row=0, column=4, sticky="w")
        self.venc_cantidad = ttk.Entry(form, width=8)
        self.venc_cantidad.grid(row=0, column=5, padx=4)
        ttk.Label(form, text="Dónde:").grid(row=0, column=6, sticky="w")
        self.venc_lugar = ttk.Combobox(form, state="readonly", width=20, values=[self._LUGAR_LOCAL])
        self.venc_lugar.current(0)
        self.venc_lugar.grid(row=0, column=7, padx=4)
        ttk.Button(form, text="Anotar", style="Accent.TButton",
                   command=self._anotar_vencimiento).grid(row=0, column=8, padx=4)
        self.lbl_venc_codigo = ttk.Label(form, text="", style="Muted.TLabel")
        self.lbl_venc_codigo.grid(row=1, column=0, columnspan=9, sticky="w", pady=(6, 0))
        self._preparar_campo_codigo(self.venc_codigo, self.venc_fecha, self.lbl_venc_codigo)
        self.venc_fecha.bind("<Return>", lambda _e: self._anotar_vencimiento())
        self.venc_cantidad.bind("<Return>", lambda _e: self._anotar_vencimiento())

        filtros = ttk.Frame(frame)
        filtros.pack(fill="x")
        self.venc_filtro = tk.StringVar(value="avisar")
        for valor, texto in self._FILTROS_VENCIMIENTOS:
            ttk.Radiobutton(filtros, text=texto, value=valor, variable=self.venc_filtro,
                            command=self._refrescar_vencimientos).pack(side="left", padx=(0, 12))

        self.tree_vencimientos = ttk.Treeview(
            frame, columns=("vence", "faltan", "producto", "codigo", "cantidad", "donde", "quien", "resuelto"),
            show="headings", height=14, selectmode="browse")
        for col, txt, w in (("vence", "Vence", 90), ("faltan", "Faltan", 140), ("producto", "Producto", 260),
                            ("codigo", "Código", 110), ("cantidad", "Cantidad", 70), ("donde", "Dónde", 140),
                            ("quien", "Lo anotó", 140), ("resuelto", "Resuelto", 220)):
            self.tree_vencimientos.heading(col, text=txt)
            self.tree_vencimientos.column(col, width=w)
        estriar_treeview(self.tree_vencimientos)
        # Después de las rayas: así el color del estado les gana.
        pintar_etiqueta(self.tree_vencimientos, "vencido", background="vencido_bg", foreground="danger_dark")
        pintar_etiqueta(self.tree_vencimientos, "por_vencer", background="por_vencer_bg")
        self.tree_vencimientos.pack(fill="both", expand=True, pady=(6, 6))
        barra = agregar_scroll_vertical(self.tree_vencimientos)
        # Abajo de la lista, no cortado a su derecha (ver Ofertas).
        ttk.Button(frame, text="Dar por resuelto (se vendió, se tiró o se anotó mal)",
                   command=self._resolver_vencimiento
                   ).pack(side="bottom", anchor="w", **({"before": barra} if barra else {}))
        self._refrescar_vencimientos()

    def _refrescar_vencimientos(self):
        for row in self.tree_vencimientos.get_children():
            self.tree_vencimientos.delete(row)
        self._vencimientos_por_iid = {}
        try:
            resumen = self.backend.vencimientos.resumen()
            lista = self.backend.vencimientos.listar(self.venc_filtro.get())
        except Exception as e:
            # Un local VIEJO (su lista de permitidas no tiene vencimientos) o
            # una base sin las tablas: se dice acá, sin cartel ni traceback.
            texto = str(e)
            if "no permitida" in texto or "no such table" in texto or "has no attribute" in texto:
                texto = ("La PC del local todavía no tiene lo de los vencimientos: hay que correr el "
                         "Actualizador ahí.")
            self.lbl_venc_resumen.config(text=texto)
            pintar(self.lbl_venc_resumen, fg="muted")
            return
        try:
            depositos = self.backend.depositos.listar_depositos()
        except Exception:
            depositos = []   # sin depósitos se anota igual, en el local
        self._depositos_vencimiento = {d["nombre"]: d["id"] for d in depositos}
        elegido = self.venc_lugar.get()
        self.venc_lugar.config(values=[self._LUGAR_LOCAL, *self._depositos_vencimiento])
        if elegido not in (self._LUGAR_LOCAL, *self._depositos_vencimiento):
            self.venc_lugar.current(0)
        if self.focus_get() is not self.venc_dias:
            self.venc_dias.set(str(resumen["dias_aviso"]))

        hay = resumen["vencidos"] + resumen["por_vencer"]
        partes = []
        if resumen["vencidos"]:
            partes.append(f"{resumen['vencidos']} vencido{'s' if resumen['vencidos'] != 1 else ''}")
        if resumen["por_vencer"]:
            partes.append(f"{resumen['por_vencer']} por vencer en los próximos {resumen['dias_aviso']} días")
        if partes:
            self.lbl_venc_resumen.config(text=" · ".join(partes))
            pintar(self.lbl_venc_resumen, fg="danger" if resumen["vencidos"] else "warning")
        else:
            self.lbl_venc_resumen.config(
                text=f"Nada vence en los próximos {resumen['dias_aviso']} días"
                     + (f" ({resumen['pendientes']} fechas anotadas más adelante)" if resumen["pendientes"] else ""))
            pintar(self.lbl_venc_resumen, fg="success")
        # El número también en la pestaña: se ve sin entrar, y no es un cartel.
        self.nb.tab(self.tab_vencimientos, text=f"Vencimientos ({hay})" if hay else "Vencimientos")

        for i, v in enumerate(lista):
            vence = "/".join(reversed(v["fecha"].split("-")))
            if v["resuelto"]:
                resuelto = f"{v['resolucion'] or 'Resuelto'} ({v['resuelto_por'] or ''})"
                tags = (tag_fila(i),)
            else:
                resuelto = ""
                tags = (v["estado"],) if v["estado"] in ("vencido", "por_vencer") else (tag_fila(i),)
            iid = self.tree_vencimientos.insert(
                "", "end", tags=tags,
                values=(vence, texto_faltan(v["dias_restantes"]), v["nombre"], v["codigo"],
                        "" if v["cantidad"] is None else v["cantidad"], v["deposito"] or self._LUGAR_LOCAL,
                        v["usuario"], resuelto))
            self._vencimientos_por_iid[iid] = v

    def _guardar_dias_vencimiento(self):
        try:
            dias = self.backend.vencimientos.definir_dias_aviso(self.venc_dias.get().strip(), usuario=USUARIO)
        except (ValueError, RemoteError) as e:
            messagebox.showerror("No se pudo guardar", str(e))
            return
        self._refrescar_vencimientos()
        messagebox.showinfo("Guardado", f"Desde ahora avisa con {dias} días de anticipación.")

    def _anotar_vencimiento(self):
        codigo = self.venc_codigo.get().strip()
        if not codigo:
            messagebox.showerror("Falta el código", "Escaneá o escribí el código del producto.")
            return
        try:
            fecha = leer_fecha(self.venc_fecha.get())
        except ValueError as e:
            messagebox.showerror("Revisá la fecha", str(e))
            return
        texto_cantidad = self.venc_cantidad.get().strip()
        cantidad = _leer_entero(texto_cantidad) if texto_cantidad else None
        if texto_cantidad and cantidad is None:
            messagebox.showerror("Revisá la cantidad", "La cantidad tiene que ser un número entero (o dejala vacía).")
            return
        lugar = self.venc_lugar.get()
        deposito_id = getattr(self, "_depositos_vencimiento", {}).get(lugar)
        try:
            r = self.backend.vencimientos.anotar(codigo, fecha.isoformat(), usuario=USUARIO, cantidad=cantidad,
                                                 deposito_id=deposito_id)
        except Exception as e:
            texto = str(e)
            if "no existe o está inactivo" in texto:
                texto = f"No hay ningún producto con el código {codigo}."
            messagebox.showerror("No se pudo anotar", texto)
            return
        for campo in (self.venc_codigo, self.venc_fecha, self.venc_cantidad):
            campo.delete(0, "end")
        self.lbl_venc_codigo.config(text="")
        self._refrescar_vencimientos()
        junto = " (se juntó con la que ya estaba anotada)" if r.get("junto") else ""
        messagebox.showinfo("Anotado", f"«{r['nombre']}» vence el {fecha.strftime('%d/%m/%Y')}: "
                                       f"{texto_faltan(r['dias_restantes']).lower()}.{junto}")
        self.venc_codigo.focus_set()

    def _resolver_vencimiento(self):
        sel = self.tree_vencimientos.selection()
        v = getattr(self, "_vencimientos_por_iid", {}).get(sel[0]) if sel else None
        if v is None:
            messagebox.showinfo("Elegí uno", "Elegí en la lista la fecha que querés dar por resuelta.")
            return
        if v["resuelto"]:
            messagebox.showinfo("Ya está resuelto", "Esa fecha ya estaba resuelta.")
            return
        vence = "/".join(reversed(v["fecha"].split("-")))
        if not messagebox.askyesno("Dar por resuelto",
                                   f"«{v['nombre']}» (vence el {vence}) deja de aparecer acá y en el celular del "
                                   f"empleado. Queda anotado en «Resueltos».\n\n¿Seguro?"):
            return
        try:
            self.backend.vencimientos.resolver(v["id"], usuario=USUARIO, motivo="Resuelto desde el Panel")
        except Exception as e:
            messagebox.showerror("No se pudo", str(e))
            return
        self._refrescar_vencimientos()

    # ------------------------------------------------------------------ #
    # Módulo oculto de sincronización (Ctrl+Shift+M)
    # ------------------------------------------------------------------ #
    def _abrir_panel_sync(self, event=None):
        from apps.master_dueno.panel_sync import PanelSincronizacion
        PanelSincronizacion(self)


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
    from pos_core.paths import set_base_override_to_parent_dir
    # Caja y Dueño Maestro comparten UNA sola DB (carpeta padre de instalación).
    set_base_override_to_parent_dir()
    # crea la base si falta y, si la instalación trae una de una versión
    # anterior, le agrega las columnas nuevas antes de abrir
    preparar_base()
    if not _unica_instancia("dueno", "el Panel del Dueño"):
        raise SystemExit(0)


if __name__ == "__main__":
    # Si algo de esto falla, el .exe está compilado sin consola: sin este
    # envoltorio el cajero hace doble clic y no pasa NADA, sin un cartel
    # que diga por qué (ver pos_core/arranque.py).
    arranque.iniciar("el Panel del Dueño", _preparar, lambda: AppDueno())

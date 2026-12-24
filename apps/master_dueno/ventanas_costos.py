"""Ventanas de costos del panel del dueño (escritorio).

- `VentanaAltaProducto`: alta de un producto con costo sin IVA, IVA,
  ganancia y precio de venta (sugerido o puesto a mano), más marca,
  proveedor, categoría y stock inicial.
- `VentanaCostosProducto`: editar los costos de un producto.
- `VentanaCostosMasivo`: el mismo cambio de costos para todo lo filtrado
  (o lo seleccionado), con vista previa antes de aplicar.

Acá solo hay pantalla: las cuentas y la escritura están en
`pos_core/costos.py` (las mismas que usa la app del celular).
"""

import tkinter as tk
from tkinter import ttk, messagebox

from pos_core import costos
from pos_core.stock_service import ProductoNoEncontradoError

from apps.master_dueno.formato import leer_numero, numero_editable, plata, porcentaje

ALICUOTAS = [numero_editable(a) for a in costos.ALICUOTAS_IVA]   # "21", "10,5", "27", "0"


def _numero(texto: str, nombre: str, *, vacio=0.0) -> float:
    try:
        valor = leer_numero(texto)
    except ValueError:
        raise ValueError(f"{nombre}: '{texto.strip()}' no es un número") from None
    return vacio if valor is None else valor


class FormularioCostos(ttk.Frame):
    """Costo sin IVA + IVA + ganancia -> costo con IVA y precio sugerido, en
    vivo. El precio de venta sigue al sugerido hasta que se escribe uno a
    mano; "Usar el sugerido" lo vuelve a enganchar."""

    def __init__(self, master, *, costo_sin_iva=0.0, iva=costos.IVA_DEFAULT, ganancia=0.0,
                 precio_venta=None, redondear=True):
        super().__init__(master)
        self._actualizando = False
        self.costo = tk.StringVar(value=numero_editable(costo_sin_iva) if costo_sin_iva else "")
        self.iva = tk.StringVar(value=numero_editable(iva))
        self.ganancia = tk.StringVar(value=numero_editable(ganancia) if ganancia else "")
        self.precio = tk.StringVar(value=numero_editable(precio_venta) if precio_venta else "")
        self.redondear = tk.BooleanVar(value=redondear)

        sugerido = self._sugerido()
        self._a_mano = bool(precio_venta) and (sugerido is None or round(precio_venta, 2) != sugerido)

        fila = 0
        ttk.Label(self, text="Costo sin IVA ($):").grid(row=fila, column=0, sticky="w", pady=2)
        e_costo = ttk.Entry(self, textvariable=self.costo, width=14)
        e_costo.grid(row=fila, column=1, sticky="w", padx=6)
        self.primer_campo = e_costo

        fila += 1
        ttk.Label(self, text="IVA (%):").grid(row=fila, column=0, sticky="w", pady=2)
        ttk.Combobox(self, textvariable=self.iva, values=ALICUOTAS, width=8).grid(
            row=fila, column=1, sticky="w", padx=6)

        fila += 1
        ttk.Label(self, text="Ganancia (%):").grid(row=fila, column=0, sticky="w", pady=2)
        caja = ttk.Frame(self)
        caja.grid(row=fila, column=1, columnspan=3, sticky="w", padx=6)
        ttk.Entry(caja, textvariable=self.ganancia, width=8).pack(side="left")
        for g in (30, 35, 40, 45, 50):
            ttk.Button(caja, text=f"{g} %", width=5,
                       command=lambda g=g: self.ganancia.set(str(g))).pack(side="left", padx=1)

        fila += 1
        self.lbl_costo_final = ttk.Label(self, text="")
        self.lbl_costo_final.grid(row=fila, column=0, columnspan=4, sticky="w", pady=(8, 0))
        fila += 1
        self.lbl_sugerido = ttk.Label(self, text="", font=("", 10, "bold"))
        self.lbl_sugerido.grid(row=fila, column=0, columnspan=4, sticky="w")

        fila += 1
        ttk.Checkbutton(self, text="Redondear a la centena superior (como la edición masiva)",
                        variable=self.redondear).grid(row=fila, column=0, columnspan=4, sticky="w", pady=4)

        fila += 1
        ttk.Label(self, text="Precio de venta ($):").grid(row=fila, column=0, sticky="w", pady=2)
        e_precio = ttk.Entry(self, textvariable=self.precio, width=14, font=("", 11, "bold"))
        e_precio.grid(row=fila, column=1, sticky="w", padx=6)
        e_precio.bind("<KeyRelease>", lambda _e: self._precio_escrito())
        self.btn_sugerido = ttk.Button(self, text="Usar el sugerido", command=self.usar_sugerido)
        self.btn_sugerido.grid(row=fila, column=2, sticky="w")

        fila += 1
        self.lbl_aviso = ttk.Label(self, text="", foreground="#b9770e")
        self.lbl_aviso.grid(row=fila, column=0, columnspan=4, sticky="w", pady=(4, 0))

        for var in (self.costo, self.iva, self.ganancia, self.redondear):
            var.trace_add("write", lambda *_: self._recalcular())
        self.precio.trace_add("write", lambda *_: self._mostrar())
        self._recalcular()

    # --- cuentas -------------------------------------------------------- #
    def _entradas(self):
        """(costo, iva, ganancia) o ValueError con el motivo."""
        costo = _numero(self.costo.get(), "Costo sin IVA")
        iva = _numero(self.iva.get(), "IVA", vacio=None)
        if iva is None:
            raise ValueError("Elegí el IVA")
        ganancia = _numero(self.ganancia.get(), "Ganancia")
        return costo, iva, ganancia

    def _sugerido(self):
        try:
            costo, iva, ganancia = self._entradas()
            if costo <= 0:
                return None
            return costos.precio_sugerido(costo, iva, ganancia, redondear=self.redondear.get())
        except ValueError:
            return None

    def _recalcular(self):
        if not self._a_mano:
            sugerido = self._sugerido()
            if sugerido is not None:
                self._actualizando = True
                self.precio.set(numero_editable(sugerido))
                self._actualizando = False
        self._mostrar()

    def _precio_escrito(self):
        if not self._actualizando:
            self._a_mano = True
            self._mostrar()

    def usar_sugerido(self):
        self._a_mano = False
        self._recalcular()

    def _mostrar(self):
        try:
            costo, iva, ganancia = self._entradas()
        except ValueError as e:
            self.lbl_costo_final.config(text="")
            self.lbl_sugerido.config(text=str(e))
            self.btn_sugerido.state(["disabled"])
            return
        if costo <= 0:
            self.lbl_costo_final.config(text="Sin costo: poné el precio de venta a mano.")
            self.lbl_sugerido.config(text="")
            self.btn_sugerido.state(["disabled"])
        else:
            final = costos.costo_con_iva(costo, iva)
            self.lbl_costo_final.config(text=f"Costo con IVA: {plata(final)}")
            sugerido = self._sugerido()
            self.lbl_sugerido.config(
                text=f"Precio sugerido: {plata(sugerido)}  (costo + {porcentaje(ganancia)})"
                if sugerido is not None else "El precio que da el costo es demasiado alto")
            self.btn_sugerido.state(["!disabled"] if self._a_mano and sugerido is not None else ["disabled"])
        aviso = ""
        try:
            precio = leer_numero(self.precio.get())
            if precio is not None and costo > 0 and precio < costos.costo_con_iva(costo, iva):
                aviso = "Ojo: el precio de venta queda por debajo del costo con IVA."
            elif self._a_mano and costo > 0:
                aviso = "Precio puesto a mano (no sigue al sugerido)."
        except ValueError:
            aviso = "El precio de venta no es un número."
        self.lbl_aviso.config(text=aviso)

    def valores(self) -> dict:
        """Lo que se guarda. ValueError con un mensaje para el dueño."""
        costo, iva, ganancia = self._entradas()
        precio = _numero(self.precio.get(), "Precio de venta", vacio=None)
        if precio is None or precio <= 0:
            raise ValueError("Falta el precio de venta (o el costo para calcularlo)")
        return {"costo_sin_iva": costo, "iva": iva, "ganancia": ganancia, "precio_venta": precio,
                "redondear": self.redondear.get()}


def _modal(ventana, master, titulo):
    ventana.title(titulo)
    ventana.transient(master)
    ventana.resizable(False, False)
    ventana.bind("<Escape>", lambda _e: ventana.destroy())
    ventana.after(50, ventana.grab_set)


class VentanaAltaProducto(tk.Toplevel):
    """Alta de producto con costos. `al_crear(producto)` recibe el producto
    como lo devuelve `pos_core.panel_dueno.obtener_producto`."""

    def __init__(self, master, *, usuario, origen, codigo="", nombre="", al_crear=None):
        super().__init__(master)
        _modal(self, master, "Nuevo producto")
        self._usuario, self._origen, self._al_crear = usuario, origen, al_crear

        cuerpo = ttk.Frame(self, padding=12)
        cuerpo.pack(fill="both", expand=True)

        datos = ttk.LabelFrame(cuerpo, text="Producto", padding=8)
        datos.pack(fill="x")
        self.codigo = tk.StringVar(value=codigo)
        self.nombre = tk.StringVar(value=nombre)
        ttk.Label(datos, text="Código de barras:").grid(row=0, column=0, sticky="w", pady=2)
        e_codigo = ttk.Entry(datos, textvariable=self.codigo, width=24)
        e_codigo.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(datos, text="Nombre:").grid(row=1, column=0, sticky="w", pady=2)
        e_nombre = ttk.Entry(datos, textvariable=self.nombre, width=44)
        e_nombre.grid(row=1, column=1, sticky="w", padx=6)
        # el lector manda Enter al final: que no "envíe" el formulario
        e_codigo.bind("<Return>", lambda _e: e_nombre.focus_set())

        marco = ttk.LabelFrame(cuerpo, text="Costo y precio", padding=8)
        marco.pack(fill="x", pady=8)
        self.form = FormularioCostos(marco)
        self.form.pack(fill="x")

        extra = ttk.LabelFrame(cuerpo, text="Más datos (opcional)", padding=8)
        extra.pack(fill="x")
        self.marca, self.proveedor, self.categoria = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.stock = tk.StringVar(value="0")
        for i, (texto, var) in enumerate([("Marca:", self.marca), ("Proveedor:", self.proveedor),
                                          ("Categoría / rubro:", self.categoria)]):
            ttk.Label(extra, text=texto).grid(row=i, column=0, sticky="w", pady=2)
            ttk.Entry(extra, textvariable=var, width=30).grid(row=i, column=1, sticky="w", padx=6)
        ttk.Label(extra, text="Stock inicial (u.):").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Entry(extra, textvariable=self.stock, width=10).grid(row=3, column=1, sticky="w", padx=6)

        botones = ttk.Frame(cuerpo)
        botones.pack(fill="x", pady=(10, 0))
        self.btn_guardar = ttk.Button(botones, text="Dar de alta", command=self._guardar)
        self.btn_guardar.pack(side="right")
        ttk.Button(botones, text="Cancelar", command=self.destroy).pack(side="right", padx=6)

        (e_nombre if codigo else e_codigo).focus_set()

    def _guardar(self):
        try:
            v = self.form.valores()
            stock = _numero(self.stock.get(), "Stock inicial")
            if stock != int(stock):
                raise ValueError("El stock inicial tiene que ser un número entero")
            producto = costos.crear_producto(
                codigo=self.codigo.get(), nombre=self.nombre.get(),
                costo_sin_iva=v["costo_sin_iva"], iva=v["iva"], ganancia=v["ganancia"],
                precio_venta=v["precio_venta"], redondear=v["redondear"], stock_inicial=int(stock),
                marca=self.marca.get(), proveedor=self.proveedor.get(), categoria=self.categoria.get(),
                usuario=self._usuario, origen=self._origen)
        except costos.ProductoExistenteError as e:
            messagebox.showerror("Ya existe", str(e), parent=self)
            return
        except ValueError as e:
            messagebox.showerror("Revisá los datos", str(e), parent=self)
            return
        self.destroy()
        if self._al_crear:
            self._al_crear(producto)


class VentanaCostosProducto(tk.Toplevel):
    """Costos de un producto. `al_guardar(resultado)` recibe el antes ->
    después de `pos_core.costos.actualizar_costos`."""

    def __init__(self, master, producto: dict, *, origen, al_guardar=None):
        super().__init__(master)
        _modal(self, master, f"Costos de {producto['nombre']}")
        self._codigo, self._origen, self._al_guardar = producto["codigo"], origen, al_guardar

        cuerpo = ttk.Frame(self, padding=12)
        cuerpo.pack(fill="both", expand=True)
        ttk.Label(cuerpo, text=producto["nombre"], font=("", 12, "bold")).pack(anchor="w")
        ttk.Label(cuerpo, text=f"Código {producto['codigo']}  ·  precio actual {plata(producto['precio_venta'])}"
                  ).pack(anchor="w", pady=(0, 8))
        self.form = FormularioCostos(cuerpo, costo_sin_iva=producto.get("costo_sin_iva") or 0,
                                     iva=producto.get("iva", costos.IVA_DEFAULT),
                                     ganancia=producto.get("ganancia") or 0,
                                     precio_venta=producto["precio_venta"])
        self.form.pack(fill="x")

        botones = ttk.Frame(cuerpo)
        botones.pack(fill="x", pady=(10, 0))
        ttk.Button(botones, text="Guardar costos y precio", command=self._guardar).pack(side="right")
        ttk.Button(botones, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        self.form.primer_campo.focus_set()

    def _guardar(self):
        try:
            v = self.form.valores()
            resultado = costos.actualizar_costos(
                self._codigo, costo_sin_iva=v["costo_sin_iva"], iva=v["iva"], ganancia=v["ganancia"],
                precio_venta=v["precio_venta"], redondear=v["redondear"], origen=self._origen)
        except (ValueError, ProductoNoEncontradoError) as e:
            messagebox.showerror("No se guardó", str(e), parent=self)
            return
        self.destroy()
        if self._al_guardar:
            self._al_guardar(resultado)


class VentanaCostosMasivo(tk.Toplevel):
    """El mismo cambio de costos para varios productos: primero la vista
    previa (no escribe nada), después Aplicar. `al_aplicar(resultados)`."""

    COLUMNAS = [("codigo", "Código", 110), ("nombre", "Nombre", 240), ("costo", "Costo s/IVA", 150),
                ("iva", "IVA", 90), ("ganancia", "Ganancia", 100), ("antes", "Precio antes", 95),
                ("despues", "Precio nuevo", 95), ("aviso", "Aviso", 220)]

    def __init__(self, master, codigos: list, *, origen, al_aplicar=None):
        super().__init__(master)
        _modal(self, master, f"Costos de {len(codigos)} productos")
        self.resizable(True, True)
        self._codigos, self._origen, self._al_aplicar = list(codigos), origen, al_aplicar
        self._vista = None

        cuerpo = ttk.Frame(self, padding=12)
        cuerpo.pack(fill="both", expand=True)
        ttk.Label(cuerpo, text=f"Se aplica a {len(codigos)} productos. Tildá lo que querés cambiar:"
                  ).pack(anchor="w")

        opciones = ttk.Frame(cuerpo)
        opciones.pack(fill="x", pady=6)
        self.usar_costo, self.usar_iva, self.usar_ganancia = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self.costo_pct, self.iva = tk.StringVar(), tk.StringVar(value=numero_editable(costos.IVA_DEFAULT))
        self.ganancia = tk.StringVar()
        self.recalcular, self.redondear = tk.BooleanVar(value=True), tk.BooleanVar(value=True)

        ttk.Checkbutton(opciones, text="Ajustar el costo sin IVA (%)", variable=self.usar_costo
                        ).grid(row=0, column=0, sticky="w")
        ttk.Entry(opciones, textvariable=self.costo_pct, width=8).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(opciones, text="ej.: 10 si el proveedor aumentó un 10 %, -5 si bajó").grid(
            row=0, column=2, sticky="w")
        ttk.Checkbutton(opciones, text="Cambiar el IVA (%)", variable=self.usar_iva).grid(row=1, column=0, sticky="w")
        ttk.Combobox(opciones, textvariable=self.iva, values=ALICUOTAS, width=6).grid(
            row=1, column=1, sticky="w", padx=6)
        ttk.Label(opciones, text="se conserva el costo sin IVA").grid(row=1, column=2, sticky="w")
        ttk.Checkbutton(opciones, text="Cambiar la ganancia (%)", variable=self.usar_ganancia
                        ).grid(row=2, column=0, sticky="w")
        ttk.Entry(opciones, textvariable=self.ganancia, width=8).grid(row=2, column=1, sticky="w", padx=6)
        ttk.Label(opciones, text="la misma para todos").grid(row=2, column=2, sticky="w")
        ttk.Checkbutton(opciones, text="Recalcular el precio de venta (costo + IVA + ganancia; "
                                       "sin costo cargado, el precio no cambia)",
                        variable=self.recalcular).grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Checkbutton(opciones, text="Redondear a la centena superior", variable=self.redondear
                        ).grid(row=4, column=0, columnspan=3, sticky="w")

        for var in (self.usar_costo, self.usar_iva, self.usar_ganancia, self.costo_pct, self.iva,
                    self.ganancia, self.recalcular, self.redondear):
            var.trace_add("write", lambda *_: self._invalidar())
        # escribir un valor tilda su opción
        self.costo_pct.trace_add("write", lambda *_: self.costo_pct.get().strip() and self.usar_costo.set(True))
        self.ganancia.trace_add("write", lambda *_: self.ganancia.get().strip() and self.usar_ganancia.set(True))

        ttk.Button(cuerpo, text="Ver cómo quedan", command=self._previsualizar).pack(anchor="w", pady=4)

        self.tree = ttk.Treeview(cuerpo, columns=[c for c, _, _ in self.COLUMNAS], show="headings", height=14)
        for col, texto, ancho in self.COLUMNAS:
            self.tree.heading(col, text=texto)
            self.tree.column(col, width=ancho, anchor="w")
        self.tree.tag_configure("aviso", foreground="#b9770e")
        self.tree.tag_configure("error", foreground="#c0392b")
        self.tree.pack(fill="both", expand=True)

        abajo = ttk.Frame(cuerpo)
        abajo.pack(fill="x", pady=(8, 0))
        self.lbl_estado = ttk.Label(abajo, text="Elegí qué cambiar y tocá «Ver cómo quedan».")
        self.lbl_estado.pack(side="left")
        self.btn_aplicar = ttk.Button(abajo, text="Aplicar", command=self._aplicar, state="disabled")
        self.btn_aplicar.pack(side="right")
        ttk.Button(abajo, text="Cerrar", command=self.destroy).pack(side="right", padx=6)

    def _parametros(self) -> dict:
        p = {"recalcular_precio": self.recalcular.get(), "redondear": self.redondear.get()}
        if self.usar_costo.get():
            p["costo_porcentaje"] = _numero(self.costo_pct.get(), "Ajuste del costo", vacio=None)
            if p["costo_porcentaje"] is None:
                raise ValueError("Escribí el % de ajuste del costo")
        if self.usar_iva.get():
            p["iva"] = _numero(self.iva.get(), "IVA", vacio=None)
            if p["iva"] is None:
                raise ValueError("Elegí el IVA")
        if self.usar_ganancia.get():
            p["ganancia"] = _numero(self.ganancia.get(), "Ganancia", vacio=None)
            if p["ganancia"] is None:
                raise ValueError("Escribí la ganancia")
        return p

    def _invalidar(self):
        if self._vista is not None:
            self._vista = None
            self.btn_aplicar.config(text="Aplicar", state="disabled")
            self.lbl_estado.config(text="Cambiaste algo: volvé a tocar «Ver cómo quedan».")

    def _previsualizar(self):
        try:
            parametros = self._parametros()
            vista = costos.previsualizar_costos_masivo(self._codigos, **parametros)
        except ValueError as e:
            messagebox.showerror("Revisá", str(e), parent=self)
            return
        self.tree.delete(*self.tree.get_children())
        for r in vista:
            if not r["ok"]:
                self.tree.insert("", "end", values=(r["codigo"], r.get("nombre", ""), "", "", "", "", "",
                                                    r.get("error", "error")), tags=("error",))
                continue

            def flecha(antes, despues, fmt):
                return fmt(despues) if antes == despues else f"{fmt(antes)} → {fmt(despues)}"

            self.tree.insert("", "end", tags=("aviso",) if r.get("aviso") else (), values=(
                r["codigo"], r["nombre"],
                flecha(r["costo_sin_iva_anterior"], r["costo_sin_iva_nuevo"], plata),
                flecha(r["iva_anterior"], r["iva_nuevo"], porcentaje),
                flecha(r["ganancia_anterior"], r["ganancia_nueva"], porcentaje),
                plata(r["precio_anterior"]), plata(r["precio_nuevo"]), r.get("aviso", "")))
        self._vista = (parametros, vista)
        ok = [r for r in vista if r["ok"]]
        cambian = sum(1 for r in ok if r["precio_nuevo"] != r["precio_anterior"])
        sin_costo = sum(1 for r in ok if r.get("aviso"))
        self.lbl_estado.config(text=f"{cambian} precios cambian" + (f" · {sin_costo} sin costo cargado" if sin_costo else ""))
        self.btn_aplicar.config(text=f"Aplicar a {len(ok)} productos", state="normal" if ok else "disabled")

    def _aplicar(self):
        if self._vista is None:
            return
        parametros, vista = self._vista
        ok = [r for r in vista if r["ok"]]
        if not messagebox.askyesno("Confirmar", f"¿Aplicar el cambio de costos a {len(ok)} productos?",
                                   parent=self):
            return
        try:
            resultados = costos.aplicar_costos_masivo([r["codigo"] for r in ok], origen=self._origen, **parametros)
        except ValueError as e:  # algo cambió desde la vista previa: no se aplicó nada
            messagebox.showerror("No se aplicó", str(e), parent=self)
            return
        self.destroy()
        if self._al_aplicar:
            self._al_aplicar(resultados)

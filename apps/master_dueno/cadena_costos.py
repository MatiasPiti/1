"""Los números de costo de un producto en una fila de campos:
Costo S/IVA -> IVA % -> Precio Costo -> % Ganancia -> Precio Venta.

Lo usan el alta de un producto nuevo (pestaña Stock) y el apartado de
costos de la pestaña Filtros, los dos pedidos de Leo del 24/12/2026. La
cuenta es la de la hoja de Precios (pos_core.precios.recalcular), con la
misma regla que costó aprender ahí: un campo solo recalcula los demás si
CAMBIÓ desde que se entró en él. Pasar por un campo con Enter sin tocarlo
recalculaba la cadena y el precio quedaba con centavos que nadie puso
($ 4601 -> $ 4600,73), porque el sistema viejo guarda el precio redondo.

La hoja de Precios no usa esta clase (tiene sus pruebas y su forma desde
noviembre); esta suma el IVA como campo, porque en el alta y en Filtros
Leo quiere verlo y cambiarlo (algunos productos van con 10,5 %).
"""

import tkinter as tk
from tkinter import ttk

from pos_core import precios

CAMPOS = (
    ("costo_sin_iva", "Costo S/IVA"),
    ("iva", "IVA %"),
    ("precio_costo", "Precio Costo"),
    ("margen", "% Ganancia"),
    ("precio_final", "Precio Venta"),
)
ANCHOS = {"costo_sin_iva": 11, "iva": 6, "precio_costo": 11, "margen": 8, "precio_final": 12}


def texto_plata(valor) -> str:
    """Como los muestra la hoja de Precios: "1500.00"; vacío si no hay."""
    return "" if valor in (None, "") else f"{float(valor):.2f}"


def texto_iva(valor) -> str:
    return "" if valor is None else f"{float(valor):g}"


class CadenaCostos:
    """Los cinco campos, armados en `padre` con grid a partir de (fila, columna):
    una fila de títulos y abajo la fila de campos."""

    def __init__(self, padre, *, fila: int = 0, columna: int = 0, letra=("Segoe UI", 11)):
        self.entradas = {}
        self._visto = {}
        for i, (clave, titulo) in enumerate(CAMPOS):
            destacado = clave == "precio_final"
            ttk.Label(padre, text=titulo, style="Header.TLabel" if destacado else "TLabel"
                      ).grid(row=fila, column=columna + i, sticky="w", padx=4)
            entrada = ttk.Entry(padre, width=ANCHOS[clave],
                                font=("Segoe UI", 12, "bold") if destacado else letra)
            entrada.grid(row=fila + 1, column=columna + i, sticky="w", padx=4, pady=(0, 2))
            # Al salir del campo o con Enter, nunca a cada tecla: ver números
            # cambiar solos mientras se escribe se siente roto.
            entrada.bind("<FocusIn>", lambda e, c=clave: self._anotar(c))
            entrada.bind("<FocusOut>", lambda e, c=clave: self.recalcular(c))
            self.entradas[clave] = entrada
        self.limpiar()

    # ------------------------------------------------------------------ #
    def orden(self) -> list:
        """Los campos en el orden en que se ven (para encadenar el Enter)."""
        return [self.entradas[c] for c, _ in CAMPOS]

    def clave_de(self, entrada):
        return next((c for c, e in self.entradas.items() if e is entrada), None)

    def _anotar(self, clave):
        self._visto[clave] = self.entradas[clave].get().strip()

    def _anotar_todo(self):
        for clave in self.entradas:
            self._anotar(clave)

    def _poner(self, clave, texto):
        entrada = self.entradas[clave]
        estado = str(entrada.cget("state"))
        if estado == "disabled":
            entrada.config(state="normal")
        entrada.delete(0, "end")
        if texto:
            entrada.insert(0, texto)
        if estado == "disabled":
            entrada.config(state="disabled")

    def iva(self) -> float:
        """El IVA escrito; vacío o algo que no es un IVA es el general (21 %)."""
        valor = precios.leer_numero(self.entradas["iva"].get())
        if valor is None or valor < 0 or valor > 100:
            return precios.IVA_POR_DEFECTO
        return valor

    def recalcular(self, campo=None):
        """Completa los demás a partir del campo que se tocó (si cambió).

        Sin campo (None) solo rellena huecos sin pisar nada: es lo que se hace
        antes de guardar, por si el último número se escribió y se apretó el
        botón con el mouse sin salir del campo."""
        if campo is not None and self.entradas[campo].get().strip() == self._visto.get(campo):
            return
        actuales = {c: e.get() for c, e in self.entradas.items()}
        cambio = campo
        if campo == "iva":
            # Cambió el IVA: el costo sin IVA es el del proveedor y queda; el
            # precio de costo (con IVA) es la consecuencia, y de ahí la venta.
            self._poner("iva", texto_iva(self.iva()))
            if precios.leer_numero(actuales["costo_sin_iva"]) is not None:
                cambio = "costo_sin_iva"
            elif precios.leer_numero(actuales["precio_costo"]) is not None:
                cambio = "precio_costo"
            else:
                self._anotar_todo()
                return
        try:
            resultado = precios.recalcular(
                costo_sin_iva=actuales["costo_sin_iva"], precio_costo=actuales["precio_costo"],
                margen=actuales["margen"], precio_final=actuales["precio_final"],
                cambio=cambio, iva=self.iva())
        except Exception:
            return   # un número raro nunca puede trabar la pantalla
        for clave in ("costo_sin_iva", "precio_costo", "margen", "precio_final"):
            texto = texto_plata(resultado.get(clave))
            actual = self.entradas[clave].get().strip()
            # Se reescribe el campo tocado (así se VE cómo se leyó lo escrito:
            # "1.500" queda "1500.00") y los que cambiaron de valor. Con
            # campo=None no se borra nada que no se haya podido leer: un
            # "mil" en el precio tiene que llegar así al chequeo de guardar.
            if actual != texto and (clave == campo or texto):
                self._poner(clave, texto)
        self._anotar_todo()

    def valores(self) -> dict:
        """Lo escrito, leído a la argentina ("1.500" es mil quinientos).
        Un campo vacío es None; uno con algo que no es un número, también:
        para distinguirlos está `ilegibles()`."""
        return {c: precios.leer_numero(e.get()) for c, e in self.entradas.items() if c != "iva"}

    def ilegibles(self) -> list:
        """Los títulos de los campos que tienen algo escrito que no es un número."""
        titulos = dict(CAMPOS)
        return [titulos[c] for c, e in self.entradas.items()
                if e.get().strip() and precios.leer_numero(e.get()) is None]

    def hay_costos(self) -> bool:
        v = self.valores()
        return any(v[c] is not None for c in ("costo_sin_iva", "precio_costo", "margen"))

    def cargar(self, producto: dict):
        """Los números guardados de un producto. Un 0 es "nunca se cargó" y se
        ve vacío (la convención de la hoja de Precios)."""
        valores = precios.valores_para_pantalla(producto)
        iva = precios.iva_implicito(producto.get("costo_sin_iva"), producto.get("precio_compra"))
        self._poner("iva", texto_iva(iva if iva is not None else precios.IVA_POR_DEFECTO))
        for clave in ("costo_sin_iva", "precio_costo", "margen", "precio_final"):
            self._poner(clave, texto_plata(valores.get(clave)))
        self._anotar_todo()

    def limpiar(self):
        for clave in self.entradas:
            self._poner(clave, "")
        self._poner("iva", texto_iva(precios.IVA_POR_DEFECTO))
        self._anotar_todo()

    def habilitar(self, habilitado: bool):
        for entrada in self.entradas.values():
            entrada.config(state="normal" if habilitado else "disabled")


def encadenar_enter(campos: list, boton, *, al_pasar=None):
    """Enter (y el Enter del teclado numérico) pasa al campo siguiente, y en
    el botón lo aprieta: lo que Leo pidió para Precios en noviembre, igual en
    el alta y en Filtros. `al_pasar(campo)` corre antes de moverse (ahí se
    recalcula, así el siguiente ya muestra el número deducido)."""
    orden = list(campos) + [boton]
    for actual, siguiente in zip(orden, orden[1:]):
        def _pasar(event, a=actual, s=siguiente):
            if al_pasar is not None:
                al_pasar(a)
            s.focus_set()
            if isinstance(s, ttk.Entry):
                s.selection_range(0, "end")   # tipear reemplaza lo que había
            return "break"
        for tecla in ("<Return>", "<KP_Enter>"):
            actual.bind(tecla, _pasar)

    def _apretar(event=None):
        boton.invoke()   # no hace nada si está deshabilitado
        return "break"
    for tecla in ("<Return>", "<KP_Enter>"):
        boton.bind(tecla, _apretar)

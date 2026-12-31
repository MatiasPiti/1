"""El Dueño Remoto con el tema nuevo: oscuro de entrada, y claro con un botón.

Pedido de Matías (26/12/2026): "cambiarle la estética al Dueño Remoto, más
agradable a la vista, similar pero no igual a la versión de celular, con el
modo oscuro por defecto". Lo que se cuida acá es lo que se VE:

1. Abre en OSCURO si Leo nunca eligió, y la pantalla de conexión también.
2. Cada texto se lee sobre su fondo, en los dos modos: se mide el contraste
   (WCAG, 4,5 a 1) de los colores que de verdad tienen los estilos y los
   widgets, no de la paleta en un papel.
3. El botón pasa de un modo al otro CON LA VENTANA ABIERTA y no queda nada
   pintado con el modo anterior (se recorre cada widget, cada etiqueta de
   cada lista, el desplegable de los Combobox y el gráfico del Dashboard).
4. La elección se guarda en el config.ini del Dueño Remoto SIN tocar la
   conexión (ahí viven la dirección y el token: perderlos obliga a tipear el
   token, regla 4), y si el config.ini no se puede leer no se escribe nada.
5. El Panel del local (y con él la Caja y las demás) sigue con el tema de
   siempre.
6. La franja roja de "sin conexión" aparece cuando se corta y se va cuando
   vuelve.
7. "Cancelar oferta" y "Dar por resuelto" quedan abajo de su lista (salían a
   la derecha, cortados).

Contra la API remota levantada de verdad: es como lo usa Leo.
"""
import os
import socket
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

base = tempfile.mkdtemp(prefix="dueno_remoto_tema_")
from pos_core import paths  # noqa: E402
paths.set_base_override(base)

import tkinter as tk  # noqa: E402
from tkinter import ttk, messagebox  # noqa: E402

for _nombre in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, _nombre, lambda *a, **k: None)

from pos_core import db, products, config  # noqa: E402
from apps import theme  # noqa: E402
from apps.theme import COLORS, OTTER_OSCURO, OTTER_CLARO  # noqa: E402

db.preparar_base()
products.crear_producto(codigo="7790001", nombre="COCA COLA 1,5L.", precio_venta=2600,
                        stock_inicial=5, usuario="prueba")
fallos = []
TOKEN = "token-de-prueba-del-tema"


def ok(texto):
    print("OK:", texto)


def _lum(color: str) -> float:
    r, g, b = (int(color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contraste(a: str, b: str) -> float:
    claro, oscuro = sorted((_lum(a), _lum(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def hexa(widget, color) -> str:
    """Cualquier color de Tk ("white", "#fff") como #rrggbb."""
    r, g, b = (v // 257 for v in widget.winfo_rgb(color))
    return f"#{r:02x}{g:02x}{b:02x}"


# --------------------------------------------------------------------- #
# 0. Las paletas: las mismas claves en las dos (el cambio de modo repinta
#    por clave), y las del Panel también en la de siempre.
# --------------------------------------------------------------------- #
if set(OTTER_OSCURO) != set(OTTER_CLARO):
    fallos.append(f"las paletas oscura y clara no tienen las mismas claves: "
                  f"{sorted(set(OTTER_OSCURO) ^ set(OTTER_CLARO))}")
faltan_en_colors = sorted(k for k in ("estado_ok", "estado_aviso", "estado_peligro", "estado_neutro",
                                      "alerta_bg", "alerta_text", "header_bg", "vencido_bg",
                                      "por_vencer_bg", "on_accent") if k not in COLORS)
if faltan_en_colors:
    fallos.append(f"al tema de siempre le faltan claves que usa el Panel: {faltan_en_colors}")
else:
    ok("las dos paletas tienen las mismas claves, y la de siempre las que usa el Panel")

from services import remote_api  # noqa: E402
from pos_core.dueno_backend import RemoteBackend  # noqa: E402
from apps.dueno_remoto import main as remoto  # noqa: E402
from apps.master_dueno.main import AppDueno  # noqa: E402

_libre = socket.socket()
_libre.bind(("127.0.0.1", 0))
puerto = _libre.getsockname()[1]
_libre.close()
URL = f"http://127.0.0.1:{puerto}"
servidor = remote_api.iniciar_servidor(puerto=puerto, token=TOKEN, escuchar_en="127.0.0.1")
config.actualizar_config_dict({"conexion_remota": {"url": URL, "token": TOKEN}})


def conexion_guardada():
    return config.cargar_config(estricto=True)["conexion_remota"]


def medir_contrastes(app, p, modo):
    """Cada par texto/fondo que se ve, leído de los estilos y widgets reales."""
    estilo = ttk.Style(app)
    look = lambda nombre, op, estado=None: hexa(app, estilo.lookup(nombre, op, estado) if estado  # noqa: E731
                                                else estilo.lookup(nombre, op))
    pares = [
        ("texto común", look("TLabel", "foreground"), look("TLabel", "background")),
        ("texto apagado", look("Muted.TLabel", "foreground"), look("Muted.TLabel", "background")),
        ("título de cada recuadro", look("TLabelframe.Label", "foreground"), look("TLabelframe.Label", "background")),
        ("título del encabezado", look("Titulo.TLabel", "foreground"), look("Titulo.TLabel", "background")),
        ("subtítulo del encabezado", look("Subtitulo.TLabel", "foreground"), look("Subtitulo.TLabel", "background")),
        ("conexión en el encabezado", look("Encabezado.TLabel", "foreground"), look("Encabezado.TLabel", "background")),
        ("botón", look("TButton", "foreground"), look("TButton", "background")),
        ("botón principal", look("Accent.TButton", "foreground"), look("Accent.TButton", "background")),
        ("botón principal con foco", look("Accent.TButton", "foreground"),
         look("Accent.TButton", "background", ["focus"])),
        ("botón rojo", look("Danger.TButton", "foreground"), look("Danger.TButton", "background")),
        ("botón del modo", look("Encabezado.TButton", "foreground"), look("Encabezado.TButton", "background")),
        ("campo", look("TEntry", "foreground"), look("TEntry", "fieldbackground")),
        ("lista", look("Treeview", "foreground"), look("Treeview", "background")),
        ("fila elegida", look("Treeview", "foreground", ["selected"]), look("Treeview", "background", ["selected"])),
        ("títulos de columna", look("Treeview.Heading", "foreground"), look("Treeview.Heading", "background")),
        ("pestaña", look("TNotebook.Tab", "foreground"), look("TNotebook.Tab", "background")),
        ("pestaña elegida", look("TNotebook.Tab", "foreground", ["selected"]),
         look("TNotebook.Tab", "background", ["selected"])),
        ("franja sin conexión", hexa(app, app._franja_sin_conexion.cget("fg")),
         hexa(app, app._franja_sin_conexion.cget("bg"))),
        ("fila rayada", look("Treeview", "foreground"),
         hexa(app, str(app.tree_vencimientos.tag_configure("odd", "background")))),
        ("vencido", hexa(app, str(app.tree_vencimientos.tag_configure("vencido", "foreground"))),
         hexa(app, str(app.tree_vencimientos.tag_configure("vencido", "background")))),
        ("por vencer", look("Treeview", "foreground"),
         hexa(app, str(app.tree_vencimientos.tag_configure("por_vencer", "background")))),
    ]
    for clave in ("danger", "warning", "success", "muted"):
        theme.pintar(app.lbl_venc_resumen, fg=clave)
        pares.append((f"resumen de vencimientos ({clave})", hexa(app, app.lbl_venc_resumen.cget("fg")),
                      hexa(app, app.lbl_venc_resumen.cget("bg"))))
    for clave in ("estado_ok", "estado_peligro", "estado_neutro"):
        theme.pintar(app._punto_conexion, fg=clave)
        pares.append((f"punto de conexión ({clave})", hexa(app, app._punto_conexion.cget("fg")),
                      hexa(app, app._punto_conexion.cget("bg"))))
    # Apagado (GUARDAR CAMBIOS sin producto) se tiene que poder leer igual,
    # aunque con menos fuerza: 3 a 1.
    apagados = [("botón principal apagado", look("Accent.TButton", "foreground", ["disabled"]),
                 look("Accent.TButton", "background", ["disabled"]))]
    malos = [(n, a, b, round(contraste(a, b), 2)) for n, a, b in pares if contraste(a, b) < 4.5]
    malos += [(n, a, b, round(contraste(a, b), 2)) for n, a, b in apagados if contraste(a, b) < 3]
    if malos:
        fallos.append(f"modo {modo}: textos que no se leen bien sobre su fondo: {malos}")
    else:
        ok(f"modo {modo}: los {len(pares) + len(apagados)} textos se leen sobre su fondo (contraste medido)")
    # Y que el fondo sea de verdad el de ese modo (no el de siempre).
    if look("TLabel", "background") != p["bg"].lower() or hexa(app, app.cget("bg")) != p["bg"].lower():
        fallos.append(f"modo {modo}: el fondo es {look('TLabel', 'background')} y no el del modo ({p['bg']})")


_COLORES = ("background", "foreground", "selectbackground", "selectforeground", "insertbackground",
            "highlightbackground", "activebackground", "activeforeground", "readonlybackground",
            "disabledforeground")


def colores_que_quedaron(app, viejos):
    """Los colores de tk (no ttk) que siguen siendo del modo anterior."""
    quedaron = []

    def mirar(w):
        if not isinstance(w, ttk.Widget):
            for op in _COLORES:
                try:
                    valor = w.cget(op)
                except tk.TclError:
                    continue
                if valor and hexa(w, valor) in viejos:
                    quedaron.append((str(w), op, valor))
        if isinstance(w, (ttk.Treeview, tk.Text)):
            etiquetas = w.tk.splitlist(w.tk.call(w, "tag", "names")) if isinstance(w, ttk.Treeview) \
                else w.tag_names()
            for etiqueta in etiquetas:
                for op in ("background", "foreground"):
                    valor = str(w.tag_configure(etiqueta, op) if isinstance(w, ttk.Treeview)
                                else w.tag_cget(etiqueta, op))
                    if valor and hexa(w, valor) in viejos:
                        quedaron.append((f"{w} etiqueta {etiqueta}", op, valor))
        if isinstance(w, ttk.Combobox):
            lista = w.tk.eval(f"ttk::combobox::PopdownWindow {w}") + ".f.l"
            for op in ("background", "foreground", "selectbackground"):
                valor = w.tk.call(lista, "cget", f"-{op}")
                if hexa(w, valor) in viejos:
                    quedaron.append((f"desplegable de {w}", op, valor))
        for hijo in w.winfo_children():
            mirar(hijo)
    mirar(app)
    return quedaron


try:
    # ----------------------------------------------------------------- #
    # 1. Oscuro de entrada, también la pantalla de conexión
    # ----------------------------------------------------------------- #
    if remoto.tema_guardado() != "oscuro":
        fallos.append(f"sin nada elegido, el Dueño Remoto abre en {remoto.tema_guardado()!r} y no en oscuro")
    _conectar = remoto.PantallaConexion._conectar
    remoto.PantallaConexion._conectar = lambda self: None   # que no se conecte sola
    try:
        pantalla = remoto.PantallaConexion()
        pantalla.update()
        fondo = hexa(pantalla, ttk.Style(pantalla).lookup("TLabel", "background"))
        if fondo != OTTER_OSCURO["bg"].lower() or hexa(pantalla, pantalla.cget("bg")) != OTTER_OSCURO["bg"].lower():
            fallos.append(f"la pantalla de conexión no abre en oscuro (fondo {fondo})")
        else:
            ok("la pantalla de conexión abre en oscuro")
        for pendiente in pantalla.tk.splitlist(pantalla.tk.call("after", "info")):
            pantalla.after_cancel(pendiente)
        pantalla.destroy()
    finally:
        remoto.PantallaConexion._conectar = _conectar

    app = remoto._armar_panel(RemoteBackend(URL, TOKEN))
    app.geometry("1366x728+0+0")
    app.update()
    if app.tema != "oscuro" or app.btn_tema.cget("text") != "Modo claro":
        fallos.append(f"el panel abre en {app.tema!r} con el botón «{app.btn_tema.cget('text')}»")
    else:
        ok("el Dueño Remoto abre en oscuro, con el botón «Modo claro» arriba")

    # ----------------------------------------------------------------- #
    # 2. Se lee todo, en oscuro
    # ----------------------------------------------------------------- #
    medir_contrastes(app, OTTER_OSCURO, "oscuro")

    # ----------------------------------------------------------------- #
    # 6. La franja de "sin conexión"
    # ----------------------------------------------------------------- #
    # El panel revisa solo si hay conexión, al abrir y cada 15 segundos. Esta
    # prueba pintaba el cartel a mano y competía con eso: en una PC cargada, el
    # "conectado" del primer chequeo llegaba justo después y la franja se iba
    # (el CI de Windows, 30/12/2026). Ahora se corta la conexión y se espera a
    # que el panel se dé cuenta, que es lo que ve Leo.
    def espera_que_diga(texto):
        limite = time.monotonic() + 15
        while app.lbl_conexion.cget("text") != texto and time.monotonic() < limite:
            app.update()
            time.sleep(0.02)
        app.update()
        return app.lbl_conexion.cget("text") == texto

    if not espera_que_diga(app.TEXTO_CONECTADO):
        fallos.append(f"con el local contestando, al abrir dice «{app.lbl_conexion.cget('text')}»")

    # Se corta con un chequeo de antes todavía sin contestar: cuando por fin
    # dice "conectado", ya no vale. (Si valiera, se corregiría solo en el
    # chequeo siguiente: por eso se mira todo lo que el panel fue diciendo.)
    fue_diciendo, _decir = [], app._actualizar_cartel_conexion
    app._actualizar_cartel_conexion = lambda conectado: (fue_diciendo.append(conectado), _decir(conectado))
    soltar, contesto = threading.Event(), threading.Event()
    app.backend.verificar_conexion = lambda: (soltar.wait(20), contesto.set(), True)[-1]
    app._verificar_conexion_periodica()
    app.backend.verificar_conexion = lambda: False
    app._verificar_conexion_periodica()
    soltar.set()
    contesto.wait(20)
    time.sleep(0.05)
    if not espera_que_diga(app.TEXTO_SIN_CONEXION) or not app._franja_sin_conexion.winfo_ismapped():
        fallos.append("sin conexión no aparece la franja roja arriba")
    if True in fue_diciendo:
        fallos.append("un chequeo de antes, que contestó tarde, dijo «conectado» con la conexión cortada")

    del app.backend.verificar_conexion      # vuelve la de verdad, contra la API
    app._verificar_conexion_periodica()
    if not espera_que_diga(app.TEXTO_CONECTADO) or app._franja_sin_conexion.winfo_ismapped():
        fallos.append("al volver la conexión la franja roja no se va")
    elif not fallos:
        ok("sin conexión aparece la franja roja; al volver se va y dice «conectado»")

    # ----------------------------------------------------------------- #
    # 7. Los botones abajo de su lista
    # ----------------------------------------------------------------- #
    for pestana, lista, texto in ((app.tab_ofertas, app.tree_ofertas, "Cancelar oferta seleccionada"),
                                  (app.tab_vencimientos, app.tree_vencimientos, "Dar por resuelto")):
        app.nb.select(pestana)
        app.update()
        boton = [w for w in lista.master.winfo_children()
                 if isinstance(w, ttk.Button) and w.cget("text").startswith(texto)][0]
        if boton.winfo_rooty() < lista.winfo_rooty() + lista.winfo_height() - 2:
            fallos.append(f"«{texto}» no quedó abajo de su lista")
        elif boton.winfo_rootx() + boton.winfo_width() > pestana.winfo_rootx() + pestana.winfo_width():
            fallos.append(f"«{texto}» quedó cortado a la derecha")
        else:
            ok(f"«{texto}» queda abajo de su lista, entero")
    app.nb.select(app.tab_dashboard)

    # ----------------------------------------------------------------- #
    # 3. El botón pasa a claro con la ventana abierta, sin restos
    # ----------------------------------------------------------------- #
    app.btn_tema.invoke()
    app.update()
    viejos = {c.lower() for c in OTTER_OSCURO.values()} - {c.lower() for c in OTTER_CLARO.values()}
    quedaron = colores_que_quedaron(app, viejos)
    if app.tema != "claro" or app.btn_tema.cget("text") != "Modo oscuro":
        fallos.append(f"después del botón: tema {app.tema!r}, botón «{app.btn_tema.cget('text')}»")
    elif quedaron:
        fallos.append(f"al pasar a claro quedaron colores del oscuro: {quedaron[:8]} (y {len(quedaron)} en total)")
    else:
        ok("el botón pasa a claro con la ventana abierta y no queda nada pintado de oscuro")
    medir_contrastes(app, OTTER_CLARO, "claro")
    figura = getattr(app, "_figura", None)
    if figura is not None and hexa(app, "#%02x%02x%02x" % tuple(int(c * 255) for c in figura.get_facecolor()[:3])) \
            != OTTER_CLARO["surface"].lower():
        fallos.append("el gráfico del Dashboard siguió con el fondo oscuro")
    # Lo que se abre DESPUÉS (una lista nueva, la ventanita de las facturas
    # PDF, que vuelve a llamar a aplicar_tema) sigue en claro.
    nueva = tk.Listbox(app)
    ventanita = tk.Toplevel(app)
    theme.aplicar_tema(ventanita)
    if hexa(app, nueva.cget("background")) != OTTER_CLARO["field"].lower() \
            or hexa(app, ttk.Style(app).lookup("TLabel", "background")) != OTTER_CLARO["bg"].lower():
        fallos.append("lo que se abre después de pasar a claro no sale en claro")
    else:
        ok("lo que se abre después (una lista, la ventanita de las facturas) sale en claro")
    ventanita.destroy()
    nueva.destroy()

    # ----------------------------------------------------------------- #
    # 4. Se guarda sin tocar la conexión
    # ----------------------------------------------------------------- #
    guardada = conexion_guardada()
    if remoto.tema_guardado() != "claro":
        fallos.append(f"el modo elegido no quedó guardado (dice {remoto.tema_guardado()!r})")
    elif guardada.get("url") != URL or guardada.get("token") != TOKEN:
        fallos.append("guardar el modo tocó la dirección o el token del Dueño Remoto")
    else:
        ok("el modo claro queda guardado y la conexión (dirección y token) sigue igual")

    # Volver a oscuro: tampoco queda nada del claro.
    app.btn_tema.invoke()
    app.update()
    viejos = {c.lower() for c in OTTER_CLARO.values()} - {c.lower() for c in OTTER_OSCURO.values()}
    quedaron = colores_que_quedaron(app, viejos)
    if app.tema != "oscuro" or quedaron or remoto.tema_guardado() != "oscuro":
        fallos.append(f"volver a oscuro: tema {app.tema!r}, guardado {remoto.tema_guardado()!r}, "
                      f"restos del claro {quedaron[:5]}")
    else:
        ok("y vuelve a oscuro igual de limpio")

    # Con el config.ini ilegible: el modo cambia igual y el archivo no se toca.
    ruta = config.config_path()
    with open(ruta, "rb") as f:
        antes = f.read()
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("[conexion_remota\nurl = esto no es un ini\n")
    with open(ruta, "rb") as f:
        roto = f.read()
    app.btn_tema.invoke()
    app.update()
    with open(ruta, "rb") as f:
        despues = f.read()
    if despues != roto:
        fallos.append("con el config.ini ilegible, guardar el modo lo reescribió (se perdería el token)")
    elif app.tema != "claro":
        fallos.append("con el config.ini ilegible, el botón ni siquiera cambió el modo")
    else:
        ok("con el config.ini ilegible el modo cambia igual y el archivo no se toca")
    if remoto.tema_guardado() != "oscuro":
        fallos.append("con el config.ini ilegible, el Dueño Remoto no abre en oscuro")
    with open(ruta, "wb") as f:
        f.write(antes)

    # Y el caso de verdad peligroso: el archivo está bien pero justo no se
    # pudo abrir (el antivirus lo tiene). La lectura común sigue con los
    # valores por defecto y, al guardar, la conexión se perdía.
    _leer = config._leer_texto

    def _ocupado(*a, **k):
        raise PermissionError("el antivirus tiene el archivo")
    config._leer_texto = _ocupado
    try:
        app.btn_tema.invoke()
        app.update()
    finally:
        config._leer_texto = _leer
    guardada = conexion_guardada()
    if guardada.get("url") != URL or guardada.get("token") != TOKEN:
        fallos.append("con el config.ini ocupado un instante, cambiar el modo borró la dirección o el token")
    elif app.tema != "oscuro":
        fallos.append("con el config.ini ocupado, el botón no cambió el modo")
    else:
        ok("con el config.ini ocupado un instante, cambiar el modo no toca la conexión")
    app.destroy()

    # ----------------------------------------------------------------- #
    # 5. El Panel del local sigue con el tema de siempre
    # ----------------------------------------------------------------- #
    local = AppDueno()
    local.update()
    estilo = ttk.Style(local)
    distinto = [(n, op, estilo.lookup(n, op), esperado) for n, op, esperado in (
        ("TLabel", "background", COLORS["bg"]), ("TButton", "background", COLORS["surface"]),
        ("Treeview.Heading", "background", COLORS["accent"]), ("Accent.TButton", "background", COLORS["accent"]),
        ("TNotebook.Tab", "background", COLORS["stripe"])) if hexa(local, estilo.lookup(n, op)) != esperado.lower()]
    if distinto or hasattr(local, "encabezado") or hexa(local, local.cget("bg")) != COLORS["bg"].lower():
        fallos.append(f"el Panel del local cambió de aspecto: {distinto}")
    elif hexa(local, str(local.tree_vencimientos.tag_configure("vencido", "background"))) \
            != COLORS["vencido_bg"].lower():
        fallos.append("en el Panel del local cambió el color de los vencidos")
    else:
        ok("el Panel del local sigue con el tema de siempre (sin encabezado nuevo)")
    local.destroy()
finally:
    servidor.shutdown()

if fallos:
    print("\nFALLAS:")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("\nTodo bien.")

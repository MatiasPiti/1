import 'package:flutter/material.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';
import 'alta.dart';
import 'escanear.dart';
import 'precios.dart';
import 'vencimientos.dart';

/// Adentro de un depósito: lo que hay, y todo lo que se le puede hacer.
class PantallaDeposito extends StatefulWidget {
  const PantallaDeposito({super.key, required this.depositoId, required this.nombreInicial});
  final int depositoId;
  final String nombreInicial;

  @override
  State<PantallaDeposito> createState() => _PantallaDepositoState();
}

class _PantallaDepositoState extends State<PantallaDeposito> {
  DepositoConLista? _datos;
  String? _error;
  final _busqueda = TextEditingController();
  bool _buscando = false;

  ClienteDeposito get _api => context.read<SesionEstado>().api;
  int get _id => widget.depositoId;
  String get _nombre => _datos?.deposito.nombre ?? widget.nombreInicial;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  @override
  void dispose() {
    _busqueda.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final datos = await _api.deposito(_id, q: _busqueda.text.trim());
      if (mounted) {
        setState(() {
          _datos = datos;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.codigo == 'deposito_no_existe') {
        mostrarMensaje(context, e.mensaje, error: true);
        Navigator.of(context).pop();
        return;
      }
      setState(() => _error = e.mensaje);
    }
  }

  /// La cantidad cambió mientras se miraba (otro celular, un traspaso): se
  /// recarga y se avisa, sin pisar nada.
  bool _siCambio(ApiError e) {
    if (e.codigo != 'cantidad_cambio') return false;
    mostrarMensaje(context, e.mensaje, error: true);
    _cargar();
    return true;
  }

  /// [llegaron]: se sumó mercadería; el mensaje ofrece anotar cuándo vence
  /// (opcional: si no lo toca, se va solo).
  void _listo(Resultado r, String que, {int? llegaron}) {
    if (!mounted) return;
    final repetida = r.repetida ? ' (ya estaba hecho)' : '';
    mostrarMensaje(
      context,
      '${r.nombre}: $que$repetida',
      accion: llegaron == null
          ? null
          : SnackBarAction(
              label: 'Anotar vencimiento',
              onPressed: () {
                if (mounted) {
                  anotarVencimiento(context, codigo: r.codigo, nombre: r.nombre, depositoId: _id, cantidad: llegaron);
                }
              },
            ),
    );
    _cargar();
  }

  Future<void> _vence(ProductoEnDeposito p) async {
    await anotarVencimiento(context, codigo: p.codigo, nombre: p.nombre, depositoId: _id);
  }

  // ------------------------------ acciones ------------------------------ //

  Future<void> _sumar(ProductoEnDeposito p) async {
    final n = await pedirCantidad(context, titulo: '¿Cuántos llegaron?', ayuda: p.nombre, boton: 'Sumar');
    if (n == null || !mounted) return;
    final r = await conReintento(
      context,
      (op) => _api.mover(_id, p.codigo, accion: 'sumar', cantidad: n, operacion: op),
    );
    if (r != null) _listo(r, 'ahora hay ${numero(r.cantidad)} en $_nombre', llegaron: n);
  }

  Future<void> _restar(ProductoEnDeposito p) async {
    final n = await pedirCantidad(
      context,
      titulo: '¿Cuántos salieron?',
      ayuda: '${p.nombre}\n(hay ${numero(p.cantidad)})',
      maximo: p.cantidad,
      boton: 'Seguir',
    );
    if (n == null || !mounted) return;
    final motivo = await showDialog<String>(
      context: context,
      builder: (c) => SimpleDialog(
        title: const Text('¿Por qué salieron?'),
        children: [
          for (final m in const ['Se rompieron', 'Se vencieron', 'Se usaron en el negocio', 'Otro motivo'])
            SimpleDialogOption(
              onPressed: () => Navigator.pop(c, m),
              child: Text(m, style: const TextStyle(fontSize: 16)),
            ),
        ],
      ),
    );
    if (motivo == null || !mounted) return;
    final r = await conReintento(
      context,
      (op) => _api.mover(_id, p.codigo, accion: 'restar', cantidad: n, motivo: motivo, operacion: op),
    );
    if (r != null) _listo(r, 'quedan ${numero(r.cantidad)}');
  }

  Future<void> _contar(ProductoEnDeposito p) async {
    final n = await pedirCantidad(
      context,
      titulo: '¿Cuántos hay?',
      ayuda: '${p.nombre}\nContalos y escribí cuántos hay en total (el sistema dice ${numero(p.cantidad)}).',
      inicial: p.cantidad,
      minimo: 0,
      boton: 'Guardar',
    );
    if (n == null || n == p.cantidad || !mounted) return;
    final r = await conReintento(
      context,
      (op) => _api.mover(_id, p.codigo, accion: 'corregir', cantidad: n, esperado: p.cantidad, operacion: op),
      manejar: _siCambio,
    );
    if (r != null) _listo(r, 'quedó en ${numero(r.cantidad)}');
  }

  Future<void> _alLocal(ProductoEnDeposito p) async {
    final n = await pedirCantidad(
      context,
      titulo: '¿Cuántos pasás al local?',
      ayuda: '${p.nombre}\nSe suman al stock de la Caja (hay ${numero(p.cantidad)} acá).',
      maximo: p.cantidad,
      boton: 'Pasar',
    );
    if (n == null || !mounted) return;
    final r = await conReintento(context, (op) => _api.traspasar(_id, p.codigo, n, operacion: op));
    if (r == null) return;
    final pendiente = r.ventasPendientes > 0
        ? ' (la Caja todavía va a descontar ${numero(r.ventasPendientes)} de ventas que ya se hicieron)'
        : '';
    _listo(r, 'el local tiene ${numero(r.destino?.cantidad ?? r.stockLocal)}$pendiente');
  }

  Future<void> _aOtro(ProductoEnDeposito p) async {
    List<Deposito> otros;
    try {
      otros = [
        for (final d in await _api.depositos())
          if (d.id != _id) d,
      ];
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, e.mensaje, error: true);
      return;
    }
    if (!mounted) return;
    if (otros.isEmpty) {
      mostrarMensaje(context, 'No hay otro depósito: crealo primero en la lista de depósitos.', error: true);
      return;
    }
    final destino = await showDialog<Deposito>(
      context: context,
      builder: (c) => SimpleDialog(
        title: const Text('¿A qué depósito?'),
        children: [
          for (final d in otros)
            SimpleDialogOption(
              onPressed: () => Navigator.pop(c, d),
              child: Text(d.nombre, style: const TextStyle(fontSize: 17)),
            ),
        ],
      ),
    );
    if (destino == null || !mounted) return;
    final n = await pedirCantidad(
      context,
      titulo: '¿Cuántos pasás a «${destino.nombre}»?',
      ayuda: '${p.nombre}\n(hay ${numero(p.cantidad)} acá)',
      maximo: p.cantidad,
      boton: 'Pasar',
    );
    if (n == null || !mounted) return;
    final r = await conReintento(
      context,
      (op) => _api.traspasar(_id, p.codigo, n, destinoId: destino.id, operacion: op),
    );
    if (r != null) _listo(r, 'en «${destino.nombre}» hay ${numero(r.destino?.cantidad ?? 0)}');
  }

  Future<void> _quitar(ProductoEnDeposito p) async {
    final si = await confirmar(
      context,
      titulo: 'Sacar de la lista',
      mensaje: '«${p.nombre}» deja de aparecer en $_nombre. El producto sigue en el sistema.',
      si: 'Sacar',
    );
    if (!si || !mounted) return;
    final hecho = await conReintento(context, (op) async {
      await _api.quitar(_id, p.codigo, operacion: op);
      return true;
    });
    if (hecho == true && mounted) {
      mostrarMensaje(context, '«${p.nombre}» salió de la lista');
      _cargar();
    }
  }

  Future<void> _dondeHay(ProductoEnDeposito p) async {
    StockProducto s;
    try {
      s = await _api.producto(p.codigo);
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, e.mensaje, error: true);
      return;
    }
    if (mounted) await mostrarProducto(context, s);
  }

  void _acciones(ProductoEnDeposito p) {
    showModalBottomSheet<void>(
      context: context,
      // Son muchas opciones: el cartel crece lo que haga falta y, en un celular
      // chico, se desplaza (si no, las últimas quedan cortadas abajo).
      isScrollControlled: true,
      builder: (c) {
        void hacer(Future<void> Function(ProductoEnDeposito) f) {
          Navigator.pop(c);
          f(p);
        }

        return SafeArea(
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                ListTile(
                  title: Text(p.nombre, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 18)),
                  subtitle: Text(
                    '${textoPrecio(p.precioVenta)} · hay ${numero(p.cantidad)} acá · ${numero(p.stockLocal)} en el local',
                  ),
                ),
                const Divider(height: 1),
                if (p.activo)
                  ListTile(
                    leading: const Icon(Icons.add_box_outlined),
                    title: const Text('Llegaron más'),
                    onTap: () => hacer(_sumar),
                  ),
                if (p.cantidad > 0)
                  ListTile(
                    leading: const Icon(Icons.indeterminate_check_box_outlined),
                    title: const Text('Salieron (rotura, vencido...)'),
                    onTap: () => hacer(_restar),
                  ),
                ListTile(
                  leading: const Icon(Icons.fact_check_outlined),
                  title: const Text('Contar: corregir la cantidad'),
                  onTap: () => hacer(_contar),
                ),
                if (p.cantidad > 0 && p.activo) ...[
                  ListTile(
                    leading: const Icon(Icons.storefront_outlined),
                    title: const Text('Pasar al local'),
                    onTap: () => hacer(_alLocal),
                  ),
                  ListTile(
                    leading: const Icon(Icons.local_shipping_outlined),
                    title: const Text('Pasar a otro depósito'),
                    onTap: () => hacer(_aOtro),
                  ),
                ],
                ListTile(
                  leading: const Icon(Icons.travel_explore),
                  title: const Text('Precio y dónde hay'),
                  onTap: () => hacer(_dondeHay),
                ),
                ListTile(
                  leading: const Icon(Icons.edit_calendar),
                  title: const Text('Anotar fecha de vencimiento'),
                  onTap: () => hacer(_vence),
                ),
                if (p.cantidad == 0)
                  ListTile(
                    leading: const Icon(Icons.playlist_remove),
                    title: const Text('Sacar de la lista'),
                    onTap: () => hacer(_quitar),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }

  Future<void> _escanear() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => PantallaEscanear(depositoId: _id, nombreDeposito: _nombre),
      ),
    );
    if (mounted) _cargar();
  }

  Future<void> _agregarSinEscanear() async {
    final sumado = await Navigator.of(context).push<({Resultado resultado, int cantidad})>(
      MaterialPageRoute(
        builder: (_) => PantallaBuscarProducto(depositoId: _id, nombreDeposito: _nombre),
      ),
    );
    if (!mounted) return;
    if (sumado == null) {
      _cargar();
      return;
    }
    final r = sumado.resultado;
    _listo(r, 'ahora hay ${numero(r.cantidad)} en $_nombre', llegaron: sumado.cantidad);
  }

  Future<void> _menu(String v) async {
    if (v == 'movimientos') {
      await Navigator.of(context).push(
        MaterialPageRoute(
          builder: (_) => PantallaMovimientos(depositoId: _id, nombreDeposito: _nombre),
        ),
      );
    } else if (v == 'renombrar') {
      final nombre = await pedirTexto(context, titulo: 'Cambiar el nombre', etiqueta: 'Nombre', inicial: _nombre);
      if (nombre == null || nombre.isEmpty || nombre == _nombre || !mounted) return;
      final hecho = await conReintento(context, (op) => _api.renombrarDeposito(_id, nombre, operacion: op));
      if (hecho != null) _cargar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final datos = _datos;
    final Widget lista;
    if (datos == null && _error != null) {
      lista = ErrorConReintento(mensaje: _error!, reintentar: _cargar);
    } else if (datos == null) {
      lista = const Center(child: CircularProgressIndicator());
    } else if (datos.lista.isEmpty) {
      lista = EstadoVacio(
        icono: _busqueda.text.isEmpty ? Icons.inventory_2_outlined : Icons.search_off,
        titulo: _busqueda.text.isEmpty ? 'Este depósito está vacío' : 'Nada con «${_busqueda.text}» acá',
        texto: _busqueda.text.isEmpty ? 'Escaneá lo que hay o lo que va llegando.' : null,
      );
    } else {
      lista = RefreshIndicator(
        onRefresh: _cargar,
        child: ListView.separated(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
          itemCount: datos.lista.length,
          separatorBuilder: (_, _) => const SizedBox(height: 6),
          itemBuilder: (_, i) => _FilaProducto(producto: datos.lista[i], alTocar: () => _acciones(datos.lista[i])),
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: _buscando
            ? TextField(
                key: const Key('busqueda_deposito'),
                controller: _busqueda,
                autofocus: true,
                decoration: const InputDecoration(
                  hintText: 'Buscar en este depósito',
                  filled: false,
                  border: InputBorder.none,
                ),
                onChanged: (_) => _cargar(),
              )
            : Text(_nombre),
        actions: [
          IconButton(
            tooltip: _buscando ? 'Cerrar búsqueda' : 'Buscar',
            icon: Icon(_buscando ? Icons.close : Icons.search),
            onPressed: () {
              setState(() => _buscando = !_buscando);
              if (!_buscando) {
                _busqueda.clear();
                _cargar();
              }
            },
          ),
          PopupMenuButton<String>(
            onSelected: _menu,
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'movimientos', child: Text('Lo último que pasó')),
              PopupMenuItem(value: 'renombrar', child: Text('Cambiar el nombre')),
            ],
          ),
        ],
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (datos != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: Text(
                '${numero(datos.deposito.unidades)} unidades · ${numero(datos.deposito.productosConStock)} productos con stock',
                style: TextStyle(color: esquema.onSurfaceVariant, fontSize: 15),
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: FilledButton.icon(
              key: const Key('boton_escanear'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(64)),
              onPressed: _escanear,
              icon: const Icon(Icons.qr_code_scanner_rounded, size: 30),
              label: const Text('Escanear lo que llegó', style: TextStyle(fontSize: 19)),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            child: OutlinedButton.icon(
              key: const Key('boton_agregar_a_mano'),
              onPressed: _agregarSinEscanear,
              icon: const Icon(Icons.search),
              label: const Text('Agregar sin escanear (buscar por nombre)'),
            ),
          ),
          Expanded(child: lista),
        ],
      ),
    );
  }
}

class _FilaProducto extends StatelessWidget {
  const _FilaProducto({required this.producto, required this.alTocar});
  final ProductoEnDeposito producto;
  final VoidCallback alTocar;

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final estado = ColoresEstado.de(context);
    final p = producto;
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: alTocar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(p.nombre, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600)),
                    const SizedBox(height: 2),
                    Text(
                      textoPrecio(p.precioVenta),
                      key: ValueKey('precio_${p.codigo}'),
                      style: TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                        color: p.precioVenta > 0 ? esquema.onSurface : esquema.onSurfaceVariant,
                      ),
                    ),
                    Text(
                      'Código ${p.codigo} · en el local: ${numero(p.stockLocal)}',
                      style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
                    ),
                    if (!p.activo)
                      Text('Dado de baja en el sistema', style: TextStyle(fontSize: 13, color: estado.aviso)),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Text(
                numero(p.cantidad),
                key: ValueKey('cantidad_${p.codigo}'),
                style: TextStyle(
                  fontSize: 26,
                  fontWeight: FontWeight.w800,
                  color: p.cantidad == 0 ? esquema.onSurfaceVariant : esquema.primary,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Buscar un producto del sistema por nombre o código, para cargarlo sin escanear.
class PantallaBuscarProducto extends StatefulWidget {
  const PantallaBuscarProducto({super.key, required this.depositoId, required this.nombreDeposito});
  final int depositoId;
  final String nombreDeposito;

  @override
  State<PantallaBuscarProducto> createState() => _PantallaBuscarProductoState();
}

class _PantallaBuscarProductoState extends State<PantallaBuscarProducto> {
  final _q = TextEditingController();
  List<ProductoCatalogo> _resultados = const [];
  String? _error;
  int _pedido = 0;

  ClienteDeposito get _api => context.read<SesionEstado>().api;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _buscar(String texto) async {
    final n = ++_pedido;
    if (texto.trim().length < 2) {
      setState(() {
        _resultados = const [];
        _error = null;
      });
      return;
    }
    try {
      final r = await _api.buscar(texto.trim());
      if (mounted && n == _pedido) {
        setState(() {
          _resultados = r;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted && n == _pedido) setState(() => _error = e.mensaje);
    }
  }

  Future<void> _elegir(ProductoCatalogo p) async {
    final n = await pedirCantidad(
      context,
      titulo: '¿Cuántos hay en ${widget.nombreDeposito}?',
      ayuda: '${p.nombre}\nSe suman a lo que ya hubiera.',
      boton: 'Sumar',
    );
    if (n == null || !mounted) return;
    final r = await conReintento(
      context,
      (op) => _api.mover(widget.depositoId, p.codigo, accion: 'sumar', cantidad: n, operacion: op),
    );
    if (r == null || !mounted) return;
    // El mensaje (con "Anotar vencimiento") lo muestra la pantalla del depósito.
    Navigator.of(context).pop((resultado: r, cantidad: n));
  }

  Future<void> _alta() async {
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => PantallaAlta(depositoId: widget.depositoId, nombreDeposito: widget.nombreDeposito),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Buscar producto')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: TextField(
              key: const Key('campo_buscar'),
              controller: _q,
              autofocus: true,
              decoration: const InputDecoration(labelText: 'Nombre o código', prefixIcon: Icon(Icons.search)),
              onChanged: _buscar,
            ),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(_error!, style: TextStyle(color: esquema.error)),
            ),
          Expanded(
            child: ListView(
              children: [
                for (final p in _resultados)
                  ListTile(
                    title: Text(p.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text(
                      'Código ${p.codigo} · ${textoPrecio(p.precioVenta)} · local ${numero(p.stockLocal)} · '
                      'depósitos ${numero(p.enDepositos)}',
                    ),
                    onTap: () => _elegir(p),
                  ),
                Padding(
                  padding: const EdgeInsets.all(16),
                  child: OutlinedButton.icon(
                    onPressed: _alta,
                    icon: const Icon(Icons.add_circle_outline),
                    label: const Text('¿No está? Dar de alta un producto nuevo'),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Lo último que pasó en un depósito.
class PantallaMovimientos extends StatefulWidget {
  const PantallaMovimientos({super.key, required this.depositoId, required this.nombreDeposito});
  final int depositoId;
  final String nombreDeposito;

  @override
  State<PantallaMovimientos> createState() => _PantallaMovimientosState();
}

class _PantallaMovimientosState extends State<PantallaMovimientos> {
  List<MovimientoDeposito>? _lista;
  String? _error;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    try {
      final l = await context.read<SesionEstado>().api.movimientos(widget.depositoId, limite: 100);
      if (mounted) {
        setState(() {
          _lista = l;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final lista = _lista;
    return Scaffold(
      appBar: AppBar(title: Text('Movimientos · ${widget.nombreDeposito}')),
      body: lista == null
          ? (_error != null
                ? ErrorConReintento(mensaje: _error!, reintentar: _cargar)
                : const Center(child: CircularProgressIndicator()))
          : lista.isEmpty
          ? const EstadoVacio(icono: Icons.history, titulo: 'Todavía no pasó nada acá')
          : RefreshIndicator(
              onRefresh: _cargar,
              child: ListView.separated(
                itemCount: lista.length,
                separatorBuilder: (_, _) => const Divider(height: 1),
                itemBuilder: (_, i) {
                  final m = lista[i];
                  return ListTile(
                    title: Text(m.nombre ?? m.descripcion, style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text(
                      '${m.nombre == null ? '' : '${m.descripcion} · '}${fechaHora(m.fechaHora)} · ${m.usuario}',
                    ),
                    trailing: m.resultante == null
                        ? null
                        : Text(numero(m.resultante!), style: TextStyle(fontSize: 18, color: esquema.primary)),
                  );
                },
              ),
            ),
    );
  }
}

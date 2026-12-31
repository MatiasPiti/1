import 'package:flutter/material.dart';
import 'package:otter_comun/escaner.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/vencimientos.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';

// Cómo se lee la fecha, el diálogo que la pide y la tarjeta de la lista viven
// en el paquete común (Leo los usa en su app): se reexportan para los imports
// de siempre.
export 'package:otter_comun/vencimientos.dart';

const _nombreApp = 'Otter Depósito';

/// Cuando la PC no conoce las rutas de vencimientos (ApiCelular anterior a 2.3.0).
const mensajePcSinVencimientos = 'La PC del local tiene una versión sin lo de los vencimientos: hay que actualizarla.';

/// Pide la fecha y la anota en la PC. Devuelve lo anotado, o null si se
/// canceló o no se pudo (el mensaje ya se mostró). [depositoId] es el lugar
/// fijo; con [lugares], se elige en el diálogo.
Future<Vencimiento?> anotarVencimiento(
  BuildContext context, {
  required String codigo,
  required String nombre,
  int? depositoId,
  List<Deposito>? lugares,
  int? cantidad,
}) async {
  final datos = await pedirVencimiento(
    context,
    producto: nombre,
    cantidad: cantidad,
    lugares: lugares,
    lugar: lugares == null ? null : (depositoId ?? context.read<AjustesEstado>().ultimoDeposito),
  );
  if (datos == null || !context.mounted) return null;
  final api = context.read<SesionEstado>().api;
  final avisos = context.read<AvisosVencimiento>();
  final v = await conReintento(
    context,
    (op) => api.anotarVencimiento(
      codigo,
      datos.fecha,
      cantidad: datos.cantidad,
      depositoId: lugares == null ? depositoId : datos.depositoId,
      operacion: op,
    ),
    manejar: (e) {
      if (!e.pcVieja) return false;
      mostrarMensaje(context, mensajePcSinVencimientos, error: true);
      return true;
    },
  );
  if (v == null || !context.mounted) return null;
  // Lo acaba de escribir él: el cartel de "por vencer" no se lo repite.
  avisos.yaVisto(v);
  mostrarMensaje(context, textoAnotado(v));
  avisos.revisar();
  return v;
}

// --------------------------------------------------------------------------- //
// La pantalla de vencimientos
// --------------------------------------------------------------------------- //

/// Lo que vence: lo que hay que mirar ya (vencido o dentro de los días de
/// aviso), todo lo anotado, y lo ya resuelto. Desde acá se anota una fecha
/// nueva y se da por resuelta una (se vendió, se tiró, se anotó mal).
class PantallaVencimientos extends StatefulWidget {
  const PantallaVencimientos({super.key});

  @override
  State<PantallaVencimientos> createState() => _PantallaVencimientosState();
}

class _PantallaVencimientosState extends State<PantallaVencimientos> {
  String _filtro = 'avisar';
  VistaVencimientos? _vista;
  String? _error;
  int _pedido = 0;

  ClienteDeposito get _api => context.read<SesionEstado>().api;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    final n = ++_pedido;
    try {
      final vista = await _api.vencimientos(filtro: _filtro);
      if (!mounted || n != _pedido) return;
      setState(() {
        _vista = vista;
        _error = null;
      });
    } on ApiError catch (e) {
      if (!mounted || n != _pedido) return;
      setState(() => _error = e.pcVieja ? mensajePcSinVencimientos : e.mensaje);
    }
  }

  void _cambiarFiltro(String filtro) {
    if (filtro == _filtro) return;
    setState(() {
      _filtro = filtro;
      _vista = null;
      _error = null;
    });
    _cargar();
  }

  Future<void> _anotarNuevo() async {
    final elegido = await Navigator.of(context)
        .push<({String codigo, String nombre})>(MaterialPageRoute(builder: (_) => const PantallaElegirProducto()));
    if (elegido == null || !mounted) return;
    List<Deposito> lugares;
    try {
      lugares = await _api.depositos();
    } on ApiError catch (e) {
      if (mounted && !e.sesionVencida) mostrarMensaje(context, e.mensaje, error: true);
      return;
    }
    if (!mounted) return;
    final v = await anotarVencimiento(context, codigo: elegido.codigo, nombre: elegido.nombre, lugares: lugares);
    if (v != null && mounted) await _cargar();
  }

  Future<void> _resolver(Vencimiento v) async {
    final motivo = await pedirMotivoResolver(context, v);
    if (motivo == null || !mounted) return;
    final avisos = context.read<AvisosVencimiento>();
    // Resolver dos veces no cambia nada (la PC contesta "repetida"): reintentar es seguro.
    final r = await conReintento(context, (_) => _api.resolverVencimiento(v.id, motivo: motivo));
    if (r == null || !mounted) return;
    mostrarMensaje(context, r.repetida ? '${r.nombre}: ya estaba resuelto' : '${r.nombre}: listo, no se avisa más');
    avisos.revisar();
    await _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final vista = _vista;
    final Widget cuerpo;
    if (vista == null && _error != null) {
      cuerpo = ErrorConReintento(mensaje: _error!, reintentar: _cargar);
    } else if (vista == null) {
      cuerpo = const Center(child: CircularProgressIndicator());
    } else if (vista.lista.isEmpty) {
      cuerpo = RefreshIndicator(
        onRefresh: _cargar,
        child: ListView(
          children: [
            switch (_filtro) {
              'avisar' => EstadoVacio(
                icono: Icons.event_available,
                titulo: 'No hay nada por vencer',
                texto:
                    'La app te avisa cuando falten ${vista.diasAviso} días o menos para una fecha anotada. '
                    'Anotar la fecha es opcional.',
              ),
              'pendientes' => const EstadoVacio(
                icono: Icons.event_note,
                titulo: 'Todavía no se anotó ninguna fecha',
                texto: 'Cuando llega mercadería que vence, anotá la fecha con el botón de abajo.',
              ),
              _ => const EstadoVacio(icono: Icons.task_alt, titulo: 'Nada resuelto todavía'),
            },
          ],
        ),
      );
    } else {
      cuerpo = RefreshIndicator(
        onRefresh: _cargar,
        child: ListView.separated(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
          itemCount: vista.lista.length,
          separatorBuilder: (_, _) => const SizedBox(height: 8),
          itemBuilder: (_, i) {
            final v = vista.lista[i];
            return TarjetaVencimiento(vencimiento: v, alTocar: v.resuelto ? null : () => _resolver(v));
          },
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Vencimientos'),
            if (vista != null)
              Text(
                'Avisa ${vista.diasAviso} días antes',
                key: const Key('dias_aviso'),
                style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
              ),
          ],
        ),
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
            child: SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 'avisar', label: Text('Para revisar')),
                ButtonSegment(value: 'pendientes', label: Text('Todo')),
                ButtonSegment(value: 'resueltos', label: Text('Resueltos')),
              ],
              selected: {_filtro},
              onSelectionChanged: (s) => _cambiarFiltro(s.first),
            ),
          ),
          if (vista != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
              child: Text(
                '${numero(vista.vencidos)} vencidos · ${numero(vista.porVencer)} por vencer · '
                '${numero(vista.pendientes)} anotados sin resolver',
                key: const Key('resumen_vencimientos'),
                style: TextStyle(color: esquema.onSurfaceVariant),
              ),
            ),
          Expanded(child: cuerpo),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('boton_anotar_vencimiento'),
        onPressed: _anotarNuevo,
        icon: const Icon(Icons.edit_calendar),
        label: const Text('Anotar fecha'),
      ),
    );
  }
}

/// Elegir el producto al que se le anota la fecha: buscando o escaneando.
/// Solo elige: no carga ni mueve nada.
class PantallaElegirProducto extends StatefulWidget {
  const PantallaElegirProducto({super.key});

  @override
  State<PantallaElegirProducto> createState() => _PantallaElegirProductoState();
}

class _PantallaElegirProductoState extends State<PantallaElegirProducto> {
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

  Future<void> _porCodigo(String codigo) async {
    final c = codigo.trim();
    if (c.isEmpty) return;
    for (final p in _resultados) {
      if (p.codigo == c) {
        Navigator.pop(context, (codigo: p.codigo, nombre: p.nombre));
        return;
      }
    }
    try {
      final s = await _api.producto(c);
      if (mounted) Navigator.pop(context, (codigo: s.codigo, nombre: s.nombre));
    } on ApiError catch (e) {
      if (!mounted || e.sesionVencida) return;
      mostrarMensaje(context, e.codigo == 'no_existe' ? 'El código $c no está en el sistema.' : e.mensaje, error: true);
    }
  }

  Future<void> _escanear() async {
    final codigo = await escanearCodigo(context, nombreApp: _nombreApp);
    if (codigo != null && mounted) await _porCodigo(codigo);
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text('¿Qué producto vence?')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('campo_elegir_producto'),
                    controller: _q,
                    autofocus: true,
                    textInputAction: TextInputAction.search,
                    decoration: const InputDecoration(labelText: 'Nombre o código', prefixIcon: Icon(Icons.search)),
                    onChanged: _buscar,
                    onSubmitted: _porCodigo,
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  tooltip: 'Escanear',
                  iconSize: 30,
                  onPressed: _escanear,
                  icon: const Icon(Icons.qr_code_scanner),
                ),
              ],
            ),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(_error!, style: TextStyle(color: esquema.error)),
            ),
          Expanded(
            child: ListView.builder(
              itemCount: _resultados.length,
              itemBuilder: (_, i) {
                final p = _resultados[i];
                return ListTile(
                  title: Text(p.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text(p.codigo),
                  onTap: () => Navigator.pop(context, (codigo: p.codigo, nombre: p.nombre)),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

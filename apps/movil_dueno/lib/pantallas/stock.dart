import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'depositos.dart';
import 'inicio.dart';
import 'modo_lector.dart';
import 'ofertas.dart';
import 'precios.dart' show abrirPrecios;
import 'producto_nuevo.dart';
import 'umbrales.dart';
import 'vencimientos.dart';

/// Aviso de ventas pendientes (D22). Con el catálogo en 0, las ventas
/// quedan con el descuento pendiente y el StockService lo aplica apenas hay
/// stock: Leo carga 12, la PC contesta 12 y a los 5 s quedan 6. Si lo que
/// cargó era una reposición está bien; si era un conteo, descuenta dos veces.
String? avisoVentasPendientes(ResultadoStock r) {
  final u = r.ventasPendientes.unidades;
  if (u <= 0) return null;
  return 'Ojo: hay $u unidad(es) vendida(s) de este producto que el sistema todavía no descontó. '
      'En unos segundos el stock va a quedar en ${r.stockDespuesDePendientes}. '
      'Si lo que cargaste es un conteo (lo que hay en la góndola), sumale esas $u.';
}

/// La misma idea, en corto, para el modo lector.
String? avisoVentasPendientesCorto(ResultadoStock r) {
  final u = r.ventasPendientes.unidades;
  if (u <= 0) return null;
  return 'Ojo: $u vendida(s) sin descontar todavía: en unos segundos va a quedar en ${r.stockDespuesDePendientes}.';
}

/// Lo demás que se le puede hacer al producto que está abierto, sin ir a
/// buscarlo de nuevo a otra pantalla.
enum _Accion {
  precio(Icons.sell_outlined, 'Precio', null),
  oferta(Icons.percent, 'Oferta', 'las ofertas'),
  alerta(Icons.notifications_outlined, 'Alerta', 'las alertas de cada producto'),
  vencimiento(Icons.event_outlined, 'Vencimiento', 'los vencimientos');

  const _Accion(this.icono, this.texto, this.delContrato4);
  final IconData icono;
  final String texto;

  /// Cómo se llama lo que le falta a una PC sin actualizar (null = lo tienen todas).
  final String? delContrato4;
}

class PantallaStock extends StatefulWidget {
  const PantallaStock({super.key, required this.activa});
  final bool activa;

  @override
  State<PantallaStock> createState() => _PantallaStockState();
}

class _PantallaStockState extends State<PantallaStock> {
  final _busqueda = TextEditingController();
  final _motivo = TextEditingController();
  List<Producto> _resultados = [];
  Producto? _producto;
  List<Movimiento> _movimientos = [];
  int _cantidad = 1;

  /// Aviso del último movimiento si quedaron ventas sin descontar.
  String? _avisoPendientes;

  /// Lo último que se buscó y no trajo nada: se ofrece darlo de alta.
  String? _noEncontrado;
  bool _buscando = false;
  bool _moviendo = false;

  ClienteApi get _api => context.read<SesionEstado>().api;

  @override
  void initState() {
    super.initState();
    _cargarMovimientos();
  }

  @override
  void didUpdateWidget(PantallaStock old) {
    super.didUpdateWidget(old);
    if (widget.activa && !old.activa) _cargarMovimientos();
  }

  @override
  void dispose() {
    _busqueda.dispose();
    _motivo.dispose();
    super.dispose();
  }

  Future<void> _cargarMovimientos() async {
    try {
      final m = await _api.movimientos(limite: 20);
      if (mounted) setState(() => _movimientos = m);
    } on ApiError {
      // la lista de movimientos es secundaria: si falla no se interrumpe a Leo
    }
  }

  Future<void> _buscar(String texto) async {
    if (texto.isEmpty) return;
    setState(() => _buscando = true);
    try {
      final r = await _api.productos(q: texto);
      if (!mounted) return;
      final exacto = r.where((p) => p.codigo == texto).toList();
      setState(() {
        _resultados = r;
        _producto = exacto.isNotEmpty ? exacto.first : (r.length == 1 ? r.first : null);
        _cantidad = 1;
        _avisoPendientes = null;
        _noEncontrado = r.isEmpty ? texto : null;
      });
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _buscando = false);
    }
  }

  Future<void> _mover({required bool sumar}) async {
    final p = _producto;
    if (p == null) return;
    setState(() {
      _moviendo = true;
      _avisoPendientes = null;
    });
    try {
      final r = await _api.movimiento(p.codigo, _cantidad, sumar: sumar, motivo: _motivo.text);
      if (!mounted) return;
      setState(() {
        _producto = p.conStock(r.stockNuevo, stockMinimo: r.stockMinimo, stockMaximo: r.stockMaximo);
        _avisoPendientes = avisoVentasPendientes(r);
        _motivo.clear();
      });
      mostrarMensaje(context, '${sumar ? '+' : '−'}$_cantidad  ${p.nombre} → stock ${r.stockNuevo}');
      _cargarMovimientos();
    } on ApiError catch (e) {
      if (!mounted) return;
      mostrarMensaje(context, e.mensaje, error: true);
      if (e.incierto) _refrescar(p.codigo);
    } finally {
      if (mounted) setState(() => _moviendo = false);
    }
  }

  /// Alta de un producto que no estaba (vacío, o con lo que se buscó). Al
  /// volver queda abierto para cargarle stock o mirarlo.
  Future<void> _darDeAlta({String codigo = '', String nombre = ''}) async {
    final r = await abrirAltaProducto(context, codigo: codigo, nombre: nombre);
    if (r == null || !mounted) return;
    setState(() {
      _producto = r.producto;
      _resultados = [];
      _noEncontrado = null;
      _cantidad = 1;
      _avisoPendientes = null;
    });
    if (r.nuevo) mostrarMensaje(context, '${r.producto.nombre}: dado de alta. Ya está en la Caja.');
    _cargarMovimientos();
  }

  /// Después de un movimiento que no se sabe si se aplicó: trae el stock
  /// real y los últimos movimientos, para que Leo vea cómo quedó antes de repetir.
  Future<void> _refrescar(String codigo) async {
    _cargarMovimientos();
    try {
      final p = await _api.producto(codigo);
      if (mounted && _producto?.codigo == codigo) setState(() => _producto = p);
    } on ApiError {
      // sin conexión todavía: el aviso ya está a la vista
    }
  }

  void _ponerProducto(Producto nuevo) {
    if (mounted && _producto?.codigo == nuevo.codigo) setState(() => _producto = nuevo);
  }

  Future<void> _hacer(_Accion accion, Producto p) async {
    final que = accion.delContrato4;
    if (que != null && !await _laPcTiene(que)) return;
    if (!mounted) return;
    switch (accion) {
      case _Accion.precio:
        await abrirPrecios(context, p, alActualizar: (precios) => _ponerProducto((_producto ?? p).conPrecios(precios)));
      case _Accion.oferta:
        final mensaje = await abrirOfertaNueva(context, p);
        if (!mounted) return;
        if (mensaje != null) mostrarMensaje(context, mensaje);
        await _refrescar(p.codigo); // también si volvió sin crear: ahí se cancela la que tenía
      case _Accion.alerta:
        final nuevo = await abrirUmbral(context, codigo: p.codigo, nombre: p.nombre);
        if (nuevo != null) _ponerProducto(nuevo);
      case _Accion.vencimiento:
        await anotarVencimiento(context, codigo: p.codigo, nombre: p.nombre, enCurso: (v) {
          if (mounted) setState(() => _moviendo = v);
        });
    }
  }

  /// Antes de hacerle llenar nada a Leo.
  Future<bool> _laPcTiene(String que) async {
    String problema;
    try {
      if (await _api.contratoDeLaPc() >= contratoConOfertas) return true;
      problema = textoFaltaActualizar(que);
    } on ApiError catch (e) {
      problema = e.mensaje;
    }
    if (mounted) mostrarMensaje(context, problema, error: true);
    return false;
  }

  @override
  Widget build(BuildContext context) {
    final p = _producto;
    return Scaffold(
      appBar: AppBar(title: const Text('Stock'), actions: [
        IconButton(
          key: const Key('boton_depositos'),
          tooltip: 'Depósitos',
          icon: const Icon(Icons.warehouse_outlined),
          onPressed: () =>
              Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaDepositosLeo())),
        ),
        IconButton(
          key: const Key('boton_producto_nuevo'),
          tooltip: 'Producto nuevo',
          icon: const Icon(Icons.add_box_outlined),
          onPressed: () => _darDeAlta(),
        ),
        const BotonVoz(),
        const BotonAjustes(),
      ]),
      body: RefreshIndicator(
        onRefresh: _cargarMovimientos,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            CampoCodigo(controller: _busqueda, alEnviar: _buscar),
            if (_buscando) const LinearProgressIndicator(),
            const SizedBox(height: 12),
            _BotonModoLector(alVolver: _cargarMovimientos),
            if (_noEncontrado != null && p == null) ...[
              const SizedBox(height: 16),
              _TarjetaNoEncontrado(
                texto: _noEncontrado!,
                alDarDeAlta: () {
                  final datos = datosDeBusqueda(_noEncontrado!);
                  _darDeAlta(codigo: datos.codigo, nombre: datos.nombre);
                },
              ),
            ],
            if (p == null && _resultados.length > 1) ...[
              Seccion('${_resultados.length} resultados'),
              Card(
                child: Column(children: [
                  for (final r in _resultados)
                    ListTile(
                      title: Text(r.nombre),
                      subtitle: Text(r.codigo),
                      trailing: PastillaStock(producto: r),
                      onTap: () => setState(() {
                        _producto = r;
                        _cantidad = 1;
                        _avisoPendientes = null;
                      }),
                    ),
                ]),
              ),
            ],
            if (p != null) ...[
              const SizedBox(height: 16),
              _TarjetaMovimiento(
                producto: p,
                cantidad: _cantidad,
                motivo: _motivo,
                ocupado: _moviendo,
                avisoPendientes: _avisoPendientes,
                alCambiarCantidad: (n) => setState(() => _cantidad = n),
                alMover: _mover,
                alHacer: (accion) => _hacer(accion, p),
                alCerrar: () => setState(() {
                  _producto = null;
                  _avisoPendientes = null;
                }),
              ),
            ],
            const Seccion('Últimos movimientos'),
            if (_movimientos.isEmpty)
              const Card(child: Padding(padding: EdgeInsets.all(20), child: Text('Sin movimientos todavía.')))
            else
              Card(child: Column(children: [for (final m in _movimientos) FilaMovimiento(m: m)])),
          ],
        ),
      ),
    );
  }
}

/// La búsqueda no trajo nada: puede ser un producto que todavía no está.
class _TarjetaNoEncontrado extends StatelessWidget {
  const _TarjetaNoEncontrado({required this.texto, required this.alDarDeAlta});
  final String texto;
  final VoidCallback alDarDeAlta;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Card(
      key: const Key('no_encontrado'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Icon(Icons.search_off_rounded, color: t.colorScheme.onSurfaceVariant),
            const SizedBox(width: 10),
            Expanded(child: Text('No hay ningún producto con «$texto».', style: t.textTheme.titleMedium)),
          ]),
          const SizedBox(height: 6),
          Text('Si es nuevo, dalo de alta desde acá: queda en la Caja apenas lo guardás.',
              style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          const SizedBox(height: 12),
          FilledButton.tonalIcon(
            onPressed: alDarDeAlta,
            icon: const Icon(Icons.add_box_outlined),
            label: const Text('Darlo de alta'),
          ),
        ]),
      ),
    );
  }
}

class _BotonModoLector extends StatelessWidget {
  const _BotonModoLector({required this.alVolver});
  final VoidCallback alVolver;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Card(
      color: t.colorScheme.primary.withValues(alpha: 0.12),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
        leading: Icon(Icons.qr_code_scanner, size: 36, color: t.colorScheme.primary),
        title: const Text('Modo lector', style: TextStyle(fontWeight: FontWeight.w700)),
        subtitle: const Text('Escaneá productos uno tras otro: cada lectura resta (o suma) 1 unidad'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          await Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaModoLector()));
          alVolver();
        },
      ),
    );
  }
}

class _TarjetaMovimiento extends StatelessWidget {
  const _TarjetaMovimiento({
    required this.producto,
    required this.cantidad,
    required this.motivo,
    required this.ocupado,
    required this.avisoPendientes,
    required this.alCambiarCantidad,
    required this.alMover,
    required this.alHacer,
    required this.alCerrar,
  });

  final Producto producto;
  final int cantidad;
  final TextEditingController motivo;
  final bool ocupado;
  final String? avisoPendientes;
  final ValueChanged<int> alCambiarCantidad;
  final Future<void> Function({required bool sumar}) alMover;
  final ValueChanged<_Accion> alHacer;
  final VoidCallback alCerrar;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final color = colorEstado(context, producto.estado);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(producto.nombre, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
                const SizedBox(height: 2),
                Text([producto.codigo, if (producto.marca != null) producto.marca!].join(' · '),
                    style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
                PrecioEfectivo(producto: producto),
              ]),
            ),
            IconButton(tooltip: 'Cerrar', onPressed: alCerrar, icon: const Icon(Icons.close)),
          ]),
          const SizedBox(height: 4),
          // en un solo renglón: sumar y restar tienen que seguir a la vista
          Row(children: [
            for (final a in _Accion.values)
              Expanded(
                child: TextButton(
                  key: Key('producto_${a.name}'),
                  style: TextButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 6)),
                  onPressed: ocupado ? null : () => alHacer(a),
                  child: Column(mainAxisSize: MainAxisSize.min, children: [
                    Icon(a.icono),
                    const SizedBox(height: 2),
                    FittedBox(fit: BoxFit.scaleDown, child: Text(a.texto, style: const TextStyle(fontSize: 12))),
                  ]),
                ),
              ),
          ]),
          const SizedBox(height: 4),
          Container(
            padding: const EdgeInsets.symmetric(vertical: 14),
            decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(14)),
            child: Column(children: [
              Text('Stock actual', style: TextStyle(color: color)),
              Text('${producto.stock}', style: t.textTheme.displayMedium?.copyWith(color: color, fontWeight: FontWeight.w800)),
              Text(_umbrales(producto), style: t.textTheme.bodySmall),
            ]),
          ),
          if (avisoPendientes != null)
            Container(
              key: const Key('aviso_pendientes'),
              margin: const EdgeInsets.only(top: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: c.aviso.withValues(alpha: 0.14), borderRadius: BorderRadius.circular(12)),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(Icons.hourglass_bottom_rounded, color: c.aviso),
                const SizedBox(width: 10),
                Expanded(child: Text(avisoPendientes!)),
              ]),
            ),
          const SizedBox(height: 16),
          SelectorCantidad(valor: cantidad, alCambiar: alCambiarCantidad),
          const SizedBox(height: 12),
          TextField(controller: motivo, decoration: const InputDecoration(labelText: 'Motivo (opcional)')),
          const SizedBox(height: 16),
          Row(children: [
            Expanded(
              child: FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: c.peligro, foregroundColor: Colors.white),
                onPressed: ocupado ? null : () => alMover(sumar: false),
                icon: const Icon(Icons.remove_circle_outline),
                label: Text('Restar $cantidad'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: c.ok, foregroundColor: Colors.white),
                onPressed: ocupado ? null : () => alMover(sumar: true),
                icon: const Icon(Icons.add_circle_outline),
                label: Text('Sumar $cantidad'),
              ),
            ),
          ]),
        ]),
      ),
    );
  }

  static String _umbrales(Producto p) {
    final partes = [
      if (p.stockMinimo > 0) 'mínimo ${p.stockMinimo}',
      if (p.stockMaximo > 0) 'máximo ${p.stockMaximo}',
    ];
    return partes.isEmpty ? 'sin umbrales de alerta' : partes.join(' · ');
  }
}

/// Lo que cobra hoy la Caja y, si hay una oferta, el chip OFERTA con el
/// precio de lista tachado.
class PrecioEfectivo extends StatelessWidget {
  const PrecioEfectivo({super.key, required this.producto});
  final Producto producto;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final distinto = producto.precioEfectivo != producto.precioVenta;
    return Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      Text('Precio ${moneda(producto.precioEfectivo)}', style: t.textTheme.bodyMedium),
      if (distinto)
        Text(moneda(producto.precioVenta),
            style: t.textTheme.bodySmall?.copyWith(
                decoration: TextDecoration.lineThrough, color: t.colorScheme.onSurfaceVariant)),
      if (producto.enOferta) const ChipOferta(),
    ]);
  }
}

class ChipOferta extends StatelessWidget {
  const ChipOferta({super.key, this.texto = 'OFERTA'});
  final String texto;

  @override
  Widget build(BuildContext context) {
    final c = ColoresEstado.de(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: c.aviso.withValues(alpha: 0.18), borderRadius: BorderRadius.circular(10)),
      child: Text(texto, style: TextStyle(color: c.aviso, fontSize: 11, fontWeight: FontWeight.w800)),
    );
  }
}

class FilaMovimiento extends StatelessWidget {
  const FilaMovimiento({super.key, required this.m});
  final Movimiento m;

  @override
  Widget build(BuildContext context) {
    final c = ColoresEstado.de(context);
    final t = Theme.of(context);
    final color = m.esEntrada ? c.ok : c.peligro;
    return ListTile(
      dense: true,
      leading: Icon(m.esEntrada ? Icons.arrow_downward_rounded : Icons.arrow_upward_rounded, color: color),
      title: Text(m.nombre, maxLines: 1, overflow: TextOverflow.ellipsis),
      // el usuario dice de dónde salió: "dueño (celular)" es lo hecho desde la app
      subtitle: Text.rich(
        TextSpan(children: [
          TextSpan(text: '${m.tipoLegible} · ${fechaHora(m.fechaHora)} · '),
          if (m.desdeElCelular)
            const WidgetSpan(
                alignment: PlaceholderAlignment.middle, child: Icon(Icons.phone_android, size: 13)),
          TextSpan(text: m.usuario, style: m.desdeElCelular ? const TextStyle(fontWeight: FontWeight.w700) : null),
          if (m.motivo != null && m.motivo!.isNotEmpty) TextSpan(text: '\n${m.motivo}'),
        ]),
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
      ),
      trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
        Text('${m.esEntrada ? '+' : '−'}${m.cantidad}', style: TextStyle(color: color, fontWeight: FontWeight.w700)),
        Text('queda ${m.stockResultante}', style: t.textTheme.bodySmall),
      ]),
    );
  }
}

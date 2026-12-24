import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../costos.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/campos_costos.dart';
import '../widgets/comunes.dart';

/// Costos nuevos de un producto, como los dejó Leo en [HojaCostos].
typedef CostosElegidos = ({double costoSinIva, double iva, double ganancia, double precioVenta});

/// Hoja para editar costo sin IVA, IVA, ganancia y precio de un producto.
class HojaCostos extends StatefulWidget {
  const HojaCostos({super.key, required this.producto});
  final Producto producto;

  @override
  State<HojaCostos> createState() => _HojaCostosState();
}

class _HojaCostosState extends State<HojaCostos> {
  late final _control = ControlCostos(
    costoSinIva: widget.producto.costoSinIva,
    iva: widget.producto.iva,
    ganancia: widget.producto.ganancia,
    precioVenta: widget.producto.precioVenta,
  );

  @override
  void dispose() {
    _control.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final p = widget.producto;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, MediaQuery.of(context).viewInsets.bottom + 24),
      child: SingleChildScrollView(
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(p.nombre, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
          Text('${p.codigo} · precio actual ${moneda(p.precioVenta)}',
              style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          const SizedBox(height: 16),
          CamposCostos(control: _control),
          const SizedBox(height: 16),
          ListenableBuilder(
            listenable: _control,
            builder: (context, _) {
              final error = _control.error;
              return FilledButton(
                onPressed: error != null
                    ? null
                    : () => Navigator.pop<CostosElegidos>(context, (
                          costoSinIva: _control.costoSinIva!,
                          iva: _control.iva,
                          ganancia: _control.ganancia!,
                          precioVenta: _control.precioVenta!,
                        )),
                child: Text(error ?? 'Guardar costos y precio'),
              );
            },
          ),
        ]),
      ),
    );
  }
}

/// Resumen de costos de los productos de un filtro.
class ResumenCostos extends StatelessWidget {
  const ResumenCostos({super.key, required this.productos});
  final List<Producto> productos;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final conCosto = productos.where((p) => p.tieneCosto).toList();
    final sinCosto = productos.length - conCosto.length;
    final margenes = [for (final p in conCosto) ?margenSobre(p.precioVenta, p.costoConIva)];
    final margenPromedio = margenes.isEmpty ? null : margenes.reduce((a, b) => a + b) / margenes.length;
    final stockACosto = conCosto.fold<double>(0, (s, p) => s + (p.stock > 0 ? p.stock * p.costoConIva : 0));
    final stockAPrecio = productos.fold<double>(0, (s, p) => s + (p.stock > 0 ? p.stock * p.precioVenta : 0));
    Widget dato(String titulo, String valor, {Color? color}) => Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(titulo, style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
            Text(valor, style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700, color: color)),
          ]),
        );
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(children: [
          Row(children: [
            dato('Con costo cargado', '${conCosto.length} de ${productos.length}',
                color: sinCosto > 0 ? c.aviso : null),
            dato('Margen promedio', margenPromedio == null ? '—' : porcentaje((margenPromedio * 10).roundToDouble() / 10)),
          ]),
          const SizedBox(height: 10),
          Row(children: [
            dato('Stock a costo', moneda(stockACosto.roundToDouble())),
            dato('Stock a precio de venta', moneda(stockAPrecio.roundToDouble())),
          ]),
        ]),
      ),
    );
  }
}

/// Fila de la vista de costos: costo sin IVA, IVA, costo con IVA, ganancia,
/// precio, y el sugerido si el precio no coincide.
class FilaCostos extends StatelessWidget {
  const FilaCostos({super.key, required this.producto, required this.seleccionado, required this.alSeleccionar,
      required this.alTocar});
  final Producto producto;
  final bool seleccionado;
  final ValueChanged<bool> alSeleccionar;
  final VoidCallback alTocar;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final p = producto;
    final sugerido = p.precioSugeridoCon();
    final apagado = t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant);
    return ListTile(
      selected: seleccionado,
      leading: Checkbox(value: seleccionado, onChanged: (v) => alSeleccionar(v == true)),
      title: Text(p.nombre, maxLines: 1, overflow: TextOverflow.ellipsis, style: estiloSeleccion(seleccionado)),
      subtitle: p.tieneCosto
          ? Text(
              's/IVA ${moneda(p.costoSinIva)} · IVA ${porcentaje(p.iva)} · c/IVA ${moneda(p.costoConIva)}',
              maxLines: 2,
            )
          : Text('Sin costo cargado · tocá para cargarlo', style: TextStyle(color: c.aviso)),
      trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
        Text(moneda(p.precioVenta), style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
        Text('ganancia ${porcentaje(p.ganancia)}', style: apagado),
        if (sugerido != null && sugerido != p.precioVenta)
          Text('sugerido ${moneda(sugerido)}', style: t.textTheme.bodySmall?.copyWith(color: c.aviso)),
      ]),
      onTap: alTocar,
    );
  }
}

/// Cambiar costos de todos los productos de un filtro (o los elegidos):
/// costo sin IVA ±%, IVA y/o ganancia, recalculando o no el precio de
/// venta. Vista previa obligatoria (la hace la PC) antes de aplicar.
class PantallaCostosMasivo extends StatefulWidget {
  const PantallaCostosMasivo({super.key, required this.codigos});
  final List<String> codigos;

  @override
  State<PantallaCostosMasivo> createState() => _PantallaCostosMasivoState();
}

class _PantallaCostosMasivoState extends State<PantallaCostosMasivo> {
  final _costo = TextEditingController();
  final _ganancia = TextEditingController();
  bool _cambiarCosto = false;
  bool _cambiarIva = false;
  bool _cambiarGanancia = false;
  double _iva = ivaPorDefecto;
  bool _recalcular = true;
  bool _redondear = true;
  bool _ocupado = false;
  List<CambioCostos>? _vista;

  ClienteApi get _api => context.read<SesionEstado>().api;

  @override
  void dispose() {
    _costo.dispose();
    _ganancia.dispose();
    super.dispose();
  }

  void _cambio() => setState(() => _vista = null); // cualquier cambio invalida la vista previa

  double? get _costoPct => _cambiarCosto ? parsearNumero(_costo.text) : null;
  double? get _gananciaNueva => _cambiarGanancia ? parsearNumero(_ganancia.text) : null;
  double? get _ivaNuevo => _cambiarIva ? _iva : null;

  String? get _error {
    if (!_cambiarCosto && !_cambiarIva && !_cambiarGanancia) return 'Elegí qué cambiar';
    if (_cambiarCosto) {
      final v = _costoPct;
      if (v == null || v == 0) return 'Escribí el % de ajuste del costo';
      if (v < -100 || v > 1000) return 'El ajuste del costo va de -100 % a 1000 %';
    }
    if (_cambiarGanancia) {
      final v = _gananciaNueva;
      if (v == null || v < 0 || v > gananciaMaxima) return 'La ganancia va de 0 a ${numero(gananciaMaxima)} %';
    }
    return null;
  }

  Future<void> _previsualizar() async {
    setState(() => _ocupado = true);
    try {
      final v = await _api.previsualizarCostos(widget.codigos,
          costoPorcentaje: _costoPct, iva: _ivaNuevo, ganancia: _gananciaNueva,
          recalcularPrecio: _recalcular, redondear: _redondear);
      if (mounted) setState(() => _vista = v);
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  String get _descripcion => [
        if (_cambiarCosto) 'costo ${(_costoPct ?? 0) > 0 ? '+' : ''}${porcentaje(_costoPct ?? 0)}',
        if (_cambiarIva) 'IVA ${porcentaje(_iva)}',
        if (_cambiarGanancia) 'ganancia ${porcentaje(_gananciaNueva ?? 0)}',
      ].join(', ');

  Future<void> _aplicar() async {
    final ok = await confirmar(context,
        titulo: '¿Aplicar $_descripcion?',
        mensaje: 'Se van a cambiar los costos de ${widget.codigos.length} productos'
            '${_recalcular ? ' y sus precios de venta (la caja cobra el precio nuevo desde la próxima venta)' : ''}.',
        si: 'Aplicar');
    if (!ok || !mounted) return;
    setState(() => _ocupado = true);
    try {
      final r = await _api.aplicarCostos(widget.codigos,
          costoPorcentaje: _costoPct, iva: _ivaNuevo, ganancia: _gananciaNueva,
          recalcularPrecio: _recalcular, redondear: _redondear);
      if (mounted) Navigator.pop(context, r.where((c) => c.ok).length);
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.incierto) {
        // no se sabe si se aplicó: se vuelve a la lista, que se recarga
        // (repetir un +10 % de costo a ciegas lo subiría dos veces)
        Navigator.pop(context, e);
        return;
      }
      mostrarMensaje(context, e.mensaje, error: true);
      setState(() => _ocupado = false);
    }
  }

  Widget _interruptor(String titulo, String detalle, bool valor, ValueChanged<bool> alCambiar) => SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: Text(titulo, style: estiloSeleccion(valor)),
        subtitle: Text(detalle),
        value: valor,
        onChanged: (v) {
          alCambiar(v);
          _cambio();
        },
      );

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final error = _error;
    final vista = _vista;
    return Scaffold(
      appBar: AppBar(title: Text('Costos de ${widget.codigos.length} productos')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        _interruptor('Ajustar el costo sin IVA', 'Ej.: el proveedor aumentó un 10 %', _cambiarCosto,
            (v) => _cambiarCosto = v),
        if (_cambiarCosto) ...[
          TextField(
            key: const Key('campo_costo_porcentaje'),
            controller: _costo,
            keyboardType: const TextInputType.numberWithOptions(signed: true, decimal: true),
            decoration: const InputDecoration(labelText: 'Ajuste del costo (negativo = baja)', suffixText: '%'),
            onChanged: (_) => _cambio(),
          ),
          const SizedBox(height: 4),
          Wrap(spacing: 8, children: [
            for (final a in const [-10.0, -5.0, 5.0, 10.0, 15.0, 20.0])
              ChipOpcion(
                texto: '${a > 0 ? '+' : ''}${porcentaje(a)}',
                seleccionado: _costoPct == a,
                alElegir: () {
                  _costo.text = textoNumero(a);
                  _cambio();
                },
              ),
          ]),
          const SizedBox(height: 8),
        ],
        _interruptor('Cambiar el IVA', 'Se conserva el costo sin IVA', _cambiarIva, (v) => _cambiarIva = v),
        if (_cambiarIva)
          Wrap(spacing: 8, children: [
            for (final a in alicuotasIva)
              ChipOpcion(
                texto: porcentaje(a),
                seleccionado: _iva == a,
                alElegir: () {
                  _iva = a;
                  _cambio();
                },
              ),
          ]),
        _interruptor('Cambiar la ganancia', 'La misma para todos', _cambiarGanancia, (v) => _cambiarGanancia = v),
        if (_cambiarGanancia) ...[
          TextField(
            key: const Key('campo_ganancia_masiva'),
            controller: _ganancia,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(labelText: 'Ganancia', suffixText: '%'),
            onChanged: (_) => _cambio(),
          ),
          const SizedBox(height: 4),
          Wrap(spacing: 8, children: [
            for (final g in atajosGanancia)
              ChipOpcion(
                texto: porcentaje(g),
                seleccionado: _gananciaNueva == g,
                alElegir: () {
                  _ganancia.text = textoNumero(g);
                  _cambio();
                },
              ),
          ]),
        ],
        const Divider(height: 32),
        _interruptor('Recalcular el precio de venta', 'Costo + IVA + ganancia. Sin costo cargado, el precio no cambia.',
            _recalcular, (v) => _recalcular = v),
        if (_recalcular)
          _interruptor('Redondear a la centena superior', r'Ej.: $ 2.575 pasa a $ 2.600 (como en la PC)', _redondear,
              (v) => _redondear = v),
        const SizedBox(height: 8),
        if (vista == null)
          FilledButton.tonalIcon(
            onPressed: _ocupado || error != null ? null : _previsualizar,
            icon: const Icon(Icons.visibility_outlined),
            label: Text(error ?? 'Ver cómo quedan'),
          )
        else ...[
          const Seccion('Vista previa'),
          Card(
            child: Column(children: [
              for (final cp in vista.take(200)) _FilaVista(cambio: cp),
              if (vista.length > 200)
                Padding(padding: const EdgeInsets.all(12), child: Text('… y ${vista.length - 200} más')),
            ]),
          ),
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: _ocupado ? null : _aplicar,
            icon: const Icon(Icons.check),
            label: Text('Aplicar a ${vista.where((v) => v.ok).length} productos'),
          ),
          if (_ocupado) Padding(padding: const EdgeInsets.only(top: 8), child: LinearProgressIndicator(color: t.colorScheme.primary)),
        ],
      ]),
    );
  }
}

class _FilaVista extends StatelessWidget {
  const _FilaVista({required this.cambio});
  final CambioCostos cambio;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final cp = cambio;
    if (!cp.ok) {
      return ListTile(
        dense: true,
        title: Text(cp.nombre ?? cp.codigo),
        subtitle: Text(cp.error ?? 'error', style: TextStyle(color: c.peligro)),
      );
    }
    final cambios = [
      if (cp.costoSinIvaNuevo != cp.costoSinIvaAnterior)
        'costo ${moneda(cp.costoSinIvaAnterior)} → ${moneda(cp.costoSinIvaNuevo)}',
      if (cp.ivaNuevo != cp.ivaAnterior) 'IVA ${porcentaje(cp.ivaAnterior)} → ${porcentaje(cp.ivaNuevo)}',
      if (cp.gananciaNueva != cp.gananciaAnterior)
        'ganancia ${porcentaje(cp.gananciaAnterior)} → ${porcentaje(cp.gananciaNueva)}',
    ];
    return ListTile(
      dense: true,
      title: Text(cp.nombre ?? cp.codigo, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(
        [if (cambios.isEmpty) 'sin cambios de costo' else cambios.join(' · '), ?cp.aviso].join('\n'),
        style: cp.aviso == null ? null : TextStyle(color: c.aviso),
      ),
      trailing: cp.precioNuevo == cp.precioAnterior
          ? Text(moneda(cp.precioNuevo))
          : Text.rich(TextSpan(children: [
              TextSpan(text: moneda(cp.precioAnterior),
                  style: TextStyle(decoration: TextDecoration.lineThrough, color: t.colorScheme.onSurfaceVariant)),
              const TextSpan(text: '  '),
              TextSpan(text: moneda(cp.precioNuevo),
                  style: TextStyle(fontWeight: FontWeight.w700,
                      color: cp.precioNuevo >= cp.precioAnterior ? c.ok : c.peligro)),
            ])),
    );
  }
}

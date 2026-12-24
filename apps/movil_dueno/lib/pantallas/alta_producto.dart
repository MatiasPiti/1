import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../formato.dart';
import '../widgets/campos_costos.dart';
import '../widgets/comunes.dart';

/// Abre el alta de producto (con el código, nombre o costo ya cargados si
/// se conocen) y devuelve el producto creado, o null si Leo volvió atrás.
Future<Producto?> abrirAltaProducto(BuildContext context, {String codigo = '', String nombre = '', double costoSinIva = 0}) =>
    Navigator.of(context).push<Producto>(MaterialPageRoute(
        builder: (_) => PantallaAltaProducto(codigo: codigo, nombre: nombre, costoSinIva: costoSinIva)));

/// Alta de un producto nuevo: código (escaneable), nombre, costo sin IVA,
/// IVA, ganancia y precio de venta (el sugerido o uno a mano), más los
/// datos opcionales y el stock con el que arranca.
class PantallaAltaProducto extends StatefulWidget {
  const PantallaAltaProducto({super.key, this.codigo = '', this.nombre = '', this.costoSinIva = 0});
  final String codigo;
  final String nombre;
  final double costoSinIva;

  @override
  State<PantallaAltaProducto> createState() => _PantallaAltaProductoState();
}

class _PantallaAltaProductoState extends State<PantallaAltaProducto> {
  late final _codigo = TextEditingController(text: widget.codigo);
  late final _nombre = TextEditingController(text: widget.nombre);
  final _marca = TextEditingController();
  final _proveedor = TextEditingController();
  final _categoria = TextEditingController();
  final _stock = TextEditingController(text: '0');
  late final _costos = ControlCostos(costoSinIva: widget.costoSinIva);
  bool _ocupado = false;

  /// Un alta anterior se cortó sin respuesta: puede que la PC lo haya creado.
  bool _huboIncierto = false;

  ClienteApi get _api => context.read<SesionEstado>().api;

  @override
  void dispose() {
    for (final c in [_codigo, _nombre, _marca, _proveedor, _categoria, _stock]) {
      c.dispose();
    }
    _costos.dispose();
    super.dispose();
  }

  int? get _stockInicial {
    final t = _stock.text.trim();
    if (t.isEmpty) return 0;
    final n = int.tryParse(t);
    return n != null && n >= 0 && n <= 1000000 ? n : null;
  }

  String? get _error {
    if (_codigo.text.trim().isEmpty) return 'Falta el código (escribilo o escanealo)';
    if (_nombre.text.trim().isEmpty) return 'Falta el nombre';
    if (_stockInicial == null) return 'El stock inicial tiene que ser un número entero';
    return _costos.error;
  }

  Future<void> _guardar() async {
    final codigo = _codigo.text.trim();
    setState(() => _ocupado = true);
    try {
      final p = await _api.altaProducto(
        codigo: codigo,
        nombre: _nombre.text,
        marca: _marca.text,
        proveedor: _proveedor.text,
        categoria: _categoria.text,
        costoSinIva: _costos.costoSinIva ?? 0,
        iva: _costos.iva,
        ganancia: _costos.ganancia ?? 0,
        precioVenta: _costos.precioVenta,
        redondear: _costos.redondear,
        stockInicial: _stockInicial ?? 0,
      );
      if (mounted) Navigator.pop(context, p);
      return;
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.status == 409 && _huboIncierto) {
        // el alta que se cortó sí había llegado: es este mismo producto
        try {
          final p = await _api.producto(codigo);
          if (mounted) Navigator.pop(context, p);
          return;
        } on ApiError {
          // sin conexión todavía: se muestra el 409
        }
      }
      if (!mounted) return;
      if (e.incierto) {
        _huboIncierto = true;
        mostrarMensaje(context,
            'Se cortó la comunicación y no se sabe si se dio de alta. Tocá "Dar de alta" de nuevo: '
            'si ya se creó, no se duplica.',
            error: true);
      } else {
        mostrarMensaje(context, e.mensaje, error: true);
      }
    }
    if (mounted) setState(() => _ocupado = false);
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return ListenableBuilder(
      listenable: Listenable.merge([_costos, _codigo, _nombre, _stock]),
      builder: (context, _) {
        final error = _error;
        return Scaffold(
          appBar: AppBar(title: const Text('Nuevo producto')),
          body: ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 24), children: [
            CampoCodigo(
              controller: _codigo,
              etiqueta: 'Código de barras',
              autofocus: widget.codigo.isEmpty,
              alEnviar: (_) {},
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('campo_nombre'),
              controller: _nombre,
              textCapitalization: TextCapitalization.sentences,
              decoration: const InputDecoration(labelText: 'Nombre'),
            ),
            const Seccion('Costo y precio'),
            CamposCostos(control: _costos),
            const Seccion('Más datos (opcional)'),
            TextField(controller: _marca, decoration: const InputDecoration(labelText: 'Marca')),
            const SizedBox(height: 12),
            TextField(controller: _proveedor, decoration: const InputDecoration(labelText: 'Proveedor')),
            const SizedBox(height: 12),
            TextField(controller: _categoria, decoration: const InputDecoration(labelText: 'Categoría / rubro')),
            const SizedBox(height: 12),
            TextField(
              key: const Key('campo_stock_inicial'),
              controller: _stock,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Stock inicial', suffixText: 'u.'),
            ),
          ]),
          bottomNavigationBar: SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (error != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Text(error, textAlign: TextAlign.center,
                        style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
                  ),
                FilledButton.icon(
                  onPressed: error != null || _ocupado ? null : _guardar,
                  icon: const Icon(Icons.add_box_outlined),
                  label: Text(_costos.precioVenta != null && error == null
                      ? 'Dar de alta a ${moneda(_costos.precioVenta!)}'
                      : 'Dar de alta'),
                ),
              ]),
            ),
          ),
        );
      },
    );
  }
}

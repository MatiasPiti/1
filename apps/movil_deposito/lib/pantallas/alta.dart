import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:otter_comun/escaner.dart';
import 'package:otter_comun/formato.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';
import 'vencimientos.dart';

const _nombreApp = 'Otter Depósito';

/// Un producto que no está en el sistema: queda dado de alta para TODO el
/// negocio (la Caja lo puede cobrar al instante) y lo que hay va a este
/// depósito. Igual que el alta de la app de Leo, con dos diferencias a
/// propósito: el precio es obligatorio y mayor a 0 (el empleado no cambia
/// precios después), y la cantidad va al depósito, no al local.
class PantallaAlta extends StatefulWidget {
  const PantallaAlta({super.key, required this.depositoId, required this.nombreDeposito, this.codigo});
  final int depositoId;
  final String nombreDeposito;

  /// El código que se acaba de escanear (si vino del escáner).
  final String? codigo;

  @override
  State<PantallaAlta> createState() => _PantallaAltaState();
}

class _PantallaAltaState extends State<PantallaAlta> {
  late final _codigo = TextEditingController(text: widget.codigo ?? '');
  final _nombre = TextEditingController();
  final _precio = TextEditingController();
  final _cantidad = TextEditingController(text: '0');
  final _rubro = TextEditingController();
  final _marca = TextEditingController();
  final _proveedor = TextEditingController();
  final _vence = TextEditingController();
  bool _intentado = false;
  bool _ocupado = false;

  /// El mismo número de operación para TODOS los intentos de esta alta: si
  /// se corta y se aprieta de nuevo, la PC no la duplica.
  final _operacion = nuevaOperacion();

  /// Lo mismo para la fecha de vencimiento (si se cargó).
  final _operacionVence = nuevaOperacion();

  ClienteDeposito get _api => context.read<SesionEstado>().api;

  @override
  void dispose() {
    for (final c in [_codigo, _nombre, _precio, _cantidad, _rubro, _marca, _proveedor, _vence]) {
      c.dispose();
    }
    super.dispose();
  }

  String? get _problemaCodigo {
    final c = _codigo.text.trim();
    if (c.isEmpty) return 'Escaneá o escribí el código';
    if (c.contains(' ')) return 'El código no puede tener espacios';
    if (c == '1') return 'El 1 lo usa la Caja para los artículos sin código: elegí otro';
    return null;
  }

  String? get _problemaNombre => _nombre.text.trim().isEmpty ? 'Falta el nombre' : null;

  String? get _problemaPrecio {
    final p = parsearNumero(_precio.text);
    if (p == null) return 'Falta el precio de venta';
    if (p <= 0) return 'Tiene que ser mayor a 0';
    return null;
  }

  String? get _problemaCantidad =>
      int.tryParse(_cantidad.text.trim()) == null ? 'Escribí cuántos hay (0 si ninguno)' : null;

  /// La fecha de vencimiento es opcional: vacía no es un problema.
  String? get _problemaVence {
    if (_vence.text.trim().isEmpty) return null;
    try {
      leerFecha(_vence.text);
      return null;
    } on FechaInvalida catch (e) {
      return e.mensaje;
    }
  }

  String? get _ayudaVence {
    if (_vence.text.trim().isEmpty) return 'Si la cargás, la app te avisa antes de que venza';
    try {
      final f = leerFecha(_vence.text);
      final hoy = DateTime.now();
      return '${fechaCorta(f)} · ${textoFaltan(f.difference(DateTime.utc(hoy.year, hoy.month, hoy.day)).inDays)}';
    } on FechaInvalida {
      return null;
    }
  }

  Future<void> _escanear() async {
    final c = await escanearCodigo(context, nombreApp: _nombreApp);
    if (c != null && mounted) setState(() => _codigo.text = c);
  }

  Future<void> _guardar() async {
    setState(() => _intentado = true);
    if (_problemaCodigo != null ||
        _problemaNombre != null ||
        _problemaPrecio != null ||
        _problemaCantidad != null ||
        _problemaVence != null) {
      return;
    }
    final precio = parsearNumero(_precio.text)!;
    final cantidad = int.parse(_cantidad.text.trim());
    final si = await confirmar(
      context,
      titulo: 'Dar de alta',
      mensaje:
          '«${_nombre.text.trim()}» a ${moneda(precio)}.\n\nVa a estar en el sistema de todo el negocio (la Caja '
          'lo cobra a ese precio), con ${numero(cantidad)} en ${widget.nombreDeposito}.',
      si: 'Dar de alta',
    );
    if (!si || !mounted) return;
    setState(() => _ocupado = true);
    StockProducto? existente;
    final r = await conReintento(
      context,
      operacion: _operacion,
      (op) => _api.alta(
        widget.depositoId,
        codigo: _codigo.text.trim(),
        nombre: _nombre.text.trim(),
        precioVenta: precio,
        cantidad: cantidad,
        categoria: _rubro.text.trim(),
        marca: _marca.text.trim(),
        proveedor: _proveedor.text.trim(),
        operacion: op,
      ),
      manejar: (e) {
        if (e.codigo != 'producto_existe') return false;
        existente = e.productoExistente;
        return true;
      },
    );
    if (!mounted) return;
    setState(() => _ocupado = false);
    if (r != null) {
      mostrarMensaje(context, '«${r.nombre}» dado de alta, con ${numero(r.cantidad)} en ${widget.nombreDeposito}');
      await _anotarVence(r, cantidad);
      if (mounted) Navigator.of(context).pop(r);
      return;
    }
    final ya = existente;
    if (ya != null) await _yaExiste(ya, cantidad);
  }

  /// Si se cargó la fecha, se anota recién con el producto ya dado de alta. Si
  /// eso falla, el alta queda hecha igual (la fecha se puede anotar después
  /// desde el producto).
  Future<void> _anotarVence(Resultado r, int cantidad) async {
    if (_vence.text.trim().isEmpty) return;
    final fecha = leerFecha(_vence.text);
    final avisos = context.read<AvisosVencimiento>();
    final v = await conReintento(
      context,
      operacion: _operacionVence,
      (op) => _api.anotarVencimiento(
        r.codigo,
        fecha,
        cantidad: cantidad > 0 ? cantidad : null,
        depositoId: widget.depositoId,
        operacion: op,
      ),
      manejar: (e) {
        if (!e.pcVieja) return false;
        mostrarMensaje(context, 'Quedó dado de alta, pero $mensajePcSinVencimientos', error: true);
        return true;
      },
    );
    if (v == null || !mounted) return;
    avisos.yaVisto(v);
    avisos.revisar();
    mostrarMensaje(context, '«${r.nombre}» dado de alta · vence el ${fechaDe(v)}');
  }

  /// El código ya está en el sistema: en vez de darlo de alta, se le suma al depósito.
  Future<void> _yaExiste(StockProducto ya, int cantidad) async {
    final sumar = await confirmar(
      context,
      titulo: 'Ese código ya existe',
      mensaje:
          'Es «${ya.nombre}» (${moneda(ya.precioVenta)}). ¿Le sumás ${numero(cantidad)} en ${widget.nombreDeposito}?',
      si: 'Sumar',
    );
    if (!sumar || cantidad <= 0 || !mounted) return;
    final r = await conReintento(
      context,
      (op) => _api.mover(widget.depositoId, ya.codigo, accion: 'sumar', cantidad: cantidad, operacion: op),
    );
    if (r == null || !mounted) return;
    mostrarMensaje(context, '${r.nombre}: ahora hay ${numero(r.cantidad)} en ${widget.nombreDeposito}');
    Navigator.of(context).pop(r);
  }

  @override
  Widget build(BuildContext context) {
    final e = _intentado;
    return Scaffold(
      appBar: AppBar(title: const Text('Producto nuevo')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextField(
              key: const Key('alta_codigo'),
              controller: _codigo,
              decoration: InputDecoration(
                labelText: 'Código de barras',
                errorText: e ? _problemaCodigo : null,
                suffixIcon: IconButton(
                  tooltip: 'Escanear',
                  icon: const Icon(Icons.qr_code_scanner),
                  onPressed: _escanear,
                ),
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('alta_nombre'),
              controller: _nombre,
              textCapitalization: TextCapitalization.characters,
              maxLength: 120,
              decoration: InputDecoration(
                labelText: 'Nombre (como lo dice el envase)',
                errorText: e ? _problemaNombre : null,
              ),
              onChanged: (_) => setState(() {}),
            ),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('alta_precio'),
                    controller: _precio,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true),
                    decoration: InputDecoration(
                      labelText: 'Precio de venta',
                      prefixText: r'$ ',
                      errorText: e ? _problemaPrecio : null,
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextField(
                    key: const Key('alta_cantidad'),
                    controller: _cantidad,
                    keyboardType: TextInputType.number,
                    inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                    decoration: InputDecoration(labelText: 'Cuántos hay acá', errorText: e ? _problemaCantidad : null),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('alta_vence'),
              controller: _vence,
              keyboardType: TextInputType.datetime,
              decoration: InputDecoration(
                labelText: 'Vence el (opcional)',
                hintText: '20/12/2026',
                helperText: _ayudaVence,
                errorText: e ? _problemaVence : null,
                errorMaxLines: 3,
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 16),
            _CampoSugerido(control: _rubro, etiqueta: 'Rubro (opcional)', campo: 'categoria'),
            const SizedBox(height: 12),
            _CampoSugerido(control: _marca, etiqueta: 'Marca (opcional)', campo: 'marca'),
            const SizedBox(height: 12),
            _CampoSugerido(control: _proveedor, etiqueta: 'Proveedor (opcional)', campo: 'proveedor'),
            const SizedBox(height: 24),
            FilledButton.icon(
              key: const Key('alta_guardar'),
              onPressed: _ocupado ? null : _guardar,
              icon: const Icon(Icons.check),
              label: const Text('Dar de alta'),
            ),
            const SizedBox(height: 8),
            Text(
              'El precio lo podés poner vos solo al darlo de alta: después lo cambia Leo.',
              textAlign: TextAlign.center,
              style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant),
            ),
          ],
        ),
      ),
    );
  }
}

/// Un campo con las marcas, rubros o proveedores que ya se usan (así no
/// quedan "Coca Cola" y "CocaCola" como dos marcas distintas en los filtros).
class _CampoSugerido extends StatefulWidget {
  const _CampoSugerido({required this.control, required this.etiqueta, required this.campo});
  final TextEditingController control;
  final String etiqueta;
  final String campo;

  @override
  State<_CampoSugerido> createState() => _CampoSugeridoState();
}

class _CampoSugeridoState extends State<_CampoSugerido> {
  final _foco = FocusNode();

  @override
  void dispose() {
    _foco.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final api = context.read<SesionEstado>().api;
    return RawAutocomplete<String>(
      textEditingController: widget.control,
      focusNode: _foco,
      optionsBuilder: (valor) async {
        if (valor.text.trim().length < 2) return const [];
        try {
          return await api.valoresCatalogo(widget.campo, q: valor.text.trim());
        } on ApiError {
          return const [];
        }
      },
      fieldViewBuilder: (context, controller, foco, _) => TextField(
        controller: controller,
        focusNode: foco,
        textCapitalization: TextCapitalization.characters,
        maxLength: 80,
        decoration: InputDecoration(labelText: widget.etiqueta, counterText: ''),
      ),
      optionsViewBuilder: (context, elegir, opciones) => Align(
        alignment: Alignment.topLeft,
        child: Material(
          elevation: 4,
          borderRadius: BorderRadius.circular(12),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 240, maxWidth: 360),
            child: ListView(
              padding: EdgeInsets.zero,
              shrinkWrap: true,
              children: [for (final o in opciones) ListTile(title: Text(o), onTap: () => elegir(o))],
            ),
          ),
        ),
      ),
    );
  }
}

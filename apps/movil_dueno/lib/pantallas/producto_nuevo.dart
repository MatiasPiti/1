import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../cadena_precios.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/campo_sugerido.dart';
import '../widgets/comunes.dart';

/// Lo que está mal en el código de un producto nuevo (null = está bien). Las
/// mismas reglas que la PC: sin espacios, hasta 64 caracteres, y nunca el "1".
String? problemaCodigo(String texto) {
  final t = texto.trim();
  if (t.isEmpty) return 'Escaneá o escribí el código.';
  if (RegExp(r'\s').hasMatch(t)) return 'El código no puede tener espacios.';
  if (t.length > 64) return 'El código puede tener hasta 64 caracteres.';
  if (t == codigoSinBarra) {
    return 'El código 1 lo usa la Caja para los artículos sin código de barras: elegí otro.';
  }
  return null;
}

String? problemaNombre(String texto) {
  final t = texto.trim();
  if (t.isEmpty) return 'Poné el nombre como lo querés ver en la Caja.';
  if (t.length > 120) return 'El nombre puede tener hasta 120 letras.';
  return null;
}

/// "2.500" = dos mil quinientos y "2.500,50" con centavos, como en Precios.
({double? valor, String? problema}) leerPrecio(String texto) {
  if (texto.trim().isEmpty) return (valor: null, problema: 'Poné el precio de venta.');
  final v = parsearNumero(texto);
  if (v == null) return (valor: null, problema: 'Escribí el precio con números (ej.: 2.500 o 2.500,50).');
  if (v < 0) return (valor: null, problema: 'El precio no puede ser negativo.');
  if (v > 1e9) return (valor: null, problema: 'Ese precio es demasiado grande.');
  return (valor: (v * 100).round() / 100, problema: null);
}

/// Vacío = 0 (como el Panel).
({int? valor, String? problema}) leerStock(String texto) {
  final t = texto.trim();
  if (t.isEmpty) return (valor: 0, problema: null);
  final v = int.tryParse(t);
  if (v == null || v < 0) return (valor: null, problema: 'El stock va en unidades enteras.');
  if (v > 100000) return (valor: null, problema: 'Hasta 100.000 unidades.');
  return (valor: v, problema: null);
}

/// Lo que Leo buscó y no estaba: si parece un código (sin espacios y con
/// algún número) va al código; si no, al nombre.
({String codigo, String nombre}) datosDeBusqueda(String texto) {
  final t = texto.trim();
  if (t == codigoSinBarra) return (codigo: '', nombre: '');
  final esCodigo = problemaCodigo(t) == null && RegExp(r'\d').hasMatch(t);
  return esCodigo ? (codigo: t, nombre: '') : (codigo: '', nombre: t);
}

/// Lo que devuelve la pantalla de alta: el producto nuevo o, si Leo tocó
/// "Ver producto", el que ya tenía ese código.
class AltaProducto {
  const AltaProducto(this.producto, {required this.nuevo});
  final Producto producto;
  final bool nuevo;
}

Future<AltaProducto?> abrirAltaProducto(BuildContext context, {String codigo = '', String nombre = ''}) =>
    Navigator.of(context).push<AltaProducto>(
        MaterialPageRoute(builder: (_) => PantallaProductoNuevo(codigo: codigo, nombre: nombre)));

/// El IVA general: el que se usa si no se escribe otro (o se escribe mal).
const ivaPorDefecto = 21.0;

/// Alta de un producto que no estaba en el sistema: los mismos campos que el
/// alta del Panel de la PC. Queda en la Caja apenas se guarda. Con el nombre y
/// el precio alcanza; el costo y la ganancia se abren aparte, y ahí los cuatro
/// números se encadenan como en la hoja de precios.
class PantallaProductoNuevo extends StatefulWidget {
  const PantallaProductoNuevo({super.key, this.codigo = '', this.nombre = ''});
  final String codigo;
  final String nombre;

  @override
  State<PantallaProductoNuevo> createState() => _PantallaProductoNuevoState();
}

class _PantallaProductoNuevoState extends State<PantallaProductoNuevo> {
  late final _codigo = TextEditingController(text: widget.codigo);
  late final _nombre = TextEditingController(text: widget.nombre);
  final _stock = TextEditingController(text: '0');
  final _marca = TextEditingController();
  final _proveedor = TextEditingController();
  final _categoria = TextEditingController();
  final _iva = TextEditingController(text: textoPrecio(ivaPorDefecto));
  final _focoNombre = FocusNode();
  final _focoIva = FocusNode();
  final _focoStock = FocusNode();

  /// El costo, la ganancia y el precio. Sin costos es un campo de precio común;
  /// con ellos, la PC calcula lo que falta con el IVA elegido.
  late final _cadena = CadenaPrecios((cambio, textos) => _api.recalcularPrecios(
      cambio: cambio,
      costoSinIva: textos['costo_sin_iva'],
      precioCosto: textos['precio_costo'],
      margen: textos['margen'],
      precioFinal: textos['precio_final'],
      iva: _ivaUsado))
    ..encadenada = false;
  late final _precio = _cadena.controles['precio_final']!;
  double _ivaUsado = ivaPorDefecto;

  /// Se tocó "Cargar costo y ganancia" y la PC sabe guardarlos.
  bool _conCostos = false;
  bool _abriendoCostos = false;
  String? _avisoCostos;

  /// Los errores de cada campo se muestran recién después del primer intento.
  bool _intentado = false;
  bool _guardando = false;
  bool _cerrando = false;

  /// Lo que contestó la PC y no deja guardar (código repetido, PC vieja…).
  String? _aviso;

  /// El producto que ya tiene ese código, para ofrecer "Ver producto".
  Producto? _existente;

  /// Hubo un corte en un intento anterior: si ahora la PC dice que el código
  /// ya existe con estos mismos datos, es que aquel intento sí llegó.
  bool _incierto = false;

  late final _sesion = context.read<SesionEstado>();
  ClienteApi get _api => _sesion.api;
  late final _sugerencias = SugerenciasCatalogo(() => _sesion.api);

  List<TextEditingController> get _campos => [_codigo, _nombre, _stock, _marca, _proveedor, _categoria, _iva];

  @override
  void initState() {
    super.initState();
    // Cada cambio redibuja: los errores se van apenas se corrigen y el
    // "¿Descartar?" al salir sabe si hay algo escrito (también el código
    // que trajo la cámara).
    for (final c in _campos) {
      c.addListener(_redibujar);
    }
    _cadena.addListener(_redibujar);
    _focoIva.addListener(() {
      if (!_cadena.cerrada && !_focoIva.hasFocus) _aplicarIva();
    });
  }

  void _redibujar() {
    if (mounted) setState(() {});
  }

  @override
  void deactivate() {
    _cadena.cerrada = true;
    super.deactivate();
  }

  @override
  void activate() {
    super.activate();
    _cadena.cerrada = false;
  }

  @override
  void dispose() {
    for (final c in _campos) {
      c.dispose();
    }
    for (final f in [_focoNombre, _focoIva, _focoStock]) {
      f.dispose();
    }
    _cadena.dispose();
    super.dispose();
  }

  bool get _hayCambios =>
      _codigo.text.trim() != widget.codigo.trim() ||
      _nombre.text.trim() != widget.nombre.trim() ||
      _cadena.controles.values.any((c) => c.text.trim().isNotEmpty) ||
      !['', '0'].contains(_stock.text.trim()) ||
      [_marca, _proveedor, _categoria].any((c) => c.text.trim().isNotEmpty);

  /// Una PC anterior al contrato 4 no guarda los costos del alta (los ignora
  /// sin decir nada): antes de mostrar los campos se le pregunta.
  Future<void> _abrirCostos() async {
    setState(() {
      _abriendoCostos = true;
      _avisoCostos = null;
    });
    try {
      final contrato = await _api.contratoDeLaPc();
      if (!mounted) return;
      if (contrato < contratoConCostos) {
        setState(() => _avisoCostos = 'La PC del local tiene una versión anterior que no guarda el costo al dar de '
            'alta: cargalo después, en Precios.');
        return;
      }
      setState(() => _conCostos = true);
      _cadena.encadenada = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _cadena.focos['costo_sin_iva']!.requestFocus();
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _avisoCostos = e.mensaje);
    } finally {
      if (mounted) setState(() => _abriendoCostos = false);
    }
  }

  /// Como el Panel: con otro IVA se vuelve a calcular desde el costo sin IVA
  /// si está, y si no desde el precio de costo. Uno que no puede ser es 21.
  void _aplicarIva() {
    final escrito = parsearNumero(_iva.text);
    final iva = escrito == null || escrito < 0 || escrito > 100 ? ivaPorDefecto : escrito;
    if (_iva.text.trim() != textoPrecio(iva)) _iva.text = textoPrecio(iva);
    if (iva == _ivaUsado) return;
    _ivaUsado = iva;
    for (final campo in const ['costo_sin_iva', 'precio_costo']) {
      if (_cadena.controles[campo]!.text.trim().isEmpty) continue;
      _cadena.recalcularDesde(campo);
      return;
    }
  }

  void _listo(Producto p, {required bool nuevo}) {
    setState(() => _cerrando = true);
    Navigator.pop(context, AltaProducto(p, nuevo: nuevo));
  }

  Future<void> _guardar() async {
    FocusScope.of(context).unfocus();
    setState(() {
      _intentado = true;
      _aviso = null;
      _existente = null;
    });
    // Con costos, primero se termina de calcular: el precio puede salir del
    // costo y la ganancia que se acaban de escribir.
    if (_conCostos && !await _terminarCuenta()) return;
    if (!mounted) return;
    final precio = leerPrecio(_precio.text);
    final stock = leerStock(_stock.text);
    if (problemaCodigo(_codigo.text) != null ||
        problemaNombre(_nombre.text) != null ||
        precio.problema != null ||
        stock.problema != null) {
      return;
    }
    final v = _cadena.valores;
    final conCosto = _conCostos && (v.precioCosto ?? 0) > 0; // un % suelto, sin costo, no dice nada
    final nuevo = ProductoNuevo(
      codigo: _codigo.text,
      nombre: _nombre.text,
      precioVenta: precio.valor!,
      stockInicial: stock.valor!,
      marca: _marca.text,
      proveedor: _proveedor.text,
      categoria: _categoria.text,
      costoSinIva: conCosto ? v.costoSinIva : null,
      precioCosto: conCosto ? v.precioCosto : null,
      margen: conCosto ? v.margen : null,
    );
    if (nuevo.precioVenta == 0) {
      final seguir = await confirmar(context,
          titulo: r'¿Precio $ 0?',
          mensaje: r'La Caja lo va a cobrar $ 0 hasta que le pongas precio en Precios.',
          si: 'Dar de alta igual');
      if (!seguir || !mounted) return;
    }
    setState(() => _guardando = true);
    try {
      final p = await _api.crearProducto(nuevo);
      if (!mounted) return;
      if (!nuevo.costosGuardados(p)) {
        setState(() => _guardando = false); // ya está: no hay nada en curso mientras lo lee
        await _avisarSinCosto();
      }
      if (mounted) _listo(p, nuevo: true);
    } on ApiError catch (e) {
      if (!mounted) return;
      final existente = e.producto;
      if (e.codigo == 'producto_existe' && existente != null && _incierto && nuevo.esElMismo(existente)) {
        _listo(existente, nuevo: true);
      } else if (e.codigo == 'producto_existe') {
        setState(() {
          _existente = existente;
          _aviso = e.mensaje;
        });
      } else if (e.incierto) {
        _incierto = true;
        await _revisarTrasCorte(nuevo);
      } else {
        setState(() => _aviso = e.pcVieja
            ? 'La PC del local tiene una versión anterior que no da de alta productos desde el celular: '
                'actualizala con el Actualizador y probá de nuevo.'
            : e.mensaje);
      }
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  Future<bool> _terminarCuenta() async {
    setState(() => _guardando = true);
    try {
      _aplicarIva();
      if (!await _cadena.alDia()) return false; // el motivo queda debajo de los precios
      final problema = CadenaPrecios.problemaCostos(_cadena.valores);
      if (problema != null) _cadena.avisar(problema);
      return problema == null;
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  /// La PC dio de alta el producto pero no contestó el costo (se le puso una
  /// versión anterior mientras tanto): que Leo no lo dé por cargado.
  Future<void> _avisarSinCosto() => showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Quedó sin el costo'),
          content: const Text('El producto ya está en la Caja con su precio, pero la PC no guardó el costo ni la '
              'ganancia. Cargalos en Precios.'),
          actions: [FilledButton(onPressed: () => Navigator.pop(context), child: const Text('Entendido'))],
        ),
      );

  /// Se cortó: no se sabe si el alta llegó. Se pregunta por el código (dar de
  /// alta dos veces es imposible, así que repetir nunca duplica nada).
  Future<void> _revisarTrasCorte(ProductoNuevo nuevo) async {
    try {
      final p = await _api.producto(nuevo.codigo.trim());
      if (!mounted) return;
      if (nuevo.esElMismo(p)) {
        _listo(p, nuevo: true);
        return;
      }
      setState(() {
        _existente = p;
        _aviso = 'Ya hay un producto con el código ${p.codigo}: «${p.nombre}».';
      });
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() => _aviso = e.codigo == 'no_existe'
          ? 'Se cortó la comunicación y el producto no quedó cargado. Probá de nuevo.'
          : 'Se cortó la comunicación y no se sabe si el producto quedó cargado. Tocá «Dar de alta» de nuevo '
              'cuando vuelva la señal: si ya estaba, te lo dice (nunca se carga dos veces).');
    }
  }

  Future<void> _preguntarSalir() async {
    final salir = await confirmar(context,
        titulo: '¿Descartar el producto?', mensaje: 'Lo que escribiste no se guarda.', si: 'Descartar');
    if (!salir || !mounted) return;
    setState(() => _cerrando = true);
    Navigator.pop(context);
  }

  /// Un campo de la cadena, con la tecla "siguiente" hacia [siguiente].
  Widget _campoCadena(String clave, String etiqueta, FocusNode siguiente, {String? error}) => TextField(
        key: Key(clave == 'precio_final' ? 'alta_precio' : 'alta_$clave'),
        controller: _cadena.controles[clave],
        focusNode: _cadena.focos[clave],
        keyboardType: TextInputType.numberWithOptions(decimal: true, signed: clave == 'margen'),
        textInputAction: TextInputAction.next,
        decoration: InputDecoration(
          labelText: etiqueta,
          prefixText: clave == 'margen' ? null : r'$ ',
          suffixText: clave == 'margen' ? '%' : null,
          errorText: error,
          errorMaxLines: 3,
        ),
        onChanged: (_) => _cadena.editado(clave),
        onSubmitted: (_) => siguiente.requestFocus(),
      );

  List<Widget> _costos(ThemeData t, ColoresEstado c) {
    if (!_conCostos) {
      return [
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            key: const Key('boton_costos'),
            onPressed: _abriendoCostos ? null : _abrirCostos,
            icon: const Icon(Icons.calculate_outlined),
            label: const Text('Cargar costo y ganancia'),
          ),
        ),
        if (_avisoCostos != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Aviso(
                key: const Key('aviso_costos'), texto: _avisoCostos!, color: c.aviso, icono: Icons.info_outline),
          ),
      ];
    }
    return [
      const SizedBox(height: 12),
      Text('Con el costo y la ganancia sale el precio, y con el costo y el precio sale la ganancia.',
          style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
      const SizedBox(height: 12),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(flex: 3, child: _campoCadena('costo_sin_iva', 'Costo s/IVA', _focoIva)),
        const SizedBox(width: 12),
        Expanded(
          flex: 2,
          child: TextField(
            key: const Key('alta_iva'),
            controller: _iva,
            focusNode: _focoIva,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(labelText: 'IVA', suffixText: '%'),
            onSubmitted: (_) => _cadena.focos['precio_costo']!.requestFocus(),
          ),
        ),
      ]),
      const SizedBox(height: 12),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(flex: 3, child: _campoCadena('precio_costo', 'Precio costo', _cadena.focos['margen']!)),
        const SizedBox(width: 12),
        Expanded(flex: 2, child: _campoCadena('margen', '% Ganancia', _cadena.focos['precio_final']!)),
      ]),
      const SizedBox(height: 12),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final precio = leerPrecio(_precio.text);
    final stock = leerStock(_stock.text);
    final existente = _existente;
    return PopScope(
      canPop: _cerrando || !_hayCambios,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _preguntarSalir();
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('Producto nuevo')),
        body: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            Text('Queda en la Caja apenas lo guardás. Con el nombre y el precio alcanza.',
                style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
            const SizedBox(height: 16),
            CampoCodigo(
              controller: _codigo,
              etiqueta: 'Código de barras',
              icono: Icons.qr_code_2,
              accion: TextInputAction.next,
              autofocus: widget.codigo.isEmpty && widget.nombre.isEmpty,
              error: _intentado ? problemaCodigo(_codigo.text) : null,
              alEnviar: (_) => _focoNombre.requestFocus(),
              alEscanear: (_) => _focoNombre.requestFocus(),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('alta_nombre'),
              controller: _nombre,
              focusNode: _focoNombre,
              autofocus: widget.codigo.isNotEmpty && widget.nombre.isEmpty,
              textCapitalization: TextCapitalization.sentences,
              textInputAction: TextInputAction.next,
              inputFormatters: [LengthLimitingTextInputFormatter(120)],
              decoration: InputDecoration(
                  labelText: 'Nombre', errorText: _intentado ? problemaNombre(_nombre.text) : null),
              onSubmitted: (_) => _cadena.focos[_conCostos ? 'costo_sin_iva' : 'precio_final']!.requestFocus(),
            ),
            ..._costos(t, c),
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(
                flex: 3,
                child: _campoCadena('precio_final', 'Precio de venta', _focoStock,
                    error: _intentado && !_guardando ? precio.problema : null),
              ),
              const SizedBox(width: 12),
              Expanded(
                flex: 2,
                child: TextField(
                  key: const Key('alta_stock'),
                  controller: _stock,
                  focusNode: _focoStock,
                  keyboardType: TextInputType.number,
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
                  decoration: InputDecoration(
                    labelText: 'Stock inicial',
                    suffixText: 'u.',
                    errorText: _intentado ? stock.problema : null,
                    errorMaxLines: 3,
                  ),
                ),
              ),
            ]),
            if (_cadena.aviso != null)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text(_cadena.aviso!, style: TextStyle(color: c.peligro, fontWeight: FontWeight.w600)),
              ),
            const Seccion('Opcional'),
            for (final (campo, etiqueta, control) in [
              ('marca', 'Marca', _marca),
              ('proveedor', 'Proveedor', _proveedor),
              ('categoria', 'Rubro', _categoria),
            ])
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: CampoSugerido(
                    controller: control,
                    campo: campo,
                    etiqueta: etiqueta,
                    sugerencias: _sugerencias,
                    claveCampo: Key('alta_$campo')),
              ),
            if (_aviso != null) ...[
              const SizedBox(height: 16),
              Aviso(
                key: const Key('aviso_alta'),
                texto: _aviso!,
                color: existente != null ? c.aviso : c.peligro,
                icono: existente != null ? Icons.inventory_2_outlined : Icons.error_outline,
                accion: existente == null
                    ? null
                    : TextButton(
                        onPressed: () => _listo(existente, nuevo: false), child: const Text('Ver producto')),
              ),
            ],
          ],
        ),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: FilledButton.icon(
              key: const Key('boton_dar_de_alta'),
              onPressed: _guardando ? null : _guardar,
              icon: _guardando
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.5))
                  : const Icon(Icons.add_box_outlined),
              label: const Text('Dar de alta'),
            ),
          ),
        ),
      ),
    );
  }
}

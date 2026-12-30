import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../cadena_precios.dart' show textoPrecio;
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'elegir_producto.dart';

const _que = 'las ofertas';

/// Lo que dura una oferta como máximo, y lo que viene puesto (lo mismo que el Panel).
const maximoDiasOferta = 365;
const _diasDeEntrada = 7;

/// Los tres descuentos del Panel, con sus mismos nombres.
({String titulo, String ejemplo}) _rotulo(TipoOferta tipo) => switch (tipo) {
      TipoOferta.porcentaje => (titulo: '% de descuento', ejemplo: 'Por ejemplo, 10 % menos.'),
      TipoOferta.montoFijo => (titulo: r'$ fijo de descuento', ejemplo: r'Por ejemplo, $ 500 menos.'),
      TipoOferta.precioFijo => (titulo: 'Precio fijo promocional', ejemplo: r'Por ejemplo, a $ 2.000 mientras dure.'),
    };

/// "10 % de descuento", "$ 500 de descuento", "precio fijo de $ 2.000".
String textoDescuento(String tipo, double valor) => switch (tipo) {
      'PORCENTAJE' => '${textoPrecio(valor)} % de descuento',
      'MONTO_FIJO' => '${moneda(valor)} de descuento',
      _ => 'precio fijo de ${moneda(valor)}',
    };

String _conMayuscula(String t) => '${t.substring(0, 1).toUpperCase()}${t.substring(1)}';

/// Hasta cuándo dura, con lo que falta según la PC. El último día también vale.
String textoHasta(OfertaGuardada o) => switch (o.diasRestantes) {
      0 => 'termina hoy',
      1 => 'hasta mañana',
      _ => 'hasta el ${diaMes(o.fechaFin)} (faltan ${numero(o.diasRestantes)} días)',
    };

/// Una oferta en fecha que la Caja no está usando: que Leo no crea que rebaja
/// algo que se cobra a otro precio. null = la usa.
String? porQueNoSeAplica(OfertaGuardada o) {
  if (!o.activa || o.vigente) return null;
  final cobra = 'la Caja cobra ${moneda(o.precioQueCobra)}';
  if (o.precioConDescuento <= 0) return 'No se aplica porque dejaría el producto en \$ 0: $cobra.';
  if (o.precioQueCobra != o.precioNormal) return 'La tapa otra oferta más nueva de este producto: $cobra.';
  return 'No se está aplicando: $cobra.';
}

/// Pregunta, la cancela y dice cuánto cobra la Caja ahora. Devuelve true si hay
/// que volver a mirar la PC: se canceló, o se cortó y no se sabe (cancelar dos
/// veces no hace nada de más). [enCurso] avisa mientras se espera a la PC.
Future<bool> cancelarOferta(BuildContext context,
    {required int id, required String nombre, required ValueChanged<bool> enCurso}) async {
  final api = context.read<SesionEstado>().api;
  final ok = await confirmar(context,
      titulo: '¿Cancelar la oferta?',
      mensaje: '$nombre: la Caja deja de hacer el descuento desde la próxima venta.',
      si: 'Sí, cancelarla',
      no: 'No');
  if (!ok || !context.mounted) return false;
  enCurso(true);
  try {
    final o = await api.cancelarOferta(id);
    if (context.mounted) {
      final otra = o.precioQueCobra == o.precioNormal ? '' : ' (tiene otra oferta)';
      mostrarMensaje(context, '${o.nombre}: la Caja cobra ${moneda(o.precioQueCobra)}$otra.');
    }
    return true;
  } on ApiError catch (e) {
    if (context.mounted) {
      mostrarMensaje(
          context,
          e.incierto
              ? 'Se cortó la comunicación y no se sabe si se canceló: fijate cómo quedó. Repetirlo no hace nada de más.'
              : textoError(e, _que),
          error: true);
    }
    return e.incierto || e.codigo == 'oferta_no_existe';
  } finally {
    enCurso(false);
  }
}

/// Las ofertas del Panel. El precio de lista nunca se toca: la Caja hace el
/// descuento mientras la oferta está en fecha, y al terminar vuelve sola al
/// precio de siempre.
class PantallaOfertas extends StatefulWidget {
  const PantallaOfertas({super.key});

  @override
  State<PantallaOfertas> createState() => _PantallaOfertasState();
}

class _PantallaOfertasState extends State<PantallaOfertas> {
  bool _anteriores = false;
  List<OfertaGuardada>? _lista;
  ApiError? _error;
  bool _ocupado = false;

  /// Al cambiar de solapa, la respuesta que llega tarde de la otra no se usa.
  int _pedido = 0;

  ClienteApi get _api => context.read<SesionEstado>().api;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    final n = ++_pedido;
    try {
      final lista = await _api.ofertas(anteriores: _anteriores);
      if (!mounted || n != _pedido) return;
      setState(() {
        _lista = lista;
        _error = null;
      });
    } on ApiError catch (e) {
      if (mounted && n == _pedido) setState(() => _error = e);
    }
  }

  void _verAnteriores(bool anteriores) {
    setState(() {
      _anteriores = anteriores;
      _lista = null;
      _error = null;
    });
    _cargar();
  }

  Future<void> _nueva() async {
    final p = await elegirProducto(context, '¿Qué ponés en oferta?');
    if (p == null || !mounted) return;
    final mensaje = await abrirOfertaNueva(context, p);
    if (!mounted) return;
    if (mensaje != null) mostrarMensaje(context, mensaje);
    _verAnteriores(false); // la nueva está entre las que corren
  }

  Future<void> _cancelar(OfertaGuardada o) async {
    final mirar = await cancelarOferta(context, id: o.id, nombre: o.nombre, enCurso: (v) {
      if (mounted) setState(() => _ocupado = v);
    });
    if (mirar && mounted) await _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final lista = _lista;
    return Scaffold(
      appBar: AppBar(title: const Text('Ofertas')),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
          child: SegmentedButton<bool>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: false, label: Text('En curso')),
              ButtonSegment(value: true, label: Text('Anteriores')),
            ],
            selected: {_anteriores},
            onSelectionChanged: (s) => _verAnteriores(s.first),
          ),
        ),
        if (_ocupado) const LinearProgressIndicator(),
        Expanded(
          child: _error != null
              ? ErrorDePantalla(error: _error!, que: _que, reintentar: _cargar)
              : lista == null
                  ? const Center(child: CircularProgressIndicator())
                  : RefreshIndicator(onRefresh: _cargar, child: _cuerpo(lista)),
        ),
      ]),
      bottomNavigationBar: _error != null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: FilledButton.icon(
                  key: const Key('boton_oferta_nueva'),
                  onPressed: _nueva,
                  icon: const Icon(Icons.add),
                  label: const Text('Nueva oferta'),
                ),
              ),
            ),
    );
  }

  Widget _cuerpo(List<OfertaGuardada> lista) {
    if (lista.isEmpty) {
      return ListView(children: [
        EstadoVacio(
          icono: Icons.local_offer_outlined,
          titulo: _anteriores ? 'Todavía no terminó ninguna oferta' : 'No hay ninguna oferta en curso',
          detalle: _anteriores
              ? null
              : 'Elegís el producto, el descuento y cuántos días dura. Al terminar, el precio vuelve solo al de siempre.',
        ),
      ]);
    }
    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
      itemCount: lista.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (_, i) =>
          _TarjetaOferta(oferta: lista[i], alCancelar: _ocupado ? null : () => _cancelar(lista[i])),
    );
  }
}

class _TarjetaOferta extends StatelessWidget {
  const _TarjetaOferta({required this.oferta, required this.alCancelar});
  final OfertaGuardada oferta;
  final VoidCallback? alCancelar;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final o = oferta;
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    final programada = o.estado == 'PROGRAMADA';
    final enCurso = o.activa || programada;
    final descuento = _conMayuscula(textoDescuento(o.tipoDescuento, o.valor));
    final noSeAplica = porQueNoSeAplica(o);
    return Card(
      key: Key('oferta_${o.id}'),
      child: Padding(
        padding: EdgeInsets.fromLTRB(16, 12, 16, enCurso ? 4 : 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(o.nombre, style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
                Text(o.codigo, style: gris),
              ]),
            ),
            // los precios de una que ya terminó saldrían con el precio de lista
            // de hoy, no con el de entonces: no se muestran
            if (enCurso) ...[
              const SizedBox(width: 12),
              Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Text(moneda(o.precioConDescuento),
                    style: t.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w800, color: noSeAplica == null ? null : t.colorScheme.outline)),
                Text(moneda(o.precioNormal), style: gris?.copyWith(decoration: TextDecoration.lineThrough)),
              ]),
            ],
          ]),
          const SizedBox(height: 6),
          Text(programada
              ? '$descuento · empieza el ${diaMes(o.fechaInicio)}'
              : o.activa
                  ? '$descuento · ${textoHasta(o)}'
                  : '$descuento · del ${diaMes(o.fechaInicio)} al ${diaMes(o.fechaFin)}'),
          if (o.descripcion.isNotEmpty) Text(o.descripcion, style: gris),
          if (noSeAplica != null) ...[
            const SizedBox(height: 8),
            Aviso(texto: noSeAplica, color: c.aviso, icono: Icons.info_outline),
          ],
          if (enCurso)
            Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                key: Key('cancelar_oferta_${o.id}'),
                onPressed: alCancelar,
                child: const Text('Cancelar la oferta'),
              ),
            )
          else
            Text(o.estado == 'CANCELADA' ? 'Se canceló' : 'Terminó', style: gris),
        ]),
      ),
    );
  }
}

/// Abre el alta de una oferta para ese producto. Devuelve lo que hay que
/// decirle a Leo (null si volvió sin crear nada). Desde ahí también se cancela
/// la que ya tenga: al volver hay que mirar de nuevo el producto.
Future<String?> abrirOfertaNueva(BuildContext context, Producto producto) => Navigator.of(context)
    .push<String>(MaterialPageRoute(builder: (_) => PantallaOfertaNueva(producto: producto)));

/// Crear una oferta: cuánto se descuenta y cuántos días. Antes de crearla se ve
/// cómo queda, con la cuenta de la Caja.
class PantallaOfertaNueva extends StatefulWidget {
  const PantallaOfertaNueva({super.key, required this.producto});
  final Producto producto;

  @override
  State<PantallaOfertaNueva> createState() => _PantallaOfertaNuevaState();
}

class _PantallaOfertaNuevaState extends State<PantallaOfertaNueva> {
  final _valor = TextEditingController();
  final _dias = TextEditingController(text: '$_diasDeEntrada');
  final _detalle = TextEditingController();
  late Producto _producto = widget.producto;
  TipoOferta? _tipo;
  bool _ocupado = false;
  String? _aviso;

  late final _sesion = context.read<SesionEstado>();
  ClienteApi get _api => _sesion.api;

  @override
  void dispose() {
    _valor.dispose();
    _dias.dispose();
    _detalle.dispose();
    super.dispose();
  }

  void _elegir(TipoOferta? tipo) => setState(() {
        // 10 % y $ 10 no son lo mismo: el número no pasa de uno a otro
        if (tipo != _tipo) _valor.clear();
        _tipo = tipo;
      });

  String? get _problemaValor {
    if (_valor.text.trim().isEmpty) return null;
    final n = parsearNumero(_valor.text);
    if (n == null) return 'Poné un número.';
    if (n <= 0) return 'Tiene que ser más que 0.';
    if (_tipo == TipoOferta.porcentaje && n >= 100) return 'Con 100 % o más quedaría gratis.';
    if (_tipo == TipoOferta.montoFijo && n >= _producto.precioVenta) return 'Es todo el precio, o más.';
    return n > 1e9 ? 'Es demasiado grande.' : null;
  }

  String? get _problemaDias {
    if (_dias.text.trim().isEmpty) return null;
    final n = int.tryParse(_dias.text.trim());
    return n == null || n < 1 || n > maximoDiasOferta ? 'De 1 a $maximoDiasOferta días.' : null;
  }

  bool get _sePuedeVer =>
      _tipo != null &&
      parsearNumero(_valor.text) != null &&
      int.tryParse(_dias.text.trim()) != null &&
      _problemaValor == null &&
      _problemaDias == null;

  void _listo(String nombre, double cobra, String hasta) => Navigator.pop(
      context, '$nombre: en oferta. La Caja cobra ${moneda(cobra)} hasta el ${diaMes(hasta)}.');

  Future<void> _ver() async {
    if (!_sePuedeVer || _ocupado) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _ocupado = true;
      _aviso = null;
    });
    final tipo = _tipo!;
    final detalle = _detalle.text.trim();
    VistaOferta? vista;
    try {
      vista = await _api.previsualizarOferta(_producto.codigo,
          tipo: tipo, valor: parsearNumero(_valor.text)!, dias: int.parse(_dias.text.trim()));
    } on ApiError catch (e) {
      if (mounted) setState(() => _aviso = textoError(e, _que));
    }
    if (!mounted) return;
    setState(() => _ocupado = false); // mientras Leo mira cómo queda no hay nada en curso
    final v = vista;
    if (v == null) return;
    final crear =
        await showDialog<bool>(context: context, builder: (_) => _ComoQueda(vista: v, detalle: detalle));
    if (crear == true && mounted) await _crear(tipo, v, detalle);
  }

  Future<void> _crear(TipoOferta tipo, VistaOferta v, String detalle) async {
    setState(() => _ocupado = true);
    try {
      final o = await _api.crearOferta(v.codigo,
          tipo: tipo, valor: v.valor, dias: v.dias, precioNormal: v.precioNormal, descripcion: detalle);
      if (mounted) _listo(o.nombre, o.precioQueCobra, o.fechaFin);
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.incierto) {
        await _mirarSiQuedo(v, detalle);
      } else {
        // le cambiaron el precio mientras tanto: que se vea el de ahora
        if (e.codigo == 'precio_cambio') await _releer();
        if (mounted) setState(() => _aviso = textoError(e, _que));
      }
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  /// Se cortó al crearla: se mira en la PC si el producto ya la tiene.
  Future<void> _mirarSiQuedo(VistaOferta v, String detalle) async {
    try {
      final p = await _api.producto(v.codigo);
      if (!mounted) return;
      if (_esLaMisma(p.oferta, v, detalle)) {
        _listo(p.nombre, p.precioEfectivo, v.fechaFin);
        return;
      }
      setState(() {
        _producto = p;
        _aviso = 'Se cortó la comunicación y no llegó a crearse: probá de nuevo.';
      });
    } on ApiError {
      if (mounted) {
        setState(() => _aviso = 'Se cortó la comunicación y no se sabe si se creó. Cuando vuelva la señal probá de '
            'nuevo: si ya estaba, no se crea otra.');
      }
    }
  }

  Future<void> _releer() async {
    try {
      final p = await _api.producto(_producto.codigo);
      if (mounted) setState(() => _producto = p);
    } on ApiError {
      // sin señal: queda lo que se veía
    }
  }

  Future<void> _cancelarLaDeHoy(Oferta o) async {
    final mirar = await cancelarOferta(context, id: o.id, nombre: _producto.nombre, enCurso: (v) {
      if (mounted) setState(() => _ocupado = v);
    });
    if (mirar && mounted) await _releer();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Nueva oferta')),
        body: ListView(padding: const EdgeInsets.all(16), children: [
          ..._encabezado(),
          const SizedBox(height: 16),
          if (_producto.precioVenta <= 0)
            Aviso(
                texto: 'Este producto no tiene precio de venta: ponéselo primero en Precios.',
                color: ColoresEstado.de(context).peligro,
                icono: Icons.money_off)
          else
            ..._formulario(),
        ]),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              // al lado del botón: arriba de todo no se ve si la pantalla quedó corrida
              if (_aviso != null) ...[
                Aviso(
                    key: const Key('aviso_oferta'),
                    texto: _aviso!,
                    color: ColoresEstado.de(context).peligro,
                    icono: Icons.error_outline),
                const SizedBox(height: 8),
              ],
              FilledButton.icon(
                key: const Key('ver_oferta'),
                onPressed: _ocupado || !_sePuedeVer || _producto.precioVenta <= 0 ? null : _ver,
                icon: _ocupado
                    ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.5))
                    : const Icon(Icons.visibility_outlined),
                label: const Text('Ver cómo queda'),
              ),
            ]),
          ),
        ),
      );

  List<Widget> _encabezado() {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    final oferta = _producto.oferta;
    return [
      Text(_producto.nombre, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
      Text(_producto.codigo, style: gris),
      const SizedBox(height: 4),
      Text(
          [
            'Precio ${moneda(_producto.precioVenta)}',
            if (_producto.precioCompra > 0) 'costo ${moneda(_producto.precioCompra)}',
          ].join(' · '),
          style: t.textTheme.titleMedium),
      if (oferta != null) ...[
        const SizedBox(height: 12),
        Aviso(
          key: const Key('oferta_de_hoy'),
          texto: 'Ya tiene una oferta: ${textoDescuento(oferta.tipoDescuento, oferta.valor)} hasta el ${oferta.hasta}. '
              'La Caja cobra ${moneda(_producto.precioEfectivo)}.',
          color: c.aviso,
          icono: Icons.local_offer_outlined,
          accion: TextButton(
            key: const Key('cancelar_la_de_hoy'),
            onPressed: _ocupado ? null : () => _cancelarLaDeHoy(oferta),
            child: const Text('Cancelar esa oferta'),
          ),
        ),
      ],
    ];
  }

  List<Widget> _formulario() {
    final t = Theme.of(context);
    final enPorcentaje = _tipo == TipoOferta.porcentaje;
    return [
      Card(
        child: RadioGroup<TipoOferta>(
          groupValue: _tipo,
          onChanged: _elegir,
          child: Column(children: [
            for (final tipo in TipoOferta.values)
              RadioListTile<TipoOferta>(
                key: Key('oferta_${tipo.name}'),
                value: tipo,
                title: Text(_rotulo(tipo).titulo, style: const TextStyle(fontWeight: FontWeight.w600)),
                subtitle: Text(_rotulo(tipo).ejemplo),
              ),
          ]),
        ),
      ),
      if (_tipo != null) ...[
        const SizedBox(height: 16),
        TextField(
          key: const Key('oferta_valor'),
          controller: _valor,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          textInputAction: TextInputAction.next,
          style: t.textTheme.headlineSmall,
          decoration: InputDecoration(
            labelText: _tipo == TipoOferta.precioFijo ? 'Precio de la oferta' : 'Cuánto se descuenta',
            prefixText: enPorcentaje ? null : r'$ ',
            suffixText: enPorcentaje ? '%' : null,
            errorText: _problemaValor,
          ),
          onChanged: (_) => setState(() {}),
        ),
        if (enPorcentaje) ...[
          const SizedBox(height: 8),
          Wrap(spacing: 8, children: [
            for (final n in const [5, 10, 15, 20, 30])
              ActionChip(label: Text('$n %'), onPressed: () => setState(() => _valor.text = '$n')),
          ]),
        ],
        const SizedBox(height: 16),
        TextField(
          key: const Key('oferta_dias'),
          controller: _dias,
          keyboardType: TextInputType.number,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly],
          textInputAction: TextInputAction.next,
          decoration: InputDecoration(labelText: 'Cuántos días dura', errorText: _problemaDias),
          onChanged: (_) => setState(() {}),
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: [
          for (final n in const [1, 3, 7, 15, 30])
            ChoiceChip(
              label: Text(n == 1 ? '1 día' : '$n días'),
              selected: _dias.text.trim() == '$n',
              onSelected: (_) => setState(() => _dias.text = '$n'),
            ),
        ]),
        const SizedBox(height: 16),
        TextField(
          key: const Key('oferta_detalle'),
          controller: _detalle,
          maxLength: 80,
          textCapitalization: TextCapitalization.sentences,
          textInputAction: TextInputAction.done,
          decoration: const InputDecoration(
            labelText: 'Detalle (opcional)',
            helperText: 'Para acordarte vos: no sale en el ticket.',
          ),
          onSubmitted: (_) => _ver(),
        ),
      ],
    ];
  }
}

/// ¿La que tiene hoy es exactamente la que se está por crear? (Quedó creada en
/// un intento que se cortó, o Leo la está repitiendo.)
bool _esLaMisma(Oferta? hoy, VistaOferta v, String detalle) =>
    hoy != null &&
    hoy.tipoDescuento == v.tipoDescuento &&
    (hoy.valor - v.valor).abs() < 0.005 &&
    hoy.fechaFin == v.fechaFin &&
    hoy.descripcion == detalle;

/// Lo que va a pasar, antes de que pase: el precio, hasta cuándo, y lo que
/// conviene mirar.
class _ComoQueda extends StatelessWidget {
  const _ComoQueda({required this.vista, required this.detalle});
  final VistaOferta vista;
  final String detalle;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final v = vista;
    final otra = v.ofertaActual;
    final repetida = _esLaMisma(otra, v, detalle);
    final duracion = v.dias == 1 ? '1 día' : '${numero(v.dias)} días';
    return AlertDialog(
      title: Text(v.nombre),
      content: SingleChildScrollView(
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('${moneda(v.precioNormal)} → ${moneda(v.precioConDescuento)}',
              key: const Key('oferta_queda'),
              style: t.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
          const SizedBox(height: 4),
          Text('${_conMayuscula(textoDescuento(v.tipoDescuento, v.valor))}, '
              'desde ya y hasta el ${diaMes(v.fechaFin)} ($duracion).'),
          const SizedBox(height: 4),
          Text('Después, el precio vuelve solo a ${moneda(v.precioNormal)}.',
              style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          if (v.bajoCosto) ...[
            const SizedBox(height: 12),
            Aviso(
                texto: 'Queda por debajo del costo (${moneda(v.precioCosto)}): se vendería a pérdida.',
                color: c.peligro,
                icono: Icons.money_off),
          ],
          if (v.noBaja) ...[
            const SizedBox(height: 12),
            Aviso(
                texto: v.precioConDescuento > v.precioNormal
                    ? 'Esto no baja el precio: lo sube.'
                    : 'Esto no baja el precio: queda igual.',
                color: c.peligro,
                icono: Icons.trending_flat),
          ],
          if (repetida) ...[
            const SizedBox(height: 12),
            Aviso(
                texto: 'Ya está en oferta así: no se crea otra igual.',
                color: c.ok,
                icono: Icons.check_circle_outline),
          ] else if (otra != null) ...[
            const SizedBox(height: 12),
            Aviso(
                texto: [
                  'Ya tiene otra oferta (${textoDescuento(otra.tipoDescuento, otra.valor)}): manda esta, que es la más nueva.',
                  if (otra.fechaFin.compareTo(v.fechaFin) > 0) 'Cuando termine, vuelve la otra hasta el ${otra.hasta}.',
                ].join(' '),
                color: c.aviso,
                icono: Icons.local_offer_outlined),
          ],
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cambiar')),
        FilledButton(
          key: const Key('crear_oferta'),
          onPressed: () => Navigator.pop(context, true),
          child: Text(repetida
              ? 'Listo'
              : v.bajoCosto || v.noBaja
                  ? 'Crear igual'
                  : 'Crear oferta'),
        ),
      ],
    );
  }
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../cadena_precios.dart' show textoPrecio;
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'ajuste_anterior.dart';
import 'stock.dart' show ChipOferta;

/// Límites del porcentaje del ajuste masivo (los mismos que acepta la PC).
const porcentajeMinimo = -90.0;
const porcentajeMaximo = 500.0;

/// La ganancia que se le puede poner a todos (también la limita la PC).
const gananciaMinima = -100.0;
const gananciaMaxima = 1000.0;

String tituloAjuste(int n) => n == 1 ? 'Ajustar el precio' : 'Ajustar ${numero(n)} precios';

/// Lo que dejó un ajuste, para que quien lo pidió ponga al día lo que muestra.
/// Volver sin haber tocado nada es null.
class ResultadoAjuste {
  const ResultadoAjuste({this.resumen, this.filas = const [], this.recargar = false});

  /// Lo que se le dice a Leo.
  final String? resumen;

  /// Los que quedaron con los números nuevos.
  final List<FilaAjuste> filas;

  /// De alguno no se sabe qué precio quedó: hay que volver a leerlos.
  final bool recargar;
}

/// Qué se mueve. Son las mismas opciones (y casi las mismas palabras) que el
/// Panel: subir "el precio" puede querer decir cosas distintas.
enum QueAjustar {
  costo('Precio de costo', 'Subió el proveedor: sube el costo y el precio de venta, la ganancia queda igual.'),
  ganancia('Ganancia', 'El costo queda igual: sube el precio de venta y la ganancia.'),
  mismaGanancia('La misma ganancia para todos', 'El precio de cada uno sale de su costo, con la ganancia que pongas.');

  const QueAjustar(this.titulo, this.detalle);
  final String titulo;
  final String detalle;
}

/// Lo que pidió Leo, completo. La vista previa y lo que se aplica salen del
/// mismo pedido.
class PedidoAjuste {
  const PedidoAjuste({required this.que, required this.valor, this.porcentaje = true, this.redondear = true});
  final QueAjustar que;
  final double valor;

  /// false = [valor] son pesos. Con la misma ganancia para todos siempre es %.
  final bool porcentaje;
  final bool redondear;

  SobreAjuste get _sobre => que == QueAjustar.costo ? SobreAjuste.costo : SobreAjuste.ganancia;

  /// "+10 % al costo", "−$ 200 al precio de venta", "40 % de ganancia".
  String get texto {
    if (que == QueAjustar.mismaGanancia) return '${textoPrecio(valor)} % de ganancia';
    final cuanto = porcentaje ? '${textoPrecio(valor.abs())} %' : moneda(valor.abs());
    return '${valor < 0 ? '−' : '+'}$cuanto al ${que == QueAjustar.costo ? 'costo' : 'precio de venta'}';
  }

  Future<List<FilaAjuste>> previsualizar(ClienteApi api, List<String> codigos) => que == QueAjustar.mismaGanancia
      ? api.previsualizarGanancia(codigos, margen: valor, redondear: redondear)
      : api.previsualizarAjuste(codigos,
          sobre: _sobre,
          porcentaje: porcentaje ? valor : null,
          montoFijo: porcentaje ? null : valor,
          redondear: redondear);

  /// Con el ajuste van el precio y el costo que Leo vio de cada uno: la PC no
  /// toca los que ya no los tienen, así repetir no suma dos veces.
  Future<List<FilaAjuste>> aplicar(ClienteApi api, List<FilaAjuste> filas) => que == QueAjustar.mismaGanancia
      ? api.aplicarGanancia([for (final f in filas) f.codigo], margen: valor, redondear: redondear)
      : api.aplicarAjuste({for (final f in filas) f.codigo: (precio: f.precioAnterior, costo: f.costoAnterior)},
          sobre: _sobre,
          porcentaje: porcentaje ? valor : null,
          montoFijo: porcentaje ? null : valor,
          redondear: redondear);
}

/// Por qué la PC no toca (o no tocó) un producto, dicho para Leo.
String motivoSinTocar(FilaAjuste f) {
  if (f.cambioMientrasTanto) return 'lo cambiaron desde otro lado mientras tanto';
  final error = (f.error ?? '').replaceFirst(RegExp(r': no se tocó$'), '');
  return switch (error) {
    '' => 'la PC no dijo por qué',
    'no encontrado' => 'dado de baja o borrado',
    'no tiene precio de costo cargado' => 'sin precio de costo cargado',
    _ => error,
  };
}

/// Lo que hay que saber ANTES de aplicar: los mismos avisos que da el Panel.
/// [grave] = alguien pierde plata.
List<({String texto, bool grave})> avisosDelAjuste(List<FilaAjuste> vista, QueAjustar que) {
  String contar(int n, String uno, String varios) => n == 1 ? 'Uno $uno' : '${numero(n)} $varios';
  final ok = vista.where((f) => f.ok);
  final sinTocar = <String, int>{};
  for (final f in vista.where((f) => !f.ok)) {
    sinTocar.update(motivoSinTocar(f), (n) => n + 1, ifAbsent: () => 1);
  }
  final bajoCosto = ok.where((f) => f.bajoCosto).length;
  final deMas = ok.where((f) => f.subeDeMas).length;
  final sinCosto = ok.where((f) => f.nota != null).length;
  final corregidos = ok.where((f) => f.margenCorregido).length;
  final iguales = ok.where((f) => f.sinCambio && f.precioAnterior > 0).length;
  final sinPrecio = ok.where((f) => f.sinCambio && f.precioAnterior <= 0).length;
  return [
    if (bajoCosto > 0)
      (
        grave: true,
        texto: contar(bajoCosto, 'queda por debajo del costo: se vendería a pérdida.',
            'quedan por debajo del costo: se venderían a pérdida.')
      ),
    if (deMas > 0)
      (
        grave: false,
        texto: contar(deMas, 'sube más del doble de lo pedido, por el redondeo a la centena.',
            'suben más del doble de lo pedido, por el redondeo a la centena (los baratos).')
      ),
    for (final e in sinTocar.entries)
      (grave: false, texto: '${contar(e.value, 'no se toca', 'no se tocan')}: ${e.key}.'),
    if (sinCosto > 0)
      (
        grave: false,
        texto: contar(sinCosto, 'no tiene precio de costo cargado: se le ajusta el precio de venta.',
            'no tienen precio de costo cargado: se les ajusta el precio de venta.')
      ),
    if (corregidos > 0)
      (
        grave: false,
        texto: contar(corregidos, 'tiene el % de ganancia desactualizado (no coincide con el precio): pasa a decir el real.',
            'tienen el % de ganancia desactualizado (no coincide con el precio): pasan a decir el real.')
      ),
    if (iguales > 0)
      (
        grave: false,
        texto: que == QueAjustar.mismaGanancia
            ? contar(iguales, 'ya tiene esa ganancia: queda igual.', 'ya tienen esa ganancia: quedan igual.')
            : contar(iguales, 'no cambia: la rebaja es más chica que el redondeo a la centena.',
                'no cambian: la rebaja es más chica que el redondeo a la centena.')
      ),
    if (sinPrecio > 0)
      (
        grave: false,
        texto: contar(sinPrecio, 'no tiene precio de venta: queda igual.', 'no tienen precio de venta: quedan igual.')
      ),
  ];
}

/// Los que tienen algo para mirar van primero; entre los demás, el orden de siempre.
List<FilaAjuste> ordenarVista(List<FilaAjuste> vista) {
  int peso(FilaAjuste f) => !f.ok
      ? 0
      : f.bajoCosto
          ? 1
          : f.subeDeMas
              ? 2
              : f.margenCorregido || f.nota != null
                  ? 3
                  : f.sinCambio
                      ? 5
                      : 4;
  final indices = [for (var i = 0; i < vista.length; i++) i]
    ..sort((a, b) => peso(vista[a]) != peso(vista[b]) ? peso(vista[a]) - peso(vista[b]) : a - b);
  return [for (final i in indices) vista[i]];
}

/// Ajustar los precios de varios productos juntos (un filtro, una selección o
/// el resultado de una búsqueda). Elige la pantalla según lo que sepa hacer la
/// PC del local.
class PantallaAjusteMasivo extends StatefulWidget {
  const PantallaAjusteMasivo({super.key, required this.codigos});
  final List<String> codigos;

  @override
  State<PantallaAjusteMasivo> createState() => _PantallaAjusteMasivoState();
}

class _PantallaAjusteMasivoState extends State<PantallaAjusteMasivo> {
  int? _contrato;
  String? _error;

  @override
  void initState() {
    super.initState();
    _preguntar();
  }

  Future<void> _preguntar() async {
    if (_error != null) setState(() => _error = null);
    try {
      final c = await context.read<SesionEstado>().api.contratoDeLaPc();
      if (mounted) setState(() => _contrato = c);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  @override
  Widget build(BuildContext context) {
    final contrato = _contrato;
    if (contrato == null) {
      return Scaffold(
        appBar: AppBar(title: Text(tituloAjuste(widget.codigos.length))),
        body: _error == null
            ? const Center(child: CircularProgressIndicator())
            : ErrorConReintento(mensaje: _error!, reintentar: _preguntar),
      );
    }
    return contrato < contratoConCostos
        ? AjusteAnterior(codigos: widget.codigos)
        : _AjusteConCostos(codigos: widget.codigos);
  }
}

/// Dos pasos: qué y cuánto, y la vista previa con lo que hay que mirar. No se
/// aplica nada que no se haya visto.
class _AjusteConCostos extends StatefulWidget {
  const _AjusteConCostos({required this.codigos});
  final List<String> codigos;

  @override
  State<_AjusteConCostos> createState() => _AjusteConCostosState();
}

class _AjusteConCostosState extends State<_AjusteConCostos> {
  final _valor = TextEditingController();
  QueAjustar? _que;
  bool _porcentaje = true;
  bool _redondear = true;
  bool _ocupado = false;

  /// El pedido y la vista previa que se está mirando (null = eligiendo).
  PedidoAjuste? _pedido;
  List<FilaAjuste> _vista = const [];
  String? _aviso;

  /// Los que ya quedaron con los números nuevos (en un intento que se cortó).
  final _hechos = <FilaAjuste>[];

  /// Un "Aplicar" se cortó. La PC pudo seguir sola: a uno que conteste "cambió
  /// mientras tanto" primero hay que mirarlo.
  bool _huboCorte = false;

  /// Además no se pudo mirar cómo quedó (sin señal).
  bool _sinSaber = false;

  late final _sesion = context.read<SesionEstado>();
  ClienteApi get _api => _sesion.api;

  /// Con un ajuste a medias no se vuelve a empezar: hacer la cuenta otra vez
  /// sobre los que ya cambiaron les sumaría el aumento de nuevo.
  bool get _aMedias => _hechos.isNotEmpty || _sinSaber;

  List<FilaAjuste> get _porCambiar => [for (final f in _vista) if (f.ok && !f.sinCambio) f];

  @override
  void dispose() {
    _valor.dispose();
    super.dispose();
  }

  bool get _esGanancia => _que == QueAjustar.mismaGanancia;

  /// Lo escrito, si ya se puede ver cómo queda.
  PedidoAjuste? get _pedidoEscrito {
    final que = _que;
    final n = parsearNumero(_valor.text);
    if (que == null || n == null || _problema != null) return null;
    if (n == 0 && !_esGanancia) return null; // con la misma ganancia, 0 es vender al costo
    return PedidoAjuste(que: que, valor: n, porcentaje: _esGanancia || _porcentaje, redondear: _redondear);
  }

  String? get _problema {
    final n = parsearNumero(_valor.text);
    if (n == null) return _valor.text.trim().isEmpty || _valor.text.trim() == '-' ? null : 'Poné un número.';
    if (_esGanancia) {
      return n <= gananciaMinima || n > gananciaMaxima ? 'La ganancia tiene que estar entre −99 y 1000.' : null;
    }
    return _porcentaje && (n < porcentajeMinimo || n > porcentajeMaximo)
        ? 'El porcentaje tiene que estar entre −90 y 500.'
        : null;
  }

  void _elegir(QueAjustar? que) => setState(() {
        // 10 % de aumento y 10 % de ganancia no son lo mismo: el número no pasa
        if ((que == QueAjustar.mismaGanancia) != _esGanancia) _valor.clear();
        _que = que;
      });

  void _invertirSigno() {
    final t = _valor.text.trim();
    setState(() => _valor.text = t.startsWith('-') ? t.substring(1) : '-$t');
  }

  Future<void> _previsualizar() async {
    final pedido = _pedidoEscrito;
    if (pedido == null || _ocupado) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _ocupado = true;
      _aviso = null;
    });
    try {
      final v = await pedido.previsualizar(_api, widget.codigos);
      if (mounted) {
        setState(() {
          _pedido = pedido;
          _vista = ordenarVista(v);
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _aviso = e.mensaje);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  Future<void> _aplicar() async {
    final pedido = _pedido!;
    final n = _porCambiar.length;
    final ok = await confirmar(context,
        titulo: '¿Aplicar ${pedido.texto}?',
        mensaje: '${n == 1 ? 'Cambia 1 producto' : 'Cambian ${numero(n)} productos'}. La Caja cobra el precio nuevo '
            'desde la próxima venta.',
        si: 'Aplicar');
    if (!ok || !mounted) return;
    setState(() {
      _ocupado = true;
      _aviso = null;
    });
    var mandar = _porCambiar;
    try {
      if (_sinSaber) {
        mandar = await _sacarHechos(mandar);
        _sinSaber = false;
      }
      final r = mandar.isEmpty ? const <FilaAjuste>[] : await pedido.aplicar(_api, mandar);
      _hechos.addAll(r.where((f) => f.ok));
      final sinTocar = [for (final f in r) if (!f.ok) f];
      if (_huboCorte && sinTocar.any((f) => f.cambioMientrasTanto)) await _descartarHechos(mandar, sinTocar);
      if (mounted) await _terminar(sinTocar);
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.incierto || (e.status ?? 0) >= 500) {
        await _trasCorte(mandar);
      } else {
        setState(() => _aviso = e.mensaje);
      }
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  /// Mira en la PC cómo están los que se mandaron: los que ya tienen los
  /// números nuevos salen de la vista previa. Devuelve los que faltan.
  Future<List<FilaAjuste>> _sacarHechos(List<FilaAjuste> mandados) async {
    final hoy = await _api.preciosDeHoy([for (final f in mandados) f.codigo]);
    final listos = {for (final f in mandados) if (f.yaAplicada(hoy[f.codigo])) f.codigo};
    _hechos.addAll(mandados.where((f) => listos.contains(f.codigo)));
    _vista = [for (final f in _vista) if (!listos.contains(f.codigo)) f];
    return [for (final f in mandados) if (!listos.contains(f.codigo)) f];
  }

  /// La PC siguió sola con el intento que se cortó: los que ya no están como en
  /// la vista previa porque los cambió ella no son un problema.
  Future<void> _descartarHechos(List<FilaAjuste> mandados, List<FilaAjuste> sinTocar) async {
    final codigos = {for (final f in sinTocar) f.codigo};
    try {
      final faltan = await _sacarHechos([for (final f in mandados) if (codigos.contains(f.codigo)) f]);
      final siguen = {for (final f in faltan) f.codigo};
      sinTocar.removeWhere((f) => !siguen.contains(f.codigo));
    } on ApiError {
      // sin señal otra vez: se dice lo que contestó la PC
    }
  }

  Future<void> _trasCorte(List<FilaAjuste> mandados) async {
    _huboCorte = true;
    try {
      final faltan = await _sacarHechos(mandados);
      if (!mounted) return;
      if (faltan.isEmpty) return await _terminar(const []);
      final ya = mandados.length - faltan.length;
      setState(() => _aviso = ya == 0
          ? 'Se cortó la comunicación y no se aplicó. Tocá «Aplicar» de nuevo.'
          : 'Se cortó la comunicación: ya ${ya == 1 ? 'cambió 1' : 'cambiaron ${numero(ya)}'} y '
              '${faltan.length == 1 ? 'falta 1' : 'faltan ${numero(faltan.length)}'}. Esperá un momento y tocá '
              '«Aplicar» de nuevo: a los que ya cambiaron no se los toca dos veces.');
    } on ApiError {
      if (!mounted) return;
      setState(() {
        _sinSaber = true;
        _aviso = 'Se cortó la comunicación y no se sabe si se aplicó. Cuando vuelva la señal tocá «Aplicar» de '
            'nuevo: primero se mira cómo quedaron, y a los que ya cambiaron no se los toca dos veces.';
      });
    }
  }

  Future<void> _terminar(List<FilaAjuste> sinTocar) async {
    setState(() => _ocupado = false); // ya está: mientras lee el cartel no hay nada en curso
    final n = _hechos.length;
    final resumen = switch (n) {
      0 => 'No se cambió ningún producto.',
      1 => 'Listo: 1 producto actualizado.',
      _ => 'Listo: ${numero(n)} productos actualizados.',
    };
    if (sinTocar.isNotEmpty) {
      await showDialog<void>(context: context, builder: (_) => _CartelSinTocar(resumen: resumen, filas: sinTocar));
      if (!mounted) return;
    }
    Navigator.pop(context, ResultadoAjuste(resumen: resumen, filas: _hechos, recargar: sinTocar.isNotEmpty));
  }

  Future<void> _atras() async {
    if (_ocupado) return;
    if (!_aMedias) {
      setState(() {
        _pedido = null;
        _aviso = null;
      });
      return;
    }
    final salir = await confirmar(context,
        titulo: '¿Salir sin terminar?',
        mensaje: _sinSaber
            ? 'No se sabe si el ajuste se aplicó. Mirá los precios antes de volver a ajustarlos.'
            : 'Ya cambiaron ${numero(_hechos.length)} y faltan ${numero(_porCambiar.length)}.',
        si: 'Salir');
    if (salir && mounted) Navigator.pop(context, ResultadoAjuste(filas: _hechos, recargar: true));
  }

  @override
  Widget build(BuildContext context) {
    final eligiendo = _pedido == null;
    return PopScope<ResultadoAjuste>(
      canPop: eligiendo && !_ocupado,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _atras();
      },
      child: Scaffold(
        appBar: AppBar(title: Text(eligiendo ? tituloAjuste(widget.codigos.length) : 'Cómo quedan')),
        body: eligiendo ? _formulario() : _previa(),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: eligiendo ? _botonVer() : _botonAplicar(),
          ),
        ),
      ),
    );
  }

  Widget _icono(IconData icono) => _ocupado
      ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.5))
      : Icon(icono);

  Widget _botonVer() => FilledButton.icon(
        key: const Key('ver_como_quedan'),
        onPressed: _ocupado || _pedidoEscrito == null ? null : _previsualizar,
        icon: _icono(Icons.visibility_outlined),
        label: const Text('Ver cómo quedan'),
      );

  Widget _botonAplicar() {
    final n = _porCambiar.length;
    return FilledButton.icon(
      key: const Key('aplicar_ajuste'),
      onPressed: _ocupado || n == 0 ? null : _aplicar,
      icon: _icono(Icons.check),
      label: Text(switch (n) {
        0 => 'No hay nada para cambiar',
        1 => 'Aplicar a 1 producto',
        _ => 'Aplicar a ${numero(n)} productos',
      }),
    );
  }

  Widget _formulario() {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final atajos = _esGanancia
        ? const [20, 25, 30, 35, 40, 50]
        : _porcentaje
            ? const [-10, -5, 3, 5, 10, 15]
            : const [-100, 50, 100, 200, 500];
    String rotulo(int a) {
      if (_esGanancia) return '$a %';
      final signo = a < 0 ? '−' : '+';
      return _porcentaje ? '$signo${a.abs()} %' : '$signo\$ ${a.abs()}';
    }

    return ListView(padding: const EdgeInsets.all(16), children: [
      if (_aviso != null) ...[
        Aviso(key: const Key('aviso_ajuste'), texto: _aviso!, color: c.peligro, icono: Icons.error_outline),
        const SizedBox(height: 12),
      ],
      Card(
        child: RadioGroup<QueAjustar>(
          groupValue: _que,
          onChanged: _elegir,
          child: Column(children: [
            for (final q in QueAjustar.values)
              RadioListTile<QueAjustar>(
                key: Key('ajuste_${q.name}'),
                value: q,
                title: Text(q.titulo, style: const TextStyle(fontWeight: FontWeight.w600)),
                subtitle: Text(q.detalle),
              ),
          ]),
        ),
      ),
      if (_que != null) ...[
        const SizedBox(height: 16),
        if (!_esGanancia) ...[
          SegmentedButton<bool>(
            segments: const [
              ButtonSegment(value: true, icon: Icon(Icons.percent), label: Text('Porcentaje')),
              ButtonSegment(value: false, icon: Icon(Icons.attach_money), label: Text('Monto fijo')),
            ],
            selected: {_porcentaje},
            onSelectionChanged: (s) => setState(() => _porcentaje = s.first),
          ),
          const SizedBox(height: 16),
        ],
        TextField(
          key: const Key('ajuste_valor'),
          controller: _valor,
          keyboardType: const TextInputType.numberWithOptions(signed: true, decimal: true),
          textInputAction: TextInputAction.done,
          style: t.textTheme.headlineSmall,
          decoration: InputDecoration(
            labelText: _esGanancia
                ? 'Ganancia para todos'
                : 'Cuánto cambia el ${_que == QueAjustar.costo ? 'costo' : 'precio de venta'}',
            helperText: _esGanancia ? null : 'Negativo = baja',
            errorText: _problema,
            prefixIcon: _esGanancia
                ? null
                : IconButton(
                    tooltip: 'Cambiar signo', icon: const Icon(Icons.exposure), onPressed: _invertirSigno),
            suffixText: _esGanancia || _porcentaje ? '%' : r'$',
          ),
          onChanged: (_) => setState(() {}),
          onSubmitted: (_) => _previsualizar(),
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: [
          for (final a in atajos)
            ActionChip(label: Text(rotulo(a)), onPressed: () => setState(() => _valor.text = '$a')),
        ]),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Redondear a la centena superior'),
          subtitle: const Text(r'Ej.: $ 2.575 pasa a $ 2.600 (como en la PC)'),
          value: _redondear,
          onChanged: (v) => setState(() => _redondear = v),
        ),
      ],
    ]);
  }

  Widget _previa() {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final pedido = _pedido!;
    final nadaPorCosto = pedido.que == QueAjustar.mismaGanancia && _vista.isNotEmpty && _vista.every((f) => !f.ok);
    Widget conMargen(Widget w) => Padding(padding: const EdgeInsets.only(bottom: 8), child: w);
    final encabezado = <Widget>[
      if (_aviso != null)
        conMargen(
            Aviso(key: const Key('aviso_ajuste'), texto: _aviso!, color: c.peligro, icono: Icons.sync_problem)),
      Row(children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(pedido.texto, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
            Text(
                [
                  if (pedido.que == QueAjustar.costo) 'la ganancia queda igual',
                  if (pedido.que == QueAjustar.ganancia) 'el costo queda igual',
                  pedido.redondear ? 'redondeado a la centena superior' : 'sin redondear',
                ].join(' · '),
                style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          ]),
        ),
        if (!_aMedias)
          TextButton(
              key: const Key('cambiar_ajuste'), onPressed: _ocupado ? null : _atras, child: const Text('Cambiar')),
      ]),
      const SizedBox(height: 12),
      if (nadaPorCosto)
        conMargen(Aviso(
            color: c.aviso,
            icono: Icons.info_outline,
            texto: 'Ninguno tiene precio de costo cargado: sin costo no hay ganancia que poner. Cargáselo en Precios.'))
      else
        for (final a in avisosDelAjuste(_vista, pedido.que))
          conMargen(Aviso(
              texto: a.texto,
              color: a.grave ? c.peligro : c.aviso,
              icono: a.grave ? Icons.money_off : Icons.info_outline)),
    ];
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
      itemCount: encabezado.length + _vista.length,
      itemBuilder: (context, i) => i < encabezado.length ? encabezado[i] : _FilaPrevia(_vista[i - encabezado.length]),
    );
  }
}

/// Un producto en la vista previa: cómo está y cómo queda.
class _FilaPrevia extends StatelessWidget {
  const _FilaPrevia(this.fila);
  final FilaAjuste fila;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final f = fila;
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    return Padding(
      key: Key('previa_${f.codigo}'),
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(f.titulo, maxLines: 1, overflow: TextOverflow.ellipsis, style: t.textTheme.titleMedium),
        if (!f.ok)
          Text('no se toca: ${motivoSinTocar(f)}', style: TextStyle(color: c.peligro))
        else ...[
          Text(
              f.precioNuevo == f.precioAnterior
                  ? 'venta ${moneda(f.precioAnterior)} (igual)'
                  : 'venta ${moneda(f.precioAnterior)} → ${moneda(f.precioNuevo)}',
              style: t.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                  color: f.bajoCosto || f.precioNuevo < f.precioAnterior
                      ? c.peligro
                      : f.precioNuevo > f.precioAnterior
                          ? c.ok
                          : null)),
          if (f.cambiaCosto) Text('costo ${moneda(f.costoAnterior)} → ${moneda(f.costoNuevo)}', style: gris),
          if (f.costoNuevo > 0)
            Text(
                f.cambiaMargen
                    ? 'ganancia ${textoPrecio(f.margenAnterior)} % → ${textoPrecio(f.margenNuevo)} %'
                    : 'ganancia ${textoPrecio(f.margenNuevo)} %',
                style: gris),
          if (f.bajoCosto || f.subeDeMas || f.enOferta)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                if (f.bajoCosto)
                  Text('por debajo del costo', style: TextStyle(color: c.peligro, fontWeight: FontWeight.w600)),
                if (f.subeDeMas)
                  Text('sube más del doble', style: TextStyle(color: c.aviso, fontWeight: FontWeight.w600)),
                if (f.enOferta) const ChipOferta(texto: 'en oferta'),
              ]),
            ),
        ],
      ]),
    );
  }
}

/// Lo que no se tocó, con nombre y motivo: es lo que hay que ir a mirar.
class _CartelSinTocar extends StatelessWidget {
  const _CartelSinTocar({required this.resumen, required this.filas});
  final String resumen;
  final List<FilaAjuste> filas;

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(filas.length == 1 ? 'Uno no se tocó' : '${numero(filas.length)} no se tocaron'),
        content: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(resumen),
            const SizedBox(height: 12),
            for (final f in filas.take(20))
              Padding(padding: const EdgeInsets.only(bottom: 6), child: Text('${f.titulo}: ${motivoSinTocar(f)}.')),
            if (filas.length > 20) Text('… y ${numero(filas.length - 20)} más.'),
          ]),
        ),
        actions: [FilledButton(onPressed: () => Navigator.pop(context), child: const Text('Entendido'))],
      );
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/modelos.dart';
import '../api/modelos_voz.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../voz/aparato.dart';
import '../voz/charla.dart';
import '../widgets/comunes.dart';
import 'ajustes_voz.dart';
import 'depositos.dart';
import 'filtros.dart';
import 'ofertas.dart';
import 'precios.dart';
import 'quitados.dart';
import 'vencimientos.dart';

/// Preguntas que siempre tienen respuesta, para tocar la primera vez.
const _ejemplos = ['¿Cuánto vendí hoy?', '¿Qué está por vencer?', '¿Qué ofertas hay?'];

/// Preguntarle a Otter hablando (o escribiendo). De solo mirar: por acá no se
/// cambia nada. Se abre escuchando, muestra solo la última pregunta con su
/// respuesta, y al volver devuelve la pestaña que hay que mostrar (o null).
class PantallaVoz extends StatefulWidget {
  const PantallaVoz({super.key});

  @override
  State<PantallaVoz> createState() => _PantallaVozState();
}

class _PantallaVozState extends State<PantallaVoz> with WidgetsBindingObserver {
  late final AjustesEstado _ajustes;
  late final CharlaVoz _charla;
  final _escrito = TextEditingController();
  final _foco = FocusNode();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final sesion = context.read<SesionEstado>();
    _ajustes = context.read<AjustesEstado>();
    _charla = CharlaVoz(api: () => sesion.api, aparato: context.read<Aparato>(), como: () => _ajustes.comoHabla)
      ..addListener(_cambio)
      ..escuchar();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _charla.dispose();
    _escrito.dispose();
    _foco.dispose();
    super.dispose();
  }

  void _cambio() {
    if (mounted) setState(() {});
  }

  /// Con la app en segundo plano ni escucha ni habla. (Con el cartel del permiso
  /// abierto la app queda "inactiva", no en pausa: ahí sigue esperando.)
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) _charla.parar();
  }

  void _escribir(String texto) {
    final t = texto.trim();
    if (t.isEmpty) return;
    _escrito.clear();
    FocusScope.of(context).unfocus();
    _charla.escribir(t);
  }

  /// Entendió mal una palabra: se corrige escribiendo, sin decir todo de nuevo.
  void _corregir() {
    _charla.parar();
    _escrito.text = _charla.pregunta;
    _foco.requestFocus();
  }

  Future<void> _abrirAjustes() {
    _charla.parar();
    return Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaAjustesVoz()));
  }

  void _cambiarVozAlta() {
    final alta = !_ajustes.vozAlta;
    _ajustes.cambiarVozAlta(alta);
    if (!alta && _charla.momento == Momento.hablando) _charla.parar();
  }

  Future<void> _abrir(AbrirVoz a) async {
    _charla.parar();
    final pantalla = switch (a.pantalla) {
      'filtro' => PantallaFiltro(nombre: a.nombre),
      'filtros' => const PantallaFiltros(),
      'vencimientos' => const PantallaVencimientosLeo(),
      'ofertas' => const PantallaOfertas(),
      'quitados' => const PantallaQuitados(),
      'depositos' => const PantallaDepositosLeo(),
      _ => null,
    };
    if (a.pantalla == 'producto') {
      await _abrirPrecios(a.codigo!);
    } else if (pantalla != null) {
      await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => pantalla));
    } else {
      Navigator.of(context).pop(a.pantalla == 'alertas' ? 4 : 0);
    }
  }

  /// La hoja de siempre. Si cambió algo, la tarjeta pasa a mostrar lo guardado.
  Future<void> _abrirPrecios(String codigo) async {
    PreciosProducto? antes, ahora;
    await showModalBottomSheet<CambioPrecios>(
      context: context,
      isScrollControlled: true,
      builder: (_) => HojaPrecios(
        codigo: codigo,
        nombre: _charla.respuesta?.mostrar?.titulo ?? codigo,
        alActualizar: (p) {
          antes ??= p;
          ahora = p;
        },
      ),
    );
    final p = ahora;
    if (!mounted || p == null) return;
    if (p.precioVenta != antes!.precioVenta || p.nombre != antes!.nombre || !_mismos(p.valores, antes!.valores)) {
      _charla.actualizar(_tarjetaDe(p));
    }
  }

  static bool _mismos(ValoresPrecio a, ValoresPrecio b) =>
      a.costoSinIva == b.costoSinIva && a.precioCosto == b.precioCosto && a.margen == b.margen;

  static TarjetaVoz _tarjetaDe(PreciosProducto p) {
    final costo = p.valores.precioCosto, margen = p.valores.margen;
    return TarjetaVoz(p.nombre, [
      RenglonVoz('Precio', p.precioVenta > 0 ? moneda(p.precioVenta) : 'Sin precio', tono: TonoVoz.fuerte),
      RenglonVoz('Costo', costo == null ? 'Sin cargar' : moneda(costo), detalle: costo == null ? null : 'con IVA'),
      if (margen != null) RenglonVoz('Ganancia', '${numero(margen)} %'),
    ], nota: 'Así quedó recién.');
  }

  @override
  Widget build(BuildContext context) {
    final alta = context.select<AjustesEstado, bool>((a) => a.vozAlta);
    // con el teclado abierto el lugar es para la respuesta
    final conTeclado = MediaQuery.viewInsetsOf(context).bottom > 0;
    return Scaffold(
      appBar: AppBar(title: const Text('Preguntale a Otter'), actions: [
        IconButton(
          key: const Key('voz_alta'),
          tooltip: alta ? 'Contesta hablando: tocá para que no hable' : 'No habla: tocá para que conteste hablando',
          icon: Icon(alta ? Icons.volume_up : Icons.volume_off),
          onPressed: _cambiarVozAlta,
        ),
        IconButton(
          key: const Key('voz_ajustes'),
          tooltip: 'Ajustes de la voz',
          icon: const Icon(Icons.tune),
          onPressed: _abrirAjustes,
        ),
      ]),
      body: SafeArea(
        child: Column(children: [
          Expanded(
            child: SingleChildScrollView(
              key: ObjectKey(_charla.respuesta), // cada respuesta se ve desde arriba
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _contenido(context)),
            ),
          ),
          if (!_charla.pcVieja) ..._paraPreguntar(conTeclado: conTeclado),
        ]),
      ),
    );
  }

  List<Widget> _paraPreguntar({required bool conTeclado}) => [
        if (!conTeclado) _Microfono(charla: _charla),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
          child: TextField(
            key: const Key('voz_escribir'),
            controller: _escrito,
            focusNode: _foco,
            textInputAction: TextInputAction.send,
            onSubmitted: _escribir,
            decoration: InputDecoration(
              hintText: '…o escribilo',
              suffixIcon: IconButton(
                tooltip: 'Preguntar',
                icon: const Icon(Icons.send),
                onPressed: () => _escribir(_escrito.text),
              ),
            ),
          ),
        ),
      ];

  List<Widget> _contenido(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final r = _charla.respuesta;
    final problema = _charla.problema;
    if (_charla.pcVieja) {
      return [
        const SizedBox(height: 24),
        EstadoVacio(
          icono: Icons.system_update_alt,
          titulo: 'Falta actualizar la PC del local',
          detalle: textoFaltaActualizar('las respuestas por voz'),
        ),
      ];
    }
    return [
      if (_charla.pregunta.isEmpty && problema == null)
        _Bienvenida(alElegir: _escribir)
      else if (_charla.pregunta.isNotEmpty)
        _Pregunta(texto: _charla.pregunta, alCorregir: _corregir),
      if (problema != null)
        Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Aviso(
            texto: problema,
            color: c.aviso,
            icono: Icons.info_outline,
            accion: _charla.puedeReintentar
                ? TextButton(onPressed: _charla.reintentar, child: const Text('Preguntar de nuevo'))
                : null,
          ),
        ),
      if (r != null) ...[
        if (r.leer.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(
                child: Text(r.leer,
                    key: const Key('voz_leer'),
                    style: r.mostrar == null
                        ? t.textTheme.titleLarge
                        : t.textTheme.bodyLarge?.copyWith(color: t.colorScheme.onSurfaceVariant)),
              ),
              IconButton(
                key: const Key('voz_repetir'),
                tooltip: 'Escucharlo',
                icon: const Icon(Icons.replay),
                onPressed: _charla.repetir,
              ),
            ]),
          ),
        if (r.mostrar != null) Padding(padding: const EdgeInsets.only(top: 12), child: _Tarjeta(r.mostrar!)),
        for (final o in r.opciones)
          Padding(padding: const EdgeInsets.only(top: 8), child: _Opcion(o, alTocar: () => _charla.elegir(o))),
        if (r.apodo != null)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Text(
                r.apodo!.nuevo
                    ? 'Me lo acuerdo: cuando digas «${r.apodo!.dicho}» es este.'
                    : 'Le decís «${r.apodo!.dicho}».',
                style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          ),
        if (r.aviso != null)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Aviso(texto: r.aviso!, color: c.aviso, icono: Icons.info_outline),
          ),
        Padding(
          padding: const EdgeInsets.only(top: 16),
          child: Wrap(spacing: 8, runSpacing: 8, children: [
            if (r.abrir != null && _rotuloDe(r.abrir!) != null)
              FilledButton.tonal(
                key: const Key('voz_abrir'),
                onPressed: () => _abrir(r.abrir!),
                child: Text(_rotuloDe(r.abrir!)!),
              ),
            if (r.deUnProducto)
              OutlinedButton(
                key: const Key('voz_no_era'),
                onPressed: _charla.noEraEse,
                child: const Text('No era ese'),
              ),
          ]),
        ),
      ],
    ];
  }
}

/// null: una pantalla que esta versión de la app no tiene (la PC es más nueva).
String? _rotuloDe(AbrirVoz a) => switch (a.pantalla) {
      'producto' => 'Abrir el producto',
      'filtro' => 'Abrir el filtro',
      'filtros' => 'Ver los filtros',
      'ventas' || 'mas_vendidos' || 'metodos_de_pago' => 'Ver en Inicio',
      'alertas' => 'Ver las alertas',
      'vencimientos' => 'Ver los vencimientos',
      'ofertas' => 'Ver las ofertas',
      'quitados' => 'Ver lo que se quitó',
      'depositos' => 'Ver los depósitos',
      _ => null,
    };

class _Bienvenida extends StatelessWidget {
  const _Bienvenida({required this.alElegir});
  final ValueChanged<String> alElegir;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const SizedBox(height: 8),
      Text('Preguntá como te salga.', style: t.textTheme.titleLarge),
      const SizedBox(height: 8),
      Text(
          'El precio, el costo, la ganancia, el IVA o el stock de un producto: «¿a cuánto está la coca de un litro y '
          'medio?», «¿y el costo?». Si no queda claro cuál es, te pregunto.',
          style: t.textTheme.bodyLarge?.copyWith(color: t.colorScheme.onSurfaceVariant)),
      const SizedBox(height: 16),
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final e in _ejemplos) ActionChip(label: Text(e), onPressed: () => alElegir(e)),
      ]),
    ]);
  }
}

/// Lo que entendió el celular. Se toca para corregirlo.
class _Pregunta extends StatelessWidget {
  const _Pregunta({required this.texto, required this.alCorregir});
  final String texto;
  final VoidCallback alCorregir;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Align(
      alignment: Alignment.centerRight,
      child: Material(
        color: t.colorScheme.primary.withValues(alpha: 0.16),
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          key: const Key('voz_pregunta'),
          borderRadius: BorderRadius.circular(16),
          onTap: alCorregir,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 12, 10),
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              Flexible(child: Text(texto, style: t.textTheme.titleMedium)),
              const SizedBox(width: 8),
              Icon(Icons.edit_outlined, size: 18, color: t.colorScheme.onSurfaceVariant, semanticLabel: 'Corregir'),
            ]),
          ),
        ),
      ),
    );
  }
}

class _Tarjeta extends StatelessWidget {
  const _Tarjeta(this.tarjeta);
  final TarjetaVoz tarjeta;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(tarjeta.titulo, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
          if (tarjeta.subtitulo != null) Text(tarjeta.subtitulo!, style: gris),
          const SizedBox(height: 8),
          for (final r in tarjeta.renglones) _Renglon(r),
          if (tarjeta.nota != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(tarjeta.nota!, style: gris)),
        ]),
      ),
    );
  }
}

/// Lo que preguntó va grande: se tiene que leer de un vistazo.
class _Renglon extends StatelessWidget {
  const _Renglon(this.r);
  final RenglonVoz r;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final gris = t.colorScheme.onSurfaceVariant;
    final fuerte = r.tono == TonoVoz.fuerte;
    final alerta = r.tono == TonoVoz.alerta;
    final valor = Text(
      r.valor,
      style: (fuerte ? t.textTheme.headlineSmall : t.textTheme.titleMedium)?.copyWith(
        fontWeight: fuerte || alerta ? FontWeight.w700 : null,
        color: alerta ? ColoresEstado.de(context).peligro : null,
      ),
    );
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(
          flex: 3,
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(r.etiqueta, style: fuerte ? t.textTheme.titleMedium : t.textTheme.bodyLarge?.copyWith(color: gris)),
            if (r.detalle != null) Text(r.detalle!, style: t.textTheme.bodySmall?.copyWith(color: gris)),
          ]),
        ),
        const SizedBox(width: 12),
        Expanded(flex: 4, child: valor),
      ]),
    );
  }
}

class _Opcion extends StatelessWidget {
  const _Opcion(this.o, {required this.alTocar});
  final OpcionVoz o;
  final VoidCallback alTocar;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: ListTile(
        minTileHeight: 60,
        title: Text(o.texto, style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600)),
        subtitle: o.detalle == null ? null : Text(o.detalle!),
        trailing: o.valor == null ? const Icon(Icons.chevron_right) : Text(o.valor!, style: t.textTheme.titleMedium),
        onTap: alTocar,
      ),
    );
  }
}

/// El botón grande de abajo: qué está haciendo, y con un toque lo que sigue.
class _Microfono extends StatelessWidget {
  const _Microfono({required this.charla});
  final CharlaVoz charla;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final m = charla.momento;
    final escuchando = m == Momento.escuchando;
    final texto = switch (m) {
      Momento.quieta => (charla.respuesta?.escuchar ?? false) ? 'Tocá y contestá' : 'Tocá y preguntá',
      Momento.escuchando when charla.parcial.isNotEmpty => charla.parcial,
      Momento.escuchando => charla.oye ? 'Te escucho…' : 'Abriendo el micrófono…',
      Momento.pensando => 'Buscando…',
      Momento.hablando => 'Tocá para preguntar otra cosa',
    };
    // En un celular chico el lugar es para la respuesta.
    final lado = MediaQuery.sizeOf(context).height < 700 ? 64.0 : 80.0;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
      child: Column(children: [
        Semantics(
          liveRegion: true,
          child: Text(texto,
              key: const Key('voz_estado'),
              textAlign: TextAlign.center,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: escuchando ? t.textTheme.titleMedium : t.textTheme.bodyLarge),
        ),
        const SizedBox(height: 4),
        Row(children: [
          const Spacer(),
          SizedBox.square(
            dimension: lado * 1.4,
            child: Stack(alignment: Alignment.center, children: [
              if (escuchando)
                ValueListenableBuilder<double>(
                  valueListenable: charla.nivel,
                  builder: (context, n, _) => AnimatedContainer(
                    duration: const Duration(milliseconds: 120),
                    width: lado * (1.05 + 0.35 * n),
                    height: lado * (1.05 + 0.35 * n),
                    decoration:
                        BoxDecoration(shape: BoxShape.circle, color: t.colorScheme.primary.withValues(alpha: 0.25)),
                  ),
                ),
              if (m == Momento.pensando)
                SizedBox.square(dimension: lado * 1.2, child: const CircularProgressIndicator(strokeWidth: 4)),
              SizedBox.square(
                dimension: lado,
                child: IconButton.filled(
                  key: const Key('voz_microfono'),
                  iconSize: lado * 0.48,
                  tooltip: switch (m) {
                    Momento.escuchando => 'Listo, ya pregunté',
                    Momento.pensando => 'Cancelar',
                    _ => 'Preguntar',
                  },
                  icon: Icon(switch (m) {
                    Momento.escuchando => Icons.check,
                    Momento.pensando => Icons.close,
                    _ => Icons.mic,
                  }),
                  onPressed: switch (m) {
                    Momento.escuchando => charla.listo,
                    Momento.pensando => charla.parar,
                    _ => charla.escuchar,
                  },
                ),
              ),
            ]),
          ),
          Expanded(
            child: switch (m) {
              Momento.escuchando => TextButton(onPressed: charla.parar, child: const Text('Cancelar')),
              Momento.hablando => TextButton(onPressed: charla.parar, child: const Text('Callar')),
              _ => const SizedBox.shrink(),
            },
          ),
        ]),
      ]),
    );
  }
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos_voz.dart';
import '../estado.dart';
import '../voz/aparato.dart';
import '../voz/charla.dart';
import '../widgets/comunes.dart';

const _que = 'la voz';

/// Lo que dice cada voz para probarla. Las de la PC tienen su propia muestra.
const _muestra = 'Hola, soy Otter. Así te voy a contestar.';

/// Cómo contesta (en voz alta o no, con qué voz y qué tan rápido) y los apodos
/// que aprendió. Lo de arriba es de este celular; los apodos, de la PC.
class PantallaAjustesVoz extends StatefulWidget {
  const PantallaAjustesVoz({super.key});

  @override
  State<PantallaAjustesVoz> createState() => _PantallaAjustesVozState();
}

class _PantallaAjustesVozState extends State<PantallaAjustesVoz> {
  late final SesionEstado _sesion;
  late final Boca _boca;
  ClienteApi get _api => _sesion.api;
  EstadoVoz? _estado;
  List<ApodoGuardado> _apodos = const [];
  ApiError? _error;

  /// La voz que se está probando.
  String? _probando;

  @override
  void initState() {
    super.initState();
    // acá y no al usarlas: al salir de la pantalla ya no se le puede pedir nada
    _sesion = context.read<SesionEstado>();
    _boca = context.read<Aparato>().boca;
    _cargar();
  }

  @override
  void dispose() {
    _boca.callar();
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final estado = await _api.estadoDeLaVoz();
      final apodos = estado.apodos == 0 ? const <ApodoGuardado>[] : await _api.apodos();
      if (!mounted) return;
      setState(() {
        _estado = estado;
        _apodos = apodos;
        _error = null;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _probar(String voz) async {
    final velocidad = context.read<AjustesEstado>().velocidadVoz.valor;
    setState(() => _probando = voz);
    try {
      if (voz == vozDelCelular) {
        await _boca.decir(_muestra, velocidad: velocidad);
      } else {
        final mp3 = await _api.audioDeVoz('muestra', voz);
        final sono = mounted && await _boca.sonar(mp3, velocidad: velocidad);
        if (!sono && mounted) mostrarMensaje(context, 'Este celular no pudo reproducirla.', error: true);
      }
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, textoError(e, _que), error: true);
    } finally {
      if (mounted && _probando == voz) setState(() => _probando = null);
    }
  }

  Future<void> _olvidar(ApodoGuardado a) async {
    final ok = await confirmar(context,
        titulo: '¿Olvidar «${a.dicho}»?',
        mensaje: 'La próxima vez que lo digas te va a preguntar cuál es.',
        si: 'Olvidar');
    if (!ok || !mounted) return;
    try {
      await _api.olvidarApodo(a.id);
      if (mounted) setState(() => _apodos = [for (final x in _apodos) if (x.id != a.id) x]);
    } on ApiError catch (e) {
      // repetirlo no hace nada: no hace falta mirar cómo quedó
      if (mounted) mostrarMensaje(context, textoError(e, _que), error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ajustes = context.watch<AjustesEstado>();
    final t = Theme.of(context);
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    final e = _estado;
    final voces = [
      for (final v in e?.voces ?? const <VozDeLaPc>[]) (v.id, v.nombre, 'Argentina, de Microsoft'),
      (vozDelCelular, 'La del celular', 'No necesita ninguna cuenta. No es argentina.'),
    ];
    // si la PC no tiene la elegida, contesta el celular
    final elegida = voces.any((v) => v.$1 == ajustes.voz) ? ajustes.voz : vozDelCelular;
    return Scaffold(
      appBar: AppBar(title: const Text('Ajustes de la voz')),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 32), children: [
        const Seccion('Cómo contesta'),
        Card(
          child: SwitchListTile(
            key: const Key('voz_alta_ajuste'),
            title: const Text('Contestar hablando'),
            subtitle: const Text('Si lo apagás, solo lo muestra. Lo que preguntás escribiendo nunca se dice en voz alta.'),
            value: ajustes.vozAlta,
            onChanged: ajustes.cambiarVozAlta,
          ),
        ),
        const SizedBox(height: 12),
        SegmentedButton<VelocidadVoz>(
          segments: [for (final v in VelocidadVoz.values) ButtonSegment(value: v, label: Text(v.etiqueta))],
          selected: {ajustes.velocidadVoz},
          onSelectionChanged: (s) => ajustes.cambiarVelocidadVoz(s.first),
        ),
        const Seccion('Voz'),
        Card(
          child: RadioGroup<String>(
            groupValue: elegida,
            onChanged: (v) {
              if (v != null) ajustes.cambiarVoz(v);
            },
            child: Column(children: [
              for (final (id, nombre, detalle) in voces)
                RadioListTile<String>(
                  key: Key('voz_$id'),
                  value: id,
                  title: Text(nombre),
                  subtitle: Text(detalle),
                  secondary: TextButton(
                    key: Key('probar_$id'),
                    onPressed: _probando == null ? () => _probar(id) : null,
                    child: Text(_probando == id ? 'Sonando…' : 'Escuchar'),
                  ),
                ),
            ]),
          ),
        ),
        if (e != null && e.voces.isEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 8, 4, 0),
            child: Text('Las argentinas aparecen acá cuando se carga la cuenta de Microsoft en la PC del local.', style: gris),
          ),
        const Seccion('Cómo le decís a cada producto'),
        if (_error != null)
          Aviso(
            texto: textoError(_error!, _que),
            color: t.colorScheme.error,
            icono: Icons.info_outline,
            accion: TextButton(onPressed: _cargar, child: const Text('Probar de nuevo')),
          )
        else if (e == null)
          const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()))
        else if (_apodos.isEmpty)
          Text('Todavía nada. Cuando le contestás cuál es «la grande», se lo acuerda y aparece acá.', style: gris)
        else
          Card(
            child: Column(children: [
              for (final a in _apodos)
                ListTile(
                  title: Text('«${a.dicho}»'),
                  subtitle: Text(a.nombre),
                  trailing: IconButton(
                    tooltip: 'Olvidar «${a.dicho}»',
                    icon: const Icon(Icons.delete_outline),
                    onPressed: () => _olvidar(a),
                  ),
                ),
            ]),
          ),
        const Seccion('Con qué entiende'),
        Card(
          child: ListTile(
            leading: const Icon(Icons.psychology_outlined),
            title: Text(e == null
                ? 'Sin datos todavía'
                : e.iaCargada
                    ? 'Con la inteligencia artificial'
                    : 'Sin la inteligencia artificial'),
            subtitle: Text(e == null
                ? 'Se lo pregunta a la PC del local.'
                : e.iaCargada
                    ? 'Hoy la usó ${e.consultasHoy} de ${e.topeDiario} veces. Este mes, ${e.consultasMes}.'
                    : 'Entiende lo más común si se lo decís claro. Se carga en la PC del local.'),
          ),
        ),
        const SizedBox(height: 12),
        Text(
            'Lo que decís lo pasa a texto Google, como en el teclado del celular. A la inteligencia artificial le '
            'llegan esa frase y nombres de productos: nunca precios, costos ni ventas. Con una voz de Microsoft, la '
            'respuesta que se lee pasa por ellos.',
            style: gris),
      ]),
    );
  }
}

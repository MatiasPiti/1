import 'package:flutter/material.dart';
import 'package:otter_comun/modelos_deposito.dart';
import 'package:otter_comun/modelos_vencimientos.dart';
import 'package:otter_comun/vencimientos.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../estado.dart';
import '../formato.dart';
import '../widgets/comunes.dart';
import 'elegir_producto.dart';

const _que = 'los vencimientos';

/// Con cuántos días de anticipación se puede avisar (lo que acepta la PC).
const maximoDiasAviso = 365;

String _dias(int n) => n == 1 ? '1 día' : '${numero(n)} días';

/// Pide la fecha y la anota. Devuelve lo anotado, o null si se canceló o no se
/// pudo (ya se le dijo). [enCurso] avisa mientras se espera a la PC. Si se corta
/// la señal, reintentar es seguro: va con el mismo número de operación y la PC
/// no la anota dos veces.
Future<Vencimiento?> anotarVencimiento(BuildContext context,
    {required String codigo, required String nombre, required ValueChanged<bool> enCurso}) async {
  final api = context.read<SesionEstado>().api;

  Future<T?> esperar<T>(Future<T> Function() pedido, {bool escritura = false}) async {
    while (true) {
      enCurso(true);
      ApiError? error;
      try {
        return await pedido();
      } on ApiError catch (e) {
        error = e;
      } finally {
        enCurso(false);
      }
      if (!context.mounted) return null;
      if (!escritura || !error.incierto) {
        mostrarMensaje(context, textoError(error, _que), error: true);
        return null;
      }
      final otraVez = await confirmar(context,
          titulo: 'Se cortó la señal',
          mensaje: 'No se sabe si la PC llegó a anotarlo. Podés reintentar tranquilo: si ya estaba, no se anota '
              'dos veces.',
          si: 'Reintentar',
          no: 'Dejar');
      if (!otraVez || !context.mounted) return null;
    }
  }

  final List<Deposito>? depositos = await esperar(api.depositos);
  if (depositos == null || !context.mounted) return null;
  final datos = await pedirVencimiento(context,
      producto: nombre,
      // sin depósitos no hay nada que preguntar: están en el local
      lugares: depositos.isEmpty ? null : depositos,
      ayuda: 'Al empleado le avisa la app del depósito; vos lo ves en Vencimientos.');
  if (datos == null || !context.mounted) return null;
  final operacion = nuevaOperacion();
  final v = await esperar(
      () => api.anotarVencimiento(codigo, datos.fecha,
          cantidad: datos.cantidad, depositoId: datos.depositoId, operacion: operacion),
      escritura: true);
  if (v != null && context.mounted) mostrarMensaje(context, textoAnotado(v));
  return v;
}

/// Las fechas de vencimiento: las que anota el empleado en Otter Depósito
/// cuando llega la mercadería, y las que anote Leo. Acá solo se miran: a Leo no
/// le llega ningún aviso (lo pidió Matías), ni al abrir la app ni por Telegram.
/// Anotar una fecha es opcional y no toca ningún stock.
class PantallaVencimientosLeo extends StatefulWidget {
  const PantallaVencimientosLeo({super.key});

  @override
  State<PantallaVencimientosLeo> createState() => _PantallaVencimientosLeoState();
}

class _PantallaVencimientosLeoState extends State<PantallaVencimientosLeo> {
  String _filtro = 'avisar';
  VistaVencimientos? _vista;
  ApiError? _error;
  bool _ocupado = false;

  /// Al cambiar de solapa, la respuesta que llega tarde de la otra no se usa.
  int _pedido = 0;

  late final _sesion = context.read<SesionEstado>();
  ClienteApi get _api => _sesion.api;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  void _enCurso(bool v) {
    if (mounted) setState(() => _ocupado = v);
  }

  Future<void> _cargar() async {
    final n = ++_pedido;
    try {
      final v = await _api.vencimientos(filtro: _filtro);
      if (!mounted || n != _pedido) return;
      setState(() {
        _vista = v;
        _error = null;
      });
    } on ApiError catch (e) {
      if (mounted && n == _pedido) setState(() => _error = e);
    }
  }

  void _ver(String filtro) {
    setState(() {
      _filtro = filtro;
      _vista = null;
      _error = null;
    });
    _cargar();
  }

  /// Manda un cambio que se puede repetir sin miedo. Pase lo que pase se vuelve
  /// a mirar la PC: tras un corte, la lista dice cómo quedó.
  Future<void> _cambiar(Future<String> Function() pedido) async {
    _enCurso(true);
    String mensaje;
    var fallo = false;
    try {
      mensaje = await pedido();
    } on ApiError catch (e) {
      fallo = true;
      mensaje = e.incierto
          ? 'Se cortó la comunicación y no se sabe si se guardó: fijate cómo quedó. Repetirlo no hace nada de más.'
          : textoError(e, _que);
    }
    if (!mounted) return;
    _enCurso(false);
    mostrarMensaje(context, mensaje, error: fallo);
    await _cargar();
  }

  Future<void> _anotar() async {
    final p = await elegirProducto(context, '¿Qué producto vence?');
    if (p == null || !mounted) return;
    final v = await anotarVencimiento(context, codigo: p.codigo, nombre: p.nombre, enCurso: _enCurso);
    if (v != null && mounted) await _cargar();
  }

  Future<void> _resolver(Vencimiento v) async {
    final motivo = await pedirMotivoResolver(context, v);
    if (motivo == null || !mounted) return;
    await _cambiar(() async {
      final r = await _api.resolverVencimiento(v.id, motivo: motivo);
      return r.repetida ? '${r.nombre}: ya estaba resuelto.' : '${r.nombre}: listo, no se avisa más.';
    });
  }

  Future<void> _cambiarDias(int hoy) async {
    final n = await pedirNumero(context,
        titulo: '¿Con cuántos días de anticipación?',
        inicial: '$hoy',
        ayuda: 'De 1 a $maximoDiasAviso. Vale también para el aviso de la app del depósito.');
    if (n == null || !mounted) return;
    if (n != n.roundToDouble() || n < 1 || n > maximoDiasAviso) {
      mostrarMensaje(context, 'Tiene que ser un número entero, de 1 a $maximoDiasAviso.', error: true);
      return;
    }
    await _cambiar(() async {
      final v = await _api.guardarDiasDeAviso(n.toInt());
      return 'Desde ahora avisa con ${_dias(v.diasAviso)} de anticipación.';
    });
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final gris = TextStyle(color: t.colorScheme.onSurfaceVariant);
    final vista = _vista;
    return Scaffold(
      appBar: AppBar(title: const Text('Vencimientos')),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
          child: SegmentedButton<String>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: 'avisar', label: Text('Para revisar')),
              ButtonSegment(value: 'pendientes', label: Text('Todo')),
              ButtonSegment(value: 'resueltos', label: Text('Resueltos')),
            ],
            selected: {_filtro},
            onSelectionChanged: (s) => _ver(s.first),
          ),
        ),
        if (_ocupado) const LinearProgressIndicator(),
        if (vista != null && _error == null)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 8, 4),
            child: Row(children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(
                      '${numero(vista.vencidos)} ${vista.vencidos == 1 ? 'vencido' : 'vencidos'} · '
                      '${numero(vista.porVencer)} por vencer · '
                      '${numero(vista.pendientes - vista.paraAvisar)} más adelante',
                      key: const Key('resumen_vencimientos'),
                      style: const TextStyle(fontWeight: FontWeight.w600)),
                  Text('Avisa con ${_dias(vista.diasAviso)} de anticipación', style: gris),
                ]),
              ),
              TextButton(
                key: const Key('cambiar_dias_aviso'),
                onPressed: _ocupado ? null : () => _cambiarDias(vista.diasAviso),
                child: const Text('Cambiar'),
              ),
            ]),
          ),
        Expanded(
          child: _error != null
              ? ErrorDePantalla(error: _error!, que: _que, reintentar: _cargar)
              : vista == null
                  ? const Center(child: CircularProgressIndicator())
                  : RefreshIndicator(onRefresh: _cargar, child: _lista(vista)),
        ),
      ]),
      bottomNavigationBar: _error != null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: FilledButton.icon(
                  key: const Key('boton_anotar_vencimiento'),
                  onPressed: _ocupado ? null : _anotar,
                  icon: const Icon(Icons.edit_calendar),
                  label: const Text('Anotar una fecha'),
                ),
              ),
            ),
    );
  }

  Widget _lista(VistaVencimientos vista) {
    if (vista.lista.isEmpty) {
      final (icono, titulo, detalle) = switch (_filtro) {
        'avisar' => (
            Icons.event_available,
            'Nada vence en los próximos ${_dias(vista.diasAviso)}',
            vista.pendientes == 0
                ? 'Las fechas las anota el empleado cuando llega la mercadería. También las podés anotar vos.'
                : vista.pendientes == 1
                    ? 'Hay 1 fecha anotada para más adelante.'
                    : 'Hay ${numero(vista.pendientes)} fechas anotadas para más adelante.'
          ),
        'pendientes' => (
            Icons.event_note,
            'Todavía no hay ninguna fecha anotada',
            'Las anota el empleado cuando llega la mercadería. También las podés anotar vos.'
          ),
        _ => (Icons.task_alt, 'Nada resuelto todavía', null),
      };
      return ListView(children: [EstadoVacio(icono: icono, titulo: titulo, detalle: detalle)]);
    }
    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
      itemCount: vista.lista.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (_, i) {
        final v = vista.lista[i];
        return TarjetaVencimiento(vencimiento: v, alTocar: v.resuelto || _ocupado ? null : () => _resolver(v));
      },
    );
  }
}

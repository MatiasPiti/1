import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:otter_comun/escaner.dart';
import 'package:otter_comun/filtro_lecturas.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';
import 'alta.dart';
import 'precios.dart';
import 'vencimientos.dart';

const _nombreApp = 'Otter Depósito';

enum ModoCarga { deAUno, conCantidad }

enum EstadoLectura { cargando, ok, noExiste, incierto, error }

/// Una lectura del escáner y cómo terminó.
class Lectura {
  Lectura({required this.codigo, required this.cantidad, required this.operacion});
  final String codigo;
  final int cantidad;

  /// El MISMO número para todos sus reintentos: la PC no la suma dos veces.
  final String operacion;
  EstadoLectura estado = EstadoLectura.cargando;
  String texto = 'Cargando...';
  String? nombre;

  /// El precio de venta, cuando la PC contestó.
  double? precio;

  /// La fecha de vencimiento que se le anotó (dd/mm/aaaa), si se anotó.
  String? vence;
}

/// Manda las lecturas a la PC de a una y en orden, reintentando sola lo que
/// se cortó (con el mismo número de operación: es seguro). Vive aparte de la
/// pantalla para poder probarla sin cámara.
class CargadorLecturas {
  CargadorLecturas({
    required this.enviar,
    this.reintentos = 2,
    this.espera = const Duration(seconds: 1),
    this.alCambiar,
  });

  /// Manda UNA lectura (sumar [cantidad] de [codigo] con [operacion]).
  final Future<Resultado> Function(String codigo, int cantidad, String operacion) enviar;
  final int reintentos;
  final Duration espera;
  final VoidCallback? alCambiar;

  final lecturas = <Lectura>[];
  final _cola = <Lectura>[];
  bool _trabajando = false;
  bool _cerrado = false;

  bool get ocupado => _trabajando;

  Lectura agregar(String codigo, {int cantidad = 1}) {
    final l = Lectura(codigo: codigo, cantidad: cantidad, operacion: nuevaOperacion());
    lecturas.insert(0, l);
    _cola.add(l);
    alCambiar?.call();
    _vaciar();
    return l;
  }

  /// "Reintentar" de una lectura que quedó en duda: con SU operación.
  void reintentar(Lectura l) {
    if (l.estado != EstadoLectura.incierto && l.estado != EstadoLectura.error) return;
    l.estado = EstadoLectura.cargando;
    l.texto = 'Reintentando...';
    _cola.add(l);
    alCambiar?.call();
    _vaciar();
  }

  void cerrar() {
    _cerrado = true;
    _cola.clear();
  }

  Future<void> _vaciar() async {
    if (_trabajando) return;
    _trabajando = true;
    try {
      while (_cola.isNotEmpty && !_cerrado) {
        await _procesar(_cola.removeAt(0));
        alCambiar?.call();
      }
    } finally {
      _trabajando = false;
    }
  }

  Future<void> _procesar(Lectura l) async {
    for (var intento = 0; ; intento++) {
      try {
        final r = await enviar(l.codigo, l.cantidad, l.operacion);
        l.estado = EstadoLectura.ok;
        l.nombre = r.nombre;
        l.precio = r.precioVenta;
        l.texto = r.repetida
            ? 'Ya estaba cargado: hay ${numero(r.cantidad)}'
            : '+${numero(l.cantidad)} → hay ${numero(r.cantidad)}';
        return;
      } on ApiError catch (e) {
        if (e.incierto && intento < reintentos && !_cerrado) {
          l.texto = 'Se cortó la señal: reintentando...';
          alCambiar?.call();
          await Future<void>.delayed(espera * (intento + 1));
          continue;
        }
        if (e.codigo == 'no_existe') {
          l.estado = EstadoLectura.noExiste;
          l.texto = 'No está en el sistema';
        } else if (e.incierto) {
          l.estado = EstadoLectura.incierto;
          l.texto = 'Sin señal: no se sabe si se cargó. Reintentá (no se suma dos veces).';
        } else {
          l.estado = EstadoLectura.error;
          l.texto = e.mensaje;
        }
        return;
      }
    }
  }
}

/// La cámara abierta para cargar lo que llegó, escaneando producto por producto.
class PantallaEscanear extends StatefulWidget {
  const PantallaEscanear({super.key, required this.depositoId, required this.nombreDeposito});
  final int depositoId;
  final String nombreDeposito;

  @override
  State<PantallaEscanear> createState() => _PantallaEscanearState();
}

class _PantallaEscanearState extends State<PantallaEscanear> {
  final _control = MobileScannerController(formats: formatosProducto);
  final _filtro = FiltroLecturas();
  final _manual = TextEditingController();
  ModoCarga _modo = ModoCarga.deAUno;
  bool _preguntando = false;
  late final _cargador = CargadorLecturas(
    enviar: (codigo, cantidad, op) => context.read<SesionEstado>().api.mover(
      widget.depositoId,
      codigo,
      accion: 'sumar',
      cantidad: cantidad,
      operacion: op,
    ),
    alCambiar: () {
      if (mounted) setState(() {});
    },
  );

  @override
  void dispose() {
    _cargador.cerrar();
    _control.dispose();
    _manual.dispose();
    super.dispose();
  }

  void _alDetectar(BarcodeCapture captura) {
    if (_preguntando) return;
    for (final codigo in _filtro.nuevas(codigosDe(captura), DateTime.now())) {
      _leido(codigo);
    }
  }

  Future<void> _leido(String codigo) async {
    HapticFeedback.mediumImpact();
    SystemSound.play(SystemSoundType.click);
    if (_modo == ModoCarga.deAUno) {
      _cargador.agregar(codigo);
      return;
    }
    // Con cantidad: se frena la cámara mientras se escribe cuántos llegaron.
    _preguntando = true;
    await _control.stop();
    if (!mounted) return;
    final n = await pedirCantidad(context, titulo: '¿Cuántos llegaron?', ayuda: 'Código $codigo', boton: 'Sumar');
    if (mounted) {
      if (n != null) _cargador.agregar(codigo, cantidad: n);
      _preguntando = false;
      await _control.start();
    }
  }

  void _aMano() {
    final c = _manual.text.trim();
    if (c.isEmpty) return;
    _manual.clear();
    _leido(c);
  }

  Future<void> _darDeAlta(Lectura l) async {
    _preguntando = true;
    await _control.stop();
    if (!mounted) return;
    final r = await Navigator.of(context).push<Resultado>(
      MaterialPageRoute(
        builder: (_) =>
            PantallaAlta(depositoId: widget.depositoId, nombreDeposito: widget.nombreDeposito, codigo: l.codigo),
      ),
    );
    if (!mounted) return;
    if (r != null) {
      setState(() {
        l.estado = EstadoLectura.ok;
        l.nombre = r.nombre;
        l.precio = r.precioVenta;
        l.texto = 'Dado de alta: hay ${numero(r.cantidad)}';
      });
    }
    _preguntando = false;
    await _control.start();
  }

  /// Anotar cuándo vence lo que se acaba de cargar (opcional). La cámara se
  /// frena mientras tanto, como al dar de alta.
  Future<void> _vence(Lectura l) async {
    _preguntando = true;
    await _control.stop();
    if (!mounted) return;
    final v = await anotarVencimiento(
      context,
      codigo: l.codigo,
      nombre: l.nombre ?? l.codigo,
      depositoId: widget.depositoId,
      cantidad: l.cantidad > 1 ? l.cantidad : null,
    );
    if (!mounted) return;
    if (v != null) setState(() => l.vence = fechaDe(v));
    _preguntando = false;
    await _control.start();
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final estado = ColoresEstado.de(context);
    return Scaffold(
      appBar: AppBar(
        title: Text('Cargando en ${widget.nombreDeposito}'),
        actions: [BotonLinterna(control: _control)],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
            child: SegmentedButton<ModoCarga>(
              segments: const [
                ButtonSegment(value: ModoCarga.deAUno, icon: Icon(Icons.exposure_plus_1), label: Text('De a uno')),
                ButtonSegment(value: ModoCarga.conCantidad, icon: Icon(Icons.dialpad), label: Text('Con cantidad')),
              ],
              selected: {_modo},
              onSelectionChanged: (s) => setState(() => _modo = s.first),
            ),
          ),
          Expanded(
            flex: 5,
            child: ClipRRect(
              borderRadius: BorderRadius.circular(16),
              child: VisorCamara(
                control: _control,
                alDetectar: _alDetectar,
                nombreApp: _nombreApp,
                ayuda: _modo == ModoCarga.deAUno
                    ? 'Cada producto que pasa por el recuadro suma 1'
                    : 'Escaneá y escribí cuántos llegaron',
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
            child: TextField(
              key: const Key('codigo_a_mano'),
              controller: _manual,
              decoration: InputDecoration(
                labelText: 'O escribí el código',
                suffixIcon: IconButton(icon: const Icon(Icons.keyboard_return), onPressed: _aMano),
              ),
              onSubmitted: (_) => _aMano(),
            ),
          ),
          Expanded(
            flex: 4,
            child: _cargador.lecturas.isEmpty
                ? Center(
                    child: Text('Todavía no escaneaste nada', style: TextStyle(color: esquema.onSurfaceVariant)),
                  )
                : ListView.builder(
                    itemCount: _cargador.lecturas.length,
                    itemBuilder: (_, i) {
                      final l = _cargador.lecturas[i];
                      final (icono, color) = switch (l.estado) {
                        EstadoLectura.cargando => (Icons.hourglass_top, esquema.onSurfaceVariant),
                        EstadoLectura.ok => (Icons.check_circle, estado.ok),
                        EstadoLectura.noExiste => (Icons.help_outline, estado.aviso),
                        EstadoLectura.incierto => (Icons.wifi_off, estado.aviso),
                        EstadoLectura.error => (Icons.error_outline, estado.peligro),
                      };
                      return ListTile(
                        leading: Icon(icono, color: color),
                        title: Text(l.nombre ?? l.codigo, style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text(
                          switch ((l.nombre, l.precio)) {
                                (null, _) => l.texto,
                                (_, final double precio) => '${l.codigo} · ${textoPrecio(precio)} · ${l.texto}',
                                _ => '${l.codigo} · ${l.texto}',
                              } +
                              (l.vence == null ? '' : ' · vence ${l.vence}'),
                        ),
                        trailing: switch (l.estado) {
                          EstadoLectura.noExiste => TextButton(
                            onPressed: () => _darDeAlta(l),
                            child: const Text('Dar de alta'),
                          ),
                          EstadoLectura.incierto || EstadoLectura.error => TextButton(
                            onPressed: () => _cargador.reintentar(l),
                            child: const Text('Reintentar'),
                          ),
                          // Anotar la fecha es opcional: un botón por lectura, nada que frene el escaneo.
                          EstadoLectura.ok => IconButton(
                            key: ValueKey('vence_$i'),
                            tooltip: 'Anotar vencimiento',
                            onPressed: () => _vence(l),
                            icon: Icon(
                              l.vence == null ? Icons.edit_calendar : Icons.event_available,
                              color: l.vence == null ? null : estado.ok,
                            ),
                          ),
                          _ => null,
                        },
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }
}

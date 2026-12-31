// El micrófono y la voz de mentira: la prueba hace de Leo.

import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:panel_dueno/voz/aparato.dart';

class OidoFalso implements Oido {
  /// Cuántas veces se abrió el micrófono.
  int veces = 0;
  Completer<Escuchado>? _fin;
  late void Function() _alEmpezar;
  late void Function(String) _alEntender;
  late void Function(double) _alNivel;
  String _parcial = '';

  /// false: Android todavía está preguntando por el permiso (ver [permitir]).
  bool conPermiso = true;

  bool get abierto => _fin != null && !_fin!.isCompleted;

  @override
  Future<Escuchado> escuchar({
    required void Function() alEmpezar,
    required void Function(String parcial) alEntender,
    required void Function(double nivel) alNivel,
  }) {
    cortar();
    veces++;
    _parcial = '';
    _alEmpezar = alEmpezar;
    _alEntender = alEntender;
    _alNivel = alNivel;
    final fin = _fin = Completer<Escuchado>();
    if (conPermiso) alEmpezar();
    return fin.future;
  }

  void permitir() {
    conPermiso = true;
    _alEmpezar();
  }

  void vaDiciendo(String parcial, {double nivel = 0.5}) {
    _parcial = parcial;
    _alNivel(nivel);
    _alEntender(parcial);
  }

  void dice(String texto, [List<String> otras = const []]) => _fin!.complete(Frase(texto, otras));
  void noDiceNada() => _fin!.complete(const Silencio());
  void falla(Impedimento porque) => _fin!.complete(NoEscucha(porque));

  @override
  void terminar() => _fin!.complete(_parcial.isEmpty ? const Silencio() : Frase(_parcial));

  @override
  void cortar() {
    if (abierto) _fin!.complete(const Cortado());
  }
}

class BocaFalsa implements Boca {
  /// Lo que dijo la voz del celular, y los mp3 que sonaron.
  final dicho = <String>[];
  final sonado = <String>[];
  final velocidades = <double>[];

  /// false: el celular no puede reproducir el mp3.
  bool puedeSonar = true;

  /// true: queda hablando hasta [termina] (o hasta que la callan).
  bool despacio = false;
  Completer<void>? _fin;

  bool get hablando => _fin != null;

  Future<void> _hablar(double velocidad) async {
    velocidades.add(velocidad);
    if (!despacio) return;
    final fin = _fin = Completer<void>();
    await fin.future;
  }

  void termina() {
    final fin = _fin;
    _fin = null;
    fin?.complete();
  }

  @override
  Future<void> decir(String texto, {double velocidad = 1}) {
    termina();
    dicho.add(texto);
    return _hablar(velocidad);
  }

  @override
  Future<bool> sonar(Uint8List mp3, {double velocidad = 1}) async {
    termina();
    if (!puedeSonar) return false;
    sonado.add(utf8.decode(mp3));
    await _hablar(velocidad);
    return true;
  }

  @override
  Future<void> callar() async => termina();
}

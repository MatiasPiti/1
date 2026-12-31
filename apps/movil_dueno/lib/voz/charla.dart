import 'dart:async';

import 'package:flutter/foundation.dart';

import '../api/cliente_api.dart';
import '../api/modelos_voz.dart';
import 'aparato.dart';

enum Momento { quieta, escuchando, pensando, hablando }

/// La voz propia del celular, en vez de una de las que tiene la PC.
const vozDelCelular = 'celular';

/// Cómo quiere Leo que le contesten. Se mira en cada respuesta: lo puede cambiar
/// en el medio de la charla.
class ComoHabla {
  const ComoHabla({this.enVozAlta = true, this.voz = 'elena', this.velocidad = 1});
  final bool enVozAlta;

  /// La de la PC que prefiere (`elena`, `tomas`), o [vozDelCelular]. Si la PC no
  /// tiene voces, habla el celular.
  final String voz;
  final double velocidad;
}

/// Una charla con Otter: escucha, le pregunta a la PC, muestra la respuesta y la
/// dice. Dura lo que dura la pantalla abierta. No sabe nada de widgets ni de
/// plugins, y no calcula nada: lo que se ve y lo que se dice lo arma la PC.
class CharlaVoz extends ChangeNotifier {
  CharlaVoz({required this._api, required Aparato aparato, required this._como})
      : _oido = aparato.oido,
        _boca = aparato.boca;

  /// Se pide en cada pregunta: al volver a poner el PIN el cliente es otro.
  final ClienteApi Function() _api;
  final Oido _oido;
  final Boca _boca;
  final ComoHabla Function() _como;

  /// Cuántas veces seguidas vuelve a escuchar sola después de "no te entendí". Con
  /// ruido en el local, sin esto se quedaría preguntando para siempre. Cuando la
  /// PC pregunta cuál es, no hay tope: que pregunte las veces que haga falta.
  static const _maximoSinEntender = 2;

  /// Entre que termina de hablar y vuelve a escuchar, para no oírse a sí misma.
  static const _respiro = Duration(milliseconds: 250);

  static const _sinConexion = 'No me pude comunicar con la PC del local.';
  static const _noSePudo = 'No te pude contestar. En la pantalla dice por qué.';

  Momento momento = Momento.quieta;

  /// El micrófono ya está abierto (antes, Android puede estar pidiendo permiso).
  bool oye = false;

  /// Lo que se va entendiendo mientras Leo habla.
  String parcial = '';

  /// Qué tan fuerte habla, de 0 a 1. Aparte: cambia muchas veces por segundo.
  final ValueNotifier<double> nivel = ValueNotifier(0);

  /// Lo último que preguntó, como lo entendió el celular.
  String pregunta = '';
  RespuestaVoz? respuesta;

  /// Por qué no se pudo, para mostrarlo.
  String? problema;

  /// La PC tiene una versión que todavía no contesta por voz.
  bool pcVieja = false;

  Map<String, dynamic>? _contexto;
  Future<RespuestaVoz> Function(ClienteApi)? _pedido;
  bool _hablada = true;
  int _sinEntender = 0;

  /// Cada cosa que arranca Leo es un turno: lo que llegue tarde de uno anterior
  /// (una respuesta que canceló) se ignora.
  int _turno = 0;
  bool _cerrada = false;

  bool _vale(int turno) => turno == _turno && !_cerrada;

  int _turnoNuevo() {
    _turno++;
    _oido.cortar();
    unawaited(_boca.callar());
    oye = false;
    parcial = '';
    nivel.value = 0;
    problema = null;
    return _turno;
  }

  void _pasar(Momento m) {
    momento = m;
    if (m != Momento.escuchando) oye = false;
    notifyListeners();
  }

  /// Leo tocó el micrófono. Si estaba hablando, se calla y escucha.
  Future<void> escuchar() {
    _sinEntender = 0;
    return _escuchar(_turnoNuevo());
  }

  /// [sola]: abrió el micrófono ella, porque preguntó algo.
  Future<void> _escuchar(int turno, {bool sola = false}) async {
    parcial = '';
    nivel.value = 0;
    _pasar(Momento.escuchando);
    final e = await _oido.escuchar(
      alEmpezar: () {
        if (!_vale(turno)) return;
        oye = true;
        notifyListeners();
      },
      alEntender: (texto) {
        if (!_vale(turno)) return;
        parcial = texto;
        notifyListeners();
      },
      alNivel: (n) {
        if (_vale(turno)) nivel.value = n;
      },
    );
    if (!_vale(turno)) return;
    switch (e) {
      case Frase():
        _hablada = true;
        await _preguntar(turno, e.texto, e.otras);
      case Silencio():
        // Si preguntó ella y Leo no contesta, las opciones quedan a la vista.
        if (!sola) problema = 'No te escuché. Tocá el micrófono y preguntá.';
        _pasar(Momento.quieta);
      case Cortado():
        _pasar(Momento.quieta);
      case NoEscucha():
        problema = _porQueNoEscucha(e.porque);
        _pasar(Momento.quieta);
    }
  }

  static String _porQueNoEscucha(Impedimento porque) => switch (porque) {
        Impedimento.sinPermiso => 'Falta el permiso del micrófono. En los ajustes del celular: Aplicaciones, '
            'Panel Dueño, Permisos, Micrófono, Permitir. Mientras tanto podés escribir la pregunta.',
        Impedimento.sinReconocedor => 'Este celular no tiene con qué pasar la voz a texto. Se arregla instalando '
            '«Servicios de voz de Google» desde Play Store. Mientras tanto podés escribir la pregunta.',
        Impedimento.sinInternet =>
          'El celular no pudo pasar la voz a texto: fijate si tenés señal, o escribí la pregunta.',
        Impedimento.ocupado => 'El micrófono está ocupado. Probá de nuevo en un momento, o escribí la pregunta.',
        Impedimento.otro => 'No pude escuchar. Probá de nuevo, o escribí la pregunta.',
      };

  /// Ya terminó de hablar: que pregunte con lo que entendió hasta acá.
  void listo() => _oido.terminar();

  /// Deja lo que esté haciendo (escuchar, buscar o hablar).
  void parar() {
    _turnoNuevo();
    _pasar(Momento.quieta);
  }

  Future<void> _preguntar(int turno, String texto, [List<String> otras = const []]) {
    final contexto = _contexto;
    return _pedir(turno, texto, (api) => api.preguntarPorVoz(texto, otras: otras, contexto: contexto));
  }

  /// Escrita, no se contesta en voz alta: si no la dijo, por algo será (hay
  /// clientes adelante).
  Future<void> escribir(String texto) {
    _hablada = false;
    _sinEntender = 0;
    return _preguntar(_turnoNuevo(), texto);
  }

  /// Tocó cuál era en vez de decirlo.
  Future<void> elegir(OpcionVoz cual) {
    final contexto = _contexto;
    return _pedir(_turnoNuevo(), cual.nombre, (api) => api.elegirPorVoz(cual, contexto: contexto));
  }

  Future<void> noEraEse() {
    final contexto = _contexto, apodo = respuesta?.apodo?.id;
    return _pedir(_turnoNuevo(), 'No era ese', (api) => api.noEraEse(apodoId: apodo, contexto: contexto));
  }

  bool get puedeReintentar => problema != null && respuesta == null && _pedido != null;

  Future<void> reintentar() => _pedir(_turnoNuevo(), pregunta, _pedido!);

  Future<void> _pedir(int turno, String dicho, Future<RespuestaVoz> Function(ClienteApi) pedido) async {
    pregunta = dicho;
    respuesta = null;
    _pedido = pedido;
    _pasar(Momento.pensando);
    final RespuestaVoz r;
    try {
      r = await pedido(_api());
    } on ApiError catch (e) {
      if (_vale(turno)) await _fallo(turno, e);
      return;
    }
    if (!_vale(turno)) return;
    respuesta = r;
    _contexto = r.contexto;
    _sinEntender = r.estado == 'no_entendi' ? _sinEntender + 1 : 0;
    await _contestar(turno, r);
  }

  Future<void> _fallo(int turno, ApiError e) async {
    pcVieja = e.pcVieja;
    problema = e.mensaje;
    if (_hablada && _como().enVozAlta && !e.pcVieja && !e.sesionVencida) {
      _pasar(Momento.hablando);
      await _boca.decir(e.sinConexion ? _sinConexion : _noSePudo, velocidad: _como().velocidad);
      if (!_vale(turno)) return;
    }
    _pasar(Momento.quieta);
  }

  Future<void> _contestar(int turno, RespuestaVoz r) async {
    if (_hablada && _como().enVozAlta) {
      _pasar(Momento.hablando);
      await _decir(turno, r);
      if (!_vale(turno)) return;
      if (r.escuchar && _sinEntender <= _maximoSinEntender) {
        await Future<void>.delayed(_respiro);
        if (_vale(turno)) await _escuchar(turno, sola: true);
        return;
      }
    }
    _pasar(Momento.quieta);
  }

  /// Con la voz que eligió. Si la de la PC no llega, la del celular: la respuesta
  /// se dice igual.
  Future<void> _decir(int turno, RespuestaVoz r) async {
    final como = _como(), audio = r.audio;
    if (audio != null && como.voz != vozDelCelular) {
      Uint8List? mp3;
      try {
        mp3 = await _api().audioDeVoz(audio, como.voz);
      } on ApiError {
        // la dice el celular
      }
      if (!_vale(turno)) return;
      if (mp3 != null && await _boca.sonar(mp3, velocidad: como.velocidad)) return;
      if (!_vale(turno)) return;
    }
    await _boca.decir(r.decir, velocidad: como.velocidad);
  }

  /// La vuelve a decir, aunque esté en silencio: la está pidiendo.
  Future<void> repetir() async {
    final r = respuesta;
    if (r == null || r.decir.isEmpty) return;
    final turno = _turnoNuevo();
    _pasar(Momento.hablando);
    await _decir(turno, r);
    if (_vale(turno)) _pasar(Momento.quieta);
  }

  /// Leo cambió algo desde la respuesta: los números que mostraba ya no son esos.
  void actualizar(TarjetaVoz tarjeta) {
    respuesta = respuesta?.conTarjeta(tarjeta);
    if (!_cerrada) notifyListeners();
  }

  @override
  void dispose() {
    _cerrada = true;
    _oido.cortar();
    unawaited(_boca.callar());
    nivel.dispose();
    super.dispose();
  }
}

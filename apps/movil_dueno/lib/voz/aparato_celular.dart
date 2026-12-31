import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_recognition_error.dart';
import 'package:speech_to_text/speech_recognition_result.dart';
import 'package:speech_to_text/speech_to_text.dart';

import 'aparato.dart';

// El micrófono y la voz de verdad. Lo que avisan los plugins se traduce acá: el
// resto de la app solo conoce aparato.dart. Los plugins se crean recién al
// usarlos, así la app abre igual en un celular sin reconocimiento de voz.

Aparato aparatoDelCelular() => Aparato(oido: OidoDelCelular(), boca: BocaDelCelular());

/// Lo que se le manda a la PC además de la primera lectura.
const _otrasLecturas = 4;

class OidoDelCelular implements Oido {
  /// Lo más que se escucha. Android corta solo mucho antes: al segundo o dos de
  /// silencio, o a los cinco o seis si no habla nadie.
  static const _maximo = Duration(seconds: 25);

  /// Android avisa que dejó de escuchar un poco antes de decir qué entendió (o por
  /// qué no). Con algo ya entendido se espera menos: eso alcanza para preguntar.
  static const _esperaConAlgo = Duration(milliseconds: 1500);
  static const _esperaSinNada = Duration(seconds: 4);

  late final _motor = SpeechToText();
  _Escucha? _ahora;

  /// null: el idioma del celular (si no tiene el español de acá).
  String? _idioma = 'es_AR';

  @override
  Future<Escuchado> escuchar({
    required void Function() alEmpezar,
    required void Function(String parcial) alEntender,
    required void Function(double nivel) alNivel,
  }) async {
    cortar();
    final e = _ahora = _Escucha(alEmpezar, alEntender, alNivel);
    try {
      // La primera vez Android pregunta por el micrófono: se espera a Leo lo que tarde.
      final puede = await _motor.initialize(options: [SpeechToText.androidNoBluetooth]);
      if (!puede && !e.termino) e.terminar(const NoEscucha(Impedimento.sinPermiso));
      if (!e.termino) await _arrancar(e);
    } on PlatformException catch (error) {
      e.terminar(NoEscucha(error.code == 'recognizerNotAvailable' ? Impedimento.sinReconocedor : Impedimento.otro));
    } catch (_) {
      e.terminar(const NoEscucha(Impedimento.otro));
    }
    final r = await e.resultado;
    // Siempre se lo suelta, también si Android ya había cortado: el plugin deja
    // corriendo su propio reloj, y si se colgó el micrófono quedaría abierto. Si
    // ya empezó otra pregunta no, porque cortaría esa.
    if (_ahora == e) {
      _ahora = null;
      _soltar();
    }
    return r;
  }

  void _soltar() => unawaited(_motor.cancel().catchError((_) {}));

  Future<void> _arrancar(_Escucha e) async {
    _motor
      ..errorListener = ((error) => _error(e, error))
      ..statusListener = ((estado) => _estado(e, estado));
    // Pase lo que pase, en algún momento contesta.
    e
      ..esperar(_maximo + _esperaSinNada)
      ..abrio = false;
    await _motor.listen(
      onResult: (r) => _entendio(e, r),
      onSoundLevelChange: (db) {
        // Android informa de -2 (silencio) a 10 (hablando fuerte).
        if (!e.termino) e.alNivel(((db + 2) / 12).clamp(0, 1).toDouble());
      },
      listenOptions: SpeechListenOptions(
          listenMode: ListenMode.dictation, listenFor: _maximo, partialResults: true, localeId: _idioma),
    );
    // Android no lo abrió (creía que seguía escuchando): el plugin no avisa nada.
    if (!e.abrio) _error(e, SpeechRecognitionError('error_busy', true));
  }

  void _estado(_Escucha e, String estado) {
    if (e.termino) return;
    if (estado == SpeechToText.listeningStatus) {
      e.abrio = true;
      e.alEmpezar();
    } else {
      e.esperar(e.entendido == null ? _esperaSinNada : _esperaConAlgo);
    }
  }

  void _entendio(_Escucha e, SpeechRecognitionResult r) {
    if (e.termino) return;
    final lecturas = {
      for (final a in r.alternates)
        if (a.recognizedWords.trim().isNotEmpty) a.recognizedWords.trim(),
    }.toList();
    if (lecturas.isNotEmpty) {
      e.entendido = Frase(lecturas.first, lecturas.skip(1).take(_otrasLecturas).toList());
      e.alEntender(lecturas.first);
    }
    if (r.finalResult) e.conLoQueHay();
  }

  void _error(_Escucha e, SpeechRecognitionError error) {
    if (e.termino) return;
    final que = error.errorMsg;
    if (e.entendido != null) {
      e.conLoQueHay(); // se cortó al final: con lo que llegó a entender alcanza
    } else if (que.startsWith('error_language') && _idioma != null) {
      _idioma = null;
      _otraVez(e, Duration.zero);
    } else if ((que == 'error_busy' || que == 'error_client') && !e.reintento) {
      // Pasa al abrir el micrófono apenas se cerró: un instante después anda.
      e.reintento = true;
      _otraVez(e, const Duration(milliseconds: 400));
    } else {
      e.terminar(switch (que) {
        'error_no_match' || 'error_speech_timeout' => const Silencio(),
        'error_permission' => const NoEscucha(Impedimento.sinPermiso),
        'error_network' ||
        'error_network_timeout' ||
        'error_server' ||
        'error_server_disconnected' =>
          const NoEscucha(Impedimento.sinInternet),
        'error_busy' || 'error_audio_error' || 'error_too_many_requests' => const NoEscucha(Impedimento.ocupado),
        _ => const NoEscucha(Impedimento.otro),
      });
    }
  }

  Future<void> _otraVez(_Escucha e, Duration espera) async {
    try {
      _soltar();
      await Future<void>.delayed(espera);
      if (!e.termino) await _arrancar(e);
    } catch (_) {
      e.terminar(const NoEscucha(Impedimento.otro));
    }
  }

  @override
  void terminar() {
    final e = _ahora;
    if (e == null || e.termino) return;
    e.esperar(_esperaSinNada);
    unawaited(_motor.stop().catchError((_) {}));
  }

  @override
  void cortar() {
    final e = _ahora;
    _ahora = null;
    if (e == null || e.termino) return;
    e.terminar(const Cortado());
    _soltar();
  }
}

/// Una frase que se está escuchando. Contesta una sola vez.
class _Escucha {
  _Escucha(this.alEmpezar, this.alEntender, this.alNivel);
  final void Function() alEmpezar;
  final void Function(String) alEntender;
  final void Function(double) alNivel;

  final _fin = Completer<Escuchado>();
  Timer? _espera;
  Frase? entendido;
  bool abrio = false;
  bool reintento = false;

  bool get termino => _fin.isCompleted;
  Future<Escuchado> get resultado => _fin.future;

  void terminar(Escuchado r) {
    _espera?.cancel();
    if (!termino) _fin.complete(r);
  }

  void conLoQueHay() => terminar(entendido ?? const Silencio());

  void esperar(Duration cuanto) {
    _espera?.cancel();
    if (!termino) _espera = Timer(cuanto, conLoQueHay);
  }
}

class BocaDelCelular implements Boca {
  /// Los mp3 los hace sonar Sonido.kt.
  static const _sonido = MethodChannel('otter/sonido');

  FlutterTts? _motor;

  /// Lo que está diciendo. Se completa cuando termina, cuando la callan o cuando
  /// arranca otra cosa.
  Completer<void>? _ahora;

  @override
  Future<void> decir(String texto, {double velocidad = 1}) async {
    await callar();
    if (texto.trim().isEmpty) return;
    final fin = _ahora = Completer<void>();
    try {
      // Unas quince letras por segundo, y con lugar para que arranque: si el
      // celular no tiene voz o se cuelga, no puede quedar "hablando" para siempre.
      await _hablar(texto, velocidad, fin).timeout(Duration(seconds: 10 + texto.length ~/ (12 * velocidad)));
    } catch (_) {
      // Sin voz, la respuesta está igual en la pantalla.
      _terminar(fin);
    }
    if (_ahora == fin) _ahora = null;
  }

  Future<void> _hablar(String texto, double velocidad, Completer<void> fin) async {
    final motor = await _preparado();
    // El aviso de que la callaron no se usa: llega tarde, cuando ya puede estar
    // diciendo otra cosa. Callarla pasa siempre por [callar].
    motor
      ..setCompletionHandler(() => _terminar(fin))
      ..setErrorHandler((_) => _terminar(fin));
    await motor.setSpeechRate(0.5 * velocidad); // 0,5 es la velocidad normal del plugin
    if (fin.isCompleted) return;
    await motor.speak(texto, focus: true); // baja la música mientras habla
    await fin.future;
  }

  Future<FlutterTts> _preparado() async {
    final armado = _motor;
    if (armado != null) return armado;
    final motor = _motor = FlutterTts();
    final voz = mejorVoz(await motor.getVoices);
    voz == null ? await motor.setLanguage('es-US') : await motor.setVoice(voz);
    return motor;
  }

  void _terminar(Completer<void> fin) {
    if (!fin.isCompleted) fin.complete();
  }

  @override
  Future<bool> sonar(Uint8List mp3, {double velocidad = 1}) async {
    await callar();
    final fin = _ahora = Completer<void>();
    try {
      // 48 kbit por segundo: 6.000 bytes por cada segundo de voz.
      return await _sonido
              .invokeMethod<bool>('sonar', {'mp3': mp3, 'velocidad': velocidad})
              .timeout(Duration(seconds: 10 + mp3.length ~/ (6000 * velocidad))) ??
          false;
    } catch (_) {
      return false;
    } finally {
      if (_ahora == fin) _ahora = null;
    }
  }

  @override
  Future<void> callar() async {
    final fin = _ahora;
    if (fin == null) return;
    _ahora = null;
    _terminar(fin);
    try {
      await Future.wait([_sonido.invokeMethod<void>('callar'), ?_motor?.stop()]).timeout(const Duration(seconds: 1));
    } catch (_) {
      // nada que callar
    }
  }
}

/// La voz del celular que más se parece a como se habla acá. Google no trae una
/// argentina: antes que la de España va una de América.
Map<String, String>? mejorVoz(dynamic voces) {
  if (voces is! List) return null;
  const regiones = ['es-es', 'es', 'es-mx', 'es-us', 'es-ar'];
  const calidades = ['very low', 'low', 'normal', 'high', 'very high'];
  (int, int, int)? mejores;
  Map<String, String>? mejor;
  for (final v in voces.whereType<Map<dynamic, dynamic>>()) {
    final nombre = '${v['name']}';
    final idioma = '${v['locale']}'.replaceAll('_', '-');
    final region = idioma.toLowerCase();
    if (region != 'es' && !region.startsWith('es-')) continue;
    if ('${v['features']}'.contains('notInstalled')) continue;
    final puntos = (
      // de América y sin lugar propio en la lista (es-CO, es-CL...): antes que España
      regiones.contains(region) ? regiones.indexOf(region) : 1,
      // sin internet: contesta enseguida y anda con poca señal
      '${v['network_required']}' == '1' ? 0 : 1,
      calidades.indexOf('${v['quality']}'),
    );
    final antes = mejores;
    if (antes == null || _mas(puntos, antes)) {
      mejores = puntos;
      mejor = {'name': nombre, 'locale': idioma};
    }
  }
  return mejor;
}

bool _mas((int, int, int) a, (int, int, int) b) =>
    a.$1 != b.$1 ? a.$1 > b.$1 : (a.$2 != b.$2 ? a.$2 > b.$2 : a.$3 > b.$3);

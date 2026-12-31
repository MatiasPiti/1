// El micrófono y la voz de verdad, con los plugins de verdad y Android de mentira:
// se le contesta a cada canal lo mismo que contesta el código de Android de cada
// plugin (el orden de los avisos incluido), que es donde estas cosas fallan.

import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/voz/aparato.dart';
import 'package:panel_dueno/voz/aparato_celular.dart';
import 'package:speech_to_text/speech_to_text.dart';

const _canalOido = MethodChannel('plugin.csdcorp.com/speech_to_text');
const _canalVoz = MethodChannel('flutter_tts');
const _canalSonido = MethodChannel('otter/sonido');

TestDefaultBinaryMessenger get _mensajero => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

Future<void> _avisa(MethodChannel canal, String metodo, [Object? dato]) => _mensajero.handlePlatformMessage(
    canal.name, canal.codec.encodeMethodCall(MethodCall(metodo, dato)), (_) {});

/// Deja que vayan y vuelvan varios pedidos seguidos al plugin.
Future<void> _pasa(WidgetTester t) async {
  for (var i = 0; i < 6; i++) {
    await t.pump();
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('el oído', () {
    /// Lo que se le pidió al reconocedor: "initialize", "listen es_AR", "stop"...
    late List<String> pedidos;
    late Object? Function() alPedirPermiso;

    /// false: Android dice que no lo abrió y no manda ningún aviso.
    late bool abre;
    late OidoDelCelular oido;
    late List<String> pasos;
    late Future<Escuchado> escuchado;

    setUp(() {
      pedidos = [];
      pasos = [];
      alPedirPermiso = () => true;
      abre = true;
      oido = OidoDelCelular();
      _mensajero.setMockMethodCallHandler(_canalOido, (c) async {
        final datos = c.arguments;
        pedidos.add(c.method == 'listen' ? 'listen ${(datos as Map)['localeId']}' : c.method);
        switch (c.method) {
          case 'initialize':
            return alPedirPermiso();
          case 'listen':
            if (abre) await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'listening');
            return abre;
        }
        return true;
      });
    });

    tearDown(() => _mensajero.setMockMethodCallHandler(_canalOido, null));

    Future<void> escuchar(WidgetTester t) async {
      escuchado = oido.escuchar(
          alEmpezar: () => pasos.add('oye'),
          alEntender: (p) => pasos.add(p),
          alNivel: (n) => pasos.add('nivel ${n.toStringAsFixed(1)}'));
      await _pasa(t);
    }

    Future<void> resultado(List<String> lecturas, {required bool ultimo}) =>
        _avisa(_canalOido, SpeechToText.textRecognitionMethod, jsonEncode({
          'alternates': [for (final l in lecturas) {'recognizedWords': l, 'confidence': 0.9}],
          'resultType': ultimo ? 2 : 0,
        }));

    /// Como lo manda Android: primero que dejó de escuchar, y después por qué.
    Future<void> error(String cual, {bool huboParcial = false}) async {
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'notListening');
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, huboParcial ? 'done' : 'doneNoResult');
      await _avisa(_canalOido, SpeechToText.notifyErrorMethod, jsonEncode({'errorMsg': cual, 'permanent': true}));
    }

    testWidgets('devuelve la lectura final con las otras, sin repetir', (t) async {
      await escuchar(t);
      expect(pasos, ['oye']);
      await _avisa(_canalOido, SpeechToText.soundLevelChangeMethod, 4.0);
      await resultado(['a cuánto'], ultimo: false);
      await resultado(['a cuánto está la natura', 'cuánto está la natura', ' ', 'a cuánto está la natura', 'b', 'c', 'd', 'e'],
          ultimo: true);
      final f = await escuchado as Frase;
      expect(f.texto, 'a cuánto está la natura');
      expect(f.otras, ['cuánto está la natura', 'b', 'c', 'd']);
      expect(pasos, ['oye', 'nivel 0.5', 'a cuánto', 'a cuánto está la natura']);
      await t.pump();
      expect(pedidos, ['initialize', 'listen es_AR', 'cancel'], reason: 'al terminar suelta el micrófono');
    });

    testWidgets('si Android no manda el final, alcanza con lo último que entendió', (t) async {
      await escuchar(t);
      await resultado(['a cuánto está la natura'], ultimo: false);
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'notListening');
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'done');
      await t.pump(const Duration(seconds: 2));
      expect((await escuchado as Frase).texto, 'a cuánto está la natura');
    });

    for (final cual in ['error_no_match', 'error_speech_timeout']) {
      testWidgets('si no habla nadie es silencio, no una falla ($cual)', (t) async {
        await escuchar(t);
        await error(cual);
        expect(await escuchado, isA<Silencio>());
      });
    }

    testWidgets('un corte después de haber entendido algo no pierde la pregunta', (t) async {
      await escuchar(t);
      await resultado(['cuánto vendí hoy'], ultimo: false);
      await error('error_network', huboParcial: true);
      expect((await escuchado as Frase).texto, 'cuánto vendí hoy');
    });

    for (final (cual, porque) in [
      ('error_network', Impedimento.sinInternet),
      ('error_server', Impedimento.sinInternet),
      ('error_permission', Impedimento.sinPermiso),
      ('error_too_many_requests', Impedimento.ocupado),
      ('error_unknown (99)', Impedimento.otro),
    ]) {
      testWidgets('$cual: ${porque.name}', (t) async {
        await escuchar(t);
        await error(cual);
        expect((await escuchado as NoEscucha).porque, porque);
      });
    }

    testWidgets('micrófono recién cerrado: prueba una vez más antes de darse por vencido', (t) async {
      await escuchar(t);
      await error('error_busy');
      await t.pump(const Duration(milliseconds: 500));
      expect(pedidos.where((p) => p.startsWith('listen')), hasLength(2));
      await resultado(['hola'], ultimo: true);
      expect((await escuchado as Frase).texto, 'hola');
    });

    testWidgets('si sigue ocupado, lo dice', (t) async {
      await escuchar(t);
      await error('error_busy');
      await t.pump(const Duration(milliseconds: 500));
      await error('error_busy');
      expect((await escuchado as NoEscucha).porque, Impedimento.ocupado);
    });

    testWidgets('si Android no lo abre y no avisa nada, tampoco queda esperando', (t) async {
      abre = false;
      await escuchar(t);
      await t.pump(const Duration(milliseconds: 500));
      expect((await escuchado as NoEscucha).porque, Impedimento.ocupado);
      expect(pedidos.where((p) => p.startsWith('listen')), hasLength(2));
    });

    testWidgets('sin el español de acá usa el idioma del celular, y se lo acuerda', (t) async {
      await escuchar(t);
      await error('error_language_not_supported');
      await t.pump(const Duration(milliseconds: 10));
      await resultado(['hola'], ultimo: true);
      expect(await escuchado, isA<Frase>());
      await escuchar(t);
      await resultado(['chau'], ultimo: true);
      await escuchado;
      expect(pedidos.where((p) => p.startsWith('listen')), ['listen es_AR', 'listen null', 'listen null']);
    });

    testWidgets('«listo» sin que haya entendido nada: espera un poco y es silencio', (t) async {
      await escuchar(t);
      oido.terminar();
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'notListening');
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'doneNoResult');
      await t.pump(const Duration(seconds: 5));
      expect(await escuchado, isA<Silencio>());
      expect(pedidos, contains('stop'));
    });

    testWidgets('«listo» con una frase corta que llega recién al final', (t) async {
      await escuchar(t);
      oido.terminar();
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'notListening');
      await _avisa(_canalOido, SpeechToText.notifyStatusMethod, 'doneNoResult');
      await t.pump(const Duration(seconds: 1));
      await resultado(['coca'], ultimo: true);
      expect((await escuchado as Frase).texto, 'coca');
    });

    testWidgets('si Android se queda mudo, igual contesta', (t) async {
      await escuchar(t);
      await t.pump(const Duration(seconds: 40));
      expect(await escuchado, isA<Silencio>());
      await t.pump();
      expect(pedidos.last, 'cancel', reason: 'no deja el micrófono abierto');
    });

    testWidgets('cortar contesta enseguida y le avisa a Android', (t) async {
      await escuchar(t);
      oido.cortar();
      expect(await escuchado, isA<Cortado>());
      await t.pump();
      expect(pedidos.last, 'cancel');
      // lo que llegue tarde no molesta
      await resultado(['tarde'], ultimo: true);
      expect(pasos, ['oye']);
      await t.pump(const Duration(seconds: 5));
    });

    testWidgets('otra pregunta corta la anterior', (t) async {
      await escuchar(t);
      final primera = escuchado;
      await escuchar(t);
      expect(await primera, isA<Cortado>());
      await resultado(['la segunda'], ultimo: true);
      expect((await escuchado as Frase).texto, 'la segunda');
    });
  });

  group('la voz del celular', () {
    late List<String> pedidos;
    late Object? voces;
    late BocaDelCelular boca;

    setUp(() {
      pedidos = [];
      voces = [
        {'name': 'es-es-x-eea-local', 'locale': 'es-ES', 'quality': 'high', 'network_required': '0', 'features': ''},
        {'name': 'es-us-x-sfb-local', 'locale': 'es-US', 'quality': 'high', 'network_required': '0', 'features': ''},
      ];
      boca = BocaDelCelular();
      _mensajero.setMockMethodCallHandler(_canalVoz, (c) async {
        final d = c.arguments;
        pedidos.add(switch (c.method) {
          'speak' => 'dice ${d is Map ? d['text'] : d}', // en Android, un mapa
          'setVoice' => 'voz ${(d as Map)['name']}',
          'setSpeechRate' => 'velocidad $d',
          _ => c.method,
        });
        return c.method == 'getVoices' ? voces : 1;
      });
      _mensajero.setMockMethodCallHandler(_canalSonido, (c) async {
        pedidos.add('sonido ${c.method}');
        return null;
      });
    });

    tearDown(() {
      _mensajero.setMockMethodCallHandler(_canalVoz, null);
      _mensajero.setMockMethodCallHandler(_canalSonido, null);
    });

    testWidgets('elige la voz una vez, y espera a que termine de hablar', (t) async {
      var termino = 0;
      unawaited(boca.decir('hola').then((_) => termino++));
      await _pasa(t);
      expect(pedidos, ['getVoices', 'voz es-us-x-sfb-local', 'velocidad 0.5', 'dice hola']);
      expect(termino, 0);
      await _avisa(_canalVoz, 'speak.onComplete');
      await _pasa(t);
      expect(termino, 1);
      pedidos.clear();
      unawaited(boca.decir('chau', velocidad: 1.2).then((_) => termino++));
      await _pasa(t);
      expect(pedidos, ['velocidad 0.6', 'dice chau']);
      await _avisa(_canalVoz, 'speak.onComplete');
      await _pasa(t);
      expect(termino, 2);
    });

    testWidgets('callarla termina enseguida; el aviso tardío no corta lo que sigue', (t) async {
      var primera = false, segunda = false;
      unawaited(boca.decir('uno').then((_) => primera = true));
      await _pasa(t);
      unawaited(boca.callar());
      await _pasa(t);
      expect(primera, isTrue);
      expect(pedidos, contains('stop'));
      unawaited(boca.decir('dos').then((_) => segunda = true));
      await _pasa(t);
      await _avisa(_canalVoz, 'speak.onCancel'); // el de «uno», que Android manda tarde
      await _pasa(t);
      expect(segunda, isFalse, reason: 'sigue diciendo «dos»');
      await _avisa(_canalVoz, 'speak.onComplete');
      await _pasa(t);
      expect(segunda, isTrue);
    });

    testWidgets('si el celular no tiene voz, no se queda hablando para siempre', (t) async {
      voces = null;
      var termino = false;
      unawaited(boca.decir('hola').then((_) => termino = true));
      await _pasa(t);
      expect(pedidos, contains('setLanguage'));
      await t.pump(const Duration(seconds: 15));
      expect(termino, isTrue);
    });

    testWidgets('un error del motor termina la frase', (t) async {
      var termino = false;
      unawaited(boca.decir('hola').then((_) => termino = true));
      await _pasa(t);
      await _avisa(_canalVoz, 'speak.onError', 'Error from TextToSpeech (speak) - -8');
      await _pasa(t);
      expect(termino, isTrue);
    });

    group('el mp3', () {
      final mp3 = Uint8List.fromList([1, 2, 3]);

      testWidgets('avisa si sonó o no', (t) async {
        Object? contesta = true;
        MethodCall? pedido;
        _mensajero.setMockMethodCallHandler(_canalSonido, (c) async {
          if (c.method == 'sonar') pedido = c;
          return contesta;
        });
        expect(await boca.sonar(mp3, velocidad: 0.85), isTrue);
        expect(pedido!.arguments, {'mp3': mp3, 'velocidad': 0.85});
        contesta = false;
        expect(await boca.sonar(mp3), isFalse);
      });

      testWidgets('con un Android que no lo sabe hacer sonar, false', (t) async {
        _mensajero.setMockMethodCallHandler(_canalSonido, (c) async => throw PlatformException(code: 'x'));
        expect(await boca.sonar(mp3), isFalse);
      });

      testWidgets('si se cuelga, false: la dice el celular', (t) async {
        _mensajero.setMockMethodCallHandler(_canalSonido, (c) => Completer<Object?>().future);
        bool? sono;
        unawaited(boca.sonar(mp3).then((v) => sono = v));
        await t.pump(const Duration(seconds: 12));
        expect(sono, isFalse);
      });
    });
  });

  group('qué voz del celular se usa', () {
    Map<String, String> voz(String nombre, String idioma,
            {String calidad = 'high', String red = '0', String mas = ''}) =>
        {'name': nombre, 'locale': idioma, 'quality': calidad, 'network_required': red, 'features': mas};

    test('una argentina antes que cualquiera; si no, de América antes que de España', () {
      final esp = voz('esp', 'es-ES', calidad: 'very high'), usa = voz('usa', 'es-US', calidad: 'low');
      expect(mejorVoz([esp, usa])!['name'], 'usa');
      expect(mejorVoz([esp, usa, voz('arg', 'es_AR')]), {'name': 'arg', 'locale': 'es-AR'});
      expect(mejorVoz([esp, voz('col', 'es-CO')])!['name'], 'col');
      expect(mejorVoz([esp, voz('ing', 'en-US')])!['name'], 'esp');
    });

    test('entre las del mismo lugar, una que ande sin internet y la de mejor calidad', () {
      expect(
          mejorVoz([
            voz('red', 'es-US', calidad: 'very high', red: '1'),
            voz('baja', 'es-US', calidad: 'low'),
            voz('buena', 'es-US'),
            voz('sin bajar', 'es-US', calidad: 'very high', mas: 'notInstalled\tnetworkRetriesCount'),
          ])!['name'],
          'buena');
    });

    test('sin ninguna en español, null', () {
      expect(mejorVoz([voz('ing', 'en-US')]), isNull);
      expect(mejorVoz(null), isNull);
      expect(mejorVoz([]), isNull);
    });
  });
}

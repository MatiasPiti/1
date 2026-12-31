// La charla por voz sin pantalla ni plugins: qué hace cuando Leo habla, cuando la
// PC pregunta, cuando no se entiende nada y cuando algo falla. Lo que contesta la
// PC son las respuestas reales del fixture.

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/api/cliente_api.dart';
import 'package:panel_dueno/api/modelos_voz.dart';
import 'package:panel_dueno/voz/aparato.dart';
import 'package:panel_dueno/voz/charla.dart';

import 'aparato_falso.dart';
import 'servidor_falso.dart';

const _consulta = 'POST /api/voz/consulta';
const _elegir = 'POST /api/voz/elegir';

late ServidorFalso _pc;
late OidoFalso _oido;
late BocaFalsa _boca;
late ComoHabla _como;
late CharlaVoz _charla;

/// Con el reloj de mentira de testWidgets: las esperas no tardan de verdad.
void _prueba(String nombre, Future<void> Function(WidgetTester t) cuerpo) => testWidgets(nombre, (t) async {
      _pc = ServidorFalso();
      _oido = OidoFalso();
      _boca = BocaFalsa();
      _como = const ComoHabla();
      final api = _pc.crear(ServidorFalso.direccion)..token = ServidorFalso.token;
      _charla = CharlaVoz(api: () => api, aparato: Aparato(oido: _oido, boca: _boca), como: () => _como);
      var cerrada = false;
      addTearDown(() {
        if (!cerrada) _charla.dispose();
      });
      _cerrar = () {
        cerrada = true;
        _charla.dispose();
      };
      await cuerpo(t);
    });

late void Function() _cerrar;

/// Deja pasar lo que tarda la PC (nada) y el respiro antes de volver a escuchar.
Future<void> _pasa(WidgetTester t) => t.pump(const Duration(milliseconds: 300));

Future<void> _habla(WidgetTester t, String texto, [List<String> otras = const []]) async {
  if (!_oido.abierto) unawaited(_charla.escuchar());
  await t.pump();
  _oido.dice(texto, otras);
  await _pasa(t);
}

List<Map<String, dynamic>> _enviado(String ruta) =>
    [for (final c in _pc.cuerpos[ruta] ?? const []) c as Map<String, dynamic>];

void main() {
  _prueba('Leo pregunta: se muestra, se dice, y no vuelve a escuchar sola', (t) async {
    _pc.respuestasVoz.add(vozPrecio());
    await _habla(t, 'a cuánto está la natura de 475', ['cuánto está la natura de 475']);
    expect(_enviado(_consulta).single, {
      'texto': 'a cuánto está la natura de 475',
      'alternativas': ['cuánto está la natura de 475'],
      'contexto': null,
    });
    expect(_charla.pregunta, 'a cuánto está la natura de 475');
    expect(_charla.respuesta!.mostrar!.titulo, vozPrecio()['mostrar']['titulo']);
    expect(_boca.dicho, [vozPrecio()['decir']]);
    expect(_charla.momento, Momento.quieta);
    expect(_oido.veces, 1);
  });

  _prueba('«¿y el costo?» va con el contexto de la anterior, tal cual', (t) async {
    _pc.respuestasVoz.addAll([vozPrecio(), vozPrecio()]);
    await _habla(t, 'a cuánto está la natura de 475');
    await _habla(t, '¿y el costo?');
    expect(_enviado(_consulta).last['contexto'], vozPrecio()['contexto']);
  });

  _prueba('si la PC pregunta cuál, escucha sola recién cuando terminó de hablar', (t) async {
    _boca.despacio = true;
    _pc.respuestasVoz.addAll([vozCual(), vozConApodo()]);
    await _habla(t, 'a cuánto está la mayonesa natura');
    expect(_charla.momento, Momento.hablando);
    expect(_charla.respuesta!.opciones, hasLength(4), reason: 'las opciones se ven mientras las dice');
    expect(_oido.veces, 1, reason: 'si escuchara ahora, se oiría a sí misma');
    _boca.termina();
    await _pasa(t);
    expect(_charla.momento, Momento.escuchando);
    expect(_oido.veces, 2);
    expect(_charla.respuesta!.opciones, hasLength(4), reason: 'y siguen a la vista mientras contesta');
    _oido.dice('la grande');
    await _pasa(t);
    expect(_enviado(_consulta).last, {'texto': 'la grande', 'alternativas': [], 'contexto': vozCual()['contexto']});
    expect(_charla.respuesta!.apodo!.nuevo, isTrue);
  });

  _prueba('tocar una opción manda ese producto y corta el micrófono', (t) async {
    _pc.respuestasVoz.addAll([vozCual(), vozConApodo()]);
    await _habla(t, 'la mayonesa natura');
    expect(_oido.abierto, isTrue);
    final cual = _charla.respuesta!.opciones[2];
    unawaited(_charla.elegir(cual));
    await _pasa(t);
    expect(_oido.abierto, isFalse);
    expect(_enviado(_elegir).single, {'codigo': cual.codigo, 'contexto': vozCual()['contexto']});
    expect(_charla.pregunta, cual.detalle, reason: '«475 g» solo no dice de qué');
    expect(_boca.dicho, hasLength(2), reason: 'venía hablando: se contesta en voz alta');
  });

  _prueba('pregunta todas las veces que haga falta', (t) async {
    for (var i = 1; i <= 6; i++) {
      _pc.respuestasVoz.add(vozCual());
      await _habla(t, 'la natura');
      expect(_oido.abierto, isTrue, reason: 'vuelta $i');
    }
  });

  _prueba('con ruido (no entiende nada) no se queda preguntando para siempre', (t) async {
    await _habla(t, 'jsjs');
    expect(_oido.abierto, isTrue);
    await _habla(t, 'jsjs');
    expect(_oido.abierto, isTrue);
    await _habla(t, 'jsjs');
    expect(_oido.abierto, isFalse, reason: 'a la tercera seguida se queda callada');
    expect(_charla.momento, Momento.quieta);
    // y si Leo vuelve a tocar el micrófono, empieza de nuevo
    await _habla(t, 'jsjs');
    expect(_oido.abierto, isTrue);
  });

  _prueba('una respuesta en el medio borra la cuenta de las que no entendió', (t) async {
    await _habla(t, 'jsjs');
    await _habla(t, 'jsjs');
    _pc.respuestasVoz.add(vozCual());
    await _habla(t, 'la natura');
    await _habla(t, 'jsjs');
    expect(_oido.abierto, isTrue);
  });

  _prueba('si no dice nada, lo avisa y no le pregunta nada a la PC', (t) async {
    unawaited(_charla.escuchar());
    await t.pump();
    _oido.noDiceNada();
    await _pasa(t);
    expect(_charla.problema, contains('No te escuché'));
    expect(_charla.momento, Momento.quieta);
    expect(_enviado(_consulta), isEmpty);
    expect(_charla.puedeReintentar, isFalse);
  });

  _prueba('si le preguntó cuál y Leo no contesta, quedan las opciones sin retarlo', (t) async {
    _pc.respuestasVoz.add(vozCual());
    await _habla(t, 'la natura');
    _oido.noDiceNada();
    await _pasa(t);
    expect(_charla.problema, isNull);
    expect(_charla.respuesta!.opciones, hasLength(4));
    expect(_charla.momento, Momento.quieta);
  });

  _prueba('escrita no se dice en voz alta ni abre el micrófono', (t) async {
    _pc.respuestasVoz.add(vozCual());
    unawaited(_charla.escribir('la natura'));
    await _pasa(t);
    expect(_charla.respuesta!.opciones, hasLength(4));
    expect(_boca.dicho, isEmpty);
    expect(_oido.veces, 0);
    expect(_charla.momento, Momento.quieta);
  });

  _prueba('en silencio lo muestra, y no abre el micrófono sola', (t) async {
    _como = const ComoHabla(enVozAlta: false);
    _pc.respuestasVoz.add(vozCual());
    await _habla(t, 'la natura');
    expect(_charla.respuesta!.opciones, hasLength(4));
    expect(_boca.dicho, isEmpty);
    expect(_oido.veces, 1);
    // si lo pide, lo dice igual
    unawaited(_charla.repetir());
    await _pasa(t);
    expect(_boca.dicho, [vozCual()['decir']]);
    expect(_charla.momento, Momento.quieta);
  });

  _prueba('si cancela mientras busca, la respuesta que llega tarde se ignora', (t) async {
    final demora = Completer<void>();
    _pc
      ..demoraVoz = demora.future
      ..respuestasVoz.add(vozPrecio());
    await _habla(t, 'a cuánto está la natura');
    expect(_charla.momento, Momento.pensando);
    _charla.parar();
    demora.complete();
    await _pasa(t);
    expect(_charla.respuesta, isNull);
    expect(_boca.dicho, isEmpty);
    expect(_charla.momento, Momento.quieta);
  });

  _prueba('tocar el micrófono mientras habla la calla y escucha', (t) async {
    _boca.despacio = true;
    _pc.respuestasVoz.addAll([vozPrecio(), vozVentas()]);
    await _habla(t, 'a cuánto está la natura');
    expect(_boca.hablando, isTrue);
    unawaited(_charla.escuchar());
    await t.pump();
    expect(_boca.hablando, isFalse);
    expect(_charla.momento, Momento.escuchando);
    _oido.dice('cuánto vendí hoy');
    await _pasa(t);
    expect(_charla.respuesta!.abrir!.pantalla, 'ventas');
  });

  _prueba('sin señal: lo muestra, lo dice corto, y se puede preguntar de nuevo lo mismo', (t) async {
    _pc.respuestasVoz.add(vozPrecio());
    await _habla(t, 'a cuánto está la natura');
    _pc.sinSenal = true;
    await _habla(t, '¿y el costo?');
    expect(_charla.problema, contains('No se pudo conectar'));
    expect(_boca.dicho.last, 'No me pude comunicar con la PC del local.');
    expect(_charla.respuesta, isNull);
    expect(_charla.puedeReintentar, isTrue);
    _pc
      ..sinSenal = false
      ..respuestasVoz.add(vozPrecio());
    unawaited(_charla.reintentar());
    await _pasa(t);
    expect(_enviado(_consulta).last, _enviado(_consulta)[1], reason: 'la misma pregunta, con el mismo hilo');
    expect(_charla.problema, isNull);
    expect(_charla.respuesta, isNotNull);
  });

  _prueba('si la PC contesta con un error, no dice que no se pudo comunicar', (t) async {
    _pc.ocupada = true;
    await _habla(t, 'a cuánto está la natura');
    expect(_boca.dicho, ['No te pude contestar. En la pantalla dice por qué.']);
    expect(_charla.problema, isNotNull);
    expect(_charla.puedeReintentar, isTrue);
  });

  _prueba('con una PC que no conoce la voz lo dice la pantalla, no la voz', (t) async {
    _pc.contrato5 = false;
    await _habla(t, 'a cuánto está la natura');
    expect(_charla.pcVieja, isTrue);
    expect(_boca.dicho, isEmpty);
  });

  _prueba('«no era ese» manda el apodo con el que se equivocó', (t) async {
    _pc.respuestasVoz.addAll([vozConApodo(), vozCual()]);
    await _habla(t, 'la mayonesa natura grande');
    unawaited(_charla.noEraEse());
    await _pasa(t);
    expect(_enviado('POST /api/voz/no-era-ese').single,
        {'apodo_id': vozConApodo()['apodo']['id'], 'contexto': vozConApodo()['contexto']});
    expect(_charla.respuesta!.opciones, hasLength(4));
  });

  group('las voces de la PC', () {
    _prueba('suena la elegida, a la velocidad elegida', (t) async {
      _pc
        ..conMicrosoft = true
        ..respuestasVoz.add(vozPrecio());
      _como = const ComoHabla(voz: 'tomas', velocidad: 1.2);
      await _habla(t, 'a cuánto está la natura');
      expect(_boca.sonado, ['mp3 0a1b2c3d4e5f6071 tomas']);
      expect(_boca.velocidades, [1.2]);
      expect(_boca.dicho, isEmpty);
    });

    _prueba('si el celular no puede reproducirla, la dice él', (t) async {
      _pc
        ..conMicrosoft = true
        ..respuestasVoz.add(vozPrecio());
      _boca.puedeSonar = false;
      await _habla(t, 'a cuánto está la natura');
      expect(_boca.dicho, [vozPrecio()['decir']]);
    });

    _prueba('si Microsoft no contesta, también', (t) async {
      _pc
        ..conMicrosoft = true
        ..microsoftCaido = true
        ..respuestasVoz.add(vozPrecio());
      await _habla(t, 'a cuánto está la natura');
      expect(_boca.dicho, [vozPrecio()['decir']]);
      expect(_charla.problema, isNull, reason: 'la respuesta está: que falle la voz linda no es un problema');
    });

    _prueba('con la del celular elegida, no se la pide a la PC', (t) async {
      _pc
        ..conMicrosoft = true
        ..respuestasVoz.add(vozPrecio());
      _como = const ComoHabla(voz: vozDelCelular);
      await _habla(t, 'a cuánto está la natura');
      expect(_boca.dicho, [vozPrecio()['decir']]);
      expect(_pc.pedidos.where((p) => p.contains('/audio/')), isEmpty);
    });
  });

  for (final porque in Impedimento.values) {
    _prueba('si no puede escuchar (${porque.name}) dice por qué y se puede escribir', (t) async {
      unawaited(_charla.escuchar());
      await t.pump();
      _oido.falla(porque);
      await _pasa(t);
      expect(_charla.problema, contains('escribir la pregunta').or(contains('escribí la pregunta')));
      expect(_charla.momento, Momento.quieta);
      _pc.respuestasVoz.add(vozPrecio());
      unawaited(_charla.escribir('la natura'));
      await _pasa(t);
      expect(_charla.problema, isNull);
      expect(_charla.respuesta, isNotNull);
    });
  }

  _prueba('mientras Android pregunta por el permiso todavía no está escuchando', (t) async {
    _oido.conPermiso = false;
    unawaited(_charla.escuchar());
    await t.pump();
    expect([_charla.momento, _charla.oye], [Momento.escuchando, false]);
    _oido.permitir();
    expect(_charla.oye, isTrue);
  });

  _prueba('«listo» pregunta con lo que entendió hasta ahí', (t) async {
    _pc.respuestasVoz.add(vozPrecio());
    unawaited(_charla.escuchar());
    await t.pump();
    _oido.vaDiciendo('a cuánto está', nivel: 0.8);
    expect([_charla.parcial, _charla.nivel.value], ['a cuánto está', 0.8]);
    _charla.listo();
    await _pasa(t);
    expect(_enviado(_consulta).single['texto'], 'a cuánto está');
  });

  _prueba('cerrar la pantalla corta todo, y lo que llega después no rompe nada', (t) async {
    final demora = Completer<void>();
    _pc
      ..demoraVoz = demora.future
      ..respuestasVoz.add(vozPrecio());
    await _habla(t, 'a cuánto está la natura');
    _cerrar();
    demora.complete();
    await _pasa(t);
    expect(_boca.dicho, isEmpty);
  });

  _prueba('cerrar la pantalla mientras escucha apaga el micrófono', (t) async {
    unawaited(_charla.escuchar());
    await t.pump();
    _cerrar();
    expect(_oido.abierto, isFalse);
    await _pasa(t);
  });

  test('al volver a poner el PIN, la charla sigue con la sesión nueva', () async {
    final pc = ServidorFalso()..respuestasVoz.addAll([vozPrecio(), vozPrecio()]);
    ClienteApi api = pc.crear(ServidorFalso.direccion)..token = 'vencido';
    final charla = CharlaVoz(
        api: () => api, aparato: Aparato(oido: OidoFalso(), boca: BocaFalsa()), como: () => const ComoHabla());
    await charla.escribir('la natura');
    expect(charla.respuesta, isNull);
    api = pc.crear(ServidorFalso.direccion)..token = ServidorFalso.token;
    await charla.escribir('la natura');
    expect(charla.respuesta, isNotNull);
    charla.dispose();
  });

  test('la tarjeta que cambió Leo reemplaza a la de antes, sin lo que se decía', () async {
    final pc = ServidorFalso()..respuestasVoz.add(vozConApodo());
    final api = pc.crear(ServidorFalso.direccion)..token = ServidorFalso.token;
    final charla = CharlaVoz(
        api: () => api, aparato: Aparato(oido: OidoFalso(), boca: BocaFalsa()), como: () => const ComoHabla());
    await charla.escribir('la natura');
    charla.actualizar(const TarjetaVoz('NATURA MAYO 475G.', [RenglonVoz('Precio', r'$ 5.000')]));
    expect(charla.respuesta!.mostrar!.renglones.single.valor, r'$ 5.000');
    expect([charla.respuesta!.decir, charla.respuesta!.apodo], ['', null]);
    expect(charla.respuesta!.deUnProducto, isTrue);
    charla.dispose();
  });
}

extension on Matcher {
  Matcher or(Matcher otro) => anyOf(this, otro);
}

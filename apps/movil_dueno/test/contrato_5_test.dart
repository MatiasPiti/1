// El contrato de la API del celular, del lado de la app: lo que sumó el 5 (que
// Leo le pregunte por voz). Lo mismo que contrato_4_test.dart, contra
// test/fixtures/contrato_api_celular_v5.json, que escribe el backend.

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:panel_dueno/api/cliente_api.dart';
import 'package:panel_dueno/api/modelos_voz.dart';

import 'contrato_comun.dart';
import 'servidor_falso.dart' show fixture5;

void _verificarTarjeta(TarjetaVoz? t, dynamic j) {
  if (j == null) {
    expect(t, isNull);
    return;
  }
  expect([t!.titulo, t.subtitulo, t.nota], [j['titulo'], j['subtitulo'], j['nota']]);
  expect([for (final r in t.renglones) [r.etiqueta, r.valor, r.detalle, r.tono.name]],
      [for (final r in j['renglones'] as List) [r['etiqueta'], r['valor'], r['detalle'], r['tono']]]);
}

void _verificarRespuesta(RespuestaVoz r, Map<String, dynamic> j) {
  expect([r.estado, r.decir, r.leer, r.escuchar, r.contexto, r.audio],
      [j['estado'], j['decir'], j['leer'], j['escuchar'], j['contexto'], j['audio']]);
  expect(const ['respondida', 'pregunta', 'no_entendi', 'no_se'], contains(r.estado));
  _verificarTarjeta(r.mostrar, j['mostrar']);
  expect([for (final o in r.opciones) [o.texto, o.detalle, o.valor, o.codigo, o.filtro]],
      [for (final o in j['opciones'] as List) [o['texto'], o['detalle'], o['valor'], o['codigo'], o['filtro']]]);
  final apodo = j['apodo'], abrir = j['abrir'];
  expect(r.apodo == null ? null : {'id': r.apodo!.id, 'dicho': r.apodo!.dicho, 'nuevo': r.apodo!.nuevo}, apodo);
  expect(r.abrir == null ? null : [r.abrir!.pantalla, r.abrir!.codigo, r.abrir!.nombre],
      abrir == null ? null : [abrir['pantalla'], abrir['codigo'], abrir['nombre']]);
  expect(r.aviso, j['aviso']?['texto']);
  expect(r.deUnProducto, j['estado'] == 'respondida' && abrir?['pantalla'] == 'producto');
}

final Map<String, Caso> _casos = {
  'voz_respuesta': Caso((api) => api.preguntarPorVoz('¿a cuánto está la natura de 475?'),
      (r, j) => _verificarRespuesta(r! as RespuestaVoz, j as Map<String, dynamic>)),
  'voz_estado': Caso((api) => api.estadoDeLaVoz(), (r, j) {
    final e = r! as EstadoVoz;
    expect([e.iaCargada, e.consultasHoy, e.topeDiario, e.consultasMes, e.apodos],
        [j['ia']['cargada'], j['ia']['consultas_hoy'], j['ia']['tope_diario'], j['ia']['consultas_mes'], j['apodos']]);
    expect([for (final v in e.voces) {'id': v.id, 'nombre': v.nombre}], j['voces']);
  }),
  'voz_apodos': Caso((api) => api.apodos(), (r, j) {
    expect([for (final a in r! as List<ApodoGuardado>) [a.id, a.dicho, a.codigo, a.nombre, a.creadoEn]],
        [for (final a in j as List) [a['id'], a['dicho'], a['codigo'], a['nombre'], a['creado_en']]]);
  }),
  'voz_olvidar': Caso((api) async {
    await api.olvidarApodo(2);
    return null;
  }),
  'voz_audio_no_disponible': Caso((api) => api.audioDeVoz('muestra', 'elena')),
  'voz_audio_no_existe': Caso((api) => api.audioDeVoz('0123456789abcdef', 'elena')),
};

void main() {
  test('el fixture es el del contrato que habla la app, con la misma firma', () {
    expect(fixture5['contrato'], contratoApp);
    expect(fixture5['firma'], firmaApi);
  });

  // El "pedido" de estos ejemplos dice qué lleva cada campo, no un caso real (las
  // 19 respuestas son de 19 pedidos distintos): se mira aparte, abajo.
  final ejemplos = {
    for (final MapEntry(:key, :value) in (fixture5['ejemplos'] as Map<String, dynamic>).entries)
      key: {...value as Map<String, dynamic>}..remove('pedido'),
  };
  probarContrato({...fixture5, 'ejemplos': ejemplos}, _casos);

  group('lo que manda la app', () {
    late List<(String, Map<String, dynamic>)> pedidos;
    late ClienteApi api;
    final primera = (fixture5['ejemplos'] as Map)['voz_respuesta']['respuestas'][0] as Map<String, dynamic>;
    final contexto = primera['contexto'] as Map<String, dynamic>;

    setUp(() {
      pedidos = [];
      api = ClienteApi(
        servidor: '100.101.102.103',
        token: 'v2.token',
        client: MockClient((r) async {
          pedidos.add((r.url.path, jsonDecode(r.body) as Map<String, dynamic>));
          return http.Response.bytes(utf8.encode(jsonEncode(primera)), 200);
        }),
      );
    });

    Set<String> campos(Map<dynamic, dynamic> pedido) => {for (final k in pedido.keys) k as String};

    test('la pregunta lleva los campos del contrato, y el contexto tal cual', () async {
      await api.preguntarPorVoz('¿y el costo?', otras: ['y el costo', 'hielo costo'], contexto: contexto);
      final (ruta, cuerpo) = pedidos.single;
      expect(ruta, (fixture5['ejemplos'] as Map)['voz_respuesta']['ruta']);
      expect(campos(cuerpo), campos((fixture5['ejemplos'] as Map)['voz_respuesta']['pedido'] as Map));
      expect(cuerpo, {'texto': '¿y el costo?', 'alternativas': ['y el costo', 'hielo costo'], 'contexto': contexto});
    });

    test('elegir manda el producto o el filtro, nunca los dos', () async {
      await api.elegirPorVoz(const OpcionVoz('475 g', codigo: '2002'), contexto: contexto);
      await api.elegirPorVoz(const OpcionVoz('Mayonesas', filtro: 'Mayonesas'), contexto: contexto);
      expect([for (final (ruta, _) in pedidos) ruta], ['/api/voz/elegir', '/api/voz/elegir']);
      expect(pedidos[0].$2, {'codigo': '2002', 'contexto': contexto});
      expect(pedidos[1].$2, {'filtro': 'Mayonesas', 'contexto': contexto});
      final delContrato = campos((fixture5['misma_forma'] as Map)['/api/voz/elegir'] as Map);
      expect(delContrato.containsAll([...pedidos[0].$2.keys, ...pedidos[1].$2.keys]), isTrue);
    });

    test('«no era ese» manda el apodo para que lo olvide', () async {
      await api.noEraEse(apodoId: 3, contexto: contexto);
      final (ruta, cuerpo) = pedidos.single;
      expect(ruta, '/api/voz/no-era-ese');
      expect(cuerpo, {'apodo_id': 3, 'contexto': contexto});
      expect(campos(cuerpo), campos((fixture5['misma_forma'] as Map)[ruta] as Map));
    });
  });

  test('el mp3 llega como bytes, sin pasar por JSON', () async {
    http.Request? enviado;
    final api = ClienteApi(
      servidor: '100.101.102.103',
      token: 'v2.token',
      client: MockClient((r) async {
        enviado = r;
        return http.Response.bytes([0xFF, 0xFB, 0x64, 0x00], 200, headers: {'content-type': 'audio/mpeg'});
      }),
    );
    expect(await api.audioDeVoz('0a1b2c3d4e5f6071', 'tomas'), [0xFF, 0xFB, 0x64, 0x00]);
    expect(enviado!.url.toString(), 'http://100.101.102.103:8766/api/voz/audio/0a1b2c3d4e5f6071?voz=tomas');
    expect(enviado!.headers['Authorization'], 'Bearer v2.token');
  });

  test('una PC más nueva puede mandar algo que esta app no conoce, y se contesta igual', () {
    final j = jsonDecode(jsonEncode((fixture5['ejemplos'] as Map)['voz_respuesta']['respuestas'][0]))
        as Map<String, dynamic>;
    (j['mostrar']['renglones'] as List).first['tono'] = 'violeta';
    j['abrir'] = {'pantalla': 'marcianos'};
    j['algo_nuevo'] = 1;
    final r = RespuestaVoz.fromJson(j);
    expect(r.mostrar!.renglones.first.tono, TonoVoz.normal);
    expect(r.abrir!.pantalla, 'marcianos');
  });
}

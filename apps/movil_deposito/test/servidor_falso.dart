import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:otter_deposito/api/cliente.dart';

/// El contrato que escribe el backend (tests/test_contrato_deposito.py):
/// respuestas REALES de la API del depósito.
final Map<String, dynamic> fixture =
    jsonDecode(File('test/fixtures/contrato_deposito_v1.json').readAsStringSync()) as Map<String, dynamic>;

/// Copia (para poder modificarla) de la respuesta [i] del ejemplo [nombre].
dynamic ejemplo(String nombre, [int i = 0]) =>
    jsonDecode(jsonEncode(((fixture['ejemplos'] as Map)[nombre] as Map)['respuestas'][i]));

List<dynamic> ejemplos(String nombre) =>
    jsonDecode(jsonEncode(((fixture['ejemplos'] as Map)[nombre] as Map)['respuestas'])) as List<dynamic>;

http.Response respuesta(Object? cuerpo, [int status = 200]) => http.Response.bytes(
  utf8.encode(jsonEncode(cuerpo)),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

http.Response errorApi(int status, String codigo, String detalle, [Map<String, dynamic> extra = const {}]) =>
    respuesta({'detail': detalle, 'codigo': codigo, ...extra}, status);

const ipPc = '100.80.1.2';

/// Una PC de mentira: contesta con los ejemplos del contrato y anota cada
/// pedido. Cada prueba cambia lo que necesita en [rutas].
class ServidorFalso {
  ServidorFalso() {
    rutas.addAll({
      'GET /api/salud': (_) => respuesta(ejemplo('salud')),
      'GET /api/deposito/estado': (_) => respuesta(ejemplo('estado', 1)),
      'POST /api/deposito/auth/login': (_) => respuesta(ejemplo('login')),
      'GET /api/deposito/depositos': (_) => respuesta(ejemplo('depositos', 1)),
      'GET /api/deposito/depositos/1': (_) => respuesta(ejemplo('deposito')),
      'POST /api/deposito/depositos': (_) => respuesta(ejemplo('deposito_resumen')),
      'POST /api/deposito/depositos/1/movimiento': (_) => respuesta(ejemplo('resultado')),
      'POST /api/deposito/depositos/1/traspaso': (_) => respuesta(ejemplo('traspaso')),
      'GET /api/deposito/productos': (_) => respuesta(ejemplo('catalogo')),
      'GET /api/deposito/productos/7790001': (_) => respuesta(ejemplo('producto')),
      'GET /api/deposito/cambios-precio': (_) => respuesta(ejemplo('cambios')),
      'GET /api/deposito/cambios-precio/historial': (_) => respuesta(ejemplo('historial')),
      // Sin nada por vencer de entrada: el cartel de vencimientos no tapa las otras pruebas.
      'GET /api/deposito/vencimientos': (_) => respuesta(ejemplo('vencimientos', 0)),
      'POST /api/deposito/vencimientos': (_) => respuesta(ejemplo('vencimiento', 0)),
      'POST /api/deposito/vencimientos/1/resolver': (_) => respuesta(ejemplo('vencimiento', 5)),
    });
  }

  final rutas = <String, http.Response Function(http.Request)>{};
  final pedidos = <http.Request>[];

  /// Para simular un corte: cuántas veces seguidas tira la conexión antes de contestar.
  int cortes = 0;

  Future<http.Response> manejar(http.Request r) async {
    pedidos.add(r);
    if (cortes > 0) {
      cortes--;
      throw http.ClientException('se cortó');
    }
    final clave = '${r.method} ${r.url.path}';
    final ruta = rutas[clave];
    if (ruta == null) return errorApi(404, 'ruta_inexistente', 'Esa función no existe en la PC del local.');
    return ruta(r);
  }

  List<http.Request> de(String metodo, String camino) => [
    for (final p in pedidos)
      if (p.method == metodo && p.url.path == camino) p,
  ];

  ClienteDeposito cliente([String servidor = ipPc]) =>
      ClienteDeposito(servidor: servidor, client: MockClient(manejar), token: 'TOKEN-DE-PRUEBA');
}

Map<String, dynamic> cuerpoDe(http.Request r) => jsonDecode(r.body) as Map<String, dynamic>;

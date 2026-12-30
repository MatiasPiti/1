// Lo que comparten las dos pruebas del contrato (contrato_test.dart, lo del
// contrato 3, y contrato_4_test.dart, lo que sumó el 4): cómo se compara un
// modelo de la app con el JSON del fixture y la prueba de cada ejemplo.

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:panel_dueno/api/cliente_api.dart';
import 'package:panel_dueno/api/modelos.dart';

double? n(Object? v) => v == null ? null : (v as num).toDouble();

/// Cómo se llama cada endpoint desde la app, con los argumentos que producen
/// exactamente el "pedido" del ejemplo, y qué hay que mirar de lo parseado.
class Caso {
  Caso(this.llamar, [this.verificar]);
  final Future<Object?> Function(ClienteApi api) llamar;
  final void Function(Object? resultado, dynamic json)? verificar;
}

void verificarProducto(Producto p, Map<String, dynamic> j) {
  expect(p.codigo, j['codigo']);
  expect(p.nombre, j['nombre']);
  expect(p.marca, j['marca']);
  expect(p.proveedor, j['proveedor']);
  expect(p.categoria, j['categoria']);
  expect(p.subrubro, j['subrubro']);
  expect(p.stock, j['stock']);
  expect(p.stockMinimo, j['stock_minimo']);
  expect(p.stockMaximo, j['stock_maximo']);
  expect(p.umbralPropio, j['umbral_propio']);
  expect(p.precioVenta, n(j['precio_venta']));
  expect(p.precioEfectivo, n(j['precio_efectivo']));
  expect(p.precioCompra, n(j['precio_compra']));
  expect(p.costoSinIva, n(j['costo_sin_iva']));
  expect(p.margenGanancia, n(j['margen_ganancia']));
  expect(p.actualizadoEn, j['actualizado_en']);
  verificarOferta(p.oferta, j['oferta']);
}

void verificarOferta(Oferta? o, dynamic j) {
  if (j == null) {
    expect(o, isNull);
    return;
  }
  expect(o, isNotNull);
  expect(o!.id, j['id']);
  expect(o.tipoDescuento, j['tipo_descuento']);
  expect(o.valor, n(j['valor']));
  expect(o.descripcion, j['descripcion']);
  expect(o.fechaFin, j['fecha_fin']);
}

void verificarMovimiento(Movimiento m, Map<String, dynamic> j) {
  expect(m.fechaHora, j['fecha_hora']);
  expect(m.codigo, j['codigo']);
  expect(m.nombre, j['nombre'] ?? j['codigo'], reason: 'sin nombre se muestra el código');
  expect(m.tipo, j['tipo']);
  expect(m.cantidad, j['cantidad']);
  expect(m.stockResultante, j['stock_resultante']);
  expect(m.motivo, j['motivo']);
  expect(m.usuario, j['usuario']);
}

void verificarValores(ValoresPrecio v, Map<String, dynamic> j) {
  expect(v.costoSinIva, n(j['costo_sin_iva']));
  expect(v.precioCosto, n(j['precio_costo']));
  expect(v.margen, n(j['margen']));
  expect(v.precioFinal, n(j['precio_final']));
}

/// Las rutas de tipos_anulables ("productos[].oferta", "precios_guardar.antes.margen"…)
/// recorridas sobre el fixture: todos los valores que toma ese campo.
List<Object?> valoresDe(Map<String, dynamic> ejemplos, String ruta) {
  final partes = ruta.split('.');
  var actuales = <Object?>[
    for (final r in (ejemplos[partes.first.replaceAll('[]', '')] as Map)['respuestas'] as List)
      if (partes.first.endsWith('[]')) ...r as List else r,
  ];
  for (final parte in partes.skip(1)) {
    final clave = parte.replaceAll('[]', '');
    final siguientes = <Object?>[];
    for (final a in actuales) {
      if (a is! Map || !a.containsKey(clave)) continue;
      final v = a[clave];
      if (parte.endsWith('[]')) {
        siguientes.addAll(v as List);
      } else {
        siguientes.add(v);
      }
    }
    actuales = siguientes;
  }
  return actuales;
}

/// Pasa CADA variante de CADA respuesta del fixture por el cliente real. Para
/// cada ejemplo se mira que llame al mismo método y ruta, que mande el mismo
/// cuerpo que el "pedido", que el fromJson no lance, y que los campos que la
/// app usa tengan el valor del fixture.
void probarContrato(Map<String, dynamic> fixture, Map<String, Caso> casos) {
  final ejemplos = fixture['ejemplos'] as Map<String, dynamic>;

  test('cada ejemplo del fixture tiene su caso acá, y al revés', () {
    expect(casos.keys.toSet(), ejemplos.keys.toSet(),
        reason: 'un endpoint nuevo en el fixture sin modelo en la app (o un caso viejo que ya no existe)');
  });

  test('los campos anulables aparecen llenos y en null, así la app parsea las dos formas', () {
    // los que en ese ejemplo no pueden venir llenos (el alta no tiene oferta):
    // los declara el backend, con su propia prueba
    final siempreNull = [...fixture['siempre_null'] as List? ?? const []];
    final anulables = [
      for (final k in (fixture['tipos_anulables'] as Map).keys)
        if (k != '...' && !siempreNull.contains(k)) k as String,
    ];
    expect(anulables, isNotEmpty);
    for (final ruta in anulables) {
      final valores = valoresDe(ejemplos, ruta);
      expect(valores.contains(null), isTrue, reason: '$ruta nunca aparece en null');
      expect(valores.any((v) => v != null), isTrue, reason: '$ruta nunca aparece lleno');
    }
  });

  for (final MapEntry(key: nombre, value: ej) in ejemplos.entries) {
    final e = ej as Map<String, dynamic>;
    final respuestas = e['respuestas'] as List;
    for (var i = 0; i < respuestas.length; i++) {
      test('$nombre (${e['metodo']} ${e['ruta']}, variante ${i + 1} de ${respuestas.length})', () async {
        final esperada = Uri.parse(e['ruta'] as String);
        http.BaseRequest? enviado;
        String? cuerpo;
        final api = ClienteApi(
          servidor: '100.101.102.103',
          token: 'v2.token',
          client: MockClient((r) async {
            enviado = r;
            cuerpo = r.body;
            return http.Response.bytes(utf8.encode(jsonEncode(respuestas[i])), e['status'] as int,
                headers: {'content-type': 'application/json; charset=utf-8'});
          }),
        );
        final caso = casos[nombre]!;
        final status = e['status'] as int;
        Object? resultado;
        ApiError? error;
        try {
          resultado = await caso.llamar(api);
        } on ApiError catch (x) {
          error = x;
        }

        // misma ruta, mismo método (y los mismos parámetros, si el ejemplo los fija)
        expect(enviado, isNotNull);
        expect(enviado!.method, e['metodo']);
        expect(enviado!.url.path, esperada.path);
        if (esperada.hasQuery) expect(enviado!.url.queryParameters, esperada.queryParameters);
        // y el mismo cuerpo que el "pedido" del ejemplo
        if (e.containsKey('pedido')) expect(jsonDecode(cuerpo!), e['pedido']);

        final json = respuestas[i];
        if (status >= 200 && status < 300) {
          expect(error, isNull, reason: 'una respuesta del contrato no puede romper el parseo: $error');
          caso.verificar?.call(resultado, json);
        } else {
          expect(error, isNotNull);
          expect(error!.status, status);
          expect(error.codigo, json['codigo']);
          expect(error.mensaje, json['detail']);
          expect(error.campo, json['campo']);
          expect(error.haceMin, json['hace_min']);
          expect(error.renglonesIguales, json['renglones_iguales']);
          expect(error.reintentarEnS, json['reintentar_en_s']);
          // 409 producto_existe: el producto que ya tiene ese código (o null si está dado de baja)
          if (json['producto'] == null) {
            expect(error.producto, isNull);
          } else {
            verificarProducto(error.producto!, json['producto'] as Map<String, dynamic>);
          }
          expect(error.incierto, isFalse, reason: 'la PC contestó: se sabe que no se aplicó');
        }
      });
    }
  }
}

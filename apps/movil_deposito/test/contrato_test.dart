// La app lee lo que la API contesta DE VERDAD: test/fixtures/contrato_deposito_v1.json
// lo escribe tests/test_contrato_deposito.py con respuestas reales, y la misma
// prueba de Python controla que la API no se aparte de él. Acá se parsea cada
// ejemplo con los modelos de la app: si un campo cambia de nombre o de tipo,
// falla acá y no en el celular del empleado.
import 'package:flutter_test/flutter_test.dart';
import 'package:otter_deposito/api/cliente.dart';
import 'package:otter_deposito/api/modelos.dart';
import 'package:otter_deposito/pantallas/vencimientos.dart';

import 'servidor_falso.dart';

void main() {
  test('el contrato es el de la API del celular, versión 1', () {
    expect(fixture['firma'], firmaApi);
    expect(fixture['version'], 1);
  });

  test('salud y estado', () {
    final s = Salud.fromJson(ejemplo('salud'));
    expect(s.servicio, firmaApi);
    expect(s.nombreLocal, isNotEmpty);
    final estados = [for (final e in ejemplos('estado')) EstadoDeposito.fromJson(e)];
    expect(estados.map((e) => e.motivo), ['pin_no_definido', null, 'acceso_quitado']);
    expect(estados[1].disponible, isTrue);
    expect(estados[0].detalle, contains('Leo'));
  });

  test('login', () {
    final s = Sesion.fromJson(ejemplo('login'));
    expect(s.token, isNotEmpty);
    expect(s.usuario, 'depósito');
    expect(s.expira.isAfter(DateTime.now()), isTrue);
    expect(s.nombreLocal, isNotEmpty);
  });

  test('depósitos: la lista, uno solo y su lista de productos', () {
    expect(ejemplos('depositos').first, isEmpty);
    final lista = [for (final d in ejemplos('depositos')[1]) Deposito.fromJson(d)];
    expect(lista.map((d) => d.nombre), ['Depósito Sur (ruta 33)', 'Galpón Norte']);
    final norte = lista.firstWhere((d) => d.nombre == 'Galpón Norte');
    expect(norte.unidades, greaterThan(0));
    expect(norte.productosConStock, lessThanOrEqualTo(norte.productos));

    final creados = [for (final d in ejemplos('deposito_resumen')) Deposito.fromJson(d)];
    expect(creados.first.repetida, isFalse);
    expect(creados.last.nombre, 'Depósito Sur (ruta 33)');

    final d = DepositoConLista.fromJson(ejemplo('deposito'));
    expect(d.deposito.id, norte.id);
    expect(d.lista, isNotEmpty);
    for (final p in d.lista) {
      expect(p.codigo, isNotEmpty);
      expect(p.precioVenta, greaterThan(0));
      expect(p.stockLocal, isNonNegative);
    }
  });

  test('resultados de sumar, repetir, corregir y dar de alta', () {
    final r = [for (final j in ejemplos('resultado')) Resultado.fromJson(j)];
    expect(r[0].cantidad, 24);
    expect(r[0].repetida, isFalse);
    expect(r[1].repetida, isTrue, reason: 'la misma operación mandada dos veces');
    expect(r[1].cantidad, 24, reason: 'repetir no suma de nuevo');
    expect(r[1].antes, isNull);
    final alta = r.firstWhere((x) => x.codigo == '7799001');
    expect(alta.cantidad, 48);
    expect(alta.stockLocal, 0);
  });

  test('traspasos: al local y a otro depósito', () {
    final t = [for (final j in ejemplos('traspaso')) Resultado.fromJson(j)];
    expect(t[0].destino!.alLocal, isTrue);
    expect(t[0].destino!.cantidad, t[0].stockLocal);
    expect(t[0].ventasPendientes, isNonNegative);
    expect(t[1].destino!.alLocal, isFalse);
    expect(t[1].destino!.nombre, 'Depósito Sur (ruta 33)');
    expect(t[1].destino!.cantidad, 10);
  });

  test('catálogo y "dónde hay": nunca costos', () {
    for (final j in ejemplo('catalogo') as List) {
      expect((j as Map).keys, isNot(contains('precio_compra')));
      final p = ProductoCatalogo.fromJson(j as Map<String, dynamic>);
      expect(p.codigo, isNotEmpty);
    }
    final s = StockProducto.fromJson(ejemplo('producto'));
    expect(s.porDeposito.map((d) => d.cantidad).fold<int>(0, (a, b) => a + b), s.totalDepositos);
    expect((ejemplo('producto') as Map).keys, isNot(contains('costo_sin_iva')));
    expect(ejemplo('valores'), isA<List>());
  });

  test('movimientos', () {
    final m = [for (final j in ejemplo('movimientos')) MovimientoDeposito.fromJson(j)];
    expect(m, isNotEmpty);
    expect(m.map((x) => x.tipo), contains('ENTRADA'));
    for (final x in m) {
      expect(x.descripcion, isNot(x.tipo), reason: 'cada tipo tiene su texto: ${x.tipo}');
    }
  });

  test('cambios de precio: sin cursor, con cambios y con la base restaurada', () {
    final c = [for (final j in ejemplos('cambios')) LoteCambios.fromJson(j)];
    expect(c[0].cambios, isEmpty);
    expect(c[1].total, 2);
    expect(c[1].subieron, 1);
    expect(c[1].bajaron, 1);
    final sube = c[1].cambios.first;
    expect(sube.subio, isTrue);
    expect(sube.despues, greaterThan(sube.antes));
    expect(sube.porcentaje, 10.0);
    expect(c[1].cambios.last.subio, isFalse);
    expect(c[2].reiniciado, isTrue);
    final h = [for (final j in ejemplo('historial')) CambioPrecio.fromJson(j)];
    expect(h.first.id, greaterThan(h.last.id), reason: 'el historial va del más nuevo al más viejo');
  });

  test('vencimientos: la vista, anotar (nuevo, repetido, junto) y resolver', () {
    final vistas = [for (final j in ejemplos('vencimientos')) VistaVencimientos.fromJson(j)];
    expect(vistas[0].lista, isEmpty);
    expect(vistas[0].diasAviso, 14, reason: 'si Leo no tocó nada, avisa 14 días antes');
    final avisar = vistas[1];
    expect(avisar.vencidos, 1);
    expect(avisar.porVencer, 1);
    expect(avisar.paraAvisar, 2);
    expect(avisar.pendientes, 3, reason: 'también lo de más adelante, que todavía no se avisa');
    expect(avisar.lista.map((v) => v.estado), ['vencido', 'por_vencer']);
    final cafe = avisar.lista.first;
    expect(cafe.vencido, isTrue);
    expect(cafe.diasRestantes, lessThan(0));
    expect(cafe.cantidad, isNull, reason: 'la cantidad es opcional');
    expect(cafe.depositoId, isNull, reason: 'sin depósito = en el local');
    final yerba = avisar.lista.last;
    expect(yerba.porVencer, isTrue);
    expect(yerba.deposito, 'Galpón Norte');
    expect(yerba.cantidad, 18);
    expect(yerba.dia, isNotNull);
    expect(vistas[2].lista.length, 3, reason: '«pendientes» trae todo lo anotado sin resolver');
    final resuelto = vistas[3].lista.single;
    expect(resuelto.resuelto, isTrue);
    expect(resuelto.resolucion, 'Se vendió o pasó al local');

    final v = [for (final j in ejemplos('vencimiento')) Vencimiento.fromJson(j)];
    expect([v[0].repetida, v[0].junto], [false, false]);
    expect(v[1].repetida, isTrue, reason: 'la misma operación mandada dos veces');
    expect(v[1].id, v[0].id);
    expect(v[2].junto, isTrue, reason: 'otra tanda con la misma fecha en el mismo depósito');
    expect(v[2].cantidad, 18);
    expect(v[4].estado, 'mas_adelante');
    expect(v[5].resuelto, isTrue);
    expect(motivosResolver, contains(v[5].resolucion));
    final codigos = [for (final e in ejemplos('error')) e['codigo']];
    expect(codigos, containsAll(['vencimiento_no_existe']));
  });

  test('cada error trae su texto y su código', () {
    final codigos = <String?>{};
    for (final e in ejemplos('error')) {
      expect(e['detail'], isA<String>());
      codigos.add(e['codigo'] as String?);
    }
    expect(
      codigos,
      containsAll([
        'pin_incorrecto',
        'sesion_invalida',
        'deposito_existe',
        'cantidad_cambio',
        'stock_insuficiente',
        'no_existe',
        'dato_invalido',
        'producto_existe',
        'deposito_con_mercaderia',
        'deposito_no_existe',
        'acceso_quitado',
      ]),
    );
    final existe = ejemplos('error').firstWhere((e) => e['codigo'] == 'producto_existe');
    final error = ApiError(
      existe['detail'] as String,
      codigo: 'producto_existe',
      extra: {'producto': existe['producto']},
    );
    expect(error.productoExistente!.codigo, isNotEmpty);
  });
}

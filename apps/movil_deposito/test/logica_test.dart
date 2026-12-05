// La lógica que no se ve: los avisos de precio (cuándo y cuántos) y el
// cargador del escáner (que reintentar tras un corte no sume dos veces).

import 'package:flutter_test/flutter_test.dart';
import 'package:otter_deposito/api/cliente.dart';
import 'package:otter_deposito/api/modelos.dart';
import 'package:otter_deposito/estado.dart';
import 'package:otter_deposito/pantallas/escanear.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'servidor_falso.dart';

Map<String, dynamic> lote({
  required List<Map<String, dynamic>> cambios,
  int ultimo = 10,
  int? total,
  bool hayMas = false,
  bool reiniciado = false,
}) => {
  'cambios': cambios,
  'ultimo_id': ultimo,
  'resumen': {
    'total': total ?? cambios.length,
    'subieron': cambios.where((c) => c['subio'] == true).length,
    'bajaron': cambios.where((c) => c['subio'] != true).length,
  },
  'hay_mas': hayMas,
  'reiniciado': reiniciado,
};

Map<String, dynamic> cambio(int id, {bool subio = true}) => {
  'id': id,
  'codigo': '779$id',
  'nombre': 'PRODUCTO $id',
  'antes': 1000.0,
  'despues': subio ? 1100.0 : 900.0,
  'diferencia': subio ? 100.0 : -100.0,
  'subio': subio,
  'porcentaje': subio ? 10.0 : -10.0,
  'fecha_hora': '2026-11-28T10:00:00.000',
};

void main() {
  group('avisos de precio', () {
    late ServidorFalso pc;
    late SharedPreferences prefs;
    late AvisosPrecio avisos;
    Map<String, dynamic> siguiente = lote(cambios: const []);

    setUp(() async {
      SharedPreferences.setMockInitialValues({});
      prefs = await SharedPreferences.getInstance();
      pc = ServidorFalso();
      pc.rutas['GET /api/deposito/cambios-precio'] = (_) => respuesta(siguiente);
      final cliente = pc.cliente();
      avisos = AvisosPrecio(prefs: prefs, cliente: () => cliente, intervalo: const Duration(hours: 1));
    });

    tearDown(() => avisos.dispose());

    test('la primera vez en el celular solo toma el punto de partida: no avisa lo viejo', () async {
      siguiente = lote(cambios: const [], ultimo: 57);
      await avisos.revisar();
      expect(avisos.cola, isEmpty);
      expect(pc.pedidos.single.url.queryParameters.containsKey('desde'), isFalse);
      siguiente = lote(cambios: [cambio(58)], ultimo: 58);
      await avisos.revisar();
      expect(pc.pedidos.last.url.queryParameters['desde'], '57');
      expect(avisos.cola.single.cambio!.nombre, 'PRODUCTO 58');
    });

    test('hasta 3 cambios, un aviso por cada uno; más, un solo resumen con subieron y bajaron', () async {
      siguiente = lote(cambios: const [], ultimo: 1);
      await avisos.revisar();
      siguiente = lote(cambios: [cambio(2), cambio(3, subio: false), cambio(4)], ultimo: 4);
      await avisos.revisar();
      expect(avisos.cola.map((a) => a.cambio!.id), [2, 3, 4]);
      avisos.descartarTodos();
      siguiente = lote(cambios: [cambio(5), cambio(6, subio: false)], ultimo: 1296, total: 1292, hayMas: true);
      await avisos.revisar();
      final resumen = avisos.cola.single;
      expect(resumen.cambio, isNull);
      expect(resumen.total, 1292);
      expect(
        prefs.getInt('avisos_cursor_http://$ipPc:8766'),
        1296,
        reason: 'el resumen cubre todos: se sigue desde el último',
      );
    });

    test('al volver a la app, lo que cambió mientras tanto sale como "mientras no estabas"', () async {
      siguiente = lote(cambios: const [], ultimo: 1);
      await avisos.revisar();
      siguiente = lote(cambios: [for (var i = 2; i < 12; i++) cambio(i)], ultimo: 11);
      avisos.iniciar();
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      expect(avisos.activo, isTrue);
      expect(avisos.cola.single.mientrasNoEstabas, isTrue);
      avisos.detener();
      expect(avisos.activo, isFalse);
    });

    test('si la PC restauró una copia (cursor adelantado), se reinicia el cursor sin avisar nada', () async {
      await prefs.setInt('avisos_cursor_http://$ipPc:8766', 900);
      siguiente = lote(cambios: const [], ultimo: 40, reiniciado: true);
      await avisos.revisar();
      expect(avisos.cola, isEmpty);
      expect(prefs.getInt('avisos_cursor_http://$ipPc:8766'), 40);
    });

    test('sin señal no pasa nada: el cursor no se mueve y se prueba en la vuelta siguiente', () async {
      await prefs.setInt('avisos_cursor_http://$ipPc:8766', 7);
      pc.cortes = 1;
      await avisos.revisar();
      expect(avisos.cola, isEmpty);
      expect(prefs.getInt('avisos_cursor_http://$ipPc:8766'), 7);
      siguiente = lote(cambios: [cambio(8)], ultimo: 8);
      await avisos.revisar();
      expect(avisos.cola.single.cambio!.id, 8);
    });
  });

  group('cargador del escáner', () {
    test('las lecturas van de a una y en orden', () async {
      final orden = <String>[];
      final enCurso = <String>[];
      final c = CargadorLecturas(
        enviar: (codigo, cantidad, op) async {
          enCurso.add(codigo);
          expect(enCurso.length, 1, reason: 'nunca dos a la vez');
          await Future<void>.delayed(const Duration(milliseconds: 5));
          orden.add(codigo);
          enCurso.remove(codigo);
          return resultado(codigo, 1);
        },
      );
      c.agregar('A');
      c.agregar('B');
      c.agregar('C');
      await esperarA(() => !c.ocupado);
      expect(orden, ['A', 'B', 'C']);
      expect(c.lecturas.map((l) => l.estado), everyElement(EstadoLectura.ok));
    });

    test('si se corta la señal reintenta solo, con LA MISMA operación (la PC no la suma dos veces)', () async {
      final operaciones = <String>[];
      var cortes = 2;
      final c = CargadorLecturas(
        espera: Duration.zero,
        enviar: (codigo, cantidad, op) async {
          operaciones.add(op);
          if (cortes-- > 0) throw ApiError('se cortó', incierto: true);
          return resultado(codigo, 5);
        },
      );
      final l = c.agregar('YERBA');
      await esperarA(() => !c.ocupado);
      expect(operaciones.length, 3);
      expect(operaciones.toSet().length, 1, reason: 'los tres intentos son la misma operación');
      expect(l.estado, EstadoLectura.ok);
    });

    test('si sigue sin señal queda "en duda" y Reintentar manda la MISMA operación', () async {
      final operaciones = <String>[];
      var sinSenal = true;
      final c = CargadorLecturas(
        espera: Duration.zero,
        reintentos: 1,
        enviar: (codigo, cantidad, op) async {
          operaciones.add(op);
          if (sinSenal) throw ApiError('se cortó', incierto: true);
          return resultado(codigo, 1);
        },
      );
      final l = c.agregar('COCA');
      await esperarA(() => !c.ocupado);
      expect(l.estado, EstadoLectura.incierto);
      sinSenal = false;
      c.reintentar(l);
      await esperarA(() => !c.ocupado);
      expect(l.estado, EstadoLectura.ok);
      expect(operaciones.toSet().length, 1);
    });

    test('un código que no está en el sistema queda para dar de alta; dos lecturas son dos operaciones', () async {
      final operaciones = <String>[];
      final c = CargadorLecturas(
        enviar: (codigo, cantidad, op) async {
          operaciones.add(op);
          if (codigo == 'NUEVO') throw ApiError('no existe', status: 404, codigo: 'no_existe');
          return resultado(codigo, 2);
        },
      );
      final nuevo = c.agregar('NUEVO');
      c.agregar('YERBA');
      c.agregar('YERBA');
      await esperarA(() => !c.ocupado);
      expect(nuevo.estado, EstadoLectura.noExiste);
      expect(operaciones.toSet().length, 3, reason: 'escanear dos veces el mismo producto SÍ son dos');
      expect(nuevo.precio, isNull);
      expect(c.lecturas.first.precio, 100.0, reason: 'lo cargado muestra su precio de venta');
    });
  });
}

Resultado resultado(String codigo, int cantidad) => Resultado.fromJson({
  'deposito_id': 1,
  'deposito': 'Galpón Norte',
  'codigo': codigo,
  'nombre': 'PRODUCTO $codigo',
  'precio_venta': 100.0,
  'antes': 0,
  'cantidad': cantidad,
  'stock_local': 0,
  'repetida': false,
});

Future<void> esperarA(bool Function() condicion) async {
  for (var i = 0; i < 200 && !condicion(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 5));
  }
  expect(condicion(), isTrue);
}

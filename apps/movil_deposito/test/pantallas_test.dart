// Las pantallas de verdad contra una PC de mentira (test/servidor_falso.dart,
// con las respuestas reales del contrato). Se mira lo que ve el empleado y lo
// que la app le manda a la PC.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:otter_deposito/api/cliente.dart';
import 'package:otter_deposito/api/modelos.dart';
import 'package:otter_deposito/estado.dart';
import 'package:otter_deposito/main.dart';
import 'package:otter_deposito/pantallas/alta.dart';
import 'package:otter_deposito/pantallas/vencimientos.dart';
import 'package:otter_deposito/widgets/aviso_precio.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'servidor_falso.dart';

final _operacionValida = RegExp(r'^[A-Za-z0-9-]{8,64}$');

/// Dentro de [dias] días, como lo escribe el empleado (dd/mm/aaaa) y como lo recibe la PC.
DateTime _dentroDe(int dias) {
  final f = DateTime.now().add(Duration(days: dias));
  return DateTime.utc(f.year, f.month, f.day);
}

void main() {
  setUpAll(() => initializeDateFormatting('es_AR'));

  late ServidorFalso pc;
  late SharedPreferences prefs;
  late SesionEstado sesion;

  Future<void> armar(WidgetTester tester, {bool conSesion = true}) async {
    SharedPreferences.setMockInitialValues({});
    prefs = await SharedPreferences.getInstance();
    pc = ServidorFalso();
    final almacen = AlmacenMemoria();
    if (conSesion) {
      almacen.datos.addAll({
        'servidor': 'http://$ipPc:8766',
        'token': 'TOKEN-DE-PRUEBA',
        'token_expira': '${DateTime.now().add(const Duration(days: 20)).millisecondsSinceEpoch ~/ 1000}',
        'nombre_local': 'El Galpón Del Nono (prueba)',
      });
    }
    sesion = SesionEstado(
      almacen: almacen,
      crearCliente: (s) => ClienteDeposito(servidor: s, client: MockClient(pc.manejar)),
    );
    await sesion.cargar();
    await tester.binding.setSurfaceSize(const Size(420, 900));
    await tester.pumpWidget(OtterDepositoApp(sesion: sesion, prefs: prefs, intervaloAvisos: const Duration(hours: 1)));
    await tester.pumpAndSettle();
  }

  Future<void> desarmar(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.binding.setSurfaceSize(null);
  }

  testWidgets('login: si la PC no tiene PIN del depósito, dice que lo define Leo (sin mandar el PIN)', (tester) async {
    await armar(tester, conSesion: false);
    pc.rutas['GET /api/deposito/estado'] = (_) => respuesta(ejemplo('estado', 0));
    await tester.enterText(find.byKey(const Key('campo_servidor')), ipPc);
    await tester.enterText(find.byKey(const Key('campo_pin')), '730591');
    await tester.tap(find.byKey(const Key('boton_ingresar')));
    await tester.pumpAndSettle();
    expect(find.textContaining('lo define Leo'), findsOneWidget);
    expect(pc.de('POST', '/api/deposito/auth/login'), isEmpty);
    await desarmar(tester);
  });

  testWidgets('login: una dirección que no es de Tailscale no sale a la red', (tester) async {
    await armar(tester, conSesion: false);
    await tester.enterText(find.byKey(const Key('campo_servidor')), '192.168.0.10');
    await tester.enterText(find.byKey(const Key('campo_pin')), '730591');
    await tester.tap(find.byKey(const Key('boton_ingresar')));
    await tester.pumpAndSettle();
    expect(find.text(mensajeNoTailscale), findsOneWidget);
    expect(pc.pedidos, isEmpty);
    await desarmar(tester);
  });

  testWidgets('login bien: lo primero es elegir a qué depósito se entra', (tester) async {
    await armar(tester, conSesion: false);
    await tester.enterText(find.byKey(const Key('campo_servidor')), ipPc);
    await tester.enterText(find.byKey(const Key('campo_pin')), '730591');
    await tester.tap(find.byKey(const Key('boton_ingresar')));
    await tester.pumpAndSettle();
    expect(find.text('¿A qué depósito entrás?'), findsOneWidget);
    expect(find.text('Galpón Norte'), findsOneWidget);
    expect(find.text('Depósito Sur (ruta 33)'), findsOneWidget);
    expect(cuerpoDe(pc.de('POST', '/api/deposito/auth/login').single)['pin'], '730591');
    await desarmar(tester);
  });

  testWidgets('crear un depósito manda el nombre con su número de operación', (tester) async {
    await armar(tester);
    await tester.tap(find.byKey(const Key('boton_nuevo_deposito')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_texto')), 'Galpón Oeste');
    await tester.tap(find.text('Crear'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/depositos').single);
    expect(cuerpo['nombre'], 'Galpón Oeste');
    expect(cuerpo['operacion'], matches(_operacionValida));
    await desarmar(tester);
  });

  testWidgets('adentro de un depósito se ve cada producto con lo que hay; "Llegaron más" suma', (tester) async {
    await armar(tester);
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    expect(find.text('Escanear lo que llegó'), findsOneWidget);
    expect(find.text('Yerba Mate 1kg'), findsOneWidget);
    expect(find.byKey(const ValueKey('cantidad_7790001')), findsOneWidget);
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Llegaron más'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_cantidad')), '12');
    await tester.tap(find.text('Sumar'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/depositos/1/movimiento').single);
    expect(cuerpo, containsPair('accion', 'sumar'));
    expect(cuerpo, containsPair('cantidad', 12));
    expect(cuerpo['codigo'], '7790001');
    expect(cuerpo['operacion'], matches(_operacionValida));
    await desarmar(tester);
  });

  testWidgets('adentro de un depósito cada producto muestra su precio de venta', (tester) async {
    await armar(tester);
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const ValueKey('precio_7790001'))).data, r'$ 3.500');
    expect(tester.widget<Text>(find.byKey(const ValueKey('precio_7790002'))).data, r'$ 4.300');
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    expect(find.text(r'$ 3.500 · hay 10 acá · 48 en el local'), findsOneWidget);
    await tester.tap(find.text('Precio y dónde hay'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const Key('precio_producto'))).data, r'$ 3.500');
    expect(find.text('Depósito Sur (ruta 33)'), findsOneWidget);
    expect(find.text('Escanear otro'), findsNothing, reason: 'acá no se vino escaneando');
    await desarmar(tester);
  });

  testWidgets('consultar precios: buscar muestra el precio, tocarlo lo abre grande, y no carga nada', (tester) async {
    await armar(tester);
    await tester.tap(find.byKey(const Key('boton_precios')));
    await tester.pumpAndSettle();
    expect(find.text('Escaneá o buscá un producto'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('campo_precio')), 'ga');
    await tester.pumpAndSettle();
    expect(pc.de('GET', '/api/deposito/productos').last.url.queryParameters['q'], 'ga');
    expect(tester.widget<Text>(find.byKey(const ValueKey('precio_7790004'))).data, r'$ 1.000');
    expect(
      tester.widget<Text>(find.byKey(const ValueKey('precio_7790007'))).data,
      'Sin precio',
      reason: r'un precio en 0 no se muestra como "$ 0"',
    );
    await tester.scrollUntilVisible(
      find.text('Yerba Mate 1kg'),
      200,
      scrollable: find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)).first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const Key('precio_producto'))).data, r'$ 3.500');
    await tester.tap(find.text('Cerrar'));
    await tester.pumpAndSettle();
    expect([for (final p in pc.pedidos) if (p.method != 'GET') p], isEmpty, reason: 'consultar no escribe nada');
    await desarmar(tester);
  });

  testWidgets('consultar precios: Enter con un código lo abre; uno que no está se avisa', (tester) async {
    await armar(tester);
    pc.rutas['GET /api/deposito/productos/999'] =
        (_) => errorApi(404, 'no_existe', "Producto con código '999' no existe o está inactivo");
    await tester.tap(find.byKey(const Key('boton_precios')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('campo_precio')), '7790001');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(find.byKey(const Key('precio_producto'))).data, r'$ 3.500');
    await tester.tap(find.text('Cerrar'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('campo_precio')), '999');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(find.text('El código 999 no está en el sistema.'), findsOneWidget);
    expect(find.byKey(const Key('precio_producto')), findsNothing);
    await desarmar(tester);
  });

  testWidgets('si se corta la señal, Reintentar manda la MISMA operación (no suma dos veces)', (tester) async {
    await armar(tester);
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Llegaron más'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_cantidad')), '6');
    pc.cortes = 1;
    await tester.tap(find.text('Sumar'));
    await tester.pumpAndSettle();
    expect(find.text('Se cortó la señal'), findsOneWidget);
    await tester.tap(find.text('Reintentar'));
    await tester.pumpAndSettle();
    final envios = pc.de('POST', '/api/deposito/depositos/1/movimiento');
    expect(envios.length, 2);
    expect(cuerpoDe(envios[0])['operacion'], cuerpoDe(envios[1])['operacion']);
    await desarmar(tester);
  });

  testWidgets('contar con una cantidad vieja en pantalla no pisa nada: avisa y recarga', (tester) async {
    await armar(tester);
    final conflicto = ejemplos('error').firstWhere((e) => e['codigo'] == 'cantidad_cambio') as Map<String, dynamic>;
    pc.rutas['POST /api/deposito/depositos/1/movimiento'] = (_) =>
        errorApi(409, 'cantidad_cambio', conflicto['detail'] as String, {'actual': conflicto['actual']});
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    final cargas = pc.de('GET', '/api/deposito/depositos/1').length;
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Contar: corregir la cantidad'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_cantidad')), '99');
    await tester.tap(find.text('Guardar'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/depositos/1/movimiento').single);
    expect(cuerpo['accion'], 'corregir');
    expect(cuerpo['esperado'], 10, reason: 'manda lo que el empleado estaba viendo');
    expect(find.textContaining('cambió mientras tanto'), findsOneWidget);
    expect(pc.de('GET', '/api/deposito/depositos/1').length, greaterThan(cargas));
    await desarmar(tester);
  });

  testWidgets('pasar al local manda el traspaso sin destino de depósito', (tester) async {
    await armar(tester);
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Pasar al local'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_cantidad')), '4');
    await tester.tap(find.text('Pasar'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/depositos/1/traspaso').single);
    expect(cuerpo['destino'], 'local');
    expect(cuerpo['cantidad'], 4);
    expect(find.textContaining('el local tiene'), findsOneWidget);
    await desarmar(tester);
  });

  testWidgets('el aviso de un cambio de precio dice qué producto, de cuánto a cuánto y si subió', (tester) async {
    await armar(tester);
    final avisos = tester.element(find.byType(CapaAvisos)).read<AvisosPrecio>();
    final lote = ejemplo('cambios', 1) as Map<String, dynamic>;
    pc.rutas['GET /api/deposito/cambios-precio'] = (_) => respuesta(lote);
    await avisos.revisar();
    await tester.pumpAndSettle();
    expect(find.byType(TarjetaAviso), findsOneWidget);
    expect(find.text('Fideos Guisero 500g'), findsOneWidget);
    expect(find.text(r'$ 3.000  →  $ 3.300'), findsOneWidget);
    expect(find.text('Subió 10 %'), findsOneWidget);
    expect(find.text('+1'), findsOneWidget, reason: 'detrás viene el del alfajor');
    await tester.tap(find.byKey(const ValueKey('cerrar_aviso')));
    await tester.pumpAndSettle();
    expect(find.text('Alfajor Triple'), findsOneWidget);
    expect(find.text('Bajó 10 %'), findsOneWidget);
    await tester.tap(find.byType(TarjetaAviso));
    await tester.pumpAndSettle();
    expect(find.text('Cambios de precio'), findsOneWidget, reason: 'tocar el aviso abre la lista');
    expect(find.byType(TarjetaAviso), findsNothing);
    await desarmar(tester);
  });

  testWidgets('con muchos cambios juntos hay UN aviso con cuántos subieron y bajaron', (tester) async {
    await armar(tester);
    final avisos = tester.element(find.byType(CapaAvisos)).read<AvisosPrecio>();
    final lote = ejemplo('cambios', 1) as Map<String, dynamic>;
    lote['resumen'] = {'total': 1292, 'subieron': 800, 'bajaron': 492};
    lote['hay_mas'] = true;
    pc.rutas['GET /api/deposito/cambios-precio'] = (_) => respuesta(lote);
    await avisos.revisar();
    await tester.pumpAndSettle();
    expect(find.text('Cambiaron 1.292 precios'), findsOneWidget);
    expect(find.text(' 800 subieron'), findsOneWidget);
    expect(find.text(' 492 bajaron'), findsOneWidget);
    expect(avisos.cola.length, 1);
    await desarmar(tester);
  });

  testWidgets('el aviso se va solo a los 10 segundos', (tester) async {
    await armar(tester);
    final avisos = tester.element(find.byType(CapaAvisos)).read<AvisosPrecio>();
    final lote = ejemplo('cambios', 1) as Map<String, dynamic>;
    lote['cambios'] = [(lote['cambios'] as List).first];
    lote['resumen'] = {'total': 1, 'subieron': 1, 'bajaron': 0};
    pc.rutas['GET /api/deposito/cambios-precio'] = (_) => respuesta(lote);
    await avisos.revisar();
    await tester.pumpAndSettle();
    expect(find.byType(TarjetaAviso), findsOneWidget);
    await tester.pump(duracionAviso + const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(find.byType(TarjetaAviso), findsNothing);
    await desarmar(tester);
  });

  testWidgets('con la sesión vencida vuelve al login y deja de preguntar por avisos', (tester) async {
    await armar(tester);
    final avisos = tester.element(find.byType(CapaAvisos)).read<AvisosPrecio>();
    expect(avisos.activo, isTrue, reason: 'con la app en pantalla, pregunta');
    pc.rutas['GET /api/deposito/depositos'] = (_) => errorApi(401, 'sesion_invalida', 'Sesión vencida o inválida.');
    await tester.drag(find.text('Galpón Norte'), const Offset(0, 300));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('campo_pin')), findsOneWidget);
    expect(avisos.activo, isFalse);
    await desarmar(tester);
  });

  // ------------------------------ vencimientos ------------------------------ //

  AvisosVencimiento avisosVencimiento(WidgetTester tester) =>
      tester.element(find.byType(CapaAvisos)).read<AvisosVencimiento>();

  Future<void> abrirVencimientos(WidgetTester tester) async {
    await tester.tap(find.byKey(const Key('boton_vencimientos')));
    await tester.pumpAndSettle();
  }

  testWidgets('el botón de vencimientos dice cuántos hay vencidos y por vencer, y abre la lista', (tester) async {
    await armar(tester);
    expect(find.text('Vencimientos'), findsOneWidget, reason: 'sin nada por vencer, sin números');
    final vista = ejemplo('vencimientos', 1) as Map<String, dynamic>;
    pc.rutas['GET /api/deposito/vencimientos'] = (_) => respuesta(vista);
    await avisosVencimiento(tester).revisar();
    await tester.pumpAndSettle();
    expect(find.text('Vencimientos · 1 vencido · 1 por vencer'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('cerrar_aviso_vencimiento')));
    await tester.pumpAndSettle();
    await abrirVencimientos(tester);
    expect(find.text('Avisa 14 días antes'), findsOneWidget);
    expect(find.text('Café Molido 500g'), findsOneWidget);
    final yerba = Vencimiento.fromJson((vista['lista'] as List).last as Map<String, dynamic>);
    expect(
      tester.widget<Text>(find.byKey(ValueKey('faltan_${yerba.id}'))).data,
      'Vence el ${fechaDe(yerba)} · Faltan ${yerba.diasRestantes} días',
    );
    expect(find.text('18 u. · Galpón Norte'), findsOneWidget);
    await desarmar(tester);
  });

  testWidgets('el cartel de vencimientos: si es uno dice cuál y cuándo; tocarlo abre la lista', (tester) async {
    await armar(tester);
    final vista = ejemplo('vencimientos', 1) as Map<String, dynamic>;
    final yerba = (vista['lista'] as List).last as Map<String, dynamic>;
    vista['lista'] = [yerba];
    pc.rutas['GET /api/deposito/vencimientos'] = (_) => respuesta(vista);
    await avisosVencimiento(tester).revisar();
    await tester.pumpAndSettle();
    expect(find.byType(TarjetaVencimientos), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const ValueKey('aviso_vence_cuando'))).data, 'Vence en ${yerba['dias_restantes']} días');
    expect(tester.widget<Text>(find.byKey(const ValueKey('aviso_vence_producto'))).data, 'Yerba Mate 1kg');
    await tester.tap(find.byType(TarjetaVencimientos));
    await tester.pumpAndSettle();
    expect(find.text('Para revisar'), findsOneWidget, reason: 'tocar el aviso abre la lista');
    expect(find.byType(TarjetaVencimientos), findsNothing);
    await avisosVencimiento(tester).revisar();
    await tester.pumpAndSettle();
    expect(find.byType(TarjetaVencimientos), findsNothing, reason: 'lo ya avisado no vuelve a salir');
    await desarmar(tester);
  });

  testWidgets('con un cambio de precio y un vencimiento a la vez, primero el precio y después el vencimiento', (tester) async {
    await armar(tester);
    final lote = ejemplo('cambios', 1) as Map<String, dynamic>;
    lote['cambios'] = [(lote['cambios'] as List).first];
    lote['resumen'] = {'total': 1, 'subieron': 1, 'bajaron': 0};
    pc.rutas['GET /api/deposito/cambios-precio'] = (_) => respuesta(lote);
    pc.rutas['GET /api/deposito/vencimientos'] = (_) => respuesta(ejemplo('vencimientos', 1));
    await tester.element(find.byType(CapaAvisos)).read<AvisosPrecio>().revisar();
    await avisosVencimiento(tester).revisar();
    await tester.pumpAndSettle();
    expect(find.byType(TarjetaAviso), findsOneWidget);
    expect(find.text('+1'), findsOneWidget, reason: 'detrás viene el de vencimientos');
    await tester.tap(find.byKey(const ValueKey('cerrar_aviso')));
    await tester.pumpAndSettle();
    expect(find.text('Vencimientos: 1 vencido y 1 por vencer'), findsOneWidget);
    await desarmar(tester);
  });

  testWidgets('dar por resuelto manda el motivo elegido', (tester) async {
    await armar(tester);
    pc.rutas['GET /api/deposito/vencimientos'] = (_) => respuesta(ejemplo('vencimientos', 1));
    await avisosVencimiento(tester).revisar();
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('cerrar_aviso_vencimiento')));
    await tester.pumpAndSettle();
    await abrirVencimientos(tester);
    await tester.tap(find.byKey(const ValueKey('vencimiento_1')));
    await tester.pumpAndSettle();
    expect(find.text('Ya lo resolví:'), findsOneWidget);
    await tester.tap(find.text('Se vendió o pasó al local'));
    await tester.pumpAndSettle();
    expect(cuerpoDe(pc.de('POST', '/api/deposito/vencimientos/1/resolver').single)['motivo'], 'Se vendió o pasó al local');
    expect(find.text('Yerba Mate 1kg: listo, no se avisa más'), findsOneWidget);
    await desarmar(tester);
  });

  testWidgets('anotar la fecha desde el producto manda código, fecha y depósito; una fecha mala no sale', (tester) async {
    await armar(tester);
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Anotar fecha de vencimiento'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_fecha')), '30/02/2027');
    await tester.tap(find.text('Anotar'));
    await tester.pumpAndSettle();
    expect(find.textContaining('no existe en el calendario'), findsOneWidget);
    expect(pc.de('POST', '/api/deposito/vencimientos'), isEmpty);
    final fecha = _dentroDe(20);
    await tester.enterText(find.byKey(const ValueKey('campo_fecha')), fechaCorta(fecha));
    await tester.pump();
    expect(find.text('${fechaCorta(fecha)} · Faltan 20 días'), findsOneWidget, reason: 'se ve cuánto falta antes de anotar');
    await tester.enterText(find.byKey(const ValueKey('campo_cantidad_vence')), '6');
    await tester.tap(find.text('Anotar'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/vencimientos').single);
    expect(cuerpo['codigo'], '7790001');
    expect(cuerpo['fecha'], fechaParaPc(fecha));
    expect(cuerpo['cantidad'], 6);
    expect(cuerpo['deposito_id'], 1);
    expect(cuerpo['operacion'], matches(_operacionValida));
    expect(find.text(textoAnotado(Vencimiento.fromJson(ejemplo('vencimiento', 0)))), findsOneWidget);
    await desarmar(tester);
  });

  testWidgets('después de "Llegaron más", el mensaje ofrece anotar cuándo vence lo que llegó', (tester) async {
    await armar(tester);
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yerba Mate 1kg'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Llegaron más'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_cantidad')), '12');
    await tester.tap(find.text('Sumar'));
    await tester.pumpAndSettle();
    expect(pc.de('POST', '/api/deposito/vencimientos'), isEmpty, reason: 'anotar la fecha es opcional');
    await tester.tap(find.text('Anotar vencimiento'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo_cantidad_vence'))).controller!.text, '12');
    await tester.enterText(find.byKey(const ValueKey('campo_fecha')), '03/2030');
    await tester.tap(find.text('Anotar'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/vencimientos').single);
    expect(cuerpo['fecha'], '2030-03-31', reason: 'solo mes y año: el último día del mes');
    expect(cuerpo['cantidad'], 12);
    expect(cuerpo['deposito_id'], 1);
    await desarmar(tester);
  });

  testWidgets('anotar desde la lista: se elige el producto y dónde está', (tester) async {
    await armar(tester);
    await abrirVencimientos(tester);
    expect(find.text('No hay nada por vencer'), findsOneWidget);
    await tester.tap(find.byKey(const Key('boton_anotar_vencimiento')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('campo_elegir_producto')), '7790001');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(find.text('Yerba Mate 1kg'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('campo_lugar')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Galpón Norte').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo_fecha')), fechaCorta(_dentroDe(5)));
    await tester.tap(find.text('Anotar'));
    await tester.pumpAndSettle();
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/vencimientos').single);
    expect(cuerpo['codigo'], '7790001');
    expect(cuerpo['deposito_id'], 1);
    expect(cuerpo.containsKey('cantidad'), isFalse, reason: 'la cantidad es opcional');
    await desarmar(tester);
  });

  testWidgets('dar de alta con la fecha de vencimiento la anota con lo que llegó', (tester) async {
    await armar(tester);
    final alta = ejemplos('resultado').firstWhere((r) => r['codigo'] == '7799001');
    pc.rutas['POST /api/deposito/depositos/1/alta'] = (_) => respuesta(alta);
    tester.state<NavigatorState>(find.byType(Navigator).first).push(
      MaterialPageRoute<void>(
        builder: (_) => const PantallaAlta(depositoId: 1, nombreDeposito: 'Galpón Norte', codigo: '7799001'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('alta_nombre')), 'GALLETITAS DEL DEPOSITO');
    await tester.enterText(find.byKey(const Key('alta_precio')), '1500');
    await tester.enterText(find.byKey(const Key('alta_cantidad')), '48');
    await tester.enterText(find.byKey(const Key('alta_vence')), '31/02/2030');
    await tester.ensureVisible(find.byKey(const Key('alta_guardar')));
    await tester.tap(find.byKey(const Key('alta_guardar')));
    await tester.pumpAndSettle();
    expect(find.textContaining('no existe en el calendario'), findsOneWidget);
    expect(pc.de('POST', '/api/deposito/depositos/1/alta'), isEmpty, reason: 'con la fecha mal no se da de alta');
    final fecha = _dentroDe(90);
    await tester.enterText(find.byKey(const Key('alta_vence')), fechaCorta(fecha));
    await tester.ensureVisible(find.byKey(const Key('alta_guardar')));
    await tester.tap(find.byKey(const Key('alta_guardar')));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Dar de alta').last);
    await tester.pumpAndSettle();
    expect(pc.de('POST', '/api/deposito/depositos/1/alta'), hasLength(1));
    final cuerpo = cuerpoDe(pc.de('POST', '/api/deposito/vencimientos').single);
    expect(cuerpo['codigo'], '7799001');
    expect(cuerpo['fecha'], fechaParaPc(fecha));
    expect(cuerpo['cantidad'], 48);
    expect(cuerpo['deposito_id'], 1);
    await desarmar(tester);
  });

  testWidgets('con una PC sin lo de los vencimientos, la pantalla lo explica', (tester) async {
    await armar(tester);
    pc.rutas.remove('GET /api/deposito/vencimientos');
    await abrirVencimientos(tester);
    expect(find.text(mensajePcSinVencimientos), findsOneWidget);
    await desarmar(tester);
  });
}

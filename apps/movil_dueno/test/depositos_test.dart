// Leo ve los depósitos que maneja su empleado (solo mirar), desde Stock.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:panel_dueno/estado.dart';
import 'package:panel_dueno/main.dart';
import 'package:panel_dueno/pantallas/depositos.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'servidor_falso.dart';

void main() {
  setUpAll(() => initializeDateFormatting('es_AR'));

  late ServidorFalso servidor;
  late SesionEstado sesion;
  late AjustesEstado ajustes;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    servidor = ServidorFalso();
    sesion = SesionEstado(almacen: AlmacenMemoria(), biometria: BiometriaFalsa(), crearCliente: servidor.crear);
    ajustes = AjustesEstado(await SharedPreferences.getInstance());
  });

  Future<void> abrirDepositos(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.75;
    addTearDown(tester.view.reset);
    await sesion.cargar();
    await sesion.ingresar(ServidorFalso.direccion, ServidorFalso.pin);
    await tester.pumpWidget(PanelDuenoApp(sesion: sesion, ajustes: ajustes));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Stock'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('boton_depositos')));
    await tester.pumpAndSettle();
  }

  testWidgets('desde Stock, Leo ve los depósitos, qué hay en cada uno y lo último que hizo el empleado', (tester) async {
    await abrirDepositos(tester);
    expect(find.text('Galpón Norte'), findsOneWidget);
    expect(find.text('Depósito Sur (ruta 33)'), findsOneWidget);
    expect(find.text('Lo último que pasó'), findsOneWidget);
    expect(servidor.pedidos, containsAll(['GET /api/depositos', 'GET /api/depositos/movimientos']));
    await tester.tap(find.text('Galpón Norte'));
    await tester.pumpAndSettle();
    expect(find.text('Yerba Mate 1kg'), findsOneWidget);
    expect(find.textContaining('en el local:'), findsWidgets);
    // Solo mirar: ninguna escritura salió hacia la PC.
    expect(servidor.pedidos.where((p) => !p.startsWith('GET ') && !p.startsWith('POST /api/auth/login')), isEmpty);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('con la PC del local sin lo de los depósitos, dice que hay que actualizarla', (tester) async {
    servidor.depositosEnLaPc = false;
    await abrirDepositos(tester);
    expect(find.text(textoPcSinDepositos), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}

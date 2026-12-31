// La app entera contra el servidor falso, para las pruebas de las pantallas
// del contrato 4 (lo que Leo hacía en la laptop y ahora también en el celular) y
// de la voz, con un micrófono y una voz de mentira.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:panel_dueno/estado.dart';
import 'package:panel_dueno/main.dart';
import 'package:panel_dueno/voz/aparato.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'aparato_falso.dart';
import 'servidor_falso.dart';

late ServidorFalso servidor;
late SesionEstado sesion;
late AjustesEstado ajustes;
late OidoFalso oido;
late BocaFalsa boca;

/// Va al principio de main(): un servidor nuevo para cada prueba.
void prepararApp() {
  setUpAll(() => initializeDateFormatting('es_AR'));
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    servidor = ServidorFalso();
    sesion = SesionEstado(almacen: AlmacenMemoria(), biometria: BiometriaFalsa(), crearCliente: servidor.crear);
    ajustes = AjustesEstado(await SharedPreferences.getInstance());
    oido = OidoFalso();
    boca = BocaFalsa();
  });
}

/// Con el tamaño de un celular de verdad (393 x 873).
Future<void> arrancar(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.75;
  addTearDown(tester.view.reset);
  await sesion.cargar();
  await sesion.ingresar(ServidorFalso.direccion, ServidorFalso.pin);
  await tester.pumpWidget(PanelDuenoApp(sesion: sesion, ajustes: ajustes, aparato: Aparato(oido: oido, boca: boca)));
  await tester.pumpAndSettle();
}

/// Cancela el refresco periódico del dashboard.
Future<void> terminar(WidgetTester tester) => tester.pumpWidget(const SizedBox());

/// Toca algo, desplazando la pantalla si hace falta para llegar.
Future<void> tocar(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Future<void> irA(WidgetTester tester, String pestana) async {
  await tester.tap(find.text(pestana));
  await tester.pumpAndSettle();
}

/// La flecha de la AppBar (pageBack() busca el texto "Back" y la app está en castellano).
Future<void> atras(WidgetTester tester) async {
  await tester.tap(find.byType(BackButton));
  await tester.pumpAndSettle();
}

Finder clave(String k) => find.byKey(Key(k));

/// Escribe en un campo sin confirmarlo.
Future<void> escribir(WidgetTester tester, String campo, String texto) async {
  await tester.ensureVisible(clave(campo));
  await tester.pumpAndSettle();
  await tester.enterText(clave(campo), texto);
  await tester.pumpAndSettle();
}

/// Escribe y toca la tecla del teclado ("listo" o "siguiente").
Future<void> escribirYSeguir(WidgetTester tester, String campo, String texto) async {
  await escribir(tester, campo, texto);
  await tester.testTextInput
      .receiveAction(tester.widget<TextField>(clave(campo)).textInputAction ?? TextInputAction.done);
  await tester.pumpAndSettle();
}

String textoDe(WidgetTester tester, String campo) => tester.widget<TextField>(clave(campo)).controller!.text;

/// ¿Se puede tocar ese botón?
bool habilitado(WidgetTester tester, Finder f) {
  final boton = find.ancestor(of: f, matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));
  return tester.widget<ButtonStyleButton>(boton.evaluate().isEmpty ? f : boton.first).onPressed != null;
}

/// Los cuerpos que mandó la app a esa ruta, en orden.
List<Map<String, dynamic>> enviados(String metodoYRuta) =>
    [for (final c in servidor.cuerpos[metodoYRuta] ?? const []) c as Map<String, dynamic>];

// Lo que el cajero sacó del ticket antes de cobrar (contrato 4). Se mira y
// nada más.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'app_de_prueba.dart';

void main() {
  prepararApp();

  Future<void> abrir(WidgetTester tester) async {
    await arrancar(tester);
    await tocar(tester, find.text('Quitado del carrito'));
  }

  testWidgets('arriba lo de hoy; abajo cada línea, y cuál vino del pendrive', (tester) async {
    await abrir(tester);
    expect(find.text(r'1 línea · $ 4.000'), findsOneWidget);
    expect(find.text('TODAS (2)'), findsOneWidget);
    final filas = [
      for (final e in find.byType(ListTile).evaluate())
        [
          for (final t in find.descendant(of: find.byWidget(e.widget), matching: find.byType(Text)).evaluate())
            (t.widget as Text).data
        ],
    ];
    expect(filas, [
      ['Coca Cola 2,25 L', '06/10 11:20 · 7790003 · El Galpón Del Nono', r'$ 4.000', r'2 × $ 2.000'],
      ['Yerba Mate 1kg', '05/10 20:15 · 7790001 · El Galpón Del Nono · pendrive de emergencia', r'$ 3.500'],
    ]);
    await terminar(tester);
  });

  testWidgets('un día sin quitar nada lo dice', (tester) async {
    servidor.lineasEliminadas.clear();
    await abrir(tester);
    expect(find.text('No se quitó nada'), findsOneWidget);
    await terminar(tester);
  });

  testWidgets('sin señal, el mensaje de siempre y se puede reintentar', (tester) async {
    await arrancar(tester);
    servidor.sinSenal = true;
    await tocar(tester, find.text('Quitado del carrito'));
    expect(find.text('Falta actualizar la PC del local'), findsNothing);
    servidor.sinSenal = false;
    await tocar(tester, find.text('Reintentar'));
    expect(find.text(r'1 línea · $ 4.000'), findsOneWidget);
    await terminar(tester);
  });

  testWidgets('con la PC sin actualizar dice qué falta', (tester) async {
    servidor.contrato4 = false;
    await abrir(tester);
    expect(find.text('Falta actualizar la PC del local'), findsOneWidget);
    await terminar(tester);
  });
}

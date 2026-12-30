// Las fechas de vencimiento en la app de Leo (contrato 4): las ve, anota,
// resuelve y elige con cuántos días se avisa. A él no le llega ningún aviso.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'app_de_prueba.dart';

void main() {
  prepararApp();

  const anotar = 'POST /api/vencimientos';

  Finder campo(String k) => find.byKey(ValueKey(k));

  Future<void> abrir(WidgetTester tester) async {
    await arrancar(tester);
    await tocar(tester, find.text('Vencimientos'));
  }

  /// Los nombres de las tarjetas, de arriba para abajo.
  List<String> nombres(WidgetTester tester) => [
        for (final e in find.byWidgetPredicate((w) => w is Text && w.key == null && w.style?.fontSize == 17).evaluate())
          (e.widget as Text).data!,
      ];

  Future<void> elegirYerba(WidgetTester tester) async {
    await tocar(tester, clave('boton_anotar_vencimiento'));
    await tester.enterText(find.byType(TextField), '7790001');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(find.text('¿Cuándo vence?'), findsOneWidget);
  }

  group('la lista', () {
    testWidgets('primero lo que hay que revisar, con el resumen; después todo y lo resuelto', (tester) async {
      await abrir(tester);
      expect(find.text('1 vencido · 1 por vencer · 1 más adelante'), findsOneWidget);
      expect(find.text('Avisa con 14 días de anticipación'), findsOneWidget);
      expect(nombres(tester), ['Café Molido 500g', 'Yerba Mate 1kg']);
      expect(find.text('Vence el 04/10/2026 · Venció hace 2 días'), findsOneWidget);
      expect(find.text('6 u. · En el local'), findsOneWidget);
      expect(find.text('Galpón Norte'), findsOneWidget);

      await tocar(tester, find.text('Todo'));
      expect(nombres(tester), ['Café Molido 500g', 'Yerba Mate 1kg', 'Coca Cola 2,25 L']);
      await tocar(tester, find.text('Resueltos'));
      expect(find.text('Nada resuelto todavía'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('resolver: se elige qué pasó, sale de la lista y queda quién lo resolvió', (tester) async {
      await abrir(tester);
      await tocar(tester, find.text('Café Molido 500g'));
      await tocar(tester, find.text('Se tiró o se devolvió'));
      expect(enviados('POST /api/vencimientos/1/resolver'), [
        {'motivo': 'Se tiró o se devolvió'}
      ]);
      expect(find.text('Café Molido 500g: listo, no se avisa más.'), findsOneWidget);
      expect(nombres(tester), ['Yerba Mate 1kg']);
      expect(servidor.stockCafe, 3, reason: 'resolver una fecha no toca el stock');

      await tocar(tester, find.text('Resueltos'));
      expect(find.text('Se tiró o se devolvió (dueño (celular))'), findsOneWidget,
          reason: 'lo anotó el empleado, pero lo resolvió Leo');
      await tocar(tester, find.text('Café Molido 500g'));
      expect(find.text('Ya lo resolví:'), findsNothing);
      await terminar(tester);
    });

    testWidgets('sin nada cerca dice cuántas hay más adelante', (tester) async {
      servidor.vencimientos.removeWhere((v) => v['fecha'] != '2027-03-31');
      await abrir(tester);
      expect(find.text('Nada vence en los próximos 14 días'), findsOneWidget);
      expect(find.text('Hay 1 fecha anotada para más adelante.'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('no le avisa nada por su cuenta: en Inicio no aparece ninguna cuenta', (tester) async {
      await arrancar(tester);
      expect(find.textContaining('venc', findRichText: true), findsNothing);
      expect(servidor.pedidos.where((p) => p.contains('vencimientos')), isEmpty);
      await terminar(tester);
    });
  });

  group('anotar', () {
    testWidgets('una fecha, con la cantidad y el depósito, y queda en la lista', (tester) async {
      await abrir(tester);
      await elegirYerba(tester);
      expect(find.textContaining('Al empleado le avisa la app del depósito'), findsOneWidget);
      await tester.enterText(campo('campo_fecha'), '12/10/2026');
      await tester.enterText(campo('campo_cantidad_vence'), '8');
      await tocar(tester, campo('campo_lugar'));
      await tocar(tester, find.text('Galpón Norte').last);
      await tocar(tester, find.text('Anotar'));

      final enviado = enviados(anotar).single;
      expect({...enviado}..remove('operacion'),
          {'codigo': '7790001', 'fecha': '2026-10-12', 'cantidad': 8, 'deposito_id': 1});
      expect(find.text('Yerba Mate 1kg: vence el 12/10/2026 · Faltan 6 días'), findsOneWidget);
      expect(find.text('1 vencido · 2 por vencer · 1 más adelante'), findsOneWidget);
      expect(servidor.catalogo['7790001']!['stock'], 20, reason: 'anotar una fecha no toca el stock');
      await terminar(tester);
    });

    testWidgets('si se corta, reintentar va con el mismo número y no la anota dos veces', (tester) async {
      await abrir(tester);
      await elegirYerba(tester);
      await tester.enterText(campo('campo_fecha'), '12/10/2026');
      servidor.cortarEscrituras = true;
      await tocar(tester, find.text('Anotar'));
      expect(find.text('Se cortó la señal'), findsOneWidget);

      servidor.cortarEscrituras = false;
      await tocar(tester, find.text('Reintentar'));
      final dos = enviados(anotar);
      expect(dos, hasLength(2));
      expect(dos.first['operacion'], dos.last['operacion']);
      expect(servidor.vencimientos, hasLength(4), reason: 'una sola fecha nueva');
      expect(find.text('Yerba Mate 1kg: ya estaba anotado'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('si no quiere reintentar, queda ahí', (tester) async {
      await abrir(tester);
      await elegirYerba(tester);
      await tester.enterText(campo('campo_fecha'), '12/10/2026');
      servidor.cortarEscrituras = true;
      await tocar(tester, find.text('Anotar'));
      await tocar(tester, find.text('Dejar'));
      expect(enviados(anotar), hasLength(1));
      expect(find.text('Se cortó la señal'), findsNothing);
      await terminar(tester);
    });

    testWidgets('desde el producto en Stock', (tester) async {
      await arrancar(tester);
      await irA(tester, 'Stock');
      await tester.enterText(find.byType(TextField).first, '7790002');
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();
      await tocar(tester, clave('producto_vencimiento'));
      await tester.enterText(campo('campo_fecha'), '03/2027');
      await tocar(tester, find.text('Anotar'));
      expect(enviados(anotar).single, containsPair('fecha', '2027-03-31'),
          reason: 'solo mes y año: el último día de ese mes');
      expect(find.textContaining('Café Molido 500g: vence el 31/03/2027'), findsOneWidget);
      expect(find.text('Sumar 1'), findsOneWidget, reason: 'sigue en el producto');
      await terminar(tester);
    });
  });

  group('con cuántos días se avisa', () {
    testWidgets('se cambia, y lo que entra en la lista cambia con eso', (tester) async {
      await abrir(tester);
      await tocar(tester, clave('cambiar_dias_aviso'));
      await tester.enterText(find.byType(TextField), '5');
      await tocar(tester, find.text('Aceptar'));
      expect(enviados('PUT /api/config/vencimientos'), [
        {'dias_aviso': 5}
      ]);
      expect(find.text('Desde ahora avisa con 5 días de anticipación.'), findsOneWidget);
      expect(find.text('Avisa con 5 días de anticipación'), findsOneWidget);
      expect(nombres(tester), ['Café Molido 500g'], reason: 'a la yerba le faltan 9');
      await terminar(tester);
    });

    testWidgets('de 1 a 365: otra cosa no se manda', (tester) async {
      await abrir(tester);
      for (final malo in ['0', '366', '2,5']) {
        await tocar(tester, clave('cambiar_dias_aviso'));
        await tester.enterText(find.byType(TextField), malo);
        await tocar(tester, find.text('Aceptar'));
        expect(find.text('Tiene que ser un número entero, de 1 a 365.'), findsOneWidget, reason: malo);
        ScaffoldMessenger.of(tester.element(find.byType(Scaffold).last)).removeCurrentSnackBar();
        await tester.pumpAndSettle();
      }
      expect(enviados('PUT /api/config/vencimientos'), isEmpty);
      await terminar(tester);
    });

    testWidgets('si se corta, se mira cómo quedó en la PC', (tester) async {
      await abrir(tester);
      servidor.cortarEscrituras = true;
      await tocar(tester, clave('cambiar_dias_aviso'));
      await tester.enterText(find.byType(TextField), '30');
      await tocar(tester, find.text('Aceptar'));
      expect(find.textContaining('no se sabe si se guardó: fijate cómo quedó'), findsOneWidget);
      expect(find.text('Avisa con 30 días de anticipación'), findsOneWidget);
      await terminar(tester);
    });
  });

  testWidgets('con la PC sin actualizar dice qué falta', (tester) async {
    servidor.contrato4 = false;
    await abrir(tester);
    expect(find.text('Falta actualizar la PC del local'), findsOneWidget);
    expect(find.textContaining('todavía no tiene los vencimientos para el celular'), findsOneWidget);
    expect(clave('boton_anotar_vencimiento'), findsNothing);
    await terminar(tester);
  });
}

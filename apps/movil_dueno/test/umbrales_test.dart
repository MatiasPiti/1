// El umbral propio de un producto desde el celular (contrato 4): desde qué
// stock avisa ESE producto, aparte del umbral global.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/pantallas/umbrales.dart';

import 'app_de_prueba.dart';

void main() {
  prepararApp();

  Future<void> buscarEnStock(WidgetTester tester, String codigo) async {
    await irA(tester, 'Stock');
    await tester.enterText(find.byType(TextField).first, codigo);
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
  }

  /// La hoja del umbral, desde la tarjeta del producto en Stock.
  Future<void> abrirHoja(WidgetTester tester, String codigo) async {
    await arrancar(tester);
    await buscarEnStock(tester, codigo);
    await tocar(tester, clave('producto_alerta'));
  }

  Future<void> abrirLista(WidgetTester tester) async {
    await arrancar(tester);
    await irA(tester, 'Alertas');
    await tocar(tester, find.byTooltip('Configurar alertas'));
    await tocar(tester, clave('ver_umbrales_propios'));
    expect(find.text('Alertas por producto'), findsOneWidget);
  }

  test('en castellano, qué avisa cada umbral', () {
    expect(textoUmbral(0, 0), 'no avisa nunca');
    expect(textoUmbral(5, 0), 'avisa con 5 o menos');
    expect(textoUmbral(0, 1500), 'avisa con 1.500 o más');
    expect(textoUmbral(5, 100), 'avisa con 5 o menos, o con 100 o más');
  });

  group('la hoja de un producto', () {
    testWidgets('abre con lo que rige hoy; guardar le pone el suyo y la tarjeta queda al día', (tester) async {
      await abrirHoja(tester, '7790002');
      expect(find.textContaining('Hoy sigue el umbral global (avisa con 5 o menos)'), findsOneWidget);
      expect([textoDe(tester, 'propio_minimo'), textoDe(tester, 'propio_maximo')], ['5', '0'],
          reason: 'vacío no se distinguiría de "no avisar"');
      expect(clave('quitar_umbral_propio'), findsNothing, reason: 'no tiene uno propio que quitar');

      await escribir(tester, 'propio_minimo', '2');
      await escribir(tester, 'propio_maximo', '60');
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(enviados('PUT /api/config/umbrales-propios/7790002'), [
        {'stock_minimo': 2, 'stock_maximo': 60}
      ]);
      expect(find.text('Café Molido 500g: avisa con 2 o menos, o con 60 o más.'), findsOneWidget);
      expect(find.text('mínimo 2 · máximo 60'), findsOneWidget, reason: 'la tarjeta de Stock ya lo muestra');
      await terminar(tester);
    });

    testWidgets('un campo vacío no es 0: lo dice y no guarda nada', (tester) async {
      await abrirHoja(tester, '7790002');
      await escribir(tester, 'propio_minimo', '');
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.textContaining('Completá el mínimo y el máximo'), findsOneWidget);
      await escribir(tester, 'propio_minimo', '100001');
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.textContaining('Completá el mínimo y el máximo'), findsOneWidget);
      expect(enviados('PUT /api/config/umbrales-propios/7790002'), isEmpty);
      await terminar(tester);
    });

    testWidgets('con 0 y 0 ese producto no avisa más, y lo dice', (tester) async {
      await abrirHoja(tester, '7790002');
      await escribir(tester, 'propio_minimo', '0');
      await escribir(tester, 'propio_maximo', '0');
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.text('Café Molido 500g: no avisa nunca.'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('quitarlo lo devuelve al global', (tester) async {
      await abrirHoja(tester, '7790001');
      expect(find.textContaining('Tiene su propio umbral'), findsOneWidget);
      await tocar(tester, clave('quitar_umbral_propio'));
      expect(find.text('Yerba Mate 1kg: vuelve a seguir el umbral global.'), findsOneWidget);
      expect(servidor.pedidos, contains('DELETE /api/config/umbrales-propios/7790001'));
      expect(servidor.catalogo['7790001']!['umbral_propio'], isFalse);
      await terminar(tester);
    });

    testWidgets('si se corta pero llegó, se da por guardado', (tester) async {
      await abrirHoja(tester, '7790002');
      await escribir(tester, 'propio_minimo', '2');
      servidor.cortarEscrituras = true;
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.text('Café Molido 500g: avisa con 2 o menos.'), findsOneWidget);
      expect(clave('guardar_umbral_propio'), findsNothing);
      await terminar(tester);
    });

    testWidgets('si se corta y no vuelve la señal, lo dice y no pierde lo escrito', (tester) async {
      await abrirHoja(tester, '7790002');
      await escribir(tester, 'propio_minimo', '2');
      servidor
        ..cortarEscrituras = true
        ..sinSenalDespuesDelCorte = true;
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.textContaining('no se sabe si se guardó'), findsOneWidget);
      expect(textoDe(tester, 'propio_minimo'), '2');
      expect(habilitado(tester, clave('guardar_umbral_propio')), isTrue);
      await terminar(tester);
    });
  });

  group('la lista de los que tienen uno propio', () {
    testWidgets('dice qué avisa cada uno y cuáles están apagados; tocar uno lo cambia', (tester) async {
      await abrirLista(tester);
      expect(find.text('7790001 · avisa con 20 o menos, o con 20 o más'), findsOneWidget);
      expect(find.text('7790003 · apagado: sigue el global'), findsOneWidget);
      expect(clave('buscar_umbral'), findsNothing, reason: 'con dos se ven todos');

      await tocar(tester, clave('umbral_7790001'));
      await escribir(tester, 'propio_maximo', '0');
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.text('7790001 · avisa con 20 o menos'), findsOneWidget, reason: 'la lista ya lo muestra');

      await tocar(tester, clave('umbral_7790001'));
      await tocar(tester, clave('quitar_umbral_propio'));
      expect(clave('umbral_7790001'), findsNothing);
      await terminar(tester);
    });

    testWidgets('se le puede poner a otro producto, buscándolo', (tester) async {
      await abrirLista(tester);
      await tocar(tester, clave('boton_otro_umbral'));
      await tester.enterText(find.byType(TextField), 'café');
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();
      await tocar(tester, find.text('Café Molido 500g'));
      await escribir(tester, 'propio_minimo', '10');
      await tocar(tester, clave('guardar_umbral_propio'));
      expect(find.text('7790002 · avisa con 10 o menos'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('con muchos se busca en la PC, y dice cuántos hay si no entran todos', (tester) async {
      for (var i = 0; i < 510; i++) {
        final codigo = 'U${i.toString().padLeft(4, '0')}';
        servidor.catalogo[codigo] = {
          ...servidor.catalogo['7790004']!, 'codigo': codigo, 'nombre': 'Artículo $i', 'umbral_propio': true,
          'stock_minimo': 3, 'stock_maximo': 0,
        };
      }
      await abrirLista(tester);
      expect(find.text('Se muestran 500: buscá el que querés cambiar.'), findsOneWidget);
      await escribir(tester, 'buscar_umbral', 'yerba');
      expect(clave('umbral_7790001'), findsOneWidget);
      expect(clave('umbral_U0000'), findsNothing);
      expect(find.textContaining('Se muestran'), findsNothing);
      await escribir(tester, 'buscar_umbral', 'no existe');
      expect(find.text('Ninguno coincide con lo que buscaste'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('sin ninguno, explica para qué sirve', (tester) async {
      servidor.umbralesApagados.clear();
      servidor.catalogo['7790001']!['umbral_propio'] = false;
      await abrirLista(tester);
      expect(find.text('Ningún producto tiene umbral propio'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('con la PC sin actualizar dice qué falta', (tester) async {
      servidor.contrato4 = false;
      await abrirLista(tester);
      expect(find.text('Falta actualizar la PC del local'), findsOneWidget);
      expect(clave('boton_otro_umbral'), findsNothing);
      await terminar(tester);
    });
  });

  testWidgets('desde una alerta se cambia cuándo avisa ese producto, y la alerta se va', (tester) async {
    await arrancar(tester);
    await irA(tester, 'Alertas');
    await tocar(tester, find.text('Café Molido 500g'));
    await tocar(tester, clave('cambiar_umbral'));
    expect(clave('guardar_umbral_propio'), findsOneWidget);
    await escribir(tester, 'propio_minimo', '2');
    await tocar(tester, clave('guardar_umbral_propio'));
    expect(find.text('Café Molido 500g'), findsNothing, reason: 'con 3 en stock y mínimo 2 ya no avisa');
    expect(servidor.stockCafe, 3, reason: 'cambiar cuándo avisa no toca el stock');
    await terminar(tester);
  });

  testWidgets('ir a ver los umbrales propios no pierde lo que estaba escribiendo en el global', (tester) async {
    await arrancar(tester);
    await irA(tester, 'Alertas');
    await tocar(tester, find.byTooltip('Configurar alertas'));
    final minimo = find.byType(TextField).first;
    await tester.enterText(minimo, '7');
    await tocar(tester, clave('ver_umbrales_propios'));
    await atras(tester);
    expect(tester.widget<TextField>(find.byType(TextField).first).controller!.text, '7');
    await terminar(tester);
  });
}

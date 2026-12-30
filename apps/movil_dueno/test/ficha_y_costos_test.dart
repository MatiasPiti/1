// Cambiar el nombre y el rubro de un producto, y darlo de alta con su costo y
// su ganancia (contrato 4), como los usa Leo.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'app_de_prueba.dart';
import 'servidor_falso.dart';

void main() {
  prepararApp();

  group('nombre y rubro', () {
    const guardar = 'PUT /api/ficha/7790001';

    Future<void> abrirFicha(WidgetTester tester) async {
      await arrancar(tester);
      await irA(tester, 'Precios');
      await tocar(tester, find.text('Yerba Mate 1kg'));
      expect(find.text('7790001 · INFUSIONES'), findsOneWidget, reason: 'la hoja dice el rubro que tiene cargado');
      await tocar(tester, clave('boton_ficha'));
      expect(find.text('Nombre y rubro'), findsOneWidget);
    }

    testWidgets('se corrigen con el lápiz de la hoja de precios, sin perder el precio ya escrito', (tester) async {
      await arrancar(tester);
      await irA(tester, 'Precios');
      await tocar(tester, find.text('Yerba Mate 1kg'));
      await escribirYSeguir(tester, 'campo_precio_final', '3800');
      await tocar(tester, clave('boton_ficha'));
      expect([for (final c in ['ficha_nombre', 'ficha_rubro', 'ficha_subrubro']) textoDe(tester, c)],
          ['Yerba Mate 1kg', '', 'INFUSIONES']);
      expect(habilitado(tester, clave('guardar_ficha')), isFalse, reason: 'todavía no cambió nada');

      await escribir(tester, 'ficha_nombre', '  Yerba Mate Suave 1kg ');
      await escribir(tester, 'ficha_rubro', 'ALMACEN');
      await tocar(tester, clave('guardar_ficha'));

      expect(enviados(guardar), [
        {
          'nombre': 'Yerba Mate Suave 1kg', 'categoria': 'ALMACEN', 'subrubro': 'INFUSIONES',
          'esperado': {'nombre': 'Yerba Mate 1kg', 'categoria': null, 'subrubro': 'INFUSIONES'},
        }
      ]);
      expect(find.text('Nombre y rubro'), findsNothing, reason: 'vuelve a la hoja');
      expect(find.text('7790001 · ALMACEN / INFUSIONES'), findsOneWidget);
      expect(textoDe(tester, 'campo_precio_final'), '3.800', reason: 'el precio escrito sigue ahí');
      expect(servidor.catalogo['7790001']!['precio_venta'], 3500.0, reason: 'cambiar el nombre no toca el precio');

      await tocar(tester, find.text('Guardar precio'));
      await tocar(tester, find.text('Guardar'));
      expect(servidor.catalogo['7790001']!['precio_venta'], 3800.0);
      expect(find.text('Yerba Mate Suave 1kg'), findsOneWidget, reason: 'la lista muestra el nombre nuevo');
      expect(find.text('Yerba Mate 1kg'), findsNothing);
      await terminar(tester);
    });

    testWidgets('si lo cambiaron desde el Panel mientras tanto, no se pisa y lo que escribió Leo queda',
        (tester) async {
      await abrirFicha(tester);
      servidor.catalogo['7790001']!['subrubro'] = 'YERBAS';
      await escribir(tester, 'ficha_nombre', 'Yerba Mate Suave 1kg');
      await tocar(tester, clave('guardar_ficha'));

      expect(find.text('El subrubro cambió mientras tanto: era «INFUSIONES», ahora es «YERBAS». Revisalo de nuevo.'),
          findsOneWidget);
      expect(textoDe(tester, 'ficha_nombre'), 'Yerba Mate Suave 1kg');
      expect(textoDe(tester, 'ficha_subrubro'), 'YERBAS', reason: 'lo que Leo no tocó se actualiza');
      expect(servidor.catalogo['7790001']!['nombre'], 'Yerba Mate 1kg', reason: 'no se guardó nada');

      await tocar(tester, clave('guardar_ficha'));
      final p = servidor.catalogo['7790001']!;
      expect([p['nombre'], p['subrubro']], ['Yerba Mate Suave 1kg', 'YERBAS'],
          reason: 'guardar no deshace el cambio del Panel');
      await terminar(tester);
    });

    testWidgets('si se corta pero llegó, se da por hecho', (tester) async {
      await abrirFicha(tester);
      await escribir(tester, 'ficha_nombre', 'Yerba Mate Suave 1kg');
      servidor.cortarEscrituras = true;
      await tocar(tester, clave('guardar_ficha'));
      expect(find.text('Nombre y rubro'), findsNothing);
      expect(find.text('Yerba Mate Suave 1kg'), findsWidgets);
      expect(enviados(guardar), hasLength(1));
      await terminar(tester);
    });

    testWidgets('si se corta y no vuelve la señal, lo dice; al volver, repetir no rompe nada', (tester) async {
      await abrirFicha(tester);
      await escribir(tester, 'ficha_nombre', 'Yerba Mate Suave 1kg');
      servidor
        ..cortarEscrituras = true
        ..sinSenalDespuesDelCorte = true;
      await tocar(tester, clave('guardar_ficha'));
      expect(find.textContaining('no se sabe si se guardó'), findsOneWidget);

      servidor
        ..cortarEscrituras = false
        ..sinSenal = false;
      await tocar(tester, clave('guardar_ficha'));
      expect(find.text('Nombre y rubro'), findsNothing, reason: 'ya estaba como lo quería: está hecho');
      expect(servidor.catalogo['7790001']!['nombre'], 'Yerba Mate Suave 1kg');
      await terminar(tester);
    });

    testWidgets('sin nombre no se guarda, y salir con cambios pregunta', (tester) async {
      await abrirFicha(tester);
      await escribir(tester, 'ficha_nombre', '   ');
      expect(find.text('Poné el nombre como lo querés ver en la Caja.'), findsOneWidget);
      expect(habilitado(tester, clave('guardar_ficha')), isFalse);
      await atras(tester);
      expect(find.text('¿Salir sin guardar?'), findsOneWidget);
      await tocar(tester, find.text('Salir'));
      expect(find.text('Guardar precio'), findsOneWidget, reason: 'de vuelta en la hoja');
      expect(enviados(guardar), isEmpty);
      await terminar(tester);
    });

    testWidgets('con una PC sin actualizar, lo explica y los precios siguen andando', (tester) async {
      servidor.contrato4 = false;
      await abrirFicha(tester);
      await escribir(tester, 'ficha_nombre', 'Otro nombre');
      await tocar(tester, clave('guardar_ficha'));
      expect(find.textContaining('hay que actualizarla con el Actualizador'), findsOneWidget);
      await terminar(tester);
    });
  });

  group('el IVA de cada producto en la hoja de precios', () {
    testWidgets('a uno de 10,5 % se le cambia el costo y sigue en 10,5 % (no pasa a 21)', (tester) async {
      servidor.catalogo['7790001']!.addAll({'costo_sin_iva': 1000.0, 'precio_compra': 1105.0, 'margen_ganancia': 30.0});
      await arrancar(tester);
      await irA(tester, 'Precios');
      await tocar(tester, find.text('Yerba Mate 1kg'));
      await escribirYSeguir(tester, 'campo_costo_sin_iva', '2000');
      expect(textoDe(tester, 'campo_precio_costo'), '2.210', reason: '2000 + 10,5 %, no 2.420');
      expect(textoDe(tester, 'campo_precio_final'), '2.873');
      await terminar(tester);
    });
  });

  group('alta con costo y ganancia', () {
    const alta = 'POST /api/productos';

    Future<void> abrirAlta(WidgetTester tester) async {
      await arrancar(tester);
      await irA(tester, 'Stock');
      await tocar(tester, clave('boton_producto_nuevo'));
      await tester.enterText(find.widgetWithText(TextField, 'Código de barras'), '7790300');
      await escribir(tester, 'alta_nombre', 'Pan lactal 500g');
    }

    Future<void> abrirCostos(WidgetTester tester) async {
      await tocar(tester, clave('boton_costos'));
      expect(clave('alta_costo_sin_iva'), findsOneWidget);
      expect(textoDe(tester, 'alta_iva'), '21');
    }

    testWidgets('el costo, el IVA y la ganancia dan el precio, y todo queda guardado', (tester) async {
      await abrirAlta(tester);
      expect(clave('alta_costo_sin_iva'), findsNothing, reason: 'lo de siempre no cambia: nombre y precio');
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_costo_sin_iva', '1.000');
      expect(textoDe(tester, 'alta_precio_costo'), '1.210');
      await escribirYSeguir(tester, 'alta_iva', '10,5');
      expect(textoDe(tester, 'alta_precio_costo'), '1.105', reason: 'otro IVA: se vuelve a calcular');
      await escribirYSeguir(tester, 'alta_margen', '30');
      expect(textoDe(tester, 'alta_precio'), '1.436,5');

      await escribir(tester, 'alta_stock', '6');
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(enviados(alta), [
        {
          'codigo': '7790300', 'nombre': 'Pan lactal 500g', 'precio_venta': 1436.5, 'stock_inicial': 6,
          'marca': null, 'proveedor': null, 'categoria': null,
          'costo_sin_iva': 1000.0, 'precio_costo': 1105.0, 'margen': 30.0,
        }
      ]);
      expect(find.text('Pan lactal 500g: dado de alta. Ya está en la Caja.'), findsOneWidget);
      final p = servidor.catalogo['7790300']!;
      expect([p['costo_sin_iva'], p['precio_compra'], p['margen_ganancia']], [1000.0, 1105.0, 30.0]);
      await terminar(tester);
    });

    testWidgets('tocar "Dar de alta" sin salir del último campo espera la cuenta', (tester) async {
      await abrirAlta(tester);
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_precio_costo', '1000');
      await tester.enterText(clave('alta_margen'), '50'); // sin confirmar
      await tester.pump();
      await tocar(tester, clave('boton_dar_de_alta'));
      final cuerpo = enviados(alta).single;
      expect([cuerpo['precio_venta'], cuerpo['precio_costo'], cuerpo['margen']], [1500.0, 1000.0, 50.0]);
      await terminar(tester);
    });

    testWidgets('con el costo y el precio, sale la ganancia', (tester) async {
      await abrirAlta(tester);
      await escribir(tester, 'alta_precio', '3000'); // antes de abrir los costos
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_precio_costo', '2000');
      await escribirYSeguir(tester, 'alta_precio', '3000');
      expect(textoDe(tester, 'alta_margen'), '50');
      await terminar(tester);
    });

    testWidgets('un IVA que no puede ser vuelve a 21', (tester) async {
      await abrirAlta(tester);
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_costo_sin_iva', '1000');
      await escribirYSeguir(tester, 'alta_iva', '210');
      expect(textoDe(tester, 'alta_iva'), '21');
      expect(textoDe(tester, 'alta_precio_costo'), '1.210');
      await terminar(tester);
    });

    testWidgets('abrir los costos y no completarlos da un alta como la de siempre', (tester) async {
      await abrirAlta(tester);
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_precio', '2500');
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(enviados(alta).single.keys.toSet(),
          {'codigo', 'nombre', 'precio_venta', 'stock_inicial', 'marca', 'proveedor', 'categoria'});
      await terminar(tester);
    });

    testWidgets('sin señal para la cuenta no se da de alta con números a medias', (tester) async {
      await abrirAlta(tester);
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_precio_costo', '1000');
      servidor.sinSenal = true;
      await tester.enterText(clave('alta_margen'), '50');
      await tester.pump();
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(find.textContaining('Tailscale'), findsOneWidget, reason: 'dice por qué');
      expect(enviados(alta), isEmpty);

      servidor.sinSenal = false;
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(enviados(alta).single['precio_venta'], 1500.0, reason: 'al volver la señal, la cuenta se hace y se guarda');
      await terminar(tester);
    });

    testWidgets('si se corta pero llegó, se reconoce que es el mismo producto con su costo', (tester) async {
      await abrirAlta(tester);
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_precio_costo', '1000');
      await escribirYSeguir(tester, 'alta_margen', '50');
      servidor.cortarEscrituras = true;
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(find.text('Pan lactal 500g: dado de alta. Ya está en la Caja.'), findsOneWidget);
      expect(enviados(alta), hasLength(1));
      await terminar(tester);
    });

    testWidgets('con una PC sin actualizar, el costo no se ofrece y el alta anda igual', (tester) async {
      servidor.contrato4 = false;
      await abrirAlta(tester);
      await tocar(tester, clave('boton_costos'));
      expect(clave('alta_costo_sin_iva'), findsNothing);
      expect(find.textContaining('cargalo después, en Precios'), findsOneWidget);
      await escribir(tester, 'alta_precio', '2500');
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(servidor.catalogo['7790300']!['precio_venta'], 2500.0);

      // y apenas la actualizan, aparece sin tener que cerrar la app
      servidor.contrato4 = true;
      await tocar(tester, clave('boton_producto_nuevo'));
      await abrirCostos(tester);
      await terminar(tester);
    });

    testWidgets('si la PC no guardó el costo, lo dice en vez de callarse', (tester) async {
      await abrirAlta(tester);
      await abrirCostos(tester);
      await escribirYSeguir(tester, 'alta_precio_costo', '1000');
      await escribirYSeguir(tester, 'alta_margen', '50');
      servidor.contrato4 = false; // le pusieron una versión anterior mientras tanto
      await tocar(tester, clave('boton_dar_de_alta'));
      expect(find.text('Quedó sin el costo'), findsOneWidget);
      await tocar(tester, find.text('Entendido'));
      expect(find.text('Pan lactal 500g: dado de alta. Ya está en la Caja.'), findsOneWidget);
      await terminar(tester);
    });
  });
}

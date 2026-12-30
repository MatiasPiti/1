// Las ofertas desde el celular (contrato 4), como las usa Leo: verlas, crear
// una mirando antes cómo queda, y cancelarla. El precio de lista no se toca
// nunca.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/api/modelos.dart';
import 'package:panel_dueno/pantallas/ofertas.dart';

import 'app_de_prueba.dart';

void main() {
  prepararApp();

  const crear = 'POST /api/ofertas';

  Finder aviso(String texto) => find.descendant(of: clave('aviso_oferta'), matching: find.textContaining(texto));

  Future<void> abrirOfertas(WidgetTester tester) async {
    await arrancar(tester);
    await tocar(tester, find.text('Ofertas'));
  }

  Future<void> buscarProducto(WidgetTester tester, String texto) async {
    await tester.enterText(find.byType(TextField), texto);
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
  }

  /// Desde Inicio hasta el alta de una oferta para la yerba ($ 3.500, costo $ 2.420).
  Future<void> nuevaParaLaYerba(WidgetTester tester) async {
    await abrirOfertas(tester);
    await tocar(tester, clave('boton_oferta_nueva'));
    await buscarProducto(tester, 'yerba');
    await tocar(tester, find.text('Yerba Mate 1kg'));
    expect(find.text('Nueva oferta'), findsOneWidget);
  }

  Future<void> cargar(WidgetTester tester, TipoOferta tipo, String valor, {String? dias, String? detalle}) async {
    await tocar(tester, clave('oferta_${tipo.name}'));
    await escribir(tester, 'oferta_valor', valor);
    if (dias != null) await escribir(tester, 'oferta_dias', dias);
    if (detalle != null) await escribir(tester, 'oferta_detalle', detalle);
  }

  Future<void> ver(WidgetTester tester) => tocar(tester, clave('ver_oferta'));

  group('la lista', () {
    testWidgets('muestra las que corren, con lo que cobra la Caja y cuánto les falta', (tester) async {
      await abrirOfertas(tester);
      final cafe = find.descendant(of: clave('oferta_4'), matching: find.byType(Text));
      expect([for (final e in cafe.evaluate()) (e.widget as Text).data], [
        'Café Molido 500g', '7790002', r'$ 3.870', r'$ 4.300',
        '10 % de descuento · hasta el 09/10 (faltan 3 días)', 'Semana del café', 'Cancelar la oferta',
      ]);
      expect(find.text(r'Precio fijo de $ 2.000 · hasta el 12/10 (faltan 6 días)'), findsOneWidget);

      await tocar(tester, find.text('Anteriores'));
      expect(find.text('Todavía no terminó ninguna oferta'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('cancelar pregunta antes; la Caja vuelve al precio de siempre y queda en Anteriores', (tester) async {
      await abrirOfertas(tester);
      await tocar(tester, clave('cancelar_oferta_4'));
      await tocar(tester, find.text('No'));
      expect(enviados('POST /api/ofertas/4/cancelar'), isEmpty, reason: 'arrepentirse no manda nada');

      await tocar(tester, clave('cancelar_oferta_4'));
      await tocar(tester, find.text('Sí, cancelarla'));
      expect(find.text(r'Café Molido 500g: la Caja cobra $ 4.300.'), findsOneWidget);
      expect(clave('oferta_4'), findsNothing);
      expect(servidor.catalogo['7790002']!['precio_venta'], 4300.0);

      await tocar(tester, find.text('Anteriores'));
      expect(find.text('10 % de descuento · del 02/10 al 09/10'), findsOneWidget);
      expect(find.text('Se canceló'), findsOneWidget);
      expect(clave('cancelar_oferta_4'), findsNothing);
      expect(find.descendant(of: clave('oferta_4'), matching: find.textContaining(r'$')), findsNothing,
          reason: 'los precios saldrían con el de lista de hoy, no con el de entonces');
      await terminar(tester);
    });

    testWidgets('si se corta al cancelar, vuelve a mirar la PC en vez de adivinar', (tester) async {
      await abrirOfertas(tester);
      servidor.cortarEscrituras = true;
      await tocar(tester, clave('cancelar_oferta_4'));
      await tocar(tester, find.text('Sí, cancelarla'));
      expect(find.textContaining('no se sabe si se canceló'), findsOneWidget);
      expect(clave('oferta_4'), findsNothing, reason: 'la PC llegó a cancelarla: la lista ya lo muestra');
      await terminar(tester);
    });

    testWidgets('una que la Caja no usa lo dice, con lo que cobra de verdad', (tester) async {
      servidor.ofertas.insertAll(0, [
        // más nueva que la del 10 %: la tapa
        {
          'id': 8, 'codigo': '7790002', 'tipo_descuento': 'PRECIO_FIJO', 'valor': 4000.0, 'descripcion': '',
          'fecha_inicio': '2026-10-06', 'fecha_fin': '2026-10-06', 'activa': true,
        },
        // el precio bajó después de crearla: dejaría la yerba en $ 0
        {
          'id': 7, 'codigo': '7790001', 'tipo_descuento': 'MONTO_FIJO', 'valor': 3600.0, 'descripcion': '',
          'fecha_inicio': '2026-10-05', 'fecha_fin': '2026-10-07', 'activa': true,
        },
      ]);
      servidor.cambiarPorFuera('7790002', 'precio_venta', 4300);
      await abrirOfertas(tester);
      expect(find.text(r'Precio fijo de $ 4.000 · termina hoy'), findsOneWidget);
      expect(find.text(r'$ 3.600 de descuento · hasta mañana'), findsOneWidget);
      expect(find.text(r'No se aplica porque dejaría el producto en $ 0: la Caja cobra $ 3.500.'), findsOneWidget);
      await tester.scrollUntilVisible(clave('oferta_4'), 200, scrollable: find.byType(Scrollable).last);
      expect(find.text(r'La tapa otra oferta más nueva de este producto: la Caja cobra $ 4.000.'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('una que empieza otro día (la armaron en la PC) dice cuándo empieza', (tester) async {
      servidor.ofertas.insert(0, {
        'id': 9, 'codigo': '7790001', 'tipo_descuento': 'PORCENTAJE', 'valor': 5.0, 'descripcion': '',
        'fecha_inicio': '2026-10-10', 'fecha_fin': '2026-10-12', 'activa': true,
      });
      await abrirOfertas(tester);
      expect(find.text('5 % de descuento · empieza el 10/10'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('sin ninguna, explica para qué sirven', (tester) async {
      servidor.ofertas.clear();
      await abrirOfertas(tester);
      expect(find.text('No hay ninguna oferta en curso'), findsOneWidget);
      expect(find.textContaining('el precio vuelve solo al de siempre'), findsOneWidget);
      await terminar(tester);
    });
  });

  group('crear', () {
    testWidgets('por porcentaje: se ve cómo queda y recién ahí se crea', (tester) async {
      await nuevaParaLaYerba(tester);
      expect(find.text(r'Precio $ 3.500 · costo $ 2.420'), findsOneWidget);
      expect(clave('oferta_valor'), findsNothing, reason: 'primero el tipo: 10 % y \$ 10 no son lo mismo');
      expect(habilitado(tester, clave('ver_oferta')), isFalse);

      await cargar(tester, TipoOferta.porcentaje, '10', detalle: ' Fin de semana ');
      expect(textoDe(tester, 'oferta_dias'), '7', reason: 'los mismos días que trae puestos el Panel');
      await ver(tester);
      expect(find.text(r'$ 3.500 → $ 3.150'), findsOneWidget);
      expect(find.text('10 % de descuento, desde ya y hasta el 13/10 (7 días).'), findsOneWidget);
      expect(find.text(r'Después, el precio vuelve solo a $ 3.500.'), findsOneWidget);
      expect(enviados(crear), isEmpty, reason: 'mirar cómo queda no crea nada');

      await tocar(tester, find.text('Cambiar'));
      expect(enviados(crear), isEmpty);
      expect(textoDe(tester, 'oferta_valor'), '10', reason: 'no se pierde lo cargado');

      await ver(tester);
      await tocar(tester, find.text('Crear oferta'));
      expect(enviados(crear), [
        {
          'codigo': '7790001', 'tipo_descuento': 'PORCENTAJE', 'valor': 10.0, 'dias': 7, 'precio_normal': 3500.0,
          'descripcion': 'Fin de semana',
        }
      ]);
      expect(find.text(r'Yerba Mate 1kg: en oferta. La Caja cobra $ 3.150 hasta el 13/10.'), findsOneWidget);
      expect(find.text('10 % de descuento · hasta el 13/10 (faltan 7 días)'), findsOneWidget,
          reason: 'vuelve a la lista, con la nueva');
      expect(servidor.catalogo['7790001']!['precio_venta'], 3500.0, reason: 'el de lista no se toca');
      await terminar(tester);
    });

    testWidgets(r'de $ fijo y a precio fijo: "1.500" es mil quinientos', (tester) async {
      await nuevaParaLaYerba(tester);
      await cargar(tester, TipoOferta.montoFijo, '1.000');
      await tocar(tester, find.text('1 día'));
      await ver(tester);
      expect(find.text(r'$ 3.500 → $ 2.500'), findsOneWidget);
      expect(find.text(r'$ 1.000 de descuento, desde ya y hasta el 07/10 (1 día).'), findsOneWidget);
      await tocar(tester, find.text('Cambiar'));

      await tocar(tester, clave('oferta_precioFijo'));
      expect(textoDe(tester, 'oferta_valor'), isEmpty, reason: 'el número de un tipo no sirve para el otro');
      expect(habilitado(tester, clave('ver_oferta')), isFalse);
      await escribir(tester, 'oferta_valor', '3.200');
      await ver(tester);
      expect(find.text(r'$ 3.500 → $ 3.200'), findsOneWidget);
      await tocar(tester, find.text('Crear oferta'));
      expect(enviados(crear).single, containsPair('tipo_descuento', 'PRECIO_FIJO'));
      expect(enviados(crear).single, containsPair('valor', 3200.0));
      await terminar(tester);
    });

    testWidgets('avisa si queda por debajo del costo o si no baja el precio', (tester) async {
      await nuevaParaLaYerba(tester);
      await cargar(tester, TipoOferta.precioFijo, '2000');
      await ver(tester);
      expect(find.text(r'Queda por debajo del costo ($ 2.420): se vendería a pérdida.'), findsOneWidget);
      expect(find.text('Crear igual'), findsOneWidget);
      await tocar(tester, find.text('Cambiar'));

      await escribir(tester, 'oferta_valor', '4000');
      await ver(tester);
      expect(find.text('Esto no baja el precio: lo sube.'), findsOneWidget);
      await tocar(tester, find.text('Cambiar'));

      await escribir(tester, 'oferta_valor', '3500');
      await ver(tester);
      expect(find.text('Esto no baja el precio: queda igual.'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('un número que no va se marca ahí mismo, sin mandar nada', (tester) async {
      await nuevaParaLaYerba(tester);
      await cargar(tester, TipoOferta.porcentaje, '100');
      expect(find.text('Con 100 % o más quedaría gratis.'), findsOneWidget);
      await tocar(tester, clave('oferta_montoFijo'));
      await escribir(tester, 'oferta_valor', '3.500');
      expect(find.text('Es todo el precio, o más.'), findsOneWidget);
      expect(habilitado(tester, clave('ver_oferta')), isFalse);
      await tocar(tester, clave('oferta_porcentaje'));
      await escribir(tester, 'oferta_valor', '0');
      expect(find.text('Tiene que ser más que 0.'), findsOneWidget);
      await escribir(tester, 'oferta_valor', 'diez');
      expect(find.text('Poné un número.'), findsOneWidget);
      await tocar(tester, find.text('15 %'));
      for (final dias in ['0', '400']) {
        await escribir(tester, 'oferta_dias', dias);
        expect(find.text('De 1 a 365 días.'), findsOneWidget);
        expect(habilitado(tester, clave('ver_oferta')), isFalse);
      }
      await escribir(tester, 'oferta_dias', '');
      expect(habilitado(tester, clave('ver_oferta')), isFalse, reason: 'vacío no es "sin límite"');
      expect(servidor.pedidos, isNot(contains('POST /api/ofertas/previsualizar')));
      await terminar(tester);
    });

    testWidgets('lo que la PC no acepta queda dicho en la pantalla', (tester) async {
      await nuevaParaLaYerba(tester);
      servidor.cambiarPorFuera('7790001', 'precio_venta', 3000); // le bajaron el precio con esto abierto
      await cargar(tester, TipoOferta.montoFijo, '3200');
      await ver(tester);
      expect(clave('crear_oferta'), findsNothing);
      expect(aviso(r'quedaría en $0'), findsOneWidget);
      expect(textoDe(tester, 'oferta_valor'), '3200');
      await terminar(tester);
    });

    testWidgets('si le cambiaron el precio mientras tanto no la crea, y muestra el de ahora', (tester) async {
      await nuevaParaLaYerba(tester);
      await cargar(tester, TipoOferta.porcentaje, '10');
      await ver(tester);
      servidor.cambiarPorFuera('7790001', 'precio_venta', 3800);
      await tocar(tester, find.text('Crear oferta'));
      expect(aviso(r'era $ 3.500, ahora es $ 3.800'), findsOneWidget);
      await tester.scrollUntilVisible(find.text(r'Precio $ 3.800 · costo $ 2.420'), -200,
          scrollable: find.byType(Scrollable).first);
      expect(servidor.ofertas, hasLength(2), reason: 'no se creó');

      await ver(tester);
      expect(find.text(r'$ 3.800 → $ 3.420'), findsOneWidget);
      await tocar(tester, find.text('Crear oferta'));
      expect(servidor.ofertas, hasLength(3));
      await terminar(tester);
    });

    testWidgets('si se corta pero llegó, se da por hecha; no se crean dos', (tester) async {
      await nuevaParaLaYerba(tester);
      await cargar(tester, TipoOferta.porcentaje, '10');
      await ver(tester);
      servidor.cortarEscrituras = true;
      await tocar(tester, find.text('Crear oferta'));
      expect(find.text(r'Yerba Mate 1kg: en oferta. La Caja cobra $ 3.150 hasta el 13/10.'), findsOneWidget);
      expect(servidor.ofertas, hasLength(3));
      await terminar(tester);
    });

    testWidgets('si se corta y no vuelve la señal, lo dice; repetir después no crea otra', (tester) async {
      await nuevaParaLaYerba(tester);
      await cargar(tester, TipoOferta.porcentaje, '10');
      await ver(tester);
      servidor
        ..cortarEscrituras = true
        ..sinSenalDespuesDelCorte = true;
      await tocar(tester, find.text('Crear oferta'));
      expect(aviso('no se sabe si se creó'), findsOneWidget);

      servidor
        ..cortarEscrituras = false
        ..sinSenal = false;
      await ver(tester);
      expect(find.text('Ya está en oferta así: no se crea otra igual.'), findsOneWidget);
      await tocar(tester, find.text('Listo'));
      expect(servidor.ofertas, hasLength(3), reason: 'la primera sí había llegado');
      expect(find.textContaining('Yerba Mate 1kg: en oferta.'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('un producto sin precio no se puede poner en oferta', (tester) async {
      await abrirOfertas(tester);
      await tocar(tester, clave('boton_oferta_nueva'));
      await buscarProducto(tester, '7790004');
      expect(find.text('Nueva oferta'), findsOneWidget, reason: 'un código exacto se elige solo');
      expect(find.textContaining('no tiene precio de venta'), findsOneWidget);
      expect(clave('oferta_porcentaje'), findsNothing);
      expect(habilitado(tester, clave('ver_oferta')), isFalse);
      await terminar(tester);
    });
  });

  group('desde el producto (Stock)', () {
    Future<void> abrirCafe(WidgetTester tester) async {
      await arrancar(tester);
      await irA(tester, 'Stock');
      await buscarProducto(tester, '7790002');
    }

    testWidgets('si ya tiene una, se ve; la nueva manda, y la otra vuelve después', (tester) async {
      await abrirCafe(tester);
      await tocar(tester, clave('producto_oferta'));
      expect(find.text(r'Ya tiene una oferta: 10 % de descuento hasta el 09/10. La Caja cobra $ 3.870.'),
          findsOneWidget);
      await cargar(tester, TipoOferta.porcentaje, '20', dias: '1');
      await ver(tester);
      expect(
          find.text('Ya tiene otra oferta (10 % de descuento): manda esta, que es la más nueva. Cuando termine, '
              'vuelve la otra hasta el 09/10.'),
          findsOneWidget);
      await tocar(tester, find.text('Crear oferta'));
      expect(find.text(r'Café Molido 500g: en oferta. La Caja cobra $ 3.440 hasta el 07/10.'), findsOneWidget);
      expect(find.text(r'Precio $ 3.440'), findsOneWidget, reason: 'la tarjeta de Stock ya muestra lo que cobra');
      await terminar(tester);
    });

    testWidgets('se puede cancelar la que tiene, y al volver el producto está al día', (tester) async {
      await abrirCafe(tester);
      expect(find.text(r'Precio $ 3.870'), findsOneWidget);
      await tocar(tester, clave('producto_oferta'));
      await tocar(tester, clave('cancelar_la_de_hoy'));
      await tocar(tester, find.text('Sí, cancelarla'));
      expect(clave('oferta_de_hoy'), findsNothing);
      await atras(tester);
      expect(find.text(r'Precio $ 4.300'), findsOneWidget);
      expect(find.text('OFERTA'), findsNothing);
      await terminar(tester);
    });
  });

  group('con la PC sin actualizar', () {
    testWidgets('la pantalla dice qué falta en vez de un error', (tester) async {
      servidor.contrato4 = false;
      await abrirOfertas(tester);
      expect(find.text('Falta actualizar la PC del local'), findsOneWidget);
      expect(find.textContaining('hay que correr el Actualizador ahí'), findsOneWidget);
      expect(clave('boton_oferta_nueva'), findsNothing);

      servidor.contrato4 = true;
      await tocar(tester, find.text('Probar de nuevo'));
      expect(clave('oferta_4'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('desde Stock avisa antes de hacerle llenar nada', (tester) async {
      servidor.contrato4 = false;
      await arrancar(tester);
      await irA(tester, 'Stock');
      await buscarProducto(tester, '7790002');
      await tocar(tester, clave('producto_oferta'));
      expect(find.text('Nueva oferta'), findsNothing);
      expect(find.textContaining('todavía no tiene las ofertas para el celular'), findsOneWidget);
      await terminar(tester);
    });
  });

  test('una oferta en curso que se aplica no avisa nada', () {
    OfertaGuardada o({bool vigente = true, double cobra = 3150}) => OfertaGuardada.fromJson({
          'id': 1, 'codigo': '7790001', 'nombre': 'Yerba', 'tipo_descuento': 'PORCENTAJE', 'valor': 10.0,
          'descripcion': '', 'fecha_inicio': '2026-10-06', 'fecha_fin': '2026-10-13', 'dias_restantes': 7,
          'estado': 'ACTIVA', 'vigente': vigente, 'precio_normal': 3500.0, 'precio_con_descuento': 3150.0,
          'precio_que_cobra': cobra,
        });
    expect(porQueNoSeAplica(o()), isNull);
    expect(porQueNoSeAplica(o(vigente: false, cobra: 3000)), startsWith('La tapa otra oferta'));
    expect(porQueNoSeAplica(o(vigente: false, cobra: 3500)), r'No se está aplicando: la Caja cobra $ 3.500.');
  });
}

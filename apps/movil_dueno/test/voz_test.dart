// Preguntarle a Otter desde la app, con el micrófono y la voz de mentira: lo que
// Leo ve, lo que escucha y lo que puede tocar. Lo que contesta la PC son las
// respuestas reales del fixture.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/estado.dart';
import 'package:panel_dueno/pantallas/depositos.dart';
import 'package:panel_dueno/pantallas/filtros.dart';
import 'package:panel_dueno/pantallas/ofertas.dart';
import 'package:panel_dueno/pantallas/quitados.dart';
import 'package:panel_dueno/pantallas/vencimientos.dart';
import 'package:panel_dueno/pantallas/voz.dart';
import 'package:panel_dueno/voz/aparato.dart';

import 'app_de_prueba.dart';
import 'servidor_falso.dart';

const _consulta = 'POST /api/voz/consulta';

/// La PC contesta esto, pero apuntando a otro producto o a otra pantalla.
Map<String, dynamic> _abre(String pantalla, {String? codigo, String? nombre}) =>
    vozPrecio()..['abrir'] = {'pantalla': pantalla, 'codigo': codigo, 'nombre': nombre};

void main() {
  prepararApp();

  Future<void> abrir(WidgetTester tester) async {
    await arrancar(tester);
    await tocar(tester, clave('boton_preguntar'));
  }

  Future<void> preguntar(WidgetTester tester, String texto, [Map<String, dynamic>? respuesta]) async {
    if (respuesta != null) servidor.respuestasVoz.add(respuesta);
    if (!oido.abierto) await tester.tap(clave('voz_microfono'));
    await tester.pumpAndSettle();
    oido.dice(texto);
    await tester.pumpAndSettle();
    await tester.pump(const Duration(milliseconds: 300)); // si preguntó algo, vuelve a escuchar
    await tester.pumpAndSettle();
  }

  /// Baja hasta encontrarlo: lo que no se ve todavía no está armado.
  Future<void> bajarHasta(WidgetTester tester, Finder f) async {
    await tester.scrollUntilVisible(f, 200, scrollable: find.byType(Scrollable).hitTestable().first);
    await tester.pumpAndSettle();
  }

  String estado(WidgetTester tester) => tester.widget<Text>(clave('voz_estado')).data!;
  String leido(WidgetTester tester) => tester.widget<Text>(clave('voz_leer')).data!;
  String pestana(WidgetTester tester) {
    final barra = tester.widget<NavigationBar>(find.byType(NavigationBar));
    return (barra.destinations[barra.selectedIndex] as NavigationDestination).label;
  }

  testWidgets('se abre escuchando; la respuesta se ve en números y se escucha en palabras', (tester) async {
    await abrir(tester);
    expect(oido.abierto, isTrue, reason: 'sin otro toque');
    expect(estado(tester), 'Te escucho…');
    oido.vaDiciendo('a cuánto está la natura');
    await tester.pumpAndSettle();
    expect(estado(tester), 'a cuánto está la natura');

    await preguntar(tester, 'a cuánto está la natura de 475', vozPrecio());
    expect(find.text('a cuánto está la natura de 475'), findsOneWidget);
    expect(leido(tester), r'Natura mayonesa, 475 g: sale $ 4.200.');
    expect(boca.dicho, ['Natura mayonesa, cuatrocientos setenta y cinco gramos: sale cuatro mil doscientos pesos.']);
    expect(find.text('NATURA MAYO 475G.'), findsOneWidget);
    expect(find.text(r'$ 4.200'), findsOneWidget);
    expect(find.text(r'$ 3.000'), findsOneWidget, reason: 'el costo también está en la tarjeta');
    expect(estado(tester), 'Tocá y preguntá');
    await terminar(tester);
  });

  testWidgets('la primera vez Android pide permiso: no dice que escucha hasta que escucha', (tester) async {
    oido.conPermiso = false;
    await abrir(tester);
    expect(estado(tester), 'Abriendo el micrófono…');
    // con el cartel de Android arriba la app queda "inactiva": tiene que seguir esperando
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    expect(oido.abierto, isTrue);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    oido.permitir();
    await tester.pumpAndSettle();
    expect(estado(tester), 'Te escucho…');
    await terminar(tester);
  });

  testWidgets('sin permiso explica cómo darlo, y se puede preguntar escribiendo', (tester) async {
    await abrir(tester);
    oido.falla(Impedimento.sinPermiso);
    await tester.pumpAndSettle();
    expect(find.textContaining('Falta el permiso del micrófono'), findsOneWidget);
    servidor.respuestasVoz.add(vozPrecio());
    await escribirYSeguir(tester, 'voz_escribir', 'a cuánto está la natura');
    expect(leido(tester), contains(r'$ 4.200'));
    expect(boca.dicho, isEmpty, reason: 'lo que se escribe no se contesta en voz alta');
    expect(find.textContaining('Falta el permiso'), findsNothing);
    await terminar(tester);
  });

  testWidgets('una de las preguntas de ejemplo', (tester) async {
    await abrir(tester);
    servidor.respuestasVoz.add(vozVentas());
    await tocar(tester, find.text('¿Cuánto vendí hoy?'));
    expect(enviados(_consulta).single['texto'], '¿Cuánto vendí hoy?');
    expect(oido.abierto, isFalse);
    expect(leido(tester), contains(r'Hoy vendiste $ 9.000'));
    expect(find.text('¿Qué ofertas hay?'), findsNothing, reason: 'ya preguntó: el lugar es para la respuesta');
    await terminar(tester);
  });

  group('cuando hay más de uno', () {
    testWidgets('pregunta cuál con el precio de cada uno, y se contesta tocando', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'a cuánto está la mayonesa natura', vozCual());
      expect(leido(tester), 'Natura mayonesa hay de 118, 237, 475 y 950 g. ¿Cuál?');
      expect(find.text(r'$ 1.400'), findsOneWidget);
      expect(find.text('NATURA MAYO 950G.'), findsOneWidget);
      expect(oido.abierto, isTrue, reason: 'también se puede contestar hablando');

      servidor.respuestasVoz.add(vozConApodo());
      await tocar(tester, find.text('475 g'));
      expect(enviados('POST /api/voz/elegir').single['codigo'], '2002');
      expect(find.textContaining('Me lo acuerdo: cuando digas «la mayonesa natura grande»'), findsOneWidget);
      expect(find.text('950 g'), findsNothing);
      await terminar(tester);
    });

    testWidgets('si Leo no contesta, las opciones quedan ahí', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'la mayonesa natura', vozCual());
      oido.noDiceNada();
      await tester.pumpAndSettle();
      expect(estado(tester), 'Tocá y contestá');
      expect(find.text('475 g'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('«No era ese» pregunta de nuevo', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'la mayonesa natura grande', vozConApodo());
      servidor.respuestasVoz.add(vozCual());
      await tocar(tester, clave('voz_no_era'));
      expect(enviados('POST /api/voz/no-era-ese').single['apodo_id'], vozConApodo()['apodo']['id']);
      expect(find.text('475 g'), findsOneWidget);
      expect(clave('voz_no_era'), findsNothing);
      await terminar(tester);
    });
  });

  testWidgets('tocar lo que entendió lo deja corregir escribiendo', (tester) async {
    await abrir(tester);
    await preguntar(tester, 'a cuánto está la natural');
    expect(leido(tester), startsWith('No te entendí'));
    await tocar(tester, clave('voz_pregunta'));
    expect(oido.abierto, isFalse, reason: 'mientras escribe no escucha');
    expect(textoDe(tester, 'voz_escribir'), 'a cuánto está la natural');
    servidor.respuestasVoz.add(vozPrecio());
    await escribirYSeguir(tester, 'voz_escribir', 'a cuánto está la natura');
    expect(enviados(_consulta).last['texto'], 'a cuánto está la natura');
    expect(textoDe(tester, 'voz_escribir'), '');
    await terminar(tester);
  });

  group('abrir la pantalla de lo que preguntó', () {
    testWidgets('el producto: cambia el precio y la tarjeta muestra el nuevo', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'la yerba', _abre('producto', codigo: '7790001'));
      await tocar(tester, clave('voz_abrir'));
      expect(find.text('Yerba Mate 1kg'), findsOneWidget);
      await escribirYSeguir(tester, 'campo_precio_final', '4000');
      await tocar(tester, find.text('Guardar precio'));
      await tocar(tester, find.text('Guardar'));
      expect(servidor.catalogo['7790001']!['precio_venta'], 4000.0);
      expect(clave('campo_precio_final'), findsNothing, reason: 'la hoja se cerró');
      expect(find.text(r'$ 4.000'), findsOneWidget);
      expect(find.text('Así quedó recién.'), findsOneWidget);
      expect(clave('voz_leer'), findsNothing, reason: 'la frase decía el precio de antes');
      expect(boca.dicho, hasLength(1));
      await terminar(tester);
    });

    testWidgets('mirar sin cambiar nada deja la respuesta como estaba', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'la yerba', _abre('producto', codigo: '7790001'));
      await tocar(tester, clave('voz_abrir'));
      await tester.tapAt(const Offset(200, 40));
      await tester.pumpAndSettle();
      expect(leido(tester), contains(r'$ 4.200'));
      await terminar(tester);
    });

    for (final (pantalla, a) in [('ventas', 'Inicio'), ('mas_vendidos', 'Inicio'), ('metodos_de_pago', 'Inicio'), ('alertas', 'Alertas')]) {
      testWidgets('$pantalla: vuelve a la pestaña $a', (tester) async {
        await arrancar(tester);
        await irA(tester, 'Stock');
        await tocar(tester, find.byTooltip('Preguntar hablando').hitTestable());
        await preguntar(tester, 'cuánto vendí hoy', _abre(pantalla));
        await tocar(tester, clave('voz_abrir'));
        expect(find.byType(PantallaVoz), findsNothing);
        expect(pestana(tester), a);
        await terminar(tester);
      });
    }

    for (final (pantalla, tipo) in [
      ('ofertas', PantallaOfertas),
      ('vencimientos', PantallaVencimientosLeo),
      ('quitados', PantallaQuitados),
      ('depositos', PantallaDepositosLeo),
      ('filtros', PantallaFiltros),
    ]) {
      testWidgets(pantalla, (tester) async {
        await abrir(tester);
        await preguntar(tester, 'qué hay', _abre(pantalla));
        await tocar(tester, clave('voz_abrir'));
        expect(find.byType(tipo), findsOneWidget);
        await atras(tester);
        expect(find.byType(PantallaVoz), findsOneWidget, reason: 'al volver sigue la charla');
        expect(leido(tester), isNotEmpty);
        await terminar(tester);
      });
    }

    testWidgets('un filtro', (tester) async {
      servidor.guardarFiltroPorFuera('Mayonesas', ['7790001']);
      await abrir(tester);
      await preguntar(tester, 'el filtro', _abre('filtro', nombre: 'Mayonesas'));
      await tocar(tester, clave('voz_abrir'));
      expect(tester.widget<PantallaFiltro>(find.byType(PantallaFiltro)).nombre, 'Mayonesas');
      await terminar(tester);
    });

    testWidgets('una que esta app todavía no tiene: sin botón', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'algo nuevo', _abre('marcianos'));
      expect(clave('voz_abrir'), findsNothing);
      expect(leido(tester), isNotEmpty);
      await terminar(tester);
    });
  });

  group('cuando algo no anda', () {
    testWidgets('con una PC sin actualizar lo dice, y no ofrece preguntar', (tester) async {
      servidor.contrato5 = false;
      await abrir(tester);
      oido.dice('cuánto vendí hoy');
      await tester.pumpAndSettle();
      expect(find.text('Falta actualizar la PC del local'), findsOneWidget);
      expect(clave('voz_microfono'), findsNothing);
      expect(clave('voz_escribir'), findsNothing);
      await terminar(tester);
    });

    testWidgets('sin señal: qué pasó, y la misma pregunta con un toque', (tester) async {
      await abrir(tester);
      servidor.sinSenal = true;
      oido.dice('cuánto vendí hoy');
      await tester.pumpAndSettle();
      expect(find.textContaining('No se pudo conectar'), findsOneWidget);
      servidor
        ..sinSenal = false
        ..respuestasVoz.add(vozVentas());
      await tocar(tester, find.text('Preguntar de nuevo'));
      expect(leido(tester), contains('Hoy vendiste'));
      expect(find.textContaining('No se pudo conectar'), findsNothing);
      await terminar(tester);
    });

    testWidgets('por qué contestó sin la inteligencia artificial', (tester) async {
      await abrir(tester);
      await preguntar(tester, 'jsjs', vozNoEntendi());
      expect(find.text(vozNoEntendi()['aviso']['texto'] as String), findsOneWidget);
      await terminar(tester);
    });
  });

  testWidgets('se puede cancelar mientras busca', (tester) async {
    final demora = Completer<void>();
    await abrir(tester);
    servidor
      ..demoraVoz = demora.future
      ..respuestasVoz.add(vozPrecio());
    oido.dice('a cuánto está la natura');
    await tester.pump(const Duration(milliseconds: 100));
    expect(estado(tester), 'Buscando…');
    await tester.tap(clave('voz_microfono'));
    demora.complete();
    await tester.pumpAndSettle();
    expect(estado(tester), 'Tocá y preguntá');
    expect(clave('voz_leer'), findsNothing);
    expect(boca.dicho, isEmpty);
    await terminar(tester);
  });

  testWidgets('el parlante la calla en el momento, y queda así para la próxima', (tester) async {
    await abrir(tester);
    boca.despacio = true;
    await preguntar(tester, 'a cuánto está la natura', vozPrecio());
    expect(boca.hablando, isTrue);
    expect(find.text('Callar'), findsOneWidget);
    await tocar(tester, clave('voz_alta'));
    expect(boca.hablando, isFalse);
    expect(ajustes.vozAlta, isFalse);
    await preguntar(tester, 'a cuánto está la natura', vozPrecio());
    expect(boca.dicho, hasLength(1));
    expect(leido(tester), contains(r'$ 4.200'));
    // pedirlo a mano la hace hablar igual
    boca.despacio = false;
    await tocar(tester, clave('voz_repetir'));
    expect(boca.dicho, hasLength(2));
    await terminar(tester);
  });

  testWidgets('«Callar» corta la voz y deja la respuesta', (tester) async {
    await abrir(tester);
    boca.despacio = true;
    await preguntar(tester, 'a cuánto está la natura', vozPrecio());
    await tocar(tester, find.text('Callar'));
    expect(boca.hablando, isFalse);
    expect(leido(tester), contains(r'$ 4.200'));
    expect(ajustes.vozAlta, isTrue);
    await terminar(tester);
  });

  testWidgets('salir, o mandar la app al fondo, apaga el micrófono y la voz', (tester) async {
    await abrir(tester);
    expect(oido.abierto, isTrue);
    await atras(tester);
    expect(oido.abierto, isFalse);

    await tocar(tester, clave('boton_preguntar'));
    expect(oido.abierto, isTrue);
    for (final s in [AppLifecycleState.inactive, AppLifecycleState.hidden, AppLifecycleState.paused]) {
      tester.binding.handleAppLifecycleStateChanged(s);
    }
    expect(oido.abierto, isFalse);
    for (final s in [AppLifecycleState.hidden, AppLifecycleState.inactive, AppLifecycleState.resumed]) {
      tester.binding.handleAppLifecycleStateChanged(s);
    }
    await tester.pumpAndSettle();
    expect(estado(tester), 'Tocá y preguntá');
    await terminar(tester);
  });

  testWidgets('hay un micrófono en todas las pestañas', (tester) async {
    await arrancar(tester);
    for (final p in ['Stock', 'Precios', 'Facturas', 'Alertas']) {
      await irA(tester, p);
      await tocar(tester, find.byTooltip('Preguntar hablando').hitTestable());
      expect(oido.abierto, isTrue, reason: p);
      await atras(tester);
    }
    await terminar(tester);
  });

  // Si algo no entra, Flutter lo dibuja cortado y la prueba falla sola.
  testWidgets('en un celular chico y con la letra grande entra todo', (tester) async {
    await arrancar(tester);
    tester.view.physicalSize = const Size(720, 1280);
    tester.view.devicePixelRatio = 2;
    tester.platformDispatcher.textScaleFactorTestValue = 1.5;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpAndSettle();

    await tocar(tester, clave('boton_preguntar'));
    await preguntar(tester, 'a cuánto está la mayonesa natura', vozCual());
    expect(oido.abierto, isTrue);
    expect(tester.getSize(clave('voz_microfono')).height, lessThan(70), reason: 'el lugar es para la respuesta');
    await preguntar(tester, 'la grande', vozConApodo());
    await preguntar(tester, 'cuánto vendí hoy', vozVentas());
    await preguntar(tester, 'jsjs', vozNoEntendi());
    oido.noDiceNada();
    await tester.pumpAndSettle();
    boca.despacio = true;
    await tocar(tester, clave('voz_repetir'));
    expect(find.text('Callar'), findsOneWidget);

    servidor.conMicrosoft = true;
    await tocar(tester, clave('voz_ajustes'));
    await bajarHasta(tester, find.textContaining('nunca precios, costos ni ventas'));
    await terminar(tester);
  });

  group('los ajustes', () {
    Future<void> abrirAjustes(WidgetTester tester) async {
      await arrancar(tester);
      await tester.tap(find.byTooltip('Ajustes').hitTestable());
      await tester.pumpAndSettle();
      await tocar(tester, clave('ajustes_voz'));
    }


    testWidgets('se llega también desde la charla, y deja de escuchar', (tester) async {
      await abrir(tester);
      await tocar(tester, clave('voz_ajustes'));
      expect(find.text('Ajustes de la voz'), findsOneWidget);
      expect(oido.abierto, isFalse);
      await terminar(tester);
    });

    testWidgets('sin la cuenta de Microsoft habla el celular, y dice de dónde salen las otras', (tester) async {
      await abrirAjustes(tester);
      expect(clave('voz_elena'), findsNothing);
      expect(tester.widget<RadioGroup<String>>(find.byType(RadioGroup<String>)).groupValue, 'celular');
      expect(find.textContaining('cuando se carga la cuenta de Microsoft'), findsOneWidget);
      await tocar(tester, clave('probar_celular'));
      expect(boca.dicho, hasLength(1));
      expect(ajustes.voz, 'elena', reason: 'el día que esté, contesta ella');
      await terminar(tester);
    });

    testWidgets('con la cuenta, se escuchan antes de elegir', (tester) async {
      servidor.conMicrosoft = true;
      await abrirAjustes(tester);
      expect(tester.widget<RadioGroup<String>>(find.byType(RadioGroup<String>)).groupValue, 'elena');
      await tocar(tester, find.text('Rápida'));
      await tocar(tester, clave('probar_tomas'));
      expect(boca.sonado, ['mp3 muestra tomas']);
      expect(boca.velocidades, [VelocidadVoz.rapida.valor]);
      expect(ajustes.voz, 'elena', reason: 'escuchar no es elegir');
      await tocar(tester, find.text('Tomás'));
      expect(ajustes.voz, 'tomas');
      await terminar(tester);
    });

    testWidgets('si Microsoft no contesta, probarla lo dice', (tester) async {
      servidor.conMicrosoft = true;
      await abrirAjustes(tester);
      servidor.microsoftCaido = true;
      await tocar(tester, clave('probar_elena'));
      expect(find.byType(SnackBar), findsOneWidget);
      expect(boca.sonado, isEmpty);
      await terminar(tester);
    });

    testWidgets('cómo le dice a cada producto: se ve y se olvida', (tester) async {
      await abrirAjustes(tester);
      final dicho = servidor.apodos.first['dicho'] as String;
      expect(find.text('«$dicho»'), findsOneWidget);
      expect(find.text(servidor.apodos.first['nombre'] as String), findsOneWidget);
      await tocar(tester, find.byTooltip('Olvidar «$dicho»'));
      await tocar(tester, find.text('Olvidar'));
      expect(servidor.apodos, isEmpty);
      expect(find.text('«$dicho»'), findsNothing);
      expect(find.textContaining('Todavía nada'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('dice si tiene la inteligencia artificial cargada', (tester) async {
      servidor.conIa = false;
      await abrirAjustes(tester);
      await bajarHasta(tester, find.text('Sin la inteligencia artificial'));
      await terminar(tester);
    });

    testWidgets('con una PC sin actualizar, lo de este celular se puede cambiar igual', (tester) async {
      servidor.contrato5 = false;
      await abrirAjustes(tester);
      expect(find.textContaining('correr el Actualizador'), findsOneWidget);
      await tocar(tester, clave('voz_alta_ajuste'));
      expect(ajustes.vozAlta, isFalse);
      await terminar(tester);
    });
  });
}

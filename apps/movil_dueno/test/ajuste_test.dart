// Ajustar los precios de varios juntos eligiendo qué se mueve (contrato 4):
// el costo, la ganancia, o la misma ganancia para todos. Como los usa Leo,
// desde Precios y desde un filtro, también cuando se corta la señal.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/api/modelos.dart';
import 'package:panel_dueno/pantallas/ajuste.dart';

import 'app_de_prueba.dart';

const aplicarAjuste = 'POST /api/ajustes/aplicar';
const aplicarGanancia = 'POST /api/ganancia/aplicar';

void main() {
  prepararApp();

  const cafe = '7790002', yerba = '7790001', coca = '7790003';

  Map<String, dynamic> producto(String codigo) => servidor.catalogo[codigo]!;
  List<dynamic> numeros(String codigo) =>
      [producto(codigo)['precio_venta'], producto(codigo)['precio_compra'], producto(codigo)['margen_ganancia']];

  Finder enFila(String fila, String texto) => find.descendant(of: clave(fila), matching: find.text(texto));

  /// Desde Precios: con [solo] se eligen esos productos; si no, todos.
  Future<void> abrirAjuste(WidgetTester tester, {List<String> solo = const []}) async {
    await arrancar(tester);
    await irA(tester, 'Precios');
    for (final nombre in solo) {
      await tester.tap(find.descendant(of: find.widgetWithText(ListTile, nombre), matching: find.byType(Checkbox)));
      await tester.pumpAndSettle();
    }
    await tocar(tester, find.textContaining(solo.isEmpty ? 'Ajustar los' : 'Ajustar ${solo.length} seleccionados'));
  }

  Future<void> pedir(WidgetTester tester, QueAjustar que, String valor) async {
    await tocar(tester, clave('ajuste_${que.name}'));
    await escribir(tester, 'ajuste_valor', valor);
    await tocar(tester, clave('ver_como_quedan'));
  }

  Future<void> aplicar(WidgetTester tester) async {
    await tocar(tester, clave('aplicar_ajuste'));
    await tocar(tester, find.text('Aplicar'));
  }

  const lasDos = ['Café Molido 500g', 'Yerba Mate 1kg'];

  group('ajuste', () {
    testWidgets('al costo: suben el costo y la venta, la ganancia queda igual', (tester) async {
      await abrirAjuste(tester);
      expect(find.text('Ajustar 4 precios'), findsOneWidget);
      expect(clave('ajuste_valor'), findsNothing, reason: 'primero hay que decir qué se mueve: nada viene elegido');
      expect(habilitado(tester, clave('ver_como_quedan')), isFalse);

      await pedir(tester, QueAjustar.costo, '10');
      expect(find.text('+10 % al costo'), findsOneWidget);
      expect(find.text('la ganancia queda igual · redondeado a la centena superior'), findsOneWidget);
      expect(enFila('previa_$yerba', r'venta $ 3.500 → $ 3.900'), findsOneWidget);
      expect(enFila('previa_$yerba', r'costo $ 2.420 → $ 2.662'), findsOneWidget);
      expect(enFila('previa_$yerba', 'ganancia 44,63 %'), findsOneWidget);
      expect(find.text('2 no tienen precio de costo cargado: se les ajusta el precio de venta.'), findsOneWidget);
      expect(find.text('Uno no tiene precio de venta: queda igual.'), findsOneWidget, reason: 'el alfajor, en \$ 0');
      expect(servidor.cuerpos[aplicarAjuste], isNull, reason: 'mirar no cambia nada');

      expect(find.text('Aplicar a 3 productos'), findsOneWidget);
      await tocar(tester, clave('aplicar_ajuste'));
      expect(find.text('¿Aplicar +10 % al costo?'), findsOneWidget);
      await tocar(tester, find.text('Aplicar'));
      final cuerpo = enviados(aplicarAjuste).single;
      expect([cuerpo['sobre'], cuerpo['porcentaje'], cuerpo['monto_fijo'], cuerpo['redondear']],
          ['costo', 10.0, null, true]);
      expect({for (final p in cuerpo['productos'] as List) p['codigo']: (p['precio'], p['costo'])},
          {cafe: (4300.0, 3000.0), yerba: (3500.0, 2420.0), coca: (2500.0, 0.0)},
          reason: 'con lo que Leo vio de cada uno, para que repetir no sume dos veces');
      expect(numeros(yerba), [3900.0, 2662.0, 44.63]);
      expect(find.text('Listo: 3 productos actualizados.'), findsOneWidget);
      expect(find.text(r'$ 3.900'), findsOneWidget, reason: 'la lista muestra el precio nuevo');
      await terminar(tester);
    });

    testWidgets('a la ganancia: el costo no se toca', (tester) async {
      await abrirAjuste(tester, solo: ['Yerba Mate 1kg']);
      expect(find.text('Ajustar el precio'), findsOneWidget);
      await pedir(tester, QueAjustar.ganancia, '10');
      expect(find.text('+10 % al precio de venta'), findsOneWidget);
      expect(enFila('previa_$yerba', 'ganancia 44,63 % → 61,16 %'), findsOneWidget);
      expect(find.textContaining('costo \$ 2.420 →'), findsNothing);
      await aplicar(tester);
      expect(enviados(aplicarAjuste).single['sobre'], 'ganancia');
      expect(numeros(yerba), [3900.0, 2420.0, 61.16]);
      expect(find.text('Listo: 1 producto actualizado.'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('por monto fijo, para abajo y sin redondear', (tester) async {
      await abrirAjuste(tester, solo: ['Yerba Mate 1kg']);
      await tocar(tester, clave('ajuste_ganancia'));
      await tocar(tester, find.text('Monto fijo'));
      await escribir(tester, 'ajuste_valor', '150');
      await tocar(tester, find.byTooltip('Cambiar signo'));
      expect(textoDe(tester, 'ajuste_valor'), '-150');
      await tocar(tester, find.text('Redondear a la centena superior'));
      await tocar(tester, clave('ver_como_quedan'));
      expect(find.text(r'−$ 150 al precio de venta'), findsOneWidget);
      expect(find.text('el costo queda igual · sin redondear'), findsOneWidget);
      await aplicar(tester);
      final cuerpo = enviados(aplicarAjuste).single;
      expect([cuerpo['porcentaje'], cuerpo['monto_fijo'], cuerpo['redondear']], [null, -150.0, false]);
      expect(producto(yerba)['precio_venta'], 3350.0);
      await terminar(tester);
    });

    testWidgets('la misma ganancia para todos: el precio sale del costo, y sin costo no se toca', (tester) async {
      await abrirAjuste(tester);
      await tocar(tester, clave('ajuste_costo'));
      await escribir(tester, 'ajuste_valor', '10');
      await tocar(tester, clave('ajuste_mismaGanancia'));
      expect(textoDe(tester, 'ajuste_valor'), '', reason: '10 % de aumento no es 10 % de ganancia');
      expect(find.text('Porcentaje'), findsNothing);
      await escribir(tester, 'ajuste_valor', '40');
      await tocar(tester, clave('ver_como_quedan'));
      expect(find.text('40 % de ganancia'), findsOneWidget);
      expect(find.text('2 no se tocan: sin precio de costo cargado.'), findsOneWidget);
      expect(enFila('previa_$coca', 'no se toca: sin precio de costo cargado'), findsOneWidget);
      expect(enFila('previa_$yerba', r'venta $ 3.500 → $ 3.400'), findsOneWidget);
      expect(enFila('previa_$yerba', 'ganancia 44,63 % → 40 %'), findsOneWidget);
      expect(find.text('Aplicar a 2 productos'), findsOneWidget);
      await aplicar(tester);
      expect(enviados(aplicarGanancia).single['margen'], 40.0);
      expect((enviados(aplicarGanancia).single['codigos'] as List).toSet(), {cafe, yerba});
      expect(numeros(yerba), [3400.0, 2420.0, 40.0]);
      expect(producto(coca)['precio_venta'], 2500.0);
      await terminar(tester);
    });

    testWidgets('la misma ganancia sin ningún costo cargado lo explica y no deja aplicar', (tester) async {
      await abrirAjuste(tester, solo: ['Coca Cola 2,25 L']);
      await pedir(tester, QueAjustar.mismaGanancia, '40');
      expect(find.textContaining('sin costo no hay ganancia que poner'), findsOneWidget);
      expect(find.text('No hay nada para cambiar'), findsOneWidget);
      expect(habilitado(tester, clave('aplicar_ajuste')), isFalse);
      await terminar(tester);
    });

    testWidgets('avisa antes lo que queda a pérdida o sube de más, y eso va primero', (tester) async {
      producto(yerba).addAll({'precio_venta': 3500.0, 'precio_compra': 3450.0, 'margen_ganancia': 1.45});
      producto(coca).addAll({'precio_venta': 50.0});
      await abrirAjuste(tester);
      await pedir(tester, QueAjustar.ganancia, '-10');
      expect(find.text('Uno queda por debajo del costo: se vendería a pérdida.'), findsOneWidget);
      expect(enFila('previa_$yerba', 'por debajo del costo'), findsOneWidget);
      expect(find.text('Uno no cambia: la rebaja es más chica que el redondeo a la centena.'), findsOneWidget);
      expect(tester.getTopLeft(clave('previa_$yerba')).dy, lessThan(tester.getTopLeft(clave('previa_$cafe')).dy),
          reason: 'aunque el café venga antes en la lista');

      await tocar(tester, clave('cambiar_ajuste'));
      expect(textoDe(tester, 'ajuste_valor'), '-10', reason: 'el número sigue ahí para corregirlo');
      await escribir(tester, 'ajuste_valor', '10');
      await tocar(tester, clave('ver_como_quedan'));
      expect(find.text('Uno sube más del doble de lo pedido, por el redondeo a la centena.'), findsOneWidget);
      expect(enFila('previa_$coca', r'venta $ 50 → $ 100'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('un porcentaje o una ganancia que no puede ser no se manda', (tester) async {
      await abrirAjuste(tester);
      await tocar(tester, clave('ajuste_costo'));
      for (final (texto, problema) in [
        ('501', 'El porcentaje tiene que estar entre −90 y 500.'), ('-91', 'El porcentaje tiene que estar entre −90 y 500.'),
        ('diez', 'Poné un número.'), ('0', null), ('', null),
      ]) {
        await escribir(tester, 'ajuste_valor', texto);
        expect(habilitado(tester, clave('ver_como_quedan')), isFalse, reason: 'con "$texto"');
        if (problema != null) expect(find.text(problema), findsOneWidget);
      }
      await tocar(tester, clave('ajuste_mismaGanancia'));
      await escribir(tester, 'ajuste_valor', '1001');
      expect(find.text('La ganancia tiene que estar entre −99 y 1000.'), findsOneWidget);
      await escribir(tester, 'ajuste_valor', '0');
      expect(habilitado(tester, clave('ver_como_quedan')), isTrue, reason: 'ganancia 0 es vender al costo');
      await terminar(tester);
    });

    testWidgets('uno que cambió mientras tanto no se toca, y se dice cuál', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      servidor.cambiarPorFuera(cafe, 'precio_venta', 4900.0); // p. ej. desde la laptop
      await aplicar(tester);
      expect(find.text('Uno no se tocó'), findsOneWidget);
      expect(find.text('Café Molido 500g: lo cambiaron desde otro lado mientras tanto.'), findsOneWidget);
      expect(find.text('Listo: 1 producto actualizado.'), findsOneWidget);
      await tocar(tester, find.text('Entendido'));
      expect(numeros(cafe), [4900.0, 3000.0, 43.33]);
      expect(numeros(yerba), [3900.0, 2662.0, 44.63]);
      await terminar(tester);
    });

    testWidgets('volver sin aplicar no pierde lo que se había elegido', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      await atras(tester);
      expect(clave('ajuste_valor'), findsOneWidget, reason: 'de la vista previa se vuelve a los datos');
      await atras(tester);
      expect(find.text('2 de 4 seleccionados'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('sin señal al abrir, lo dice y deja reintentar', (tester) async {
      await arrancar(tester);
      await irA(tester, 'Precios');
      servidor.sinSenal = true;
      await tocar(tester, find.textContaining('Ajustar los'));
      expect(find.textContaining('Revisá que esté prendida'), findsOneWidget);
      servidor.sinSenal = false;
      await tocar(tester, find.text('Reintentar'));
      expect(clave('ajuste_costo'), findsOneWidget);
      await terminar(tester);
    });
  });

  group('si se corta al aplicar', () {
    testWidgets('pero había llegado, mira la PC y lo da por hecho', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      servidor.cortarEscrituras = true;
      await aplicar(tester);
      expect(find.text('Listo: 2 productos actualizados.'), findsOneWidget);
      expect(enviados(aplicarAjuste), hasLength(1));
      expect(numeros(yerba), [3900.0, 2662.0, 44.63], reason: 'una sola vez');
      await terminar(tester);
    });

    testWidgets('y no había llegado, lo dice y se aplica de nuevo', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      servidor.cortarAjusteEn = 0;
      await aplicar(tester);
      expect(find.text('Se cortó la comunicación y no se aplicó. Tocá «Aplicar» de nuevo.'), findsOneWidget);
      expect(numeros(yerba), [3500.0, 2420.0, 44.63]);
      await aplicar(tester);
      expect(find.text('Listo: 2 productos actualizados.'), findsOneWidget);
      expect(numeros(yerba), [3900.0, 2662.0, 44.63]);
      await terminar(tester);
    });

    testWidgets('por la mitad: dice cuántos faltan y se completan sin sumar dos veces', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      servidor.cortarAjusteEn = 1;
      await aplicar(tester);
      expect(find.textContaining('ya cambió 1 y falta 1'), findsOneWidget);
      expect(find.text('Aplicar a 1 producto'), findsOneWidget);
      expect(clave('cambiar_ajuste'), findsNothing, reason: 'rehacer la cuenta les sumaría de nuevo a los que ya están');
      await aplicar(tester);
      expect(enviados(aplicarAjuste).last['productos'], hasLength(1), reason: 'solo el que faltaba');
      expect(find.text('Listo: 2 productos actualizados.'), findsOneWidget);
      expect([producto(cafe)['precio_compra'], producto(yerba)['precio_compra']], [3300.0, 2662.0]);
      await terminar(tester);
    });

    testWidgets('por la mitad y la PC termina sola: no se culpa a nadie de haberlos cambiado', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      servidor.cortarAjusteEn = 1;
      await aplicar(tester);
      servidor.terminarAjuste();
      await aplicar(tester);
      expect(find.text('Uno no se tocó'), findsNothing);
      expect(find.text('Listo: 2 productos actualizados.'), findsOneWidget);
      expect([producto(cafe)['precio_compra'], producto(yerba)['precio_compra']], [3300.0, 2662.0]);
      await terminar(tester);
    });

    testWidgets('y no vuelve la señal: no se sabe. Al volver, primero mira y no lo manda dos veces', (tester) async {
      await abrirAjuste(tester, solo: lasDos);
      await pedir(tester, QueAjustar.costo, '10');
      servidor
        ..cortarEscrituras = true
        ..sinSenalDespuesDelCorte = true;
      await aplicar(tester);
      expect(find.textContaining('no se sabe si se aplicó'), findsOneWidget);
      servidor
        ..cortarEscrituras = false
        ..sinSenal = false;
      await aplicar(tester);
      expect(find.text('Listo: 2 productos actualizados.'), findsOneWidget);
      expect(enviados(aplicarAjuste), hasLength(1));
      expect(numeros(yerba), [3900.0, 2662.0, 44.63]);
      await terminar(tester);
    });
  });

  group('desde un filtro', () {
    Finder enFiltro(String codigo) => find.byKey(ValueKey('en_filtro_$codigo'));
    Finder dice(String codigo, String texto) => find.descendant(of: enFiltro(codigo), matching: find.text(texto));

    Future<void> abrirFiltro(WidgetTester tester, List<String> codigos) async {
      servidor.guardarFiltroPorFuera('Promo', codigos);
      await arrancar(tester);
      await irA(tester, 'Precios');
      await tocar(tester, clave('boton_filtros'));
      await tocar(tester, find.text('Promo'));
    }

    testWidgets('cada producto muestra su costo, su ganancia y su precio', (tester) async {
      producto(yerba).addAll({'precio_compra': 3600.0, 'margen_ganancia': 0.0});
      await abrirFiltro(tester, [cafe, yerba, coca]);
      expect(dice(cafe, r'costo $ 3.000 · ganancia 43,33 %'), findsOneWidget);
      expect(dice(cafe, r'$ 4.300'), findsOneWidget, reason: 'el de lista: es el que se ajusta');
      expect(dice(coca, 'sin costo cargado'), findsOneWidget);
      final perdida = tester.widget<Text>(dice(yerba, r'costo $ 3.600 · ganancia -2,78 %'));
      expect(perdida.style?.color, isNotNull, reason: 'a pérdida se ve en rojo, como en la laptop');
      await terminar(tester);
    });

    testWidgets('después del ajuste la lista queda al día sin perder los cambios sin guardar', (tester) async {
      await abrirFiltro(tester, [cafe, yerba, coca]);
      await tocar(tester, find.descendant(of: enFiltro(coca), matching: find.byTooltip('Sacar del filtro')));
      await tocar(tester, find.text('Ajustar los 2 precios'));
      await pedir(tester, QueAjustar.costo, '10');
      await aplicar(tester);
      expect(find.text('Listo: 2 productos actualizados.'), findsOneWidget);
      expect(dice(yerba, r'costo $ 2.662 · ganancia 44,63 %'), findsOneWidget);
      expect(dice(yerba, r'$ 3.900'), findsOneWidget);
      expect(enFiltro(coca), findsNothing);
      expect(find.text('Guardar cambios'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('cambiar el precio de uno también lo pone al día en la lista', (tester) async {
      await abrirFiltro(tester, [cafe, yerba]);
      await tocar(tester, find.text('Yerba Mate 1kg'));
      await escribirYSeguir(tester, 'campo_precio_final', '3800');
      await tocar(tester, find.text('Guardar precio'));
      await tocar(tester, find.text('Guardar'));
      expect(dice(yerba, r'$ 3.800'), findsOneWidget);
      await terminar(tester);
    });

    testWidgets('si se sale sin saber cómo quedó, avisa que los precios pueden ser los de antes', (tester) async {
      await abrirFiltro(tester, [cafe, yerba, coca]);
      await tocar(tester, find.descendant(of: enFiltro(coca), matching: find.byTooltip('Sacar del filtro')));
      await tocar(tester, find.text('Ajustar los 2 precios'));
      await pedir(tester, QueAjustar.costo, '10');
      servidor
        ..cortarEscrituras = true
        ..sinSenalDespuesDelCorte = true;
      await aplicar(tester);
      await atras(tester);
      expect(find.text('¿Salir sin terminar?'), findsOneWidget);
      await tocar(tester, find.text('Salir'));
      expect(clave('aviso_precios_viejos'), findsOneWidget);
      expect(dice(yerba, r'$ 3.500'), findsOneWidget);

      servidor
        ..cortarEscrituras = false
        ..sinSenal = false;
      await tocar(tester, find.text('Actualizar'));
      expect(clave('aviso_precios_viejos'), findsNothing);
      expect(dice(yerba, r'$ 3.900'), findsOneWidget);
      expect(dice(yerba, r'costo $ 2.662 · ganancia 44,63 %'), findsOneWidget);
      expect(find.text('Guardar cambios'), findsOneWidget);
      await terminar(tester);
    });
  });

  group('lo que dice (sin pantalla)', () {
    FilaAjuste fila(String codigo, {bool ok = true, String? error, String? nota, bool sinCambio = false,
        bool bajoCosto = false, bool subeDeMas = false, bool corregido = false, double precio = 1000}) =>
        FilaAjuste(codigo: codigo, ok: ok, error: error, nota: nota, sinCambio: sinCambio, bajoCosto: bajoCosto,
            subeDeMas: subeDeMas, margenCorregido: corregido, precioAnterior: precio, precioNuevo: precio);

    test('lo pedido, en una línea', () {
      String texto(QueAjustar que, double valor, {bool porcentaje = true}) =>
          PedidoAjuste(que: que, valor: valor, porcentaje: porcentaje).texto;
      expect(texto(QueAjustar.costo, 10), '+10 % al costo');
      expect(texto(QueAjustar.costo, -5.5), '−5,5 % al costo');
      expect(texto(QueAjustar.ganancia, 200, porcentaje: false), r'+$ 200 al precio de venta');
      expect(texto(QueAjustar.mismaGanancia, 40), '40 % de ganancia');
    });

    test('los motivos de la PC se dicen para Leo', () {
      for (final (error, motivo) in [
        ('no encontrado', 'dado de baja o borrado'),
        ('no tiene precio de costo cargado: no se tocó', 'sin precio de costo cargado'),
        (r'el precio de venta quedaría en $ 0: no se tocó', r'el precio de venta quedaría en $ 0'),
        ('el precio cambió mientras tanto (era 100.0, ahora es 200.0): no se tocó',
            'lo cambiaron desde otro lado mientras tanto'),
        (null, 'la PC no dijo por qué'),
      ]) {
        expect(motivoSinTocar(fila('a', ok: false, error: error)), motivo);
      }
    });

    test('los avisos: lo grave primero, uno por motivo', () {
      final vista = [
        fila('a'), fila('b', bajoCosto: true), fila('c', bajoCosto: true), fila('d', subeDeMas: true),
        fila('e', ok: false, error: 'no encontrado'), fila('f', ok: false, error: 'no encontrado'),
        fila('g', nota: 'sin precio de costo cargado: se ajustó el precio de venta'), fila('h', corregido: true),
        fila('i', sinCambio: true), fila('j', sinCambio: true, precio: 0),
      ];
      final avisos = avisosDelAjuste(vista, QueAjustar.costo);
      expect([for (final a in avisos) if (a.grave) a.texto],
          ['2 quedan por debajo del costo: se venderían a pérdida.']);
      expect(avisos.first.grave, isTrue);
      expect([for (final a in avisos) a.texto], contains('2 no se tocan: dado de baja o borrado.'));
      expect(avisos, hasLength(7));
      expect(avisosDelAjuste([fila('a')], QueAjustar.costo), isEmpty, reason: 'si no hay nada raro, no molesta');
      expect(avisosDelAjuste([fila('i', sinCambio: true)], QueAjustar.mismaGanancia).single.texto,
          'Uno ya tiene esa ganancia: queda igual.');
      expect([for (final f in ordenarVista(vista)) f.codigo], ['e', 'f', 'b', 'c', 'd', 'g', 'h', 'a', 'i', 'j']);
    });
  });
}

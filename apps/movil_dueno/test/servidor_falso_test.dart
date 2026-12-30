// El servidor falso contesta como la PC de verdad: si su cuenta se aparta de
// la de pos_core, las pruebas de pantalla estarían probando otra cosa. Acá se
// le pasan los mismos productos de las respuestas reales del fixture.

import 'package:flutter_test/flutter_test.dart';

import 'servidor_falso.dart';

Map<String, dynamic> _ejemplo4(String nombre) => (fixture4['ejemplos'] as Map)[nombre] as Map<String, dynamic>;

/// El producto como estaba antes del ajuste, sacado de su propia fila.
Map<String, dynamic> _antes(Map<String, dynamic> fila) => {
      'codigo': fila['codigo'],
      'nombre': fila['nombre'],
      'precio_venta': fila['precio_anterior'],
      'precio_compra': fila['costo_anterior'],
      'margen_ganancia': fila['margen_anterior'],
      'oferta': fila['en_oferta'] == true ? const {} : null,
    };

void main() {
  test('el ajuste sobre el costo da lo mismo que bulk_edit, fila por fila', () {
    final e = _ejemplo4('ajuste_previsualizar');
    final filas = [for (final f in (e['respuestas'] as List).first as List) if (f['ok'] == true) f as Map<String, dynamic>];
    expect(filas, isNotEmpty);
    for (final f in filas) {
      expect(filaAjusteComoLaPc(_antes(f), sobre: 'costo', porcentaje: 10), f, reason: '${f['nombre']}');
    }
  });

  test('la misma ganancia para todos también', () {
    final e = _ejemplo4('ganancia_previsualizar');
    final filas = [for (final f in (e['respuestas'] as List).first as List) if (f['ok'] == true) f as Map<String, dynamic>];
    expect(filas, isNotEmpty);
    for (final f in filas) {
      expect(filaGananciaComoLaPc(_antes(f), 50), f, reason: '${f['nombre']}');
    }
  });

  test('la cuenta de la hoja de precios con otro IVA', () {
    final e = _ejemplo4('recalcular_iva');
    expect(recalcularComoLaPc(e['pedido'] as Map<String, dynamic>, iva: 10.5), (e['respuestas'] as List).first);
  });
}

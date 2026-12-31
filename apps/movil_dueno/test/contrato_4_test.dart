// El contrato de la API del celular, del lado de la app: lo que sumó el 4 (lo
// que Leo hacía en la laptop y le faltaba en el celular).
//
// test/fixtures/contrato_api_celular_v4.json lo escribe el backend y lo valida
// tests/test_api_celular_contrato_4.py contra la API de verdad. Lo mismo que
// contrato_test.dart: cada variante de cada respuesta pasa por el cliente real,
// y el cuerpo que manda la app es exactamente el que la API acepta.

import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/api/cliente_api.dart';
import 'package:panel_dueno/api/modelos.dart';

import 'contrato_comun.dart';
import 'servidor_falso.dart' show fixture4;

Map<String, dynamic> _pedido(String ejemplo) =>
    ((fixture4['ejemplos'] as Map)[ejemplo] as Map)['pedido'] as Map<String, dynamic>;

void _verificarFilas(List<FilaAjuste> filas, List<dynamic> j) {
  expect(filas, hasLength(j.length));
  for (var i = 0; i < filas.length; i++) {
    final f = filas[i], e = j[i] as Map<String, dynamic>;
    expect(f.codigo, e['codigo']);
    expect(f.nombre, e['nombre']);
    expect(f.ok, e['ok']);
    expect(f.error, e['error']);
    if (!f.ok) {
      expect(f.cambioMientrasTanto, (e['error'] as String).contains('cambió mientras tanto'));
      continue;
    }
    expect([f.precioAnterior, f.precioNuevo], [n(e['precio_anterior']), n(e['precio_nuevo'])]);
    expect([f.costoAnterior, f.costoNuevo], [n(e['costo_anterior']), n(e['costo_nuevo'])]);
    expect([f.margenAnterior, f.margenNuevo], [n(e['margen_anterior']), n(e['margen_nuevo'])]);
    expect([f.sinCambio, f.bajoCosto, f.subeDeMas, f.margenCorregido, f.enOferta],
        [e['sin_cambio'], e['bajo_costo'], e['sube_de_mas'], e['margen_corregido'], e['en_oferta']]);
    expect(f.nota, e['nota']);
  }
}

void _verificarOfertaGuardada(OfertaGuardada o, Map<String, dynamic> j) {
  expect([o.id, o.codigo, o.nombre], [j['id'], j['codigo'], j['nombre']]);
  expect([o.tipoDescuento, o.valor, o.descripcion], [j['tipo_descuento'], n(j['valor']), j['descripcion']]);
  expect(TipoOferta.values.map((t) => t.clave), contains(o.tipoDescuento));
  expect([o.fechaInicio, o.fechaFin, o.diasRestantes], [j['fecha_inicio'], j['fecha_fin'], j['dias_restantes']]);
  expect([o.estado, o.vigente], [j['estado'], j['vigente']]);
  expect([o.precioNormal, o.precioConDescuento, o.precioQueCobra],
      [n(j['precio_normal']), n(j['precio_con_descuento']), n(j['precio_que_cobra'])]);
  expect(o.repetida, j['repetida'] ?? false);
}

void _verificarVencimiento(Vencimiento v, Map<String, dynamic> j) {
  expect([v.id, v.codigo, v.nombre, v.fecha, v.diasRestantes, v.estado],
      [j['id'], j['codigo'], j['nombre'], j['fecha'], j['dias_restantes'], j['estado']]);
  expect([v.cantidad, v.depositoId, v.deposito, v.nota, v.usuario, v.creadoEn],
      [j['cantidad'], j['deposito_id'], j['deposito'], j['nota'], j['usuario'], j['creado_en']]);
  expect([v.resuelto, v.resolucion, v.resueltoPor, v.resueltoEn, v.productoActivo],
      [j['resuelto'], j['resolucion'], j['resuelto_por'], j['resuelto_en'], j['producto_activo']]);
  expect([v.repetida, v.junto], [j['repetida'] ?? false, j['junto'] ?? false]);
}

void _verificarNumeros(VistaVencimientos v, Map<String, dynamic> j) => expect(
    [v.diasAviso, v.hoy, v.vencidos, v.porVencer, v.pendientes],
    [j['dias_aviso'], j['hoy'], j['vencidos'], j['por_vencer'], j['pendientes']]);

const _panLactal = ProductoNuevo(
    codigo: '7790300',
    nombre: 'Pan lactal 500g',
    precioVenta: 1436.5,
    stockInicial: 6,
    categoria: 'PANIFICADOS',
    costoSinIva: 1000,
    precioCosto: 1105,
    margen: 30);

const _codigosAjuste = ['7790001', '7790008', '7790002', '7790004', '7790007', '0000000'];
const _codigosGanancia = ['7790001', '7790002', '7790004', '0000000'];

final _casos = <String, Caso>{
  'ficha_guardar': Caso(
      (api) => api.guardarFicha('7790001',
          const FichaProducto(nombre: ' Yerba Mate Suave 1kg ', categoria: 'ALMACEN', subrubro: 'YERBAS'),
          esperada: const FichaProducto(nombre: 'Yerba Mate 1kg', categoria: 'ALMACEN', subrubro: 'INFUSIONES')),
      (r, j) => verificarProducto(r as Producto, j as Map<String, dynamic>)),
  'error_409_ficha': Caso((api) => api.guardarFicha(
      '7790001', const FichaProducto(nombre: 'Yerba Mate 1kg', categoria: 'ALMACEN', subrubro: 'YERBAS'),
      esperada: const FichaProducto(nombre: 'Yerba Mate Suave 1kg', categoria: 'ALMACEN', subrubro: 'YERBAS'))),
  'recalcular_iva': Caso(
      (api) => api.recalcularPrecios(cambio: 'costo_sin_iva', costoSinIva: '1.000', margen: '30', iva: 10.5),
      (r, j) => verificarValores(r as ValoresPrecio, j as Map<String, dynamic>)),
  'alta_con_costos': Caso((api) => api.crearProducto(_panLactal), (r, j) {
    final p = r as Producto;
    verificarProducto(p, j as Map<String, dynamic>);
    // la segunda variante es un alta sin costos: así se nota una PC que no los guardó
    expect(_panLactal.costosGuardados(p), j['precio_compra'] > 0);
    for (final m in j['movimientos'] as List) {
      verificarMovimiento(Movimiento.fromJson(m as Map<String, dynamic>), m);
    }
  }),
  'ajuste_previsualizar': Caso(
      (api) => api.previsualizarAjuste(_codigosAjuste, sobre: SobreAjuste.costo, porcentaje: 10),
      (r, j) => _verificarFilas(r as List<FilaAjuste>, j as List)),
  'ajuste_aplicar': Caso(
      (api) => api.aplicarAjuste({
            '7790001': (precio: 3500, costo: 2420),
            '7790008': (precio: 3000, costo: 2420),
            '7790002': (precio: 4300, costo: 3000),
            '7790004': (precio: 1000, costo: 0),
            '7790007': (precio: 0, costo: 0),
          }, sobre: SobreAjuste.costo, porcentaje: 10),
      (r, j) => _verificarFilas(r as List<FilaAjuste>, j as List)),
  'ganancia_previsualizar': Caso((api) => api.previsualizarGanancia(_codigosGanancia, margen: 50),
      (r, j) => _verificarFilas(r as List<FilaAjuste>, j as List)),
  'ganancia_aplicar': Caso((api) => api.aplicarGanancia(_codigosGanancia, margen: 50),
      (r, j) => _verificarFilas(r as List<FilaAjuste>, j as List)),
  'ofertas': Caso((api) => api.ofertas(), (r, j) {
    final lista = r as List<OfertaGuardada>;
    expect(lista, hasLength((j as List).length));
    for (var i = 0; i < lista.length; i++) {
      _verificarOfertaGuardada(lista[i], j[i] as Map<String, dynamic>);
    }
  }),
  'ofertas_anteriores': Caso((api) => api.ofertas(anteriores: true), (r, j) {
    final lista = r as List<OfertaGuardada>;
    expect(lista, hasLength((j as List).length));
    for (var i = 0; i < lista.length; i++) {
      _verificarOfertaGuardada(lista[i], j[i] as Map<String, dynamic>);
      expect(lista[i].activa, isFalse);
    }
  }),
  'oferta_previsualizar': Caso(
      (api) => api.previsualizarOferta('7790005', tipo: TipoOferta.porcentaje, valor: 20, dias: 7), (r, j) {
    final v = r as VistaOferta;
    expect([v.codigo, v.nombre, v.tipoDescuento, v.valor, v.dias],
        [j['codigo'], j['nombre'], j['tipo_descuento'], n(j['valor']), j['dias']]);
    expect([v.fechaInicio, v.fechaFin], [j['fecha_inicio'], j['fecha_fin']]);
    expect([v.precioNormal, v.precioConDescuento, v.precioCosto, v.precioQueCobra],
        [n(j['precio_normal']), n(j['precio_con_descuento']), n(j['precio_costo']), n(j['precio_que_cobra'])]);
    expect([v.bajoCosto, v.noBaja], [j['bajo_costo'], j['no_baja']]);
    verificarOferta(v.ofertaActual, j['oferta_actual']);
  }),
  'oferta_crear': Caso(
      (api) => api.crearOferta('7790005',
          tipo: TipoOferta.porcentaje, valor: 20, dias: 7, descripcion: ' Finde ', precioNormal: 900),
      (r, j) => _verificarOfertaGuardada(r as OfertaGuardada, j as Map<String, dynamic>)),
  'oferta_cancelar': Caso((api) => api.cancelarOferta(4),
      (r, j) => _verificarOfertaGuardada(r as OfertaGuardada, j as Map<String, dynamic>)),
  'error_404_oferta': Caso((api) => api.cancelarOferta(99999)),
  'umbrales_propios': Caso((api) => api.umbralesPropios(), (r, j) {
    final u = r as UmbralesPropios;
    expect(u.total, j['total']);
    expect([for (final x in u.lista) [x.codigo, x.nombre, x.stock, x.stockMinimo, x.stockMaximo, x.activo]], [
      for (final x in j['lista'] as List)
        [x['codigo'], x['nombre'], x['stock'], x['stock_minimo'], x['stock_maximo'], x['activo']],
    ]);
  }),
  'umbral_propio_guardar': Caso((api) => api.guardarUmbralPropio('7790001', 44, 0),
      (r, j) => verificarProducto(r as Producto, j as Map<String, dynamic>)),
  'umbral_propio_quitar': Caso((api) => api.quitarUmbralPropio('7790001'),
      (r, j) => verificarProducto(r as Producto, j as Map<String, dynamic>)),
  'vencimiento_anotar': Caso(
      (api) => api.anotarVencimiento('7790001', DateTime.parse(_pedido('vencimiento_anotar')['fecha'] as String),
          cantidad: 6, depositoId: 1, nota: 'Las de arriba', operacion: 'op-leo-0001'),
      (r, j) => _verificarVencimiento(r as Vencimiento, j as Map<String, dynamic>)),
  'vencimientos': Caso((api) => api.vencimientos(), (r, j) {
    final v = r as VistaVencimientos;
    _verificarNumeros(v, j as Map<String, dynamic>);
    final lista = j['lista'] as List;
    expect(v.lista, hasLength(lista.length));
    for (var i = 0; i < lista.length; i++) {
      _verificarVencimiento(v.lista[i], lista[i] as Map<String, dynamic>);
    }
  }),
  'vencimiento_resolver': Caso((api) => api.resolverVencimiento(2, motivo: 'Se tiró o se devolvió'),
      (r, j) => _verificarVencimiento(r as Vencimiento, j as Map<String, dynamic>)),
  'vencimientos_dias': Caso((api) => api.guardarDiasDeAviso(3),
      (r, j) => _verificarNumeros(r as VistaVencimientos, j as Map<String, dynamic>)),
  'lineas_eliminadas': Caso((api) => api.lineasEliminadas(), (r, j) {
    final l = r as LineasEliminadas;
    expect([l.total, l.lineasHoy, l.importeHoy], [j['total'], j['hoy']['lineas'], n(j['hoy']['importe'])]);
    expect([
      for (final x in l.lista)
        [x.fechaHora, x.codigo, x.nombre, x.cantidad, x.precioUnitario, x.subtotal, x.usuario, x.origen],
    ], [
      for (final x in j['lista'] as List)
        [
          x['fecha_hora'],
          x['codigo'],
          x['nombre'],
          x['cantidad'],
          n(x['precio_unitario']),
          n(x['subtotal']),
          x['usuario'],
          x['origen'],
        ],
    ]);
  }),
};

void main() {
  test('el fixture es de un contrato que la app entiende, con la misma firma', () {
    expect(fixture4['contrato'], 4);
    expect(contratoApp, greaterThanOrEqualTo(4));
    expect(fixture4['firma'], firmaApi);
  });

  probarContrato(fixture4, _casos);
}

// El contrato de la API del celular, del lado de la app: lo del contrato 3.
// Lo que sumó el 4 está en contrato_4_test.dart.
//
// test/fixtures/contrato_api_celular_v3.json lo escribe el backend y lo
// valida tests/test_api_celular_contrato.py contra la API de verdad. Acá se
// pasa CADA variante de CADA respuesta por el cliente real (ClienteApi →
// modelos.dart): si la API cambia una clave, un tipo o una ruta y nadie
// actualiza la app, esto falla en vez de fallar en el celular de Leo.
// (El fixture del 3 ya no cambia: es lo que contesta una PC sin actualizar, y
// la app nueva tiene que seguir entendiéndola.)

import 'package:flutter_test/flutter_test.dart';
import 'package:panel_dueno/api/cliente_api.dart';
import 'package:panel_dueno/api/modelos.dart';

import 'contrato_comun.dart';
import 'servidor_falso.dart' show fixture;

Map<String, dynamic> get _ejemplos => fixture['ejemplos'] as Map<String, dynamic>;

void _verificarResultadoStock(ResultadoStock r, Map<String, dynamic> j) {
  expect(r.codigo, j['codigo']);
  expect(r.nombre, j['nombre']);
  expect(r.stockNuevo, j['stock_nuevo']);
  expect(r.stockMinimo, j['stock_minimo']);
  expect(r.stockMaximo, j['stock_maximo']);
  expect(r.ventasPendientes.lineas, j['ventas_pendientes']['lineas']);
  expect(r.ventasPendientes.unidades, j['ventas_pendientes']['unidades']);
}

void _verificarPrecios(PreciosProducto p, Map<String, dynamic> j) {
  expect(p.codigo, j['codigo']);
  expect(p.nombre, j['nombre']);
  expect(p.categoria, j['categoria']);
  expect(p.subrubro, j['subrubro']);
  expect(p.stock, j['stock']);
  verificarValores(p.valores, j);
  expect(p.precioVenta, n(j['precio_venta']));
  expect(p.precioEfectivo, n(j['precio_efectivo']));
  expect(p.actualizadoEn, j['actualizado_en']);
  // los crudos vuelven tal cual como "esperado": misma forma y mismos números
  expect(p.crudos.toJson(), j['crudos']);
  verificarOferta(p.oferta, j['oferta']);
}

void _verificarUmbrales(EstadoUmbrales u, Map<String, dynamic> j) {
  expect(u.stockMinimo, j['umbral_global']['stock_minimo']);
  expect(u.stockMaximo, j['umbral_global']['stock_maximo']);
  expect(u.existe, j['umbral_global']['existe']);
  expect(u.umbralesPropios, j['umbrales_propios']['total']);
  expect(u.umbralesInactivos, j['umbrales_propios']['inactivos']);
  expect(u.borradas, j['borradas']);
}

void _verificarConfig(ConfigAlertas c, Map<String, dynamic> j) {
  expect(c.telegramHabilitado, j['telegram']['habilitado']);
  expect(c.chatId, j['telegram']['chat_id_default']);
  expect(c.tokenConfigurado, j['telegram']['token_configurado']);
  expect(c.tokenMascara, j['telegram']['token_mascara']);
  expect(c.tokenMascara, anyOf('', '••••••••'), reason: 'el token viaja tapado ENTERO, nunca a medias');
  _verificarUmbrales(c.umbrales, j);
}

void _verificarCambios(List<CambioPrecio> r, List<dynamic> j) {
  expect(r, hasLength(j.length));
  for (var i = 0; i < r.length; i++) {
    final c = r[i], e = j[i] as Map<String, dynamic>;
    expect(c.codigo, e['codigo']);
    expect(c.ok, e['ok']);
    expect(c.nombre, e['nombre']);
    expect(c.anterior, n(e['precio_anterior']));
    expect(c.nuevo, n(e['precio_nuevo']));
    expect(c.error, e['error']);
    expect(c.quedaEnCero, e['queda_en_cero'] ?? false);
    expect(c.enOferta, e['en_oferta'] ?? false);
  }
}

void _verificarItem(ItemFactura i, Map<String, dynamic> j) {
  expect(i.indice, j['indice']);
  expect(i.codigo, j['codigo']);
  expect(i.nombre, j['nombre']);
  expect(i.cantidad, j['cantidad']);
  expect(i.precioCompra, n(j['precio_compra']));
  expect(i.existe, j['existe']);
  expect(i.nombreSistema, j['nombre_sistema']);
  expect(i.stockActual, j['stock_actual']);
  expect(i.precioCompraActual, n(j['precio_compra_actual']));
  expect(i.posibleDuplicado, j['posible_duplicado']);
  expect(i.precioSospechoso, j['precio_sospechoso']);
  expect(i.actualizarCosto, !(j['precio_sospechoso'] as bool), reason: 'con precio sospechoso arranca destildado');
  final emp = j['emparejamiento'];
  if (emp == null) {
    expect(i.emparejamiento, isNull);
  } else {
    final e = i.emparejamiento!;
    expect(e.motivo, emp['motivo']);
    expect(e.confianza, emp['confianza']);
    expect([for (final c in e.candidatos) [c.codigo, c.nombre, c.score]],
        [for (final c in emp['candidatos'] as List) [c['codigo'], c['nombre'], n(c['score'])]]);
    expect(e.sugerido?.codigo, emp['sugerido']?['codigo']);
    expect(e.demasiados, emp['motivo'] == 'demasiados');
    // un renglón emparejado por nombre NUNCA arranca tildado, aunque sea SEGURA
    expect(i.seleccionado, isFalse);
  }
}

void _verificarFiltro(FiltroResumen f, Map<String, dynamic> j) {
  expect(f.nombre, j['nombre']);
  expect(f.tipo, j['tipo']);
  expect(f.deCondiciones, j['tipo'] == 'condiciones');
  expect(f.cantidad, j['cantidad']);
  expect(f.creadoEn, j['creado_en']);
  expect(f.huella, j['huella']);
}

const _altaGalletitas = ProductoNuevo(
    codigo: '7790100',
    nombre: 'Galletitas de Agua 300g',
    precioVenta: 1500,
    stockInicial: 24,
    marca: 'Criollitas',
    proveedor: 'Distribuidora Sur',
    categoria: 'ALMACEN');

/// Las huellas que trae el fixture para cambiar y borrar "Promo verano".
String get _huellaCargada => ((_ejemplos['filtro_cambiar'] as Map)['pedido'] as Map)['huella'] as String;
String get _huellaGuardada =>
    Uri.parse((_ejemplos['filtro_borrar'] as Map)['ruta'] as String).queryParameters['huella']!;

final _itemsFactura = [
  ItemFactura(codigo: '7790002', nombre: 'CAFE MOLIDO X 500', cantidad: 12, precioCompra: 3000, existe: true),
  ItemFactura(codigo: '7790999', nombre: '?', cantidad: 1, precioCompra: null, existe: true),
];

final _casos = <String, Caso>{
  'salud': Caso((api) => api.salud(), (r, j) {
    final s = r as Salud;
    expect(s.servicio, firmaApi);
    expect(s.contrato, j['contrato']);
    expect(s.versionApi, j['version_api']);
    expect(s.compilado, j['compilado']);
    expect(s.nombreLocal, j['nombre_local']);
    expect(s.pinConfigurado, j['pin_configurado']);
    expect(s.loginDisponible, j['login_disponible']);
    expect(s.motivo, j['motivo']);
    expect(s.baseOk, j['base']['ok']);
    expect(s.baseDetalle, j['base']['detalle']);
  }),
  'login': Caso((api) => api.login('482915'), (r, j) {
    final s = r as Sesion;
    expect(s.token, j['token']);
    expect(s.usuario, j['usuario']);
    expect(s.expira.millisecondsSinceEpoch ~/ 1000, j['expira']);
  }),
  'yo': Caso((api) => api.yo(), (r, j) => expect(r, j['usuario'])),
  'dashboard': Caso((api) => api.dashboard(), (r, j) {
    final d = r as Dashboard;
    expect(d.totalHoy, n(j['hoy']['total']));
    expect(d.ticketsHoy, j['hoy']['tickets']);
    expect(d.ticketPromedio, n(j['hoy']['ticket_promedio']));
    expect([for (final m in d.porMetodo) [m.metodo, m.tickets, m.total]],
        [for (final m in j['hoy']['por_metodo'] as List) [m['metodo_pago'], m['tickets'], n(m['total'])]]);
    expect(d.ultimos7Dias, hasLength(7));
    expect([for (final v in d.ultimos7Dias) [v.dia, v.total, v.tickets]],
        [for (final v in j['ultimos_7_dias'] as List) [v['dia'], n(v['total']), v['tickets']]]);
    expect([for (final t in d.topProductos) [t.codigo, t.nombre, t.cantidad, t.importe]],
        [for (final t in j['top_productos'] as List) [t['codigo'], t['nombre'], t['cantidad'], n(t['importe'])]]);
    expect(d.alertasActivas, j['alertas_activas']);
    expect(d.telegramHabilitado, j['telegram_habilitado']);
  }),
  'productos': Caso((api) => api.productos(limite: 200), (r, j) {
    final lista = r as List<Producto>;
    expect(lista, hasLength((j as List).length));
    for (var i = 0; i < lista.length; i++) {
      verificarProducto(lista[i], j[i] as Map<String, dynamic>);
    }
  }),
  'producto': Caso((api) => api.producto('7790002'), (r, j) {
    verificarProducto(r as Producto, j as Map<String, dynamic>);
    // los movimientos del detalle se leen con el mismo modelo
    for (final m in j['movimientos'] as List) {
      verificarMovimiento(Movimiento.fromJson(m as Map<String, dynamic>), m);
    }
  }),
  'movimientos': Caso((api) => api.movimientos(), (r, j) {
    final lista = r as List<Movimiento>;
    expect(lista, hasLength((j as List).length));
    for (var i = 0; i < lista.length; i++) {
      verificarMovimiento(lista[i], j[i] as Map<String, dynamic>);
    }
  }),
  'stock_movimiento': Caso((api) => api.movimiento('7790002', 12, sumar: true, motivo: 'Reposición'),
      (r, j) => _verificarResultadoStock(r as ResultadoStock, j as Map<String, dynamic>)),
  'stock_lector': Caso((api) => api.lector('7790002'),
      (r, j) => _verificarResultadoStock(r as ResultadoStock, j as Map<String, dynamic>)),
  'precios_ver': Caso((api) => api.precios('7790001'),
      (r, j) => _verificarPrecios(r as PreciosProducto, j as Map<String, dynamic>)),
  'precios_recalcular': Caso(
      (api) => api.recalcularPrecios(
          cambio: 'precio_final', costoSinIva: 2000.0, precioCosto: 2420.0, margen: 44.63, precioFinal: '3.800'),
      (r, j) => verificarValores(r as ValoresPrecio, j as Map<String, dynamic>)),
  'precios_guardar': Caso(
      (api) => api.guardarPrecios(
          '7790001', const ValoresPrecio(costoSinIva: 2000, precioCosto: 2420, margen: 57.02, precioFinal: 3800),
          esperado: const CrudosPrecio(costoSinIva: 2000, precioCompra: 2420, margenGanancia: 44.63, precioVenta: 3500)),
      (r, j) {
    final c = r as CambioPrecios;
    _verificarPrecios(c.antes, j['antes'] as Map<String, dynamic>);
    _verificarPrecios(c.despues, j['despues'] as Map<String, dynamic>);
  }),
  'precios_previsualizar': Caso(
      (api) => api.previsualizarPrecios(['7790001', '7790002', '7790004', '0000000'], porcentaje: 10),
      (r, j) => _verificarCambios(r as List<CambioPrecio>, j as List)),
  'precios_aplicar': Caso(
      (api) => api.aplicarPrecios(['7790001', '7790002'],
          esperados: {'7790001': 3500, '7790002': 4300}, porcentaje: 10), (r, j) {
    _verificarCambios(r as List<CambioPrecio>, j as List);
    expect(r.where((c) => c.precioCambioMientrasTanto).map((c) => c.codigo), ['7790002']);
  }),
  'alertas': Caso((api) => api.alertas(), (r, j) {
    final lista = r as List<Alerta>;
    expect(lista, hasLength((j as List).length));
    for (var i = 0; i < lista.length; i++) {
      final a = lista[i], e = j[i] as Map<String, dynamic>;
      expect([a.codigo, a.nombre, a.stock, a.stockMinimo, a.stockMaximo, a.tipo, a.umbralPropio],
          [e['codigo'], e['nombre'], e['stock'], e['stock_minimo'], e['stock_maximo'], e['tipo'], e['umbral_propio']]);
      expect(a.ultimaAlerta, e['ultima_alerta_enviada']);
      expect(a.proximoAviso, e['proximo_aviso_desde']);
    }
  }),
  'config_alertas': Caso((api) => api.configAlertas(),
      (r, j) => _verificarConfig(r as ConfigAlertas, j as Map<String, dynamic>)),
  'config_telegram': Caso((api) => api.guardarTelegram(habilitado: false),
      (r, j) => _verificarConfig(r as ConfigAlertas, j as Map<String, dynamic>)),
  'telegram_probar': Caso((api) => api.probarTelegram(), (r, j) {
    final p = r as ResultadoPrueba;
    expect([p.ok, p.enviado, p.detalle], [j['ok'], j['enviado'], j['detalle']]);
  }),
  'umbrales_guardar': Caso((api) => api.guardarUmbrales(0, 0),
      (r, j) => _verificarUmbrales(r as EstadoUmbrales, j as Map<String, dynamic>)),
  'umbral_global_quitar': Caso((api) => api.quitarUmbralGlobal(),
      (r, j) => _verificarUmbrales(r as EstadoUmbrales, j as Map<String, dynamic>)),
  'factura_analizar': Caso((api) => api.analizarFactura([0x25, 0x50, 0x44, 0x46], 'remito.pdf'), (r, j) {
    final f = r as FacturaAnalizada;
    expect(f.nombre, j['factura_nombre']);
    expect(f.escaneada, j['es_pdf_escaneado']);
    expect(f.noReconocidas, j['lineas_no_reconocidas']);
    expect(f.items, hasLength((j['items'] as List).length));
    for (var i = 0; i < f.items.length; i++) {
      _verificarItem(f.items[i], j['items'][i] as Map<String, dynamic>);
    }
  }),
  'factura_aplicar': Caso((api) => api.aplicarFactura('remito.pdf', _itemsFactura), (r, j) {
    final lista = r as List<ResultadoFactura>;
    expect([for (final x in lista) [x.codigo, x.ok, x.stockNuevo, x.error]],
        [for (final x in j as List) [x['codigo'], x['ok'], x['stock_nuevo'], x['error']]]);
  }),
  'producto_alta': Caso((api) => api.crearProducto(_altaGalletitas), (r, j) {
    verificarProducto(r as Producto, j as Map<String, dynamic>);
    for (final m in j['movimientos'] as List) {
      verificarMovimiento(Movimiento.fromJson(m as Map<String, dynamic>), m);
    }
  }),
  'catalogo_valores': Caso((api) => api.valoresCatalogo('marca', q: 'co'), (r, j) => expect(r, j)),
  'filtros': Caso((api) => api.filtros(), (r, j) {
    final lista = r as List<FiltroResumen>;
    expect(lista, hasLength((j as List).length));
    for (var i = 0; i < lista.length; i++) {
      _verificarFiltro(lista[i], j[i] as Map<String, dynamic>);
    }
  }),
  'filtro': Caso((api) => api.filtro('Promo verano'), (r, j) {
    final f = r as FiltroDetalle;
    _verificarFiltro(f, j as Map<String, dynamic>);
    final productos = j['productos'] as List;
    expect(f.productos, hasLength(productos.length));
    for (var i = 0; i < f.productos.length; i++) {
      verificarProducto(f.productos[i], productos[i] as Map<String, dynamic>);
    }
    expect(f.faltantes, j['faltantes']);
    expect(f.recortado, j['recortado']);
  }),
  'filtro_crear': Caso((api) => api.crearFiltro('Promo verano', ['7790003', '7790002', '7790100']),
      (r, j) => _verificarFiltro(r as FiltroResumen, j as Map<String, dynamic>)),
  'filtro_cambiar': Caso((api) => api.guardarFiltro('Promo verano', ['7790002', '7790001'], huella: _huellaCargada),
      (r, j) => _verificarFiltro(r as FiltroResumen, j as Map<String, dynamic>)),
  'filtro_borrar': Caso((api) => api.borrarFiltro('Promo verano', huella: _huellaGuardada)),
  // errores: lo que importa es que lleguen como ApiError con su código y extras
  'error_404_no_existe': Caso((api) => api.producto('0000000')),
  'error_409_stock': Caso((api) => api.movimiento('7790003', 1, sumar: false)),
  'error_409_precio': Caso((api) => api.guardarPrecios('7790001', const ValoresPrecio(precioFinal: 3800),
      esperado: const CrudosPrecio(costoSinIva: 2000, precioCompra: 2420, margenGanancia: 44.63, precioVenta: 3500))),
  'error_409_factura': Caso((api) => api.aplicarFactura('remito.pdf',
      [ItemFactura(codigo: '7790002', nombre: '', cantidad: 12, precioCompra: null, existe: true)])),
  'error_503_pin': Caso((api) => api.login('1234')),
  'error_503_base_desactualizada': Caso((api) => api.productos()),
  'error_403_red': Caso((api) => api.productos()),
  'error_409_producto_existe': Caso((api) => api.crearProducto(_altaGalletitas)),
  'error_409_filtro_existe': Caso((api) => api.crearFiltro('Promo verano', ['7790003', '7790002', '7790100'])),
  'error_409_filtro_cambio':
      Caso((api) => api.guardarFiltro('Promo verano', ['7790002', '7790001'], huella: _huellaCargada)),
  'error_404_filtro_no_existe': Caso((api) => api.filtro('Promo verano')),
};

void main() {
  test('el fixture es de un contrato que la app entiende, con la misma firma', () {
    expect(fixture['contrato'], 3);
    expect(contratoMinimo, lessThanOrEqualTo(3));
    expect(contratoApp, greaterThanOrEqualTo(3));
    expect(fixture['firma'], firmaApi);
  });

  probarContrato(fixture, _casos);
}

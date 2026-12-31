part of 'servidor_falso.dart';

// Lo que sumó el contrato 4 en el servidor falso: el nombre y el rubro, el
// ajuste sobre el costo o la ganancia, ofertas, el umbral de un producto,
// vencimientos y lo que se quitó del carrito. Las cuentas son las de la PC
// (pos_core/bulk_edit.py, ofertas.py, vencimientos.py), copiadas: que sigan
// dando lo mismo lo comprueba servidor_falso_test.dart con las respuestas
// reales del fixture.

/// precios.iva_implicito: el IVA que hay entre los dos costos de un producto.
double? _ivaDe(Map<String, dynamic>? p) {
  if (p == null) return null;
  final sin = _d(p['costo_sin_iva']), con = _d(p['precio_compra']);
  if (sin <= 0 || con <= 0) return null;
  final iva = ((con / sin - 1) * 1000).round() / 10;
  if (iva < 0 || iva > 100) return null;
  return (iva - 21).abs() <= 0.1 ? 21 : iva;
}

/// bulk_edit._redondear_venta: a la centena para arriba, sin dar vuelta nunca
/// la dirección del ajuste.
num _redondearVenta(double valor, double actual, {required bool sube, required bool redondear}) {
  num v = _r2(valor)!;
  if (v <= 0) return 0;
  if (redondear) v = (v / 100).ceil() * 100;
  if (sube) return v > actual ? v : actual;
  return v < actual ? v : actual;
}

/// bulk_edit._explica_la_venta: ¿el precio sale del costo y del % guardados?
bool _explicaLaVenta(double venta, double costo, double margen) {
  if (costo <= 0 || margen <= -100) return false;
  final exacto = costo * (1 + margen / 100);
  final holgura = costo * 0.0001;
  return exacto - holgura - 1.005 <= venta && venta <= (_r2(exacto + holgura)! / 100).ceil() * 100 + 0.005;
}

Map<String, dynamic> _noSeToca(Map<String, dynamic> p, String motivo) =>
    {'codigo': p['codigo'], 'nombre': p['nombre'], 'ok': false, 'error': motivo};

Map<String, dynamic> _filaDe(Map<String, dynamic> p,
        {required num venta,
        required double costo,
        required double margen,
        required double pedido,
        bool sinCambio = false,
        bool margenCorregido = false,
        String? nota}) =>
    {
      'codigo': p['codigo'], 'nombre': p['nombre'], 'ok': true,
      'precio_anterior': _d(p['precio_venta']), 'precio_nuevo': venta,
      'costo_anterior': _d(p['precio_compra']), 'costo_nuevo': costo,
      'margen_anterior': _d(p['margen_ganancia']), 'margen_nuevo': margen,
      'sin_cambio': sinCambio,
      'bajo_costo': costo > 0 && venta < costo - 0.005,
      'sube_de_mas': pedido > 0 &&
          (_d(p['precio_venta']) > 0 ? venta / _d(p['precio_venta']) - 1 : 0.0) > 2 * pedido + 0.005,
      'margen_corregido': margenCorregido, 'nota': nota, 'en_oferta': p['oferta'] != null,
    };

/// bulk_edit._calcular_fila.
Map<String, dynamic> filaAjusteComoLaPc(Map<String, dynamic> p,
    {required String sobre, double? porcentaje, double? montoFijo, bool redondear = true}) {
  final venta = _d(p['precio_venta']), costo = _d(p['precio_compra']), margen = _d(p['margen_ganancia']);
  final sube = (porcentaje ?? montoFijo!) > 0;
  double ajustar(double v) => porcentaje != null ? v * (1 + porcentaje / 100) : v + montoFijo!;
  var costoNuevo = costo, margenNuevo = margen;
  num ventaNueva;
  String? nota;
  var corregido = false, margenQueda = false;
  if (sobre == 'costo' && costo > 0) {
    costoNuevo = _r2(ajustar(costo))!;
    if (costoNuevo <= 0) return _noSeToca(p, r'el costo quedaría en $ 0 o menos: no se tocó');
    if (_explicaLaVenta(venta, costo, margen)) {
      ventaNueva = _redondearVenta(costoNuevo * (1 + margen / 100), venta, sube: sube, redondear: redondear);
      margenQueda = true;
    } else {
      ventaNueva = _redondearVenta(venta * costoNuevo / costo, venta, sube: sube, redondear: redondear);
      corregido = true;
    }
  } else {
    if (sobre == 'costo') nota = 'sin precio de costo cargado: se ajustó el precio de venta';
    ventaNueva = _redondearVenta(ajustar(venta), venta, sube: sube, redondear: redondear);
  }
  if (ventaNueva <= 0 && venta > 0) return _noSeToca(p, r'el precio de venta quedaría en $ 0: no se tocó');
  final sinCambio = (ventaNueva - venta).abs() < 0.005 && (costoNuevo - costo).abs() < 0.005;
  if (costoNuevo > 0 && !margenQueda && !sinCambio) margenNuevo = _r2((ventaNueva / costoNuevo - 1) * 100)!;
  final base = sobre == 'costo' && costo > 0 ? costo : venta;
  return _filaDe(p,
      venta: ventaNueva,
      costo: costoNuevo,
      margen: margenNuevo,
      pedido: porcentaje != null ? porcentaje / 100 : (base > 0 ? montoFijo! / base : 0),
      sinCambio: sinCambio,
      margenCorregido: corregido && (margenNuevo - margen).abs() >= 0.005,
      nota: nota);
}

/// bulk_edit._calcular_ganancia_fija.
Map<String, dynamic> filaGananciaComoLaPc(Map<String, dynamic> p, double margen, {bool redondear = true}) {
  final venta = _d(p['precio_venta']), costo = _d(p['precio_compra']);
  if (costo <= 0) return _noSeToca(p, 'no tiene precio de costo cargado: no se tocó');
  final exacto = costo * (1 + margen / 100);
  final ventaNueva = _redondearVenta(exacto, venta, sube: exacto > venta + 0.005, redondear: redondear);
  if (ventaNueva <= 0) return _noSeToca(p, r'el precio de venta quedaría en $ 0: no se tocó');
  return _filaDe(p,
      venta: ventaNueva,
      costo: costo,
      margen: _r2(margen)!,
      pedido: venta > 0 ? exacto / venta - 1 : 0,
      sinCambio: (ventaNueva - venta).abs() < 0.005 && (margen - _d(p['margen_ganancia'])).abs() < 0.005);
}

/// ofertas._calcular_precio.
double _precioConOferta(double lista, String tipo, double valor) {
  final nuevo = switch (tipo) {
    'PORCENTAJE' => lista * (1 - valor / 100),
    'MONTO_FIJO' => lista - valor,
    _ => valor,
  };
  return nuevo <= 0 ? 0 : _r2(nuevo)!;
}

String _masDias(String fecha, int dias) =>
    DateTime.utc(int.parse(fecha.substring(0, 4)), int.parse(fecha.substring(5, 7)), int.parse(fecha.substring(8)))
        .add(Duration(days: dias))
        .toIso8601String()
        .substring(0, 10);

int _diasHasta(String desde, String hasta) =>
    DateTime.parse('${hasta}T00:00:00Z').difference(DateTime.parse('${desde}T00:00:00Z')).inDays;

extension _Contrato4 on ServidorFalso {
  static bool esNueva(String ruta) =>
      ruta.startsWith('/api/ficha/') || ruta.startsWith('/api/ajustes/') || ruta.startsWith('/api/ganancia/') ||
      ruta == '/api/ofertas' || ruta.startsWith('/api/ofertas/') || ruta.startsWith('/api/config/umbrales-propios') ||
      ruta == '/api/vencimientos' || ruta.startsWith('/api/vencimientos/') || ruta == '/api/config/vencimientos' ||
      ruta == '/api/lineas-eliminadas';

  http.Response _invalido(String campo, String detalle) =>
      errorApi(422, 'dato_invalido', 'Dato inválido en «$campo»: $detalle', {'campo': campo});

  /// Las rutas nuevas; null si no es una de ellas.
  http.Response? atender4(String metodo, String ruta, Map<String, String> q, Map<String, dynamic> d) {
    String resto(String prefijo) => Uri.decodeComponent(ruta.substring(prefijo.length));
    if (metodo == 'PUT' && ruta.startsWith('/api/ficha/')) return _guardarFicha(resto('/api/ficha/'), d);
    if (ruta.startsWith('/api/config/umbrales-propios')) {
      if (metodo == 'GET') return _umbralesPropios(q['q'] ?? '', int.tryParse(q['limite'] ?? '') ?? 500);
      final p = catalogo[resto('/api/config/umbrales-propios/')];
      if (p == null) return _noExiste(resto('/api/config/umbrales-propios/'));
      return _escritura(_umbralPropio(p, metodo == 'DELETE' ? null : d));
    }
    if (metodo == 'POST' && ruta.startsWith('/api/ofertas/') && ruta.endsWith('/cancelar')) {
      return _cancelarOferta(int.parse(ruta.split('/')[3]));
    }
    if (metodo == 'POST' && ruta.startsWith('/api/vencimientos/') && ruta.endsWith('/resolver')) {
      return _resolverVencimiento(int.parse(ruta.split('/')[3]), d['motivo'] as String?);
    }
    return switch ((metodo, ruta)) {
      ('POST', '/api/ajustes/previsualizar') => respuesta(_filas(d['codigos'] as List, (p) => _ajuste(p, d))),
      ('POST', '/api/ajustes/aplicar') => _aplicarAjuste4(d),
      ('POST', '/api/ganancia/previsualizar') => respuesta(_filas(d['codigos'] as List, (p) => _ganancia(p, d))),
      ('POST', '/api/ganancia/aplicar') => _aplicarGanancia(d),
      ('GET', '/api/ofertas') => respuesta([
          for (final o in ofertas)
            if ((const {'ACTIVA', 'PROGRAMADA'}.contains(_estadoOferta(o))) == (q['filtro'] != 'anteriores')) _verOferta(o),
        ]),
      ('POST', '/api/ofertas/previsualizar') => _previsualizarOferta(d),
      ('POST', '/api/ofertas') => _crearOferta(d),
      ('GET', '/api/vencimientos') => respuesta(_vistaVencimientos(q['filtro'] ?? 'avisar')),
      ('POST', '/api/vencimientos') => _anotarVencimiento(d),
      ('PUT', '/api/config/vencimientos') => _guardarDiasAviso(d['dias_aviso'] as int),
      ('GET', '/api/lineas-eliminadas') => respuesta({
          'total': lineasEliminadas.length,
          'hoy': {
            'lineas': lineasEliminadas.where((l) => '${l['fecha_hora']}'.startsWith(hoy)).length,
            'importe': lineasEliminadas
                .where((l) => '${l['fecha_hora']}'.startsWith(hoy))
                .fold<double>(0, (t, l) => t + _d(l['subtotal'])),
          },
          'lista': lineasEliminadas,
        }),
      _ => null,
    };
  }

  // ------------------------------- ficha ------------------------------- //

  http.Response _guardarFicha(String codigo, Map<String, dynamic> d) {
    final p = catalogo[codigo];
    if (p == null) return _noExiste(codigo);
    String limpio(Object? v) => (v as String? ?? '').trim();
    if (limpio(d['nombre']).isEmpty) return _invalido('nombre', 'no puede estar vacío');
    const nombres = {'nombre': 'El nombre', 'categoria': 'El rubro', 'subrubro': 'El subrubro'};
    final esperado = d['esperado'] as Map<String, dynamic>;
    for (final MapEntry(key: campo, value: texto) in nombres.entries) {
      final antes = limpio(esperado[campo]), ahora = limpio(p[campo]);
      if (antes != ahora) {
        String que(String v) => v.isEmpty ? 'vacío' : '«$v»';
        return errorApi(409, 'ficha_cambio',
            '$texto cambió mientras tanto: era ${que(antes)}, ahora es ${que(ahora)}. Revisalo de nuevo.',
            {'campo': campo});
      }
    }
    p['nombre'] = limpio(d['nombre']);
    for (final campo in const ['categoria', 'subrubro']) {
      p[campo] = limpio(d[campo]).isEmpty ? null : limpio(d[campo]);
    }
    p['actualizado_en'] = '2026-10-06T12:31:00.010';
    return _escritura(respuesta(p));
  }

  // ------------------------------ ajustes ------------------------------ //

  Map<String, dynamic> _ajuste(Map<String, dynamic> p, Map<String, dynamic> d) => filaAjusteComoLaPc(p,
      sobre: d['sobre'] as String,
      porcentaje: (d['porcentaje'] as num?)?.toDouble(),
      montoFijo: (d['monto_fijo'] as num?)?.toDouble(),
      redondear: d['redondear'] as bool? ?? true);

  Map<String, dynamic> _ganancia(Map<String, dynamic> p, Map<String, dynamic> d) =>
      filaGananciaComoLaPc(p, _d(d['margen']), redondear: d['redondear'] as bool? ?? true);

  List<Map<String, dynamic>> _filas(List codigos, Map<String, dynamic> Function(Map<String, dynamic>) cuenta) => [
        for (final c in codigos.cast<String>())
          if (catalogo[c] case final p?) cuenta(p)
          else {'codigo': c, 'nombre': null, 'ok': false, 'error': 'no encontrado'},
      ];

  void _guardarFila(Map<String, dynamic> p, Map<String, dynamic> f) {
    if (f['ok'] != true || f['sin_cambio'] == true) return;
    final antes = _d(p['precio_compra']), ahora = _d(f['costo_nuevo']);
    if (antes > 0) p['costo_sin_iva'] = _r2(_d(p['costo_sin_iva']) * ahora / antes);
    p['precio_compra'] = ahora;
    p['margen_ganancia'] = _d(f['margen_nuevo']);
    p['precio_venta'] = _d(f['precio_nuevo']);
    _recalcularEfectivo(p);
  }

  http.Response _aplicarAjuste4(Map<String, dynamic> d) {
    final filas = <Map<String, dynamic>>[];
    final productos = (d['productos'] as List).cast<Map<String, dynamic>>();
    for (final (i, visto) in productos.indexed) {
      if (i == cortarAjusteEn) {
        cortarAjusteEn = null;
        ajusteAMedias = {...d, 'productos': productos.sublist(i)};
        throw http.ClientException('Connection closed while receiving data');
      }
      final p = catalogo[visto['codigo']];
      if (p == null) {
        filas.add({'codigo': visto['codigo'], 'nombre': null, 'ok': false, 'error': 'no encontrado'});
        continue;
      }
      String cambio(String que, String clave, Object? era) =>
          'el $que cambió mientras tanto (era ${_d(era)}, ahora es ${_d(p[clave])}): no se tocó';
      if ((_d(p['precio_venta']) - _d(visto['precio'])).abs() > 0.005) {
        filas.add(_noSeToca(p, cambio('precio', 'precio_venta', visto['precio'])));
        continue;
      }
      if ((_d(p['precio_compra']) - _d(visto['costo'])).abs() > 0.005) {
        filas.add(_noSeToca(p, cambio('costo', 'precio_compra', visto['costo'])));
        continue;
      }
      final f = _ajuste(p, d);
      filas.add(f);
      _guardarFila(p, f);
    }
    return _escritura(respuesta(filas));
  }

  http.Response _aplicarGanancia(Map<String, dynamic> d) {
    final filas = _filas(d['codigos'] as List, (p) => _ganancia(p, d));
    for (final f in filas) {
      if (catalogo[f['codigo']] case final p?) _guardarFila(p, f);
    }
    return _escritura(respuesta(filas));
  }

  // ------------------------------- ofertas ------------------------------ //

  String _estadoOferta(Map<String, dynamic> o) {
    if (o['activa'] != true) return 'CANCELADA';
    if ('${o['fecha_fin']}'.compareTo(hoy) < 0) return 'VENCIDA';
    return '${o['fecha_inicio']}'.compareTo(hoy) > 0 ? 'PROGRAMADA' : 'ACTIVA';
  }

  Map<String, dynamic> _verOferta(Map<String, dynamic> o) {
    final p = catalogo[o['codigo']]!;
    final lista = _d(p['precio_venta']);
    return {
      'id': o['id'], 'codigo': o['codigo'], 'nombre': p['nombre'], 'tipo_descuento': o['tipo_descuento'],
      'valor': o['valor'], 'descripcion': o['descripcion'], 'fecha_inicio': o['fecha_inicio'],
      'fecha_fin': o['fecha_fin'], 'dias_restantes': _diasHasta(hoy, '${o['fecha_fin']}'), 'estado': _estadoOferta(o),
      'vigente': (p['oferta'] as Map?)?['id'] == o['id'], 'precio_normal': lista,
      'precio_con_descuento': _precioConOferta(lista, '${o['tipo_descuento']}', _d(o['valor'])),
      'precio_que_cobra': p['precio_efectivo'],
    };
  }

  http.Response? _ofertaInvalida(Map<String, dynamic> d) {
    final p = catalogo[d['codigo']];
    if (p == null) return _noExiste('${d['codigo']}');
    final valor = _d(d['valor']);
    if (d['tipo_descuento'] == 'PORCENTAJE' && valor >= 100) {
      return errorApi(400, 'dato_invalido', 'Un descuento por porcentaje tiene que ser menor a 100%');
    }
    if (d['tipo_descuento'] == 'MONTO_FIJO' && valor >= _d(p['precio_venta'])) {
      return errorApi(400, 'dato_invalido',
          'El descuento (\$${valor.toStringAsFixed(2)}) es igual o mayor que el precio del producto '
          "(\$${_d(p['precio_venta']).toStringAsFixed(2)}): quedaría en \$0. "
          "Si querías poner el precio de la promoción, elegí 'Precio fijo promocional'.");
    }
    return null;
  }

  http.Response _previsualizarOferta(Map<String, dynamic> d) {
    final problema = _ofertaInvalida(d);
    if (problema != null) return problema;
    final p = catalogo[d['codigo']]!;
    final lista = _d(p['precio_venta']), costo = _d(p['precio_compra']);
    final con = _precioConOferta(lista, '${d['tipo_descuento']}', _d(d['valor']));
    return respuesta({
      'codigo': p['codigo'], 'nombre': p['nombre'], 'tipo_descuento': d['tipo_descuento'], 'valor': d['valor'],
      'dias': d['dias'], 'fecha_inicio': hoy, 'fecha_fin': _masDias(hoy, d['dias'] as int), 'precio_normal': lista,
      'precio_con_descuento': con, 'precio_costo': costo, 'bajo_costo': costo > 0 && con < costo - 0.005,
      'no_baja': con <= 0 || con > lista - 0.005, 'precio_que_cobra': p['precio_efectivo'], 'oferta_actual': p['oferta'],
    });
  }

  http.Response _crearOferta(Map<String, dynamic> d) {
    final problema = _ofertaInvalida(d);
    if (problema != null) return problema;
    final p = catalogo[d['codigo']]!;
    final fin = _masDias(hoy, d['dias'] as int), descripcion = (d['descripcion'] as String? ?? '').trim();
    final igual = ofertas.where((o) =>
        o['id'] == (p['oferta'] as Map?)?['id'] && o['tipo_descuento'] == d['tipo_descuento'] &&
        _d(o['valor']) == _d(d['valor']) && o['fecha_fin'] == fin && o['descripcion'] == descripcion);
    if (igual.isNotEmpty) return _escritura(respuesta({..._verOferta(igual.first), 'repetida': true}));
    final lista = _d(p['precio_venta']), visto = _d(d['precio_normal']);
    if ((lista - visto).abs() > 0.005) {
      return errorApi(409, 'precio_cambio',
          'El precio final cambió mientras tanto: era ${moneda(visto)}, ahora es ${moneda(lista)}. Revisalo de nuevo.',
          {'campo': 'precio_venta'});
    }
    final nueva = {
      'id': ofertas.fold<int>(0, (m, o) => (o['id'] as int) > m ? o['id'] as int : m) + 1,
      'codigo': p['codigo'], 'tipo_descuento': d['tipo_descuento'], 'valor': _d(d['valor']),
      'descripcion': descripcion, 'fecha_inicio': hoy, 'fecha_fin': fin, 'activa': true,
    };
    ofertas.insert(0, nueva);
    _recalcularEfectivo(p);
    return _escritura(respuesta({..._verOferta(nueva), 'repetida': false}));
  }

  http.Response _cancelarOferta(int id) {
    final o = ofertas.where((o) => o['id'] == id).firstOrNull;
    if (o == null) return errorApi(404, 'oferta_no_existe', 'Esa oferta no existe: volvé a la lista.');
    final repetida = o['activa'] != true;
    o['activa'] = false;
    _recalcularEfectivo(catalogo[o['codigo']]!);
    return _escritura(respuesta({..._verOferta(o), 'repetida': repetida}));
  }

  // -------------------------- umbral por producto ----------------------- //

  http.Response _umbralesPropios(String texto, int limite) {
    final lista = [
      for (final p in catalogo.values)
        if (p['umbral_propio'] == true || umbralesApagados.containsKey(p['codigo']))
          {
            'codigo': p['codigo'], 'nombre': p['nombre'], 'stock': p['stock'],
            'stock_minimo': umbralesApagados[p['codigo']]?.minimo ?? p['stock_minimo'],
            'stock_maximo': umbralesApagados[p['codigo']]?.maximo ?? p['stock_maximo'],
            'activo': p['umbral_propio'],
          },
    ]..sort((a, b) => '${a['nombre']}'.compareTo('${b['nombre']}'));
    final t = texto.toLowerCase();
    return respuesta({
      'total': lista.length,
      'lista': lista
          .where((u) => '${u['codigo']}'.contains(t) || '${u['nombre']}'.toLowerCase().contains(t))
          .take(limite)
          .toList(),
    });
  }

  http.Response _umbralPropio(Map<String, dynamic> p, Map<String, dynamic>? d) {
    umbralesApagados.remove(p['codigo']);
    p['umbral_propio'] = d != null;
    p['stock_minimo'] = d?['stock_minimo'] ?? umbralMinimo;
    p['stock_maximo'] = d?['stock_maximo'] ?? umbralMaximo;
    return respuesta(p);
  }

  // ---------------------------- vencimientos ---------------------------- //

  Map<String, dynamic> _verVencimiento(Map<String, dynamic> v) {
    final faltan = _diasHasta(hoy, '${v['fecha']}');
    return {
      for (final clave in const [
        'id', 'codigo', 'nombre', 'fecha', 'cantidad', 'deposito_id', 'deposito', 'nota', 'usuario', 'creado_en',
        'resuelto', 'resolucion', 'resuelto_por', 'resuelto_en',
      ])
        clave: v[clave],
      'dias_restantes': faltan,
      'estado': faltan < 0 ? 'vencido' : faltan <= diasAviso ? 'por_vencer' : 'mas_adelante',
      'producto_activo': catalogo.containsKey(v['codigo']),
    };
  }

  Map<String, dynamic> _vistaVencimientos(String? filtro) {
    final todos = vencimientos.map(_verVencimiento).toList();
    final abiertos = todos.where((v) => v['resuelto'] != true).toList()
      ..sort((a, b) => '${a['fecha']}'.compareTo('${b['fecha']}'));
    return {
      'dias_aviso': diasAviso, 'hoy': hoy,
      'vencidos': abiertos.where((v) => v['estado'] == 'vencido').length,
      'por_vencer': abiertos.where((v) => v['estado'] == 'por_vencer').length,
      'pendientes': abiertos.length,
      if (filtro != null)
        'lista': switch (filtro) {
          'resueltos' => todos.where((v) => v['resuelto'] == true).toList(),
          'pendientes' => abiertos,
          _ => abiertos.where((v) => v['estado'] != 'mas_adelante').toList(),
        },
    };
  }

  http.Response _anotarVencimiento(Map<String, dynamic> d) {
    final previo = vencimientos.where((v) => v['operacion'] == d['operacion']).firstOrNull;
    if (previo != null) return _escritura(respuesta({..._verVencimiento(previo), 'repetida': true, 'junto': false}));
    final p = catalogo[d['codigo']];
    if (p == null) return _noExiste('${d['codigo']}');
    final igual = vencimientos
        .where((v) => v['resuelto'] != true && v['codigo'] == d['codigo'] && v['fecha'] == d['fecha'] &&
            v['deposito_id'] == d['deposito_id'])
        .firstOrNull;
    if (igual != null) {
      final suma = [igual['cantidad'] as int?, d['cantidad'] as int?].nonNulls;
      igual['cantidad'] = suma.isEmpty ? null : suma.reduce((a, b) => a + b);
      return _escritura(respuesta({..._verVencimiento(igual), 'repetida': false, 'junto': true}));
    }
    final depositos = {
      for (final dep in (ejemploDeposito('depositos', 1) as List).cast<Map<String, dynamic>>()) dep['id']: dep['nombre'],
    };
    final v = <String, dynamic>{
      'id': vencimientos.length + 1, 'codigo': d['codigo'], 'nombre': p['nombre'], 'fecha': d['fecha'],
      'cantidad': d['cantidad'], 'deposito_id': d['deposito_id'], 'deposito': depositos[d['deposito_id']],
      'nota': d['nota'], 'usuario': 'dueño (celular)', 'creado_en': '${hoy}T12:00:00.000', 'resuelto': false,
      'resolucion': null, 'resuelto_por': null, 'resuelto_en': null, 'operacion': d['operacion'],
    };
    vencimientos.add(v);
    return _escritura(respuesta({..._verVencimiento(v), 'repetida': false, 'junto': false}));
  }

  http.Response _resolverVencimiento(int id, String? motivo) {
    final v = vencimientos.where((v) => v['id'] == id).firstOrNull;
    if (v == null) {
      return errorApi(404, 'vencimiento_no_existe', 'Esa fecha de vencimiento ya no está anotada: volvé a la lista.');
    }
    final repetida = v['resuelto'] == true;
    if (!repetida) {
      v.addAll({
        'resuelto': true, 'resolucion': motivo ?? 'Resuelto', 'resuelto_por': 'dueño (celular)',
        'resuelto_en': '${hoy}T12:05:00.000',
      });
    }
    return _escritura(respuesta({..._verVencimiento(v), 'repetida': repetida}));
  }

  http.Response _guardarDiasAviso(int dias) {
    if (dias < 1 || dias > 365) return _invalido('dias_aviso', 'tiene que ser de 1 a 365');
    diasAviso = dias;
    return _escritura(respuesta(_vistaVencimientos(null)));
  }
}

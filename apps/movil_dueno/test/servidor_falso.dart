import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:panel_dueno/api/cliente_api.dart';
import 'package:panel_dueno/estado.dart';

http.Response respuesta(Object cuerpo, [int status = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(cuerpo)), status, headers: {'content-type': 'application/json'});

/// Imita a services/api_dueno.py con un par de productos en memoria.
class ServidorFalso {
  int stockCafe = 3;
  final pedidos = <String>[];

  /// Cuántos productos hay en total (el café y, si es más de 1, relleno).
  int cantidadProductos = 1;
  Map<String, String>? ultimaBusqueda;

  /// Simula que se corta la conexión DESPUÉS de que la PC aplicó la escritura.
  bool cortarEscrituras = false;

  /// Altas (POST /api/productos) y cambios de costos que llegaron.
  final altas = <Map<String, dynamic>>[];
  final costosEditados = <Map<String, dynamic>>[];
  final costosMasivos = <Map<String, dynamic>>[];

  /// Productos que existen pero que la búsqueda/filtro no trae (para
  /// sumarlos escaneando), más los que se den de alta.
  final otros = <String, Map<String, dynamic>>{
    '7790001': {
      'codigo': '7790001', 'nombre': 'Yerba Mate 1kg', 'precio_venta': 2500, 'precio_compra': 0, 'stock': 20,
      'stock_minimo': 5, 'stock_maximo': 0, 'marca': 'Playadito', 'costo_sin_iva': 0, 'iva': 21, 'ganancia': 0,
    },
  };

  /// Costos del café (los cambia PUT /costos y /api/costos/aplicar).
  double costoCafe = 2479.34;
  double ivaCafe = 21;
  double gananciaCafe = 40;
  double precioCafe = 4300;

  /// Renglones que llegaron a /api/facturas/aplicar.
  final itemsFacturaAplicados = <Map<String, dynamic>>[];

  /// Lo que devuelve /api/facturas/analizar.
  List<Map<String, dynamic>> itemsFactura = [
    {'codigo': '7790002', 'nombre': 'CAFE MOLIDO X 500', 'cantidad': 12, 'precio_compra': 3000.0, 'existe': true,
     'nombre_sistema': 'Café Molido 500g', 'stock_actual': 3, 'posible_duplicado': false},
    {'codigo': '7790001', 'nombre': 'YERBA X 1KG', 'cantidad': 0, 'precio_compra': 1800.0, 'existe': true,
     'nombre_sistema': 'Yerba Mate 1kg', 'stock_actual': 20, 'posible_duplicado': false},
  ];

  Map<String, dynamic> _relleno(int i) => {
        'codigo': 'R${i.toString().padLeft(5, '0')}', 'nombre': 'Producto $i', 'precio_venta': 1000, 'precio_compra': 0,
        'stock': 10, 'stock_minimo': 0, 'stock_maximo': 0,
      };

  http.Response _escritura(http.Response r) {
    if (cortarEscrituras) throw http.ClientException('Connection closed while receiving data');
    return r;
  }

  static double _centavos(double v) => (v * 100).roundToDouble() / 100;

  Map<String, dynamic> get _cafe => {
        'codigo': '7790002', 'nombre': 'Café Molido 500g', 'precio_venta': precioCafe,
        'precio_compra': _centavos(costoCafe * (1 + ivaCafe / 100)),
        'stock': stockCafe, 'stock_minimo': 5, 'stock_maximo': 0, 'marca': 'Colombia',
        'costo_sin_iva': costoCafe, 'iva': ivaCafe, 'ganancia': gananciaCafe,
      };

  /// Misma cuenta que pos_core/costos.py.
  static double _sugerido(double costo, double iva, double ganancia) =>
      ((_centavos(_centavos(costo * (1 + iva / 100)) * (1 + ganancia / 100))) / 100).ceilToDouble() * 100;

  Map<String, dynamic> _cambioCafe(Map datos, {required bool escribir}) {
    final antes = _cafe;
    var costo = costoCafe;
    if (datos['costo_sin_iva'] != null) costo = (datos['costo_sin_iva'] as num).toDouble();
    if (datos['costo_porcentaje'] != null) costo = _centavos(costo * (1 + (datos['costo_porcentaje'] as num) / 100));
    final iva = (datos['iva'] as num?)?.toDouble() ?? ivaCafe;
    final ganancia = (datos['ganancia'] as num?)?.toDouble() ?? gananciaCafe;
    final precio = (datos['precio_venta'] as num?)?.toDouble() ??
        (datos['recalcular_precio'] != false ? _sugerido(costo, iva, ganancia) : precioCafe);
    if (escribir) {
      costoCafe = costo;
      ivaCafe = iva;
      gananciaCafe = ganancia;
      precioCafe = precio;
    }
    return {
      'codigo': '7790002', 'ok': true, 'nombre': 'Café Molido 500g',
      'costo_sin_iva_anterior': antes['costo_sin_iva'], 'costo_sin_iva_nuevo': costo,
      'iva_anterior': antes['iva'], 'iva_nuevo': iva, 'ganancia_anterior': antes['ganancia'], 'ganancia_nueva': ganancia,
      'costo_con_iva_nuevo': _centavos(costo * (1 + iva / 100)),
      'precio_anterior': antes['precio_venta'], 'precio_nuevo': precio,
    };
  }

  late final http.Client cliente = MockClient((r) async {
    pedidos.add('${r.method} ${r.url.path}');
    final autenticado = r.headers['Authorization'] == 'Bearer token-ok';
    switch (r.url.path) {
      case '/api/salud':
        return respuesta({'ok': true, 'nombre_local': 'Almacén de Leo', 'version_api': '1.1.0'});
      case '/api/auth/login':
        final pin = (jsonDecode(r.body) as Map)['pin'];
        return pin == '1234'
            ? respuesta({'token': 'token-ok', 'usuario': 'dueño', 'expira': 4102444800})
            : respuesta({'detail': 'PIN incorrecto'}, 401);
    }
    if (!autenticado) return respuesta({'detail': 'Sesión vencida o inválida'}, 401);
    switch (r.url.path) {
      case '/api/dashboard':
        return respuesta({
          'hoy': {
            'total': 152300, 'tickets': 41, 'ticket_promedio': 3714.6,
            'por_metodo': [{'metodo_pago': 'EFECTIVO', 'tickets': 30, 'total': 100000}],
          },
          'ultimos_7_dias': [
            for (var i = 0; i < 7; i++)
              {
                'dia': DateTime(2026, 9, 28).add(Duration(days: i)).toIso8601String().substring(0, 10),
                'total': 1000.0 * i,
                'tickets': i,
              },
          ],
          'top_productos': [{'codigo': '7790001', 'nombre': 'Yerba Mate 1kg', 'cantidad': 18, 'importe': 45000}],
          'alertas_activas': 1,
        });
      case '/api/productos' when r.method == 'POST':
        final datos = (jsonDecode(r.body) as Map).cast<String, dynamic>();
        altas.add(datos);
        final codigo = datos['codigo'] as String;
        if (codigo == '7790002' || otros.containsKey(codigo)) {
          return _escritura(respuesta({'detail': 'Ya existe un producto con el código $codigo'}, 409));
        }
        final costo = (datos['costo_sin_iva'] as num? ?? 0).toDouble();
        final iva = (datos['iva'] as num? ?? 21).toDouble();
        final ganancia = (datos['ganancia'] as num? ?? 0).toDouble();
        final nuevo = {
          'codigo': codigo, 'nombre': datos['nombre'],
          'precio_venta': datos['precio_venta'] ?? _sugerido(costo, iva, ganancia),
          'precio_compra': _centavos(costo * (1 + iva / 100)), 'stock': datos['stock_inicial'] ?? 0,
          'stock_minimo': 5, 'stock_maximo': 0, 'costo_sin_iva': costo, 'iva': iva, 'ganancia': ganancia,
        };
        otros[codigo] = nuevo;
        return _escritura(respuesta(nuevo, 201));
      case '/api/productos':
        ultimaBusqueda = r.url.queryParameters;
        final limite = (int.tryParse(r.url.queryParameters['limite'] ?? '') ?? 200).clamp(1, 2000);
        final q = (r.url.queryParameters['q'] ?? '').toLowerCase();
        final todos = [_cafe, for (var i = 1; i < cantidadProductos; i++) _relleno(i)]
            .where((p) => q.isEmpty || '${p['codigo']} ${p['nombre']}'.toLowerCase().contains(q));
        return respuesta(todos.take(limite).toList());
      case '/api/productos/7790002':
        return respuesta({..._cafe, 'movimientos': []});
      case '/api/productos/7790002/costos':
        final datos = jsonDecode(r.body) as Map;
        costosEditados.add(datos.cast<String, dynamic>());
        return _escritura(respuesta(_cambioCafe(datos, escribir: true)));
      case '/api/costos/previsualizar' || '/api/costos/aplicar':
        final datos = jsonDecode(r.body) as Map;
        final aplicar = r.url.path.endsWith('aplicar');
        if (aplicar) costosMasivos.add(datos.cast<String, dynamic>());
        final res = [
          for (final c in (datos['codigos'] as List).cast<String>())
            if (c == '7790002')
              _cambioCafe(datos, escribir: aplicar)
            else
              {'codigo': c, 'ok': true, 'nombre': otros[c]?['nombre'] ?? c, 'precio_anterior': 1000,
               'precio_nuevo': 1000, 'aviso': 'Sin costo cargado: el precio de venta no se tocó'},
        ];
        return aplicar ? _escritura(respuesta(res)) : respuesta(res);
      case '/api/movimientos':
        return respuesta([]);
      case '/api/stock/movimiento':
        final datos = jsonDecode(r.body) as Map;
        final cantidad = datos['cantidad'] as int;
        stockCafe += datos['operacion'] == 'sumar' ? cantidad : -cantidad;
        return _escritura(respuesta({'codigo': '7790002', 'nombre': 'Café Molido 500g', 'stock_nuevo': stockCafe}));
      case '/api/facturas/analizar':
        return respuesta({
          'factura_nombre': 'remito.pdf', 'es_pdf_escaneado': false, 'lineas_no_reconocidas': [], 'items': itemsFactura,
        });
      case '/api/facturas/aplicar':
        final items = ((jsonDecode(r.body) as Map)['items'] as List).cast<Map<String, dynamic>>();
        itemsFacturaAplicados.addAll(items);
        for (final i in items) {
          if (i['codigo'] == '7790002') stockCafe += i['cantidad'] as int;
        }
        return _escritura(respuesta([
          for (final i in items) {'codigo': i['codigo'], 'ok': true, 'stock_nuevo': stockCafe},
        ]));
      case '/api/alertas':
        return respuesta([
          {'codigo': '7790002', 'nombre': 'Café Molido 500g', 'stock': stockCafe, 'stock_minimo': 5,
           'stock_maximo': 0, 'tipo': 'BAJO'},
        ]);
      case '/api/config/alertas':
        return respuesta({
          'telegram': {'habilitado': true, 'chat_id_default': '123', 'token_configurado': true, 'token_mascara': '1234••••abcd'},
          'umbral_global': {'stock_minimo': 5, 'stock_maximo': 0},
        });
    }
    if (r.url.path.startsWith('/api/productos/') && r.method == 'GET') {
      final codigo = Uri.decodeComponent(r.url.path.substring('/api/productos/'.length));
      final p = otros[codigo];
      return p != null
          ? respuesta({...p, 'movimientos': []})
          : respuesta({'detail': "Producto con código '$codigo' no existe o está inactivo"}, 404);
    }
    return respuesta({'detail': 'Not Found'}, 404);
  });

  ClienteApi crear(String servidor) => ClienteApi(servidor: servidor, client: cliente);
}

class BiometriaFalsa implements Biometria {
  BiometriaFalsa({this.hay = false, this.acepta = true});
  bool hay;
  bool acepta;
  int pedidos = 0;

  @override
  Future<bool> disponible() async => hay;

  @override
  Future<bool> autenticar(String motivo) async {
    pedidos++;
    return acepta;
  }
}

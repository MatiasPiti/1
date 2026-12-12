import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';
import 'package:otter_comun/red.dart';

import 'modelos.dart';

export 'package:otter_comun/red.dart';

/// Un número nuevo para cada cosa que se manda a la PC (sumar, pasar, dar de
/// alta...). Si se corta la señal y la app lo vuelve a mandar con el MISMO
/// número, la PC lo reconoce y no lo aplica dos veces: en un galpón con mala
/// señal es lo que hace seguro reintentar.
String nuevaOperacion() {
  final azar = Random.secure();
  return [for (var i = 0; i < 16; i++) azar.nextInt(256).toRadixString(16).padLeft(2, '0')].join();
}

/// La fecha como la espera la PC: año-mes-día, sin hora.
String fechaParaPc(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

class ApiError implements Exception {
  ApiError(this.mensaje, {this.status, this.codigo, this.incierto = false, this.extra = const {}});

  final String mensaje;
  final int? status;

  /// El de la API (`deposito_existe`, `stock_insuficiente`, `cantidad_cambio`,
  /// `producto_existe`, `no_existe`…) o uno de la app: `no_tailscale`,
  /// `otro_programa`, `actualizar_pc`, `ocupada`.
  final String? codigo;

  /// Se cortó en medio de una escritura: la PC pudo haberla aplicado o no.
  /// Acá se puede reintentar CON LA MISMA OPERACIÓN sin miedo (la PC no la
  /// aplica dos veces); con una nueva, no.
  final bool incierto;

  /// Lo demás que trae el error (`disponible`, `actual`, `producto`, `unidades`...).
  final Map<String, dynamic> extra;

  bool get sesionVencida => status == 401;
  bool get sinConexion => status == null && codigo == null;

  /// La PC tiene una versión que no conoce la app del depósito.
  bool get pcVieja => codigo == 'ruta_inexistente' || codigo == 'actualizar_pc';

  /// 409 producto_existe: el producto que ya tiene ese código.
  StockProducto? get productoExistente => extra['producto'] is Map<String, dynamic>
      ? StockProducto.fromJson(extra['producto'] as Map<String, dynamic>)
      : null;

  @override
  String toString() => mensaje;
}

/// Cliente HTTP de la API del celular, rutas del depósito (services/api_celular.py).
class ClienteDeposito {
  ClienteDeposito({
    required String servidor,
    this.token,
    http.Client? client,
    this.alVencerSesion,
    this.timeoutLectura = const Duration(seconds: 20),
    this.timeoutEscritura = const Duration(seconds: 30),
  }) : servidor = normalizarServidor(servidor) {
    _http = client ?? IOClient(httpClientPorDefecto());
  }

  final String servidor;
  String? token;
  late final http.Client _http;
  void Function()? alVencerSesion;
  final Duration timeoutLectura;
  final Duration timeoutEscritura;

  static const mensajeSinConexion =
      'No se pudo conectar con la PC del local. Revisá que tengas señal y que Tailscale esté activo en el celular.';
  static const mensajeIncierto = 'Se cortó la señal antes de que la PC contestara.';
  static const mensajeOtroPrograma = 'En esa dirección contesta otro programa, no la PC del local.';
  static const mensajeActualizarPc =
      'La PC del local tiene una versión vieja, sin lo de los depósitos: hay que actualizarla.';
  static const mensajeOcupada = 'La PC está ocupada: probá en unos segundos.';

  Uri _uri(String ruta, [Map<String, String>? query]) {
    final base = Uri.parse('$servidor$ruta');
    return query == null ? base : base.replace(queryParameters: query);
  }

  Map<String, String> get _headers => {
    'Content-Type': 'application/json',
    if (token != null) 'Authorization': 'Bearer $token',
  };

  Future<dynamic> _enviar(
    Future<http.Response> Function() pedido, {
    bool autenticado = true,
    bool escritura = false,
  }) async {
    // Antes de tocar la red: fuera de Tailscale no sale nada (ni el PIN ni el token).
    if (!esDireccionTailscale(servidor)) throw ApiError(mensajeNoTailscale, codigo: 'no_tailscale');
    http.Response r;
    try {
      r = await pedido().timeout(escritura ? timeoutEscritura : timeoutLectura);
    } on FormatException {
      throw ApiError('La dirección de la PC no es válida');
    } on ArgumentError {
      throw ApiError('La dirección de la PC no es válida');
    } on TimeoutException {
      if (escritura) throw ApiError(mensajeIncierto, incierto: true);
      throw ApiError('La PC del local tardó demasiado en contestar. Probá de nuevo.');
    } on SocketException {
      throw ApiError(escritura ? mensajeIncierto : mensajeSinConexion, incierto: escritura);
    } on http.ClientException {
      throw ApiError(escritura ? mensajeIncierto : mensajeSinConexion, incierto: escritura);
    }
    dynamic cuerpo;
    try {
      cuerpo = r.bodyBytes.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      cuerpo = null;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return cuerpo;
    if (r.statusCode == 401 && autenticado) alVencerSesion?.call();
    if (cuerpo is Map<String, dynamic> && cuerpo['detail'] is String) {
      final extra = Map<String, dynamic>.of(cuerpo)
        ..remove('detail')
        ..remove('codigo');
      throw ApiError(
        cuerpo['detail'] as String,
        status: r.statusCode,
        codigo: cuerpo['codigo'] as String?,
        extra: extra,
      );
    }
    // 503 en texto plano: uvicorn por encima de su límite, ANTES de pasarle el
    // pedido a la API (no se aplicó nada).
    if (r.statusCode == 503 && cuerpo == null) {
      throw ApiError(mensajeOcupada, status: r.statusCode, codigo: 'ocupada');
    }
    throw ApiError('Error inesperado de la PC (${r.statusCode})', status: r.statusCode);
  }

  Future<dynamic> _get(String ruta, [Map<String, String>? query]) =>
      _enviar(() => _http.get(_uri(ruta, query), headers: _headers));

  Future<dynamic> _post(String ruta, Object cuerpo) =>
      _enviar(() => _http.post(_uri(ruta), headers: _headers, body: jsonEncode(cuerpo)), escritura: true);

  Future<dynamic> _put(String ruta, Object cuerpo) =>
      _enviar(() => _http.put(_uri(ruta), headers: _headers, body: jsonEncode(cuerpo)), escritura: true);

  Future<dynamic> _delete(String ruta, Map<String, String> query) =>
      _enviar(() => _http.delete(_uri(ruta, query), headers: _headers), escritura: true);

  static String _cod(String codigo) => Uri.encodeComponent(codigo);

  // ------------------------------ entrada ------------------------------ //

  /// GET /api/salud: que conteste la API del celular de Otter (por firma).
  Future<Salud> salud() async {
    final dynamic j;
    try {
      j = await _enviar(() => _http.get(_uri('/api/salud')), autenticado: false);
    } on ApiError catch (e) {
      if (e.status != null && e.codigo == null) {
        throw ApiError(mensajeOtroPrograma, status: e.status, codigo: 'otro_programa');
      }
      rethrow;
    }
    if (j is! Map<String, dynamic> || j['servicio'] != firmaApi) {
      throw ApiError(mensajeOtroPrograma, codigo: 'otro_programa');
    }
    return Salud.fromJson(j);
  }

  /// GET /api/deposito/estado. Con una PC vieja (sin esta ruta) dice que hay que actualizarla.
  Future<EstadoDeposito> estado() async {
    try {
      return EstadoDeposito.fromJson(await _get('/api/deposito/estado') as Map<String, dynamic>);
    } on ApiError catch (e) {
      if (e.codigo == 'ruta_inexistente') {
        throw ApiError(mensajeActualizarPc, status: e.status, codigo: 'actualizar_pc');
      }
      rethrow;
    }
  }

  Future<Sesion> login(String pin) async => Sesion.fromJson(
    await _enviar(
      () => _http.post(_uri('/api/deposito/auth/login'), headers: _headers, body: jsonEncode({'pin': pin})),
      autenticado: false,
    ) as Map<String, dynamic>,
  );

  // ----------------------------- depósitos ----------------------------- //

  Future<List<Deposito>> depositos() async => [
    for (final d in await _get('/api/deposito/depositos') as List) Deposito.fromJson(d as Map<String, dynamic>),
  ];

  Future<Deposito> crearDeposito(String nombre, {required String operacion}) async => Deposito.fromJson(
    await _post('/api/deposito/depositos', {'nombre': nombre, 'operacion': operacion}) as Map<String, dynamic>,
  );

  Future<Deposito> renombrarDeposito(int id, String nombre, {required String operacion}) async => Deposito.fromJson(
    await _put('/api/deposito/depositos/$id', {'nombre': nombre, 'operacion': operacion}) as Map<String, dynamic>,
  );

  Future<Deposito> eliminarDeposito(int id, {required String operacion}) async =>
      Deposito.fromJson(await _delete('/api/deposito/depositos/$id', {'operacion': operacion}) as Map<String, dynamic>);

  Future<DepositoConLista> deposito(int id, {String q = ''}) async => DepositoConLista.fromJson(
    await _get('/api/deposito/depositos/$id', {if (q.isNotEmpty) 'q': q}) as Map<String, dynamic>,
  );

  Future<List<MovimientoDeposito>> movimientos(int id, {String? codigo, int limite = 50}) async => [
    for (final m
        in await _get('/api/deposito/depositos/$id/movimientos', {'limite': '$limite', 'codigo': ?codigo}) as List)
      MovimientoDeposito.fromJson(m as Map<String, dynamic>),
  ];

  /// [accion]: sumar | restar | corregir. Para corregir, [esperado] es lo que
  /// el empleado estaba viendo (si cambió, 409 cantidad_cambio).
  Future<Resultado> mover(
    int id,
    String codigo, {
    required String accion,
    required int cantidad,
    int? esperado,
    String? motivo,
    required String operacion,
  }) async => Resultado.fromJson(
    await _post('/api/deposito/depositos/$id/movimiento', {
      'codigo': codigo,
      'accion': accion,
      'cantidad': cantidad,
      'esperado': ?esperado,
      if (motivo != null && motivo.isNotEmpty) 'motivo': motivo,
      'operacion': operacion,
    }) as Map<String, dynamic>,
  );

  /// [destinoId] null = al local.
  Future<Resultado> traspasar(int id, String codigo, int cantidad, {int? destinoId, required String operacion}) async =>
      Resultado.fromJson(
        await _post('/api/deposito/depositos/$id/traspaso', {
          'codigo': codigo,
          'cantidad': cantidad,
          'destino': destinoId ?? 'local',
          'operacion': operacion,
        }) as Map<String, dynamic>,
      );

  Future<void> quitar(int id, String codigo, {required String operacion}) async =>
      _post('/api/deposito/depositos/$id/quitar', {'codigo': codigo, 'operacion': operacion});

  Future<Resultado> alta(
    int id, {
    required String codigo,
    required String nombre,
    required double precioVenta,
    required int cantidad,
    String? marca,
    String? proveedor,
    String? categoria,
    required String operacion,
  }) async => Resultado.fromJson(
    await _post('/api/deposito/depositos/$id/alta', {
      'codigo': codigo,
      'nombre': nombre,
      'precio_venta': precioVenta,
      'cantidad': cantidad,
      if (marca != null && marca.isNotEmpty) 'marca': marca,
      if (proveedor != null && proveedor.isNotEmpty) 'proveedor': proveedor,
      if (categoria != null && categoria.isNotEmpty) 'categoria': categoria,
      'operacion': operacion,
    }) as Map<String, dynamic>,
  );

  // ----------------------------- productos ----------------------------- //

  Future<List<ProductoCatalogo>> buscar(String q, {int limite = 50}) async => [
    for (final p in await _get('/api/deposito/productos', {'q': q, 'limite': '$limite'}) as List)
      ProductoCatalogo.fromJson(p as Map<String, dynamic>),
  ];

  Future<StockProducto> producto(String codigo) async =>
      StockProducto.fromJson(await _get('/api/deposito/productos/${_cod(codigo)}') as Map<String, dynamic>);

  Future<List<String>> valoresCatalogo(String campo, {String q = ''}) async => [
    for (final v in await _get('/api/deposito/catalogo/valores', {'campo': campo, 'q': q}) as List) v.toString(),
  ];

  // -------------------------- cambios de precio ------------------------ //

  Future<LoteCambios> cambiosPrecio({int? desde, int limite = 100}) async => LoteCambios.fromJson(
    await _get('/api/deposito/cambios-precio', {if (desde != null) 'desde': '$desde', 'limite': '$limite'})
        as Map<String, dynamic>,
  );

  Future<List<CambioPrecio>> historialPrecios({int limite = 100, int? antesDe, String q = ''}) async => [
    for (final c in await _get('/api/deposito/cambios-precio/historial', {
      'limite': '$limite',
      if (antesDe != null) 'antes_de': '$antesDe',
      if (q.isNotEmpty) 'q': q,
    }) as List)
      CambioPrecio.fromJson(c as Map<String, dynamic>),
  ];

  // ---------------------------- vencimientos --------------------------- //

  /// [filtro]: avisar (lo vencido y lo que vence dentro de los días de aviso) |
  /// pendientes | resueltos.
  Future<VistaVencimientos> vencimientos({String filtro = 'avisar', int? depositoId, String q = ''}) async =>
      VistaVencimientos.fromJson(
        await _get('/api/deposito/vencimientos', {
          'filtro': filtro,
          if (depositoId != null) 'deposito_id': '$depositoId',
          if (q.isNotEmpty) 'q': q,
        }) as Map<String, dynamic>,
      );

  /// [depositoId] null = en el local. Si ya había una anotación del mismo
  /// producto con esa fecha en ese lugar, la PC suma la cantidad ahí (`junto`).
  Future<Vencimiento> anotarVencimiento(
    String codigo,
    DateTime fecha, {
    int? cantidad,
    int? depositoId,
    String? nota,
    required String operacion,
  }) async => Vencimiento.fromJson(
    await _post('/api/deposito/vencimientos', {
      'codigo': codigo,
      'fecha': fechaParaPc(fecha),
      'cantidad': ?cantidad,
      'deposito_id': ?depositoId,
      if (nota != null && nota.trim().isNotEmpty) 'nota': nota.trim(),
      'operacion': operacion,
    }) as Map<String, dynamic>,
  );

  /// Repetirlo no hace nada (la PC contesta `repetida` y deja el primero).
  Future<Vencimiento> resolverVencimiento(int id, {String? motivo}) async => Vencimiento.fromJson(
    await _post('/api/deposito/vencimientos/$id/resolver', {'motivo': ?motivo}) as Map<String, dynamic>,
  );
}

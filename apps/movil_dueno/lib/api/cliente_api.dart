import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

import 'package:otter_comun/modelos_deposito.dart';
import 'package:otter_comun/red.dart';

import 'modelos.dart';
import 'modelos_voz.dart';

// Puertos, firma, normalizarServidor y esDireccionTailscale viven en el paquete
// común (los usa también la app del depósito): se reexportan para los imports de siempre.
export 'package:otter_comun/red.dart';

/// El contrato más viejo con el que la app todavía anda: con una PC de
/// contrato 2 funciona todo menos lo nuevo del 3, del 4 y del 5.
const contratoMinimo = 2;

/// El contrato que habla esta app entera. El 3 sumó el alta de productos y los
/// filtros guardados; el 4, lo que Leo hacía en la laptop y le faltaba acá: el
/// nombre y el rubro, el costo en el alta, el ajuste sobre el costo o la
/// ganancia, ofertas, el umbral de un producto, vencimientos y lo que se quitó
/// del carrito; el 5, preguntarle por voz. Una PC anterior contesta
/// `ruta_inexistente` solo en eso (ver [ApiError.pcVieja] y
/// [ClienteApi.contratoDeLaPc]).
const contratoApp = 5;

/// Desde este contrato la PC guarda los costos en el alta y ajusta los precios
/// sobre el costo o la ganancia. Hay que preguntarlo antes de ofrecerlo
/// ([ClienteApi.contratoDeLaPc]): una PC anterior ignora los costos en silencio.
const contratoConCostos = 4;

/// Y desde este, ofertas, el umbral de cada producto y vencimientos.
const contratoConOfertas = 4;

class ApiError implements Exception {
  ApiError(
    this.mensaje, {
    this.status,
    this.incierto = false,
    this.codigo,
    this.reintentarEnS,
    this.campo,
    this.haceMin,
    this.renglonesIguales,
    this.producto,
  });

  final String mensaje;
  final int? status;

  /// Se cortó la comunicación (o se agotó el tiempo) en medio de una
  /// escritura: la PC pudo haberla aplicado o no. NO hay que invitar a
  /// reintentar a ciegas, porque puede sumar o restar dos veces; primero
  /// hay que mirar cómo quedó (las pantallas recargan sus datos).
  final bool incierto;

  /// El slug de la API (`no_existe`, `precio_cambio`, `factura_ya_aplicada`…)
  /// o uno de la app: `no_tailscale`, `puerto_equivocado`, `otro_programa`,
  /// `actualizar_pc`, `ocupada`.
  final String? codigo;

  /// 429 del login: cuántos segundos faltan para poder probar de nuevo.
  final int? reintentarEnS;

  /// 422, 409 `precio_cambio` y 409 `ficha_cambio`: qué campo.
  final String? campo;

  /// 409 `factura_ya_aplicada`.
  final int? haceMin;
  final int? renglonesIguales;

  /// 409 `producto_existe`: el producto que ya tiene ese código (null si
  /// está dado de baja, que se revisa en el Panel).
  final Producto? producto;

  bool get sesionVencida => status == 401;

  /// La PC tiene una versión anterior que no conoce esta función (alta de
  /// productos y filtros son del contrato 3; ofertas, vencimientos y lo demás
  /// que tiene la laptop, del 4; la voz, del 5).
  bool get pcVieja => codigo == 'ruta_inexistente';
  bool get sinConexion => status == null && codigo == null;
  @override
  String toString() => mensaje;
}

/// Cliente HTTP de la API del celular (services/api_celular.py, contrato 5).
class ClienteApi {
  ClienteApi({
    required String servidor,
    this.token,
    http.Client? client,
    this.alVencerSesion,
    this.timeoutLectura = const Duration(seconds: 20),
    this.timeoutEscritura = const Duration(seconds: 60),
  })  : servidor = normalizarServidor(servidor),
        httpInterno = client == null ? httpClientPorDefecto() : null {
    _http = client ?? IOClient(httpInterno);
  }

  final String servidor;
  String? token;
  late final http.Client _http;

  /// El HttpClient de verdad cuando no se pasó `client` (las pruebas miran
  /// su idleTimeout); null si se pasó uno.
  final HttpClient? httpInterno;

  /// Se llama ante un 401 en cualquier pedido autenticado.
  void Function()? alVencerSesion;

  final Duration timeoutLectura;

  /// Las escrituras (y la subida de facturas) tienen más margen: cortarlas
  /// antes de tiempo deja la duda de si se aplicaron.
  final Duration timeoutEscritura;

  /// La PC le da a la IA hasta 17 segundos (dos intentos): más que eso.
  static const _timeoutVoz = Duration(seconds: 25);

  /// Leer la respuesta con la voz de Microsoft le lleva a la PC 7 como mucho. Si
  /// no llega, la dice el celular con la suya.
  static const _timeoutAudio = Duration(seconds: 8);

  static const _mensajeSinConexion =
      'No se pudo conectar con la PC del local. Revisá que esté prendida, con internet, y que Tailscale esté activo en los dos equipos.';
  static const _mensajeIncierto =
      'Se cortó la comunicación con la PC. No se sabe si se aplicó: revisá los últimos movimientos/precios antes de repetir.';
  static const _mensajeDireccionInvalida = 'La dirección de la PC no es válida';
  static const _mensajePuertoEquivocado =
      'Ese es el puerto del Dueño Remoto ($puertoDuenoRemoto). La app usa el $puertoPorDefecto.';
  static const _mensajeOtroPrograma = 'En esa dirección contesta otro programa, no la API del celular de Otter.';
  static const _mensajeActualizarPc = 'La PC del local tiene una versión vieja: hay que actualizarla.';
  static const _mensajeOcupada = 'La PC está ocupada: probá en unos segundos.';

  Uri _uri(String ruta, [Map<String, String>? query]) {
    final base = Uri.parse('$servidor$ruta');
    return query == null ? base : base.replace(queryParameters: query);
  }

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      };

  /// [escritura]: el pedido cambia datos en la PC (stock, precios, config).
  /// Ante un corte o un timeout no se sabe si llegó a aplicarse, así que en
  /// vez de "probá de nuevo" se tira un [ApiError.incierto]. Ninguna
  /// escritura se reintenta sola. [crudo]: lo que contesta no es JSON (un mp3).
  Future<dynamic> _enviar(Future<http.Response> Function() pedido,
      {bool autenticado = true, bool escritura = false, bool crudo = false, Duration? timeout}) async {
    // Antes de tocar la red: fuera de Tailscale no sale nada (ni el PIN ni el token).
    if (!esDireccionTailscale(servidor)) throw ApiError(mensajeNoTailscale, codigo: 'no_tailscale');
    http.Response r;
    try {
      r = await pedido().timeout(timeout ?? (escritura ? timeoutEscritura : timeoutLectura));
    } on FormatException {
      throw ApiError(_mensajeDireccionInvalida);
    } on ArgumentError {
      throw ApiError(_mensajeDireccionInvalida);
    } on HandshakeException {
      throw ApiError('Error de seguridad (HTTPS) al conectar con la PC del local.');
    } on TimeoutException {
      if (escritura) throw ApiError(_mensajeIncierto, incierto: true);
      throw ApiError('La PC del local tardó demasiado en responder. Probá de nuevo.');
    } on SocketException {
      throw ApiError(escritura ? _mensajeIncierto : _mensajeSinConexion, incierto: escritura);
    } on http.ClientException {
      throw ApiError(escritura ? _mensajeIncierto : _mensajeSinConexion, incierto: escritura);
    }
    final bien = r.statusCode >= 200 && r.statusCode < 300;
    if (bien && crudo) return r.bodyBytes;
    final cuerpo = r.bodyBytes.isEmpty ? null : _decodificar(r);
    if (bien) return cuerpo;
    if (r.statusCode == 401 && autenticado) alVencerSesion?.call();
    throw _error(cuerpo, r.statusCode);
  }

  dynamic _decodificar(http.Response r) {
    try {
      return jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      return null;
    }
  }

  static int? _entero(dynamic v) => v is num ? v.toInt() : null;

  ApiError _error(dynamic cuerpo, int status) {
    if (cuerpo is Map) {
      final detalle = cuerpo['detail'];
      String? mensaje;
      if (detalle is String) {
        mensaje = detalle;
      } else if (detalle is List && detalle.isNotEmpty && detalle.first is Map) {
        final msg = (detalle.first as Map)['msg'];
        if (msg is String) mensaje = msg.replaceFirst('Value error, ', '');
      }
      if (mensaje != null) {
        return ApiError(
          mensaje,
          status: status,
          codigo: cuerpo['codigo'] as String?,
          reintentarEnS: _entero(cuerpo['reintentar_en_s']),
          campo: cuerpo['campo']?.toString(),
          haceMin: _entero(cuerpo['hace_min']),
          renglonesIguales: _entero(cuerpo['renglones_iguales']),
          producto: cuerpo['producto'] is Map<String, dynamic>
              ? Producto.fromJson(cuerpo['producto'] as Map<String, dynamic>)
              : null,
        );
      }
      // {"ok": false, "error": "..."} es la forma del remote_api (8765).
      if (cuerpo.containsKey('error')) {
        return ApiError(_mensajePuertoEquivocado, status: status, codigo: 'puerto_equivocado');
      }
    }
    // El 503 en texto plano lo da uvicorn por encima de limit_concurrency,
    // ANTES de pasarle el pedido a la API: no se aplicó nada (no es incierto).
    if (status == 503 && cuerpo == null) return ApiError(_mensajeOcupada, status: status, codigo: 'ocupada');
    return ApiError('Error inesperado del servidor ($status)', status: status);
  }

  Future<dynamic> _get(String ruta, [Map<String, String>? query]) =>
      _enviar(() => _http.get(_uri(ruta, query), headers: _headers));

  /// Un POST se trata como escritura salvo que se diga lo contrario
  /// (vista previa, recalcular, mensaje de prueba): es lo seguro ante un corte.
  Future<dynamic> _post(String ruta, Object cuerpo, {bool escritura = true, Duration? timeout}) => _enviar(
      () => _http.post(_uri(ruta), headers: _headers, body: jsonEncode(cuerpo)),
      escritura: escritura,
      timeout: timeout);

  Future<dynamic> _put(String ruta, Object cuerpo) =>
      _enviar(() => _http.put(_uri(ruta), headers: _headers, body: jsonEncode(cuerpo)), escritura: true);

  Future<dynamic> _delete(String ruta, [Map<String, String>? query]) =>
      _enviar(() => _http.delete(_uri(ruta, query), headers: _headers), escritura: true);

  static String _ruta(String base, String codigo) => '$base/${Uri.encodeComponent(codigo)}';

  // ------------------------------ sesión ------------------------------ //

  /// GET /api/salud, verificando que conteste la API del celular de Otter
  /// (firma) y que entienda este contrato.
  Future<Salud> salud() async {
    final dynamic j;
    try {
      j = await _enviar(() => _http.get(_uri('/api/salud')), autenticado: false);
    } on ApiError catch (e) {
      // contestó algo que no habla nuestro idioma (ni el del remote_api)
      if (e.status != null && e.codigo == null) {
        throw ApiError(_mensajeOtroPrograma, status: e.status, codigo: 'otro_programa');
      }
      rethrow;
    }
    if (j is! Map<String, dynamic> || j['servicio'] != firmaApi) {
      throw ApiError(_mensajeOtroPrograma, codigo: 'otro_programa');
    }
    final s = Salud.fromJson(j);
    if (s.contrato < contratoMinimo) throw ApiError(_mensajeActualizarPc, codigo: 'actualizar_pc');
    _contratoPc = s.contrato;
    return s;
  }

  int? _contratoPc;

  /// El contrato que habla la PC. Lo pregunta la pantalla que cambia según la
  /// versión (el ajuste de precios, los costos del alta): una PC de contrato 3
  /// IGNORA en silencio lo que no conoce, así que no alcanza con probar. Con
  /// una PC al día se pregunta una sola vez; con una anterior, cada vez, así se
  /// nota apenas la actualizan sin tener que cerrar la app.
  Future<int> contratoDeLaPc() async {
    final ya = _contratoPc;
    if (ya != null && ya >= contratoApp) return ya;
    return (await salud()).contrato;
  }

  Future<Sesion> login(String pin) async {
    final j = await _enviar(
      () => _http.post(_uri('/api/auth/login'), headers: _headers, body: jsonEncode({'pin': pin})),
      autenticado: false,
    );
    return Sesion.fromJson(j as Map<String, dynamic>);
  }

  Future<String> yo() async => (await _get('/api/auth/yo') as Map<String, dynamic>)['usuario'] as String;

  // ----------------------------- dashboard ---------------------------- //

  Future<Dashboard> dashboard({String periodoTop = 'historico'}) async =>
      Dashboard.fromJson(await _get('/api/dashboard', {'periodo_top': periodoTop}) as Map<String, dynamic>);

  // ----------------------------- productos ---------------------------- //

  /// [limite]: cuántos productos traer como máximo (la API acepta hasta
  /// 2000; si no se indica, devuelve 200).
  Future<List<Producto>> productos({String q = '', String? campo, String valor = '', int? limite}) async {
    final query = {
      if (campo == null) 'q': q else ...{'campo': campo, 'valor': valor},
      if (limite != null) 'limite': '$limite',
    };
    final lista = await _get('/api/productos', query) as List;
    return [for (final p in lista) Producto.fromJson(p as Map<String, dynamic>)];
  }

  Future<Producto> producto(String codigo) async =>
      Producto.fromJson(await _get(_ruta('/api/productos', codigo)) as Map<String, dynamic>);

  /// Da de alta un producto que no existía (contrato 3), con la misma función
  /// que el alta del Panel: el stock inicial queda como una entrada firmada
  /// "dueño (celular)". Si el código ya existe, ApiError 409 `producto_existe`
  /// con [ApiError.producto]: mandarlo dos veces nunca crea dos productos, así
  /// que después de un corte se puede repetir sin miedo.
  Future<Producto> crearProducto(ProductoNuevo nuevo) async =>
      Producto.fromJson(await _post('/api/productos', nuevo.toJson()) as Map<String, dynamic>);

  /// Marcas, proveedores o rubros (`categoria`) que ya se usan, de los más
  /// usados a los menos: se sugieren al escribir para no inventar "CocaCola"
  /// al lado de "Coca-Cola".
  Future<List<String>> valoresCatalogo(String campo, {String q = ''}) async {
    final lista = await _get('/api/catalogo/valores', {'campo': campo, 'q': q}) as List;
    return [for (final v in lista) v as String];
  }

  /// Corrige el nombre, el rubro y el subrubro (contrato 4). [esperada] es lo
  /// que había cuando se abrió: si lo cambiaron desde el Panel mientras tanto,
  /// 409 `ficha_cambio` y no se pisa nada. Los precios no se tocan.
  Future<Producto> guardarFicha(String codigo, FichaProducto nueva, {required FichaProducto esperada}) async =>
      Producto.fromJson(await _put(_ruta('/api/ficha', codigo), {...nueva.toJson(), 'esperado': esperada.toJson()})
          as Map<String, dynamic>);

  // ------------------------------- stock ------------------------------ //

  Future<ResultadoStock> movimiento(String codigo, int cantidad, {required bool sumar, String? motivo}) async {
    final m = motivo?.trim();
    return ResultadoStock.fromJson(await _post('/api/stock/movimiento', {
      'codigo': codigo,
      'cantidad': cantidad,
      'operacion': sumar ? 'sumar' : 'restar',
      // null = "Alta manual" / "Baja manual" en la PC
      'motivo': m == null || m.isEmpty ? null : m,
    }) as Map<String, dynamic>);
  }

  Future<ResultadoStock> lector(String codigo, {bool sumar = false}) async => ResultadoStock.fromJson(
      await _post('/api/stock/lector', {'codigo': codigo, 'operacion': sumar ? 'sumar' : 'restar'})
          as Map<String, dynamic>);

  Future<List<Movimiento>> movimientos({int limite = 30, String? codigo}) async {
    final lista = await _get('/api/movimientos', {'limite': '$limite', 'codigo': ?codigo}) as List;
    return [for (final m in lista) Movimiento.fromJson(m as Map<String, dynamic>)];
  }

  // ------------------------------ precios ----------------------------- //

  Future<PreciosProducto> precios(String codigo) async =>
      PreciosProducto.fromJson(await _get(_ruta('/api/precios', codigo)) as Map<String, dynamic>);

  /// La cadena Costo s/IVA → Precio costo → % Ganancia → Precio final la
  /// calcula siempre la PC (pos_core/precios.recalcular), con [cambio] = el
  /// campo que tocó Leo. No escribe nada. Los valores van como los escribió
  /// (texto) para que la PC los lea igual que el Panel ("1.500" = mil quinientos).
  ///
  /// El IVA para pasar de un costo al otro es el que se eligió ([iva], en el
  /// alta) o el del producto [codigo] (algunos van con 10,5 %). Una PC anterior
  /// al contrato 4 usa siempre 21 %.
  Future<ValoresPrecio> recalcularPrecios(
      {required String cambio,
      Object? costoSinIva,
      Object? precioCosto,
      Object? margen,
      Object? precioFinal,
      double? iva,
      String? codigo}) async {
    Object? limpio(Object? v) => v is String ? (v.trim().isEmpty ? null : v.trim()) : v;
    final j = await _post(
        '/api/precios/recalcular',
        {
          'cambio': cambio,
          'costo_sin_iva': limpio(costoSinIva),
          'precio_costo': limpio(precioCosto),
          'margen': limpio(margen),
          'precio_final': limpio(precioFinal),
          'iva': ?iva,
          'codigo': ?codigo,
        },
        escritura: false);
    return ValoresPrecio.fromJson(j as Map<String, dynamic>);
  }

  /// Guarda exactamente los 4 valores que vio Leo (null = no tocar).
  /// [esperado] es la copia SIN TOCAR de `precios(codigo).crudos`: si en la
  /// base cambió alguno de los cuatro mientras tanto (una factura que pisó el
  /// costo, otro precio desde el Panel), la PC contesta 409 `precio_cambio` y
  /// no pisa nada. También vuelve seguro guardar de nuevo después de un corte.
  Future<CambioPrecios> guardarPrecios(String codigo, ValoresPrecio valores, {required CrudosPrecio esperado}) async =>
      CambioPrecios.fromJson(
          await _put(_ruta('/api/precios', codigo), {...valores.toJson(), 'esperado': esperado.toJson()})
              as Map<String, dynamic>);

  Map<String, dynamic> _ajuste(List<String> codigos, double? porcentaje, double? montoFijo, bool redondear) => {
        'codigos': codigos,
        'porcentaje': porcentaje,
        'monto_fijo': montoFijo,
        'redondear': redondear,
      };

  Future<List<CambioPrecio>> previsualizarPrecios(List<String> codigos,
      {double? porcentaje, double? montoFijo, bool redondear = true}) async {
    final lista = await _post('/api/precios/previsualizar', _ajuste(codigos, porcentaje, montoFijo, redondear),
        escritura: false) as List;
    return [for (final c in lista) CambioPrecio.fromJson(c as Map<String, dynamic>)];
  }

  /// Cada producto es una transacción con synchronous = FULL en el disco del
  /// local: con miles de códigos, un tiempo fijo puede no alcanzar (y cortarlo
  /// antes deja la duda de si se aplicó). 2000 códigos → 2 minutos.
  Duration timeoutAplicar(int cantidad) => timeoutEscritura + Duration(milliseconds: 30 * cantidad);

  /// [esperados] = {codigo: precio anterior} de la vista previa, y [codigos]
  /// tienen que ser exactamente sus claves. Un código cuyo precio ya no es
  /// ese no se toca: así "aplicar de nuevo" tras un corte no suma el
  /// aumento dos veces.
  Future<List<CambioPrecio>> aplicarPrecios(List<String> codigos,
      {required Map<String, double> esperados, double? porcentaje, double? montoFijo, bool redondear = true}) async {
    if (codigos.length != esperados.length || !codigos.every(esperados.containsKey)) {
      throw ArgumentError('esperados tiene que tener exactamente los mismos códigos que codigos');
    }
    final lista = await _post(
        '/api/precios/aplicar', {..._ajuste(codigos, porcentaje, montoFijo, redondear), 'esperados': esperados},
        timeout: timeoutAplicar(codigos.length)) as List;
    return [for (final c in lista) CambioPrecio.fromJson(c as Map<String, dynamic>)];
  }

  /// El ajuste que elige entre el costo y la ganancia (contrato 4), la misma
  /// función que la pestaña Filtros del Panel. La vista previa no escribe nada
  /// y es la misma cuenta que aplicar.
  Future<List<FilaAjuste>> previsualizarAjuste(List<String> codigos,
      {required SobreAjuste sobre, double? porcentaje, double? montoFijo, bool redondear = true}) async {
    final lista = await _post(
        '/api/ajustes/previsualizar',
        {
          'codigos': codigos,
          'sobre': sobre.clave,
          'porcentaje': porcentaje,
          'monto_fijo': montoFijo,
          'redondear': redondear,
        },
        escritura: false) as List;
    return _filasAjuste(lista);
  }

  /// [vistos] = {codigo: precio y costo ANTES del ajuste, los de la vista
  /// previa}. Un producto que ya no los tiene no se toca: así "aplicar de
  /// nuevo" tras un corte no suma el aumento dos veces.
  Future<List<FilaAjuste>> aplicarAjuste(Map<String, PreciosVistos> vistos,
      {required SobreAjuste sobre, double? porcentaje, double? montoFijo, bool redondear = true}) async {
    final lista = await _post(
        '/api/ajustes/aplicar',
        {
          'productos': [
            for (final MapEntry(key: codigo, value: v) in vistos.entries)
              {'codigo': codigo, 'precio': v.precio, 'costo': v.costo},
          ],
          'sobre': sobre.clave,
          'porcentaje': porcentaje,
          'monto_fijo': montoFijo,
          'redondear': redondear,
        },
        timeout: timeoutAplicar(vistos.length)) as List;
    return _filasAjuste(lista);
  }

  /// Lo que la PC tiene guardado HOY de esos productos (precio, costo y
  /// ganancia), para saber cómo quedó un ajuste que se cortó. Sale de una vista
  /// previa: trae lo que hay y no escribe nada (el 1 % es de relleno). Uno que
  /// ya no existe no viene.
  Future<Map<String, FilaAjuste>> preciosDeHoy(List<String> codigos) async => {
        for (final f in await previsualizarAjuste(codigos, sobre: SobreAjuste.ganancia, porcentaje: 1))
          if (f.ok) f.codigo: f.comoEsta,
      };

  static Map<String, dynamic> _ganancia(List<String> codigos, double margen, bool redondear) => {
        'codigos': codigos,
        'margen': margen,
        if (!redondear) 'redondear': false,
      };

  /// La misma ganancia para todos: cómo quedaría cada uno, sin escribir nada.
  Future<List<FilaAjuste>> previsualizarGanancia(List<String> codigos,
      {required double margen, bool redondear = true}) async {
    final lista =
        await _post('/api/ganancia/previsualizar', _ganancia(codigos, margen, redondear), escritura: false) as List;
    return _filasAjuste(lista);
  }

  /// Repetirlo deja los mismos números (no es "sumale 10 %", es "que todos
  /// ganen 40 %"): tras un corte se puede volver a aplicar sin miedo.
  Future<List<FilaAjuste>> aplicarGanancia(List<String> codigos,
      {required double margen, bool redondear = true}) async {
    final lista = await _post('/api/ganancia/aplicar', _ganancia(codigos, margen, redondear),
        timeout: timeoutAplicar(codigos.length)) as List;
    return _filasAjuste(lista);
  }

  static List<FilaAjuste> _filasAjuste(List lista) =>
      [for (final f in lista) FilaAjuste.fromJson(f as Map<String, dynamic>)];

  // ------------------------------ ofertas ----------------------------- //

  /// Las del Panel (contrato 4), de la más nueva a la más vieja: las que
  /// todavía corren o, con [anteriores], las vencidas y canceladas.
  Future<List<OfertaGuardada>> ofertas({bool anteriores = false}) async {
    final lista = await _get('/api/ofertas', anteriores ? {'filtro': 'anteriores'} : null) as List;
    return [for (final o in lista) OfertaGuardada.fromJson(o as Map<String, dynamic>)];
  }

  /// Cómo quedaría, con la cuenta de la Caja. No crea nada.
  Future<VistaOferta> previsualizarOferta(String codigo,
          {required TipoOferta tipo, required double valor, required int dias}) async =>
      VistaOferta.fromJson(await _post(
          '/api/ofertas/previsualizar', {'codigo': codigo, 'tipo_descuento': tipo.clave, 'valor': valor, 'dias': dias},
          escritura: false) as Map<String, dynamic>);

  /// [precioNormal] es el de la vista previa: si cambió mientras tanto, 409
  /// `precio_cambio` (un 20 % sobre otro precio no es lo que se aceptó).
  /// Mandarla dos veces no crea dos: contesta la que ya estaba, `repetida`.
  Future<OfertaGuardada> crearOferta(String codigo,
          {required TipoOferta tipo,
          required double valor,
          required int dias,
          required double precioNormal,
          String descripcion = ''}) async =>
      OfertaGuardada.fromJson(await _post('/api/ofertas', {
        'codigo': codigo,
        'tipo_descuento': tipo.clave,
        'valor': valor,
        'dias': dias,
        'descripcion': descripcion,
        'precio_normal': precioNormal,
      }) as Map<String, dynamic>);

  /// Contesta lo que la Caja cobra AHORA por ese producto. Repetirlo no hace nada.
  Future<OfertaGuardada> cancelarOferta(int id) async =>
      OfertaGuardada.fromJson(await _post('/api/ofertas/$id/cancelar', {}) as Map<String, dynamic>);

  // ---------------------------- vencimientos --------------------------- //

  /// Lo mismo que ve el empleado en Otter Depósito y la pestaña Vencimientos
  /// del Panel (contrato 4). [filtro]: avisar (lo vencido y lo que vence dentro
  /// de los días de aviso) | pendientes | resueltos.
  Future<VistaVencimientos> vencimientos({String filtro = 'avisar'}) async => VistaVencimientos.fromJson(
      await _get('/api/vencimientos', {'filtro': filtro}) as Map<String, dynamic>);

  /// [depositoId] null = en el local. No toca ningún stock. Con la misma
  /// [operacion] (un reintento) no se anota dos veces.
  Future<Vencimiento> anotarVencimiento(String codigo, DateTime fecha,
          {int? cantidad, int? depositoId, String? nota, required String operacion}) async =>
      Vencimiento.fromJson(await _post('/api/vencimientos', {
        'codigo': codigo,
        'fecha': fechaParaPc(fecha),
        'cantidad': ?cantidad,
        'deposito_id': ?depositoId,
        'nota': ?nota,
        'operacion': operacion,
      }) as Map<String, dynamic>);

  /// Repetirlo no hace nada (la PC contesta `repetida` y deja el primero).
  Future<Vencimiento> resolverVencimiento(int id, {required String motivo}) async => Vencimiento.fromJson(
      await _post('/api/vencimientos/$id/resolver', {'motivo': motivo}) as Map<String, dynamic>);

  /// Con cuántos días de anticipación se avisa (1 a 365). Lo elige Leo: vale
  /// también para el celular del empleado. Contesta los números, sin la lista.
  Future<VistaVencimientos> guardarDiasDeAviso(int dias) async => VistaVencimientos.fromJson(
      await _put('/api/config/vencimientos', {'dias_aviso': dias}) as Map<String, dynamic>);

  // ----------------------- quitado del carrito ------------------------ //

  /// Las líneas que se quitaron en la Caja antes de cobrar, de la más nueva a
  /// la más vieja (contrato 4). Solo se miran: es el registro.
  Future<LineasEliminadas> lineasEliminadas({int limite = 200}) async => LineasEliminadas.fromJson(
      await _get('/api/lineas-eliminadas', {'limite': '$limite'}) as Map<String, dynamic>);

  // -------------------------------- voz -------------------------------- //

  // Preguntar no cambia nada (contrato 5): repetirlo tras un corte es seguro.
  // `contexto` es el de la última respuesta, tal cual: con eso la PC entiende
  // "¿y el costo?".

  Future<RespuestaVoz> _voz(String ruta, Map<String, dynamic> cuerpo) async => RespuestaVoz.fromJson(
      await _post(ruta, cuerpo, escritura: false, timeout: _timeoutVoz) as Map<String, dynamic>);

  /// [otras]: las demás lecturas que hizo el celular de lo que dijo Leo.
  Future<RespuestaVoz> preguntarPorVoz(String texto,
          {List<String> otras = const [], Map<String, dynamic>? contexto}) =>
      _voz('/api/voz/consulta', {'texto': texto, 'alternativas': otras, 'contexto': contexto});

  /// Tocó una de las opciones en vez de decir cuál.
  Future<RespuestaVoz> elegirPorVoz(OpcionVoz cual, {Map<String, dynamic>? contexto}) => _voz('/api/voz/elegir',
      {if (cual.filtro == null) 'codigo': cual.codigo else 'filtro': cual.filtro, 'contexto': contexto});

  /// Contestó sobre otro producto. Si lo eligió por un apodo, la PC lo olvida.
  Future<RespuestaVoz> noEraEse({int? apodoId, Map<String, dynamic>? contexto}) =>
      _voz('/api/voz/no-era-ese', {'apodo_id': apodoId, 'contexto': contexto});

  /// Si la PC tiene la IA cargada, qué voces tiene y cuántos apodos sabe.
  Future<EstadoVoz> estadoDeLaVoz() async =>
      EstadoVoz.fromJson(await _get('/api/voz/estado') as Map<String, dynamic>);

  Future<List<ApodoGuardado>> apodos() async => [
        for (final a in await _get('/api/voz/apodos') as List) ApodoGuardado.fromJson(a as Map<String, dynamic>)
      ];

  /// Repetirlo no hace nada: si ya no estaba, también da bien.
  Future<void> olvidarApodo(int id) async => await _delete('/api/voz/apodos/$id');

  /// El mp3 de una respuesta ([RespuestaVoz.audio], o "muestra") leída por
  /// `elena` o `tomas`. La PC no acepta cualquier texto: solo lee lo que armó.
  Future<Uint8List> audioDeVoz(String numero, String voz) async => await _enviar(
      () => _http.get(_uri('/api/voz/audio/$numero', {'voz': voz}), headers: _headers),
      crudo: true,
      timeout: _timeoutAudio) as Uint8List;

  // ----------------------------- depósitos ----------------------------- //

  /// Los depósitos que maneja el empleado desde su celular (app "Otter
  /// Depósito"). Leo solo los mira. Una PC que todavía no los tiene contesta
  /// `ruta_inexistente` ([ApiError.pcVieja]) o 503 `base_desactualizada`.
  Future<List<Deposito>> depositos() async =>
      [for (final d in await _get('/api/depositos') as List) Deposito.fromJson(d as Map<String, dynamic>)];

  Future<DepositoConLista> deposito(int id) async =>
      DepositoConLista.fromJson(await _get('/api/depositos/$id') as Map<String, dynamic>);

  Future<List<MovimientoDeposito>> movimientosDepositos({int limite = 50}) async => [
        for (final m in await _get('/api/depositos/movimientos', {'limite': '$limite'}) as List)
          MovimientoDeposito.fromJson(m as Map<String, dynamic>)
      ];

  // ------------------------------ filtros ----------------------------- //

  Future<List<FiltroResumen>> filtros() async {
    final lista = await _get('/api/filtros') as List;
    return [for (final f in lista) FiltroResumen.fromJson(f as Map<String, dynamic>)];
  }

  Future<FiltroDetalle> filtro(String nombre) async =>
      FiltroDetalle.fromJson(await _get(_ruta('/api/filtros', nombre)) as Map<String, dynamic>);

  /// Crea un filtro. NO pisa uno que ya se llame así (409 `filtro_existe`):
  /// el Panel sí lo haría, y desde el celular se llevaría puesto uno de la PC.
  Future<FiltroResumen> crearFiltro(String nombre, List<String> codigos) async => FiltroResumen.fromJson(
      await _post('/api/filtros', {'nombre': nombre, 'codigos': codigos}) as Map<String, dynamic>);

  /// Cambia los productos de un filtro solo si sigue siendo el que se cargó
  /// ([huella]); si lo guardaron en otro lado mientras tanto, 409 `filtro_cambio`.
  Future<FiltroResumen> guardarFiltro(String nombre, List<String> codigos, {required String huella}) async =>
      FiltroResumen.fromJson(
          await _put(_ruta('/api/filtros', nombre), {'codigos': codigos, 'huella': huella}) as Map<String, dynamic>);

  /// Lo borra (también del Panel) solo si sigue siendo el que se cargó.
  Future<void> borrarFiltro(String nombre, {required String huella}) async =>
      await _delete(_ruta('/api/filtros', nombre), {'huella': huella});

  // ------------------------------ alertas ----------------------------- //

  Future<List<Alerta>> alertas({int limite = 1000}) async {
    final lista = await _get('/api/alertas', {'limite': '$limite'}) as List;
    return [for (final a in lista) Alerta.fromJson(a as Map<String, dynamic>)];
  }

  Future<ConfigAlertas> configAlertas() async =>
      ConfigAlertas.fromJson(await _get('/api/config/alertas') as Map<String, dynamic>);

  /// Desde el celular solo se prende o apaga el bot (corte de emergencia).
  /// El token y el chat se cargan en el Panel de la PC: un token no se tipea
  /// en un celular (regla 4) y una sesión robada no puede desviar las alertas.
  Future<ConfigAlertas> guardarTelegram({required bool habilitado}) async =>
      ConfigAlertas.fromJson(await _put('/api/config/telegram', {'habilitado': habilitado}) as Map<String, dynamic>);

  /// Solo manda un mensaje de prueba: repetirlo no rompe nada.
  Future<ResultadoPrueba> probarTelegram() async => ResultadoPrueba.fromJson(
      await _post('/api/config/telegram/probar', {}, escritura: false) as Map<String, dynamic>);

  Future<EstadoUmbrales> guardarUmbrales(int minimo, int maximo) async => EstadoUmbrales.fromJson(
      await _put('/api/config/umbrales', {'stock_minimo': minimo, 'stock_maximo': maximo}) as Map<String, dynamic>);

  /// Borra el umbral global; los umbrales propios de cada producto no se tocan.
  Future<EstadoUmbrales> quitarUmbralGlobal() async =>
      EstadoUmbrales.fromJson(await _delete('/api/config/umbral-global') as Map<String, dynamic>);

  /// Los productos con su propio umbral (contrato 4). Los demás siguen al general.
  Future<UmbralesPropios> umbralesPropios({String q = ''}) async => UmbralesPropios.fromJson(
      await _get('/api/config/umbrales-propios', q.isEmpty ? null : {'q': q}) as Map<String, dynamic>);

  /// 0 = no avisar por ese lado. Contesta el producto como quedó.
  Future<Producto> guardarUmbralPropio(String codigo, int minimo, int maximo) async => Producto.fromJson(
      await _put(_ruta('/api/config/umbrales-propios', codigo), {'stock_minimo': minimo, 'stock_maximo': maximo})
          as Map<String, dynamic>);

  /// El producto vuelve a seguir al umbral general.
  Future<Producto> quitarUmbralPropio(String codigo) async => Producto.fromJson(
      await _delete(_ruta('/api/config/umbrales-propios', codigo)) as Map<String, dynamic>);

  // ------------------------------ facturas ---------------------------- //

  /// Solo lee el PDF (no toca el stock), pero subirlo y analizarlo puede
  /// tardar: usa el tiempo de las escrituras.
  Future<FacturaAnalizada> analizarFactura(List<int> bytes, String nombre) async {
    final j = await _enviar(() async {
      final pedido = http.MultipartRequest('POST', _uri('/api/facturas/analizar'))
        ..headers.addAll({if (token != null) 'Authorization': 'Bearer $token'})
        ..files.add(http.MultipartFile.fromBytes('archivo', bytes, filename: nombre));
      return http.Response.fromStream(await _http.send(pedido));
    }, timeout: timeoutEscritura);
    return FacturaAnalizada.fromJson(j as Map<String, dynamic>);
  }

  /// Si en la última hora ya se cargó una factura con el mismo nombre y algún
  /// renglón igual, la PC contesta 409 `factura_ya_aplicada` (ApiError con
  /// [ApiError.haceMin] y [ApiError.renglonesIguales]); [forzar] la carga igual.
  Future<List<ResultadoFactura>> aplicarFactura(String nombre, List<ItemFactura> items, {bool forzar = false}) async {
    final lista = await _post('/api/facturas/aplicar', {
      'factura_nombre': nombre,
      'items': [for (final i in items) i.toJson()],
      'forzar': forzar,
    }) as List;
    return [for (final r in lista) ResultadoFactura.fromJson(r as Map<String, dynamic>)];
  }
}

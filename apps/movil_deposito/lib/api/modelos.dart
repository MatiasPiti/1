// Modelos de las respuestas de la API del depósito (services/api_celular.py,
// rutas /api/deposito/...). La forma exacta de cada una está en
// test/fixtures/contrato_deposito_v1.json, que escribe el backend
// (tests/test_contrato_deposito.py) y que test/contrato_test.dart parsea
// entero con estos modelos: si la API cambia un campo, falla la prueba y
// no el celular del empleado.

int _i(Object? v) => v is num ? v.toInt() : 0;
int? _iON(Object? v) => v is num ? v.toInt() : null;
double _d(Object? v) => v is num ? v.toDouble() : 0;
String _s(Object? v) => v is String ? v : (v?.toString() ?? '');
bool _b(Object? v) => v == true;

/// GET /api/salud: lo que dice la PC de sí misma (sin sesión).
class Salud {
  Salud({required this.servicio, required this.contrato, required this.nombreLocal, required this.versionApi});

  factory Salud.fromJson(Map<String, dynamic> j) => Salud(
    servicio: _s(j['servicio']),
    contrato: _i(j['contrato']),
    nombreLocal: _s(j['nombre_local']),
    versionApi: _s(j['version_api']),
  );

  final String servicio;
  final int contrato;
  final String nombreLocal;
  final String versionApi;
}

/// GET /api/deposito/estado: si la app del depósito puede entrar, y si no, qué falta.
class EstadoDeposito {
  EstadoDeposito({required this.disponible, required this.motivo, required this.detalle});

  factory EstadoDeposito.fromJson(Map<String, dynamic> j) =>
      EstadoDeposito(disponible: _b(j['disponible']), motivo: j['motivo'] as String?, detalle: _s(j['detalle']));

  final bool disponible;

  /// null | pin_no_definido | acceso_quitado | base_desactualizada |
  /// base_no_disponible | secreto_ilegible
  final String? motivo;
  final String detalle;
}

class Sesion {
  Sesion({required this.token, required this.usuario, required this.expira, required this.nombreLocal});

  factory Sesion.fromJson(Map<String, dynamic> j) => Sesion(
    token: _s(j['token']),
    usuario: _s(j['usuario']),
    expira: DateTime.fromMillisecondsSinceEpoch(_i(j['expira']) * 1000),
    nombreLocal: _s(j['nombre_local']),
  );

  final String token;
  final String usuario;
  final DateTime expira;
  final String nombreLocal;
}

/// Un depósito con cuánto tiene adentro.
class Deposito {
  Deposito({
    required this.id,
    required this.nombre,
    required this.activo,
    required this.productos,
    required this.productosConStock,
    required this.unidades,
    required this.actualizadoEn,
    this.repetida = false,
  });

  factory Deposito.fromJson(Map<String, dynamic> j) => Deposito(
    id: _i(j['id']),
    nombre: _s(j['nombre']),
    activo: j['activo'] != false,
    productos: _i(j['productos']),
    productosConStock: _i(j['productos_con_stock']),
    unidades: _i(j['unidades']),
    actualizadoEn: _s(j['actualizado_en']),
    repetida: _b(j['repetida']),
  );

  final int id;
  final String nombre;
  final bool activo;

  /// Productos en la lista del depósito (incluidos los que quedaron en 0).
  final int productos;
  final int productosConStock;
  final int unidades;
  final String actualizadoEn;

  /// La PC ya tenía esta operación (la app la reintentó tras un corte).
  final bool repetida;
}

/// Un producto adentro de un depósito.
class ProductoEnDeposito {
  ProductoEnDeposito({
    required this.codigo,
    required this.nombre,
    required this.precioVenta,
    required this.cantidad,
    required this.stockLocal,
    required this.activo,
  });

  factory ProductoEnDeposito.fromJson(Map<String, dynamic> j) => ProductoEnDeposito(
    codigo: _s(j['codigo']),
    nombre: _s(j['nombre']),
    precioVenta: _d(j['precio_venta']),
    cantidad: _i(j['cantidad']),
    stockLocal: _i(j['stock_local']),
    activo: j['activo'] != false,
  );

  final String codigo;
  final String nombre;
  final double precioVenta;

  /// Lo que hay en ESTE depósito.
  final int cantidad;

  /// Lo que hay en el local (el stock que descuenta la Caja).
  final int stockLocal;

  /// false: lo dieron de baja en el Panel (se puede corregir, no sumar).
  final bool activo;
}

/// GET /api/deposito/depositos/{id}: el depósito y su lista.
class DepositoConLista {
  DepositoConLista({required this.deposito, required this.lista});

  factory DepositoConLista.fromJson(Map<String, dynamic> j) => DepositoConLista(
    deposito: Deposito.fromJson(j),
    lista: [for (final p in (j['lista'] as List? ?? const [])) ProductoEnDeposito.fromJson(p as Map<String, dynamic>)],
  );

  final Deposito deposito;
  final List<ProductoEnDeposito> lista;
}

/// Lo que contesta la PC a sumar, restar, corregir, dar de alta o pasar.
class Resultado {
  Resultado({
    required this.depositoId,
    required this.deposito,
    required this.codigo,
    required this.nombre,
    required this.precioVenta,
    required this.antes,
    required this.cantidad,
    required this.stockLocal,
    required this.repetida,
    this.destino,
    this.ventasPendientes = 0,
  });

  factory Resultado.fromJson(Map<String, dynamic> j) {
    final destino = j['destino'];
    final pendientes = j['ventas_pendientes'];
    return Resultado(
      depositoId: _i(j['deposito_id']),
      deposito: _s(j['deposito']),
      codigo: _s(j['codigo']),
      nombre: _s(j['nombre']),
      precioVenta: _d(j['precio_venta']),
      antes: _iON(j['antes']),
      cantidad: _i(j['cantidad']),
      stockLocal: _i(j['stock_local']),
      repetida: _b(j['repetida']),
      destino: destino is Map<String, dynamic> ? Destino.fromJson(destino) : null,
      ventasPendientes: pendientes is Map ? _i(pendientes['unidades']) : 0,
    );
  }

  final int depositoId;
  final String deposito;
  final String codigo;
  final String nombre;
  final double precioVenta;

  /// Lo que había antes (null si la operación ya estaba hecha).
  final int? antes;

  /// Lo que quedó en este depósito.
  final int cantidad;
  final int stockLocal;

  /// La PC ya tenía esta operación: no se aplicó de nuevo.
  final bool repetida;

  /// Solo en un traspaso: a dónde fue.
  final Destino? destino;

  /// Al pasar al local: unidades que el servicio de stock todavía va a
  /// descontar por ventas que se hicieron con el local en 0.
  final int ventasPendientes;
}

class Destino {
  Destino({required this.alLocal, this.id, this.nombre = '', required this.cantidad});

  factory Destino.fromJson(Map<String, dynamic> j) {
    final alLocal = j['tipo'] == 'local';
    return Destino(
      alLocal: alLocal,
      id: _iON(j['id']),
      nombre: _s(j['nombre']),
      cantidad: alLocal ? _i(j['stock_local']) : _i(j['cantidad']),
    );
  }

  final bool alLocal;
  final int? id;
  final String nombre;

  /// Lo que quedó en el destino (en el local o en el otro depósito).
  final int cantidad;
}

/// Un producto del sistema, buscado por nombre o código (sin costos).
class ProductoCatalogo {
  ProductoCatalogo({
    required this.codigo,
    required this.nombre,
    required this.precioVenta,
    required this.stockLocal,
    required this.enDepositos,
  });

  factory ProductoCatalogo.fromJson(Map<String, dynamic> j) => ProductoCatalogo(
    codigo: _s(j['codigo']),
    nombre: _s(j['nombre']),
    precioVenta: _d(j['precio_venta']),
    stockLocal: _i(j['stock_local']),
    enDepositos: _i(j['en_depositos']),
  );

  final String codigo;
  final String nombre;
  final double precioVenta;
  final int stockLocal;
  final int enDepositos;
}

/// GET /api/deposito/productos/{codigo}: dónde hay de un producto.
class StockProducto {
  StockProducto({
    required this.codigo,
    required this.nombre,
    required this.precioVenta,
    required this.stockLocal,
    required this.activo,
    required this.porDeposito,
    required this.totalDepositos,
  });

  factory StockProducto.fromJson(Map<String, dynamic> j) => StockProducto(
    codigo: _s(j['codigo']),
    nombre: _s(j['nombre']),
    precioVenta: _d(j['precio_venta']),
    stockLocal: _i(j['stock_local']),
    activo: j['activo'] != false,
    porDeposito: [
      for (final d in (j['por_deposito'] as List? ?? const []))
        (id: _i((d as Map)['id']), nombre: _s(d['nombre']), cantidad: _i(d['cantidad'])),
    ],
    totalDepositos: _i(j['total_depositos']),
  );

  final String codigo;
  final String nombre;
  final double precioVenta;
  final int stockLocal;
  final bool activo;
  final List<({int id, String nombre, int cantidad})> porDeposito;
  final int totalDepositos;
}

class MovimientoDeposito {
  MovimientoDeposito({
    required this.id,
    required this.fechaHora,
    required this.tipo,
    required this.codigo,
    required this.nombre,
    required this.cantidad,
    required this.resultante,
    required this.destino,
    required this.detalle,
    required this.usuario,
  });

  factory MovimientoDeposito.fromJson(Map<String, dynamic> j) => MovimientoDeposito(
    id: _i(j['id']),
    fechaHora: _s(j['fecha_hora']),
    tipo: _s(j['tipo']),
    codigo: j['codigo'] as String?,
    nombre: j['nombre'] as String?,
    cantidad: _i(j['cantidad']),
    resultante: _iON(j['cantidad_resultante']),
    destino: j['destino'] as String?,
    detalle: j['detalle'] as String?,
    usuario: _s(j['usuario']),
  );

  final int id;
  final String fechaHora;

  /// CREAR, RENOMBRAR, ELIMINAR, ENTRADA, SALIDA, CORRECCION, ALTA, QUITAR,
  /// TRASPASO_SALIDA, TRASPASO_ENTRADA, AL_LOCAL
  final String tipo;
  final String? codigo;
  final String? nombre;
  final int cantidad;
  final int? resultante;
  final String? destino;
  final String? detalle;
  final String usuario;

  /// Cómo se lee en la pantalla ("Llegaron 24", "Al local 5"...).
  String get descripcion => switch (tipo) {
    'ENTRADA' => 'Llegaron $cantidad',
    'SALIDA' => 'Salieron $cantidad${detalle == null ? '' : ' ($detalle)'}',
    'CORRECCION' => 'Conteo: ${detalle ?? 'corregido'}',
    'ALTA' => 'Producto nuevo con $cantidad',
    'QUITAR' => 'Sacado de la lista',
    'AL_LOCAL' => 'Pasaron $cantidad al local',
    'TRASPASO_SALIDA' => 'Pasaron $cantidad a «${destino ?? ''}»',
    'TRASPASO_ENTRADA' => 'Llegaron $cantidad de «${destino ?? ''}»',
    'CREAR' => 'Depósito creado',
    'RENOMBRAR' => 'Nombre cambiado (${detalle ?? ''})',
    'ELIMINAR' => 'Depósito eliminado',
    _ => tipo,
  };
}

/// Un cambio de precio (lo anota la PC sola, venga de donde venga).
class CambioPrecio {
  CambioPrecio({
    required this.id,
    required this.codigo,
    required this.nombre,
    required this.antes,
    required this.despues,
    required this.diferencia,
    required this.subio,
    required this.porcentaje,
    required this.fechaHora,
  });

  factory CambioPrecio.fromJson(Map<String, dynamic> j) => CambioPrecio(
    id: _i(j['id']),
    codigo: _s(j['codigo']),
    nombre: _s(j['nombre']),
    antes: _d(j['antes']),
    despues: _d(j['despues']),
    diferencia: _d(j['diferencia']),
    subio: _b(j['subio']),
    porcentaje: j['porcentaje'] is num ? (j['porcentaje'] as num).toDouble() : null,
    fechaHora: _s(j['fecha_hora']),
  );

  final int id;
  final String codigo;
  final String nombre;
  final double antes;
  final double despues;
  final double diferencia;
  final bool subio;

  /// null si antes valía 0 (no hay "subió infinito %").
  final double? porcentaje;
  final String fechaHora;
}

/// GET /api/deposito/cambios-precio: lo nuevo desde el último que se mostró.
class LoteCambios {
  LoteCambios({
    required this.cambios,
    required this.ultimoId,
    required this.total,
    required this.subieron,
    required this.bajaron,
    required this.hayMas,
    required this.reiniciado,
  });

  factory LoteCambios.fromJson(Map<String, dynamic> j) {
    final r = j['resumen'] as Map<String, dynamic>? ?? const {};
    return LoteCambios(
      cambios: [for (final c in (j['cambios'] as List? ?? const [])) CambioPrecio.fromJson(c as Map<String, dynamic>)],
      ultimoId: _i(j['ultimo_id']),
      total: _i(r['total']),
      subieron: _i(r['subieron']),
      bajaron: _i(r['bajaron']),
      hayMas: _b(j['hay_mas']),
      reiniciado: _b(j['reiniciado']),
    );
  }

  final List<CambioPrecio> cambios;

  /// Desde dónde seguir la próxima vez.
  final int ultimoId;

  /// Cuántos hay en total (aunque [cambios] venga cortada).
  final int total;
  final int subieron;
  final int bajaron;
  final bool hayMas;

  /// La base de la PC volvió atrás (restauraron una copia): empezar de nuevo desde [ultimoId].
  final bool reiniciado;
}

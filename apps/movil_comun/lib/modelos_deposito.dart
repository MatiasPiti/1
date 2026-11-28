// Modelos de los depósitos que usan las DOS apps: la del empleado (Otter
// Depósito, que los maneja) y la de Leo (Panel Dueño, que solo los mira). La
// API les contesta con la misma forma a las dos (services/api_celular.py), y
// la forma exacta está en apps/movil_deposito/test/fixtures/contrato_deposito_v1.json.

int _i(Object? v) => v is num ? v.toInt() : 0;
int? _iON(Object? v) => v is num ? v.toInt() : null;
double _d(Object? v) => v is num ? v.toDouble() : 0;
String _s(Object? v) => v is String ? v : (v?.toString() ?? '');
bool _b(Object? v) => v == true;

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

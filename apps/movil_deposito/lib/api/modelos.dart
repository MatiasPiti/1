// Modelos de las respuestas de la API del depósito (services/api_celular.py,
// rutas /api/deposito/...). La forma exacta de cada una está en
// test/fixtures/contrato_deposito_v1.json, que escribe el backend
// (tests/test_contrato_deposito.py) y que test/contrato_test.dart parsea
// entero con estos modelos: si la API cambia un campo, falla la prueba y
// no el celular del empleado.

export 'package:otter_comun/modelos_deposito.dart';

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

/// Una fecha de vencimiento anotada (pos_core/vencimientos.py). Todo es
/// opcional menos el producto y la fecha: la cantidad, el depósito y la nota
/// pueden venir vacíos.
class Vencimiento {
  Vencimiento({
    required this.id,
    required this.codigo,
    required this.nombre,
    required this.fecha,
    required this.diasRestantes,
    required this.estado,
    required this.cantidad,
    required this.depositoId,
    required this.deposito,
    required this.nota,
    required this.usuario,
    required this.resuelto,
    required this.resolucion,
    required this.productoActivo,
    this.repetida = false,
    this.junto = false,
  });

  factory Vencimiento.fromJson(Map<String, dynamic> j) => Vencimiento(
    id: _i(j['id']),
    codigo: _s(j['codigo']),
    nombre: _s(j['nombre']),
    fecha: _s(j['fecha']),
    diasRestantes: _i(j['dias_restantes']),
    estado: _s(j['estado']),
    cantidad: _iON(j['cantidad']),
    depositoId: _iON(j['deposito_id']),
    deposito: j['deposito'] as String?,
    nota: j['nota'] as String?,
    usuario: _s(j['usuario']),
    resuelto: _b(j['resuelto']),
    resolucion: j['resolucion'] as String?,
    productoActivo: j['producto_activo'] != false,
    repetida: _b(j['repetida']),
    junto: _b(j['junto']),
  );

  final int id;
  final String codigo;
  final String nombre;

  /// Año-mes-día, como la guarda la PC.
  final String fecha;

  /// Negativo si ya venció. Lo calcula la PC con SU fecha de hoy.
  final int diasRestantes;

  /// vencido | por_vencer | mas_adelante
  final String estado;
  final int? cantidad;

  /// null = en el local (o sin decir dónde).
  final int? depositoId;
  final String? deposito;
  final String? nota;
  final String usuario;
  final bool resuelto;
  final String? resolucion;

  /// El producto se dio de baja después de anotarlo.
  final bool productoActivo;

  /// Ya se había anotado con ese número de operación (un reintento).
  final bool repetida;

  /// Había otra anotación del mismo producto, fecha y lugar: se sumó ahí.
  final bool junto;

  bool get vencido => estado == 'vencido';
  bool get porVencer => estado == 'por_vencer';

  DateTime? get dia => DateTime.tryParse(fecha);
}

/// GET /api/deposito/vencimientos: los números de arriba y la lista pedida.
class VistaVencimientos {
  VistaVencimientos({
    required this.diasAviso,
    required this.hoy,
    required this.vencidos,
    required this.porVencer,
    required this.pendientes,
    required this.lista,
  });

  factory VistaVencimientos.fromJson(Map<String, dynamic> j) => VistaVencimientos(
    diasAviso: _i(j['dias_aviso']),
    hoy: _s(j['hoy']),
    vencidos: _i(j['vencidos']),
    porVencer: _i(j['por_vencer']),
    pendientes: _i(j['pendientes']),
    lista: [for (final v in (j['lista'] as List? ?? const [])) Vencimiento.fromJson(v as Map<String, dynamic>)],
  );

  /// Con cuántos días de anticipación avisa (lo elige Leo en su Panel; 14 si no tocó nada).
  final int diasAviso;
  final String hoy;
  final int vencidos;
  final int porVencer;

  /// Todo lo anotado que nadie dio por resuelto (también lo de más adelante).
  final int pendientes;
  final List<Vencimiento> lista;

  int get paraAvisar => vencidos + porVencer;
}

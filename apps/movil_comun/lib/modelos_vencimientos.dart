// Las fechas de vencimiento (pos_core/vencimientos.py), como las manda la PC.
// Las ven las dos apps: el empleado con su sesión (/api/deposito/vencimientos)
// y Leo con la suya (/api/vencimientos). La forma es la misma.

int _i(Object? v) => v is num ? v.toInt() : 0;
int? _iON(Object? v) => v is num ? v.toInt() : null;
String _s(Object? v) => v is String ? v : (v?.toString() ?? '');
bool _b(Object? v) => v == true;

/// Una fecha de vencimiento anotada. Todo es opcional menos el producto y la
/// fecha: la cantidad, el depósito y la nota pueden venir vacíos.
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
    this.creadoEn = '',
    this.resueltoPor,
    this.resueltoEn,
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
    creadoEn: _s(j['creado_en']),
    resuelto: _b(j['resuelto']),
    resolucion: j['resolucion'] as String?,
    resueltoPor: j['resuelto_por'] as String?,
    resueltoEn: j['resuelto_en'] as String?,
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

  /// Quién la anotó, y cuándo.
  final String usuario;
  final String creadoEn;

  final bool resuelto;
  final String? resolucion;

  /// Quién la dio por resuelta (no siempre es quien la anotó), y cuándo.
  final String? resueltoPor;
  final String? resueltoEn;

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

/// Los números de arriba y la lista pedida. El cambio de los días de aviso
/// (PUT /api/config/vencimientos, solo Leo) contesta lo mismo sin la lista.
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

  /// Con cuántos días de anticipación avisa (lo elige Leo; 14 si no tocó nada).
  final int diasAviso;
  final String hoy;
  final int vencidos;
  final int porVencer;

  /// Todo lo anotado que nadie dio por resuelto (también lo de más adelante).
  final int pendientes;
  final List<Vencimiento> lista;

  int get paraAvisar => vencidos + porVencer;
}

// Modelos del contrato 4 de ApiCelular (services/api_celular.py). La forma
// exacta de cada respuesta está en test/fixtures: contrato_api_celular_v3.json
// (lo de siempre) y contrato_api_celular_v4.json (lo que sumó el 4). Los
// escribe el backend, y test/contrato_test.dart y test/contrato_4_test.dart
// los parsean enteros con estos fromJson: cambiar un campo acá sin cambiar el
// fixture (o al revés) rompe esas pruebas, que es lo que se quiere.

export 'package:otter_comun/modelos_vencimientos.dart';

double _d(dynamic v) => v == null ? 0 : (v as num).toDouble();
double? _dn(dynamic v) => v == null ? null : (v as num).toDouble();
int _i(dynamic v) => v == null ? 0 : (v as num).toInt();
int? _in(dynamic v) => v == null ? null : (v as num).toInt();

/// Respuesta de GET /api/salud (sin token). `servicio` es la firma que separa
/// a la API del celular de cualquier otro programa que conteste en ese puerto.
class Salud {
  Salud({
    required this.servicio,
    required this.contrato,
    required this.versionApi,
    required this.compilado,
    required this.nombreLocal,
    required this.pinConfigurado,
    required this.loginDisponible,
    required this.baseOk,
    required this.baseDetalle,
    this.motivo,
  });

  factory Salud.fromJson(Map<String, dynamic> j) {
    final base = j['base'];
    return Salud(
      servicio: j['servicio'] as String? ?? '',
      contrato: _i(j['contrato']),
      versionApi: j['version_api'] as String? ?? '',
      compilado: j['compilado'] as String? ?? '',
      // "" = la API no encontró [general] nombre_local en el config.ini real:
      // puede estar instalada en otra carpeta. No se inventa un nombre.
      nombreLocal: j['nombre_local'] as String? ?? '',
      pinConfigurado: j['pin_configurado'] as bool? ?? false,
      loginDisponible: j['login_disponible'] as bool? ?? false,
      motivo: j['motivo'] as String?,
      baseOk: base is Map ? base['ok'] as bool? ?? false : false,
      baseDetalle: base is Map ? base['detalle'] as String? ?? '' : '',
    );
  }

  final String servicio;
  final int contrato;
  final String versionApi;

  /// Commit con el que se compiló ApiCelular.exe ("desconocido" / "desarrollo").
  final String compilado;
  final String nombreLocal;
  final bool pinConfigurado;
  final bool loginDisponible;

  /// null | pin_no_definido | secreto_ilegible | base_no_disponible | base_desactualizada
  final String? motivo;
  final bool baseOk;
  final String baseDetalle;
}

class Sesion {
  Sesion({required this.token, required this.usuario, required this.expira});
  factory Sesion.fromJson(Map<String, dynamic> j) => Sesion(
      token: j['token'] as String,
      usuario: j['usuario'] as String,
      expira: DateTime.fromMillisecondsSinceEpoch(_i(j['expira']) * 1000));
  final String token;
  final String usuario;
  final DateTime expira;
}

/// Oferta vigente de un producto: es lo que hace que la Caja cobre otro
/// precio que el de lista.
class Oferta {
  Oferta({required this.id, required this.tipoDescuento, required this.valor, required this.descripcion,
      required this.fechaFin});

  factory Oferta.fromJson(Map<String, dynamic> j) => Oferta(
        id: _i(j['id']),
        tipoDescuento: j['tipo_descuento'] as String? ?? '',
        valor: _d(j['valor']),
        descripcion: j['descripcion'] as String? ?? '',
        fechaFin: j['fecha_fin'] as String? ?? '',
      );

  final int id;

  /// PORCENTAJE | MONTO_FIJO | PRECIO_FIJO (ver [TipoOferta])
  final String tipoDescuento;
  final double valor;
  final String descripcion;

  /// "YYYY-MM-DD"
  final String fechaFin;

  bool get esPrecioFijo => tipoDescuento == 'PRECIO_FIJO';

  /// "09/10": hasta qué día dura, para los carteles.
  String get hasta => diaMes(fechaFin);
}

/// "2026-10-09" -> "09/10".
String diaMes(String fecha) {
  final f = DateTime.tryParse(fecha);
  if (f == null) return fecha;
  return '${f.day.toString().padLeft(2, '0')}/${f.month.toString().padLeft(2, '0')}';
}

enum EstadoStock { ok, bajo, sobre }

class Producto {
  Producto({
    required this.codigo,
    required this.nombre,
    required this.precioVenta,
    required this.precioCompra,
    required this.stock,
    required this.stockMinimo,
    required this.stockMaximo,
    double? precioEfectivo,
    this.costoSinIva = 0,
    this.margenGanancia = 0,
    this.umbralPropio = false,
    this.oferta,
    this.marca,
    this.proveedor,
    this.categoria,
    this.subrubro,
    this.actualizadoEn = '',
  }) : precioEfectivo = precioEfectivo ?? precioVenta;

  factory Producto.fromJson(Map<String, dynamic> j) => Producto(
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String,
        precioVenta: _d(j['precio_venta']),
        precioEfectivo: _dn(j['precio_efectivo']),
        precioCompra: _d(j['precio_compra']),
        costoSinIva: _d(j['costo_sin_iva']),
        margenGanancia: _d(j['margen_ganancia']),
        stock: _i(j['stock']),
        stockMinimo: _i(j['stock_minimo']),
        stockMaximo: _i(j['stock_maximo']),
        umbralPropio: j['umbral_propio'] as bool? ?? false,
        oferta: j['oferta'] == null ? null : Oferta.fromJson(j['oferta'] as Map<String, dynamic>),
        marca: j['marca'] as String?,
        proveedor: j['proveedor'] as String?,
        categoria: j['categoria'] as String?,
        subrubro: j['subrubro'] as String?,
        actualizadoEn: j['actualizado_en'] as String? ?? '',
      );

  final String codigo;
  final String nombre;

  /// Precio de lista.
  final double precioVenta;

  /// Lo que cobra HOY la Caja (con la oferta vigente, si hay).
  final double precioEfectivo;

  /// Los tres crudos de la base: 0 = no cargado.
  final double precioCompra;
  final double costoSinIva;
  final double margenGanancia;

  /// Umbral EFECTIVO: el propio del producto o, si no tiene, el global (el
  /// mismo que usa el bot de Telegram).
  final int stock;
  final int stockMinimo; // 0 = sin mínimo
  final int stockMaximo; // 0 = sin máximo
  final bool umbralPropio;
  final Oferta? oferta;
  final String? marca;
  final String? proveedor;
  final String? categoria;
  final String? subrubro;
  final String actualizadoEn;

  bool get enOferta => oferta != null;

  /// Mismo criterio que el bot de Telegram y pos_core/alerts.py.
  EstadoStock get estado {
    if (stockMinimo > 0 && stock <= stockMinimo) return EstadoStock.bajo;
    if (stockMaximo > 0 && stock >= stockMaximo) return EstadoStock.sobre;
    return EstadoStock.ok;
  }

  /// El % de ganancia guardado (el que muestra el Panel); si no hay, el que
  /// sale del precio de costo; null si tampoco hay costo cargado.
  double? get margen {
    if (margenGanancia > 0) return margenGanancia;
    return precioCompra > 0 ? (precioVenta / precioCompra - 1) * 100 : null;
  }

  Producto _copiar({
    String? nombre,
    double? precioVenta,
    double? precioEfectivo,
    double? precioCompra,
    double? costoSinIva,
    double? margenGanancia,
    int? stock,
    int? stockMinimo,
    int? stockMaximo,
    Oferta? Function()? oferta,
    String? Function()? categoria,
    String? Function()? subrubro,
  }) =>
      Producto(
        codigo: codigo,
        nombre: nombre ?? this.nombre,
        precioVenta: precioVenta ?? this.precioVenta,
        precioEfectivo: precioEfectivo ?? this.precioEfectivo,
        precioCompra: precioCompra ?? this.precioCompra,
        costoSinIva: costoSinIva ?? this.costoSinIva,
        margenGanancia: margenGanancia ?? this.margenGanancia,
        stock: stock ?? this.stock,
        stockMinimo: stockMinimo ?? this.stockMinimo,
        stockMaximo: stockMaximo ?? this.stockMaximo,
        umbralPropio: umbralPropio,
        oferta: oferta == null ? this.oferta : oferta(),
        marca: marca,
        proveedor: proveedor,
        // null es un valor (sin rubro): por eso van como función
        categoria: categoria == null ? this.categoria : categoria(),
        subrubro: subrubro == null ? this.subrubro : subrubro(),
        actualizadoEn: actualizadoEn,
      );

  Producto conStock(int nuevo, {int? stockMinimo, int? stockMaximo}) =>
      _copiar(stock: nuevo, stockMinimo: stockMinimo, stockMaximo: stockMaximo);

  /// Con los precios que acaba de devolver GET/PUT /api/precios/{codigo}.
  Producto conPrecios(PreciosProducto p) => _copiar(
        nombre: p.nombre,
        stock: p.stock,
        precioVenta: p.precioVenta,
        precioEfectivo: p.precioEfectivo,
        precioCompra: p.crudos.precioCompra,
        costoSinIva: p.crudos.costoSinIva,
        margenGanancia: p.crudos.margenGanancia,
        oferta: () => p.oferta,
        categoria: () => p.categoria,
        subrubro: () => p.subrubro,
      );

  /// Con lo que dejó un ajuste masivo, sin volver a pedirlo a la PC (un filtro
  /// con cambios sin guardar no se puede recargar). El costo sin IVA se movió
  /// en la misma proporción que el costo, como en la PC.
  Producto conAjuste(FilaAjuste f) => _copiar(
        precioVenta: f.precioNuevo,
        // con una oferta vigente la Caja cobra otra cosa: eso lo dice la PC
        precioEfectivo: enOferta ? null : f.precioNuevo,
        precioCompra: f.costoNuevo,
        costoSinIva: f.costoAnterior > 0 ? costoSinIva * f.costoNuevo / f.costoAnterior : null,
        margenGanancia: f.margenNuevo,
      );
}

/// El nombre, el rubro y el subrubro de un producto (contrato 4): lo que se
/// corrige con el lápiz de la hoja de precios. `categoria` es como se llama el
/// rubro en la base y en la búsqueda; el Panel de la PC le dice "Rubro".
class FichaProducto {
  const FichaProducto({required this.nombre, this.categoria, this.subrubro});

  final String nombre;
  final String? categoria;
  final String? subrubro;

  Map<String, dynamic> toJson() => {'nombre': nombre, 'categoria': categoria, 'subrubro': subrubro};
}

class VentaDia {
  VentaDia(this.dia, this.total, this.tickets);
  final String dia;
  final double total;
  final int tickets;
}

class TopProducto {
  TopProducto(this.codigo, this.nombre, this.cantidad, this.importe);
  final String codigo;
  final String nombre;
  final int cantidad;
  final double importe;
}

class MetodoPago {
  MetodoPago(this.metodo, this.tickets, this.total);
  final String metodo;
  final int tickets;
  final double total;
}

class Dashboard {
  Dashboard({
    required this.totalHoy,
    required this.ticketsHoy,
    required this.ticketPromedio,
    required this.porMetodo,
    required this.ultimos7Dias,
    required this.topProductos,
    required this.alertasActivas,
    this.telegramHabilitado = true,
  });

  factory Dashboard.fromJson(Map<String, dynamic> j) {
    final hoy = j['hoy'] as Map<String, dynamic>;
    return Dashboard(
      totalHoy: _d(hoy['total']),
      ticketsHoy: _i(hoy['tickets']),
      ticketPromedio: _d(hoy['ticket_promedio']),
      porMetodo: [
        for (final m in hoy['por_metodo'] as List)
          MetodoPago(m['metodo_pago'] as String, _i(m['tickets']), _d(m['total'])),
      ],
      ultimos7Dias: [
        for (final d in j['ultimos_7_dias'] as List) VentaDia(d['dia'] as String, _d(d['total']), _i(d['tickets'])),
      ],
      topProductos: [
        for (final t in j['top_productos'] as List)
          TopProducto(t['codigo'] as String, t['nombre'] as String? ?? t['codigo'] as String,
              _i(t['cantidad']), _d(t['importe'])),
      ],
      alertasActivas: _i(j['alertas_activas']),
      telegramHabilitado: j['telegram_habilitado'] as bool? ?? true,
    );
  }

  final double totalHoy;
  final int ticketsHoy;
  final double ticketPromedio;
  final List<MetodoPago> porMetodo;
  final List<VentaDia> ultimos7Dias;
  final List<TopProducto> topProductos;
  final int alertasActivas;

  /// Con el bot apagado las alertas se calculan igual pero no se mandan.
  final bool telegramHabilitado;
}

class Movimiento {
  Movimiento({
    required this.fechaHora,
    required this.codigo,
    required this.nombre,
    required this.tipo,
    required this.cantidad,
    required this.stockResultante,
    required this.usuario,
    this.motivo,
  });

  factory Movimiento.fromJson(Map<String, dynamic> j) => Movimiento(
        fechaHora: j['fecha_hora'] as String,
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String? ?? j['codigo'] as String,
        tipo: j['tipo'] as String,
        cantidad: _i(j['cantidad']),
        stockResultante: _i(j['stock_resultante']),
        motivo: j['motivo'] as String?,
        usuario: j['usuario'] as String? ?? '',
      );

  final String fechaHora;
  final String codigo;
  final String nombre;
  final String tipo;
  final int cantidad;
  final int stockResultante;
  final String? motivo;
  final String usuario;

  bool get esEntrada => tipo.startsWith('ENTRADA');

  /// Lo que se hizo desde la app queda con usuario "dueño (celular)".
  bool get desdeElCelular => usuario.contains('(celular)');

  String get tipoLegible => const {
        'ENTRADA_MANUAL': 'Entrada manual',
        'ENTRADA_PDF': 'Factura PDF',
        'ENTRADA_EXCEL': 'Carga Excel',
        'SALIDA_MANUAL': 'Salida manual',
        'SALIDA_VENTA': 'Venta',
        'AJUSTE_BULK': 'Ajuste',
      }[tipo] ??
      tipo;
}

/// Ventas de este producto que el StockService todavía va a descontar (sus
/// líneas quedaron sin SALIDA_VENTA, típicamente porque el stock estaba en 0).
class VentasPendientes {
  const VentasPendientes({this.lineas = 0, this.unidades = 0});
  factory VentasPendientes.fromJson(Map<String, dynamic>? j) =>
      j == null ? const VentasPendientes() : VentasPendientes(lineas: _i(j['lineas']), unidades: _i(j['unidades']));
  final int lineas;
  final int unidades;
}

class ResultadoStock {
  ResultadoStock({
    required this.codigo,
    required this.nombre,
    required this.stockNuevo,
    this.stockMinimo = 0,
    this.stockMaximo = 0,
    this.ventasPendientes = const VentasPendientes(),
  });

  factory ResultadoStock.fromJson(Map<String, dynamic> j) => ResultadoStock(
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String? ?? '',
        stockNuevo: _i(j['stock_nuevo']),
        stockMinimo: _i(j['stock_minimo']),
        stockMaximo: _i(j['stock_maximo']),
        ventasPendientes: VentasPendientes.fromJson(j['ventas_pendientes'] as Map<String, dynamic>?),
      );

  final String codigo;
  final String nombre;
  final int stockNuevo;
  final int stockMinimo;
  final int stockMaximo;
  final VentasPendientes ventasPendientes;

  /// Cómo va a quedar el stock cuando el StockService descuente lo pendiente
  /// (nunca menos de 0: una línea que no entra queda pendiente, no negativa).
  int get stockDespuesDePendientes {
    final s = stockNuevo - ventasPendientes.unidades;
    return s < 0 ? 0 : s;
  }
}

/// Una fila de la vista previa o del resultado del ajuste masivo.
class CambioPrecio {
  CambioPrecio({
    required this.codigo,
    required this.ok,
    this.nombre,
    this.anterior,
    this.nuevo,
    this.error,
    this.quedaEnCero = false,
    this.enOferta = false,
  });

  factory CambioPrecio.fromJson(Map<String, dynamic> j) => CambioPrecio(
        codigo: j['codigo'] as String,
        ok: j['ok'] as bool? ?? true,
        nombre: j['nombre'] as String?,
        anterior: _dn(j['precio_anterior']),
        nuevo: _dn(j['precio_nuevo']),
        error: j['error'] as String?,
        quedaEnCero: j['queda_en_cero'] as bool? ?? false,
        enOferta: j['en_oferta'] as bool? ?? false,
      );

  final String codigo;
  final bool ok;
  final String? nombre;
  final double? anterior;
  final double? nuevo;
  final String? error;

  /// Tenía precio mayor que 0 y quedaría en $ 0 (uno que ya estaba en 0, no).
  final bool quedaEnCero;
  final bool enOferta;

  /// El servidor no lo tocó porque su precio ya no era el de la vista previa.
  bool get precioCambioMientrasTanto => !ok && (error ?? '').contains('cambió mientras tanto');
}

/// Qué se mueve en un ajuste de precios (contrato 4). Es la pregunta que hace
/// el Panel: subir "el precio" puede querer decir dos cosas distintas, y
/// adivinar cuál deja la mitad de los números mal.
enum SobreAjuste {
  /// Subió el proveedor: suben el costo y la venta, la ganancia queda igual.
  costo('costo'),

  /// El costo queda igual: cambian la venta y, con ella, la ganancia.
  ganancia('ganancia');

  const SobreAjuste(this.clave);

  /// Como lo espera la PC.
  final String clave;
}

/// Lo que Leo estaba viendo de un producto en la vista previa de un ajuste.
/// Van los dos: con "costo" la venta puede quedar igual por el redondeo
/// mientras el costo sí sube, y mirando solo la venta, repetir tras un corte
/// subía el costo dos veces.
typedef PreciosVistos = ({double precio, double costo});

/// Una fila de la vista previa o del resultado de un ajuste sobre el costo o
/// la ganancia, o de "la misma ganancia para todos" (contrato 4). Son la misma
/// cuenta (pos_core/bulk_edit.py) y contestan la misma forma.
class FilaAjuste {
  const FilaAjuste({
    required this.codigo,
    required this.ok,
    this.nombre,
    this.error,
    this.precioAnterior = 0,
    this.precioNuevo = 0,
    this.costoAnterior = 0,
    this.costoNuevo = 0,
    this.margenAnterior = 0,
    this.margenNuevo = 0,
    this.sinCambio = false,
    this.bajoCosto = false,
    this.subeDeMas = false,
    this.margenCorregido = false,
    this.nota,
    this.enOferta = false,
  });

  factory FilaAjuste.fromJson(Map<String, dynamic> j) => FilaAjuste(
        codigo: j['codigo'] as String,
        ok: j['ok'] as bool? ?? false,
        nombre: j['nombre'] as String?,
        error: j['error'] as String?,
        precioAnterior: _d(j['precio_anterior']),
        precioNuevo: _d(j['precio_nuevo']),
        costoAnterior: _d(j['costo_anterior']),
        costoNuevo: _d(j['costo_nuevo']),
        margenAnterior: _d(j['margen_anterior']),
        margenNuevo: _d(j['margen_nuevo']),
        sinCambio: j['sin_cambio'] as bool? ?? false,
        bajoCosto: j['bajo_costo'] as bool? ?? false,
        subeDeMas: j['sube_de_mas'] as bool? ?? false,
        margenCorregido: j['margen_corregido'] as bool? ?? false,
        nota: j['nota'] as String?,
        enOferta: j['en_oferta'] as bool? ?? false,
      );

  final String codigo;

  /// false = no se toca (o no se tocó), y [error] dice por qué.
  final bool ok;
  final String? nombre;
  final String? error;

  final double precioAnterior;
  final double precioNuevo;
  final double costoAnterior;
  final double costoNuevo;
  final double margenAnterior;
  final double margenNuevo;

  /// La rebaja era más chica que el redondeo: queda como estaba.
  final bool sinCambio;

  /// Se vendería a pérdida.
  final bool bajoCosto;

  /// Por el redondeo a la centena sube más del doble de lo pedido (los baratos).
  final bool subeDeMas;

  /// El % guardado no coincidía con el precio: pasa a decir el real.
  final bool margenCorregido;

  /// "sin precio de costo cargado: se ajustó el precio de venta".
  final String? nota;
  final bool enOferta;

  String get titulo => nombre ?? codigo;
  bool get cambiaCosto => ok && (costoNuevo - costoAnterior).abs() >= 0.005;
  bool get cambiaMargen => ok && (margenNuevo - margenAnterior).abs() >= 0.005;

  /// La PC no lo tocó porque su precio (o su costo) ya no era el de la vista previa.
  bool get cambioMientrasTanto => !ok && (error ?? '').contains('cambió mientras tanto');

  /// Los números de antes, sin lo que haría el ajuste.
  FilaAjuste get comoEsta => FilaAjuste(
        codigo: codigo,
        ok: ok,
        nombre: nombre,
        precioAnterior: precioAnterior,
        precioNuevo: precioAnterior,
        costoAnterior: costoAnterior,
        costoNuevo: costoAnterior,
        margenAnterior: margenAnterior,
        margenNuevo: margenAnterior,
        enOferta: enOferta,
      );

  /// ¿La PC ya tiene los números nuevos de esta fila? [hoy] sale de
  /// ClienteApi.preciosDeHoy (null = no se pudo leer).
  bool yaAplicada(FilaAjuste? hoy) =>
      hoy != null &&
      (hoy.precioNuevo - precioNuevo).abs() < 0.01 &&
      (hoy.costoNuevo - costoNuevo).abs() < 0.01 &&
      (hoy.margenNuevo - margenNuevo).abs() < 0.01;
}

/// Los 4 números de la cadena de precios TAL CUAL están en la base (0 = no
/// cargado, nunca null). Se devuelven sin tocar como "esperado" al guardar:
/// si alguno cambió mientras la hoja estaba abierta, la PC contesta 409.
class CrudosPrecio {
  const CrudosPrecio({
    required this.costoSinIva,
    required this.precioCompra,
    required this.margenGanancia,
    required this.precioVenta,
  });

  factory CrudosPrecio.fromJson(Map<String, dynamic> j) => CrudosPrecio(
        costoSinIva: _d(j['costo_sin_iva']),
        precioCompra: _d(j['precio_compra']),
        margenGanancia: _d(j['margen_ganancia']),
        precioVenta: _d(j['precio_venta']),
      );

  final double costoSinIva;
  final double precioCompra;
  final double margenGanancia;
  final double precioVenta;

  Map<String, dynamic> toJson() => {
        'costo_sin_iva': costoSinIva,
        'precio_compra': precioCompra,
        'margen_ganancia': margenGanancia,
        'precio_venta': precioVenta,
      };
}

/// Los 4 campos de la pantalla de precios (null = vacío). Es lo que devuelve
/// POST /api/precios/recalcular y lo que se manda en PUT /api/precios/{codigo}
/// (ahí null = no tocar, como el Panel).
class ValoresPrecio {
  const ValoresPrecio({this.costoSinIva, this.precioCosto, this.margen, this.precioFinal});

  factory ValoresPrecio.fromJson(Map<String, dynamic> j) => ValoresPrecio(
        costoSinIva: _dn(j['costo_sin_iva']),
        precioCosto: _dn(j['precio_costo']),
        margen: _dn(j['margen']),
        precioFinal: _dn(j['precio_final']),
      );

  /// En el orden de la cadena: Costo s/IVA → Precio costo → % Ganancia → Precio final.
  static const campos = ['costo_sin_iva', 'precio_costo', 'margen', 'precio_final'];

  final double? costoSinIva;
  final double? precioCosto;
  final double? margen;
  final double? precioFinal;

  double? valor(String campo) => switch (campo) {
        'costo_sin_iva' => costoSinIva,
        'precio_costo' => precioCosto,
        'margen' => margen,
        'precio_final' => precioFinal,
        _ => throw ArgumentError.value(campo, 'campo'),
      };

  ValoresPrecio con(String campo, double? v) => ValoresPrecio(
        costoSinIva: campo == 'costo_sin_iva' ? v : costoSinIva,
        precioCosto: campo == 'precio_costo' ? v : precioCosto,
        margen: campo == 'margen' ? v : margen,
        precioFinal: campo == 'precio_final' ? v : precioFinal,
      );

  Map<String, dynamic> toJson() => {
        'costo_sin_iva': costoSinIva,
        'precio_costo': precioCosto,
        'margen': margen,
        'precio_final': precioFinal,
      };
}

/// GET /api/precios/{codigo}: lo que muestra la hoja de precios.
class PreciosProducto {
  PreciosProducto({
    required this.codigo,
    required this.nombre,
    required this.stock,
    required this.valores,
    required this.precioVenta,
    required this.crudos,
    required this.precioEfectivo,
    required this.actualizadoEn,
    this.categoria,
    this.subrubro,
    this.oferta,
  });

  factory PreciosProducto.fromJson(Map<String, dynamic> j) => PreciosProducto(
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String,
        categoria: j['categoria'] as String?,
        subrubro: j['subrubro'] as String?,
        stock: _i(j['stock']),
        valores: ValoresPrecio.fromJson(j),
        precioVenta: _d(j['precio_venta']),
        crudos: CrudosPrecio.fromJson(j['crudos'] as Map<String, dynamic>),
        precioEfectivo: _d(j['precio_efectivo']),
        oferta: j['oferta'] == null ? null : Oferta.fromJson(j['oferta'] as Map<String, dynamic>),
        actualizadoEn: j['actualizado_en'] as String? ?? '',
      );

  final String codigo;
  final String nombre;
  final String? categoria;
  final String? subrubro;
  final int stock;

  /// Para mostrar (los ceros guardados llegan como null, convención del Panel).
  final ValoresPrecio valores;
  final double precioVenta;
  final CrudosPrecio crudos;
  final double precioEfectivo;
  final Oferta? oferta;
  final String actualizadoEn;

  /// Lo guardado hoy, para mandarlo como "esperado" al cambiarlo.
  FichaProducto get ficha => FichaProducto(nombre: nombre, categoria: categoria, subrubro: subrubro);

  /// Con el nombre y el rubro recién corregidos. Los precios quedan como
  /// estaban: cambiar la ficha no los toca, y la hoja puede tener números
  /// escritos que todavía no se guardaron.
  PreciosProducto conFicha(Producto p) => PreciosProducto(
        codigo: codigo,
        nombre: p.nombre,
        categoria: p.categoria,
        subrubro: p.subrubro,
        stock: stock,
        valores: valores,
        precioVenta: precioVenta,
        crudos: crudos,
        precioEfectivo: precioEfectivo,
        oferta: oferta,
        actualizadoEn: p.actualizadoEn,
      );
}

/// PUT /api/precios/{codigo}.
class CambioPrecios {
  CambioPrecios({required this.antes, required this.despues});
  factory CambioPrecios.fromJson(Map<String, dynamic> j) => CambioPrecios(
        antes: PreciosProducto.fromJson(j['antes'] as Map<String, dynamic>),
        despues: PreciosProducto.fromJson(j['despues'] as Map<String, dynamic>),
      );
  final PreciosProducto antes;
  final PreciosProducto despues;
}

class Alerta {
  Alerta({
    required this.codigo,
    required this.nombre,
    required this.stock,
    required this.stockMinimo,
    required this.stockMaximo,
    required this.tipo,
    this.umbralPropio = false,
    this.ultimaAlerta,
    this.proximoAviso,
  });

  factory Alerta.fromJson(Map<String, dynamic> j) => Alerta(
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String,
        stock: _i(j['stock']),
        stockMinimo: _i(j['stock_minimo']),
        stockMaximo: _i(j['stock_maximo']),
        tipo: j['tipo'] as String,
        umbralPropio: j['umbral_propio'] as bool? ?? false,
        ultimaAlerta: j['ultima_alerta_enviada'] as String?,
        proximoAviso: j['proximo_aviso_desde'] as String?,
      );

  final String codigo;
  final String nombre;
  final int stock;
  final int stockMinimo;
  final int stockMaximo;
  final String tipo; // BAJO | SOBRE
  final bool umbralPropio;

  /// Cuándo mandó el bot el último aviso de este producto (null = nunca).
  final String? ultimaAlerta;

  /// Desde cuándo puede volver a avisar (cooldown de 4 h); null = ya puede.
  final String? proximoAviso;

  bool get esBajo => tipo == 'BAJO';
}

/// Umbral global y cuántos productos tienen umbral propio.
class EstadoUmbrales {
  EstadoUmbrales({
    required this.stockMinimo,
    required this.stockMaximo,
    required this.existe,
    required this.umbralesPropios,
    required this.umbralesInactivos,
    this.borradas,
  });

  factory EstadoUmbrales.fromJson(Map<String, dynamic> j) {
    final u = j['umbral_global'] as Map<String, dynamic>;
    final p = j['umbrales_propios'] as Map<String, dynamic>? ?? const {};
    return EstadoUmbrales(
      stockMinimo: _i(u['stock_minimo']),
      stockMaximo: _i(u['stock_maximo']),
      existe: u['existe'] as bool? ?? true,
      umbralesPropios: _i(p['total']),
      umbralesInactivos: _i(p['inactivos']),
      borradas: _in(j['borradas']),
    );
  }

  final int stockMinimo;
  final int stockMaximo;
  final bool existe;
  final int umbralesPropios;
  final int umbralesInactivos;

  /// Solo en DELETE /api/config/umbral-global.
  final int? borradas;
}

/// Un producto con su propio umbral de stock (contrato 4).
class UmbralPropio {
  UmbralPropio({
    required this.codigo,
    required this.nombre,
    required this.stock,
    required this.stockMinimo,
    required this.stockMaximo,
    required this.activo,
  });

  factory UmbralPropio.fromJson(Map<String, dynamic> j) => UmbralPropio(
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String? ?? j['codigo'] as String,
        stock: _i(j['stock']),
        stockMinimo: _i(j['stock_minimo']),
        stockMaximo: _i(j['stock_maximo']),
        activo: j['activo'] as bool? ?? true,
      );

  final String codigo;
  final String nombre;
  final int stock;
  final int stockMinimo; // 0 = no avisa si baja
  final int stockMaximo; // 0 = no avisa si sobra

  /// false = la fila quedó apagada: ese producto sigue al umbral general.
  final bool activo;
}

/// GET /api/config/umbrales-propios. [total] son todos, se busque lo que se busque.
class UmbralesPropios {
  UmbralesPropios({required this.total, required this.lista});

  factory UmbralesPropios.fromJson(Map<String, dynamic> j) => UmbralesPropios(
        total: _i(j['total']),
        lista: [for (final u in j['lista'] as List) UmbralPropio.fromJson(u as Map<String, dynamic>)],
      );

  final int total;
  final List<UmbralPropio> lista;
}

/// Los tres tipos de oferta del Panel (pos_core/ofertas.TIPOS_DESCUENTO).
enum TipoOferta {
  porcentaje('PORCENTAJE'),
  montoFijo('MONTO_FIJO'),
  precioFijo('PRECIO_FIJO');

  const TipoOferta(this.clave);
  final String clave;
}

/// Una oferta de la lista de ofertas (contrato 4). La que tiene hoy un
/// producto, adentro del producto, es [Oferta].
class OfertaGuardada {
  OfertaGuardada({
    required this.id,
    required this.codigo,
    required this.nombre,
    required this.tipoDescuento,
    required this.valor,
    required this.descripcion,
    required this.fechaInicio,
    required this.fechaFin,
    required this.diasRestantes,
    required this.estado,
    required this.vigente,
    required this.precioNormal,
    required this.precioConDescuento,
    required this.precioQueCobra,
    this.repetida = false,
  });

  factory OfertaGuardada.fromJson(Map<String, dynamic> j) => OfertaGuardada(
        id: _i(j['id']),
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String? ?? j['codigo'] as String,
        tipoDescuento: j['tipo_descuento'] as String? ?? '',
        valor: _d(j['valor']),
        descripcion: j['descripcion'] as String? ?? '',
        fechaInicio: j['fecha_inicio'] as String? ?? '',
        fechaFin: j['fecha_fin'] as String? ?? '',
        diasRestantes: _i(j['dias_restantes']),
        estado: j['estado'] as String? ?? '',
        vigente: j['vigente'] as bool? ?? false,
        precioNormal: _d(j['precio_normal']),
        precioConDescuento: _d(j['precio_con_descuento']),
        precioQueCobra: _d(j['precio_que_cobra']),
        repetida: j['repetida'] as bool? ?? false,
      );

  final int id;
  final String codigo;
  final String nombre;
  final String tipoDescuento;
  final double valor;
  final String descripcion;

  /// "YYYY-MM-DD"
  final String fechaInicio;
  final String fechaFin;

  /// 0 = es el último día; negativo = ya terminó. Con la fecha de la PC.
  final int diasRestantes;

  /// ACTIVA | PROGRAMADA | VENCIDA | CANCELADA
  final String estado;

  /// Es la que la Caja aplica HOY. Una ACTIVA puede no serlo: la tapa otra más
  /// nueva, o dejaría el producto en $ 0 y entonces la Caja cobra el de lista.
  final bool vigente;
  final double precioNormal;
  final double precioConDescuento;

  /// Lo que cobra hoy la Caja por ese producto, con esta oferta o sin ella.
  final double precioQueCobra;

  /// Crear: ya había una igual (un reintento). Cancelar: ya estaba cancelada.
  final bool repetida;

  bool get activa => estado == 'ACTIVA';
}

/// POST /api/ofertas/previsualizar: cómo quedaría, sin crearla.
class VistaOferta {
  VistaOferta({
    required this.codigo,
    required this.nombre,
    required this.tipoDescuento,
    required this.valor,
    required this.dias,
    required this.fechaInicio,
    required this.fechaFin,
    required this.precioNormal,
    required this.precioConDescuento,
    required this.precioCosto,
    required this.bajoCosto,
    required this.noBaja,
    required this.precioQueCobra,
    this.ofertaActual,
  });

  factory VistaOferta.fromJson(Map<String, dynamic> j) => VistaOferta(
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String? ?? j['codigo'] as String,
        tipoDescuento: j['tipo_descuento'] as String? ?? '',
        valor: _d(j['valor']),
        dias: _i(j['dias']),
        fechaInicio: j['fecha_inicio'] as String? ?? '',
        fechaFin: j['fecha_fin'] as String? ?? '',
        precioNormal: _d(j['precio_normal']),
        precioConDescuento: _d(j['precio_con_descuento']),
        precioCosto: _d(j['precio_costo']),
        bajoCosto: j['bajo_costo'] as bool? ?? false,
        noBaja: j['no_baja'] as bool? ?? false,
        precioQueCobra: _d(j['precio_que_cobra']),
        ofertaActual: j['oferta_actual'] == null ? null : Oferta.fromJson(j['oferta_actual'] as Map<String, dynamic>),
      );

  final String codigo;
  final String nombre;
  final String tipoDescuento;
  final double valor;
  final int dias;
  final String fechaInicio;
  final String fechaFin;

  /// El precio de lista. Al crear se manda de vuelta: si cambió mientras
  /// tanto, la PC contesta 409 y no crea nada.
  final double precioNormal;
  final double precioConDescuento;

  /// 0 = no cargado.
  final double precioCosto;
  final bool bajoCosto;

  /// No baja el precio (un "precio fijo" igual o más caro que el de siempre).
  final bool noBaja;
  final double precioQueCobra;

  /// La que tiene hoy: manda la nueva, y al terminar vuelve esta si sigue en fecha.
  final Oferta? ofertaActual;
}

/// Una línea que se quitó del carrito en la Caja antes de cobrar (contrato 4).
class LineaEliminada {
  LineaEliminada({
    required this.fechaHora,
    required this.codigo,
    required this.nombre,
    required this.cantidad,
    required this.precioUnitario,
    required this.subtotal,
    required this.usuario,
    required this.origen,
  });

  factory LineaEliminada.fromJson(Map<String, dynamic> j) => LineaEliminada(
        fechaHora: j['fecha_hora'] as String? ?? '',
        codigo: j['codigo'] as String? ?? '',
        nombre: j['nombre'] as String? ?? j['codigo'] as String? ?? '',
        cantidad: _i(j['cantidad']),
        precioUnitario: _d(j['precio_unitario']),
        subtotal: _d(j['subtotal']),
        usuario: j['usuario'] as String? ?? '',
        origen: j['origen'] as String? ?? '',
      );

  final String fechaHora;
  final String codigo;
  final String nombre;
  final int cantidad;
  final double precioUnitario;
  final double subtotal;
  final String usuario;

  /// MAESTRO, o el pendrive de emergencia de donde vino.
  final String origen;
}

/// GET /api/lineas-eliminadas: cuántas hay en total, las de hoy y las últimas.
class LineasEliminadas {
  LineasEliminadas({required this.total, required this.lineasHoy, required this.importeHoy, required this.lista});

  factory LineasEliminadas.fromJson(Map<String, dynamic> j) {
    final hoy = j['hoy'] as Map<String, dynamic>? ?? const {};
    return LineasEliminadas(
      total: _i(j['total']),
      lineasHoy: _i(hoy['lineas']),
      importeHoy: _d(hoy['importe']),
      lista: [for (final l in j['lista'] as List) LineaEliminada.fromJson(l as Map<String, dynamic>)],
    );
  }

  final int total;
  final int lineasHoy;
  final double importeHoy;
  final List<LineaEliminada> lista;
}

class ConfigAlertas {
  ConfigAlertas({
    required this.telegramHabilitado,
    required this.chatId,
    required this.tokenConfigurado,
    required this.tokenMascara,
    required this.umbrales,
  });

  factory ConfigAlertas.fromJson(Map<String, dynamic> j) {
    final t = j['telegram'] as Map<String, dynamic>;
    return ConfigAlertas(
      telegramHabilitado: t['habilitado'] as bool? ?? false,
      chatId: t['chat_id_default'] as String? ?? '',
      tokenConfigurado: t['token_configurado'] as bool? ?? false,
      // Viene tapado entero ("••••••••"): el token real no sale nunca de la PC.
      tokenMascara: t['token_mascara'] as String? ?? '',
      umbrales: EstadoUmbrales.fromJson(j),
    );
  }

  final bool telegramHabilitado;
  final String chatId;
  final bool tokenConfigurado;
  final String tokenMascara;
  final EstadoUmbrales umbrales;

  int get stockMinimo => umbrales.stockMinimo;
  int get stockMaximo => umbrales.stockMaximo;
  bool get umbralGlobalExiste => umbrales.existe;
  int get umbralesPropios => umbrales.umbralesPropios;
  int get umbralesInactivos => umbrales.umbralesInactivos;

  ConfigAlertas conUmbrales(EstadoUmbrales u) => ConfigAlertas(
      telegramHabilitado: telegramHabilitado,
      chatId: chatId,
      tokenConfigurado: tokenConfigurado,
      tokenMascara: tokenMascara,
      umbrales: u);
}

/// POST /api/config/telegram/probar.
class ResultadoPrueba {
  ResultadoPrueba({required this.ok, required this.enviado, required this.detalle});
  factory ResultadoPrueba.fromJson(Map<String, dynamic> j) => ResultadoPrueba(
      ok: j['ok'] as bool? ?? false, enviado: j['enviado'] as bool? ?? false, detalle: j['detalle'] as String? ?? '');
  final bool ok;
  final bool enviado;
  final String detalle;
}

class Candidato {
  Candidato({required this.codigo, required this.nombre, required this.score});
  factory Candidato.fromJson(Map<String, dynamic> j) =>
      Candidato(codigo: j['codigo'] as String, nombre: j['nombre'] as String? ?? '', score: _d(j['score']));
  final String codigo;
  final String nombre;

  /// 0 a 1.
  final double score;
}

/// Productos del sistema parecidos al renglón de la factura (sin código, o
/// con un código que no existe). NUNCA se aplica solo: elegir uno es la
/// confirmación humana (emparejar mal le suma el stock a otro producto).
class Emparejamiento {
  Emparejamiento({required this.motivo, required this.confianza, required this.candidatos, this.sugerido});
  factory Emparejamiento.fromJson(Map<String, dynamic> j) => Emparejamiento(
        motivo: j['motivo'] as String? ?? '',
        confianza: j['confianza'] as String? ?? 'NINGUNA',
        candidatos: [for (final c in j['candidatos'] as List? ?? const []) Candidato.fromJson(c as Map<String, dynamic>)],
        sugerido: j['sugerido'] == null ? null : Candidato.fromJson(j['sugerido'] as Map<String, dynamic>),
      );

  /// sin_codigo | codigo_desconocido | demasiados
  final String motivo;

  /// SEGURA | POSIBLE | NINGUNA
  final String confianza;
  final List<Candidato> candidatos;
  final Candidato? sugerido;

  /// Quedó afuera del tope de la búsqueda por nombre: se carga a mano.
  bool get demasiados => motivo == 'demasiados';

  /// El sugerido primero y después el resto, sin repetir.
  List<Candidato> get candidatosOrdenados => [
        ?sugerido,
        for (final c in candidatos)
          if (c.codigo != sugerido?.codigo) c,
      ];
}

/// Ítem de factura analizada; mutable porque el dueño lo corrige en pantalla.
class ItemFactura {
  ItemFactura({
    required this.codigo,
    required this.nombre,
    required this.cantidad,
    required this.precioCompra,
    required this.existe,
    this.indice = 0,
    this.nombreSistema,
    this.stockActual,
    this.precioCompraActual,
    this.posibleDuplicado = false,
    this.precioSospechoso = false,
    this.emparejamiento,
    bool? actualizarCosto,
  })  : seleccionado = existe && !posibleDuplicado && cantidadEsValida(cantidad),
        actualizarCosto = actualizarCosto ?? !precioSospechoso;

  /// Lo que acepta la PC por renglón (ItemFacturaIn en services/api_celular.py):
  /// un renglón fuera de rango hace rechazar (422) la factura ENTERA.
  static const cantidadMaxima = 100000;
  static bool cantidadEsValida(int cantidad) => cantidad >= 1 && cantidad <= cantidadMaxima;

  /// Misma regla que panel_celular.es_precio_sospechoso: cubre el "3.500"
  /// que el lector de PDF a veces entiende como 3,5.
  static bool esPrecioSospechoso(double? nuevo, double? actual) {
    if (nuevo == null) return false;
    if (actual != null && actual > 0) {
      final cociente = nuevo / actual;
      return !(cociente >= 0.2 && cociente <= 5);
    }
    return nuevo < 10;
  }

  factory ItemFactura.fromJson(Map<String, dynamic> j) => ItemFactura(
        indice: _i(j['indice']),
        codigo: j['codigo'] as String? ?? '',
        nombre: j['nombre'] as String? ?? '',
        cantidad: _i(j['cantidad']),
        precioCompra: _dn(j['precio_compra']),
        existe: j['existe'] as bool? ?? false,
        nombreSistema: j['nombre_sistema'] as String?,
        stockActual: _in(j['stock_actual']),
        precioCompraActual: _dn(j['precio_compra_actual']),
        posibleDuplicado: j['posible_duplicado'] as bool? ?? false,
        precioSospechoso: j['precio_sospechoso'] as bool? ?? false,
        emparejamiento: j['emparejamiento'] == null
            ? null
            : Emparejamiento.fromJson(j['emparejamiento'] as Map<String, dynamic>),
      );

  final int indice;
  String codigo;
  final String nombre;
  int cantidad;
  double? precioCompra;
  bool existe;
  String? nombreSistema;
  int? stockActual;
  double? precioCompraActual;
  final bool posibleDuplicado;
  bool precioSospechoso;
  final Emparejamiento? emparejamiento;

  /// Si se pisa el costo guardado con el precio de la factura (igual que el
  /// Panel). Arranca destildado si el precio leído es sospechoso.
  bool actualizarCosto;

  /// Leo eligió el producto de la lista de parecidos por nombre.
  bool emparejadoPorNombre = false;
  bool seleccionado;

  bool get cantidadValida => cantidadEsValida(cantidad);

  /// Leo confirmó a qué producto corresponde el renglón (escribiendo el
  /// código o eligiéndolo por nombre): recién ahí se puede tildar.
  void confirmarProducto(Producto p, {required bool porNombre}) {
    codigo = p.codigo;
    existe = true;
    nombreSistema = p.nombre;
    stockActual = p.stock;
    precioCompraActual = p.precioCompra;
    precioSospechoso = esPrecioSospechoso(precioCompra, p.precioCompra);
    actualizarCosto = !precioSospechoso;
    emparejadoPorNombre = porNombre;
    seleccionado = cantidadValida;
  }

  Map<String, dynamic> toJson() => {
        'codigo': codigo,
        'cantidad': cantidad,
        'precio_compra': actualizarCosto && precioCompra != null ? precioCompra : null,
      };
}

class FacturaAnalizada {
  FacturaAnalizada({required this.nombre, required this.escaneada, required this.items, required this.noReconocidas});
  factory FacturaAnalizada.fromJson(Map<String, dynamic> j) => FacturaAnalizada(
        nombre: j['factura_nombre'] as String,
        escaneada: j['es_pdf_escaneado'] as bool? ?? false,
        items: [for (final i in j['items'] as List) ItemFactura.fromJson(i as Map<String, dynamic>)],
        noReconocidas: [for (final l in j['lineas_no_reconocidas'] as List) l as String],
      );
  final String nombre;
  final bool escaneada;
  final List<ItemFactura> items;
  final List<String> noReconocidas;
}

class ResultadoFactura {
  ResultadoFactura({required this.codigo, required this.ok, this.stockNuevo, this.error});
  factory ResultadoFactura.fromJson(Map<String, dynamic> j) => ResultadoFactura(
        codigo: j['codigo'] as String,
        ok: j['ok'] as bool,
        stockNuevo: _in(j['stock_nuevo']),
        error: j['error'] as String?,
      );
  final String codigo;
  final bool ok;
  final int? stockNuevo;
  final String? error;
}

// --------------------------------------------------------------------- //
// Contrato 3: alta de productos y filtros guardados
// --------------------------------------------------------------------- //

/// El código que la Caja usa para los artículos sin código de barras
/// (pos_core/sales.CODIGO_SIN_BARRA): nunca descuenta stock, así que no
/// puede ser el de un producto.
const codigoSinBarra = '1';

/// Lo que se manda en POST /api/productos: los mismos campos que el alta del
/// Panel de la PC. Los costos y la ganancia son opcionales y son del contrato
/// 4: solo viajan si se cargaron, así una PC anterior recibe el pedido de siempre.
class ProductoNuevo {
  const ProductoNuevo({
    required this.codigo,
    required this.nombre,
    required this.precioVenta,
    this.stockInicial = 0,
    this.marca,
    this.proveedor,
    this.categoria,
    this.costoSinIva,
    this.precioCosto,
    this.margen,
  });

  final String codigo;
  final String nombre;
  final double precioVenta;
  final int stockInicial;
  final String? marca;
  final String? proveedor;
  final String? categoria;
  final double? costoSinIva;
  final double? precioCosto;
  final double? margen;

  static String? _texto(String? t) {
    final v = t?.trim();
    return v == null || v.isEmpty ? null : v;
  }

  Map<String, dynamic> toJson() => {
        'codigo': codigo.trim(),
        'nombre': nombre.trim(),
        'precio_venta': precioVenta,
        'stock_inicial': stockInicial,
        // vacío = sin marca (null), igual que el Panel
        'marca': _texto(marca),
        'proveedor': _texto(proveedor),
        'categoria': _texto(categoria),
        'costo_sin_iva': ?costoSinIva,
        'precio_costo': ?precioCosto,
        'margen': ?margen,
      };

  /// Los costos quedaron guardados (o no se mandó ninguno). Una PC de contrato
  /// 3 los ignora sin decir nada: el producto nace igual, pero sin costo.
  bool costosGuardados(Producto p) => ((precioCosto ?? 0) <= 0 && (costoSinIva ?? 0) <= 0) || p.precioCompra > 0;

  /// ¿El producto que la PC dice que ya existe es este mismo? Pasa cuando el
  /// alta llegó pero la respuesta se cortó (datos móviles) y Leo la mandó de
  /// nuevo: no es un error, es el que acaba de dar de alta.
  bool esElMismo(Producto p) =>
      p.codigo == codigo.trim() &&
      p.nombre == nombre.trim() &&
      p.precioVenta == precioVenta &&
      p.marca == _texto(marca) &&
      p.proveedor == _texto(proveedor) &&
      p.categoria == _texto(categoria) &&
      (p.precioCompra - (precioCosto ?? p.precioCompra)).abs() < 0.01;
}

/// Un filtro guardado: una lista de productos con nombre ("Gaseosas", "Promo
/// verano") para ajustarles el precio juntos. Son los mismos del Panel de la
/// PC (tabla Filtros_Guardados): lo que se guarda acá se ve allá y al revés.
class FiltroResumen {
  FiltroResumen({
    required this.nombre,
    required this.tipo,
    required this.cantidad,
    required this.creadoEn,
    required this.huella,
  });

  factory FiltroResumen.fromJson(Map<String, dynamic> j) => FiltroResumen(
        nombre: j['nombre'] as String,
        tipo: j['tipo'] as String? ?? 'manual',
        cantidad: _i(j['cantidad']),
        creadoEn: j['creado_en'] as String? ?? '',
        huella: j['huella'] as String? ?? '',
      );

  final String nombre;

  /// manual (elegidos uno por uno) | condiciones (el formato viejo del Panel:
  /// "marca = X", etc.; trae los productos que cumplen eso HOY).
  final String tipo;

  /// Productos activos que trae hoy.
  final int cantidad;
  final String creadoEn;

  /// Versión de lo guardado. Se devuelve al cambiarlo o borrarlo: si alguien
  /// lo guardó mientras tanto (en el Panel o en otro celular), la PC contesta
  /// 409 `filtro_cambio` y no pisa nada.
  final String huella;

  bool get deCondiciones => tipo == 'condiciones';
}

/// GET /api/filtros/{nombre}: el filtro con sus productos, en el orden en que
/// se eligieron.
class FiltroDetalle extends FiltroResumen {
  FiltroDetalle({
    required super.nombre,
    required super.tipo,
    required super.cantidad,
    required super.creadoEn,
    required super.huella,
    required this.productos,
    this.faltantes = const [],
    this.recortado = false,
  });

  factory FiltroDetalle.fromJson(Map<String, dynamic> j) {
    final r = FiltroResumen.fromJson(j);
    return FiltroDetalle(
      nombre: r.nombre,
      tipo: r.tipo,
      cantidad: r.cantidad,
      creadoEn: r.creadoEn,
      huella: r.huella,
      productos: [for (final p in j['productos'] as List) Producto.fromJson(p as Map<String, dynamic>)],
      faltantes: [for (final c in j['faltantes'] as List? ?? const []) c as String],
      recortado: j['recortado'] as bool? ?? false,
    );
  }

  final List<Producto> productos;

  /// Códigos guardados que ya no existen o están dados de baja: se avisan
  /// (no se pierden en silencio) y al guardar desde el celular salen del filtro.
  final List<String> faltantes;

  /// El filtro tiene más productos de los que se pueden traer (lo armaron en
  /// el Panel): se ven los primeros y no se puede guardar desde el celular.
  final bool recortado;
}

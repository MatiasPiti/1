// Lo que contesta la PC cuando Leo pregunta por voz (contrato 5). La forma exacta
// está en test/fixtures/contrato_api_celular_v5.json, que lo escribe el backend, y
// contrato_5_test.dart la parsea entera con estos fromJson.
//
// La respuesta ya viene armada: los números salen de la base y acá no se calcula
// nada. Lo que la app no conozca (una PC más nueva) se ignora: nunca se queda sin
// contestar por un botón o un color de más.

int _i(dynamic v) => v == null ? 0 : (v as num).toInt();

/// Con qué fuerza se ve un renglón: lo que preguntó Leo, algo para mirar, o el resto.
enum TonoVoz { normal, fuerte, alerta }

class RenglonVoz {
  const RenglonVoz(this.etiqueta, this.valor, {this.detalle, this.tono = TonoVoz.normal});

  factory RenglonVoz.fromJson(Map<String, dynamic> j) => RenglonVoz(
        j['etiqueta'] as String,
        j['valor'] as String,
        detalle: j['detalle'] as String?,
        tono: TonoVoz.values.asNameMap()[j['tono']] ?? TonoVoz.normal,
      );

  final String etiqueta;
  final String valor;
  final String? detalle;
  final TonoVoz tono;
}

/// Lo que se ve mientras se escucha la respuesta: los números exactos.
class TarjetaVoz {
  const TarjetaVoz(this.titulo, this.renglones, {this.subtitulo, this.nota});

  factory TarjetaVoz.fromJson(Map<String, dynamic> j) => TarjetaVoz(
        j['titulo'] as String,
        [for (final r in j['renglones'] as List) RenglonVoz.fromJson(r as Map<String, dynamic>)],
        subtitulo: j['subtitulo'] as String?,
        nota: j['nota'] as String?,
      );

  final String titulo;
  final List<RenglonVoz> renglones;
  final String? subtitulo;
  final String? nota;
}

/// Una de las que pueden ser: se contesta hablando o tocándola.
class OpcionVoz {
  const OpcionVoz(this.texto, {this.detalle, this.valor, this.codigo, this.filtro});

  factory OpcionVoz.fromJson(Map<String, dynamic> j) => OpcionVoz(
        j['texto'] as String,
        detalle: j['detalle'] as String?,
        valor: j['valor'] as String?,
        codigo: j['codigo'] as String?,
        filtro: j['filtro'] as String?,
      );

  final String texto;
  final String? detalle;
  final String? valor;

  /// Es un producto o es un filtro guardado: viene uno solo de los dos.
  final String? codigo;
  final String? filtro;

  /// El nombre completo: "118 g" solo no dice de qué.
  String get nombre => detalle ?? texto;
}

/// La PC lo eligió por cómo lo llama Leo ("la grande" = 475 g). [nuevo]: lo acaba
/// de aprender, porque Leo contestó cuál era.
class ApodoUsado {
  const ApodoUsado({required this.id, required this.dicho, required this.nuevo});

  factory ApodoUsado.fromJson(Map<String, dynamic> j) =>
      ApodoUsado(id: _i(j['id']), dicho: j['dicho'] as String, nuevo: j['nuevo'] as bool);

  final int id;
  final String dicho;
  final bool nuevo;
}

/// La pantalla de la app donde está eso mismo.
class AbrirVoz {
  const AbrirVoz(this.pantalla, {this.codigo, this.nombre});

  factory AbrirVoz.fromJson(Map<String, dynamic> j) =>
      AbrirVoz(j['pantalla'] as String, codigo: j['codigo'] as String?, nombre: j['nombre'] as String?);

  /// producto (con [codigo]) | filtro (con [nombre]) | filtros | ventas |
  /// mas_vendidos | metodos_de_pago | alertas | vencimientos | ofertas |
  /// quitados | depositos
  final String pantalla;
  final String? codigo;
  final String? nombre;
}

class RespuestaVoz {
  const RespuestaVoz({
    required this.estado,
    required this.decir,
    required this.leer,
    required this.escuchar,
    required this.mostrar,
    required this.opciones,
    required this.contexto,
    required this.apodo,
    required this.abrir,
    required this.aviso,
    required this.audio,
  });

  factory RespuestaVoz.fromJson(Map<String, dynamic> j) {
    T? si<T>(String clave, T Function(Map<String, dynamic>) armar) =>
        j[clave] == null ? null : armar(j[clave] as Map<String, dynamic>);
    return RespuestaVoz(
      estado: j['estado'] as String,
      decir: j['decir'] as String,
      leer: j['leer'] as String,
      escuchar: j['escuchar'] as bool,
      mostrar: si('mostrar', TarjetaVoz.fromJson),
      opciones: [for (final o in j['opciones'] as List) OpcionVoz.fromJson(o as Map<String, dynamic>)],
      contexto: j['contexto'] as Map<String, dynamic>,
      apodo: si('apodo', ApodoUsado.fromJson),
      abrir: si('abrir', AbrirVoz.fromJson),
      aviso: si('aviso', (a) => a['texto'] as String),
      audio: j['audio'] as String?,
    );
  }

  /// respondida | pregunta | no_entendi | no_se
  final String estado;

  /// La frase para la voz, con los números en palabras, y la misma para leerla,
  /// en cifras.
  final String decir;
  final String leer;

  /// La PC preguntó algo (o no entendió): lo que sigue es escuchar a Leo.
  final bool escuchar;
  final TarjetaVoz? mostrar;
  final List<OpcionVoz> opciones;

  /// El hilo de la charla ("¿y el costo?"). Lo arma y lo lee la PC: la app lo
  /// devuelve tal cual en la próxima pregunta, sin mirarlo.
  final Map<String, dynamic> contexto;
  final ApodoUsado? apodo;
  final AbrirVoz? abrir;

  /// Por qué contestó sin la IA (sin clave, sin saldo, no contesta).
  final String? aviso;

  /// Con qué número pedir esta frase leída por Elena o Tomás; null si la PC no
  /// tiene esa voz cargada.
  final String? audio;

  /// Contestó sobre un producto: puede no ser el que Leo quería.
  bool get deUnProducto => estado == 'respondida' && abrir?.pantalla == 'producto';

  /// Con otra tarjeta y sin la frase: los números que decía ya no son esos.
  RespuestaVoz conTarjeta(TarjetaVoz tarjeta) => RespuestaVoz(
        estado: estado,
        decir: '',
        leer: '',
        escuchar: false,
        mostrar: tarjeta,
        opciones: const [],
        contexto: contexto,
        apodo: null,
        abrir: abrir,
        aviso: null,
        audio: null,
      );
}

/// Las voces argentinas de Microsoft que tiene cargadas la PC.
class VozDeLaPc {
  const VozDeLaPc(this.id, this.nombre);
  factory VozDeLaPc.fromJson(Map<String, dynamic> j) => VozDeLaPc(j['id'] as String, j['nombre'] as String);
  final String id;
  final String nombre;
}

class EstadoVoz {
  const EstadoVoz({
    required this.iaCargada,
    required this.consultasHoy,
    required this.topeDiario,
    required this.consultasMes,
    required this.voces,
    required this.apodos,
  });

  factory EstadoVoz.fromJson(Map<String, dynamic> j) {
    final ia = j['ia'] as Map<String, dynamic>;
    return EstadoVoz(
      iaCargada: ia['cargada'] as bool,
      consultasHoy: _i(ia['consultas_hoy']),
      topeDiario: _i(ia['tope_diario']),
      consultasMes: _i(ia['consultas_mes']),
      voces: [for (final v in j['voces'] as List) VozDeLaPc.fromJson(v as Map<String, dynamic>)],
      apodos: _i(j['apodos']),
    );
  }

  /// Sin la IA la PC entiende igual lo más común, si se dice claro.
  final bool iaCargada;
  final int consultasHoy;

  /// Más de esto por día y contesta sin la IA: que un error no se lleve la plata.
  final int topeDiario;
  final int consultasMes;
  final List<VozDeLaPc> voces;
  final int apodos;
}

/// "La grande" = NATURA MAYO 475G.: cómo le dice Leo a un producto.
class ApodoGuardado {
  const ApodoGuardado({required this.id, required this.dicho, required this.codigo, required this.nombre,
      required this.creadoEn});

  factory ApodoGuardado.fromJson(Map<String, dynamic> j) => ApodoGuardado(
        id: _i(j['id']),
        dicho: j['dicho'] as String,
        codigo: j['codigo'] as String,
        nombre: j['nombre'] as String,
        creadoEn: j['creado_en'] as String,
      );

  final int id;
  final String dicho;
  final String codigo;
  final String nombre;
  final String creadoEn;
}

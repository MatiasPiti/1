import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api/cliente.dart';
import 'api/modelos.dart';

/// Almacenamiento de la sesión (token, servidor). En el celular es el
/// llavero cifrado de Android; en las pruebas, un mapa en memoria.
abstract class Almacen {
  Future<String?> leer(String clave);
  Future<void> escribir(String clave, String valor);
  Future<void> borrar(String clave);
}

class AlmacenSeguro implements Almacen {
  final _s = const FlutterSecureStorage();
  @override
  Future<String?> leer(String clave) => _s.read(key: clave);
  @override
  Future<void> escribir(String clave, String valor) => _s.write(key: clave, value: valor);
  @override
  Future<void> borrar(String clave) => _s.delete(key: clave);
}

class AlmacenMemoria implements Almacen {
  final datos = <String, String>{};
  @override
  Future<String?> leer(String clave) async => datos[clave];
  @override
  Future<void> escribir(String clave, String valor) async => datos[clave] = valor;
  @override
  Future<void> borrar(String clave) async => datos.remove(clave);
}

enum EstadoSesion { cargando, sinSesion, activa }

/// La sesión con la PC del local. Sin huella ni bloqueo por inactividad (a
/// diferencia de la app de Leo): el empleado no ve ventas ni costos, y si
/// pierde el celular Leo le quita el acceso desde la PC al instante.
class SesionEstado extends ChangeNotifier {
  SesionEstado({required this.almacen, this.crearCliente = _clientePorDefecto, this.reloj = DateTime.now});

  static ClienteDeposito _clientePorDefecto(String servidor) => ClienteDeposito(servidor: servidor);

  final Almacen almacen;
  final ClienteDeposito Function(String servidor) crearCliente;
  final DateTime Function() reloj;

  static const _kServidor = 'servidor';
  static const _kToken = 'token';
  static const _kExpira = 'token_expira';
  static const _kLocal = 'nombre_local';

  EstadoSesion estado = EstadoSesion.cargando;
  String? servidor;
  String nombreLocal = '';
  ClienteDeposito? _api;

  ClienteDeposito get api => _api!;

  Future<void> cargar() async {
    servidor = await almacen.leer(_kServidor);
    nombreLocal = await almacen.leer(_kLocal) ?? '';
    final token = await almacen.leer(_kToken);
    final expira = int.tryParse(await almacen.leer(_kExpira) ?? '');
    final vigente = expira != null && DateTime.fromMillisecondsSinceEpoch(expira * 1000).isAfter(reloj());
    if (servidor != null && token != null && vigente) {
      _armarCliente(token);
      estado = EstadoSesion.activa;
    } else {
      estado = EstadoSesion.sinSesion;
    }
    notifyListeners();
  }

  void _armarCliente(String? token) {
    _api = crearCliente(servidor!)
      ..token = token
      ..alVencerSesion = expirar;
  }

  /// Servidor + PIN. Antes del PIN pregunta si la PC tiene lo del depósito y
  /// si ya tiene PIN definido, para decir QUÉ falta en vez de "PIN incorrecto".
  Future<void> ingresar(String direccion, String pin) async {
    final cliente = crearCliente(direccion);
    await cliente.salud();
    final estadoPc = await cliente.estado();
    if (!estadoPc.disponible) throw ApiError(estadoPc.detalle, codigo: estadoPc.motivo);
    final sesion = await cliente.login(pin);
    servidor = cliente.servidor;
    nombreLocal = sesion.nombreLocal;
    await almacen.escribir(_kServidor, servidor!);
    await almacen.escribir(_kLocal, nombreLocal);
    await almacen.escribir(_kToken, sesion.token);
    await almacen.escribir(_kExpira, '${sesion.expira.millisecondsSinceEpoch ~/ 1000}');
    _armarCliente(sesion.token);
    estado = EstadoSesion.activa;
    notifyListeners();
  }

  /// La PC rechazó el token (vencido, le quitaron el acceso o le cambiaron el PIN).
  void expirar() {
    if (estado == EstadoSesion.sinSesion) return;
    almacen.borrar(_kToken);
    estado = EstadoSesion.sinSesion;
    notifyListeners();
  }

  Future<void> cerrarSesion() async {
    await almacen.borrar(_kToken);
    await almacen.borrar(_kExpira);
    estado = EstadoSesion.sinSesion;
    notifyListeners();
  }
}

/// Preferencias: tema claro u oscuro (como la app de Leo, oscuro de entrada)
/// y el último depósito en el que se entró.
class AjustesEstado extends ChangeNotifier {
  AjustesEstado(this._prefs) : modoTema = _prefs.getString(_kTema) == 'claro' ? ThemeMode.light : ThemeMode.dark;

  final SharedPreferences _prefs;
  static const _kTema = 'tema';
  static const _kUltimo = 'ultimo_deposito';
  ThemeMode modoTema;

  int? get ultimoDeposito => _prefs.getInt(_kUltimo);

  Future<void> recordarDeposito(int id) => _prefs.setInt(_kUltimo, id);

  Future<void> cambiarTema(ThemeMode modo) async {
    modoTema = modo;
    notifyListeners();
    await _prefs.setString(_kTema, modo == ThemeMode.light ? 'claro' : 'oscuro');
  }
}

/// Un aviso para mostrar arriba de todo: uno o varios cambios de precio.
class Aviso {
  Aviso.uno(CambioPrecio this.cambio)
    : total = 1,
      subieron = cambio.subio ? 1 : 0,
      bajaron = cambio.subio ? 0 : 1,
      mientrasNoEstabas = false;

  Aviso.resumen({required this.total, required this.subieron, required this.bajaron, required this.mientrasNoEstabas})
    : cambio = null;

  /// null en el aviso que junta muchos.
  final CambioPrecio? cambio;
  final int total;
  final int subieron;
  final int bajaron;

  /// Los cambios pasaron con la app cerrada o en segundo plano.
  final bool mientrasNoEstabas;
}

/// Los avisos de cambio de precio.
///
/// SOLO mientras la app está abierta y en pantalla (lo pidió Matías): sin
/// notificaciones de Android ni servicio en segundo plano. Cada [intervalo]
/// le pregunta a la PC qué cambió desde el último que se mostró. Lo que
/// cambió con la app cerrada se muestra al volver, como un solo resumen si
/// son muchos (una reimportación de la lista cambia cientos de una vez).
class AvisosPrecio extends ChangeNotifier {
  AvisosPrecio({required this.prefs, required this.cliente, this.intervalo = const Duration(seconds: 20)});

  final SharedPreferences prefs;

  /// El cliente de la sesión activa, o null sin sesión.
  final ClienteDeposito? Function() cliente;
  final Duration intervalo;

  /// Hasta cuántos cambios juntos se avisan de a uno; más que esto, un resumen.
  static const maximoDeAUno = 3;

  final cola = <Aviso>[];
  Timer? _timer;
  bool _revisando = false;
  bool _volviendo = false;

  bool get activo => _timer != null;
  Aviso? get actual => cola.isEmpty ? null : cola.first;

  String _clave(ClienteDeposito c) => 'avisos_cursor_${c.servidor}';

  /// La app pasó a primer plano (o se entró con el PIN): arranca a preguntar.
  void iniciar() {
    if (_timer != null) return;
    _volviendo = prefs.getInt(_claveDe()) != null;
    _timer = Timer.periodic(intervalo, (_) => revisar());
    revisar();
  }

  String _claveDe() {
    final c = cliente();
    return c == null ? 'avisos_cursor_' : _clave(c);
  }

  /// La app se fue a segundo plano o se cerró la sesión: deja de preguntar.
  void detener() {
    _timer?.cancel();
    _timer = null;
  }

  /// Una vuelta: pregunta y encola lo nuevo. Un error (sin señal, PC
  /// ocupada) no hace nada: se vuelve a probar en la vuelta siguiente.
  Future<void> revisar() async {
    final c = cliente();
    if (c == null || _revisando) return;
    _revisando = true;
    try {
      final clave = _clave(c);
      final cursor = prefs.getInt(clave);
      final lote = await c.cambiosPrecio(desde: cursor);
      if (cursor == null || lote.reiniciado) {
        // Primera vez en este celular (o la PC restauró una copia): desde acá.
        await prefs.setInt(clave, lote.ultimoId);
        return;
      }
      if (lote.total > 0) {
        if (lote.total <= maximoDeAUno && !lote.hayMas) {
          cola.addAll(lote.cambios.map(Aviso.uno));
        } else {
          cola.add(
            Aviso.resumen(
              total: lote.total,
              subieron: lote.subieron,
              bajaron: lote.bajaron,
              mientrasNoEstabas: _volviendo,
            ),
          );
        }
        notifyListeners();
      }
      await prefs.setInt(clave, lote.ultimoId);
    } on ApiError {
      // sin señal / PC ocupada / sesión vencida (de eso se ocupa la sesión)
    } finally {
      _volviendo = false;
      _revisando = false;
    }
  }

  /// El aviso de arriba ya se vio (se tocó, se deslizó o pasó su tiempo).
  void descartar() {
    if (cola.isEmpty) return;
    cola.removeAt(0);
    notifyListeners();
  }

  void descartarTodos() {
    if (cola.isEmpty) return;
    cola.clear();
    notifyListeners();
  }

  @override
  void dispose() {
    detener();
    super.dispose();
  }
}

/// Un aviso de vencimientos: lo que entró en la ventana de aviso (o venció)
/// y todavía no se había avisado en este celular.
class AvisoVencimiento {
  AvisoVencimiento({required this.nuevos, required this.diasAviso});

  /// Los que se avisan ahora, primero los vencidos y los más cercanos.
  final List<Vencimiento> nuevos;
  final int diasAviso;

  int get vencidos => nuevos.where((v) => v.vencido).length;
  int get porVencer => nuevos.length - vencidos;

  /// Si es uno solo, el aviso lo nombra; si son varios, los cuenta.
  Vencimiento? get uno => nuevos.length == 1 ? nuevos.first : null;
}

/// Los avisos de vencimiento: igual que los de precio, SOLO con la app en
/// pantalla (nada de notificaciones de Android). Pregunta al entrar, al volver
/// a la app y cada [intervalo] (lo que cambia es la fecha de hoy o algo que
/// se anotó: no hace falta preguntar cada 20 segundos).
///
/// Cada anotación se avisa UNA vez cuando entra en la ventana (los días que
/// eligió Leo, 14 si no tocó nada) y otra vez cuando vence. Lo que ya se avisó
/// se guarda en el celular por PC; mientras siga sin resolver, se ve en el
/// botón "Vencimientos" de la pantalla de los depósitos, no en un cartel cada
/// vez que se abre la app.
class AvisosVencimiento extends ChangeNotifier {
  AvisosVencimiento({required this.prefs, required this.cliente, this.intervalo = const Duration(minutes: 5)});

  final SharedPreferences prefs;
  final ClienteDeposito? Function() cliente;
  final Duration intervalo;

  /// El aviso a la vista, o null.
  AvisoVencimiento? actual;

  /// Lo último que contestó la PC (para los números del botón). null si
  /// todavía no contestó o la PC no tiene lo de los vencimientos.
  VistaVencimientos? ultima;

  Timer? _timer;
  bool _revisando = false;
  bool _otraVuelta = false;

  /// Lo que el empleado anotó con la app en esta sesión: no se le avisa lo
  /// que acaba de escribir él mismo.
  final _recienVistos = <String>{};

  bool get activo => _timer != null;

  static String marca(Vencimiento v) => '${v.id}:${v.codigo}:${v.fecha}:${v.estado}';
  String _clave(ClienteDeposito c) => 'vencimientos_avisados_${c.servidor}';

  void iniciar() {
    if (_timer != null) return;
    _timer = Timer.periodic(intervalo, (_) => revisar());
    revisar();
  }

  void detener() {
    _timer?.cancel();
    _timer = null;
  }

  /// Sin sesión: se olvida lo de la PC (el aviso a la vista y los números).
  void olvidar() {
    actual = null;
    ultima = null;
    _recienVistos.clear();
    notifyListeners();
  }

  /// El empleado lo anotó o lo resolvió recién: no avisarlo.
  void yaVisto(Vencimiento v) => _recienVistos.add(marca(v));

  /// Una vuelta. Un error (sin señal, PC vieja) no hace nada: se prueba en la
  /// vuelta siguiente, y la PC vieja la explica la pantalla de vencimientos.
  Future<void> revisar() async {
    final c = cliente();
    if (c == null) return;
    if (_revisando) {
      // Lo pidió una pantalla mientras había otra pregunta en camino: al
      // terminar, una más, para que los números no queden de antes.
      _otraVuelta = true;
      return;
    }
    _revisando = true;
    try {
      final vista = await c.vencimientos();
      final clave = _clave(c);
      final avisados = (prefs.getStringList(clave) ?? const <String>[]).toSet();
      final nuevos = [
        for (final v in vista.lista)
          if (!avisados.contains(marca(v)) && !_recienVistos.contains(marca(v))) v,
      ]..sort((a, b) => a.diasRestantes.compareTo(b.diasRestantes));
      // Se guarda solo lo que sigue en la lista: lo resuelto se olvida solo y
      // el archivo no crece para siempre.
      await prefs.setStringList(clave, [for (final v in vista.lista) marca(v)]);
      ultima = vista;
      if (nuevos.isNotEmpty) actual = AvisoVencimiento(nuevos: nuevos, diasAviso: vista.diasAviso);
      notifyListeners();
    } on ApiError catch (e) {
      if (e.pcVieja || e.codigo == 'base_desactualizada') {
        ultima = null;
        notifyListeners();
      }
    } finally {
      _revisando = false;
      if (_otraVuelta) {
        _otraVuelta = false;
        unawaited(revisar());
      }
    }
  }

  void descartar() {
    if (actual == null) return;
    actual = null;
    notifyListeners();
  }

  @override
  void dispose() {
    detener();
    super.dispose();
  }
}

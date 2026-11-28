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

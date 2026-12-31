import 'dart:io';
import 'dart:math';

/// Cómo se llega a la PC del local. Lo comparten Panel Dueño y Otter
/// Depósito: las dos hablan con la misma API (ApiCelular, services/api_celular.py)
/// y con las mismas barreras.

/// Puerto de ApiCelular (services/api_celular.py) en la PC del local.
const puertoPorDefecto = 8766;

/// El de la API remota del Dueño Remoto (services/remote_api.py). La app
/// vieja (ApiDueno) también usaba este número: hoy ahí no hay nada para el celular.
const puertoDuenoRemoto = 8765;

/// Lo que contesta GET /api/salud en "servicio". Se verifica la firma y no
/// solo que el puerto conecte: ya pasó que otro programa en el puerto
/// engañara al diagnóstico.
const firmaApi = 'otter-api-celular';

const mensajeNoTailscale =
    'Esa dirección no es de Tailscale: tiene que empezar con 100. Copiala de la app de Tailscale.';

/// "100.101.102.103" -> "http://100.101.102.103:8766"; si se escribió el
/// esquema (http/https) se respeta tal cual. Una IPv6 sin esquema va entre
/// corchetes ("fd7a::1" -> "http://[fd7a::1]:8766"), si no la URL no se puede armar.
String normalizarServidor(String entrada) {
  var t = entrada.trim();
  while (t.endsWith('/')) {
    t = t.substring(0, t.length - 1);
  }
  if (t.isEmpty) return t;
  final teniaEsquema = t.startsWith('http://') || t.startsWith('https://');
  if (!teniaEsquema) {
    if (!t.startsWith('[') && ':'.allMatches(t).length >= 2) t = '[$t]';
    t = 'http://$t';
  }
  final uri = Uri.tryParse(t);
  if (uri == null || uri.host.isEmpty) return t;
  if (!teniaEsquema && !uri.hasPort) return uri.replace(port: puertoPorDefecto).toString();
  return uri.toString();
}

final _ipv4 = RegExp(r'^(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})\.(0|[1-9]\d{0,2})$');

/// true solo si la PC es una IPv4 de Tailscale (100.64.0.0/10: primer octeto
/// 100, segundo entre 64 y 127). Es la tercera barrera de la regla 1 (las
/// otras dos son el filtro de la API y el firewall): el PIN y el token no
/// salen nunca hacia una IP de la LAN, una pública o un nombre que alguien
/// pueda hacer resolver a otro lado.
bool esDireccionTailscale(String servidor) {
  final uri = Uri.tryParse(normalizarServidor(servidor));
  if (uri == null) return false;
  final m = _ipv4.firstMatch(uri.host);
  if (m == null) return false;
  final octetos = [for (var i = 1; i <= 4; i++) int.parse(m.group(i)!)];
  if (octetos.any((o) => o > 255)) return false;
  return octetos[0] == 100 && octetos[1] >= 64 && octetos[1] <= 127;
}

/// El HttpClient que usa la app de verdad. La API cierra las conexiones
/// quietas a los 5 s y el HttpClient de Dart, por defecto, las reusa hasta
/// 15 s: una escritura que sale por una conexión que la PC acaba de cerrar
/// falla y se vería como "incierto" sin haber llegado. Con 3 s del lado del
/// celular nunca reusa una que la PC ya cerró.
HttpClient httpClientPorDefecto() => HttpClient()..idleTimeout = const Duration(seconds: 3);

/// Un número nuevo para cada cosa que se manda a la PC (sumar, pasar, anotar
/// un vencimiento...). Si se corta la señal y la app lo vuelve a mandar con el
/// MISMO número, la PC lo reconoce y no lo aplica dos veces: es lo que hace
/// seguro reintentar.
String nuevaOperacion() {
  final azar = Random.secure();
  return [for (var i = 0; i < 16; i++) azar.nextInt(256).toRadixString(16).padLeft(2, '0')].join();
}

/// La fecha como la espera la PC: año-mes-día, sin hora.
String fechaParaPc(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

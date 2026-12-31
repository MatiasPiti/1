part of 'servidor_falso.dart';

// Lo que sumó el contrato 5 en el servidor falso: la voz. No imita lo que la PC
// entiende (eso lo prueban tests/test_voz_*.py): cada prueba le deja preparadas
// las respuestas, que son las REALES del fixture.

/// Una copia de la primera respuesta real que cumple.
Map<String, dynamic> vozQue(bool Function(Map<String, dynamic> r) cumple) =>
    jsonDecode(jsonEncode(((fixture5['ejemplos'] as Map)['voz_respuesta']['respuestas'] as List)
        .firstWhere((r) => cumple(r as Map<String, dynamic>)))) as Map<String, dynamic>;

/// "Natura mayonesa, cuatrocientos setenta y cinco gramos: sale...", con su tarjeta.
Map<String, dynamic> vozPrecio() =>
    vozQue((r) => r['estado'] == 'respondida' && r['contexto']['codigo'] == '2002' && r['apodo'] == null);

/// "Natura mayonesa hay de ciento dieciocho, doscientos treinta y siete...": cuatro opciones.
Map<String, dynamic> vozCual() =>
    vozQue((r) => r['estado'] == 'pregunta' && (r['decir'] as String).startsWith('Natura mayonesa hay'));

/// La misma respuesta después de contestar cuál era: aprendió el apodo.
Map<String, dynamic> vozConApodo() => vozQue((r) => r['apodo']?['nuevo'] == true);

Map<String, dynamic> vozNoEntendi() => vozQue((r) => r['estado'] == 'no_entendi' && r['aviso'] != null);

/// Lo que se vendió hoy: se ve también en Inicio.
Map<String, dynamic> vozVentas() => vozQue((r) => r['abrir']?['pantalla'] == 'ventas');

extension _Contrato5 on ServidorFalso {
  static bool esNueva(String ruta) => ruta.startsWith('/api/voz/');

  Future<http.Response> atender5(String metodo, String ruta, Map<String, String> q) async {
    Object? ejemplo5(String nombre, [int i = 0]) =>
        jsonDecode(jsonEncode(((fixture5['ejemplos'] as Map)[nombre] as Map)['respuestas'][i]));

    if (ruta.startsWith('/api/voz/audio/')) {
      if (!conMicrosoft || microsoftCaido) {
        return respuesta(ejemplo5('voz_audio_no_disponible', microsoftCaido ? 3 : 0), 503);
      }
      return http.Response.bytes(utf8.encode('mp3 ${ruta.split('/').last} ${q['voz']}'), 200,
          headers: {'content-type': 'audio/mpeg'});
    }
    if (metodo == 'DELETE') {
      final id = int.parse(ruta.split('/').last);
      final antes = apodos.length;
      apodos.removeWhere((a) => a['id'] == id);
      return respuesta({'id': id, 'borrado': apodos.length < antes});
    }
    if (ruta == '/api/voz/apodos') return respuesta(apodos);
    if (ruta == '/api/voz/estado') {
      final e = ejemplo5('voz_estado', conIa ? 1 : 0) as Map<String, dynamic>;
      final conVoces = ((fixture5['ejemplos'] as Map)['voz_estado']['respuestas'] as List)
          .firstWhere((r) => (r['voces'] as List).isNotEmpty);
      return respuesta({...e, 'voces': conMicrosoft ? conVoces['voces'] : [], 'apodos': apodos.length});
    }
    // consulta, elegir y no-era-ese contestan con la misma forma
    await demoraVoz;
    if (sinSenal) throw http.ClientException('Network is unreachable');
    return respuesta({
      ...respuestasVoz.isEmpty ? vozNoEntendi() : respuestasVoz.removeAt(0),
      'audio': conMicrosoft ? '0a1b2c3d4e5f6071' : null,
    });
  }
}

import 'dart:typed_data';

// Lo que la voz necesita del celular: escuchar y hablar. Va detrás de una
// interfaz para que la charla (charla.dart) y sus pruebas no dependan de los
// plugins; los de verdad están en aparato_celular.dart.

/// Cómo terminó de escuchar una frase.
sealed class Escuchado {
  const Escuchado();
}

/// Se entendió algo. [otras] son las demás lecturas que hizo el celular de lo
/// mismo: a la PC le sirven cuando la primera es una marca mal escrita.
class Frase extends Escuchado {
  const Frase(this.texto, [this.otras = const []]);
  final String texto;
  final List<String> otras;
}

/// No habló nadie, o no se entendió ninguna palabra.
class Silencio extends Escuchado {
  const Silencio();
}

/// Se cortó desde la app.
class Cortado extends Escuchado {
  const Cortado();
}

enum Impedimento { sinPermiso, sinReconocedor, sinInternet, ocupado, otro }

class NoEscucha extends Escuchado {
  const NoEscucha(this.porque);
  final Impedimento porque;
}

abstract class Oido {
  /// Escucha una frase y contesta cuando Leo deja de hablar. Nunca lanza ni se
  /// queda esperando para siempre. [alEmpezar]: recién ahí está escuchando (la
  /// primera vez, antes, Android pregunta por el micrófono). [nivel]: 0 a 1.
  Future<Escuchado> escuchar({
    required void Function() alEmpezar,
    required void Function(String parcial) alEntender,
    required void Function(double nivel) alNivel,
  });

  /// Ya está: contesta con lo que se entendió hasta ahora.
  void terminar();

  /// Deja de escuchar y tira lo que había ([Cortado]).
  void cortar();
}

abstract class Boca {
  /// Lo dice con la voz del celular y vuelve cuando terminó o la callaron. Nunca
  /// lanza ni se queda esperando para siempre. [velocidad]: 1 es la normal.
  Future<void> decir(String texto, {double velocidad = 1});

  /// Hace sonar un mp3 (la respuesta leída por Elena o Tomás). false si no se
  /// pudo: hay que decirlo con [decir].
  Future<bool> sonar(Uint8List mp3, {double velocidad = 1});

  Future<void> callar();
}

/// Las dos cosas juntas, para pasárselas a la app (o a una prueba).
class Aparato {
  const Aparato({required this.oido, required this.boca});
  final Oido oido;
  final Boca boca;
}

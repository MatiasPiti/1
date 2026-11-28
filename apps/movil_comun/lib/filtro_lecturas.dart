/// Decide si una lectura de la cámara cuenta como un "disparo" nuevo.
///
/// La cámara reporta el mismo código varias veces por segundo mientras
/// está a la vista. Un lector USB, en cambio, dispara una vez por lectura.
/// Para imitarlo, un código solo vuelve a contar después de haber salido
/// de cuadro un momento (`pausa`), así un producto quieto frente a la
/// cámara no suma ni descuenta stock de más.
///
/// Recuerda CADA código que está a la vista (no solo el último): con dos
/// productos en el recuadro, alternar entre uno y otro no los vuelve a contar.
class FiltroLecturas {
  FiltroLecturas({this.pausa = const Duration(milliseconds: 1500)});
  final Duration pausa;

  /// Código -> última vez que se lo vio.
  final _vistos = <String, DateTime>{};

  bool esNueva(String codigo, DateTime ahora) {
    // lo que no se ve hace más de `pausa` ya contaría como nuevo: se olvida
    _vistos.removeWhere((_, visto) => ahora.difference(visto) >= pausa);
    final nueva = !_vistos.containsKey(codigo);
    _vistos[codigo] = ahora;
    return nueva;
  }

  /// Registra todos los códigos de una captura y devuelve los que cuentan.
  List<String> nuevas(Iterable<String> codigos, DateTime ahora) =>
      [for (final c in codigos) if (esNueva(c, ahora)) c];
}

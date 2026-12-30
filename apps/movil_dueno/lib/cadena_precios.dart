import 'package:flutter/widgets.dart';
import 'package:intl/intl.dart';

import 'api/cliente_api.dart';
import 'api/modelos.dart';

final _numeroCampo = NumberFormat('#,##0.##', 'es_AR');

/// Cómo se escribe un número en un campo de precio: "3.800", "2.479,34",
/// "44,63". La PC lo vuelve a leer igual (pos_core/precios._num: el punto con
/// tres dígitos detrás es de miles, la coma es el decimal), así que el texto
/// que ve Leo y el número que se guarda son el mismo.
String textoPrecio(double? v) => v == null ? '' : _numeroCampo.format(v);

/// Los 4 campos encadenados del Panel: Costo s/IVA → Precio costo → % Ganancia
/// → Precio final. Al confirmar un campo (o al salir de él) la PC recalcula los
/// otros según cuál se tocó: la cuenta no se hace nunca en el celular.
///
/// La usan la hoja de precios de un producto y el alta con costos. Los pedidos
/// van de a uno y en orden, y un campo solo recalcula si se editó: pasar por él
/// sin tocarlo no puede mover un precio.
class CadenaPrecios extends ChangeNotifier {
  CadenaPrecios(this._pedir) {
    for (final e in focos.entries) {
      e.value.addListener(() {
        if (!cerrada && !e.value.hasFocus) recalcular(e.key);
      });
    }
  }

  /// Le pide a la PC la cadena a partir del campo que cambió, con los 4 textos
  /// como están escritos.
  final Future<ValoresPrecio> Function(String cambio, Map<String, String> textos) _pedir;

  final controles = {for (final c in ValoresPrecio.campos) c: TextEditingController()};
  final focos = {for (final c in ValoresPrecio.campos) c: FocusNode()};

  /// Lo que se ve en los 4 campos, como números (null = vacío).
  ValoresPrecio get valores => _valores;
  ValoresPrecio _valores = const ValoresPrecio();

  /// Por qué no se pudo recalcular, o lo que quiera decir la pantalla (un 409,
  /// un dato que falta). Se va apenas se vuelve a escribir.
  String? get aviso => _aviso;
  String? _aviso;

  /// false: los campos se escriben sueltos, sin pedirle nada a la PC (el alta
  /// mientras no se eligió cargar costos).
  bool encadenada = true;

  /// Al cerrarse la pantalla los campos pierden el foco y avisan: no hay que
  /// recalcular nada para una pantalla que ya se va.
  bool cerrada = false;

  /// Campo que se editó y todavía no se recalculó.
  String? _sinRecalcular;
  Future<bool>? _recalculando;
  bool _liberada = false;

  /// Pone en los campos lo que hay guardado (y olvida lo que se estaba editando).
  void mostrar(ValoresPrecio v) {
    _valores = v;
    _sinRecalcular = null;
    for (final c in ValoresPrecio.campos) {
      controles[c]!.text = textoPrecio(v.valor(c));
    }
    notifyListeners();
  }

  void avisar(String? texto) {
    _aviso = texto;
    notifyListeners();
  }

  /// Se escribió en [campo]: queda por recalcular.
  void editado(String campo) {
    _sinRecalcular = campo;
    _aviso = null;
    notifyListeners();
  }

  /// Recalcula a partir de [campo] aunque no se haya editado: cambió otra cosa
  /// de la que depende la cuenta (el IVA, en el alta).
  Future<bool> recalcularDesde(String campo) {
    _sinRecalcular = campo;
    return recalcular(campo);
  }

  /// Pide a la PC la cadena a partir de [campo], si ese campo tiene una
  /// edición sin recalcular (enviar y perder el foco llegan los dos: se
  /// recalcula una sola vez).
  Future<bool> recalcular(String campo) {
    if (!encadenada) return Future.value(true);
    if (_sinRecalcular != campo) return _recalculando ?? Future.value(true);
    _sinRecalcular = null;
    final anterior = _recalculando;
    final f = () async {
      if (anterior != null) await anterior;
      return _pedirRecalculo(campo);
    }();
    _recalculando = f;
    f.whenComplete(() {
      if (identical(_recalculando, f)) _recalculando = null;
    });
    return f;
  }

  /// Antes de guardar: espera el recálculo en curso y hace el que falte. false
  /// si no se pudo (el motivo queda en [aviso]).
  Future<bool> alDia() async {
    if (_recalculando != null && !await _recalculando!) return false;
    final pendiente = _sinRecalcular;
    return pendiente == null || await recalcular(pendiente);
  }

  Future<bool> _pedirRecalculo(String campo) async {
    try {
      final r = await _pedir(campo, {for (final c in ValoresPrecio.campos) c: controles[c]!.text});
      if (_liberada) return false;
      for (final c in ValoresPrecio.campos) {
        // Leo ya volvió a escribir en ese campo mientras tanto: no se le pisa.
        if (_sinRecalcular == c) continue;
        final v = r.valor(c);
        // Como el Panel: el campo tocado se reescribe siempre (así se ve
        // cómo se entendió "1.500") y los demás solo si la PC les dio valor.
        if (c == campo || v != null) {
          final texto = textoPrecio(v);
          if (controles[c]!.text.trim() != texto) controles[c]!.text = texto;
          _valores = _valores.con(c, v);
        }
      }
      _aviso = null;
      notifyListeners();
      return true;
    } on ApiError catch (e) {
      if (!_liberada) {
        _sinRecalcular ??= campo; // queda pendiente: Guardar lo vuelve a intentar
        _aviso = e.mensaje;
        notifyListeners();
      }
      return false;
    }
  }

  /// Lo que no se puede guardar, con las mismas reglas que la PC (null = bien).
  static String? problema(ValoresPrecio v) {
    final f = v.precioFinal;
    if (f == null || f <= 0) return 'Falta el precio final: es lo que cobra la Caja.';
    return problemaCostos(v) ?? (f > 1e9 ? 'El precio final es demasiado grande.' : null);
  }

  /// Lo mismo, solo de los costos y la ganancia (son opcionales).
  static String? problemaCostos(ValoresPrecio v) {
    final m = v.margen;
    if (m != null && (m <= -100 || m > 10000)) return 'El % de ganancia tiene que estar entre −100 y 10.000.';
    final costos = [v.costoSinIva ?? 0, v.precioCosto ?? 0];
    if (costos.any((c) => c < 0)) return 'Los costos no pueden ser negativos.';
    if (costos.any((c) => c > 1e9)) return 'Ese costo es demasiado grande.';
    return null;
  }

  @override
  void dispose() {
    _liberada = true;
    for (final c in controles.values) {
      c.dispose();
    }
    for (final f in focos.values) {
      f.dispose();
    }
    super.dispose();
  }
}

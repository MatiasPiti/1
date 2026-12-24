import 'package:flutter/material.dart';

import '../costos.dart';
import '../formato.dart';
import '../tema.dart';
import 'comunes.dart';

/// Estado de los campos de costo (costo sin IVA, IVA, ganancia, precio de
/// venta) que comparten el alta de producto y la edición de costos.
///
/// El precio de venta sigue al sugerido (costo + IVA + ganancia) mientras
/// Leo no lo escriba a mano; si lo escribe, queda "a mano" hasta que toque
/// "Usar el sugerido". Sin costo cargado, el precio nunca se pisa con 0.
class ControlCostos extends ChangeNotifier {
  ControlCostos({double costoSinIva = 0, double iva = ivaPorDefecto, double ganancia = 0, double? precioVenta})
      : _iva = iva,
        costo = TextEditingController(text: costoSinIva > 0 ? textoNumero(costoSinIva) : ''),
        gananciaTexto = TextEditingController(text: ganancia > 0 ? textoNumero(ganancia) : ''),
        precio = TextEditingController(text: (precioVenta ?? 0) > 0 ? textoNumero(precioVenta!) : '') {
    // Un producto que ya tiene precio y no coincide con el sugerido arranca
    // "a mano": abrir la hoja no le cambia el precio a nadie.
    final sugeridoInicial = costoSinIva > 0 ? precioSugerido(costoSinIva, iva, ganancia) : null;
    _aMano = (precioVenta ?? 0) > 0 && sugeridoInicial != precioVenta;
    costo.addListener(_recalcular);
    gananciaTexto.addListener(_recalcular);
    precio.addListener(notifyListeners);
  }

  final TextEditingController costo;
  final TextEditingController gananciaTexto;
  final TextEditingController precio;
  double _iva;
  bool _redondear = true;
  late bool _aMano;

  double get iva => _iva;
  bool get redondear => _redondear;
  bool get aMano => _aMano;

  /// Vacío = 0; mal escrito = null.
  static double? _numeroOCero(String texto) => texto.trim().isEmpty ? 0 : parsearNumero(texto);

  double? get costoSinIva => _numeroOCero(costo.text);
  double? get ganancia => _numeroOCero(gananciaTexto.text);
  double? get precioVenta => parsearNumero(precio.text);

  double get costoFinal => costoConIva(costoSinIva ?? 0, _iva);

  /// Precio por costo + IVA + ganancia, o null si falta el costo.
  double? get sugerido {
    final c = costoSinIva, g = ganancia;
    if (c == null || g == null || c <= 0 || !_enRango(c, g)) return null;
    return precioSugerido(c, _iva, g, redondear: _redondear);
  }

  static bool _enRango(double costo, double ganancia) =>
      costo.isFinite && costo <= precioMaximo && ganancia >= 0 && ganancia <= gananciaMaxima;

  /// Qué está mal (para no dejar guardar), o null si está todo bien.
  String? get error {
    final c = costoSinIva, g = ganancia, p = precioVenta;
    if (c == null || c < 0 || c > precioMaximo) return 'Revisá el costo sin IVA';
    if (g == null || g < 0 || g > gananciaMaxima) return 'La ganancia va de 0 a ${numero(gananciaMaxima)} %';
    if (p == null || p <= 0) return 'Poné el costo (y la ganancia) o el precio de venta';
    if (p > precioMaximo) return 'El precio de venta es demasiado alto';
    return null;
  }

  void elegirIva(double valor) {
    _iva = valor;
    _recalcular();
  }

  void cambiarRedondeo(bool valor) {
    _redondear = valor;
    _recalcular();
  }

  /// Leo escribió el precio: deja de seguir al sugerido.
  void precioEscrito() {
    _aMano = true;
    notifyListeners();
  }

  void usarSugerido() {
    _aMano = false;
    _recalcular();
  }

  void _recalcular() {
    final s = sugerido;
    if (!_aMano && s != null) {
      final texto = textoNumero(s);
      if (precio.text != texto) precio.text = texto; // avisa por su listener
    }
    notifyListeners();
  }

  @override
  void dispose() {
    costo.dispose();
    gananciaTexto.dispose();
    precio.dispose();
    super.dispose();
  }
}

/// Campos de costo sin IVA, IVA, ganancia y precio de venta, con el costo
/// con IVA y el precio sugerido calculados en vivo.
class CamposCostos extends StatelessWidget {
  const CamposCostos({super.key, required this.control});
  final ControlCostos control;

  Future<void> _otroIva(BuildContext context) async {
    final v = await pedirNumero(context, titulo: 'IVA (%)', inicial: textoNumero(control.iva), decimales: true);
    if (v == null) return;
    if (!v.isFinite || v < 0 || v > ivaMaximo) {
      if (context.mounted) mostrarMensaje(context, 'El IVA va de 0 a ${numero(ivaMaximo)} %', error: true);
      return;
    }
    control.elegirIva(v);
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    return ListenableBuilder(
      listenable: control,
      builder: (context, _) {
        final sugerido = control.sugerido;
        final precio = control.precioVenta;
        final ivaEsOtro = !alicuotasIva.contains(control.iva);
        final margen = precio == null ? null : margenSobre(precio, control.costoFinal);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          TextField(
            key: const Key('campo_costo'),
            controller: control.costo,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(labelText: 'Costo sin IVA', prefixText: r'$ '),
          ),
          const SizedBox(height: 12),
          Text('IVA', style: t.textTheme.labelLarge),
          const SizedBox(height: 4),
          Wrap(spacing: 8, runSpacing: 4, children: [
            for (final a in alicuotasIva)
              ChipOpcion(texto: porcentaje(a), seleccionado: control.iva == a, alElegir: () => control.elegirIva(a)),
            ChipOpcion(
              texto: ivaEsOtro ? 'Otro: ${porcentaje(control.iva)}' : 'Otro…',
              seleccionado: ivaEsOtro,
              alElegir: () => _otroIva(context),
            ),
          ]),
          const SizedBox(height: 12),
          TextField(
            key: const Key('campo_ganancia'),
            controller: control.gananciaTexto,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(labelText: 'Ganancia', suffixText: '%',
                helperText: 'Sobre el costo con IVA'),
          ),
          const SizedBox(height: 4),
          Wrap(spacing: 8, runSpacing: 4, children: [
            for (final g in atajosGanancia)
              ChipOpcion(
                texto: porcentaje(g),
                seleccionado: control.ganancia == g,
                alElegir: () => control.gananciaTexto.text = textoNumero(g),
              ),
          ]),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
                color: t.colorScheme.primary.withValues(alpha: 0.10), borderRadius: BorderRadius.circular(14)),
            child: Row(children: [
              Expanded(child: _Dato('Costo con IVA', control.costoFinal > 0 ? moneda(control.costoFinal) : '—')),
              Expanded(child: _Dato('Precio sugerido', sugerido == null ? 'cargá el costo' : moneda(sugerido))),
            ]),
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Redondear a la centena superior'),
            subtitle: const Text(r'El sugerido: $ 2.575 pasa a $ 2.600 (como en la PC)'),
            value: control.redondear,
            onChanged: control.cambiarRedondeo,
          ),
          TextField(
            key: const Key('campo_precio_venta'),
            controller: control.precio,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
            decoration: InputDecoration(
              labelText: 'Precio de venta',
              prefixText: r'$ ',
              helperText: [
                control.aMano ? 'Precio puesto a mano' : 'Sigue al precio sugerido',
                if (margen != null) 'margen ${margen.toStringAsFixed(1).replaceAll('.', ',')} %',
              ].join(' · '),
            ),
            onChanged: (_) => control.precioEscrito(),
          ),
          if (control.aMano && sugerido != null && sugerido != precio)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: control.usarSugerido,
                icon: const Icon(Icons.auto_fix_high),
                label: Text('Usar el sugerido (${moneda(sugerido)})'),
              ),
            ),
          if (precio != null && precio > 0 && control.costoFinal > 0 && precio < control.costoFinal)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text('Ojo: el precio de venta queda por debajo del costo.',
                  style: t.textTheme.bodySmall?.copyWith(color: c.peligro)),
            ),
        ]);
      },
    );
  }
}

class _Dato extends StatelessWidget {
  const _Dato(this.titulo, this.valor);
  final String titulo;
  final String valor;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(titulo, style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
      Text(valor, style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
    ]);
  }
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'ajuste.dart';
import 'stock.dart' show ChipOferta;

/// El ajuste contra una PC que todavía no se actualizó (contrato 3 o menos):
/// mueve el precio de venta a secas, por % o $ fijo, sin preguntar si es el
/// costo o la ganancia. Con la PC al día se usa el de ajuste.dart; cuando no
/// quede ninguna PC con esa versión, este archivo se borra.
class AjusteAnterior extends StatefulWidget {
  const AjusteAnterior({super.key, required this.codigos});
  final List<String> codigos;

  @override
  State<AjusteAnterior> createState() => _AjusteAnteriorState();
}

class _AjusteAnteriorState extends State<AjusteAnterior> {
  final _valor = TextEditingController();
  bool _porcentaje = true;
  bool _redondear = true;
  bool _ocupado = false;
  List<CambioPrecio>? _vista;

  /// Los precios de la vista previa del aplicar que se cortó sin saber si
  /// llegó. Mandan sobre los de la vista previa nueva: si el primer aplicar
  /// llegó, la PC ve que ya no son esos y no toca nada (no se suma el
  /// aumento dos veces); si no llegó, coinciden y se aplica.
  Map<String, double>? _esperadosDelCorte;

  ClienteApi get _api => context.read<SesionEstado>().api;

  double? get _numero => parsearNumero(_valor.text);

  /// Problema con lo escrito (null = se puede previsualizar).
  String? get _problemaValor {
    final n = _numero;
    if (n == null || n == 0) return null;
    if (_porcentaje && (n < porcentajeMinimo || n > porcentajeMaximo)) {
      return 'El porcentaje tiene que estar entre −90 y 500.';
    }
    return null;
  }

  @override
  void dispose() {
    _valor.dispose();
    super.dispose();
  }

  void _cambio() => setState(() => _vista = null); // cualquier cambio invalida la vista previa

  void _invertirSigno() {
    final t = _valor.text.trim();
    _valor.text = t.startsWith('-') ? t.substring(1) : '-$t';
    _cambio();
  }

  Future<void> _previsualizar() async {
    final n = _numero;
    if (n == null || n == 0 || _problemaValor != null) return;
    setState(() => _ocupado = true);
    try {
      final v = await _api.previsualizarPrecios(widget.codigos,
          porcentaje: _porcentaje ? n : null, montoFijo: _porcentaje ? null : n, redondear: _redondear);
      if (mounted) setState(() => _vista = v);
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  Future<void> _aplicar() async {
    final vista = _vista!;
    final n = _numero!;
    final esperados = {
      for (final c in vista.where((c) => c.ok)) c.codigo: _esperadosDelCorte?[c.codigo] ?? c.anterior!,
    };
    final descripcion = _porcentaje ? '${n > 0 ? '+' : ''}${numero(n)}%' : '${n > 0 ? '+' : '−'}${moneda(n.abs())}';
    final ok = await confirmar(context,
        titulo: '¿Aplicar $descripcion?',
        mensaje: 'Se van a cambiar ${esperados.length} precios. La caja cobra el precio nuevo desde la próxima venta.',
        si: 'Aplicar');
    if (!ok || !mounted) return;
    setState(() => _ocupado = true);
    try {
      final r = await _api.aplicarPrecios(esperados.keys.toList(),
          esperados: esperados,
          porcentaje: _porcentaje ? n : null,
          montoFijo: _porcentaje ? null : n,
          redondear: _redondear);
      // esa PC no contesta el costo ni la ganancia: hay que volver a leerlos
      if (mounted) Navigator.pop(context, ResultadoAjuste(resumen: resumenAjuste(r), recargar: true));
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.incierto) {
        // No se sabe si se aplicó: hay que volver a ver la vista previa, y el
        // próximo "Aplicar" manda los precios de ANTES del corte.
        setState(() {
          _esperadosDelCorte = {...esperados, ...?_esperadosDelCorte};
          _vista = null;
        });
      }
      mostrarMensaje(context, e.mensaje, error: true);
      setState(() => _ocupado = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final atajos = _porcentaje ? [-10, -5, 3, 5, 10, 15] : [-100, 50, 100, 200, 500];
    final vista = _vista;
    final problema = _problemaValor;
    final enCero = vista?.where((v) => v.ok && v.quedaEnCero).length ?? 0;
    final aAplicar = vista?.where((v) => v.ok).length ?? 0;
    return Scaffold(
      appBar: AppBar(title: Text(tituloAjuste(widget.codigos.length))),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        if (_esperadosDelCorte != null)
          Aviso(
              color: c.peligro,
              icono: Icons.sync_problem,
              texto: 'Se cortó la comunicación y no se sabe si el ajuste se aplicó. Mirá la vista previa de nuevo: '
                  'si ya se había aplicado, al aplicar otra vez la PC no toca nada.'),
        if (_esperadosDelCorte != null) const SizedBox(height: 12),
        SegmentedButton<bool>(
          segments: const [
            ButtonSegment(value: true, icon: Icon(Icons.percent), label: Text('Porcentaje')),
            ButtonSegment(value: false, icon: Icon(Icons.attach_money), label: Text('Monto fijo')),
          ],
          selected: {_porcentaje},
          onSelectionChanged: (s) {
            _porcentaje = s.first;
            _cambio();
          },
        ),
        const SizedBox(height: 16),
        TextField(
          controller: _valor,
          keyboardType: const TextInputType.numberWithOptions(signed: true, decimal: true),
          style: t.textTheme.headlineSmall,
          decoration: InputDecoration(
            labelText: _porcentaje ? 'Porcentaje (negativo = baja)' : r'Monto en $ (negativo = baja)',
            helperText: _porcentaje ? 'Entre −90 y 500' : null,
            errorText: problema,
            prefixIcon: IconButton(tooltip: 'Cambiar signo', icon: const Icon(Icons.exposure), onPressed: _invertirSigno),
            suffixText: _porcentaje ? '%' : r'$',
          ),
          onChanged: (_) => _cambio(),
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: [
          for (final a in atajos)
            ActionChip(
              label: Text(_porcentaje ? '${a > 0 ? '+' : ''}$a%' : '${a > 0 ? '+' : '−'}\$${a.abs()}'),
              onPressed: () {
                _valor.text = '$a';
                _cambio();
              },
            ),
        ]),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Redondear a la centena superior'),
          subtitle: const Text(r'Ej.: $ 2.575 pasa a $ 2.600 (como en la PC)'),
          value: _redondear,
          onChanged: (v) {
            _redondear = v;
            _cambio();
          },
        ),
        const SizedBox(height: 8),
        if (vista == null)
          FilledButton.tonalIcon(
            onPressed: _ocupado || _numero == null || _numero == 0 || problema != null ? null : _previsualizar,
            icon: const Icon(Icons.visibility_outlined),
            label: const Text('Ver cómo quedan'),
          )
        else ...[
          const Seccion('Vista previa'),
          Text('La vista previa muestra exactamente lo que se va a guardar (redondeo a la centena superior, '
              'igual que en la PC).', style: t.textTheme.bodySmall),
          const SizedBox(height: 8),
          Card(
            child: Column(children: [
              for (final cp in vista.take(200)) _FilaVista(cp: cp),
              if (vista.length > 200)
                Padding(padding: const EdgeInsets.all(12), child: Text('… y ${vista.length - 200} más')),
            ]),
          ),
          if (enCero > 0) const SizedBox(height: 12),
          if (enCero > 0)
            Aviso(
                color: c.peligro,
                icono: Icons.money_off,
                texto: '$enCero producto(s) quedarían en \$ 0 (marcados en rojo). Sacalos de la lista o cambiá el ajuste.'),
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: _ocupado || enCero > 0 || aAplicar == 0 ? null : _aplicar,
            icon: const Icon(Icons.check),
            label: Text('Aplicar a $aAplicar productos'),
          ),
        ],
      ]),
    );
  }
}

/// Lo que se le dice a Leo después de aplicar el ajuste.
String resumenAjuste(List<CambioPrecio> r) {
  final aplicados = r.where((c) => c.ok).length;
  final cambiados = r.where((c) => c.precioCambioMientrasTanto).length;
  final otros = r.length - aplicados - cambiados;
  if (aplicados == 0 && cambiados > 0 && otros == 0) {
    return 'Ninguno cambió: ya tenían otro precio (¿se había aplicado antes?).';
  }
  return [
    'Listo: $aplicados precios actualizados.',
    if (cambiados > 0) '$cambiados no se tocaron porque su precio cambió mientras tanto.',
    if (otros > 0) '$otros con error.',
  ].join(' ');
}

class _FilaVista extends StatelessWidget {
  const _FilaVista({required this.cp});
  final CambioPrecio cp;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final rojo = cp.ok && cp.quedaEnCero;
    return ListTile(
      dense: true,
      tileColor: rojo ? c.peligro.withValues(alpha: 0.12) : null,
      title: Text(cp.nombre ?? cp.codigo, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: !cp.ok
          ? Text(cp.error ?? 'error', style: TextStyle(color: c.peligro))
          : (rojo || cp.enOferta
              ? Wrap(spacing: 6, runSpacing: 2, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  if (cp.enOferta) const ChipOferta(texto: 'en oferta'),
                  if (rojo) Text('quedaría en \$ 0', style: TextStyle(color: c.peligro)),
                ])
              : null),
      trailing: cp.ok
          ? Text.rich(TextSpan(children: [
              TextSpan(
                  text: moneda(cp.anterior!),
                  style: TextStyle(decoration: TextDecoration.lineThrough, color: t.colorScheme.onSurfaceVariant)),
              WidgetSpan(
                alignment: PlaceholderAlignment.middle,
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 6),
                  child: Icon(Icons.arrow_forward, size: 16, color: t.colorScheme.onSurfaceVariant),
                ),
              ),
              TextSpan(
                  text: moneda(cp.nuevo!),
                  style: TextStyle(
                      fontWeight: FontWeight.w700, color: !rojo && cp.nuevo! >= cp.anterior! ? c.ok : c.peligro)),
            ]))
          : null,
    );
  }
}

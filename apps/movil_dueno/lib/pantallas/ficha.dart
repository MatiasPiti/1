import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../tema.dart';
import '../widgets/campo_sugerido.dart';
import '../widgets/comunes.dart';
import 'producto_nuevo.dart' show problemaNombre;

String? _texto(String v) => v.trim().isEmpty ? null : v.trim();

/// ¿Dicen lo mismo? Vacío y sin cargar son lo mismo, como en la PC.
bool _iguales(FichaProducto a, FichaProducto b) =>
    a.nombre.trim() == b.nombre.trim() &&
    _texto(a.categoria ?? '') == _texto(b.categoria ?? '') &&
    _texto(a.subrubro ?? '') == _texto(b.subrubro ?? '');

/// El nombre, el rubro y el subrubro de un producto (lo mismo que la pestaña
/// Precios del Panel). Los precios y el código no se tocan. Devuelve el
/// producto como quedó.
class PantallaFicha extends StatefulWidget {
  const PantallaFicha({super.key, required this.codigo, required this.ficha});
  final String codigo;

  /// Lo que hay guardado (lo que Leo está viendo).
  final FichaProducto ficha;

  @override
  State<PantallaFicha> createState() => _PantallaFichaState();
}

class _PantallaFichaState extends State<PantallaFicha> {
  late final _nombre = TextEditingController(text: widget.ficha.nombre);
  late final _rubro = TextEditingController(text: widget.ficha.categoria ?? '');
  late final _subrubro = TextEditingController(text: widget.ficha.subrubro ?? '');
  late final _sesion = context.read<SesionEstado>();
  late final _sugerencias = SugerenciasCatalogo(() => _sesion.api);

  /// Lo que había en la PC la última vez que se miró: va como "esperado", así
  /// un cambio hecho mientras tanto desde el Panel no se pisa.
  late FichaProducto _guardada = widget.ficha;
  bool _guardando = false;
  bool _cerrando = false;
  String? _aviso;

  @override
  void initState() {
    super.initState();
    for (final c in [_nombre, _rubro, _subrubro]) {
      c.addListener(_redibujar);
    }
  }

  void _redibujar() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    for (final c in [_nombre, _rubro, _subrubro]) {
      c.dispose();
    }
    super.dispose();
  }

  FichaProducto get _escrita =>
      FichaProducto(nombre: _nombre.text.trim(), categoria: _texto(_rubro.text), subrubro: _texto(_subrubro.text));

  bool get _hayCambios => !_iguales(_escrita, _guardada);

  void _listo(Producto p) {
    setState(() => _cerrando = true);
    Navigator.pop(context, p);
  }

  Future<void> _guardar() async {
    FocusScope.of(context).unfocus();
    final nueva = _escrita;
    if (problemaNombre(nueva.nombre) != null) return;
    setState(() {
      _guardando = true;
      _aviso = null;
    });
    try {
      final p = await _sesion.api.guardarFicha(widget.codigo, nueva, esperada: _guardada);
      if (mounted) _listo(p);
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.codigo == 'ficha_cambio' || e.incierto) {
        await _mirarComoQuedo(nueva, e);
      } else {
        setState(() => _aviso = e.pcVieja
            ? 'La PC del local tiene una versión anterior que no cambia el nombre desde el celular: hay que '
                'actualizarla con el Actualizador. Los precios los podés seguir cambiando.'
            : e.mensaje);
      }
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  /// La cambiaron desde otro lado, o se cortó y no se sabe si llegó. Se mira
  /// lo que hay ahora: si ya es lo que Leo quería, está hecho. Si no, lo que él
  /// NO tocó se actualiza (guardar no puede deshacer un cambio del Panel que él
  /// ni vio) y lo que escribió queda, para que lo revise y vuelva a guardar.
  Future<void> _mirarComoQuedo(FichaProducto quiso, ApiError e) async {
    try {
      final p = await _sesion.api.producto(widget.codigo);
      if (!mounted) return;
      final ahora = FichaProducto(nombre: p.nombre, categoria: p.categoria, subrubro: p.subrubro);
      if (_iguales(ahora, quiso)) {
        _listo(p);
        return;
      }
      final antes = _guardada;
      _guardada = ahora;
      if (quiso.nombre == antes.nombre.trim()) _nombre.text = ahora.nombre;
      if (quiso.categoria == _texto(antes.categoria ?? '')) _rubro.text = ahora.categoria ?? '';
      if (quiso.subrubro == _texto(antes.subrubro ?? '')) _subrubro.text = ahora.subrubro ?? '';
      setState(() => _aviso = e.incierto ? 'Se cortó la comunicación y no se guardó. Probá de nuevo.' : e.mensaje);
    } on ApiError catch (error) {
      if (!mounted) return;
      setState(() => _aviso = e.incierto
          ? 'Se cortó la comunicación y no se sabe si se guardó. Cuando vuelva la señal tocá «Guardar» de nuevo: '
              'si ya estaba, no cambia nada.'
          : error.mensaje);
    }
  }

  Future<void> _preguntarSalir() async {
    final salir = await confirmar(context,
        titulo: '¿Salir sin guardar?', mensaje: 'Lo que cambiaste no se guarda.', si: 'Salir');
    if (!salir || !mounted) return;
    setState(() => _cerrando = true);
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    return PopScope(
      canPop: _cerrando || !_hayCambios,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _preguntarSalir();
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('Nombre y rubro')),
        body: ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 24), children: [
          Text('${widget.codigo} · Se cambia en todo el sistema: la Caja, el ticket y el Panel. Los precios quedan '
              'como están.', style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          const SizedBox(height: 16),
          TextField(
            key: const Key('ficha_nombre'),
            controller: _nombre,
            textCapitalization: TextCapitalization.sentences,
            textInputAction: TextInputAction.next,
            inputFormatters: [LengthLimitingTextInputFormatter(120)],
            decoration: InputDecoration(labelText: 'Nombre', errorText: problemaNombre(_nombre.text)),
          ),
          const SizedBox(height: 12),
          CampoSugerido(
              controller: _rubro,
              campo: 'categoria',
              etiqueta: 'Rubro',
              sugerencias: _sugerencias,
              claveCampo: const Key('ficha_rubro')),
          const SizedBox(height: 12),
          CampoSugerido(
              controller: _subrubro,
              campo: 'subrubro',
              etiqueta: 'Subrubro',
              sugerencias: _sugerencias,
              claveCampo: const Key('ficha_subrubro')),
          if (_aviso != null) ...[
            const SizedBox(height: 16),
            Aviso(key: const Key('aviso_ficha'), texto: _aviso!, color: c.peligro, icono: Icons.error_outline),
          ],
        ]),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: FilledButton.icon(
              key: const Key('guardar_ficha'),
              onPressed: _guardando || !_hayCambios || problemaNombre(_nombre.text) != null ? null : _guardar,
              icon: _guardando
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2.5))
                  : const Icon(Icons.check),
              label: const Text('Guardar'),
            ),
          ),
        ),
      ),
    );
  }
}

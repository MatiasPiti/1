import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api/cliente.dart';

/// [accion]: un botón opcional en el mensaje (por ejemplo "Anotar vencimiento"
/// después de sumar). Se va solo igual que los demás: nadie tiene que cerrarlo.
void mostrarMensaje(BuildContext context, String texto, {bool error = false, SnackBarAction? accion}) {
  final esquema = Theme.of(context).colorScheme;
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(
      SnackBar(
        content: Text(texto, style: TextStyle(color: error ? esquema.onError : null)),
        backgroundColor: error ? esquema.error : null,
        duration: Duration(seconds: error || accion != null ? 6 : 3),
        action: accion,
        // Con un botón, Flutter lo deja fijo hasta que se toque: acá no.
        persist: false,
      ),
    );
}

/// Manda una escritura a la PC con SU número de operación y, si se corta la
/// señal en el medio, ofrece reintentar con el MISMO número: la PC lo
/// reconoce y no aplica dos veces. Es lo que permite cargar mercadería en un
/// galpón con mala señal sin miedo a sumar de más.
///
/// Devuelve el resultado, o null si no se pudo. [manejar] atiende un error
/// en particular (devuelve true si se ocupó); si no, se muestra su mensaje.
Future<T?> conReintento<T>(
  BuildContext context,
  Future<T> Function(String operacion) enviar, {
  String? operacion,
  bool Function(ApiError e)? manejar,
}) async {
  final op = operacion ?? nuevaOperacion();
  while (true) {
    try {
      return await enviar(op);
    } on ApiError catch (e) {
      if (!context.mounted) return null;
      if (e.incierto) {
        final otraVez = await showDialog<bool>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('Se cortó la señal'),
            content: const Text(
              'No se sabe si la PC llegó a guardarlo. Podés reintentar tranquilo: '
              'si ya estaba guardado, no se suma de nuevo.',
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Dejar')),
              FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Reintentar')),
            ],
          ),
        );
        if (otraVez == true && context.mounted) continue;
        return null;
      }
      if (manejar != null && manejar(e)) return null;
      if (!e.sesionVencida) mostrarMensaje(context, e.mensaje, error: true);
      return null;
    }
  }
}

Future<bool> confirmar(
  BuildContext context, {
  required String titulo,
  required String mensaje,
  String si = 'Confirmar',
  bool peligro = false,
}) async {
  final esquema = Theme.of(context).colorScheme;
  final r = await showDialog<bool>(
    context: context,
    builder: (c) => AlertDialog(
      title: Text(titulo),
      content: Text(mensaje),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancelar')),
        FilledButton(
          style: peligro
              ? FilledButton.styleFrom(backgroundColor: esquema.error, foregroundColor: esquema.onError)
              : null,
          onPressed: () => Navigator.pop(c, true),
          child: Text(si),
        ),
      ],
    ),
  );
  return r == true;
}

/// Pide un número entero (cantidad). [minimo] 1 para sumar o pasar, 0 para un conteo.
Future<int?> pedirCantidad(
  BuildContext context, {
  required String titulo,
  String? ayuda,
  int? inicial,
  int minimo = 1,
  int? maximo,
  String boton = 'Listo',
}) {
  return showDialog<int>(
    context: context,
    builder: (c) =>
        _DialogoCantidad(titulo: titulo, ayuda: ayuda, inicial: inicial, minimo: minimo, maximo: maximo, boton: boton),
  );
}

class _DialogoCantidad extends StatefulWidget {
  const _DialogoCantidad({
    required this.titulo,
    this.ayuda,
    this.inicial,
    required this.minimo,
    this.maximo,
    required this.boton,
  });
  final String titulo;
  final String? ayuda;
  final int? inicial;
  final int minimo;
  final int? maximo;
  final String boton;

  @override
  State<_DialogoCantidad> createState() => _DialogoCantidadState();
}

class _DialogoCantidadState extends State<_DialogoCantidad> {
  late final _control = TextEditingController(text: widget.inicial?.toString() ?? '');
  String? _error;

  @override
  void dispose() {
    _control.dispose();
    super.dispose();
  }

  void _listo() {
    final n = int.tryParse(_control.text.trim());
    if (n == null) {
      setState(() => _error = 'Escribí un número entero');
      return;
    }
    if (n < widget.minimo || (widget.maximo != null && n > widget.maximo!)) {
      setState(
        () => _error = widget.maximo == null
            ? 'Tiene que ser ${widget.minimo} o más'
            : 'Tiene que ser de ${widget.minimo} a ${widget.maximo}',
      );
      return;
    }
    Navigator.pop(context, n);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.titulo),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (widget.ayuda != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: Text(widget.ayuda!)),
          TextField(
            key: const ValueKey('campo_cantidad'),
            controller: _control,
            autofocus: true,
            keyboardType: TextInputType.number,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
            style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w700),
            decoration: InputDecoration(labelText: 'Cantidad', errorText: _error),
            onSubmitted: (_) => _listo(),
          ),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancelar')),
        FilledButton(onPressed: _listo, child: Text(widget.boton)),
      ],
    );
  }
}

/// Pide un texto (el nombre de un depósito).
Future<String?> pedirTexto(
  BuildContext context, {
  required String titulo,
  required String etiqueta,
  String inicial = '',
  String boton = 'Guardar',
  int largo = 60,
}) {
  return showDialog<String>(
    context: context,
    builder: (c) => _DialogoTexto(titulo: titulo, etiqueta: etiqueta, inicial: inicial, boton: boton, largo: largo),
  );
}

/// El campo vive en un State: el controlador se libera cuando el diálogo
/// terminó de cerrarse, no antes (cerrar tiene animación, y mientras tanto
/// el campo sigue dibujándose).
class _DialogoTexto extends StatefulWidget {
  const _DialogoTexto({
    required this.titulo,
    required this.etiqueta,
    required this.inicial,
    required this.boton,
    required this.largo,
  });
  final String titulo;
  final String etiqueta;
  final String inicial;
  final String boton;
  final int largo;

  @override
  State<_DialogoTexto> createState() => _DialogoTextoState();
}

class _DialogoTextoState extends State<_DialogoTexto> {
  late final _control = TextEditingController(text: widget.inicial);

  @override
  void dispose() {
    _control.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.titulo),
    content: TextField(
      key: const ValueKey('campo_texto'),
      controller: _control,
      autofocus: true,
      maxLength: widget.largo,
      textCapitalization: TextCapitalization.sentences,
      decoration: InputDecoration(labelText: widget.etiqueta),
      onSubmitted: (v) => Navigator.pop(context, v.trim()),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancelar')),
      FilledButton(onPressed: () => Navigator.pop(context, _control.text.trim()), child: Text(widget.boton)),
    ],
  );
}

class EstadoVacio extends StatelessWidget {
  const EstadoVacio({super.key, required this.icono, required this.titulo, this.texto, this.accion});
  final IconData icono;
  final String titulo;
  final String? texto;
  final Widget? accion;

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icono, size: 56, color: esquema.primary),
            const SizedBox(height: 16),
            Text(titulo, textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleLarge),
            if (texto != null) ...[
              const SizedBox(height: 8),
              Text(
                texto!,
                textAlign: TextAlign.center,
                style: TextStyle(color: esquema.onSurfaceVariant),
              ),
            ],
            if (accion != null) ...[const SizedBox(height: 20), accion!],
          ],
        ),
      ),
    );
  }
}

class ErrorConReintento extends StatelessWidget {
  const ErrorConReintento({super.key, required this.mensaje, required this.reintentar});
  final String mensaje;
  final VoidCallback reintentar;

  @override
  Widget build(BuildContext context) => EstadoVacio(
    icono: Icons.wifi_off_rounded,
    titulo: 'No se pudo cargar',
    texto: mensaje,
    accion: FilledButton.icon(onPressed: reintentar, icon: const Icon(Icons.refresh), label: const Text('Reintentar')),
  );
}

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../formato.dart';
import '../widgets/comunes.dart';

/// Cuántos trae una búsqueda sin pedir más (lo que contesta la PC por defecto).
const _maximoResultados = 200;

/// Abre la pantalla para elegir un producto; null si volvió sin elegir.
Future<Producto?> elegirProducto(BuildContext context, String titulo) => Navigator.of(context)
    .push<Producto>(MaterialPageRoute(builder: (_) => PantallaElegirProducto(titulo: titulo)));

/// Buscar o escanear un producto para hacerle algo (una oferta, su alerta, una
/// fecha de vencimiento). Acá no se cambia nada. Un código exacto (el del
/// escáner) se elige solo; con un nombre se muestra la lista aunque haya uno
/// solo, que lo elija Leo.
class PantallaElegirProducto extends StatefulWidget {
  const PantallaElegirProducto({super.key, required this.titulo});
  final String titulo;

  @override
  State<PantallaElegirProducto> createState() => _PantallaElegirProductoState();
}

class _PantallaElegirProductoState extends State<PantallaElegirProducto> {
  final _busqueda = TextEditingController();
  List<Producto> _resultados = const [];
  bool _buscando = false;
  String? _error;

  /// Lo último que se buscó, si no trajo nada.
  String? _nada;

  @override
  void dispose() {
    _busqueda.dispose();
    super.dispose();
  }

  Future<void> _buscar(String texto) async {
    if (texto.isEmpty || _buscando) return;
    setState(() {
      _buscando = true;
      _error = null;
    });
    try {
      final r = await context.read<SesionEstado>().api.productos(q: texto);
      if (!mounted) return;
      final exacto = r.where((p) => p.codigo == texto).firstOrNull;
      if (exacto != null) {
        Navigator.pop(context, exacto);
        return;
      }
      setState(() {
        _resultados = r;
        _nada = r.isEmpty ? texto : null;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    } finally {
      if (mounted) setState(() => _buscando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(widget.titulo)),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
          child: CampoCodigo(controller: _busqueda, alEnviar: _buscar, autofocus: true),
        ),
        if (_buscando) const LinearProgressIndicator(),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: Aviso(texto: _error!, color: t.colorScheme.error, icono: Icons.wifi_off_rounded),
          ),
        if (_resultados.length >= _maximoResultados)
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 4, 16, 4),
            child: Text('Se muestran los primeros $_maximoResultados: escribí algo más del nombre.'),
          ),
        Expanded(
          child: _nada != null
              ? EstadoVacio(icono: Icons.search_off_rounded, titulo: 'No hay ningún producto con «$_nada».')
              : ListView.builder(
                  padding: const EdgeInsets.only(bottom: 16),
                  itemCount: _resultados.length,
                  itemBuilder: (context, i) {
                    final p = _resultados[i];
                    return ListTile(
                      title: Text(p.nombre),
                      // hay varios códigos con el mismo nombre: el código es lo que los distingue
                      subtitle: Text('${p.codigo} · ${moneda(p.precioEfectivo)}'),
                      trailing: PastillaStock(producto: p),
                      onTap: () => Navigator.pop(context, p),
                    );
                  },
                ),
        ),
      ]),
    );
  }
}

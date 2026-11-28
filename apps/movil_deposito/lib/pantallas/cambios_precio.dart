import 'package:flutter/material.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';

/// Los cambios de precio de los últimos 30 días, del más nuevo al más viejo.
class PantallaCambiosPrecio extends StatefulWidget {
  const PantallaCambiosPrecio({super.key});

  @override
  State<PantallaCambiosPrecio> createState() => _PantallaCambiosPrecioState();
}

class _PantallaCambiosPrecioState extends State<PantallaCambiosPrecio> {
  final _q = TextEditingController();
  List<CambioPrecio>? _lista;
  String? _error;
  bool _hayMas = false;
  bool _cargandoMas = false;
  int _pedido = 0;
  static const _pagina = 100;

  ClienteDeposito get _api => context.read<SesionEstado>().api;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    final n = ++_pedido;
    try {
      final l = await _api.historialPrecios(limite: _pagina, q: _q.text.trim());
      if (mounted && n == _pedido) {
        setState(() {
          _lista = l;
          _error = null;
          _hayMas = l.length == _pagina;
        });
      }
    } on ApiError catch (e) {
      if (mounted && n == _pedido) setState(() => _error = e.mensaje);
    }
  }

  Future<void> _masViejos() async {
    final lista = _lista;
    if (lista == null || lista.isEmpty || _cargandoMas) return;
    setState(() => _cargandoMas = true);
    try {
      final l = await _api.historialPrecios(limite: _pagina, antesDe: lista.last.id, q: _q.text.trim());
      if (mounted) {
        setState(() {
          _lista = [...lista, ...l];
          _hayMas = l.length == _pagina;
        });
      }
    } on ApiError catch (e) {
      if (mounted) mostrarMensaje(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _cargandoMas = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final lista = _lista;
    return Scaffold(
      appBar: AppBar(title: const Text('Cambios de precio')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: TextField(
              controller: _q,
              decoration: const InputDecoration(labelText: 'Buscar producto', prefixIcon: Icon(Icons.search)),
              onChanged: (_) => _cargar(),
            ),
          ),
          Expanded(
            child: lista == null
                ? (_error != null
                      ? ErrorConReintento(mensaje: _error!, reintentar: _cargar)
                      : const Center(child: CircularProgressIndicator()))
                : lista.isEmpty
                ? const EstadoVacio(
                    icono: Icons.sell_outlined,
                    titulo: 'Sin cambios de precio',
                    texto: 'Cuando Leo cambie un precio, te aparece un aviso arriba y queda acá 30 días.',
                  )
                : RefreshIndicator(
                    onRefresh: _cargar,
                    child: ListView.separated(
                      itemCount: lista.length + (_hayMas ? 1 : 0),
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (_, i) {
                        if (i == lista.length) {
                          return Padding(
                            padding: const EdgeInsets.all(16),
                            child: OutlinedButton(
                              onPressed: _cargandoMas ? null : _masViejos,
                              child: const Text('Ver más viejos'),
                            ),
                          );
                        }
                        return FilaCambio(cambio: lista[i]);
                      },
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

class FilaCambio extends StatelessWidget {
  const FilaCambio({super.key, required this.cambio});
  final CambioPrecio cambio;

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final estado = ColoresEstado.de(context);
    final c = cambio;
    final color = c.subio ? estado.peligro : estado.ok;
    final porcentaje = c.porcentaje == null ? '' : ' ${numero(c.porcentaje!.abs())} %';
    return ListTile(
      leading: Icon(c.subio ? Icons.arrow_upward_rounded : Icons.arrow_downward_rounded, color: color, size: 30),
      title: Text(c.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
      subtitle: Text(
        '${moneda(c.antes)} → ${moneda(c.despues)} · ${fechaHora(c.fechaHora)}\nCódigo ${c.codigo}',
        style: TextStyle(color: esquema.onSurfaceVariant),
      ),
      isThreeLine: true,
      trailing: Text(
        c.subio ? 'Subió$porcentaje' : 'Bajó$porcentaje',
        style: TextStyle(color: color, fontWeight: FontWeight.w700),
      ),
    );
  }
}

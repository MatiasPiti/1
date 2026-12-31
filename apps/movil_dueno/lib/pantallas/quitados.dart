import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../formato.dart';
import '../widgets/comunes.dart';

const _que = 'lo que se quitó del carrito';

/// Cuántas líneas trae (las últimas).
const _maximo = 200;

/// Lo que el cajero sacó del ticket antes de cobrar (la pestaña Auditoría del
/// Panel). Es un registro: se mira y nada más.
class PantallaQuitados extends StatefulWidget {
  const PantallaQuitados({super.key});

  @override
  State<PantallaQuitados> createState() => _PantallaQuitadosState();
}

class _PantallaQuitadosState extends State<PantallaQuitados> {
  LineasEliminadas? _datos;
  ApiError? _error;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    try {
      final d = await context.read<SesionEstado>().api.lineasEliminadas(limite: _maximo);
      if (mounted) {
        setState(() {
          _datos = d;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _datos;
    return Scaffold(
      appBar: AppBar(title: const Text('Quitado del carrito')),
      body: _error != null
          ? ErrorDePantalla(error: _error!, que: _que, reintentar: _cargar)
          : d == null
              ? const Center(child: CircularProgressIndicator())
              : RefreshIndicator(onRefresh: _cargar, child: _cuerpo(d)),
    );
  }

  Widget _cuerpo(LineasEliminadas d) => ListView.builder(
        padding: const EdgeInsets.only(bottom: 24),
        itemCount: 1 + d.lista.length,
        itemBuilder: (_, i) => i == 0 ? _resumen(d) : _linea(d.lista[i - 1]),
      );

  Widget _resumen(LineasEliminadas d) {
    final t = Theme.of(context);
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Hoy', style: gris),
              Text(
                  switch (d.lineasHoy) {
                    0 => 'No se quitó nada',
                    1 => '1 línea · ${moneda(d.importeHoy)}',
                    final n => '${numero(n)} líneas · ${moneda(d.importeHoy)}',
                  },
                  key: const Key('quitado_hoy'),
                  style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              Text(
                  'Son productos que el cajero sacó del ticket antes de cobrar: puede ser un error al escanear o un '
                  'cliente que se arrepintió.',
                  style: gris),
            ]),
          ),
        ),
        if (d.lista.isNotEmpty)
          Seccion(d.total > d.lista.length
              ? 'Las últimas ${numero(d.lista.length)} de ${numero(d.total)}'
              : 'Todas (${numero(d.total)})'),
      ]),
    );
  }

  Widget _linea(LineaEliminada l) => ListTile(
        title: Text(l.nombre),
        subtitle: Text([
          fechaHora(l.fechaHora),
          l.codigo,
          if (l.usuario.isNotEmpty) l.usuario,
          // las del pendrive entran al conciliar la caja de emergencia
          if (l.origen.isNotEmpty && l.origen != 'MAESTRO') 'pendrive de emergencia',
        ].join(' · ')),
        trailing: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Text(moneda(l.subtotal), style: const TextStyle(fontWeight: FontWeight.w700)),
            if (l.cantidad != 1)
              Text('${numero(l.cantidad)} × ${moneda(l.precioUnitario)}', style: Theme.of(context).textTheme.bodySmall),
          ],
        ),
      );
}

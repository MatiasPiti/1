import 'package:flutter/material.dart';
import 'package:otter_comun/modelos_deposito.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../estado.dart';
import '../formato.dart';
import '../widgets/comunes.dart';

/// Lo que dice la pantalla cuando la PC del local todavía no tiene lo de los depósitos.
const textoPcSinDepositos = 'La PC del local todavía no tiene lo de los depósitos: hay que correr el Actualizador ahí.';

/// Los depósitos que maneja el empleado desde su celular (app "Otter
/// Depósito"). Leo solo los mira: qué hay en cada uno y lo último que pasó.
/// Lo que hay en un depósito NO es el stock de la Caja: llega al local cuando
/// el empleado lo pasa.
class PantallaDepositosLeo extends StatefulWidget {
  const PantallaDepositosLeo({super.key});

  @override
  State<PantallaDepositosLeo> createState() => _PantallaDepositosLeoState();
}

class _PantallaDepositosLeoState extends State<PantallaDepositosLeo> {
  List<Deposito>? _lista;
  List<MovimientoDeposito> _movimientos = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    final api = context.read<SesionEstado>().api;
    try {
      final lista = await api.depositos();
      final movimientos = await api.movimientosDepositos(limite: 30);
      if (mounted) {
        setState(() {
          _lista = lista;
          _movimientos = movimientos;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() => _error = e.pcVieja || e.codigo == 'base_desactualizada' ? textoPcSinDepositos : e.mensaje);
    }
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final lista = _lista;
    final Widget cuerpo;
    if (lista == null && _error != null) {
      cuerpo = ErrorConReintento(mensaje: _error!, reintentar: _cargar);
    } else if (lista == null) {
      cuerpo = const Center(child: CircularProgressIndicator());
    } else {
      cuerpo = RefreshIndicator(
        onRefresh: _cargar,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            Text(
              'Los maneja el empleado desde su celular. Lo que hay acá no es el stock de la Caja: llega al '
              'local cuando él lo pasa.',
              style: TextStyle(color: esquema.onSurfaceVariant),
            ),
            const SizedBox(height: 12),
            if (lista.isEmpty)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 24),
                child: Text(
                  'Todavía no hay depósitos: los crea el empleado desde su celular.',
                  textAlign: TextAlign.center,
                ),
              ),
            for (final d in lista)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Card(
                  child: ListTile(
                    leading: Icon(Icons.warehouse_rounded, color: esquema.primary),
                    title: Text(d.nombre, style: const TextStyle(fontWeight: FontWeight.w700)),
                    subtitle: Text(
                      d.productos == 0
                          ? 'Vacío'
                          : '${numero(d.unidades)} unidades · ${numero(d.productosConStock)} productos',
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () =>
                        Navigator.of(context)
                            .push(MaterialPageRoute(builder: (_) => _PantallaDepositoLeo(deposito: d))),
                  ),
                ),
              ),
            if (_movimientos.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text('Lo último que pasó', style: Theme.of(context).textTheme.titleMedium),
              for (final m in _movimientos)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(m.nombre ?? m.descripcion),
                  subtitle: Text('${m.nombre == null ? '' : '${m.descripcion} · '}${fechaHora(m.fechaHora)}'),
                ),
            ],
          ],
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Depósitos')),
      body: cuerpo,
    );
  }
}

class _PantallaDepositoLeo extends StatefulWidget {
  const _PantallaDepositoLeo({required this.deposito});
  final Deposito deposito;

  @override
  State<_PantallaDepositoLeo> createState() => _PantallaDepositoLeoState();
}

class _PantallaDepositoLeoState extends State<_PantallaDepositoLeo> {
  DepositoConLista? _datos;
  String? _error;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    try {
      final datos = await context.read<SesionEstado>().api.deposito(widget.deposito.id);
      if (mounted) {
        setState(() {
          _datos = datos;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final datos = _datos;
    return Scaffold(
      appBar: AppBar(title: Text(widget.deposito.nombre)),
      body: datos == null
          ? (_error != null
                ? ErrorConReintento(mensaje: _error!, reintentar: _cargar)
                : const Center(child: CircularProgressIndicator()))
          : RefreshIndicator(
              onRefresh: _cargar,
              child: ListView(
                children: [
                  for (final p in datos.lista)
                    ListTile(
                      title: Text(p.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text('Código ${p.codigo} · en el local: ${numero(p.stockLocal)}'),
                      trailing: Text(
                        numero(p.cantidad),
                        style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: esquema.primary),
                      ),
                    ),
                  if (datos.lista.isEmpty)
                    const Padding(padding: EdgeInsets.all(24), child: Text('Este depósito está vacío.')),
                ],
              ),
            ),
    );
  }
}

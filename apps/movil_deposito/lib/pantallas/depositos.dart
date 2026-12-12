import 'package:flutter/material.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';
import 'cambios_precio.dart';
import 'deposito.dart';
import 'precios.dart';
import 'vencimientos.dart';

/// Lo primero que se ve al entrar: a qué depósito se va a trabajar.
class PantallaDepositos extends StatefulWidget {
  const PantallaDepositos({super.key});

  @override
  State<PantallaDepositos> createState() => _PantallaDepositosState();
}

class _PantallaDepositosState extends State<PantallaDepositos> {
  List<Deposito>? _lista;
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
      if (mounted) {
        setState(() {
          _lista = lista;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  Future<void> _crear() async {
    final nombre = await pedirTexto(
      context,
      titulo: 'Nuevo depósito',
      etiqueta: 'Nombre (por ejemplo, "Galpón Norte")',
      boton: 'Crear',
    );
    if (nombre == null || nombre.isEmpty || !mounted) return;
    final api = context.read<SesionEstado>().api;
    final hecho = await conReintento(context, (op) => api.crearDeposito(nombre, operacion: op));
    if (hecho == null || !mounted) return;
    mostrarMensaje(context, 'Depósito «${hecho.nombre}» creado');
    await _cargar();
  }

  Future<void> _renombrar(Deposito d) async {
    final nombre = await pedirTexto(context, titulo: 'Cambiar el nombre', etiqueta: 'Nombre', inicial: d.nombre);
    if (nombre == null || nombre.isEmpty || nombre == d.nombre || !mounted) return;
    final api = context.read<SesionEstado>().api;
    final hecho = await conReintento(context, (op) => api.renombrarDeposito(d.id, nombre, operacion: op));
    if (hecho != null && mounted) await _cargar();
  }

  Future<void> _eliminar(Deposito d) async {
    if (d.unidades > 0) {
      // La PC tampoco lo deja: así se explica antes de preguntar.
      mostrarMensaje(
        context,
        '«${d.nombre}» todavía tiene ${numero(d.unidades)} unidades: pasalas a otro depósito o al local antes de eliminarlo.',
        error: true,
      );
      return;
    }
    final si = await confirmar(
      context,
      titulo: 'Eliminar «${d.nombre}»',
      mensaje: 'El depósito deja de aparecer. Lo que pasó en él queda en el historial.',
      si: 'Eliminar',
      peligro: true,
    );
    if (!si || !mounted) return;
    final api = context.read<SesionEstado>().api;
    final hecho = await conReintento(context, (op) => api.eliminarDeposito(d.id, operacion: op));
    if (hecho != null && mounted) await _cargar();
  }

  void _entrar(Deposito d) {
    context.read<AjustesEstado>().recordarDeposito(d.id);
    Navigator.of(context)
        .push(
          MaterialPageRoute(
            builder: (_) => PantallaDeposito(depositoId: d.id, nombreInicial: d.nombre),
          ),
        )
        .then((_) => _cargar());
  }

  @override
  Widget build(BuildContext context) {
    final sesion = context.watch<SesionEstado>();
    final ultimo = context.select<AjustesEstado, int?>((a) => a.ultimoDeposito);
    final lista = _lista;
    final Widget cuerpo;
    if (lista == null && _error != null) {
      cuerpo = ErrorConReintento(mensaje: _error!, reintentar: _cargar);
    } else if (lista == null) {
      cuerpo = const Center(child: CircularProgressIndicator());
    } else if (lista.isEmpty) {
      cuerpo = EstadoVacio(
        icono: Icons.warehouse_outlined,
        titulo: 'Todavía no hay depósitos',
        texto: 'Creá el primero con el nombre que le dicen en el negocio.',
        accion: FilledButton.icon(onPressed: _crear, icon: const Icon(Icons.add), label: const Text('Nuevo depósito')),
      );
    } else {
      cuerpo = RefreshIndicator(
        onRefresh: () {
          context.read<AvisosVencimiento>().revisar();
          return _cargar();
        },
        child: ListView.separated(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
          itemCount: lista.length,
          separatorBuilder: (_, _) => const SizedBox(height: 10),
          itemBuilder: (_, i) => _TarjetaDeposito(
            deposito: lista[i],
            ultimo: lista[i].id == ultimo,
            alTocar: () => _entrar(lista[i]),
            alRenombrar: () => _renombrar(lista[i]),
            alEliminar: () => _eliminar(lista[i]),
          ),
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('¿A qué depósito entrás?'),
            if (sesion.nombreLocal.isNotEmpty)
              Text(
                sesion.nombreLocal,
                style: TextStyle(fontSize: 13, color: Theme.of(context).colorScheme.onSurfaceVariant),
              ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Cambios de precio',
            icon: const Icon(Icons.sell_outlined),
            onPressed: () =>
                Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaCambiosPrecio())),
          ),
          PopupMenuButton<String>(
            onSelected: (v) async {
              final ajustes = context.read<AjustesEstado>();
              if (v == 'tema') {
                await ajustes.cambiarTema(ajustes.modoTema == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark);
              } else if (v == 'salir') {
                final si = await confirmar(
                  context,
                  titulo: 'Cerrar sesión',
                  mensaje: 'Para volver a entrar vas a necesitar el PIN.',
                  si: 'Cerrar',
                );
                if (si && context.mounted) await context.read<SesionEstado>().cerrarSesion();
              }
            },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'tema', child: Text('Cambiar claro / oscuro')),
              PopupMenuItem(value: 'salir', child: Text('Cerrar sesión')),
            ],
          ),
        ],
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // A la vista y no escondido en un menú: es lo que más se va a usar
          // fuera de cargar mercadería ("¿a cuánto está esto?").
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
            child: OutlinedButton.icon(
              key: const Key('boton_precios'),
              style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52)),
              onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaPrecios())),
              icon: const Icon(Icons.price_check),
              label: const Text('Consultar precios', style: TextStyle(fontSize: 17)),
            ),
          ),
          const Padding(padding: EdgeInsets.fromLTRB(16, 4, 16, 4), child: _BotonVencimientos()),
          Expanded(child: cuerpo),
        ],
      ),
      floatingActionButton: (lista?.isNotEmpty ?? false)
          ? FloatingActionButton.extended(
              key: const Key('boton_nuevo_deposito'),
              onPressed: _crear,
              icon: const Icon(Icons.add),
              label: const Text('Nuevo depósito'),
            )
          : null,
    );
  }
}

/// "Vencimientos", con lo que hay para mirar a la vista mientras siga sin
/// resolverse (el cartel de arriba sale una sola vez; esto queda).
class _BotonVencimientos extends StatelessWidget {
  const _BotonVencimientos();

  @override
  Widget build(BuildContext context) {
    final vista = context.select<AvisosVencimiento, VistaVencimientos?>((a) => a.ultima);
    final estado = ColoresEstado.de(context);
    final vencidos = vista?.vencidos ?? 0;
    final porVencer = vista?.porVencer ?? 0;
    final color = vencidos > 0
        ? estado.peligro
        : porVencer > 0
        ? estado.aviso
        : null;
    final partes = [
      if (vencidos > 0) vencidos == 1 ? '1 vencido' : '${numero(vencidos)} vencidos',
      if (porVencer > 0) '${numero(porVencer)} por vencer',
    ];
    return OutlinedButton.icon(
      key: const Key('boton_vencimientos'),
      style: OutlinedButton.styleFrom(
        minimumSize: const Size.fromHeight(52),
        foregroundColor: color,
        side: color == null ? null : BorderSide(color: color, width: 2),
      ),
      onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaVencimientos())),
      icon: Icon(vencidos > 0 ? Icons.event_busy : Icons.event_note),
      label: Text(
        partes.isEmpty ? 'Vencimientos' : 'Vencimientos · ${partes.join(' · ')}',
        style: const TextStyle(fontSize: 17),
      ),
    );
  }
}

class _TarjetaDeposito extends StatelessWidget {
  const _TarjetaDeposito({
    required this.deposito,
    required this.ultimo,
    required this.alTocar,
    required this.alRenombrar,
    required this.alEliminar,
  });
  final Deposito deposito;
  final bool ultimo;
  final VoidCallback alTocar;
  final VoidCallback alRenombrar;
  final VoidCallback alEliminar;

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: alTocar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 14, 4, 14),
          child: Row(
            children: [
              CircleAvatar(
                radius: 26,
                backgroundColor: esquema.primary.withValues(alpha: 0.15),
                child: Icon(Icons.warehouse_rounded, color: esquema.primary, size: 28),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(deposito.nombre, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w700)),
                    const SizedBox(height: 2),
                    Text(
                      deposito.productos == 0
                          ? 'Vacío'
                          : '${numero(deposito.unidades)} unidades · ${numero(deposito.productosConStock)} productos',
                      style: TextStyle(color: esquema.onSurfaceVariant),
                    ),
                    if (ultimo)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          'El último en el que entraste',
                          style: TextStyle(fontSize: 12, color: esquema.primary),
                        ),
                      ),
                  ],
                ),
              ),
              PopupMenuButton<String>(
                tooltip: 'Más',
                onSelected: (v) => v == 'renombrar' ? alRenombrar() : alEliminar(),
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'renombrar', child: Text('Cambiar el nombre')),
                  PopupMenuItem(value: 'eliminar', child: Text('Eliminar')),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

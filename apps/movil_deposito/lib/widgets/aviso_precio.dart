import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../estado.dart';

/// Cuánto queda a la vista cada aviso si nadie lo toca.
const duracionAviso = Duration(seconds: 10);

/// La capa de los avisos (de precio y de vencimiento): va ARRIBA de todas las
/// pantallas (en el `builder` de MaterialApp), así el cartel aparece esté
/// donde esté el empleado. Vibra al aparecer; tocarlo abre la lista. Si hay
/// de los dos, primero los de precio (son de a uno y se van solos) y después
/// el de vencimientos.
class CapaAvisos extends StatefulWidget {
  const CapaAvisos({super.key, required this.child, required this.abrirHistorial, required this.abrirVencimientos});
  final Widget child;
  final VoidCallback abrirHistorial;
  final VoidCallback abrirVencimientos;

  @override
  State<CapaAvisos> createState() => _CapaAvisosState();
}

class _CapaAvisosState extends State<CapaAvisos> {
  Object? _mostrado;
  Timer? _timer;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _seMuestra(Object? aviso, AvisosPrecio avisos, AvisosVencimiento vencimientos) {
    if (identical(aviso, _mostrado)) return;
    _mostrado = aviso;
    _timer?.cancel();
    if (aviso == null) return;
    HapticFeedback.heavyImpact();
    SystemSound.play(SystemSoundType.alert);
    _timer = Timer(duracionAviso, () {
      if (!mounted) return;
      if (identical(avisos.actual, aviso)) {
        avisos.descartar();
      } else if (identical(vencimientos.actual, aviso)) {
        vencimientos.descartar();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final avisos = context.watch<AvisosPrecio>();
    final vencimientos = context.watch<AvisosVencimiento>();
    final Object? aviso = avisos.actual ?? vencimientos.actual;
    WidgetsBinding.instance.addPostFrameCallback((_) => _seMuestra(aviso, avisos, vencimientos));
    return Stack(
      fit: StackFit.expand,
      children: [
        widget.child,
        Positioned(
          left: 12,
          right: 12,
          top: 0,
          child: SafeArea(
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 250),
              transitionBuilder: (child, anim) => SlideTransition(
                position: Tween(begin: const Offset(0, -1.2), end: Offset.zero).animate(anim),
                child: child,
              ),
              child: switch (aviso) {
                Aviso() => Dismissible(
                  key: ObjectKey(aviso),
                  direction: DismissDirection.up,
                  onDismissed: (_) => avisos.descartar(),
                  child: TarjetaAviso(
                    aviso: aviso,
                    pendientes: avisos.cola.length - 1 + (vencimientos.actual == null ? 0 : 1),
                    alTocar: () {
                      avisos.descartarTodos();
                      widget.abrirHistorial();
                    },
                    alCerrar: avisos.descartar,
                  ),
                ),
                AvisoVencimiento() => Dismissible(
                  key: ObjectKey(aviso),
                  direction: DismissDirection.up,
                  onDismissed: (_) => vencimientos.descartar(),
                  child: TarjetaVencimientos(
                    aviso: aviso,
                    alTocar: () {
                      vencimientos.descartar();
                      widget.abrirVencimientos();
                    },
                    alCerrar: vencimientos.descartar,
                  ),
                ),
                _ => const SizedBox.shrink(),
              },
            ),
          ),
        ),
      ],
    );
  }
}

class TarjetaAviso extends StatelessWidget {
  const TarjetaAviso({
    super.key,
    required this.aviso,
    required this.pendientes,
    required this.alTocar,
    required this.alCerrar,
  });
  final Aviso aviso;

  /// Cuántos avisos más hay detrás de este.
  final int pendientes;
  final VoidCallback alTocar;
  final VoidCallback alCerrar;

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final estado = ColoresEstado.de(context);
    final cambio = aviso.cambio;
    final Widget cuerpo;
    if (cambio != null) {
      final color = cambio.subio ? estado.peligro : estado.ok;
      final porcentaje = cambio.porcentaje == null ? '' : ' ${numero(cambio.porcentaje!.abs())} %';
      cuerpo = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('Cambió un precio', style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant)),
          const SizedBox(height: 2),
          Text(
            cambio.nombre,
            key: const ValueKey('aviso_producto'),
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text(
            '${moneda(cambio.antes)}  →  ${moneda(cambio.despues)}',
            key: const ValueKey('aviso_precios'),
            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Row(
            children: [
              Icon(cambio.subio ? Icons.arrow_upward_rounded : Icons.arrow_downward_rounded, color: color, size: 20),
              const SizedBox(width: 4),
              Text(
                cambio.subio ? 'Subió$porcentaje' : 'Bajó$porcentaje',
                key: const ValueKey('aviso_direccion'),
                style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: 16),
              ),
              const SizedBox(width: 10),
              Flexible(
                child: Text(
                  'Código ${cambio.codigo}',
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
                ),
              ),
            ],
          ),
        ],
      );
    } else {
      final titulo = aviso.mientrasNoEstabas
          ? 'Mientras no estabas cambiaron ${numero(aviso.total)} precios'
          : 'Cambiaron ${numero(aviso.total)} precios';
      cuerpo = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            titulo,
            key: const ValueKey('aviso_resumen'),
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 6),
          // Wrap y no Row: en un celular angosto, "bajaron" pasa abajo en vez de cortarse.
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Icon(Icons.arrow_upward_rounded, color: estado.peligro, size: 20),
              Text(
                ' ${numero(aviso.subieron)} subieron',
                style: TextStyle(color: estado.peligro, fontWeight: FontWeight.w700),
              ),
              const SizedBox(width: 14),
              Icon(Icons.arrow_downward_rounded, color: estado.ok, size: 20),
              Text(
                ' ${numero(aviso.bajaron)} bajaron',
                style: TextStyle(color: estado.ok, fontWeight: FontWeight.w700),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text('Tocá para ver la lista', style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant)),
        ],
      );
    }
    return Material(
      key: const ValueKey('aviso_precio'),
      elevation: 8,
      color: esquema.surfaceContainerHighest,
      borderRadius: BorderRadius.circular(18),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: alTocar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 4, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.only(top: 4, right: 12),
                child: Icon(Icons.sell_rounded, color: esquema.primary, size: 28),
              ),
              Expanded(child: cuerpo),
              Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  // Sin tooltip: esta capa va ARRIBA del Navigator, donde no hay Overlay, y
                  // el tooltip lo necesita (saldría un recuadro de error en vez del aviso).
                  Semantics(
                    label: 'Cerrar el aviso',
                    button: true,
                    child: IconButton(
                      key: const ValueKey('cerrar_aviso'),
                      onPressed: alCerrar,
                      icon: const Icon(Icons.close),
                    ),
                  ),
                  if (pendientes > 0)
                    Text('+$pendientes', style: TextStyle(fontSize: 12, color: esquema.onSurfaceVariant)),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// El aviso de vencimientos: uno solo con el producto y cuándo vence, o varios
/// contados ("2 vencidos y 3 por vencer"). Tocarlo abre la lista.
class TarjetaVencimientos extends StatelessWidget {
  const TarjetaVencimientos({super.key, required this.aviso, required this.alTocar, required this.alCerrar});
  final AvisoVencimiento aviso;
  final VoidCallback alTocar;
  final VoidCallback alCerrar;

  static String _dias(int d) => switch (d) {
    < -1 => 'Venció hace ${-d} días',
    -1 => 'Venció ayer',
    0 => 'Vence hoy',
    1 => 'Vence mañana',
    _ => 'Vence en $d días',
  };

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final estado = ColoresEstado.de(context);
    final uno = aviso.uno;
    final color = aviso.vencidos > 0 ? estado.peligro : estado.aviso;
    final Widget cuerpo;
    if (uno != null) {
      final detalle = [
        if (uno.cantidad != null) '${numero(uno.cantidad!)} u.',
        uno.deposito ?? 'En el local',
      ].join(' · ');
      cuerpo = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            _dias(uno.diasRestantes),
            key: const ValueKey('aviso_vence_cuando'),
            style: TextStyle(fontSize: 15, color: color, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 2),
          Text(
            uno.nombre,
            key: const ValueKey('aviso_vence_producto'),
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 2),
          Text(detalle, style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant)),
        ],
      );
    } else {
      final partes = [
        if (aviso.vencidos > 0) aviso.vencidos == 1 ? '1 vencido' : '${numero(aviso.vencidos)} vencidos',
        if (aviso.porVencer > 0) '${numero(aviso.porVencer)} por vencer',
      ];
      cuerpo = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            'Vencimientos: ${partes.join(' y ')}',
            key: const ValueKey('aviso_vence_resumen'),
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text(
            'Avisa ${aviso.diasAviso} días antes · Tocá para ver la lista',
            style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
          ),
        ],
      );
    }
    return Material(
      key: const ValueKey('aviso_vencimiento'),
      elevation: 8,
      color: esquema.surfaceContainerHighest,
      borderRadius: BorderRadius.circular(18),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: alTocar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 4, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.only(top: 4, right: 12),
                child: Icon(aviso.vencidos > 0 ? Icons.event_busy : Icons.event, color: color, size: 28),
              ),
              Expanded(child: cuerpo),
              // Sin tooltip, por lo mismo que en el aviso de precio (no hay Overlay acá).
              Semantics(
                label: 'Cerrar el aviso',
                button: true,
                child: IconButton(
                  key: const ValueKey('cerrar_aviso_vencimiento'),
                  onPressed: alCerrar,
                  icon: const Icon(Icons.close),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

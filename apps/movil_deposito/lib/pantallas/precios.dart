import 'package:flutter/material.dart';
import 'package:otter_comun/escaner.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';

const _nombreApp = 'Otter Depósito';

/// El precio como lo ve el empleado. Un producto con precio 0 existe (la
/// reimportación trae algunos así): "$ 0" se leería como que es gratis.
String textoPrecio(double precio) => precio > 0 ? moneda(precio) : 'Sin precio';

/// Consultar precios: buscar por nombre o código, o escanear, y ver el precio
/// de venta. Es solo para mirar: desde acá no se carga ni se mueve nada, así
/// el empleado puede escanear cualquier cosa sin miedo a sumarla a un depósito.
class PantallaPrecios extends StatefulWidget {
  const PantallaPrecios({super.key});

  @override
  State<PantallaPrecios> createState() => _PantallaPreciosState();
}

class _PantallaPreciosState extends State<PantallaPrecios> {
  final _q = TextEditingController();
  List<ProductoCatalogo> _resultados = const [];
  String? _error;
  int _pedido = 0;

  ClienteDeposito get _api => context.read<SesionEstado>().api;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _buscar(String texto) async {
    final n = ++_pedido;
    if (texto.trim().length < 2) {
      setState(() {
        _resultados = const [];
        _error = null;
      });
      return;
    }
    try {
      final r = await _api.buscar(texto.trim());
      if (mounted && n == _pedido) {
        setState(() {
          _resultados = r;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted && n == _pedido) setState(() => _error = e.mensaje);
    }
  }

  /// Enter en el campo: si lo escrito es un código, se abre ese producto
  /// (también uno dado de baja, que la búsqueda no trae).
  void _alConfirmar(String texto) {
    final t = texto.trim();
    if (t.isEmpty) return;
    for (final p in _resultados) {
      if (p.codigo == t) {
        _ver(t);
        return;
      }
    }
    if (RegExp(r'^\d+$').hasMatch(t)) _ver(t);
  }

  Future<void> _escanear() async {
    final codigo = await escanearCodigo(context, nombreApp: _nombreApp);
    if (codigo == null || !mounted) return;
    await _ver(codigo, desdeEscaner: true);
  }

  Future<void> _ver(String codigo, {bool desdeEscaner = false}) async {
    StockProducto s;
    try {
      s = await _api.producto(codigo);
    } on ApiError catch (e) {
      if (!mounted) return;
      final texto = e.codigo == 'no_existe' ? 'El código $codigo no está en el sistema.' : e.mensaje;
      if (!e.sesionVencida) mostrarMensaje(context, texto, error: true);
      return;
    }
    if (!mounted) return;
    final otro = await mostrarProducto(context, s, escanearOtro: desdeEscaner);
    if (otro && mounted) await _escanear();
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final escribio = _q.text.trim().length >= 2;
    // Los carteles se pueden desplazar: con el teclado abierto, en un celular
    // chico, no entran.
    final Widget cuerpo;
    if (_error != null) {
      cuerpo = SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Text(_error!, style: TextStyle(color: esquema.error)),
      );
    } else if (!escribio) {
      cuerpo = const SingleChildScrollView(
        child: EstadoVacio(
          icono: Icons.price_check,
          titulo: 'Escaneá o buscá un producto',
          texto: 'Es solo para mirar el precio: desde acá no se carga nada en los depósitos.',
        ),
      );
    } else if (_resultados.isEmpty) {
      cuerpo = SingleChildScrollView(
        child: EstadoVacio(icono: Icons.search_off, titulo: 'Nada con «${_q.text.trim()}»'),
      );
    } else {
      cuerpo = ListView.separated(
        padding: const EdgeInsets.only(bottom: 24),
        itemCount: _resultados.length,
        separatorBuilder: (_, _) => const Divider(height: 1),
        itemBuilder: (_, i) {
          final p = _resultados[i];
          return ListTile(
            title: Text(p.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
            subtitle: Text('Código ${p.codigo} · local ${numero(p.stockLocal)} · depósitos ${numero(p.enDepositos)}'),
            trailing: Text(
              textoPrecio(p.precioVenta),
              key: ValueKey('precio_${p.codigo}'),
              style: TextStyle(
                fontSize: 18,
                fontWeight: FontWeight.w800,
                color: p.precioVenta > 0 ? esquema.primary : esquema.onSurfaceVariant,
              ),
            ),
            onTap: () => _ver(p.codigo),
          );
        },
      );
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Precios')),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: FilledButton.icon(
              key: const Key('boton_escanear_precio'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(64)),
              onPressed: _escanear,
              icon: const Icon(Icons.qr_code_scanner_rounded, size: 30),
              label: const Text('Escanear para ver el precio', style: TextStyle(fontSize: 19)),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: TextField(
              key: const Key('campo_precio'),
              controller: _q,
              textInputAction: TextInputAction.search,
              decoration: const InputDecoration(labelText: 'O buscá por nombre o código', prefixIcon: Icon(Icons.search)),
              onChanged: _buscar,
              onSubmitted: _alConfirmar,
            ),
          ),
          Expanded(child: cuerpo),
        ],
      ),
    );
  }
}

/// El precio de un producto bien grande, y dónde hay. Lo usan la consulta de
/// precios y el "Precio y dónde hay" de un depósito. Con [escanearOtro]
/// ofrece seguir escaneando; devuelve true si lo tocaron.
Future<bool> mostrarProducto(BuildContext context, StockProducto s, {bool escanearOtro = false}) async {
  final r = await showDialog<bool>(
    context: context,
    builder: (c) {
      final esquema = Theme.of(c).colorScheme;
      final estado = ColoresEstado.de(c);
      return AlertDialog(
        title: Text(s.nombre),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                textoPrecio(s.precioVenta),
                key: const Key('precio_producto'),
                style: TextStyle(
                  fontSize: 40,
                  fontWeight: FontWeight.w800,
                  color: s.precioVenta > 0 ? esquema.primary : esquema.onSurfaceVariant,
                ),
              ),
              Text('Precio de venta · código ${s.codigo}', style: TextStyle(color: esquema.onSurfaceVariant)),
              if (!s.activo)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text('Dado de baja en el sistema: la Caja no lo vende.', style: TextStyle(color: estado.aviso)),
                ),
              const Divider(height: 24),
              _Fila('En el local', s.stockLocal),
              for (final d in s.porDeposito) _Fila(d.nombre, d.cantidad),
              const Divider(),
              _Fila('Total en depósitos', s.totalDepositos, negrita: true),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cerrar')),
          if (escanearOtro) FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Escanear otro')),
        ],
      );
    },
  );
  return r == true;
}

class _Fila extends StatelessWidget {
  const _Fila(this.texto, this.cantidad, {this.negrita = false});
  final String texto;
  final int cantidad;
  final bool negrita;

  @override
  Widget build(BuildContext context) {
    final estilo = TextStyle(fontSize: 16, fontWeight: negrita ? FontWeight.w700 : FontWeight.w400);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: [
          Expanded(child: Text(texto, style: estilo)),
          Text(numero(cantidad), style: estilo),
        ],
      ),
    );
  }
}

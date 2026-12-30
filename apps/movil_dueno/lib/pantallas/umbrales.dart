import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'elegir_producto.dart';

const _que = 'las alertas de cada producto';

/// Lo más alto que acepta la PC.
const maximoUmbral = 100000;

/// Cuántos trae la lista de una vez: hubo bases con miles.
const _maximoLista = 500;

/// Cuándo avisa, en una línea: "avisa con 5 o menos, o con 100 o más".
String textoUmbral(int minimo, int maximo) => minimo == 0 && maximo == 0
    ? 'no avisa nunca'
    : 'avisa con ${[
        if (minimo > 0) '${numero(minimo)} o menos',
        if (maximo > 0) '${numero(maximo)} o más',
      ].join(', o con ')}';

/// Abre la hoja con el umbral de un producto. Devuelve el producto como quedó
/// (null si no se cambió nada).
Future<Producto?> abrirUmbral(BuildContext context, {required String codigo, required String nombre}) async {
  final p = await showModalBottomSheet<Producto>(
    context: context,
    isScrollControlled: true,
    builder: (_) => HojaUmbral(codigo: codigo, nombre: nombre),
  );
  if (p != null && context.mounted) {
    mostrarMensaje(
        context,
        p.umbralPropio
            ? '${p.nombre}: ${textoUmbral(p.stockMinimo, p.stockMaximo)}.'
            : '${p.nombre}: vuelve a seguir el umbral global.');
  }
  return p;
}

/// Desde qué stock avisa UN producto, aparte del umbral global (lo mismo que
/// «Umbral propio» en la pestaña Alertas del Panel).
class HojaUmbral extends StatefulWidget {
  const HojaUmbral({super.key, required this.codigo, required this.nombre});
  final String codigo;
  final String nombre;

  @override
  State<HojaUmbral> createState() => _HojaUmbralState();
}

class _HojaUmbralState extends State<HojaUmbral> {
  final _minimo = TextEditingController();
  final _maximo = TextEditingController();
  Producto? _p;
  ApiError? _error;
  bool _ocupado = false;
  String? _aviso;

  late final _sesion = context.read<SesionEstado>();
  ClienteApi get _api => _sesion.api;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  @override
  void dispose() {
    _minimo.dispose();
    _maximo.dispose();
    super.dispose();
  }

  /// Los campos abren con lo que rige hoy (el suyo o el global), nunca vacíos:
  /// un vacío guardado como 0 apagaría el aviso sin que nadie lo decida.
  Future<void> _cargar() async {
    if (_error != null) setState(() => _error = null);
    try {
      final p = await _api.producto(widget.codigo);
      if (!mounted) return;
      setState(() {
        _p = p;
        _minimo.text = '${p.stockMinimo}';
        _maximo.text = '${p.stockMaximo}';
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  int? _leer(TextEditingController c) {
    final n = int.tryParse(c.text.trim());
    return n == null || n > maximoUmbral ? null : n;
  }

  Future<void> _guardar() async {
    final minimo = _leer(_minimo), maximo = _leer(_maximo);
    if (minimo == null || maximo == null) {
      setState(() => _aviso = 'Completá el mínimo y el máximo con números enteros (0 = no avisar).');
      return;
    }
    await _mandar(() => _api.guardarUmbralPropio(widget.codigo, minimo, maximo),
        quedo: (p) => p.umbralPropio && p.stockMinimo == minimo && p.stockMaximo == maximo);
  }

  Future<void> _quitar() => _mandar(() => _api.quitarUmbralPropio(widget.codigo), quedo: (p) => !p.umbralPropio);

  /// [quedo]: si se corta, cómo se sabe que la PC llegó a hacerlo.
  Future<void> _mandar(Future<Producto> Function() pedido, {required bool Function(Producto) quedo}) async {
    setState(() {
      _ocupado = true;
      _aviso = null;
    });
    Producto? listo;
    String? aviso;
    try {
      listo = await pedido();
    } on ApiError catch (e) {
      if (e.incierto) {
        (listo, aviso) = await _mirarSiQuedo(quedo);
      } else {
        aviso = textoError(e, _que);
      }
    }
    if (!mounted) return;
    if (listo != null) {
      Navigator.pop(context, listo);
      return;
    }
    setState(() {
      _ocupado = false;
      _aviso = aviso;
    });
  }

  Future<(Producto?, String?)> _mirarSiQuedo(bool Function(Producto) quedo) async {
    try {
      final p = await _api.producto(widget.codigo);
      return quedo(p) ? (p, null) : (null, 'Se cortó la comunicación y no llegó a guardarse: probá de nuevo.');
    } on ApiError {
      return (
        null,
        'Se cortó la comunicación y no se sabe si se guardó. Cuando vuelva la señal probá de nuevo: repetirlo no '
            'hace nada de más.'
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final p = _p;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, MediaQuery.of(context).viewInsets.bottom + 24),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(p?.nombre ?? widget.nombre, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
        Text([widget.codigo, if (p != null) 'stock ${numero(p.stock)}'].join(' · '),
            style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
        const SizedBox(height: 16),
        if (_error != null)
          ErrorDePantalla(error: _error!, que: _que, reintentar: _cargar)
        else if (p == null)
          const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()))
        else
          ..._campos(p),
      ]),
    );
  }

  List<Widget> _campos(Producto p) {
    final t = Theme.of(context);
    Widget campo(String clave, TextEditingController c, String etiqueta, String ayuda) => TextField(
          key: Key(clave),
          controller: c,
          keyboardType: TextInputType.number,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly],
          decoration: InputDecoration(labelText: etiqueta, helperText: ayuda, helperMaxLines: 2),
        );
    return [
      Text(
          p.umbralPropio
              ? 'Tiene su propio umbral: el global no le cambia nada.'
              : 'Hoy sigue el umbral global (${textoUmbral(p.stockMinimo, p.stockMaximo)}). Si le ponés uno propio, '
                  'el global deja de cambiarle.',
          key: const Key('umbral_de_hoy')),
      const SizedBox(height: 16),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: campo('propio_minimo', _minimo, 'Stock mínimo', 'Avisa si queda en esto o menos')),
        const SizedBox(width: 12),
        Expanded(child: campo('propio_maximo', _maximo, 'Stock máximo', 'Avisa si llega a esto o más')),
      ]),
      const SizedBox(height: 8),
      Text('Poné 0 para no recibir ese aviso.', style: t.textTheme.bodySmall),
      if (_aviso != null)
        Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Text(_aviso!, style: TextStyle(color: ColoresEstado.de(context).peligro, fontWeight: FontWeight.w600)),
        ),
      const SizedBox(height: 16),
      FilledButton(
        key: const Key('guardar_umbral_propio'),
        onPressed: _ocupado ? null : _guardar,
        child: _ocupado
            ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
            : const Text('Guardar'),
      ),
      if (p.umbralPropio) ...[
        const SizedBox(height: 8),
        OutlinedButton(
          key: const Key('quitar_umbral_propio'),
          onPressed: _ocupado ? null : _quitar,
          child: const Text('Quitarlo: que siga el global'),
        ),
      ],
    ];
  }
}

/// Los productos que tienen su propio umbral. Los demás siguen el global.
class PantallaUmbralesPropios extends StatefulWidget {
  const PantallaUmbralesPropios({super.key});

  @override
  State<PantallaUmbralesPropios> createState() => _PantallaUmbralesPropiosState();
}

class _PantallaUmbralesPropiosState extends State<PantallaUmbralesPropios> {
  final _busqueda = TextEditingController();
  UmbralesPropios? _datos;
  ApiError? _error;
  int _pedido = 0;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  @override
  void dispose() {
    _busqueda.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    final n = ++_pedido;
    try {
      final d = await context.read<SesionEstado>().api.umbralesPropios(q: _busqueda.text.trim());
      if (!mounted || n != _pedido) return;
      setState(() {
        _datos = d;
        _error = null;
      });
    } on ApiError catch (e) {
      if (mounted && n == _pedido) setState(() => _error = e);
    }
  }

  Future<void> _editar(String codigo, String nombre) async {
    final p = await abrirUmbral(context, codigo: codigo, nombre: nombre);
    if (p != null && mounted) await _cargar();
  }

  Future<void> _otro() async {
    final p = await elegirProducto(context, '¿De qué producto?');
    if (p != null && mounted) await _editar(p.codigo, p.nombre);
  }

  @override
  Widget build(BuildContext context) {
    final datos = _datos;
    return Scaffold(
      appBar: AppBar(title: const Text('Alertas por producto')),
      body: _error != null
          ? ErrorDePantalla(error: _error!, que: _que, reintentar: _cargar)
          : datos == null
              ? const Center(child: CircularProgressIndicator())
              : _cuerpo(datos),
      bottomNavigationBar: datos == null || _error != null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: FilledButton.icon(
                  key: const Key('boton_otro_umbral'),
                  onPressed: _otro,
                  icon: const Icon(Icons.add_alert_outlined),
                  label: const Text('Ponerle uno a otro producto'),
                ),
              ),
            ),
    );
  }

  Widget _cuerpo(UmbralesPropios datos) {
    final t = Theme.of(context);
    final lista = datos.lista;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Estos productos tienen su propio umbral. Los demás siguen el umbral global.',
              style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          // con pocos se ven todos: buscar estaría de más
          if (datos.total > 8 || _busqueda.text.isNotEmpty) ...[
            const SizedBox(height: 12),
            TextField(
              key: const Key('buscar_umbral'),
              controller: _busqueda,
              textInputAction: TextInputAction.search,
              decoration: const InputDecoration(labelText: 'Código o nombre', prefixIcon: Icon(Icons.search)),
              onChanged: (_) => _cargar(),
            ),
          ],
          if (lista.length >= _maximoLista)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text('Se muestran ${numero(lista.length)}: buscá el que querés cambiar.'),
            ),
        ]),
      ),
      Expanded(
        child: RefreshIndicator(
          onRefresh: _cargar,
          child: lista.isEmpty
              ? ListView(children: [
                  EstadoVacio(
                    icono: Icons.notifications_none,
                    titulo: datos.total == 0
                        ? 'Ningún producto tiene umbral propio'
                        : 'Ninguno coincide con lo que buscaste',
                    detalle: datos.total == 0
                        ? 'Sirve para el que se vende mucho más, o mucho menos, que los demás.'
                        : null,
                  ),
                ])
              : ListView.builder(
                  padding: const EdgeInsets.only(bottom: 16),
                  itemCount: lista.length,
                  itemBuilder: (_, i) {
                    final u = lista[i];
                    return ListTile(
                      key: Key('umbral_${u.codigo}'),
                      title: Text(u.nombre),
                      subtitle: Text('${u.codigo} · '
                          '${u.activo ? textoUmbral(u.stockMinimo, u.stockMaximo) : 'apagado: sigue el global'}'),
                      trailing: Text('stock ${numero(u.stock)}'),
                      onTap: () => _editar(u.codigo, u.nombre),
                    );
                  },
                ),
        ),
      ),
    ]);
  }
}

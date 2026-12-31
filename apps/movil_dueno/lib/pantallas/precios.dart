import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../api/cliente_api.dart';
import '../api/modelos.dart';
import '../cadena_precios.dart';
import '../estado.dart';
import '../formato.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'ajuste.dart';
import 'ficha.dart';
import 'filtros.dart';
import 'inicio.dart';
import 'stock.dart' show ChipOferta;

export '../cadena_precios.dart' show textoPrecio;

/// "Buscar en": código/nombre, o los mismos campos del filtro de la PC.
const _modos = {'todo': 'Código o nombre', 'marca': 'Marca', 'proveedor': 'Proveedor', 'categoria': 'Rubro'};

/// Lo máximo que devuelve GET /api/productos. Si una búsqueda trae
/// exactamente esto, puede haber más productos que no se ven (y que el
/// ajuste masivo no va a tocar): se avisa.
const limiteProductos = 2000;
const avisoRecorte = 'Se muestran los primeros $limiteProductos: refiná la búsqueda para ajustar el resto';

String _porcentaje(double? v) => v == null ? 'sin cargar' : '${textoPrecio(v)} %';

/// Abre la hoja de precios de un producto y, si se guardó, dice de cuánto a
/// cuánto pasó. [alActualizar] se llama cada vez que la hoja trae números
/// frescos de la PC (al abrir, al recargar tras un 409 o un corte, al guardar):
/// quien la abrió muestra lo mismo que ella.
Future<void> abrirPrecios(BuildContext context, Producto p,
    {required void Function(PreciosProducto) alActualizar}) async {
  final cambio = await showModalBottomSheet<CambioPrecios>(
    context: context,
    isScrollControlled: true,
    builder: (_) => HojaPrecios(codigo: p.codigo, nombre: p.nombre, alActualizar: alActualizar),
  );
  if (cambio == null || !context.mounted) return;
  mostrarMensaje(context,
      '${cambio.despues.nombre}: ${moneda(cambio.antes.precioVenta)} → ${moneda(cambio.despues.precioVenta)}');
}

class PantallaPrecios extends StatefulWidget {
  const PantallaPrecios({super.key, required this.activa});
  final bool activa;

  @override
  State<PantallaPrecios> createState() => _PantallaPreciosState();
}

class _PantallaPreciosState extends State<PantallaPrecios> {
  final _busqueda = TextEditingController();
  String _modo = 'todo';
  List<Producto> _productos = [];
  final _seleccion = <String>{};
  bool _cargando = false;
  bool _cargadoUnaVez = false;
  bool _recortado = false;
  String? _error;

  ClienteApi get _api => context.read<SesionEstado>().api;

  @override
  void didUpdateWidget(PantallaPrecios old) {
    super.didUpdateWidget(old);
    if (widget.activa && !_cargadoUnaVez) _buscar(_busqueda.text);
  }

  @override
  void dispose() {
    _busqueda.dispose();
    super.dispose();
  }

  Future<void> _buscar(String texto) async {
    setState(() {
      _cargando = true;
      _cargadoUnaVez = true;
    });
    try {
      final r = _modo == 'todo'
          ? await _api.productos(q: texto.trim(), limite: limiteProductos)
          : await _api.productos(campo: _modo, valor: texto.trim(), limite: limiteProductos);
      if (!mounted) return;
      setState(() {
        _productos = r;
        _recortado = r.length >= limiteProductos;
        _seleccion.removeWhere((c) => !r.any((p) => p.codigo == c));
        _error = null;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    } finally {
      if (mounted) setState(() => _cargando = false);
    }
  }

  List<String> get _afectados =>
      _seleccion.isNotEmpty ? _seleccion.toList() : [for (final p in _productos) p.codigo];

  void _actualizarFila(PreciosProducto p) {
    if (!mounted) return;
    setState(() {
      final i = _productos.indexWhere((x) => x.codigo == p.codigo);
      if (i >= 0) _productos[i] = _productos[i].conPrecios(p);
    });
  }

  Future<void> _abrirFiltros() async {
    await Navigator.of(context).push(MaterialPageRoute(builder: (_) => const PantallaFiltros()));
    // desde un filtro se pueden haber cambiado precios
    if (mounted && _cargadoUnaVez) _buscar(_busqueda.text);
  }

  /// La selección (o el resultado entero) como un filtro nuevo, para
  /// volver a encontrar esos productos juntos la próxima vez.
  Future<void> _guardarComoFiltro() async {
    final elegidos = [for (final p in _productos) if (_seleccion.contains(p.codigo)) p];
    await Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => PantallaFiltro(productosIniciales: elegidos)));
  }

  Future<void> _ajusteMasivo() async {
    final r = await Navigator.of(context).push<ResultadoAjuste>(
      MaterialPageRoute(builder: (_) => PantallaAjusteMasivo(codigos: _afectados)),
    );
    if (r == null || !mounted) return; // volvió sin tocar nada: lo que había elegido sigue elegido
    if (r.resumen != null) mostrarMensaje(context, r.resumen!);
    _seleccion.clear();
    _buscar(_busqueda.text); // que se vean los precios que quedaron de verdad
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final todosSeleccionados = _productos.isNotEmpty && _seleccion.length == _productos.length;
    return Scaffold(
      appBar: AppBar(title: const Text('Precios'), actions: [
        IconButton(
          key: const Key('boton_filtros'),
          tooltip: 'Filtros',
          icon: const Icon(Icons.filter_list),
          onPressed: _abrirFiltros,
        ),
        const BotonVoz(),
        const BotonAjustes(),
      ]),
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
          child: CampoCodigo(
            controller: _busqueda,
            etiqueta: 'Buscar en: ${_modos[_modo]}',
            alEnviar: _buscar,
            alEscanear: (codigo) {
              setState(() => _modo = 'todo'); // un código escaneado se busca por código, no por marca
              _buscar(codigo);
            },
          ),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
          child: Row(children: [
            for (final e in _modos.entries)
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: ChoiceChip(
                  label: Text(e.value),
                  selected: _modo == e.key,
                  onSelected: (_) {
                    setState(() => _modo = e.key);
                    if (_busqueda.text.isNotEmpty) _buscar(_busqueda.text);
                  },
                ),
              ),
          ]),
        ),
        if (_cargando) const LinearProgressIndicator(),
        if (_productos.isNotEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 4, 16, 0),
            child: Row(children: [
              Checkbox(
                value: todosSeleccionados ? true : (_seleccion.isEmpty ? false : null),
                tristate: true,
                onChanged: (_) => setState(() {
                  if (todosSeleccionados) {
                    _seleccion.clear();
                  } else {
                    _seleccion.addAll(_productos.map((p) => p.codigo));
                  }
                }),
              ),
              Expanded(
                child: Text(
                  _seleccion.isEmpty
                      ? '${_productos.length} productos'
                      : '${_seleccion.length} de ${_productos.length} seleccionados',
                  style: t.textTheme.labelLarge,
                ),
              ),
            ]),
          ),
        if (_recortado && _productos.isNotEmpty)
          const Padding(padding: EdgeInsets.fromLTRB(16, 0, 16, 4), child: _AvisoRecorte()),
        Expanded(child: _lista()),
      ]),
      bottomNavigationBar: _productos.isEmpty
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (_recortado) const Padding(padding: EdgeInsets.only(bottom: 8), child: _AvisoRecorte()),
                  if (_seleccion.isNotEmpty) ...[
                    OutlinedButton.icon(
                      key: const Key('guardar_como_filtro'),
                      onPressed: _guardarComoFiltro,
                      icon: const Icon(Icons.playlist_add),
                      label: Text(_seleccion.length == 1 ? 'Guardar como filtro' : 'Guardar los ${_seleccion.length} como filtro'),
                    ),
                    const SizedBox(height: 8),
                  ],
                  FilledButton.icon(
                    onPressed: _ajusteMasivo,
                    icon: const Icon(Icons.trending_up),
                    label: Text(_seleccion.isEmpty
                        ? 'Ajustar los ${_productos.length} precios'
                        : 'Ajustar ${_seleccion.length} seleccionados'),
                  ),
                ]),
              ),
            ),
    );
  }

  Widget _lista() {
    if (!_cargadoUnaVez) {
      return EstadoVacio(
        icono: Icons.sell_outlined,
        titulo: 'Buscá productos para ver y cambiar precios',
        detalle: 'Por código, nombre, marca, proveedor o rubro. También podés escanear.',
        accion: FilledButton.tonal(onPressed: () => _buscar(''), child: const Text('Ver todos')),
      );
    }
    if (_error != null) return ErrorConReintento(mensaje: _error!, reintentar: () => _buscar(_busqueda.text));
    if (_productos.isEmpty && !_cargando) {
      return const EstadoVacio(icono: Icons.search_off, titulo: 'No hay productos que coincidan');
    }
    return RefreshIndicator(
      onRefresh: () => _buscar(_busqueda.text),
      child: ListView.builder(
        padding: const EdgeInsets.only(bottom: 16),
        itemCount: _productos.length,
        itemBuilder: (context, i) {
          final p = _productos[i];
          final t = Theme.of(context);
          final margen = p.margen;
          final distinto = p.precioEfectivo != p.precioVenta;
          return ListTile(
            leading: Checkbox(
              value: _seleccion.contains(p.codigo),
              onChanged: (v) => setState(() => v == true ? _seleccion.add(p.codigo) : _seleccion.remove(p.codigo)),
            ),
            title: Text(p.nombre, maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: Text([p.codigo, if (p.marca != null) p.marca!].join(' · '), maxLines: 1),
            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
              // lo que cobra HOY la Caja; si hay oferta, el de lista tachado
              Row(mainAxisSize: MainAxisSize.min, children: [
                if (distinto) ...[const ChipOferta(), const SizedBox(width: 6)],
                Text(moneda(p.precioEfectivo), style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
              ]),
              if (distinto)
                Text(moneda(p.precioVenta),
                    style: t.textTheme.bodySmall?.copyWith(
                        decoration: TextDecoration.lineThrough, color: t.colorScheme.onSurfaceVariant))
              else if (margen != null)
                Text('margen ${margen.toStringAsFixed(0)}%',
                    style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
            ]),
            onTap: () => abrirPrecios(context, p, alActualizar: _actualizarFila),
          );
        },
      ),
    );
  }
}

/// La búsqueda trajo el máximo de productos: puede haber más que no se ven.
class _AvisoRecorte extends StatelessWidget {
  const _AvisoRecorte();

  @override
  Widget build(BuildContext context) {
    final c = ColoresEstado.de(context);
    return Row(children: [
      Icon(Icons.warning_amber_rounded, size: 18, color: c.aviso),
      const SizedBox(width: 6),
      Expanded(child: Text(avisoRecorte, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: c.aviso))),
    ]);
  }
}

/// Los 4 precios encadenados de un producto (ver [CadenaPrecios]). Solo el
/// final es obligatorio, y al guardar se manda exactamente lo que se ve, con
/// los 4 crudos de la base como "esperado". Con el lápiz se corrigen el nombre
/// y el rubro, sin perder los números que ya se hayan escrito.
class HojaPrecios extends StatefulWidget {
  const HojaPrecios({super.key, required this.codigo, required this.nombre, this.alActualizar});
  final String codigo;
  final String nombre;
  final void Function(PreciosProducto)? alActualizar;

  @override
  State<HojaPrecios> createState() => _HojaPreciosState();
}

class _HojaPreciosState extends State<HojaPrecios> {
  static const _etiquetas = {
    'costo_sin_iva': 'Costo s/IVA',
    'precio_costo': 'Precio costo',
    'margen': '% Ganancia',
    'precio_final': 'Precio final',
  };

  late final _sesion = context.read<SesionEstado>();
  ClienteApi get _api => _sesion.api;

  /// Con el código, la PC usa el IVA de ESE producto (algunos van con 10,5 %).
  late final _cadena = CadenaPrecios((cambio, textos) => _api.recalcularPrecios(
      cambio: cambio,
      costoSinIva: textos['costo_sin_iva'],
      precioCosto: textos['precio_costo'],
      margen: textos['margen'],
      precioFinal: textos['precio_final'],
      codigo: widget.codigo));

  PreciosProducto? _p;
  bool _cargando = true;
  bool _ocupado = false;
  String? _errorCarga;

  @override
  void initState() {
    super.initState();
    _cadena.addListener(_redibujar);
    _cargar();
  }

  void _redibujar() {
    if (mounted) setState(() {});
  }

  @override
  void deactivate() {
    _cadena.cerrada = true;
    super.deactivate();
  }

  @override
  void activate() {
    super.activate();
    _cadena.cerrada = false;
  }

  @override
  void dispose() {
    _cadena.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    if (_p != null) setState(() => _cargando = true);
    try {
      final p = await _api.precios(widget.codigo);
      if (!mounted) return;
      widget.alActualizar?.call(p);
      setState(() {
        _p = p;
        _errorCarga = null;
      });
      _cadena.mostrar(p.valores);
    } on ApiError catch (e) {
      if (mounted) setState(() => _errorCarga = e.mensaje);
    } finally {
      if (mounted) setState(() => _cargando = false);
    }
  }

  /// El nombre y el rubro se cambian aparte: los precios escritos quedan.
  Future<void> _editarFicha() async {
    final p = _p;
    if (p == null) return;
    final guardado = await Navigator.of(context).push<Producto>(
        MaterialPageRoute(builder: (_) => PantallaFicha(codigo: p.codigo, ficha: p.ficha)));
    if (guardado == null || !mounted) return;
    final nuevo = _p!.conFicha(guardado);
    setState(() => _p = nuevo);
    widget.alActualizar?.call(nuevo);
  }

  Future<void> _guardar() async {
    final p = _p;
    if (p == null || _ocupado) return;
    setState(() => _ocupado = true);
    _cadena.avisar(null);
    try {
      // si quedó un campo editado sin recalcular, primero se recalcula
      if (!await _cadena.alDia() || !mounted) return;
      final v = _cadena.valores;
      final problema = CadenaPrecios.problema(v);
      if (problema != null) {
        _cadena.avisar(problema);
        return;
      }
      setState(() => _ocupado = false); // mientras Leo lee la confirmación no hay nada en curso
      if (!await _confirmar(p, v) || !mounted) return;
      setState(() => _ocupado = true);
      final r = await _api.guardarPrecios(p.codigo, v, esperado: p.crudos);
      widget.alActualizar?.call(r.despues);
      if (mounted) Navigator.pop(context, r);
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.codigo == 'precio_cambio' || e.incierto) {
        // 409: dice qué cambió y se recarga con lo que hay ahora. Corte: si
        // el PUT llegó, los crudos nuevos ya son los guardados y un segundo
        // guardado con los viejos daría 409, no un doble cambio.
        await _cargar();
      }
      if (mounted) _cadena.avisar(e.mensaje);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  Future<bool> _confirmar(PreciosProducto p, ValoresPrecio v) async {
    final r = await showDialog<bool>(
      context: context,
      builder: (context) {
        final t = Theme.of(context);
        final oferta = p.oferta;
        return AlertDialog(
          title: Text(p.nombre, style: t.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
          content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            _LineaCambio(
                titulo: 'Precio final',
                antes: p.precioVenta > 0 ? moneda(p.precioVenta) : 'sin precio',
                despues: moneda(v.precioFinal!)),
            const SizedBox(height: 8),
            _LineaCambio(titulo: '% Ganancia', antes: _porcentaje(p.valores.margen), despues: _porcentaje(v.margen)),
            if (oferta != null && oferta.esPrecioFijo) ...[
              const SizedBox(height: 12),
              Text('Mientras dure la oferta la Caja sigue cobrando ${moneda(oferta.valor)}.'),
            ],
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancelar')),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Guardar')),
          ],
        );
      },
    );
    return r ?? false;
  }

  Widget _campo(String clave, {bool grande = false}) {
    final t = Theme.of(context);
    return TextField(
      key: Key('campo_$clave'),
      controller: _cadena.controles[clave],
      focusNode: _cadena.focos[clave],
      autofocus: clave == 'precio_final', // como el Panel: lo primero que se cambia
      keyboardType: TextInputType.numberWithOptions(decimal: true, signed: clave == 'margen'),
      textInputAction: TextInputAction.done,
      style: grande ? t.textTheme.headlineSmall : null,
      decoration: InputDecoration(
        labelText: _etiquetas[clave],
        prefixText: clave == 'margen' ? null : r'$ ',
        suffixText: clave == 'margen' ? '%' : null,
      ),
      onChanged: (_) => _cadena.editado(clave),
      onSubmitted: (_) => _cadena.recalcular(clave),
    );
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = ColoresEstado.de(context);
    final p = _p;
    final aviso = _cadena.aviso;
    final gris = t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant);
    final rubro = [p?.categoria, p?.subrubro].nonNulls.join(' / ');
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, MediaQuery.of(context).viewInsets.bottom + 24),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(p?.nombre ?? widget.nombre, style: t.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
              Text([widget.codigo, if (rubro.isNotEmpty) rubro].join(' · '), style: gris),
            ]),
          ),
          if (p != null)
            IconButton(
              key: const Key('boton_ficha'),
              tooltip: 'Cambiar el nombre o el rubro',
              icon: const Icon(Icons.edit_outlined),
              onPressed: _ocupado ? null : _editarFicha,
            ),
        ]),
        const SizedBox(height: 12),
        if (p == null && _cargando)
          const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()))
        else if (p == null)
          ErrorConReintento(mensaje: _errorCarga ?? 'No se pudo leer el producto.', reintentar: _cargar)
        else ...[
          if (_cargando) const LinearProgressIndicator(),
          if (p.oferta != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Row(children: [
                const ChipOferta(),
                const SizedBox(width: 8),
                Expanded(
                  child: Text('La Caja cobra hoy ${moneda(p.precioEfectivo)} por una oferta hasta el ${p.oferta!.hasta}.'),
                ),
              ]),
            ),
          Row(children: [
            Expanded(child: _campo('costo_sin_iva')),
            const SizedBox(width: 12),
            Expanded(child: _campo('precio_costo')),
          ]),
          const SizedBox(height: 12),
          Row(children: [
            Expanded(child: _campo('margen')),
            const SizedBox(width: 12),
            Expanded(child: _campo('precio_final', grande: true)),
          ]),
          const SizedBox(height: 8),
          Text('Solo el precio final es obligatorio. Al pasar de campo, la PC recalcula los demás.',
              style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
          if (aviso != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Text(aviso, style: TextStyle(color: c.peligro, fontWeight: FontWeight.w600)),
            ),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: _ocupado || _cargando ? null : _guardar,
            child: _ocupado
                ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
                : const Text('Guardar precio'),
          ),
        ],
      ]),
    );
  }
}

class _LineaCambio extends StatelessWidget {
  const _LineaCambio({required this.titulo, required this.antes, required this.despues});
  final String titulo;
  final String antes;
  final String despues;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(titulo, style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
      Text('$antes → $despues', style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
    ]);
  }
}

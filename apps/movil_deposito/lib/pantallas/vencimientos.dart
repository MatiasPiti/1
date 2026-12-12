import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';
import 'package:otter_comun/escaner.dart';
import 'package:otter_comun/formato.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';

import '../api/cliente.dart';
import '../api/modelos.dart';
import '../estado.dart';
import '../widgets/comunes.dart';

const _nombreApp = 'Otter Depósito';

/// Cuando la PC no conoce las rutas de vencimientos (ApiCelular anterior a 2.3.0).
const mensajePcSinVencimientos = 'La PC del local tiene una versión sin lo de los vencimientos: hay que actualizarla.';

/// Lo que se puede contestar a "¿qué pasó con esto?". Va a la PC como texto
/// (Leo lo ve en su Panel).
const motivosResolver = ['Se vendió o pasó al local', 'Se tiró o se devolvió', 'Se anotó mal'];

class FechaInvalida implements Exception {
  FechaInvalida(this.mensaje);
  final String mensaje;

  @override
  String toString() => mensaje;
}

DateTime _dia(DateTime d) => DateTime.utc(d.year, d.month, d.day);

/// null si no existe en el calendario (DateTime "corrige" el 30/02 a marzo).
DateTime? _fecha(int anio, int mes, int dia) {
  final f = DateTime.utc(anio, mes, dia);
  return f.year == anio && f.month == mes && f.day == dia ? f : null;
}

/// La fecha como la escribe el empleado mirando el envase: 20/12/2026,
/// 20/12/26, 20-12-2026, 2026-12-20, 20/12 (sin año: la próxima vez que llega
/// ese día; si ya pasó hace más de un mes, la del año que viene) o 03/2027
/// (solo mes y año: el último día de ese mes).
///
/// Es la MISMA regla que `leer_fecha` de pos_core/vencimientos.py (la del
/// Panel), y las dos se prueban con la misma tabla
/// (test/fixtures/fechas_vencimiento.json): si cambia una, cambiar la otra.
DateTime leerFecha(String texto, {DateTime? hoy}) {
  final h = _dia(hoy ?? DateTime.now());
  final t = texto.trim();
  if (t.isEmpty) throw FechaInvalida('Escribí la fecha de vencimiento (por ejemplo 20/12/2026).');
  final noExiste = FechaInvalida('La fecha «$t» no existe en el calendario.');
  int anio, mes, dia;
  var sinAnio = false;
  final iso = RegExp(r'^(\d{4})-(\d{1,2})-(\d{1,2})$').firstMatch(t);
  final soloMes = RegExp(r'^(\d{1,2})[/.-](\d{4})$').firstMatch(t);
  if (iso != null) {
    anio = int.parse(iso.group(1)!);
    mes = int.parse(iso.group(2)!);
    dia = int.parse(iso.group(3)!);
  } else if (soloMes != null) {
    mes = int.parse(soloMes.group(1)!);
    anio = int.parse(soloMes.group(2)!);
    if (mes < 1 || mes > 12) throw noExiste;
    dia = DateTime.utc(anio, mes + 1, 0).day;
  } else {
    final m = RegExp(r'^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2}|\d{4}))?$').firstMatch(t);
    if (m == null) throw FechaInvalida('No entiendo la fecha «$t»: escribila como día/mes/año (20/12/2026).');
    dia = int.parse(m.group(1)!);
    mes = int.parse(m.group(2)!);
    if (m.group(3) == null) {
      anio = h.year;
      sinAnio = true;
    } else {
      anio = int.parse(m.group(3)!);
      if (anio < 100) anio += 2000;
    }
  }
  final f = _fecha(anio, mes, dia);
  if (f == null) throw noExiste;
  if (sinAnio && f.isBefore(h.subtract(const Duration(days: 30)))) {
    return _fecha(anio + 1, mes, dia) ?? f;
  }
  return f;
}

/// "Venció hace 3 días", "Vence hoy", "Faltan 5 días"... (igual que el Panel).
String textoFaltan(int dias) => switch (dias) {
  < -1 => 'Venció hace ${-dias} días',
  -1 => 'Venció ayer',
  0 => 'Vence hoy',
  1 => 'Vence mañana',
  _ => 'Faltan $dias días',
};

String fechaCorta(DateTime f) => DateFormat('dd/MM/yyyy', 'es_AR').format(f);

/// La fecha de un vencimiento como la ve el empleado (la PC la manda año-mes-día).
String fechaDe(Vencimiento v) => v.dia == null ? v.fecha : fechaCorta(v.dia!);

String lugarDe(Vencimiento v) => v.deposito ?? 'En el local';

/// Lo que se le dice al empleado después de anotar.
String textoAnotado(Vencimiento v) {
  if (v.repetida) return '${v.nombre}: ya estaba anotado';
  if (v.junto) {
    final total = v.cantidad == null ? '' : ' (${numero(v.cantidad!)} en total)';
    return '${v.nombre}: se sumó a lo que ya vencía el ${fechaDe(v)}$total';
  }
  return '${v.nombre}: vence el ${fechaDe(v)} · ${textoFaltan(v.diasRestantes)}';
}

/// Lo que se cargó en el diálogo de la fecha.
class DatosVencimiento {
  DatosVencimiento({required this.fecha, this.cantidad, this.depositoId});
  final DateTime fecha;
  final int? cantidad;

  /// null = en el local.
  final int? depositoId;
}

/// Pide la fecha de vencimiento (y, si quiere, cuántos vencen ese día).
/// Con [lugares] también pregunta dónde están; sin eso, el lugar lo decide
/// quien llama (el depósito en el que se está trabajando).
Future<DatosVencimiento?> pedirVencimiento(
  BuildContext context, {
  required String producto,
  int? cantidad,
  List<Deposito>? lugares,
  int? lugar,
  DateTime? hoy,
}) => showDialog<DatosVencimiento>(
  context: context,
  builder: (_) => _DialogoVencimiento(producto: producto, cantidad: cantidad, lugares: lugares, lugar: lugar, hoy: hoy),
);

class _DialogoVencimiento extends StatefulWidget {
  const _DialogoVencimiento({required this.producto, this.cantidad, this.lugares, this.lugar, this.hoy});
  final String producto;
  final int? cantidad;
  final List<Deposito>? lugares;
  final int? lugar;
  final DateTime? hoy;

  @override
  State<_DialogoVencimiento> createState() => _DialogoVencimientoState();
}

class _DialogoVencimientoState extends State<_DialogoVencimiento> {
  // Los controladores viven acá y no afuera con un .whenComplete(dispose): el
  // diálogo se sigue dibujando mientras se cierra (eso ya reventó una vez).
  final _fechaTexto = TextEditingController();
  late final _cantidad = TextEditingController(text: widget.cantidad?.toString() ?? '');
  late int _lugar = (widget.lugares ?? const []).any((d) => d.id == widget.lugar) ? widget.lugar! : 0;
  String? _errorFecha;
  String? _errorCantidad;

  DateTime get _hoy => _dia(widget.hoy ?? DateTime.now());

  @override
  void dispose() {
    _fechaTexto.dispose();
    _cantidad.dispose();
    super.dispose();
  }

  /// Debajo del campo, mientras se escribe: "Faltan 40 días". Así un error de
  /// tipeo (2062 en vez de 2026) se ve antes de anotarlo.
  String? get _ayudaFecha {
    try {
      final f = leerFecha(_fechaTexto.text, hoy: _hoy);
      return '${fechaCorta(f)} · ${textoFaltan(f.difference(_hoy).inDays)}';
    } on FechaInvalida {
      return null;
    }
  }

  Future<void> _calendario() async {
    DateTime inicial;
    try {
      inicial = leerFecha(_fechaTexto.text, hoy: _hoy);
    } on FechaInvalida {
      inicial = _hoy.add(const Duration(days: 30));
    }
    final primera = _hoy.subtract(const Duration(days: 366));
    final ultima = DateTime.utc(_hoy.year + 10, _hoy.month, 1);
    if (inicial.isBefore(primera) || inicial.isAfter(ultima)) inicial = _hoy;
    final f = await showDatePicker(
      context: context,
      initialDate: DateTime(inicial.year, inicial.month, inicial.day),
      firstDate: DateTime(primera.year, primera.month, primera.day),
      lastDate: DateTime(ultima.year, ultima.month, ultima.day),
      helpText: 'Vence el',
    );
    if (f == null || !mounted) return;
    setState(() {
      _fechaTexto.text = fechaCorta(f);
      _errorFecha = null;
    });
  }

  void _listo() {
    DateTime? fecha;
    String? errorFecha;
    String? errorCantidad;
    try {
      fecha = leerFecha(_fechaTexto.text, hoy: _hoy);
    } on FechaInvalida catch (e) {
      errorFecha = e.mensaje;
    }
    final textoCantidad = _cantidad.text.trim();
    final cantidad = textoCantidad.isEmpty ? null : int.tryParse(textoCantidad);
    if (textoCantidad.isNotEmpty && (cantidad == null || cantidad < 1 || cantidad > 100000)) {
      errorCantidad = 'De 1 a 100.000, o dejalo vacío';
    }
    if (errorFecha != null || errorCantidad != null) {
      setState(() {
        _errorFecha = errorFecha;
        _errorCantidad = errorCantidad;
      });
      return;
    }
    Navigator.pop(
      context,
      DatosVencimiento(fecha: fecha!, cantidad: cantidad, depositoId: _lugar == 0 ? null : _lugar),
    );
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final lugares = widget.lugares;
    return AlertDialog(
      title: const Text('¿Cuándo vence?'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(widget.producto, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('campo_fecha'),
              controller: _fechaTexto,
              autofocus: true,
              keyboardType: TextInputType.datetime,
              style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w700),
              decoration: InputDecoration(
                labelText: 'Vence el',
                hintText: '20/12/2026',
                helperText: _ayudaFecha ?? 'Día/mes/año, o mes/año si el envase no trae el día',
                helperMaxLines: 2,
                errorText: _errorFecha,
                errorMaxLines: 3,
                suffixIcon: IconButton(
                  key: const ValueKey('boton_calendario'),
                  tooltip: 'Elegir en el calendario',
                  icon: const Icon(Icons.calendar_month),
                  onPressed: _calendario,
                ),
              ),
              onChanged: (_) => setState(() => _errorFecha = null),
              onSubmitted: (_) => _listo(),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('campo_cantidad_vence'),
              controller: _cantidad,
              keyboardType: TextInputType.number,
              inputFormatters: [FilteringTextInputFormatter.digitsOnly],
              decoration: InputDecoration(labelText: 'Cuántos vencen ese día (opcional)', errorText: _errorCantidad),
              onSubmitted: (_) => _listo(),
            ),
            if (lugares != null) ...[
              const SizedBox(height: 12),
              DropdownButtonFormField<int>(
                key: const ValueKey('campo_lugar'),
                initialValue: _lugar,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Dónde están'),
                items: [
                  const DropdownMenuItem(value: 0, child: Text('En el local')),
                  for (final d in lugares) DropdownMenuItem(value: d.id, child: Text(d.nombre)),
                ],
                onChanged: (v) => setState(() => _lugar = v ?? 0),
              ),
            ],
            const SizedBox(height: 10),
            Text(
              'Es opcional: sirve para que la app te avise antes de que venza.',
              style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancelar')),
        FilledButton(onPressed: _listo, child: const Text('Anotar')),
      ],
    );
  }
}

/// Pide la fecha y la anota en la PC. Devuelve lo anotado, o null si se
/// canceló o no se pudo (el mensaje ya se mostró). [depositoId] es el lugar
/// fijo; con [lugares], se elige en el diálogo.
Future<Vencimiento?> anotarVencimiento(
  BuildContext context, {
  required String codigo,
  required String nombre,
  int? depositoId,
  List<Deposito>? lugares,
  int? cantidad,
}) async {
  final datos = await pedirVencimiento(
    context,
    producto: nombre,
    cantidad: cantidad,
    lugares: lugares,
    lugar: lugares == null ? null : (depositoId ?? context.read<AjustesEstado>().ultimoDeposito),
  );
  if (datos == null || !context.mounted) return null;
  final api = context.read<SesionEstado>().api;
  final avisos = context.read<AvisosVencimiento>();
  final v = await conReintento(
    context,
    (op) => api.anotarVencimiento(
      codigo,
      datos.fecha,
      cantidad: datos.cantidad,
      depositoId: lugares == null ? depositoId : datos.depositoId,
      operacion: op,
    ),
    manejar: (e) {
      if (!e.pcVieja) return false;
      mostrarMensaje(context, mensajePcSinVencimientos, error: true);
      return true;
    },
  );
  if (v == null || !context.mounted) return null;
  // Lo acaba de escribir él: el cartel de "por vencer" no se lo repite.
  avisos.yaVisto(v);
  mostrarMensaje(context, textoAnotado(v));
  avisos.revisar();
  return v;
}

// --------------------------------------------------------------------------- //
// La pantalla de vencimientos
// --------------------------------------------------------------------------- //

/// Lo que vence: lo que hay que mirar ya (vencido o dentro de los días de
/// aviso), todo lo anotado, y lo ya resuelto. Desde acá se anota una fecha
/// nueva y se da por resuelta una (se vendió, se tiró, se anotó mal).
class PantallaVencimientos extends StatefulWidget {
  const PantallaVencimientos({super.key});

  @override
  State<PantallaVencimientos> createState() => _PantallaVencimientosState();
}

class _PantallaVencimientosState extends State<PantallaVencimientos> {
  String _filtro = 'avisar';
  VistaVencimientos? _vista;
  String? _error;
  int _pedido = 0;

  ClienteDeposito get _api => context.read<SesionEstado>().api;

  @override
  void initState() {
    super.initState();
    _cargar();
  }

  Future<void> _cargar() async {
    final n = ++_pedido;
    try {
      final vista = await _api.vencimientos(filtro: _filtro);
      if (!mounted || n != _pedido) return;
      setState(() {
        _vista = vista;
        _error = null;
      });
    } on ApiError catch (e) {
      if (!mounted || n != _pedido) return;
      setState(() => _error = e.pcVieja ? mensajePcSinVencimientos : e.mensaje);
    }
  }

  void _cambiarFiltro(String filtro) {
    if (filtro == _filtro) return;
    setState(() {
      _filtro = filtro;
      _vista = null;
      _error = null;
    });
    _cargar();
  }

  Future<void> _anotarNuevo() async {
    final elegido = await Navigator.of(context)
        .push<({String codigo, String nombre})>(MaterialPageRoute(builder: (_) => const PantallaElegirProducto()));
    if (elegido == null || !mounted) return;
    List<Deposito> lugares;
    try {
      lugares = await _api.depositos();
    } on ApiError catch (e) {
      if (mounted && !e.sesionVencida) mostrarMensaje(context, e.mensaje, error: true);
      return;
    }
    if (!mounted) return;
    final v = await anotarVencimiento(context, codigo: elegido.codigo, nombre: elegido.nombre, lugares: lugares);
    if (v != null && mounted) await _cargar();
  }

  Future<void> _resolver(Vencimiento v) async {
    final motivo = await showModalBottomSheet<String>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              title: Text(v.nombre, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 18)),
              subtitle: Text('Vence el ${fechaDe(v)} · ${textoFaltan(v.diasRestantes)} · ${lugarDe(v)}'),
            ),
            const Divider(height: 1),
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Align(alignment: Alignment.centerLeft, child: Text('Ya lo resolví:')),
            ),
            for (final m in motivosResolver)
              ListTile(
                leading: const Icon(Icons.check_circle_outline),
                title: Text(m),
                onTap: () => Navigator.pop(c, m),
              ),
          ],
        ),
      ),
    );
    if (motivo == null || !mounted) return;
    final avisos = context.read<AvisosVencimiento>();
    // Resolver dos veces no cambia nada (la PC contesta "repetida"): reintentar es seguro.
    final r = await conReintento(context, (_) => _api.resolverVencimiento(v.id, motivo: motivo));
    if (r == null || !mounted) return;
    mostrarMensaje(context, r.repetida ? '${r.nombre}: ya estaba resuelto' : '${r.nombre}: listo, no se avisa más');
    avisos.revisar();
    await _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final vista = _vista;
    final Widget cuerpo;
    if (vista == null && _error != null) {
      cuerpo = ErrorConReintento(mensaje: _error!, reintentar: _cargar);
    } else if (vista == null) {
      cuerpo = const Center(child: CircularProgressIndicator());
    } else if (vista.lista.isEmpty) {
      cuerpo = RefreshIndicator(
        onRefresh: _cargar,
        child: ListView(
          children: [
            switch (_filtro) {
              'avisar' => EstadoVacio(
                icono: Icons.event_available,
                titulo: 'No hay nada por vencer',
                texto:
                    'La app te avisa cuando falten ${vista.diasAviso} días o menos para una fecha anotada. '
                    'Anotar la fecha es opcional.',
              ),
              'pendientes' => const EstadoVacio(
                icono: Icons.event_note,
                titulo: 'Todavía no se anotó ninguna fecha',
                texto: 'Cuando llega mercadería que vence, anotá la fecha con el botón de abajo.',
              ),
              _ => const EstadoVacio(icono: Icons.task_alt, titulo: 'Nada resuelto todavía'),
            },
          ],
        ),
      );
    } else {
      cuerpo = RefreshIndicator(
        onRefresh: _cargar,
        child: ListView.separated(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
          itemCount: vista.lista.length,
          separatorBuilder: (_, _) => const SizedBox(height: 8),
          itemBuilder: (_, i) {
            final v = vista.lista[i];
            return _TarjetaVencimiento(vencimiento: v, alTocar: v.resuelto ? null : () => _resolver(v));
          },
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Vencimientos'),
            if (vista != null)
              Text(
                'Avisa ${vista.diasAviso} días antes',
                key: const Key('dias_aviso'),
                style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
              ),
          ],
        ),
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
            child: SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 'avisar', label: Text('Para revisar')),
                ButtonSegment(value: 'pendientes', label: Text('Todo')),
                ButtonSegment(value: 'resueltos', label: Text('Resueltos')),
              ],
              selected: {_filtro},
              onSelectionChanged: (s) => _cambiarFiltro(s.first),
            ),
          ),
          if (vista != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
              child: Text(
                '${numero(vista.vencidos)} vencidos · ${numero(vista.porVencer)} por vencer · '
                '${numero(vista.pendientes)} anotados sin resolver',
                key: const Key('resumen_vencimientos'),
                style: TextStyle(color: esquema.onSurfaceVariant),
              ),
            ),
          Expanded(child: cuerpo),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('boton_anotar_vencimiento'),
        onPressed: _anotarNuevo,
        icon: const Icon(Icons.edit_calendar),
        label: const Text('Anotar fecha'),
      ),
    );
  }
}

class _TarjetaVencimiento extends StatelessWidget {
  const _TarjetaVencimiento({required this.vencimiento, this.alTocar});
  final Vencimiento vencimiento;
  final VoidCallback? alTocar;

  @override
  Widget build(BuildContext context) {
    final v = vencimiento;
    final esquema = Theme.of(context).colorScheme;
    final estado = ColoresEstado.de(context);
    final color = v.resuelto
        ? esquema.onSurfaceVariant
        : v.vencido
        ? estado.peligro
        : v.porVencer
        ? estado.aviso
        : esquema.primary;
    final detalle = [
      if (v.cantidad != null) '${numero(v.cantidad!)} u.',
      lugarDe(v),
      if (!v.productoActivo) 'dado de baja',
    ].join(' · ');
    return Card(
      key: ValueKey('vencimiento_${v.id}'),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: alTocar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                v.resuelto
                    ? Icons.task_alt
                    : v.vencido
                    ? Icons.event_busy
                    : Icons.event,
                color: color,
                size: 30,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(v.nombre, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
                    const SizedBox(height: 2),
                    Text(
                      v.resuelto
                          ? 'Vencía el ${fechaDe(v)}'
                          : 'Vence el ${fechaDe(v)} · ${textoFaltan(v.diasRestantes)}',
                      key: ValueKey('faltan_${v.id}'),
                      style: TextStyle(color: color, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 2),
                    Text(detalle, style: TextStyle(color: esquema.onSurfaceVariant)),
                    if (v.nota != null && v.nota!.isNotEmpty)
                      Text(v.nota!, style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant)),
                    if (v.resuelto)
                      Text(
                        '${v.resolucion ?? 'Resuelto'} (${v.usuario})',
                        style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant),
                      ),
                  ],
                ),
              ),
              if (alTocar != null) Icon(Icons.chevron_right, color: esquema.onSurfaceVariant),
            ],
          ),
        ),
      ),
    );
  }
}

/// Elegir el producto al que se le anota la fecha: buscando o escaneando.
/// Solo elige: no carga ni mueve nada.
class PantallaElegirProducto extends StatefulWidget {
  const PantallaElegirProducto({super.key});

  @override
  State<PantallaElegirProducto> createState() => _PantallaElegirProductoState();
}

class _PantallaElegirProductoState extends State<PantallaElegirProducto> {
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

  Future<void> _porCodigo(String codigo) async {
    final c = codigo.trim();
    if (c.isEmpty) return;
    for (final p in _resultados) {
      if (p.codigo == c) {
        Navigator.pop(context, (codigo: p.codigo, nombre: p.nombre));
        return;
      }
    }
    try {
      final s = await _api.producto(c);
      if (mounted) Navigator.pop(context, (codigo: s.codigo, nombre: s.nombre));
    } on ApiError catch (e) {
      if (!mounted || e.sesionVencida) return;
      mostrarMensaje(context, e.codigo == 'no_existe' ? 'El código $c no está en el sistema.' : e.mensaje, error: true);
    }
  }

  Future<void> _escanear() async {
    final codigo = await escanearCodigo(context, nombreApp: _nombreApp);
    if (codigo != null && mounted) await _porCodigo(codigo);
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: const Text('¿Qué producto vence?')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('campo_elegir_producto'),
                    controller: _q,
                    autofocus: true,
                    textInputAction: TextInputAction.search,
                    decoration: const InputDecoration(labelText: 'Nombre o código', prefixIcon: Icon(Icons.search)),
                    onChanged: _buscar,
                    onSubmitted: _porCodigo,
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  tooltip: 'Escanear',
                  iconSize: 30,
                  onPressed: _escanear,
                  icon: const Icon(Icons.qr_code_scanner),
                ),
              ],
            ),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(_error!, style: TextStyle(color: esquema.error)),
            ),
          Expanded(
            child: ListView.builder(
              itemCount: _resultados.length,
              itemBuilder: (_, i) {
                final p = _resultados[i];
                return ListTile(
                  title: Text(p.nombre, style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text(p.codigo),
                  onTap: () => Navigator.pop(context, (codigo: p.codigo, nombre: p.nombre)),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

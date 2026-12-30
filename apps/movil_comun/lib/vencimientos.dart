import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import 'formato.dart';
import 'modelos_deposito.dart';
import 'modelos_vencimientos.dart';
import 'tema.dart';

// Lo de los vencimientos que comparten las dos apps: cómo se lee una fecha
// escrita a mano, el diálogo que la pide, la tarjeta de la lista y la pregunta
// "¿qué pasó con esto?". El empleado lo usa en Otter Depósito y Leo en Panel
// Dueño; cada app pone su pantalla y habla con la PC con su propia sesión.

/// Lo que se puede contestar a "¿qué pasó con esto?". Va a la PC como texto
/// (se ve en «Resueltos» y en el Panel).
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

/// La fecha como se escribe a mano mirando el envase: 20/12/2026,
/// 20/12/26, 20-12-2026, 2026-12-20, 20/12 (sin año: la próxima vez que llega
/// ese día; si ya pasó hace más de un mes, la del año que viene) o 03/2027
/// (solo mes y año: el último día de ese mes).
///
/// Es la MISMA regla que `leer_fecha` de pos_core/vencimientos.py (la del
/// Panel), y las dos se prueban con la misma tabla
/// (apps/movil_deposito/test/fixtures/fechas_vencimiento.json): si cambia una,
/// cambiar la otra.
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

/// La fecha de un vencimiento como se muestra (la PC la manda año-mes-día).
String fechaDe(Vencimiento v) => v.dia == null ? v.fecha : fechaCorta(v.dia!);

String lugarDe(Vencimiento v) => v.deposito ?? 'En el local';

/// Lo que se dice después de anotar.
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
/// quien llama (el depósito en el que se está trabajando). [ayuda] dice para
/// qué sirve anotarla, que no es lo mismo para el empleado que para Leo.
Future<DatosVencimiento?> pedirVencimiento(
  BuildContext context, {
  required String producto,
  int? cantidad,
  List<Deposito>? lugares,
  int? lugar,
  DateTime? hoy,
  String ayuda = 'Es opcional: sirve para que la app te avise antes de que venza.',
}) => showDialog<DatosVencimiento>(
  context: context,
  builder: (_) => _DialogoVencimiento(
    producto: producto,
    cantidad: cantidad,
    lugares: lugares,
    lugar: lugar,
    hoy: hoy,
    ayuda: ayuda,
  ),
);

class _DialogoVencimiento extends StatefulWidget {
  const _DialogoVencimiento({
    required this.producto,
    this.cantidad,
    this.lugares,
    this.lugar,
    this.hoy,
    required this.ayuda,
  });
  final String producto;
  final int? cantidad;
  final List<Deposito>? lugares;
  final int? lugar;
  final DateTime? hoy;
  final String ayuda;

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
            Text(widget.ayuda, style: TextStyle(fontSize: 13, color: esquema.onSurfaceVariant)),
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

/// La pregunta al tocar un vencimiento: ¿qué pasó con esto? Devuelve uno de
/// [motivosResolver], o null si se cerró sin elegir.
Future<String?> pedirMotivoResolver(BuildContext context, Vencimiento v) => showModalBottomSheet<String>(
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

/// Un renglón de la lista de vencimientos. [alTocar] null = no se puede tocar
/// (ya está resuelto).
class TarjetaVencimiento extends StatelessWidget {
  const TarjetaVencimiento({super.key, required this.vencimiento, this.alTocar});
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
                        // Quién lo resolvió: puede no ser quien lo anotó.
                        '${v.resolucion ?? 'Resuelto'} (${v.resueltoPor ?? v.usuario})',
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

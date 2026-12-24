/// Cuentas de costos, iguales a pos_core/costos.py (y al sistema viejo del
/// local): costo con IVA = costo sin IVA × (1 + IVA/100); precio sugerido =
/// costo con IVA × (1 + ganancia/100), redondeado a la centena superior.
///
/// La app las usa para mostrar en vivo lo que va a quedar; al guardar manda
/// el precio de venta que se ve en pantalla, así la PC guarda exactamente eso.
library;

/// Alícuotas de IVA de Argentina, para elegir rápido.
const alicuotasIva = [21.0, 10.5, 27.0, 0.0];
const ivaPorDefecto = 21.0;

/// Atajos de ganancia (las más usadas en el sistema viejo).
const atajosGanancia = [30.0, 35.0, 40.0, 45.0, 50.0];

/// Límites de la PC (services/api_dueno.py / pos_core/costos.py).
const ivaMaximo = 100.0;
const gananciaMaxima = 1000.0;
const precioMaximo = 1e12;

/// A centavos. Antes de cualquier techo: la coma flotante deja "basura"
/// (3000 × 1,1 = 3300.0000000000005) que subiría una centena de más.
double aCentavos(double v) => (v * 100).roundToDouble() / 100;

/// Techo a la centena: 2575 -> 2600, 2600 -> 2600 (regla de la PC).
double redondearACentenaSuperior(double v) => (aCentavos(v) / 100).ceilToDouble() * 100;

double costoConIva(double costoSinIva, double iva) => aCentavos(costoSinIva * (1 + iva / 100));

double precioSugerido(double costoSinIva, double iva, double ganancia, {bool redondear = true}) {
  final precio = aCentavos(costoConIva(costoSinIva, iva) * (1 + ganancia / 100));
  return redondear ? redondearACentenaSuperior(precio) : precio;
}

/// Margen real del precio sobre el costo con IVA, o null sin costo.
double? margenSobre(double precio, double costoConIva) => costoConIva > 0 ? (precio / costoConIva - 1) * 100 : null;

/// "21 %", "10,5 %".
String porcentaje(double v) {
  final texto = v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toStringAsFixed(2).replaceFirst(RegExp(r'0$'), '');
  return '${texto.replaceAll('.', ',')} %';
}

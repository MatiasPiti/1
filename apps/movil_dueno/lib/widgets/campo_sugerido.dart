import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api/cliente_api.dart';

/// Lo que ya se usa en el catálogo (marcas, proveedores, rubros…), pedido a la
/// PC una sola vez por texto. Es una ayuda: sin señal se escribe a mano.
class SugerenciasCatalogo {
  SugerenciasCatalogo(this._api);

  /// El cliente de ahora: desbloquear con el PIN lo cambia por otro.
  final ClienteApi Function() _api;
  final _ya = <String, List<String>>{};

  Future<List<String>> buscar(String campo, String texto) async {
    final clave = '$campo|${texto.toLowerCase()}';
    final ya = _ya[clave];
    if (ya != null) return ya;
    try {
      return _ya[clave] = await _api().valoresCatalogo(campo, q: texto);
    } on ApiError {
      return const [];
    }
  }
}

/// Campo de texto que sugiere lo que ya se usa (marcas, proveedores, rubros),
/// así no aparecen "Coca Cola" y "CocaCola" como dos marcas en los filtros.
/// Enter NO elige la sugerencia: pasa al campo siguiente.
class CampoSugerido extends StatefulWidget {
  const CampoSugerido({
    super.key,
    required this.controller,
    required this.campo,
    required this.etiqueta,
    required this.sugerencias,
    this.claveCampo,
  });

  final TextEditingController controller;

  /// La columna del catálogo: marca, proveedor, categoria o subrubro.
  final String campo;
  final String etiqueta;
  final SugerenciasCatalogo sugerencias;

  /// La clave del campo de texto de adentro.
  final Key? claveCampo;

  @override
  State<CampoSugerido> createState() => _CampoSugeridoState();
}

class _CampoSugeridoState extends State<CampoSugerido> {
  final _foco = FocusNode();

  @override
  void dispose() {
    _foco.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, medidas) => RawAutocomplete<String>(
        textEditingController: widget.controller,
        focusNode: _foco,
        optionsBuilder: (valor) async {
          final texto = valor.text.trim();
          if (texto.isEmpty) return const <String>[];
          final opciones = await widget.sugerencias.buscar(widget.campo, texto);
          return opciones.where((o) => o != texto);
        },
        fieldViewBuilder: (context, controller, foco, _) => TextField(
          key: widget.claveCampo,
          controller: controller,
          focusNode: foco,
          textCapitalization: TextCapitalization.sentences,
          textInputAction: TextInputAction.next,
          inputFormatters: [LengthLimitingTextInputFormatter(80)],
          decoration: InputDecoration(labelText: widget.etiqueta),
          onSubmitted: (_) => FocusScope.of(context).nextFocus(),
        ),
        optionsViewBuilder: (context, elegir, opciones) => Align(
          alignment: Alignment.topLeft,
          child: Material(
            elevation: 4,
            borderRadius: BorderRadius.circular(14),
            clipBehavior: Clip.antiAlias,
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: 240, maxWidth: medidas.maxWidth),
              child: ListView(
                padding: EdgeInsets.zero,
                shrinkWrap: true,
                children: [
                  for (final o in opciones)
                    ListTile(dense: true, leading: const Icon(Icons.history, size: 18), title: Text(o), onTap: () => elegir(o)),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

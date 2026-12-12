import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:otter_comun/tema.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'estado.dart';
import 'pantallas/cambios_precio.dart';
import 'pantallas/depositos.dart';
import 'pantallas/login.dart';
import 'pantallas/vencimientos.dart';
import 'widgets/aviso_precio.dart';

/// El nombre que se ve en el celular y en el aviso de permisos de la cámara.
const nombreApp = 'Otter Depósito';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await initializeDateFormatting('es_AR');
  final prefs = await SharedPreferences.getInstance();
  final sesion = SesionEstado(almacen: AlmacenSeguro());
  runApp(OtterDepositoApp(sesion: sesion, prefs: prefs));
  await sesion.cargar();
}

class OtterDepositoApp extends StatelessWidget {
  const OtterDepositoApp({super.key, required this.sesion, required this.prefs, this.intervaloAvisos});
  final SesionEstado sesion;
  final SharedPreferences prefs;

  /// Para las pruebas; en el celular, cada 20 segundos los de precio y cada 5
  /// minutos los de vencimiento.
  final Duration? intervaloAvisos;

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider.value(value: sesion),
        ChangeNotifierProvider(create: (_) => AjustesEstado(prefs)),
        ChangeNotifierProvider(
          create: (_) => AvisosPrecio(
            prefs: prefs,
            cliente: () => sesion.estado == EstadoSesion.activa ? sesion.api : null,
            intervalo: intervaloAvisos ?? const Duration(seconds: 20),
          ),
        ),
        ChangeNotifierProvider(
          create: (_) => AvisosVencimiento(
            prefs: prefs,
            cliente: () => sesion.estado == EstadoSesion.activa ? sesion.api : null,
            intervalo: intervaloAvisos ?? const Duration(minutes: 5),
          ),
        ),
      ],
      child: const Raiz(),
    );
  }
}

/// Decide qué se ve según la sesión, y prende los avisos (de precio y de
/// vencimiento) SOLO mientras la app está en pantalla y con sesión (lo pidió
/// Matías: nada de notificaciones con la app cerrada).
class Raiz extends StatefulWidget {
  const Raiz({super.key});

  @override
  State<Raiz> createState() => _RaizState();
}

class _RaizState extends State<Raiz> with WidgetsBindingObserver {
  final _navegador = GlobalKey<NavigatorState>(debugLabel: 'app');
  AppLifecycleState _ciclo = AppLifecycleState.resumed;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _ciclo = state;
    _ajustarAvisos();
  }

  void _ajustarAvisos() {
    final avisos = context.read<AvisosPrecio>();
    final vencimientos = context.read<AvisosVencimiento>();
    final activa = context.read<SesionEstado>().estado == EstadoSesion.activa;
    if (activa && _ciclo == AppLifecycleState.resumed) {
      avisos.iniciar();
      vencimientos.iniciar();
    } else {
      avisos.detener();
      vencimientos.detener();
      if (!activa) {
        avisos.descartarTodos();
        if (vencimientos.actual != null || vencimientos.ultima != null) vencimientos.olvidar();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final ajustes = context.watch<AjustesEstado>();
    final estado = context.select<SesionEstado, EstadoSesion>((s) => s.estado);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _ajustarAvisos();
    });
    return MaterialApp(
      navigatorKey: _navegador,
      title: nombreApp,
      debugShowCheckedModeBanner: false,
      theme: temaClaro(),
      darkTheme: temaOscuro(),
      themeMode: ajustes.modoTema,
      locale: const Locale('es', 'AR'),
      supportedLocales: const [Locale('es', 'AR'), Locale('es')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: const PantallaDepositos(),
      // Sin sesión, el Navigator de la app NI SE ARMA (el login tiene el suyo):
      // al volver a entrar se arranca de la lista de depósitos, sin pantallas
      // viejas abiertas encima.
      builder: (context, navegador) => switch (estado) {
        EstadoSesion.activa => CapaAvisos(
          abrirHistorial: () =>
              _navegador.currentState?.push(MaterialPageRoute(builder: (_) => const PantallaCambiosPrecio())),
          abrirVencimientos: () =>
              _navegador.currentState?.push(MaterialPageRoute(builder: (_) => const PantallaVencimientos())),
          child: navegador!,
        ),
        EstadoSesion.sinSesion => const _CapaSola(child: PantallaLogin()),
        EstadoSesion.cargando => const Scaffold(body: Center(child: CircularProgressIndicator())),
      },
    );
  }
}

/// El login, con su propio Navigator (que trae el Overlay que necesitan los
/// campos de texto y un lugar para sus diálogos).
class _CapaSola extends StatelessWidget {
  const _CapaSola({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => HeroControllerScope.none(
    child: Navigator(onGenerateRoute: (_) => MaterialPageRoute(builder: (_) => child)),
  );
}

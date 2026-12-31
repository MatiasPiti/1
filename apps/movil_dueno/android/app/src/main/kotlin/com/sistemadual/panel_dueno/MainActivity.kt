package com.sistemadual.panel_dueno

import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.embedding.engine.FlutterEngine

// FragmentActivity (no FlutterActivity): la necesita local_auth para mostrar
// el diálogo de huella/rostro.
class MainActivity : FlutterFragmentActivity() {
    private var sonido: Sonido? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        sonido = Sonido(flutterEngine.dartExecutor.binaryMessenger)
    }

    override fun onDestroy() {
        sonido?.callar()
        super.onDestroy()
    }
}

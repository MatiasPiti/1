package com.sistemadual.panel_dueno

import android.media.AudioAttributes
import android.media.MediaDataSource
import android.media.MediaPlayer
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/**
 * Hace sonar la respuesta que leyó Elena o Tomás (un mp3 que manda la PC). Lo usa
 * lib/voz/aparato_celular.dart.
 *
 * Con el reproductor de Android y no con un plugin: son pocas líneas, y los plugins
 * de audio traen media docena de librerías más para compilar el APK.
 */
class Sonido(mensajero: BinaryMessenger) : MethodChannel.MethodCallHandler {
    private var reproductor: MediaPlayer? = null

    /** A quién avisarle cuando termine. Se contesta una sola vez. */
    private var espera: MethodChannel.Result? = null

    init {
        MethodChannel(mensajero, "otter/sonido").setMethodCallHandler(this)
    }

    override fun onMethodCall(pedido: MethodCall, respuesta: MethodChannel.Result) {
        when (pedido.method) {
            "sonar" -> {
                callar()
                espera = respuesta
                val mp3 = pedido.argument<ByteArray>("mp3")
                val velocidad = pedido.argument<Double>("velocidad") ?: 1.0
                if (mp3 == null) terminar(false) else sonar(mp3, velocidad.toFloat())
            }
            "callar" -> {
                callar()
                respuesta.success(null)
            }
            else -> respuesta.notImplemented()
        }
    }

    /** Lo que suena se corta, y no es una falla: no hay que decirlo de otra forma. */
    fun callar() = terminar(true)

    private fun sonar(mp3: ByteArray, velocidad: Float) {
        try {
            reproductor = MediaPlayer().apply {
                // Con el volumen de la música, como la voz del celular.
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                setDataSource(EnMemoria(mp3))
                setOnPreparedListener {
                    it.playbackParams = it.playbackParams.setSpeed(velocidad)
                    it.start()
                }
                setOnCompletionListener { terminar(true) }
                setOnErrorListener { _, _, _ ->
                    terminar(false)
                    true
                }
                prepareAsync()
            }
        } catch (e: Exception) {
            terminar(false)
        }
    }

    /** [sono]: false si no se pudo, y entonces la dice la voz del celular. */
    private fun terminar(sono: Boolean) {
        reproductor?.release()
        reproductor = null
        val avisar = espera
        espera = null
        avisar?.success(sono)
    }
}

/** El mp3 sin pasar por un archivo: la respuesta dice precios y no tiene por qué quedar guardada. */
private class EnMemoria(private val datos: ByteArray) : MediaDataSource() {
    override fun getSize(): Long = datos.size.toLong()

    override fun readAt(desde: Long, destino: ByteArray, lugar: Int, cuantos: Int): Int {
        if (desde >= datos.size) return -1
        val n = minOf(cuantos, datos.size - desde.toInt())
        System.arraycopy(datos, desde.toInt(), destino, lugar, n)
        return n
    }

    override fun close() = Unit
}

package com.yourorg.deepfake.data.realtime

import android.util.Base64
import com.yourorg.deepfake.BuildConfig
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.TimeUnit

enum class StreamStatus { OFF, CONNECTING, LIVE, TERMINATED }

/** Base64 PCM16 little-endian encoder for audio windows. */
object RealtimePayloads {
    fun pcm16Base64(samples: FloatArray): String {
        val bytes = ByteArray(samples.size * 2)
        for (i in samples.indices) {
            val clamped = samples[i].coerceIn(-1f, 1f)
            val value = if (clamped < 0) (clamped * 0x8000).toInt() else (clamped * 0x7fff).toInt()
            bytes[i * 2] = (value and 0xFF).toByte()
            bytes[i * 2 + 1] = ((value shr 8) and 0xFF).toByte()
        }
        return Base64.encodeToString(bytes, Base64.NO_WRAP)
    }

    fun audioMessage(samples: FloatArray, timestampMs: Long): String = JSONObject()
        .put("type", "audio")
        .put("timestamp_ms", timestampMs)
        .put("sample_rate", 16_000)
        .put("pcm16_base64", pcm16Base64(samples))
        .toString()

    fun videoFrameMessage(jpegBytes: ByteArray, timestampMs: Long): String = JSONObject()
        .put("type", "video_frame")
        .put("timestamp_ms", timestampMs)
        .put("image_base64", Base64.encodeToString(jpegBytes, Base64.NO_WRAP))
        .toString()

    fun websocketUrl(mode: String, baseUrl: String = BuildConfig.API_BASE_URL): String {
        val wsBase = when {
            baseUrl.startsWith("https://") -> "wss://" + baseUrl.removePrefix("https://")
            baseUrl.startsWith("http://") -> "ws://" + baseUrl.removePrefix("http://")
            else -> baseUrl
        }
        return wsBase.trimEnd('/') + "/realtime/$mode"
    }
}

/**
 * One live WebSocket connection. The access token is sent in the first JSON
 * 'start' message, never in the URL. Reconnect policy lives in the ViewModel
 * so it can mark the stream TERMINATED between attempts.
 */
class RealtimeWsClient(
    client: OkHttpClient,
    private val mode: String,
) {
    interface Listener {
        fun onOpen()
        fun onMessage(text: String)
        fun onClosed(code: Int, reason: String)
        fun onFailure(message: String)
    }

    private val client: OkHttpClient = client.newBuilder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.SECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .build()
    @Volatile
    private var socket: WebSocket? = null
    @Volatile
    private var userClosed = false

    fun connect(token: String, listener: Listener) {
        userClosed = false
        val request = Request.Builder().url(RealtimePayloads.websocketUrl(mode)).build()
        val webSocket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                val start = JSONObject()
                    .put("type", "start")
                    .put("token", token)
                    .put("consent", true)
                    .put("mode", mode)
                    .toString()
                webSocket.send(start)
                listener.onOpen()
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                listener.onMessage(text)
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (!userClosed) listener.onClosed(code, reason)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (!userClosed) listener.onFailure(t.message ?: "WebSocket connection failed")
            }
        })
        socket = webSocket
    }

    fun send(text: String): Boolean = socket?.send(text) ?: false

    fun close() {
        userClosed = true
        try {
            socket?.close(1000, "client_stop")
        } catch (_: Exception) {
            // ignore
        }
        socket = null
    }
}

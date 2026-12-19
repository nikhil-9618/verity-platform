package com.yourorg.deepfake.data.ml

import android.content.Context
import android.util.Log
import dagger.hilt.android.qualifiers.ApplicationContext
import org.json.JSONObject
import org.tensorflow.lite.Interpreter
import java.io.FileNotFoundException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.exp
import kotlin.math.sqrt

data class OnDeviceScore(
    val classification: String,
    val score: Double?,
    val latencyMs: Long,
    val reason: String,
    val modelVersion: String,
    val architecture: String,
    val modelStatus: String,
    val thresholdLow: Double,
    val thresholdHigh: Double,
    val provisional: Boolean = true,
    val available: Boolean = true,
)

data class OnDeviceModelInfo(
    val available: Boolean,
    val reason: String?,
    val modelVersion: String,
    val architecture: String,
    val modelStatus: String,
    val thresholdLow: Double,
    val thresholdHigh: Double,
    val temperature: Double,
)

/**
 * Lightweight on-device audio screening using audio_cnn.tflite.
 * Results are always provisional. If the asset or metadata is missing, the
 * scorer reports availability=false and never returns a synthetic score.
 */
@Singleton
class OnDeviceAudioScorer @Inject constructor(@ApplicationContext context: Context) {

    private val interpreter: Interpreter?
    private val thresholdLow: Double
    private val thresholdHigh: Double
    private val temperature: Double
    private val modelVersion: String
    private val architecture: String
    private val modelStatus: String
    private val unavailableReason: String?
    private val inputBuffer: FloatArray = FloatArray(LogMelFeature.N_MELS * LogMelFeature.N_FRAMES)
    private val outputBuffer: Array<FloatArray> = Array(1) { FloatArray(2) }

    init {
        var loadedInterpreter: Interpreter? = null
        var loadedVersion = "unavailable"
        var loadedArchitecture = "cnn_logmel"
        var loadedStatus = "NOT_AVAILABLE"
        var loadedLow = 0.408301
        var loadedHigh = 0.596076
        var loadedTemperature = 0.500076
        var failure: String? = null
        try {
            val metaText = context.assets.open(META_ASSET).bufferedReader().use { it.readText() }
            val meta = JSONObject(metaText)
            loadedVersion = meta.optString("model_version", "unknown")
            loadedArchitecture = meta.optString("architecture", "cnn_logmel")
            loadedStatus = meta.optString("status", "UNKNOWN")
            loadedLow = meta.optDouble("threshold_low", loadedLow)
            loadedHigh = meta.optDouble("threshold_high", loadedHigh)
            loadedTemperature = meta.optDouble("temperature", loadedTemperature)
            val shape = meta.optJSONObject("input")?.optJSONArray("shape")
            val mels = shape?.optInt(1, -1) ?: -1
            val frames = shape?.optInt(2, -1) ?: -1
            if (mels != LogMelFeature.N_MELS || frames != LogMelFeature.N_FRAMES) {
                throw IllegalStateException("Model input shape [1, $mels, $frames] does not match the expected [1, 64, 201].")
            }
            val modelBytes = context.assets.open(MODEL_ASSET).use { it.readBytes() }
            val direct: ByteBuffer = ByteBuffer.allocateDirect(modelBytes.size).order(ByteOrder.nativeOrder())
            direct.put(modelBytes)
            direct.rewind()
            val options = Interpreter.Options().setNumThreads(2)
            loadedInterpreter = Interpreter(direct, options)
            val inputShape = loadedInterpreter.getInputTensor(0).shape()
            val outputShape = loadedInterpreter.getOutputTensor(0).shape()
            if (inputShape.size != 3 || inputShape[1] != LogMelFeature.N_MELS || inputShape[2] != LogMelFeature.N_FRAMES) {
                throw IllegalStateException("TFLite input tensor is ${inputShape.contentToString()}, expected [1, 64, 201].")
            }
            if (outputShape.size != 2 || outputShape[1] != 2) {
                throw IllegalStateException("TFLite output tensor is ${outputShape.contentToString()}, expected [1, 2].")
            }
        } catch (e: FileNotFoundException) {
            failure = "On-device audio model is not available: place audio_cnn.tflite and audio_cnn_meta.json in app/src/main/assets. Backend live analysis can still run."
            loadedInterpreter = null
        } catch (e: Throwable) {
            Log.w("OnDeviceAudioScorer", "Could not load on-device audio model: ${e.javaClass.simpleName}")
            failure = "On-device audio model is unavailable: ${e.message ?: "the asset could not be loaded"}."
            loadedInterpreter = null
        }
        interpreter = loadedInterpreter
        modelVersion = loadedVersion
        architecture = loadedArchitecture
        modelStatus = loadedStatus
        thresholdLow = loadedLow
        thresholdHigh = loadedHigh
        temperature = loadedTemperature
        unavailableReason = failure
    }

    val available: Boolean get() = interpreter != null

    fun info(): OnDeviceModelInfo = OnDeviceModelInfo(
        available = available,
        reason = unavailableReason,
        modelVersion = modelVersion,
        architecture = architecture,
        modelStatus = modelStatus,
        thresholdLow = thresholdLow,
        thresholdHigh = thresholdHigh,
        temperature = temperature,
    )

    /** Scores one 2.0 s, 16 kHz mono window. Returns INCONCLUSIVE when unavailable or silent. */
    @Synchronized
    fun score(samples: FloatArray): OnDeviceScore {
        val started = System.nanoTime()
        fun latency() = (System.nanoTime() - started) / 1_000_000L
        val active = interpreter
        if (active == null) {
            return OnDeviceScore(
                classification = "INCONCLUSIVE",
                score = null,
                latencyMs = latency(),
                reason = unavailableReason ?: "On-device model is unavailable.",
                modelVersion = modelVersion,
                architecture = architecture,
                modelStatus = modelStatus,
                thresholdLow = thresholdLow,
                thresholdHigh = thresholdHigh,
                provisional = true,
                available = false,
            )
        }
        if (samples.size < LogMelFeature.SEGMENT_SAMPLES / 2) {
            return OnDeviceScore(
                classification = "INCONCLUSIVE",
                score = null,
                latencyMs = latency(),
                reason = "Audio window is too short for on-device screening.",
                modelVersion = modelVersion,
                architecture = architecture,
                modelStatus = modelStatus,
                thresholdLow = thresholdLow,
                thresholdHigh = thresholdHigh,
                provisional = true,
            )
        }
        val normalized = LogMelFeature.normalizeWaveform(samples.copyOf(LogMelFeature.SEGMENT_SAMPLES))
        var energy = 0.0
        for (v in normalized) energy += v.toDouble() * v
        val rms = sqrt(energy / normalized.size)
        if (rms < 1e-4) {
            return OnDeviceScore(
                classification = "INCONCLUSIVE",
                score = null,
                latencyMs = latency(),
                reason = "Audio window has insufficient signal.",
                modelVersion = modelVersion,
                architecture = architecture,
                modelStatus = modelStatus,
                thresholdLow = thresholdLow,
                thresholdHigh = thresholdHigh,
                provisional = true,
            )
        }
        return try {
            val mel = LogMelFeature.extract(samples)
            val flat = LogMelFeature.flatten(mel)
            System.arraycopy(flat, 0, inputBuffer, 0, inputBuffer.size)
            active.run(inputBuffer, outputBuffer)
            val logit = outputBuffer[0][1].toDouble()
            val scaled = (logit / temperature.coerceAtLeast(1e-3)).coerceIn(-30.0, 30.0)
            val probability = 1.0 / (1.0 + exp(-scaled))
            val classification = when {
                probability >= thresholdHigh -> "SUSPICIOUS"
                probability <= thresholdLow -> "GENUINE"
                else -> "INCONCLUSIVE"
            }
            OnDeviceScore(
                classification = classification,
                score = probability,
                latencyMs = latency(),
                reason = "On-device single-window screening. Provisional; the backend is required for a final classification.",
                modelVersion = modelVersion,
                architecture = architecture,
                modelStatus = modelStatus,
                thresholdLow = thresholdLow,
                thresholdHigh = thresholdHigh,
                provisional = true,
            )
        } catch (e: Exception) {
            OnDeviceScore(
                classification = "INCONCLUSIVE",
                score = null,
                latencyMs = latency(),
                reason = "On-device inference failed: ${e.message ?: "unknown error"}.",
                modelVersion = modelVersion,
                architecture = architecture,
                modelStatus = modelStatus,
                thresholdLow = thresholdLow,
                thresholdHigh = thresholdHigh,
                provisional = true,
            )
        }
    }

    private companion object {
        const val MODEL_ASSET = "audio_cnn.tflite"
        const val META_ASSET = "audio_cnn_meta.json"
    }
}

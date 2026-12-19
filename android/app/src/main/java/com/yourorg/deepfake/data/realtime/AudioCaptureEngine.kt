package com.yourorg.deepfake.data.realtime

import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.util.Log
import com.yourorg.deepfake.data.ml.LogMelFeature
import com.yourorg.deepfake.data.ml.OnDeviceAudioScorer
import com.yourorg.deepfake.data.ml.OnDeviceScore
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.sqrt

/**
 * Captures 16 kHz mono PCM with AudioRecord, builds overlapping 2 s windows
 * (1 s hop), runs the on-device TFLite screening model, and forwards each
 * window for optional backend provisional re-evaluation. Nothing is written
 * to disk. Start is gated by the caller's consent flag.
 */
@Singleton
class AudioCaptureEngine @Inject constructor(private val scorer: OnDeviceAudioScorer) {

    @Volatile
    private var running = false
    private var thread: Thread? = null

    fun start(
        consent: Boolean,
        onWindow: (samples: FloatArray, onDevice: OnDeviceScore, timestampMs: Long) -> Unit,
        onLevel: (Float) -> Unit,
        onError: (String) -> Unit,
    ) {
        if (!consent) {
            onError("Consent is required before microphone capture can start.")
            return
        }
        if (running) return
        running = true
        val worker = Thread({ captureLoop(onWindow, onLevel, onError) }, "audio-capture")
        worker.isDaemon = true
        thread = worker
        worker.start()
    }

    fun stop() {
        running = false
        thread?.interrupt()
        thread = null
    }

    private fun captureLoop(
        onWindow: (FloatArray, OnDeviceScore, Long) -> Unit,
        onLevel: (Float) -> Unit,
        onError: (String) -> Unit,
    ) {
        var record: AudioRecord? = null
        try {
            val minBuffer = AudioRecord.getMinBufferSize(
                LogMelFeature.SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
            )
            if (minBuffer <= 0) {
                onError("The microphone does not support 16 kHz mono capture on this device.")
                return
            }
            record = AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                LogMelFeature.SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuffer * 3, 64_000),
            )
            if (record.state != AudioRecord.STATE_INITIALIZED) {
                onError("The microphone could not be initialized. Check that no other app is using it.")
                return
            }
            record.startRecording()
            if (record.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
                onError("The microphone did not start recording.")
                return
            }
            val shortBuffer = ShortArray(3200) // 200 ms at 16 kHz
            var rolling = FloatArray(0)
            var sinceEmit = 0
            val startedNs = System.nanoTime()
            while (running && !Thread.currentThread().isInterrupted) {
                val read = record.read(shortBuffer, 0, shortBuffer.size)
                if (read < 0) {
                    if (running) onError("Microphone read failed (code $read).")
                    break
                }
                if (read == 0) continue
                val chunk = FloatArray(read) { shortBuffer[it] / 32768f }
                var energy = 0.0
                for (v in chunk) energy += v.toDouble() * v
                val rms = sqrt(energy / read).toFloat()
                onLevel((rms * 5f).coerceIn(0f, 1f))

                val merged = FloatArray(rolling.size + read)
                rolling.copyInto(merged, 0, 0, rolling.size)
                chunk.copyInto(merged, rolling.size, 0, read)
                rolling = if (merged.size > 48_000) merged.copyOfRange(merged.size - 48_000, merged.size) else merged
                sinceEmit += read

                if (rolling.size >= LogMelFeature.SEGMENT_SAMPLES && sinceEmit >= 16_000) {
                    sinceEmit = 0
                    val window = rolling.copyOfRange(rolling.size - LogMelFeature.SEGMENT_SAMPLES, rolling.size)
                    val timestampMs = ((System.nanoTime() - startedNs) / 1_000_000L).coerceAtLeast(0L)
                    val score = scorer.score(window)
                    onWindow(window, score, timestampMs)
                }
            }
        } catch (e: SecurityException) {
            onError("Microphone permission is missing. Allow microphone access and try again.")
        } catch (e: Exception) {
            if (running) onError("Microphone capture failed: ${e.message ?: e.javaClass.simpleName}")
        } finally {
            running = false
            try {
                record?.stop()
            } catch (_: Exception) {
                // ignore
            }
            try {
                record?.release()
            } catch (_: Exception) {
                // ignore
            }
        }
    }
}

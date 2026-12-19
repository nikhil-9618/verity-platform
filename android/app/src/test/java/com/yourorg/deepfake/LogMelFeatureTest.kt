package com.yourorg.deepfake

import com.yourorg.deepfake.data.ml.LogMelFeature
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

class LogMelFeatureTest {

    /**
     * Golden values computed by the Python reference:
     * normalize_waveform(x) -> log_mel_spectrogram(x) from ml/audio,
     * using torch 2.5.1 / torchaudio with the exported model configuration.
     */
    @Test
    fun matchesPythonReferenceVector() {
        val i = IntArray(LogMelFeature.SEGMENT_SAMPLES) { it }
        val raw = FloatArray(LogMelFeature.SEGMENT_SAMPLES) { n ->
            val idx = i[n].toDouble()
            val value = 0.5 * sin(2.0 * PI * 440.0 * idx / 16000.0) +
                0.3 * sin(2.0 * PI * 1000.0 * idx / 16000.0) +
                0.2 * sin(2.0 * PI * 2500.0 * idx / 16000.0) +
                0.01 * ((i[n] % 97) / 97.0) - 0.05
            value.toFloat()
        }
        val mel = LogMelFeature.extract(raw)
        assertEquals(64, mel.size)
        assertTrue(mel.all { it.size == 201 })

        val golden = mapOf(
            Pair(0, 0) to 16.851516723632812,
            Pair(0, 100) to -31.48402976989746,
            Pair(10, 50) to 27.368335723876953,
            Pair(32, 100) to -29.43279457092285,
            Pair(63, 200) to -6.295834064483643,
            Pair(20, 20) to 4.669014930725098,
            Pair(50, 150) to -34.0334358215332,
        )
        for ((key, expected) in golden) {
            val (m, t) = key
            val actual = mel[m][t].toDouble()
            assertEquals("Mel[$m][$t] differs from Python reference", expected, actual, 0.05)
        }
        var max = -Double.MAX_VALUE
        var min = Double.MAX_VALUE
        var sum = 0.0
        var count = 0
        for (m in 0 until 64) for (t in 0 until 201) {
            val v = mel[m][t].toDouble()
            if (v > max) max = v
            if (v < min) min = v
            sum += v
            count += 1
        }
        assertEquals(33.98276138305664, max, 0.05)
        assertEquals(-45.62993621826172, min, 0.05)
        assertEquals(-17.78269386291504, sum / count, 0.05)
    }

    @Test
    fun silenceIsFlooredAtMinusOneHundredDb() {
        val mel = LogMelFeature.extract(FloatArray(LogMelFeature.SEGMENT_SAMPLES))
        for (m in 0 until 64) for (t in 0 until 201) {
            assertEquals(-100.0, mel[m][t].toDouble(), 1e-3)
        }
    }

    @Test
    fun shortInputIsPaddedAndNormalizationPreservesSilence() {
        val silence = LogMelFeature.normalizeWaveform(FloatArray(100))
        assertTrue(silence.all { abs(it) < 1e-6f })
        val shortClip = FloatArray(8000) { n -> (0.4 * sin(2.0 * PI * 300.0 * n / 16000.0)).toFloat() }
        val mel = LogMelFeature.extract(shortClip)
        assertEquals(64, mel.size)
        assertEquals(201, mel[0].size)
        val flat = LogMelFeature.flatten(mel)
        assertEquals(64 * 201, flat.size)
        assertEquals(mel[0][0], flat[0], 0f)
        assertEquals(mel[63][200], flat[64 * 201 - 1], 0f)
    }

    @Test
    fun normalizationRemovesDcAndScalesPeakToPoint95() {
        val samples = FloatArray(1000) { n -> (0.2f + 0.5f * sin(2.0 * PI * 50.0 * n / 1000.0)).toFloat() }
        val normalized = LogMelFeature.normalizeWaveform(samples)
        var mean = 0.0
        var peak = 0f
        for (v in normalized) {
            mean += v
            if (abs(v) > peak) peak = abs(v)
        }
        assertEquals(0.0, mean / normalized.size, 1e-4)
        assertEquals(0.95f, peak, 1e-4f)
    }
}

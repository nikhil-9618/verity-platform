package com.yourorg.deepfake.data.ml

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Kotlin port of the backend Log-Mel path used by the CNN:
 * 16 kHz mono, remove DC, peak-normalize to 0.95, periodic Hann window of 400
 * samples centered in n_fft=512, hop 160, 64 HTK mels 20-7600 Hz, power
 * spectrum, dB with top_db=80 and floor 1e-10.
 *
 * Output is [64][201] for a 2.0 s window. Unit tests compare it with a vector
 * produced by the Python feature code.
 */
object LogMelFeature {
    const val SAMPLE_RATE = 16_000
    const val N_MELS = 64
    const val N_FFT = 512
    const val WIN_LENGTH = 400
    const val HOP_LENGTH = 160
    const val SEGMENT_SAMPLES = 32_000
    const val N_FRAMES = 201
    const val TOP_DB = 80.0
    const val AMIN = 1e-10

    private const val HALF_FFT = N_FFT / 2
    private const val N_FREQS = HALF_FFT + 1
    private const val N_BITS = 9

    private val bitRev = IntArray(N_FFT) { i ->
        var value = i
        var reversed = 0
        repeat(N_BITS) {
            reversed = (reversed shl 1) or (value and 1)
            value = value shr 1
        }
        reversed
    }
    private val cosTable = FloatArray(HALF_FFT) { cos(2.0 * PI * it / N_FFT).toFloat() }
    private val sinTable = FloatArray(HALF_FFT) { sin(2.0 * PI * it / N_FFT).toFloat() }
    private val hann = FloatArray(WIN_LENGTH) { n -> (0.5 - 0.5 * cos(2.0 * PI * n / WIN_LENGTH)).toFloat() }
    private val windowOffset = (N_FFT - WIN_LENGTH) / 2
    private val melFilters: Array<FloatArray> by lazy { buildMelFilters() }

    /** Remove DC offset and peak-normalize while preserving silence, matching normalize_waveform. */
    fun normalizeWaveform(samples: FloatArray): FloatArray {
        if (samples.isEmpty()) return samples.copyOf()
        var sum = 0.0
        for (v in samples) sum += v
        val mean = (sum / samples.size).toFloat()
        var peak = 0.0f
        for (v in samples) {
            val centered = v - mean
            val abs = if (centered < 0f) -centered else centered
            if (abs > peak) peak = abs
        }
        val scale = if (peak > 1e-6f) 0.95f / peak else 1f
        return FloatArray(samples.size) { (samples[it] - mean) * scale }
    }

    /** Returns raw dB Log-Mel values with shape [64][201]. Input is padded or cropped to 32,000 samples. */
    fun extract(samples: FloatArray): Array<FloatArray> {
        val raw = FloatArray(SEGMENT_SAMPLES)
        val copyCount = minOf(samples.size, SEGMENT_SAMPLES)
        System.arraycopy(samples, 0, raw, 0, copyCount)
        val x = normalizeWaveform(raw)

        val mel = Array(N_MELS) { FloatArray(N_FRAMES) }
        val re = FloatArray(N_FFT)
        val im = FloatArray(N_FFT)
        val power = FloatArray(N_FREQS)

        for (frame in 0 until N_FRAMES) {
            val center = frame * HOP_LENGTH
            val start = center - HALF_FFT
            for (n in 0 until N_FFT) {
                val idx = start + n
                val reflected = when {
                    idx < 0 -> -idx
                    idx >= SEGMENT_SAMPLES -> 2 * SEGMENT_SAMPLES - 2 - idx
                    else -> idx
                }
                val windowIndex = n - windowOffset
                re[n] = if (windowIndex in 0 until WIN_LENGTH) x[reflected] * hann[windowIndex] else 0f
                im[n] = 0f
            }
            fftInPlace(re, im)
            for (k in 0 until N_FREQS) {
                power[k] = re[k] * re[k] + im[k] * im[k]
            }
            for (m in 0 until N_MELS) {
                val filter = melFilters[m]
                var sum = 0f
                for (k in 0 until N_FREQS) sum += filter[k] * power[k]
                mel[m][frame] = sum
            }
        }

        var maxDb = -Double.MAX_VALUE
        for (m in 0 until N_MELS) {
            for (t in 0 until N_FRAMES) {
                val db = 10.0 * log10(max(mel[m][t].toDouble(), AMIN))
                mel[m][t] = db.toFloat()
                if (db > maxDb) maxDb = db
            }
        }
        val floor = (maxDb - TOP_DB).toFloat()
        for (m in 0 until N_MELS) {
            for (t in 0 until N_FRAMES) {
                if (mel[m][t] < floor) mel[m][t] = floor
            }
        }
        return mel
    }

    /** Flatten [64][201] into the TFLite input order [1, 64, 201]. */
    fun flatten(mel: Array<FloatArray>): FloatArray {
        val out = FloatArray(N_MELS * N_FRAMES)
        var index = 0
        for (m in 0 until N_MELS) {
            val row = mel[m]
            for (t in 0 until N_FRAMES) out[index++] = row[t]
        }
        return out
    }

    private fun fftInPlace(re: FloatArray, im: FloatArray) {
        for (i in 0 until N_FFT) {
            val j = bitRev[i]
            if (j > i) {
                val tr = re[i]; re[i] = re[j]; re[j] = tr
                val ti = im[i]; im[i] = im[j]; im[j] = ti
            }
        }
        var size = 2
        while (size <= N_FFT) {
            val half = size / 2
            val step = N_FFT / size
            var start = 0
            while (start < N_FFT) {
                for (k in 0 until half) {
                    val tableIndex = k * step
                    val wr = cosTable[tableIndex]
                    val wi = -sinTable[tableIndex]
                    val a = start + k
                    val b = a + half
                    val tr = re[b] * wr - im[b] * wi
                    val ti = re[b] * wi + im[b] * wr
                    re[b] = re[a] - tr
                    im[b] = im[a] - ti
                    re[a] += tr
                    im[a] += ti
                }
                start += size
            }
            size *= 2
        }
    }

    private fun hzToMel(hz: Double): Double = 2595.0 * kotlin.math.log10(1.0 + hz / 700.0)
    private fun melToHz(mel: Double): Double = 700.0 * (10.0.pow(mel / 2595.0) - 1.0)

    private fun buildMelFilters(): Array<FloatArray> {
        val fMin = 20.0
        val fMax = 7600.0
        val points = DoubleArray(N_MELS + 2) { i ->
            melToHz(hzToMel(fMin) + (hzToMel(fMax) - hzToMel(fMin)) * i / (N_MELS + 1).toDouble())
        }
        val freqs = DoubleArray(N_FREQS) { k -> k * SAMPLE_RATE / N_FFT.toDouble() }
        return Array(N_MELS) { m ->
            val left = points[m]
            val center = points[m + 1]
            val right = points[m + 2]
            FloatArray(N_FREQS) { k ->
                val f = freqs[k]
                val value = when {
                    f in left..center && center > left -> (f - left) / (center - left)
                    f > center && f <= right && right > center -> (right - f) / (right - center)
                    else -> 0.0
                }
                value.toFloat()
            }
        }
    }
}

package com.yourorg.deepfake.domain.model

data class MediaInfo(
    val id: Long,
    val originalFilename: String?,
    val contentType: String?,
    val extension: String?,
    val sizeBytes: Long?,
    val sha256: String?,
    val durationSeconds: Double?,
    val sampleRate: Int?,
    val channels: Int?,
    val width: Int?,
    val height: Int?,
    val fps: Double?,
    val frameCount: Int?,
    val createdAt: String?,
    val expiresAt: String?,
)

data class AudioSegment(
    val index: Int,
    val startSeconds: Double,
    val endSeconds: Double,
    val classification: String,
    val score: Double?,
)

data class WaveBucket(val t: Double, val min: Double, val max: Double)

data class SpectrogramData(
    val values: List<List<Float>>,
    val melBins: Int,
    val timeBins: Int,
    val dbMin: Double,
    val dbMax: Double,
)

/**
 * Audio-only analysis finding. It has no video fields and is never merged with
 * a video finding into one score.
 */
data class AudioResult(
    val analysisId: Long,
    val jobId: String,
    val classification: String,
    val score: Double?,
    val reason: String?,
    val scoreInterpretation: String?,
    val scoreIsCalibratedProbability: Boolean,
    val thresholdLow: Double,
    val thresholdHigh: Double,
    val aggregation: String?,
    val modelVersion: String?,
    val architecture: String?,
    val modelStatus: String?,
    val dataset: String?,
    val datasetKind: String?,
    val processingMs: Double?,
    val durationSeconds: Double?,
    val sampleRate: Int?,
    val originalSampleRate: Int?,
    val originalChannels: Int?,
    val windowSeconds: Double?,
    val hopSeconds: Double?,
    val segments: List<AudioSegment>,
    val waveform: List<WaveBucket>,
    val waveformDuration: Double?,
    val spectrogram: SpectrogramData?,
    val flags: List<String>,
    val limitations: List<String>,
    val reportId: String?,
    val media: MediaInfo?,
)

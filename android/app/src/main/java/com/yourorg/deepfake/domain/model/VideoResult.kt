package com.yourorg.deepfake.domain.model

data class EvidenceInfo(
    val id: Long,
    val type: String?,
    val label: String?,
    val startSeconds: Double?,
    val endSeconds: Double?,
    val frameIndex: Int?,
    val score: Double?,
    val description: String?,
    val hasArtifact: Boolean,
    val artifactUrl: String?,
)

data class VideoFrameResult(
    val timestampSeconds: Double,
    val frameIndex: Int?,
    val faceDetected: Boolean,
    val faceConfidence: Double?,
    val score: Double?,
    val classification: String,
)

data class SuspiciousTimestamp(
    val timestampSeconds: Double?,
    val frameIndex: Int?,
    val score: Double?,
)

data class VideoInfoSummary(
    val width: Int?,
    val height: Int?,
    val fps: Double?,
    val durationSeconds: Double?,
    val frameCount: Int?,
    val sampledFrames: Int?,
    val faceFrames: Int?,
    val samplingIntervalSeconds: Double?,
    val faceDetector: String?,
)

/**
 * Video-only analysis finding. It has no audio fields and is never merged with
 * an audio finding into one score.
 */
data class VideoResult(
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
    val videoInfo: VideoInfoSummary,
    val timeline: List<VideoFrameResult>,
    val suspiciousFrames: List<VideoFrameResult>,
    val suspiciousTimestamps: List<SuspiciousTimestamp>,
    val evidence: List<EvidenceInfo>,
    val flags: List<String>,
    val limitations: List<String>,
    val reportId: String?,
    val media: MediaInfo?,
)

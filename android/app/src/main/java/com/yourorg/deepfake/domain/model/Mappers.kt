package com.yourorg.deepfake.domain.model

import com.yourorg.deepfake.data.api.AudioResultDto
import com.yourorg.deepfake.data.api.EvidenceDto
import com.yourorg.deepfake.data.api.MediaDto
import com.yourorg.deepfake.data.api.VideoResultDto

fun MediaDto.toDomain(): MediaInfo = MediaInfo(
    id = id,
    originalFilename = originalFilename,
    contentType = contentType,
    extension = extension,
    sizeBytes = sizeBytes,
    sha256 = sha256,
    durationSeconds = durationSeconds,
    sampleRate = sampleRate,
    channels = channels,
    width = width,
    height = height,
    fps = fps,
    frameCount = frameCount,
    createdAt = createdAt,
    expiresAt = expiresAt,
)

fun EvidenceDto.toDomain(): EvidenceInfo = EvidenceInfo(
    id = id,
    type = type,
    label = label,
    startSeconds = startSeconds,
    endSeconds = endSeconds,
    frameIndex = frameIndex,
    score = score,
    description = description,
    hasArtifact = hasArtifact,
    artifactUrl = artifactUrl,
)

fun AudioResultDto.toDomain(analysisId: Long, fallbackJobId: String): AudioResult = AudioResult(
    analysisId = analysisId,
    jobId = jobId ?: fallbackJobId,
    classification = classification,
    score = score,
    reason = reason,
    scoreInterpretation = scoreInterpretation,
    scoreIsCalibratedProbability = scoreIsCalibratedProbability,
    thresholdLow = thresholdLow,
    thresholdHigh = thresholdHigh,
    aggregation = aggregation,
    modelVersion = modelVersion,
    architecture = architecture,
    modelStatus = modelStatus,
    dataset = dataset,
    datasetKind = datasetKind,
    processingMs = processingMs,
    durationSeconds = durationSeconds,
    sampleRate = sampleRate,
    originalSampleRate = originalSampleRate,
    originalChannels = originalChannels,
    windowSeconds = windowSeconds,
    hopSeconds = hopSeconds,
    segments = segments.mapIndexed { index, segment ->
        AudioSegment(
            index = segment.index ?: index,
            startSeconds = segment.startSeconds,
            endSeconds = segment.endSeconds,
            classification = segment.classification,
            score = segment.score,
        )
    },
    waveform = waveform?.buckets?.map { WaveBucket(it.t, it.min, it.max) } ?: emptyList(),
    waveformDuration = waveform?.duration ?: durationSeconds,
    spectrogram = spectrogram?.takeIf { it.values.isNotEmpty() }?.let {
        SpectrogramData(
            values = it.values,
            melBins = it.melBins ?: it.values.size,
            timeBins = it.timeBins ?: it.values.firstOrNull()?.size ?: 0,
            dbMin = it.dbMin ?: 0.0,
            dbMax = it.dbMax ?: 0.0,
        )
    },
    flags = flags,
    limitations = limitations.ifEmpty {
        listOf("Detection is not identity proof. Cross-dataset performance may degrade.")
    },
    reportId = reportId,
    media = media?.toDomain(),
)

fun VideoResultDto.toDomain(analysisId: Long, fallbackJobId: String): VideoResult {
    fun mapNumber(key: String): Double? = (video[key] as? Number)?.toDouble()
    fun mapInt(key: String): Int? = (video[key] as? Number)?.toInt()
    val frames = timeline.map { entry ->
        VideoFrameResult(
            timestampSeconds = entry.timestampSeconds ?: 0.0,
            frameIndex = entry.frameIndex,
            faceDetected = entry.faceDetected,
            faceConfidence = entry.faceConfidence,
            score = entry.score,
            classification = entry.classification,
        )
    }
    val suspicious = suspiciousFrames.map { entry ->
        VideoFrameResult(
            timestampSeconds = entry.timestampSeconds ?: 0.0,
            frameIndex = entry.frameIndex,
            faceDetected = entry.faceDetected,
            faceConfidence = entry.faceConfidence,
            score = entry.score,
            classification = entry.classification,
        )
    }
    val info = VideoInfoSummary(
        width = mapInt("width"),
        height = mapInt("height"),
        fps = mapNumber("fps"),
        durationSeconds = mapNumber("duration_seconds"),
        frameCount = mapInt("frame_count"),
        sampledFrames = mapInt("sampled_frames"),
        faceFrames = mapInt("face_frames"),
        samplingIntervalSeconds = mapNumber("sampling_interval_seconds"),
        faceDetector = video["face_detector"] as? String,
    )
    return VideoResult(
        analysisId = analysisId,
        jobId = jobId ?: fallbackJobId,
        classification = classification,
        score = score,
        reason = reason,
        scoreInterpretation = scoreInterpretation,
        scoreIsCalibratedProbability = scoreIsCalibratedProbability,
        thresholdLow = thresholdLow,
        thresholdHigh = thresholdHigh,
        aggregation = aggregation,
        modelVersion = modelVersion,
        architecture = architecture,
        modelStatus = modelStatus,
        dataset = dataset,
        datasetKind = datasetKind,
        processingMs = processingMs,
        videoInfo = info,
        timeline = frames,
        suspiciousFrames = suspicious,
        suspiciousTimestamps = suspiciousTimestamps.map { SuspiciousTimestamp(it.timestampSeconds, it.frameIndex, it.score) },
        evidence = evidence.map { it.toDomain() },
        flags = flags,
        limitations = limitations.ifEmpty {
            listOf("Detection is not identity proof. Cross-dataset performance may degrade.")
        },
        reportId = reportId,
        media = media?.toDomain(),
    )
}

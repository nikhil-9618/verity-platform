package com.yourorg.deepfake.data.api

import com.squareup.moshi.Json

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------

data class CodeLoginRequest(val code: String, val password: String)

data class CodeRegisterRequest(
    @Json(name = "full_name") val fullName: String,
    val code: String,
    val password: String,
)

data class UserDto(
    val id: Long,
    val email: String,
    @Json(name = "login_code") val loginCode: String? = null,
    @Json(name = "full_name") val fullName: String? = null,
    val role: String? = null,
    @Json(name = "is_active") val isActive: Boolean = true,
    @Json(name = "created_at") val createdAt: String? = null,
)

data class AuthResponse(
    @Json(name = "access_token") val accessToken: String,
    @Json(name = "token_type") val tokenType: String = "bearer",
    @Json(name = "expires_in") val expiresIn: Int = 0,
    val user: UserDto,
)

data class MessageResponse(val message: String? = null)

// ---------------------------------------------------------------------------
// Media and analysis jobs
// ---------------------------------------------------------------------------

data class MediaDto(
    val id: Long,
    @Json(name = "media_type") val mediaType: String,
    @Json(name = "original_filename") val originalFilename: String? = null,
    @Json(name = "content_type") val contentType: String? = null,
    val extension: String? = null,
    @Json(name = "size_bytes") val sizeBytes: Long? = null,
    val sha256: String? = null,
    @Json(name = "duration_seconds") val durationSeconds: Double? = null,
    @Json(name = "sample_rate") val sampleRate: Int? = null,
    val channels: Int? = null,
    val width: Int? = null,
    val height: Int? = null,
    val fps: Double? = null,
    @Json(name = "frame_count") val frameCount: Int? = null,
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "expires_at") val expiresAt: String? = null,
    @Json(name = "content_url") val contentUrl: String? = null,
    @Json(name = "content_url_expires_in_seconds") val contentUrlExpiresInSeconds: Int? = 300,
)

data class AnalyzeRequest(@Json(name = "media_id") val mediaId: Long)

data class AnalyzeQueuedDto(
    @Json(name = "job_id") val jobId: String? = null,
    @Json(name = "analysis_id") val analysisId: Long,
    val status: String = "QUEUED",
    @Json(name = "media_type") val mediaType: String? = null,
    val message: String? = null,
)

data class EvidenceDto(
    val id: Long,
    @Json(name = "job_id") val jobId: String? = null,
    @Json(name = "media_type") val mediaType: String? = null,
    val type: String? = null,
    val label: String? = null,
    @Json(name = "start_seconds") val startSeconds: Double? = null,
    @Json(name = "end_seconds") val endSeconds: Double? = null,
    @Json(name = "frame_index") val frameIndex: Int? = null,
    val score: Double? = null,
    val description: String? = null,
    val metadata: Map<String, Any?> = emptyMap(),
    @Json(name = "has_artifact") val hasArtifact: Boolean = false,
    @Json(name = "artifact_url") val artifactUrl: String? = null,
    @Json(name = "created_at") val createdAt: String? = null,
)

data class SegmentDto(
    val index: Int? = null,
    @Json(name = "start_seconds") val startSeconds: Double = 0.0,
    @Json(name = "end_seconds") val endSeconds: Double = 0.0,
    val score: Double? = null,
    val classification: String = "INCONCLUSIVE",
    val logit: Double? = null,
)

data class WaveBucketDto(val t: Double = 0.0, val min: Double = 0.0, val max: Double = 0.0)

data class WaveformDto(
    val buckets: List<WaveBucketDto> = emptyList(),
    val duration: Double? = null,
    @Json(name = "sample_rate") val sampleRate: Int? = null,
)

data class SpectrogramDto(
    val values: List<List<Float>> = emptyList(),
    @Json(name = "mel_bins") val melBins: Int? = null,
    @Json(name = "time_bins") val timeBins: Int? = null,
    @Json(name = "duration_seconds") val durationSeconds: Double? = null,
    @Json(name = "db_min") val dbMin: Double? = null,
    @Json(name = "db_max") val dbMax: Double? = null,
    val scale: String? = null,
)

data class AudioResultDto(
    @Json(name = "job_id") val jobId: String? = null,
    @Json(name = "analysis_id") val analysisId: Long? = null,
    @Json(name = "media_type") val mediaType: String = "audio",
    val status: String? = null,
    val media: MediaDto? = null,
    @Json(name = "report_id") val reportId: String? = null,
    val classification: String = "INCONCLUSIVE",
    val score: Double? = null,
    val reason: String? = null,
    @Json(name = "score_interpretation") val scoreInterpretation: String? = null,
    @Json(name = "score_is_calibrated_probability") val scoreIsCalibratedProbability: Boolean = false,
    @Json(name = "threshold_low") val thresholdLow: Double = 0.0,
    @Json(name = "threshold_high") val thresholdHigh: Double = 0.0,
    val aggregation: String? = null,
    @Json(name = "model_version") val modelVersion: String? = null,
    val architecture: String? = null,
    @Json(name = "model_status") val modelStatus: String? = null,
    val dataset: String? = null,
    @Json(name = "dataset_kind") val datasetKind: String? = null,
    @Json(name = "processing_ms") val processingMs: Double? = null,
    @Json(name = "duration_seconds") val durationSeconds: Double? = null,
    @Json(name = "sample_rate") val sampleRate: Int? = null,
    @Json(name = "original_sample_rate") val originalSampleRate: Int? = null,
    @Json(name = "original_channels") val originalChannels: Int? = null,
    val decoder: String? = null,
    @Json(name = "window_seconds") val windowSeconds: Double? = null,
    @Json(name = "hop_seconds") val hopSeconds: Double? = null,
    val segments: List<SegmentDto> = emptyList(),
    @Json(name = "suspicious_timestamps") val suspiciousTimestamps: List<Any?> = emptyList(),
    val waveform: WaveformDto? = null,
    val spectrogram: SpectrogramDto? = null,
    val features: Map<String, Any?> = emptyMap(),
    val flags: List<String> = emptyList(),
    val limitations: List<String> = emptyList(),
    val evidence: List<EvidenceDto> = emptyList(),
)

data class TimelineEntryDto(
    @Json(name = "timestamp_seconds") val timestampSeconds: Double? = null,
    @Json(name = "frame_index") val frameIndex: Int? = null,
    @Json(name = "face_detected") val faceDetected: Boolean = false,
    @Json(name = "face_confidence") val faceConfidence: Double? = null,
    val score: Double? = null,
    val classification: String = "INCONCLUSIVE",
    @Json(name = "face_box") val faceBox: Map<String, Any?>? = null,
)

data class SuspiciousTimestampDto(
    @Json(name = "timestamp_seconds") val timestampSeconds: Double? = null,
    @Json(name = "frame_index") val frameIndex: Int? = null,
    val score: Double? = null,
)

data class VideoResultDto(
    @Json(name = "job_id") val jobId: String? = null,
    @Json(name = "analysis_id") val analysisId: Long? = null,
    @Json(name = "media_type") val mediaType: String = "video",
    val status: String? = null,
    val media: MediaDto? = null,
    @Json(name = "report_id") val reportId: String? = null,
    val classification: String = "INCONCLUSIVE",
    val score: Double? = null,
    val reason: String? = null,
    @Json(name = "score_interpretation") val scoreInterpretation: String? = null,
    @Json(name = "score_is_calibrated_probability") val scoreIsCalibratedProbability: Boolean = false,
    @Json(name = "threshold_low") val thresholdLow: Double = 0.0,
    @Json(name = "threshold_high") val thresholdHigh: Double = 0.0,
    val aggregation: String? = null,
    @Json(name = "model_version") val modelVersion: String? = null,
    val architecture: String? = null,
    @Json(name = "model_status") val modelStatus: String? = null,
    val dataset: String? = null,
    @Json(name = "dataset_kind") val datasetKind: String? = null,
    @Json(name = "processing_ms") val processingMs: Double? = null,
    val video: Map<String, Any?> = emptyMap(),
    val timeline: List<TimelineEntryDto> = emptyList(),
    @Json(name = "suspicious_frames") val suspiciousFrames: List<TimelineEntryDto> = emptyList(),
    @Json(name = "suspicious_timestamps") val suspiciousTimestamps: List<SuspiciousTimestampDto> = emptyList(),
    @Json(name = "temporal_consistency") val temporalConsistency: Map<String, Any?> = emptyMap(),
    val flags: List<String> = emptyList(),
    val limitations: List<String> = emptyList(),
    val evidence: List<EvidenceDto> = emptyList(),
)

data class JobSummaryDto(
    val id: Long,
    @Json(name = "job_id") val jobId: String? = null,
    @Json(name = "media_id") val mediaId: Long? = null,
    @Json(name = "media_type") val mediaType: String = "AUDIO",
    val status: String = "QUEUED",
    @Json(name = "original_filename") val originalFilename: String? = null,
    val classification: String? = null,
    val score: Double? = null,
    @Json(name = "error_message") val errorMessage: String? = null,
    @Json(name = "queued_at") val queuedAt: String? = null,
    @Json(name = "started_at") val startedAt: String? = null,
    @Json(name = "completed_at") val completedAt: String? = null,
    @Json(name = "processing_ms") val processingMs: Double? = null,
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "report_id") val reportId: String? = null,
)

data class AnalysisJobDetailDto(
    val id: Long,
    @Json(name = "job_id") val jobId: String? = null,
    @Json(name = "media_id") val mediaId: Long? = null,
    @Json(name = "media_type") val mediaType: String = "AUDIO",
    val status: String = "QUEUED",
    @Json(name = "original_filename") val originalFilename: String? = null,
    val classification: String? = null,
    val score: Double? = null,
    @Json(name = "error_message") val errorMessage: String? = null,
    @Json(name = "queued_at") val queuedAt: String? = null,
    @Json(name = "started_at") val startedAt: String? = null,
    @Json(name = "completed_at") val completedAt: String? = null,
    @Json(name = "processing_ms") val processingMs: Double? = null,
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "report_id") val reportId: String? = null,
    val media: MediaDto? = null,
    @Json(name = "audio_result") val audioResult: AudioResultDto? = null,
    @Json(name = "video_result") val videoResult: VideoResultDto? = null,
    val limitations: String? = null,
)

data class JobListResponse(val items: List<JobSummaryDto> = emptyList(), val total: Int = 0)

data class SuspiciousFindingsDto(val audio: Int = 0, val video: Int = 0, val note: String? = null)

data class ProcessingStatsDto(
    @Json(name = "average_ms") val averageMs: Double? = null,
    @Json(name = "completed_with_timing") val completedWithTiming: Int = 0,
)

data class AnalysisSummaryDto(
    @Json(name = "total_analyses") val totalAnalyses: Int = 0,
    @Json(name = "by_media_type") val byMediaType: Map<String, Int> = emptyMap(),
    @Json(name = "by_status") val byStatus: Map<String, Int> = emptyMap(),
    @Json(name = "audio_classifications") val audioClassifications: Map<String, Int> = emptyMap(),
    @Json(name = "video_classifications") val videoClassifications: Map<String, Int> = emptyMap(),
    @Json(name = "suspicious_findings") val suspiciousFindings: SuspiciousFindingsDto = SuspiciousFindingsDto(),
    val processing: ProcessingStatsDto = ProcessingStatsDto(),
    val recent: List<JobSummaryDto> = emptyList(),
    val defaults: Map<String, String> = emptyMap(),
)

// ---------------------------------------------------------------------------
// Verification
// ---------------------------------------------------------------------------

data class TrustedIdentityDto(
    val id: Long,
    val kind: String,
    val label: String,
    val identifier: String,
    @Json(name = "is_active") val isActive: Boolean = true,
    @Json(name = "has_enrollment_secret") val hasEnrollmentSecret: Boolean = false,
    @Json(name = "created_at") val createdAt: String? = null,
)

data class IdentityListResponse(val items: List<TrustedIdentityDto> = emptyList(), val count: Int = 0)

data class IdentityCreateRequest(val kind: String, val label: String, val identifier: String)

data class IdentityCreateResponse(
    val identity: TrustedIdentityDto,
    @Json(name = "enrollment_code") val enrollmentCode: String? = null,
    @Json(name = "enrollment_notice") val enrollmentNotice: String? = null,
)

data class SessionCreateRequest(
    @Json(name = "claimed_identity") val claimedIdentity: String,
    val channel: String,
    @Json(name = "request_text") val requestText: String,
    @Json(name = "verification_method") val verificationMethod: String,
    @Json(name = "trusted_identity_id") val trustedIdentityId: Long,
    @Json(name = "audio_job_id") val audioJobId: Long? = null,
    @Json(name = "video_job_id") val videoJobId: Long? = null,
)

data class VerificationEventRequest(
    @Json(name = "event_type") val eventType: String,
    val code: String? = null,
    val reference: String? = null,
    val outcome: String? = null,
    val attested: Boolean? = null,
    @Json(name = "enrollment_code") val enrollmentCode: String? = null,
)

data class MediaFindingDto(
    val classification: String = "NOT_AVAILABLE",
    val score: Double? = null,
    @Json(name = "score_is_calibrated_probability") val scoreIsCalibratedProbability: Boolean? = null,
    @Json(name = "job_id") val jobId: String? = null,
    val status: String? = null,
    @Json(name = "model_status") val modelStatus: String? = null,
    @Json(name = "model_version") val modelVersion: String? = null,
    val architecture: String? = null,
)

data class MediaFindingsDto(
    val audio: MediaFindingDto = MediaFindingDto(),
    val video: MediaFindingDto = MediaFindingDto(),
)

data class IndicatorDetailDto(
    val code: String = "",
    val title: String = "",
    val severity: String = "medium",
    val explanation: String = "",
    @Json(name = "matched_terms") val matchedTerms: List<String> = emptyList(),
    @Json(name = "rule_based") val ruleBased: Boolean = true,
)

data class ChallengeDto(val code: String? = null, @Json(name = "expires_at") val expiresAt: String? = null, val instruction: String? = null)

data class CallbackDto(
    val reference: String? = null,
    @Json(name = "registered_identifier_masked") val registeredIdentifierMasked: String? = null,
    @Json(name = "contact_label") val contactLabel: String? = null,
    val instruction: String? = null,
)

data class RegisteredStepDto(
    @Json(name = "registered_identity") val registeredIdentity: String? = null,
    @Json(name = "registered_identifier_masked") val registeredIdentifierMasked: String? = null,
    val instruction: String? = null,
)

data class VerificationResultDto(
    @Json(name = "verified_at") val verifiedAt: String? = null,
    val note: String? = null,
    @Json(name = "failed_attempts") val failedAttempts: Int = 0,
    @Json(name = "max_attempts") val maxAttempts: Int = 5,
)

data class VerificationEventDto(
    val id: Long,
    @Json(name = "event_type") val eventType: String = "",
    val outcome: String? = null,
    val detail: String? = null,
    @Json(name = "actor_id") val actorId: Long? = null,
    @Json(name = "created_at") val createdAt: String? = null,
)

data class VerificationSessionSummaryDto(
    val id: Long,
    @Json(name = "session_id") val sessionId: String? = null,
    @Json(name = "claimed_identity") val claimedIdentity: String = "",
    val channel: String? = null,
    @Json(name = "verification_method") val verificationMethod: String? = null,
    val status: String = "PENDING",
    @Json(name = "request_indicators") val requestIndicators: List<String> = emptyList(),
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "expires_at") val expiresAt: String? = null,
    @Json(name = "verified_at") val verifiedAt: String? = null,
    @Json(name = "report_id") val reportId: String? = null,
)

data class VerificationSessionListResponse(val items: List<VerificationSessionSummaryDto> = emptyList(), val count: Int = 0)

data class VerificationSessionDetailDto(
    val id: Long,
    @Json(name = "session_id") val sessionId: String? = null,
    val status: String = "PENDING",
    @Json(name = "identity_status") val identityStatus: String = "PENDING",
    @Json(name = "claimed_identity") val claimedIdentity: String = "",
    val channel: String = "OTHER",
    @Json(name = "request_text") val requestText: String = "",
    @Json(name = "verification_method") val verificationMethod: String = "TRUSTED_CALLBACK",
    @Json(name = "verification_method_label") val verificationMethodLabel: String? = null,
    @Json(name = "trusted_identity") val trustedIdentity: TrustedIdentityDto? = null,
    @Json(name = "media_findings") val mediaFindings: MediaFindingsDto = MediaFindingsDto(),
    @Json(name = "request_indicators") val requestIndicators: List<String> = emptyList(),
    @Json(name = "indicator_details") val indicatorDetails: List<IndicatorDetailDto> = emptyList(),
    @Json(name = "recommended_action") val recommendedAction: List<String> = emptyList(),
    val challenge: ChallengeDto? = null,
    val callback: CallbackDto? = null,
    @Json(name = "registered_identity_step") val registeredIdentityStep: RegisteredStepDto? = null,
    @Json(name = "verification_result") val verificationResult: VerificationResultDto = VerificationResultDto(),
    @Json(name = "expires_at") val expiresAt: String? = null,
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "updated_at") val updatedAt: String? = null,
    val events: List<VerificationEventDto> = emptyList(),
    @Json(name = "report_id") val reportId: String? = null,
    val limitations: List<String> = emptyList(),
    val note: String? = null,
)

// ---------------------------------------------------------------------------
// Reports and models
// ---------------------------------------------------------------------------

data class ReportSummaryDto(
    val id: Long,
    @Json(name = "report_id") val reportId: String,
    val kind: String = "ANALYSIS",
    val title: String = "",
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "updated_at") val updatedAt: String? = null,
    @Json(name = "analysis_job_id") val analysisJobId: String? = null,
    @Json(name = "verification_session_id") val verificationSessionId: String? = null,
)

data class ReportListResponse(val items: List<ReportSummaryDto> = emptyList(), val count: Int = 0)

data class ReportSnapshotDto(
    val id: Long? = null,
    @Json(name = "report_id") val reportId: String? = null,
    val kind: String? = null,
    val title: String? = null,
    @Json(name = "created_at") val createdAt: String? = null,
    @Json(name = "generated_at") val generatedAt: String? = null,
    val disclaimer: String? = null,
    val analysis: Map<String, Any?>? = null,
    val verification: Map<String, Any?>? = null,
    @Json(name = "audio_findings") val audioFindings: Map<String, Any?>? = null,
    @Json(name = "video_findings") val videoFindings: Map<String, Any?>? = null,
    @Json(name = "media_findings") val mediaFindings: Map<String, Any?>? = null,
    @Json(name = "evidence_references") val evidenceReferences: List<Map<String, Any?>> = emptyList(),
    @Json(name = "model_information") val modelInformation: List<Map<String, Any?>> = emptyList(),
    val limitations: List<String> = emptyList(),
    @Json(name = "linked_verification_sessions") val linkedVerificationSessions: List<Map<String, Any?>> = emptyList(),
)

data class MetricsDto(
    val samples: Int? = null,
    val threshold: Double? = null,
    val accuracy: Double? = null,
    val precision: Double? = null,
    val recall: Double? = null,
    val f1: Double? = null,
    val far: Double? = null,
    val frr: Double? = null,
    @Json(name = "roc_auc") val rocAuc: Double? = null,
    @Json(name = "average_precision") val averagePrecision: Double? = null,
    val eer: Double? = null,
)

data class ModelEntryDto(
    val architecture: String = "",
    val status: String = "UNKNOWN",
    @Json(name = "model_version") val modelVersion: String? = null,
    @Json(name = "weights_present") val weightsPresent: Boolean? = null,
    @Json(name = "metadata_present") val metadataPresent: Boolean? = null,
    @Json(name = "is_default") val isDefault: Boolean? = null,
    val dataset: String? = null,
    @Json(name = "dataset_kind") val datasetKind: String? = null,
    @Json(name = "threshold_low") val thresholdLow: Double? = null,
    @Json(name = "threshold_high") val thresholdHigh: Double? = null,
    @Json(name = "metrics_scope") val metricsScope: String? = null,
    @Json(name = "validation_metrics") val validationMetrics: MetricsDto? = null,
    @Json(name = "test_metrics") val testMetrics: MetricsDto? = null,
    val notes: String? = null,
)

data class ModelsPayloadDto(
    val audio: List<ModelEntryDto> = emptyList(),
    val video: List<ModelEntryDto> = emptyList(),
    val defaults: Map<String, String> = emptyMap(),
    val datasets: Map<String, String> = emptyMap(),
    @Json(name = "separation_policy") val separationPolicy: String? = null,
)

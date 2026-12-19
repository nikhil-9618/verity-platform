package com.yourorg.deepfake.data.repository

import com.squareup.moshi.Moshi
import com.yourorg.deepfake.data.api.DeepfakeApi
import com.yourorg.deepfake.data.api.IdentityCreateRequest
import com.yourorg.deepfake.data.api.IdentityCreateResponse
import com.yourorg.deepfake.data.api.JobSummaryDto
import com.yourorg.deepfake.data.api.SessionCreateRequest
import com.yourorg.deepfake.data.api.TrustedIdentityDto
import com.yourorg.deepfake.data.api.VerificationEventRequest
import com.yourorg.deepfake.data.api.VerificationSessionDetailDto
import com.yourorg.deepfake.data.api.VerificationSessionSummaryDto
import com.yourorg.deepfake.data.api.apiCall
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class VerificationRepository @Inject constructor(
    private val api: DeepfakeApi,
    private val moshi: Moshi,
) {
    suspend fun listIdentities(): List<TrustedIdentityDto> = apiCall(moshi) { api.getIdentities().items }

    suspend fun createIdentity(kind: String, label: String, identifier: String): IdentityCreateResponse =
        apiCall(moshi) { api.createIdentity(IdentityCreateRequest(kind, label.trim(), identifier.trim())) }

    suspend fun deleteIdentity(identityId: Long) {
        apiCall(moshi) { api.deleteIdentity(identityId) }
    }

    suspend fun listSessions(limit: Int = 30): List<VerificationSessionSummaryDto> =
        apiCall(moshi) { api.getVerificationSessions(limit).items }

    suspend fun createSession(
        claimedIdentity: String,
        channel: String,
        requestText: String,
        method: String,
        trustedIdentityId: Long,
        audioAnalysisId: Long?,
        videoAnalysisId: Long?,
    ): VerificationSessionDetailDto = apiCall(moshi) {
        api.createVerificationSession(
            SessionCreateRequest(
                claimedIdentity = claimedIdentity.trim(),
                channel = channel,
                requestText = requestText.trim(),
                verificationMethod = method,
                trustedIdentityId = trustedIdentityId,
                audioJobId = audioAnalysisId,
                videoJobId = videoAnalysisId,
            )
        )
    }

    suspend fun getSession(sessionId: Long): VerificationSessionDetailDto = apiCall(moshi) { api.getVerificationSession(sessionId) }

    suspend fun recordEvent(sessionId: Long, request: VerificationEventRequest): VerificationSessionDetailDto =
        apiCall(moshi) { api.recordVerificationEvent(sessionId, request) }

    suspend fun completedJobs(): List<JobSummaryDto> =
        apiCall(moshi) { api.getHistory(limit = 100, status = "COMPLETED").items }

    suspend fun pendingSessionCount(): Int = listSessions(limit = 100).count { it.status == "PENDING" }
}

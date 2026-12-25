package com.yourorg.deepfake.data.api

import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Path
import retrofit2.http.Query
import retrofit2.http.Streaming
import retrofit2.http.Url

/** All app API calls. Paths are relative to the configured /api/v1/ base URL. */
interface DeepfakeApi {

    @POST("auth/code-login")
    suspend fun login(@Body body: CodeLoginRequest): AuthResponse

    @POST("auth/code-register")
    suspend fun register(@Body body: CodeRegisterRequest): AuthResponse

    @POST("auth/logout")
    suspend fun logout(@Body body: Map<String, String> = emptyMap()): MessageResponse

    @GET("auth/me")
    suspend fun me(): UserDto

    @Multipart
    @POST("media/upload")
    suspend fun uploadMedia(
        @Part("media_type") mediaType: RequestBody,
        @Part file: MultipartBody.Part,
    ): MediaDto

    @POST("audio/analyze")
    suspend fun analyzeAudio(@Body body: AnalyzeRequest): AnalyzeQueuedDto

    @POST("video/analyze")
    suspend fun analyzeVideo(@Body body: AnalyzeRequest): AnalyzeQueuedDto

    @GET("analysis/{analysisId}")
    suspend fun getAnalysis(@Path("analysisId") analysisId: Long): AnalysisJobDetailDto

    @GET("analysis/summary")
    suspend fun getSummary(): AnalysisSummaryDto

    @GET("analysis/history")
    suspend fun getHistory(
        @Query("limit") limit: Int = 20,
        @Query("offset") offset: Int = 0,
        @Query("media_type") mediaType: String? = null,
        @Query("status") status: String? = null,
        @Query("classification") classification: String? = null,
    ): JobListResponse

    @GET("models")
    suspend fun getModels(): ModelsPayloadDto

    @GET("verification/identities")
    suspend fun getIdentities(): IdentityListResponse

    @POST("verification/identities")
    suspend fun createIdentity(@Body body: IdentityCreateRequest): IdentityCreateResponse

    @DELETE("verification/identities/{identityId}")
    suspend fun deleteIdentity(@Path("identityId") identityId: Long): MessageResponse

    @GET("verification/sessions")
    suspend fun getVerificationSessions(@Query("limit") limit: Int = 30): VerificationSessionListResponse

    @POST("verification/sessions")
    suspend fun createVerificationSession(@Body body: SessionCreateRequest): VerificationSessionDetailDto

    @GET("verification/{sessionId}")
    suspend fun getVerificationSession(@Path("sessionId") sessionId: Long): VerificationSessionDetailDto

    @POST("verification/{sessionId}/events")
    suspend fun recordVerificationEvent(
        @Path("sessionId") sessionId: Long,
        @Body body: VerificationEventRequest,
    ): VerificationSessionDetailDto

    @GET("reports")
    suspend fun getReports(
        @Query("limit") limit: Int = 30,
        @Query("offset") offset: Int = 0,
    ): ReportListResponse

    @GET("reports/{reportId}")
    suspend fun getReport(@Path("reportId") reportId: String): ReportSnapshotDto

    @Streaming
    @GET("reports/{reportId}/pdf")
    suspend fun downloadReportPdf(@Path("reportId") reportId: String): Response<ResponseBody>

    @Streaming
    @GET("media/{mediaId}/content")
    suspend fun downloadMediaContent(@Path("mediaId") mediaId: Long): Response<ResponseBody>

    /** Evidence artifact URLs are signed, relative /api/v1/... URLs returned by the backend. */
    @Streaming
    @GET
    suspend fun downloadEvidenceArtifact(@Url url: String): Response<ResponseBody>
}

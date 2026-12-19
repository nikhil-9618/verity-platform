package com.yourorg.deepfake.data.repository

import com.squareup.moshi.Moshi
import com.yourorg.deepfake.data.api.AnalysisJobDetailDto
import com.yourorg.deepfake.data.api.AnalyzeQueuedDto
import com.yourorg.deepfake.data.api.AnalysisSummaryDto
import com.yourorg.deepfake.data.api.AnalyzeRequest
import com.yourorg.deepfake.data.api.DeepfakeApi
import com.yourorg.deepfake.data.api.JobListResponse
import com.yourorg.deepfake.data.api.MediaDto
import com.yourorg.deepfake.data.api.ModelsPayloadDto
import com.yourorg.deepfake.data.api.apiCall
import com.yourorg.deepfake.data.local.CachedJobDao
import com.yourorg.deepfake.data.local.CachedJobEntity
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import kotlinx.coroutines.Dispatchers
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSink
import java.io.File
import java.io.FileInputStream
import javax.inject.Inject
import javax.inject.Singleton

/** Streams a file in 64 KiB chunks so uploads do not load the media into memory. */
class ProgressRequestBody(
    private val file: File,
    private val contentType: MediaType,
    private val onProgress: (sent: Long, total: Long) -> Unit,
) : RequestBody() {
    override fun contentType(): MediaType = contentType

    override fun contentLength(): Long = file.length()

    override fun writeTo(sink: BufferedSink) {
        val total = file.length()
        var sent = 0L
        var lastReported = -1L
        FileInputStream(file).use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                sink.write(buffer, 0, read)
                sent += read
                // Report at most every 1% or 256 KiB to limit UI churn.
                if (total <= 0 || sent == total || sent - lastReported >= maxOf(256 * 1024L, total / 100)) {
                    lastReported = sent
                    onProgress(sent, total)
                }
            }
        }
        if (total == 0L) onProgress(0, 0)
    }
}

@Singleton
class AnalysisRepository @Inject constructor(
    private val api: DeepfakeApi,
    private val moshi: Moshi,
    private val jobCacheDao: CachedJobDao,
    private val mediaFileStore: MediaFileStore,
) {
    private val detailAdapter = moshi.adapter(AnalysisJobDetailDto::class.java)

    fun mimeTypeFor(extension: String): String = when (extension.lowercase()) {
        "wav" -> "audio/wav"
        "mp3" -> "audio/mpeg"
        "flac" -> "audio/flac"
        "m4a" -> "audio/mp4"
        "mp4" -> "video/mp4"
        "mov" -> "video/quicktime"
        "avi" -> "video/x-msvideo"
        else -> "application/octet-stream"
    }

    /**
     * Streams a multipart upload. The backend has no resumable upload session,
     * so a retry restarts from zero. Cancellation of the calling coroutine
     * cancels the OkHttp call and closes the stream.
     */
    suspend fun uploadMedia(
        mediaType: String,
        file: File,
        displayName: String,
        extension: String,
        onProgress: (sent: Long, total: Long) -> Unit,
    ): MediaDto = withContext(Dispatchers.IO) {
        val mime = mimeTypeFor(extension)
        val body = ProgressRequestBody(file, mime.toMediaType(), onProgress)
        val part = MultipartBody.Part.createFormData("file", displayName, body)
        apiCall(moshi) {
            api.uploadMedia(mediaType.uppercase().toRequestBody("text/plain".toMediaType()), part)
        }
    }

    suspend fun startAnalysis(mediaType: String, mediaId: Long): AnalyzeQueuedDto = apiCall(moshi) {
        if (mediaType.equals("AUDIO", ignoreCase = true)) {
            api.analyzeAudio(AnalyzeRequest(mediaId))
        } else {
            api.analyzeVideo(AnalyzeRequest(mediaId))
        }
    }

    suspend fun fetchJob(analysisId: Long): AnalysisJobDetailDto = apiCall(moshi) { api.getAnalysis(analysisId) }

    /** Fetches a completed job's private media for in-app playback. */
    suspend fun materializePlaybackCopy(mediaId: Long, extension: String?): File = withContext(Dispatchers.IO) {
        val existing = mediaFileStore.playbackFile(mediaId, extension)
        if (existing.isFile && existing.length() > 0) return@withContext existing
        apiCall(moshi) {
            val response = api.downloadMediaContent(mediaId)
            if (!response.isSuccessful) throw retrofit2.HttpException(response)
            val body = response.body() ?: throw IllegalStateException("The server returned empty media.")
            mediaFileStore.savePlaybackCopy(mediaId, extension, body.byteStream())
        }
    }

    fun deletePlaybackCopy(file: File?) {
        mediaFileStore.deletePlaybackCopy(file)
        // Also remove the derived ".part" file if a transfer was interrupted.
        file?.let {
            try {
                File(it.parentFile, it.name + ".part").delete()
            } catch (_: Exception) {
                // ignore
            }
        }
    }

    /**
     * Polls /analysis/{id} with a capped exponential backoff (1, 2, 4, 8, 15 s).
     * Returns the final detail for COMPLETED or FAILED. Throws ApiException for
     * API errors; transient errors are retried three times.
     */
    suspend fun pollJob(analysisId: Long, onUpdate: (AnalysisJobDetailDto) -> Unit): AnalysisJobDetailDto {
        val delays = longArrayOf(1000, 2000, 4000, 8000, 15_000)
        var attempt = 0
        var consecutiveErrors = 0
        var last: AnalysisJobDetailDto? = null
        while (true) {
            try {
                val detail = fetchJob(analysisId)
                consecutiveErrors = 0
                last = detail
                onUpdate(detail)
                cacheJob(detail)
                if (detail.status == "COMPLETED" || detail.status == "FAILED") return detail
            } catch (e: com.yourorg.deepfake.data.api.ApiException) {
                if (e.statusCode == 0) {
                    consecutiveErrors += 1
                    if (consecutiveErrors >= 3) throw e
                } else {
                    throw e
                }
            }
            delay(delays[attempt.coerceAtMost(delays.lastIndex)])
            attempt += 1
        }
    }

    suspend fun getSummary(): AnalysisSummaryDto = apiCall(moshi) { api.getSummary() }

    suspend fun getHistory(
        limit: Int = 20,
        offset: Int = 0,
        mediaType: String? = null,
        status: String? = null,
        classification: String? = null,
    ): JobListResponse = apiCall(moshi) {
        api.getHistory(limit = limit, offset = offset, mediaType = mediaType, status = status, classification = classification)
    }

    suspend fun getModels(): ModelsPayloadDto = apiCall(moshi) { api.getModels() }

    suspend fun cacheJob(detail: AnalysisJobDetailDto) {
        try {
            jobCacheDao.upsert(
                CachedJobEntity(
                    analysisId = detail.id,
                    jobId = detail.jobId,
                    mediaType = detail.mediaType,
                    status = detail.status,
                    classification = detail.classification,
                    score = detail.score,
                    originalFilename = detail.originalFilename,
                    createdAt = detail.createdAt,
                    detailJson = detailAdapter.toJson(detail),
                    updatedAt = System.currentTimeMillis(),
                )
            )
        } catch (_: Exception) {
            // Cache is best effort; the live API result remains authoritative.
        }
    }

    suspend fun getCachedJob(analysisId: Long): AnalysisJobDetailDto? {
        return try {
            jobCacheDao.getById(analysisId)?.detailJson?.let { detailAdapter.fromJson(it) }
        } catch (_: Exception) {
            null
        }
    }

    fun observeCachedJobs(): Flow<List<CachedJobEntity>> = jobCacheDao.observeAll()

    suspend fun pruneCache(olderThanDays: Int) {
        val cutoff = System.currentTimeMillis() - olderThanDays.coerceAtLeast(1) * 24L * 60 * 60 * 1000
        try {
            jobCacheDao.pruneOlderThan(cutoff)
        } catch (_: Exception) {
            // ignore
        }
    }
}

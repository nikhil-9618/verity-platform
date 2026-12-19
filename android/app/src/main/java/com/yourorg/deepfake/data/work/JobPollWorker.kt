package com.yourorg.deepfake.data.work

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.repository.AnalysisRepository
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent
import java.util.concurrent.TimeUnit

@EntryPoint
@InstallIn(SingletonComponent::class)
interface AnalysisWorkerEntryPoint {
    fun analysisRepository(): AnalysisRepository
}

/**
 * Background polling for a queued analysis job. Progress is cached in Room so
 * the job result is available even if the user leaves the screen.
 */
class JobPollWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    private val repository: AnalysisRepository by lazy {
        EntryPointAccessors.fromApplication(applicationContext, AnalysisWorkerEntryPoint::class.java).analysisRepository()
    }

    override suspend fun doWork(): Result {
        val analysisId = inputData.getLong(KEY_ANALYSIS_ID, -1L)
        if (analysisId <= 0L) return Result.failure()
        if (runAttemptCount > MAX_ATTEMPTS) {
            return Result.failure(
                Data.Builder().putString(KEY_ERROR, "The job is still not complete. Open the job to check again.").build()
            )
        }
        return try {
            val job = repository.fetchJob(analysisId)
            repository.cacheJob(job)
            if (job.status == "COMPLETED" || job.status == "FAILED") {
                Result.success(Data.Builder().putLong(KEY_ANALYSIS_ID, analysisId).putString(KEY_STATUS, job.status).build())
            } else {
                Result.retry()
            }
        } catch (e: ApiException) {
            if (e.statusCode == 0 || e.statusCode == 429 || e.statusCode == 408) {
                Result.retry()
            } else {
                Result.failure(Data.Builder().putString(KEY_ERROR, e.message).build())
            }
        } catch (_: Exception) {
            Result.retry()
        }
    }

    companion object {
        const val KEY_ANALYSIS_ID = "analysis_id"
        const val KEY_STATUS = "status"
        const val KEY_ERROR = "error"
        private const val MAX_ATTEMPTS = 60

        fun schedule(context: Context, analysisId: Long) {
            val request = OneTimeWorkRequestBuilder<JobPollWorker>()
                .setInputData(Data.Builder().putLong(KEY_ANALYSIS_ID, analysisId).build())
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 20, TimeUnit.SECONDS)
                .addTag("job-poll-$analysisId")
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "job-poll-$analysisId",
                ExistingWorkPolicy.REPLACE,
                request,
            )
        }

        fun cancel(context: Context, analysisId: Long) {
            WorkManager.getInstance(context).cancelUniqueWork("job-poll-$analysisId")
        }
    }
}

package com.yourorg.deepfake.data.repository

import android.content.Context
import androidx.core.content.FileProvider
import com.squareup.moshi.Moshi
import com.yourorg.deepfake.BuildConfig
import com.yourorg.deepfake.data.api.DeepfakeApi
import com.yourorg.deepfake.data.api.ReportSnapshotDto
import com.yourorg.deepfake.data.api.ReportSummaryDto
import com.yourorg.deepfake.data.api.apiCall
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class ReportRepository @Inject constructor(
    private val api: DeepfakeApi,
    private val moshi: Moshi,
    @ApplicationContext private val context: Context,
) {
    suspend fun listReports(limit: Int = 30, offset: Int = 0): List<ReportSummaryDto> =
        apiCall(moshi) { api.getReports(limit, offset).items }

    suspend fun getReport(reportId: String): ReportSnapshotDto = apiCall(moshi) { api.getReport(reportId) }

    /**
     * Fetches the backend-rendered PDF with Bearer auth into app-private cache.
     * The file is shared through FileProvider; no raw storage URL is exposed.
     */
    suspend fun downloadPdf(reportId: String, onProgress: (bytes: Long) -> Unit = {}): File = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val safeId = reportId.replace(Regex("[^A-Za-z0-9._-]"), "_").take(80)
        val target = File(dir, "${safeId}_forensic_report.pdf")
        apiCall(moshi) {
            val response = api.downloadReportPdf(reportId)
            if (!response.isSuccessful) throw retrofit2.HttpException(response)
            val body = response.body() ?: throw IllegalStateException("The server returned an empty PDF.")
            target.outputStream().use { output ->
                body.byteStream().use { input ->
                    val buffer = ByteArray(64 * 1024)
                    var total = 0L
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        total += read
                        output.write(buffer, 0, read)
                        onProgress(total)
                    }
                }
            }
        }
        if (!target.isFile || target.length() == 0L) throw IllegalStateException("The PDF export is empty.")
        target
    }

    fun shareableUri(file: File) = FileProvider.getUriForFile(context, "${BuildConfig.APPLICATION_ID}.fileprovider", file)

    fun cleanupExport(file: File?) {
        try {
            file?.delete()
        } catch (_: Exception) {
            // ignore
        }
    }
}

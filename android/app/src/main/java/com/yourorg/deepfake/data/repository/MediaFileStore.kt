package com.yourorg.deepfake.data.repository

import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.OpenableColumns
import com.yourorg.deepfake.domain.usecase.FileSignatureValidator
import com.yourorg.deepfake.domain.usecase.ValidationResult
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

data class SelectedMedia(
    val cacheFile: File,
    val displayName: String,
    val sizeBytes: Long,
    val extension: String,
    val format: String,
    val durationMs: Long?,
)

sealed interface SelectionOutcome {
    data class Ready(val media: SelectedMedia) : SelectionOutcome
    data class Rejected(val message: String) : SelectionOutcome
}

/**
 * Copies a picker URI into app-private cache, checks magic bytes, size and
 * duration, and never touches shared external storage. The caller deletes the
 * cache file after upload (or on failure).
 */
@Singleton
class MediaFileStore @Inject constructor(@ApplicationContext private val context: Context) {

    suspend fun prepare(uri: Uri, mediaType: String): SelectionOutcome = withContext(Dispatchers.IO) {
        var displayName = "upload"
        var declaredSize: Long? = null
        try {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIndex = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val sizeIndex = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (nameIndex >= 0 && !cursor.isNull(nameIndex)) displayName = cursor.getString(nameIndex)
                    if (sizeIndex >= 0 && !cursor.isNull(sizeIndex)) declaredSize = cursor.getLong(sizeIndex)
                }
            }
        } catch (_: Exception) {
            // Fall back to the URI's last path segment.
        }
        displayName = displayName.substringAfterLast('/').substringAfterLast('\\').trim().ifBlank { "upload" }
        val extension = FileSignatureValidator.extensionOf(displayName)
        if (extension.isEmpty()) return@withContext SelectionOutcome.Rejected("The selected file has no extension.")

        FileSignatureValidator.validateSize(mediaType, declaredSize ?: 1L)?.let { return@withContext SelectionOutcome.Rejected(it.message) }

        val directory = File(context.cacheDir, "uploads").apply { mkdirs() }
        val cacheFile = File(directory, "${UUID.randomUUID()}.$extension")
        val maxBytes = if (mediaType.equals("AUDIO", ignoreCase = true)) {
            com.yourorg.deepfake.domain.usecase.MediaLimits.AUDIO_MAX_BYTES
        } else {
            com.yourorg.deepfake.domain.usecase.MediaLimits.VIDEO_MAX_BYTES
        }
        try {
            val input = context.contentResolver.openInputStream(uri)
                ?: return@withContext SelectionOutcome.Rejected("The selected file could not be opened.")
            input.use { stream ->
                val header = ByteArray(12)
                var headerRead = 0
                while (headerRead < header.size) {
                    val read = stream.read(header, headerRead, header.size - headerRead)
                    if (read <= 0) break
                    headerRead += read
                }
                val actualHeader = header.copyOf(headerRead)
                when (val result = FileSignatureValidator.validate(mediaType, displayName, actualHeader)) {
                    is ValidationResult.Invalid -> return@withContext SelectionOutcome.Rejected(result.message)
                    is ValidationResult.Valid -> Unit
                }
                cacheFile.outputStream().use { output ->
                    output.write(actualHeader)
                    var total = headerRead.toLong()
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = stream.read(buffer)
                        if (read <= 0) break
                        total += read
                        if (total > maxBytes) {
                            throw IllegalStateException("File is larger than the ${maxBytes / (1024 * 1024)} MB limit.")
                        }
                        output.write(buffer, 0, read)
                    }
                    output.flush()
                }
            }
            val size = cacheFile.length()
            if (size <= 0L) {
                cacheFile.delete()
                return@withContext SelectionOutcome.Rejected("The selected file is empty.")
            }
            val durationMs = readDurationMs(cacheFile)
            FileSignatureValidator.validateDuration(mediaType, durationMs)?.let {
                cacheFile.delete()
                return@withContext SelectionOutcome.Rejected(it.message)
            }
            val format = (FileSignatureValidator.validate(mediaType, displayName, cacheFile.inputStream().use { s ->
                val header = ByteArray(12); s.read(header); header
            }) as? ValidationResult.Valid)?.format ?: extension.uppercase()
            SelectionOutcome.Ready(SelectedMedia(cacheFile, displayName, size, extension, format, durationMs))
        } catch (e: Exception) {
            cacheFile.delete()
            SelectionOutcome.Rejected(e.message ?: "The selected file could not be read.")
        }
    }

    private fun readDurationMs(file: File): Long? {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(file.absolutePath)
            retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()
        } catch (_: Exception) {
            null
        } finally {
            try {
                retriever.release()
            } catch (_: Exception) {
                // ignore
            }
        }
    }

    fun deleteUploadCopy(file: File?) {
        try {
            file?.delete()
        } catch (_: Exception) {
            // Cache cleanup is best effort.
        }
    }

    /** Fetches private media through the authenticated API into app-private cache for playback. */
    suspend fun savePlaybackCopy(mediaId: Long, extension: String?, body: java.io.InputStream): File = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "playback").apply { mkdirs() }
        val ext = (extension ?: "bin").lowercase().filter { it.isLetterOrDigit() }.ifBlank { "bin" }
        val target = File(dir, "media_$mediaId.$ext")
        val temp = File(dir, "media_$mediaId.$ext.part")
        temp.outputStream().use { output ->
            body.use { input ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val read = input.read(buffer)
                    if (read <= 0) break
                    output.write(buffer, 0, read)
                }
            }
        }
        if (target.exists()) target.delete()
        if (!temp.renameTo(target)) {
            temp.copyTo(target, overwrite = true)
            temp.delete()
        }
        target
    }

    fun playbackFile(mediaId: Long, extension: String?): File {
        val ext = (extension ?: "bin").lowercase().filter { it.isLetterOrDigit() }.ifBlank { "bin" }
        return File(File(context.cacheDir, "playback"), "media_$mediaId.$ext")
    }

    fun deletePlaybackCopy(file: File?) {
        try {
            file?.delete()
        } catch (_: Exception) {
            // ignore
        }
    }
}

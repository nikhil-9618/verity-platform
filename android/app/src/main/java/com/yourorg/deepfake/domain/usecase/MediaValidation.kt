package com.yourorg.deepfake.domain.usecase

import java.util.Locale

/** Upload limits and file-signature checks shared by UI validation and tests. */
object MediaLimits {
    const val AUDIO_MAX_BYTES: Long = 100L * 1024 * 1024
    const val VIDEO_MAX_BYTES: Long = 500L * 1024 * 1024
    const val AUDIO_MAX_DURATION_SECONDS: Long = 300L
    const val VIDEO_MAX_DURATION_SECONDS: Long = 120L

    val AUDIO_EXTENSIONS = setOf("wav", "mp3", "flac", "m4a")
    val VIDEO_EXTENSIONS = setOf("mp4", "mov", "avi")
}

sealed interface ValidationResult {
    data class Valid(val format: String) : ValidationResult
    data class Invalid(val message: String) : ValidationResult
}

object FileSignatureValidator {
    private fun ascii(header: ByteArray, start: Int, endExclusive: Int): String =
        String(header, start, endExclusive - start, Charsets.ISO_8859_1)

    fun extensionOf(fileName: String): String =
        fileName.substringAfterLast('.', "").lowercase(Locale.ROOT)

    /**
     * Validates extension and magic bytes together. A matching extension with
     * the wrong signature is rejected, mirroring the backend.
     */
    fun validate(mediaType: String, fileName: String, header: ByteArray): ValidationResult {
        val kind = mediaType.trim().uppercase(Locale.ROOT)
        if (kind != "AUDIO" && kind != "VIDEO") return ValidationResult.Invalid("Unknown media type.")
        val extension = extensionOf(fileName)
        if (extension.isEmpty()) return ValidationResult.Invalid("File extension is required.")
        val allowed = if (kind == "AUDIO") MediaLimits.AUDIO_EXTENSIONS else MediaLimits.VIDEO_EXTENSIONS
        if (extension !in allowed) {
            return ValidationResult.Invalid("Unsupported .$extension file. Allowed: ${allowed.sorted().joinToString(", ")}.")
        }
        if (header.size < 12) return ValidationResult.Invalid("File is too small to validate.")

        if (kind == "AUDIO") {
            when (extension) {
                "wav" -> if (ascii(header, 0, 4) == "RIFF" && ascii(header, 8, 12) == "WAVE") {
                    return ValidationResult.Valid("WAV")
                }
                "flac" -> if (ascii(header, 0, 4) == "fLaC") return ValidationResult.Valid("FLAC")
                "mp3" -> {
                    val id3 = ascii(header, 0, 3) == "ID3"
                    val frameSync = (header[0].toInt() and 0xFF) == 0xFF && (header[1].toInt() and 0xE0) == 0xE0
                    if (id3 || frameSync) return ValidationResult.Valid("MP3")
                }
                "m4a" -> if (ascii(header, 4, 8) == "ftyp") return ValidationResult.Valid("M4A")
            }
            return ValidationResult.Invalid("File content is not a valid ${extension.uppercase(Locale.ROOT)} stream.")
        }

        when (extension) {
            "avi" -> if (ascii(header, 0, 4) == "RIFF" && ascii(header, 8, 12) == "AVI ") {
                return ValidationResult.Valid("AVI")
            }
            "mp4", "mov" -> if (ascii(header, 4, 8) == "ftyp") return ValidationResult.Valid("MP4/MOV")
        }
        return ValidationResult.Invalid("File content is not a valid ${extension.uppercase(Locale.ROOT)} container.")
    }

    fun validateSize(mediaType: String, sizeBytes: Long): ValidationResult.Invalid? {
        if (sizeBytes <= 0) return ValidationResult.Invalid("The selected file is empty.")
        val max = if (mediaType.equals("AUDIO", ignoreCase = true)) MediaLimits.AUDIO_MAX_BYTES else MediaLimits.VIDEO_MAX_BYTES
        if (sizeBytes > max) {
            val mb = max / (1024 * 1024)
            return ValidationResult.Invalid("File is larger than the $mb MB limit.")
        }
        return null
    }

    fun validateDuration(mediaType: String, durationMs: Long?): ValidationResult.Invalid? {
        if (durationMs == null || durationMs <= 0) return null
        val limit = if (mediaType.equals("AUDIO", ignoreCase = true)) {
            MediaLimits.AUDIO_MAX_DURATION_SECONDS
        } else {
            MediaLimits.VIDEO_MAX_DURATION_SECONDS
        }
        if (durationMs > limit * 1000L) {
            return ValidationResult.Invalid("File is longer than the $limit second limit.")
        }
        return null
    }
}

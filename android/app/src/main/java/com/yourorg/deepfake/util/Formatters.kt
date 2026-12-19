package com.yourorg.deepfake.util

import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs

object Formatters {
    private val dateTime = DateTimeFormatter.ofPattern("dd MMM yyyy, HH:mm", Locale.US)

    fun score(value: Double?): String = value?.let { String.format(Locale.US, "%.4f", it) } ?: "—"

    fun percent(value: Double?, digits: Int = 1): String =
        value?.let { String.format(Locale.US, "%.${digits}f%%", it * 100.0) } ?: "—"

    fun ms(value: Double?): String {
        if (value == null) return "—"
        return if (value < 1000.0) "${value.toInt()} ms" else String.format(Locale.US, "%.2f s", value / 1000.0)
    }

    fun seconds(value: Double?): String =
        value?.let { String.format(Locale.US, "%.2f s", it) } ?: "—"

    fun clock(ms: Long): String {
        val safe = (ms.coerceAtLeast(0)) / 1000.0
        val minutes = (safe / 60).toInt()
        val seconds = safe - minutes * 60
        return String.format(Locale.US, "%02d:%04.1f", minutes, seconds)
    }

    fun clockSeconds(seconds: Double?): String {
        if (seconds == null || seconds.isNaN()) return "—"
        val safe = seconds.coerceAtLeast(0.0)
        val minutes = (safe / 60).toInt()
        val sec = safe - minutes * 60
        return String.format(Locale.US, "%02d:%04.1f", minutes, sec)
    }

    fun bytes(value: Long?): String {
        if (value == null) return "—"
        return when {
            value < 1024 -> "$value B"
            value < 1024 * 1024 -> String.format(Locale.US, "%.1f KB", value / 1024.0)
            else -> String.format(Locale.US, "%.2f MB", value / (1024.0 * 1024.0))
        }
    }

    fun dateTime(iso: String?): String {
        if (iso.isNullOrBlank()) return "—"
        return try {
            val instant = OffsetDateTime.parse(iso).toInstant()
            dateTime.format(instant.atZone(ZoneId.systemDefault()))
        } catch (_: Exception) {
            try {
                dateTime.format(Instant.parse(iso).atZone(ZoneId.systemDefault()))
            } catch (_: Exception) {
                iso
            }
        }
    }

    fun prettyLabel(value: String?): String {
        if (value.isNullOrBlank()) return "—"
        return value.removePrefix("PRETRAINED_")
            .split('_', ' ')
            .filter { it.isNotEmpty() }
            .joinToString(" ") { part ->
                if (part.length <= 3) part.uppercase(Locale.US) else part.lowercase(Locale.US).replaceFirstChar { it.uppercase(Locale.US) }
            }
    }

    fun classificationTone(classification: String?): ClassificationTone = when (classification?.uppercase(Locale.US)) {
        "SUSPICIOUS" -> ClassificationTone.Suspicious
        "GENUINE" -> ClassificationTone.Genuine
        "INCONCLUSIVE", "ERROR", "NOT_AVAILABLE", null -> ClassificationTone.Inconclusive
        "FAILED", "EXPIRED" -> ClassificationTone.Suspicious
        "VERIFIED" -> ClassificationTone.Genuine
        "PENDING", "QUEUED", "RUNNING" -> ClassificationTone.Pending
        else -> ClassificationTone.Neutral
    }
}

enum class ClassificationTone { Suspicious, Genuine, Inconclusive, Pending, Neutral }

/** Kotlin port of the browser helper: force finite, compact numbers. */
fun Double?.finite(): Double? = this?.takeIf { abs(it) < 1e9 && !it.isNaN() }

package com.yourorg.deepfake.data.local

import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import javax.inject.Inject
import javax.inject.Singleton

data class PrivacyPreferences(
    val cacheRetentionDays: Int = 30,
    val trainingConsent: Boolean = false,
    val recordingConsent: Boolean = false,
)

/**
 * Device-local privacy preferences. These do not change server retention and
 * do not start recording or training uploads. Consent defaults are off.
 */
@Singleton
class Preferences @Inject constructor(context: Context) {
    private val prefs: SharedPreferences = context.getSharedPreferences("deepfake_preferences", Context.MODE_PRIVATE)
    private val _privacy = MutableStateFlow(read())
    val privacy: StateFlow<PrivacyPreferences> = _privacy.asStateFlow()

    private fun read(): PrivacyPreferences = PrivacyPreferences(
        cacheRetentionDays = prefs.getInt(KEY_RETENTION_DAYS, 30),
        trainingConsent = prefs.getBoolean(KEY_TRAINING_CONSENT, false),
        recordingConsent = prefs.getBoolean(KEY_RECORDING_CONSENT, false),
    )

    fun setCacheRetentionDays(days: Int) {
        val safe = days.coerceIn(1, 365)
        prefs.edit().putInt(KEY_RETENTION_DAYS, safe).apply()
        _privacy.value = read()
    }

    fun setTrainingConsent(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_TRAINING_CONSENT, enabled).apply()
        _privacy.value = read()
    }

    fun setRecordingConsent(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_RECORDING_CONSENT, enabled).apply()
        _privacy.value = read()
    }

    private companion object {
        const val KEY_RETENTION_DAYS = "cache_retention_days"
        const val KEY_TRAINING_CONSENT = "training_consent"
        const val KEY_RECORDING_CONSENT = "recording_consent"
    }
}

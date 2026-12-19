package com.yourorg.deepfake.util

enum class CaptureMode { AUDIO, VIDEO }

/**
 * Per-session live capture consent. Recording is always off; this only gates
 * live analysis. Capture controllers must call [requireConsent] before any
 * AudioRecord or CameraX pipeline starts.
 */
class ConsentManager {
    private val granted = mutableSetOf<CaptureMode>()

    fun setConsent(mode: CaptureMode, consent: Boolean) {
        if (consent) granted += mode else granted -= mode
    }

    fun hasConsent(mode: CaptureMode): Boolean = mode in granted

    fun revokeAll() {
        granted.clear()
    }

    fun requireConsent(mode: CaptureMode): Boolean = mode in granted
}

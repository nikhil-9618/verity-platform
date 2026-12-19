package com.yourorg.deepfake

import com.yourorg.deepfake.util.CaptureMode
import com.yourorg.deepfake.util.ConsentManager
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ConsentManagerTest {

    @Test
    fun captureIsBlockedWithoutConsent() {
        val manager = ConsentManager()
        assertFalse(manager.hasConsent(CaptureMode.AUDIO))
        assertFalse(manager.hasConsent(CaptureMode.VIDEO))
        assertFalse(manager.requireConsent(CaptureMode.AUDIO))
        assertFalse(manager.requireConsent(CaptureMode.VIDEO))
    }

    @Test
    fun consentGrantsOnlyTheSelectedMode() {
        val manager = ConsentManager()
        manager.setConsent(CaptureMode.AUDIO, true)
        assertTrue(manager.requireConsent(CaptureMode.AUDIO))
        assertFalse(manager.requireConsent(CaptureMode.VIDEO))
        manager.setConsent(CaptureMode.VIDEO, true)
        assertTrue(manager.requireConsent(CaptureMode.VIDEO))
    }

    @Test
    fun revokingConsentBlocksCaptureAgain() {
        val manager = ConsentManager()
        manager.setConsent(CaptureMode.AUDIO, true)
        manager.setConsent(CaptureMode.VIDEO, true)
        manager.setConsent(CaptureMode.AUDIO, false)
        assertFalse(manager.requireConsent(CaptureMode.AUDIO))
        assertTrue(manager.requireConsent(CaptureMode.VIDEO))
        manager.revokeAll()
        assertFalse(manager.hasConsent(CaptureMode.AUDIO))
        assertFalse(manager.hasConsent(CaptureMode.VIDEO))
    }
}

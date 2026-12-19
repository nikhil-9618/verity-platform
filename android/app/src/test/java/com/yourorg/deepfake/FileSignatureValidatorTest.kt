package com.yourorg.deepfake

import com.yourorg.deepfake.domain.usecase.FileSignatureValidator
import com.yourorg.deepfake.domain.usecase.ValidationResult
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FileSignatureValidatorTest {

    private fun header(prefix: String, size: Int = 16): ByteArray {
        val bytes = ByteArray(size)
        prefix.toByteArray(Charsets.ISO_8859_1).copyInto(bytes)
        return bytes
    }

    @Test
    fun acceptsValidAudioHeaders() {
        assertTrue(FileSignatureValidator.validate("AUDIO", "a.wav", header("RIFF\u0000\u0000\u0000\u0000WAVE")) is ValidationResult.Valid)
        assertTrue(FileSignatureValidator.validate("AUDIO", "a.mp3", header("ID3\u0004\u0000\u0000")) is ValidationResult.Valid)
        val frameSync = ByteArray(16).also { it[0] = 0xFF.toByte(); it[1] = 0xFB.toByte() }
        assertTrue(FileSignatureValidator.validate("AUDIO", "b.mp3", frameSync) is ValidationResult.Valid)
        assertTrue(FileSignatureValidator.validate("AUDIO", "a.flac", header("fLaC\u0000\u0000\u0000\u0022")) is ValidationResult.Valid)
        assertTrue(FileSignatureValidator.validate("AUDIO", "a.m4a", header("\u0000\u0000\u0000\u0020ftypM4A ")) is ValidationResult.Valid)
    }

    @Test
    fun acceptsValidVideoHeaders() {
        assertTrue(FileSignatureValidator.validate("VIDEO", "v.mp4", header("\u0000\u0000\u0000\u0020ftypisom")) is ValidationResult.Valid)
        assertTrue(FileSignatureValidator.validate("VIDEO", "v.mov", header("\u0000\u0000\u0000\u0014ftypqt  ")) is ValidationResult.Valid)
        assertTrue(FileSignatureValidator.validate("VIDEO", "v.avi", header("RIFF\u0000\u0000\u0000\u0000AVI ")) is ValidationResult.Valid)
    }

    @Test
    fun rejectsWrongMagicBytesEvenWhenExtensionMatches() {
        val fakeWav = header("\u0000\u0000\u0000\u0020ftypisom")
        assertTrue(FileSignatureValidator.validate("AUDIO", "fake.wav", fakeWav) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("AUDIO", "fake.m4a", header("not a media file")) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("VIDEO", "fake.mp4", header("RIFF\u0000\u0000\u0000\u0000WAVE")) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("VIDEO", "fake.avi", header("\u0000\u0000\u0000\u0020ftypisom")) is ValidationResult.Invalid)
        val random = ByteArray(64) { (it * 31 + 7).toByte() }
        assertTrue(FileSignatureValidator.validate("AUDIO", "noise.mp3", random) is ValidationResult.Invalid)
    }

    @Test
    fun rejectsUnsupportedExtensionUnknownTypeAndShortHeader() {
        assertTrue(FileSignatureValidator.validate("AUDIO", "payload.exe", header("MZ")) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("VIDEO", "clip.mkv", header("\u001A\u0045\u00DF\u00A3")) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("IMAGE", "a.wav", header("RIFF\u0000\u0000\u0000\u0000WAVE")) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("AUDIO", "tiny.wav", header("RIFF", 6)) is ValidationResult.Invalid)
        assertTrue(FileSignatureValidator.validate("AUDIO", "noextension", header("RIFF")) is ValidationResult.Invalid)
    }

    @Test
    fun enforcesSizeAndDurationLimits() {
        assertNotNull(FileSignatureValidator.validateSize("AUDIO", 100L * 1024 * 1024 + 1))
        assertNull(FileSignatureValidator.validateSize("AUDIO", 100L * 1024 * 1024))
        assertNotNull(FileSignatureValidator.validateSize("VIDEO", 500L * 1024 * 1024 + 1))
        assertNull(FileSignatureValidator.validateSize("VIDEO", 500L * 1024 * 1024))
        assertNotNull(FileSignatureValidator.validateSize("AUDIO", 0))
        assertNotNull(FileSignatureValidator.validateDuration("AUDIO", 301_000L))
        assertNull(FileSignatureValidator.validateDuration("AUDIO", 300_000L))
        assertNotNull(FileSignatureValidator.validateDuration("VIDEO", 121_000L))
        assertNull(FileSignatureValidator.validateDuration("VIDEO", 120_000L))
        val oversized = FileSignatureValidator.validateSize("AUDIO", 200L * 1024 * 1024)
        assertEquals("File is larger than the 100 MB limit.", oversized?.message)
    }
}

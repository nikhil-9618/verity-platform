package com.yourorg.deepfake

import com.squareup.moshi.Moshi
import com.squareup.moshi.kotlin.reflect.KotlinJsonAdapterFactory
import com.yourorg.deepfake.data.api.AudioResultDto
import com.yourorg.deepfake.data.api.VideoResultDto
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ResultSeparationTest {

    private val moshi = Moshi.Builder().add(KotlinJsonAdapterFactory()).build()

    @Test
    fun audioDtoSerializesWithoutVideoFields() {
        val dto = AudioResultDto(
            jobId = "JOB-000001",
            analysisId = 1,
            mediaType = "audio",
            status = "COMPLETED",
            classification = "SUSPICIOUS",
            score = 0.87,
            architecture = "cnn_logmel",
            modelVersion = "dev-v0.4.0",
        )
        val json = moshi.adapter(AudioResultDto::class.java).toJson(dto)
        assertTrue(json.contains("\"media_type\":\"audio\""))
        assertTrue(json.contains("\"classification\":\"SUSPICIOUS\""))
        assertTrue(json.contains("\"score\":0.87"))
        assertFalse(json.contains("video"))
        assertFalse(json.contains("timeline"))
        assertFalse(json.contains("suspicious_frames"))
        assertFalse(json.contains("combined"))
        assertFalse(json.contains("overall"))
    }

    @Test
    fun videoDtoSerializesWithoutAudioFields() {
        val dto = VideoResultDto(
            jobId = "JOB-000002",
            analysisId = 2,
            mediaType = "video",
            status = "COMPLETED",
            classification = "GENUINE",
            score = 0.12,
            architecture = "video_geometry",
            modelVersion = "dev-v0.4.0",
        )
        val json = moshi.adapter(VideoResultDto::class.java).toJson(dto)
        assertTrue(json.contains("\"media_type\":\"video\""))
        assertTrue(json.contains("\"classification\":\"GENUINE\""))
        assertFalse(json.contains("audio"))
        assertFalse(json.contains("spectrogram"))
        assertFalse(json.contains("waveform"))
        assertFalse(json.contains("segments"))
        assertFalse(json.contains("combined"))
        assertFalse(json.contains("overall"))
    }

    @Test
    fun audioAndVideoDtosRoundTripWithSeparateClassifications() {
        val audioJson = """{"job_id":"JOB-1","media_type":"audio","classification":"SUSPICIOUS","score":0.9}"""
        val videoJson = """{"job_id":"JOB-2","media_type":"video","classification":"GENUINE","score":0.1}"""
        val audio = moshi.adapter(AudioResultDto::class.java).fromJson(audioJson)!!
        val video = moshi.adapter(VideoResultDto::class.java).fromJson(videoJson)!!
        assertTrue(audio.classification == "SUSPICIOUS" && video.classification == "GENUINE")
        assertTrue(audio.score == 0.9 && video.score == 0.1)
        assertTrue(audio.mediaType == "audio" && video.mediaType == "video")
    }
}

package com.yourorg.deepfake.ui.realtime

import android.os.SystemClock
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.local.TokenStore
import com.yourorg.deepfake.data.ml.OnDeviceAudioScorer
import com.yourorg.deepfake.data.ml.OnDeviceModelInfo
import com.yourorg.deepfake.data.ml.OnDeviceScore
import com.yourorg.deepfake.data.realtime.AudioCaptureEngine
import com.yourorg.deepfake.data.realtime.RealtimePayloads
import com.yourorg.deepfake.data.realtime.RealtimeWsClient
import com.yourorg.deepfake.data.realtime.StreamStatus
import com.yourorg.deepfake.util.CaptureMode
import com.yourorg.deepfake.util.ConsentManager
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import org.json.JSONObject
import java.util.concurrent.atomic.AtomicLong
import javax.inject.Inject

data class AudioLiveRow(
    val id: Long,
    val timestampMs: Long,
    val source: String,
    val classification: String,
    val score: Double?,
    val latencyMs: Double?,
    val provisional: Boolean = true,
    val windowSeconds: Double? = null,
    val model: String? = null,
    val note: String? = null,
)

data class VideoLiveRow(
    val id: Long,
    val timestampMs: Long,
    val frameIndex: Int?,
    val classification: String,
    val score: Double?,
    val latencyMs: Double?,
    val provisional: Boolean = true,
    val faceDetected: Boolean = false,
    val streamClassification: String? = null,
    val streamSufficient: Boolean = false,
    val faceFrames: Int = 0,
    val minFaceFrames: Int = 5,
    val medianScore: Double? = null,
    val temporalAlert: Boolean = false,
    val temporalNote: String? = null,
)

data class VideoStreamSummary(
    val classification: String,
    val provisional: Boolean = true,
    val medianScore: Double? = null,
    val latencyMs: Double? = null,
    val faceFrames: Int = 0,
    val minFaceFrames: Int = 5,
    val sufficientEvidence: Boolean = false,
    val temporalAlert: Boolean = false,
    val temporalNote: String? = null,
    val timestampMs: Long = 0L,
)

data class RealtimeUiState(
    val consentGiven: Boolean = false,
    val audioActive: Boolean = false,
    val videoActive: Boolean = false,
    val audioStream: StreamStatus = StreamStatus.OFF,
    val videoStream: StreamStatus = StreamStatus.OFF,
    val audioRows: List<AudioLiveRow> = emptyList(),
    val videoRows: List<VideoLiveRow> = emptyList(),
    val audioLevels: List<Float> = emptyList(),
    val onDeviceModel: OnDeviceModelInfo? = null,
    val audioLatest: AudioLiveRow? = null,
    val audioBackendLatest: AudioLiveRow? = null,
    val videoLatest: VideoLiveRow? = null,
    val videoStreamSummary: VideoStreamSummary? = null,
    val videoFrameIntervalMs: Long = 500L,
    val audioError: String? = null,
    val videoError: String? = null,
    val audioNotice: String? = null,
    val videoNotice: String? = null,
)

/**
 * Coordinates the live monitor:
 * - AudioRecord -> on-device TFLite provisional rows -> backend audio WS.
 * - CameraX frames (from the screen) -> backend video WS provisional rows.
 * Consent gates both capture engines. Every live row is provisional.
 */
@HiltViewModel
class RealtimeViewModel @Inject constructor(
    private val tokenStore: TokenStore,
    private val audioCaptureEngine: AudioCaptureEngine,
    private val onDeviceScorer: OnDeviceAudioScorer,
    private val okHttpClient: OkHttpClient,
) : ViewModel() {

    private val consentManager = ConsentManager()
    private val rowIds = AtomicLong(0)

    private val _state = MutableStateFlow(RealtimeUiState(onDeviceModel = onDeviceScorer.info()))
    val state: StateFlow<RealtimeUiState> = _state.asStateFlow()

    private var audioWs: RealtimeWsClient? = null
    private var videoWs: RealtimeWsClient? = null
    private var audioReconnectAttempt = 0
    private var videoReconnectAttempt = 0
    private var audioReconnectJob: Job? = null
    private var videoReconnectJob: Job? = null
    @Volatile
    private var audioGeneration = 0
    @Volatile
    private var videoGeneration = 0
    private val videoStartedAt = AtomicLong(0)

    fun setConsent(consent: Boolean) {
        if (!consent && (_state.value.audioActive || _state.value.videoActive)) {
            stopAll()
            return
        }
        consentManager.setConsent(CaptureMode.AUDIO, consent)
        consentManager.setConsent(CaptureMode.VIDEO, consent)
        _state.update { it.copy(consentGiven = consent, audioError = if (consent) it.audioError else null, videoError = if (consent) it.videoError else null) }
    }

    fun onPermissionDenied(mode: String) {
        val message = if (mode == "audio") {
            "Microphone permission was denied. Allow microphone access in system settings, then try again."
        } else {
            "Camera permission was denied. Allow camera access in system settings, then try again."
        }
        if (mode == "audio") _state.update { it.copy(audioError = message) } else _state.update { it.copy(videoError = message) }
    }

    fun onCameraError(message: String) {
        _state.update { it.copy(videoError = message) }
    }

    fun setVideoFrameInterval(ms: Long) {
        if (_state.value.videoActive) return
        _state.update { it.copy(videoFrameIntervalMs = ms.coerceIn(250L, 2000L)) }
    }

    // ------------------------------------------------------------------ audio

    fun startAudio() {
        if (!consentManager.requireConsent(CaptureMode.AUDIO)) {
            _state.update { it.copy(audioError = "Confirm consent before starting live audio analysis.") }
            return
        }
        if (_state.value.audioActive) return
        if (tokenStore.accessToken.isNullOrBlank()) {
            _state.update { it.copy(audioError = "Your access token is missing. Sign in again.") }
            return
        }
        audioReconnectAttempt = 0
        _state.update {
            it.copy(
                audioActive = true,
                audioStream = StreamStatus.CONNECTING,
                audioRows = emptyList(),
                audioLevels = emptyList(),
                audioLatest = null,
                audioBackendLatest = null,
                audioError = null,
                audioNotice = null,
            )
        }
        connectAudio()
        audioCaptureEngine.start(
            consent = consentManager.requireConsent(CaptureMode.AUDIO),
            onWindow = { samples, onDevice, timestampMs -> handleAudioWindow(samples, onDevice, timestampMs) },
            onLevel = { level -> _state.update { it.copy(audioLevels = (it.audioLevels + level).takeLast(160)) } },
            onError = { message ->
                if (_state.value.audioActive) {
                    _state.update { it.copy(audioError = message, audioActive = false, audioStream = StreamStatus.TERMINATED) }
                    audioCaptureEngine.stop()
                    cancelAudioSocket()
                }
            },
        )
    }

    private fun handleAudioWindow(samples: FloatArray, onDevice: OnDeviceScore, timestampMs: Long) {
        if (!_state.value.audioActive) return
        if (onDevice.available) {
            val row = AudioLiveRow(
                id = rowIds.incrementAndGet(),
                timestampMs = timestampMs,
                source = "ON-DEVICE",
                classification = onDevice.classification,
                score = onDevice.score,
                latencyMs = onDevice.latencyMs.toDouble(),
                provisional = true,
                windowSeconds = 2.0,
                model = "${onDevice.architecture} ${onDevice.modelVersion}",
                note = onDevice.reason,
            )
            _state.update { state ->
                state.copy(
                    audioRows = (listOf(row) + state.audioRows).take(MAX_ROWS),
                    audioLatest = row,
                )
            }
        } else {
            _state.update { it.copy(audioError = onDevice.reason) }
        }
        // Every window is also sent to the backend for provisional re-evaluation.
        if (_state.value.audioStream == StreamStatus.LIVE) {
            audioWs?.send(RealtimePayloads.audioMessage(samples, timestampMs))
        }
    }

    private fun connectAudio() {
        val token = tokenStore.accessToken
        if (token.isNullOrBlank()) {
            _state.update { it.copy(audioError = "Your access token is missing. Sign in again.", audioStream = StreamStatus.TERMINATED) }
            return
        }
        val generation = ++audioGeneration
        val client = audioWs ?: RealtimeWsClient(okHttpClient, "audio").also { audioWs = it }
        client.close()
        _state.update { it.copy(audioStream = StreamStatus.CONNECTING) }
        client.connect(token, object : RealtimeWsClient.Listener {
            override fun onOpen() {
                if (generation != audioGeneration || !_state.value.audioActive) return
                audioReconnectAttempt = 0
                _state.update { it.copy(audioStream = StreamStatus.LIVE, audioError = null) }
            }

            override fun onMessage(text: String) {
                if (generation != audioGeneration || !_state.value.audioActive) return
                handleAudioMessage(text)
            }

            override fun onClosed(code: Int, reason: String) {
                if (generation != audioGeneration) return
                handleAudioDisconnect(code, reason)
            }

            override fun onFailure(message: String) {
                if (generation != audioGeneration) return
                handleAudioDisconnect(null, message)
            }
        })
    }

    private fun handleAudioMessage(text: String) {
        val obj = try {
            JSONObject(text)
        } catch (_: Exception) {
            return
        }
        when (obj.optString("type")) {
            "ready" -> _state.update { it.copy(audioStream = StreamStatus.LIVE) }
            "error" -> {
                val message = obj.optString("message", "The live audio stream reported an error.")
                _state.update { it.copy(audioError = message) }
            }
            "backpressure" -> _state.update { it.copy(audioNotice = obj.optString("message", "Some audio windows were dropped because the server is slower than the stream.")) }
            "audio_result" -> {
                val row = AudioLiveRow(
                    id = rowIds.incrementAndGet(),
                    timestampMs = obj.optLong("timestamp_ms", 0L),
                    source = "BACKEND",
                    classification = obj.optString("classification", "INCONCLUSIVE"),
                    score = if (obj.isNull("score")) null else obj.optDouble("score"),
                    latencyMs = if (obj.isNull("latency_ms")) null else obj.optDouble("latency_ms"),
                    provisional = true,
                    windowSeconds = if (obj.isNull("window_seconds")) null else obj.optDouble("window_seconds"),
                    model = "${obj.optString("architecture", "—")} ${obj.optString("model_version", "")}".trim(),
                    note = obj.optString("reason", "").ifBlank { null },
                )
                _state.update { state ->
                    state.copy(
                        audioRows = (listOf(row) + state.audioRows).take(MAX_ROWS),
                        audioBackendLatest = row,
                    )
                }
            }
        }
    }

    private fun handleAudioDisconnect(code: Int?, message: String) {
        if (!_state.value.audioActive) return
        val fatal = code == 4401 || code == 4403 || code == 4400
        val detail = when {
            code == 4401 -> "Live audio authentication failed. Sign in again."
            code == 4403 -> "Live audio was rejected: ${message.ifBlank { "consent or role problem" }}."
            code == 4400 -> "Live audio handshake was rejected: ${message.ifBlank { "bad start message" }}."
            code != null -> "Live audio connection closed (code $code)."
            else -> "Live audio connection error: $message"
        }
        _state.update { state ->
            state.copy(
                audioStream = StreamStatus.TERMINATED,
                audioError = if (fatal) detail else state.audioError,
                audioNotice = if (fatal) state.audioNotice else state.audioNotice ?: "$detail Partial results stay provisional.",
            )
        }
        if (fatal) {
            audioCaptureEngine.stop()
            _state.update { it.copy(audioActive = false) }
            return
        }
        scheduleAudioReconnect()
    }

    private fun scheduleAudioReconnect() {
        if (audioReconnectAttempt >= MAX_RECONNECT) {
            audioCaptureEngine.stop()
            _state.update {
                it.copy(
                    audioActive = false,
                    audioStream = StreamStatus.TERMINATED,
                    audioNotice = "Live audio stream is TERMINATED after $MAX_RECONNECT reconnect attempts. Partial results remain provisional. On-device screening stopped.",
                )
            }
            return
        }
        val attempt = audioReconnectAttempt++
        audioReconnectJob?.cancel()
        audioReconnectJob = viewModelScope.launch {
            delay(RECONNECT_DELAYS[attempt.coerceAtMost(RECONNECT_DELAYS.lastIndex)])
            if (_state.value.audioActive && consentManager.requireConsent(CaptureMode.AUDIO)) {
                connectAudio()
            }
        }
    }

    private fun cancelAudioSocket() {
        audioGeneration += 1
        audioReconnectJob?.cancel()
        audioReconnectJob = null
        audioWs?.close()
    }

    // ------------------------------------------------------------------ video

    fun startVideo() {
        if (!consentManager.requireConsent(CaptureMode.VIDEO)) {
            _state.update { it.copy(videoError = "Confirm consent before starting live video analysis.") }
            return
        }
        if (_state.value.videoActive) return
        if (tokenStore.accessToken.isNullOrBlank()) {
            _state.update { it.copy(videoError = "Your access token is missing. Sign in again.") }
            return
        }
        videoReconnectAttempt = 0
        videoStartedAt.set(SystemClock.elapsedRealtime())
        _state.update {
            it.copy(
                videoActive = true,
                videoStream = StreamStatus.CONNECTING,
                videoRows = emptyList(),
                videoLatest = null,
                videoStreamSummary = null,
                videoError = null,
                videoNotice = null,
            )
        }
        connectVideo()
    }

    private fun connectVideo() {
        val token = tokenStore.accessToken
        if (token.isNullOrBlank()) {
            _state.update { it.copy(videoError = "Your access token is missing. Sign in again.", videoStream = StreamStatus.TERMINATED) }
            return
        }
        val generation = ++videoGeneration
        val client = videoWs ?: RealtimeWsClient(okHttpClient, "video").also { videoWs = it }
        client.close()
        _state.update { it.copy(videoStream = StreamStatus.CONNECTING) }
        client.connect(token, object : RealtimeWsClient.Listener {
            override fun onOpen() {
                if (generation != videoGeneration || !_state.value.videoActive) return
                videoReconnectAttempt = 0
                _state.update { it.copy(videoStream = StreamStatus.LIVE, videoError = null) }
            }

            override fun onMessage(text: String) {
                if (generation != videoGeneration || !_state.value.videoActive) return
                handleVideoMessage(text)
            }

            override fun onClosed(code: Int, reason: String) {
                if (generation != videoGeneration) return
                handleVideoDisconnect(code, reason)
            }

            override fun onFailure(message: String) {
                if (generation != videoGeneration) return
                handleVideoDisconnect(null, message)
            }
        })
    }

    /** Called by the CameraX analyzer with a JPEG frame and a timestamp relative to stream start. */
    fun onVideoFrame(jpegBytes: ByteArray, timestampMs: Long) {
        if (!_state.value.videoActive) return
        if (jpegBytes.isEmpty() || jpegBytes.size > 650_000) {
            _state.update { it.copy(videoError = "Camera frame is too large for live analysis. Lower the camera resolution and try again.") }
            return
        }
        if (_state.value.videoStream == StreamStatus.LIVE) {
            videoWs?.send(RealtimePayloads.videoFrameMessage(jpegBytes, timestampMs))
        }
    }

    private fun handleVideoMessage(text: String) {
        val obj = try {
            JSONObject(text)
        } catch (_: Exception) {
            return
        }
        when (obj.optString("type")) {
            "ready" -> _state.update { it.copy(videoStream = StreamStatus.LIVE) }
            "error" -> _state.update { it.copy(videoError = obj.optString("message", "The live video stream reported an error.")) }
            "backpressure" -> _state.update { it.copy(videoNotice = obj.optString("message", "Some camera frames were dropped because the server is slower than the stream.")) }
            "video_result" -> {
                val stream = obj.optJSONObject("stream")
                val streamClass = stream?.optString("classification") ?: "INCONCLUSIVE"
                val sufficient = stream?.optBoolean("sufficient_evidence", false) ?: false
                val faceFrames = stream?.optInt("face_frames_in_window", 0) ?: 0
                val minFrames = stream?.optInt("min_face_frames", 5) ?: 5
                val median = if (stream == null || stream.isNull("median_score")) null else stream.optDouble("median_score")
                val temporalAlert = stream?.optBoolean("temporal_alert", false) ?: false
                val temporalNote = stream?.optString("temporal_note", "")?.ifBlank { null }
                val score = if (obj.isNull("score")) null else obj.optDouble("score")
                val latency = if (obj.isNull("latency_ms")) null else obj.optDouble("latency_ms")
                val timestampMs = obj.optLong("timestamp_ms", 0L)
                val row = VideoLiveRow(
                    id = rowIds.incrementAndGet(),
                    timestampMs = timestampMs,
                    frameIndex = if (obj.isNull("frame_index")) null else obj.optInt("frame_index"),
                    classification = obj.optString("classification", "INCONCLUSIVE"),
                    score = score,
                    latencyMs = latency,
                    provisional = true,
                    faceDetected = obj.optBoolean("face_detected", false),
                    streamClassification = streamClass,
                    streamSufficient = sufficient,
                    faceFrames = faceFrames,
                    minFaceFrames = minFrames,
                    medianScore = median,
                    temporalAlert = temporalAlert,
                    temporalNote = temporalNote,
                )
                val summary = VideoStreamSummary(
                    classification = if (sufficient) streamClass else "INCONCLUSIVE",
                    provisional = true,
                    medianScore = median,
                    latencyMs = latency,
                    faceFrames = faceFrames,
                    minFaceFrames = minFrames,
                    sufficientEvidence = sufficient,
                    temporalAlert = temporalAlert,
                    temporalNote = temporalNote,
                    timestampMs = timestampMs,
                )
                _state.update { state ->
                    state.copy(
                        videoRows = (listOf(row) + state.videoRows).take(MAX_ROWS),
                        videoLatest = row,
                        videoStreamSummary = summary,
                    )
                }
            }
        }
    }

    private fun handleVideoDisconnect(code: Int?, message: String) {
        if (!_state.value.videoActive) return
        val fatal = code == 4401 || code == 4403 || code == 4400
        val detail = when {
            code == 4401 -> "Live video authentication failed. Sign in again."
            code == 4403 -> "Live video was rejected: ${message.ifBlank { "consent or role problem" }}."
            code == 4400 -> "Live video handshake was rejected: ${message.ifBlank { "bad start message" }}."
            code != null -> "Live video connection closed (code $code)."
            else -> "Live video connection error: $message"
        }
        _state.update { state ->
            state.copy(
                videoStream = StreamStatus.TERMINATED,
                videoError = if (fatal) detail else state.videoError,
                videoNotice = if (fatal) state.videoNotice else state.videoNotice ?: "$detail Partial results stay provisional.",
            )
        }
        if (fatal) {
            _state.update { it.copy(videoActive = false) }
            return
        }
        scheduleVideoReconnect()
    }

    private fun scheduleVideoReconnect() {
        if (videoReconnectAttempt >= MAX_RECONNECT) {
            _state.update {
                it.copy(
                    videoActive = false,
                    videoStream = StreamStatus.TERMINATED,
                    videoNotice = "Live video stream is TERMINATED after $MAX_RECONNECT reconnect attempts. Partial results remain provisional. Camera capture stopped.",
                )
            }
            return
        }
        val attempt = videoReconnectAttempt++
        videoReconnectJob?.cancel()
        videoReconnectJob = viewModelScope.launch {
            delay(RECONNECT_DELAYS[attempt.coerceAtMost(RECONNECT_DELAYS.lastIndex)])
            if (_state.value.videoActive && consentManager.requireConsent(CaptureMode.VIDEO)) {
                connectVideo()
            }
        }
    }

    private fun cancelVideoSocket() {
        videoGeneration += 1
        videoReconnectJob?.cancel()
        videoReconnectJob = null
        videoWs?.close()
    }

    // ------------------------------------------------------------------ control

    fun stopAudio() {
        audioCaptureEngine.stop()
        cancelAudioSocket()
        _state.update {
            it.copy(
                audioActive = false,
                audioStream = StreamStatus.OFF,
                audioError = null,
                audioNotice = null,
            )
        }
    }

    fun stopVideo() {
        cancelVideoSocket()
        _state.update {
            it.copy(
                videoActive = false,
                videoStream = StreamStatus.OFF,
                videoError = null,
                videoNotice = null,
            )
        }
    }

    fun stopAll() {
        audioCaptureEngine.stop()
        cancelAudioSocket()
        cancelVideoSocket()
        consentManager.revokeAll()
        _state.update {
            it.copy(
                consentGiven = false,
                audioActive = false,
                videoActive = false,
                audioStream = StreamStatus.OFF,
                videoStream = StreamStatus.OFF,
                audioError = null,
                videoError = null,
                audioNotice = null,
                videoNotice = null,
            )
        }
    }

    override fun onCleared() {
        audioCaptureEngine.stop()
        cancelAudioSocket()
        cancelVideoSocket()
        consentManager.revokeAll()
        super.onCleared()
    }

    private companion object {
        const val MAX_ROWS = 80
        const val MAX_RECONNECT = 3
        val RECONNECT_DELAYS = longArrayOf(1_000L, 2_000L, 4_000L)
    }
}

package com.yourorg.deepfake.ui.audio

import android.content.Context
import android.net.Uri
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.api.AnalysisJobDetailDto
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.repository.AnalysisRepository
import com.yourorg.deepfake.data.repository.MediaFileStore
import com.yourorg.deepfake.data.repository.SelectedMedia
import com.yourorg.deepfake.data.repository.SelectionOutcome
import com.yourorg.deepfake.data.work.JobPollWorker
import com.yourorg.deepfake.domain.model.AudioResult
import com.yourorg.deepfake.domain.model.toDomain
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File
import javax.inject.Inject

enum class AudioStage { Idle, Validating, Uploading, Queued, Running, Completed, Failed, Loading }

data class AudioUiState(
    val stage: AudioStage = AudioStage.Idle,
    val selectedName: String? = null,
    val selectedSize: Long? = null,
    val selectedFormat: String? = null,
    val uploadProgress: Float = 0f,
    val job: AnalysisJobDetailDto? = null,
    val result: AudioResult? = null,
    val error: String? = null,
    val notice: String? = null,
    val playbackPath: String? = null,
    val playbackPreparing: Boolean = false,
    val playbackError: String? = null,
    val playbackPositionMs: Long = 0L,
)

@HiltViewModel
class AudioViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val repository: AnalysisRepository,
    private val mediaFileStore: MediaFileStore,
    @ApplicationContext private val context: Context,
) : ViewModel() {

    private val _state = MutableStateFlow(AudioUiState())
    val state: StateFlow<AudioUiState> = _state.asStateFlow()

    private var runJob: Job? = null
    private var playbackJob: Job? = null
    private var playbackFile: File? = null
    private var currentUpload: SelectedMedia? = null
    private var currentAnalysisId: Long? = null

    init {
        val initialId = savedStateHandle.get<Long>("analysisId") ?: -1L
        if (initialId > 0L) loadExisting(initialId) else _state.value = AudioUiState()
    }

    fun onFilePicked(uri: Uri?) {
        if (uri == null) return
        playbackJob?.cancel()
        repoDeletePlayback()
        runJob?.cancel()
        currentAnalysisId?.let { JobPollWorker.cancel(context, it) }
        currentUpload?.cacheFile?.let { mediaFileStore.deleteUploadCopy(it) }
        currentUpload = null
        runJob = viewModelScope.launch {
            _state.value = AudioUiState(stage = AudioStage.Validating)
            when (val outcome = mediaFileStore.prepare(uri, "AUDIO")) {
                is SelectionOutcome.Rejected -> {
                    _state.value = AudioUiState(stage = AudioStage.Idle, error = outcome.message)
                }
                is SelectionOutcome.Ready -> {
                    val media = outcome.media
                    currentUpload = media
                    _state.value = AudioUiState(
                        stage = AudioStage.Uploading,
                        selectedName = media.displayName,
                        selectedSize = media.sizeBytes,
                        selectedFormat = media.format,
                        uploadProgress = 0f,
                    )
                    uploadAndAnalyze(media)
                }
            }
        }
    }

    private suspend fun uploadAndAnalyze(media: SelectedMedia) {
        try {
            val uploaded = repository.uploadMedia("AUDIO", media.cacheFile, media.displayName, media.extension) { sent, total ->
                val fraction = if (total > 0) (sent.toFloat() / total.toFloat()).coerceIn(0f, 1f) else 0f
                _state.update { it.copy(stage = AudioStage.Uploading, uploadProgress = fraction) }
            }
            // The local picker copy is deleted after a successful upload.
            mediaFileStore.deleteUploadCopy(media.cacheFile)
            currentUpload = null

            val queued = repository.startAnalysis("AUDIO", uploaded.id)
            currentAnalysisId = queued.analysisId
            JobPollWorker.schedule(context, queued.analysisId)
            _state.update {
                it.copy(
                    stage = AudioStage.Queued,
                    uploadProgress = 1f,
                    job = AnalysisJobDetailDto(id = queued.analysisId, jobId = queued.jobId, mediaType = "AUDIO", status = queued.status, media = uploaded),
                    error = null,
                    notice = null,
                )
            }
            val final = repository.pollJob(queued.analysisId) { detail -> applyJob(detail, null) }
            applyJob(final, null)
        } catch (e: CancellationException) {
            mediaFileStore.deleteUploadCopy(media.cacheFile)
            currentUpload = null
            throw e
        } catch (e: ApiException) {
            mediaFileStore.deleteUploadCopy(media.cacheFile)
            currentUpload = null
            _state.update {
                it.copy(
                    stage = if (it.result != null) AudioStage.Completed else AudioStage.Failed,
                    error = e.message,
                    playbackPreparing = false,
                )
            }
        } catch (e: Exception) {
            mediaFileStore.deleteUploadCopy(media.cacheFile)
            currentUpload = null
            _state.update {
                it.copy(
                    stage = if (it.result != null) AudioStage.Completed else AudioStage.Failed,
                    error = e.message ?: "The audio analysis could not be completed.",
                    playbackPreparing = false,
                )
            }
        }
    }

    fun loadExisting(analysisId: Long) {
        runJob?.cancel()
        currentAnalysisId = analysisId
        runJob = viewModelScope.launch {
            _state.update { it.copy(stage = AudioStage.Loading, error = null, notice = null) }
            try {
                val detail = repository.fetchJob(analysisId)
                repository.cacheJob(detail)
                applyJob(detail, null)
            } catch (e: ApiException) {
                val cached = repository.getCachedJob(analysisId)
                if (cached != null && (e.statusCode == 0 || e.statusCode >= 500)) {
                    applyJob(cached, "Showing the cached result. The server could not be reached: ${e.message}")
                } else {
                    _state.update { it.copy(stage = AudioStage.Failed, error = e.message) }
                }
            } catch (e: Exception) {
                _state.update { it.copy(stage = AudioStage.Failed, error = e.message ?: "The job could not be loaded.") }
            }
        }
    }

    private fun applyJob(detail: AnalysisJobDetailDto, notice: String?) {
        val stage = when (detail.status) {
            "COMPLETED" -> AudioStage.Completed
            "FAILED" -> AudioStage.Failed
            "RUNNING" -> AudioStage.Running
            else -> AudioStage.Queued
        }
        val result = if (detail.status == "COMPLETED") {
            detail.audioResult?.toDomain(detail.id, detail.jobId ?: "#${detail.id}")
        } else {
            null
        }
        _state.update {
            it.copy(
                stage = stage,
                job = detail,
                result = result,
                error = if (stage == AudioStage.Failed) detail.errorMessage ?: "The analysis failed on the server." else null,
                notice = notice,
                playbackPositionMs = if (result == null) 0L else it.playbackPositionMs,
                uploadProgress = 1f,
                selectedName = detail.originalFilename ?: it.selectedName,
                selectedSize = detail.media?.sizeBytes ?: it.selectedSize,
                selectedFormat = detail.media?.extension?.uppercase() ?: it.selectedFormat,
            )
        }
        if (result != null && _state.value.playbackPath == null && !_state.value.playbackPreparing) {
            preparePlayback(result)
        }
    }

    private fun preparePlayback(result: AudioResult) {
        val mediaId = result.media?.id ?: _state.value.job?.media?.id ?: return
        val mediaExtension = result.media?.extension ?: _state.value.job?.media?.extension
        playbackJob?.cancel()
        playbackJob = viewModelScope.launch {
            _state.update { it.copy(playbackPreparing = true, playbackError = null) }
            try {
                val file = repository.materializePlaybackCopy(mediaId, mediaExtension)
                playbackFile = file
                _state.update { it.copy(playbackPreparing = false, playbackPath = file.absolutePath, playbackPositionMs = 0L) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _state.update {
                    it.copy(
                        playbackPreparing = false,
                        playbackPath = null,
                        playbackError = "Playback is unavailable: ${e.message ?: "the media could not be fetched."}",
                    )
                }
            }
        }
    }

    fun retryPreparePlayback() {
        val result = _state.value.result ?: return
        preparePlayback(result)
    }

    fun updatePlaybackPosition(positionMs: Long) {
        if (positionMs < 0) return
        _state.update { it.copy(playbackPositionMs = positionMs) }
    }

    fun dismissError() {
        _state.update { it.copy(error = null) }
    }

    fun refresh() {
        val id = _state.value.job?.id ?: currentAnalysisId
        if (id != null && id > 0) loadExisting(id) else _state.update { it.copy(error = null) }
    }

    fun cancelActive() {
        runJob?.cancel()
        runJob = null
        playbackJob?.cancel()
        repoDeletePlayback()
        currentUpload?.cacheFile?.let { mediaFileStore.deleteUploadCopy(it) }
        currentUpload = null
        currentAnalysisId?.let { JobPollWorker.cancel(context, it) }
        val hadResult = _state.value.result != null
        _state.update {
            if (hadResult) it.copy(
                stage = AudioStage.Completed,
                playbackPreparing = false,
            ) else AudioUiState(stage = AudioStage.Idle, error = "Upload or analysis was cancelled.")
        }
    }

    fun clearWorkspace() {
        runJob?.cancel()
        playbackJob?.cancel()
        currentUpload?.cacheFile?.let { mediaFileStore.deleteUploadCopy(it) }
        currentUpload = null
        currentAnalysisId?.let { JobPollWorker.cancel(context, it) }
        currentAnalysisId = null
        repoDeletePlayback()
        _state.value = AudioUiState()
    }

    private fun repoDeletePlayback() {
        playbackFile?.let { repository.deletePlaybackCopy(it) }
        playbackFile = null
    }

    override fun onCleared() {
        runJob?.cancel()
        playbackJob?.cancel()
        currentUpload?.cacheFile?.let { mediaFileStore.deleteUploadCopy(it) }
        repoDeletePlayback()
        super.onCleared()
    }
}

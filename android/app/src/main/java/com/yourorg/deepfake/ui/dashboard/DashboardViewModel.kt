package com.yourorg.deepfake.ui.dashboard

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.api.AnalysisSummaryDto
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.api.ModelsPayloadDto
import com.yourorg.deepfake.data.local.CachedJobEntity
import com.yourorg.deepfake.data.repository.AnalysisRepository
import com.yourorg.deepfake.data.repository.VerificationRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class DashboardState(
    val summary: AnalysisSummaryDto? = null,
    val models: ModelsPayloadDto? = null,
    val pendingVerifications: Int? = null,
    val cachedJobs: List<CachedJobEntity> = emptyList(),
    val loading: Boolean = true,
    val refreshing: Boolean = false,
    val error: String? = null,
    val modelsError: String? = null,
    val pendingError: String? = null,
)

@HiltViewModel
class DashboardViewModel @Inject constructor(
    private val analysisRepository: AnalysisRepository,
    private val verificationRepository: VerificationRepository,
) : ViewModel() {

    private val _state = MutableStateFlow(DashboardState())
    val state: StateFlow<DashboardState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            analysisRepository.observeCachedJobs().collect { jobs ->
                _state.update { it.copy(cachedJobs = jobs) }
            }
        }
        refresh(initial = true)
    }

    fun refresh(initial: Boolean = false) {
        viewModelScope.launch {
            _state.update { it.copy(loading = initial, refreshing = !initial, error = if (initial) null else it.error) }
            coroutineScope {
                val summaryDeferred = async { runCatching { analysisRepository.getSummary() } }
                val modelsDeferred = async { runCatching { analysisRepository.getModels() } }
                val pendingDeferred = async { runCatching { verificationRepository.pendingSessionCount() } }

                val summaryResult = summaryDeferred.await()
                val modelsResult = modelsDeferred.await()
                val pendingResult = pendingDeferred.await()

                _state.update { current ->
                    current.copy(
                        loading = false,
                        refreshing = false,
                        summary = summaryResult.getOrNull() ?: current.summary,
                        error = summaryResult.exceptionOrNull()?.message,
                        models = modelsResult.getOrNull() ?: current.models,
                        modelsError = modelsResult.exceptionOrNull()?.message,
                        pendingVerifications = pendingResult.getOrNull() ?: current.pendingVerifications,
                        pendingError = pendingResult.exceptionOrNull()?.message,
                    )
                }
            }
            try {
                analysisRepository.pruneCache(30)
            } catch (_: Exception) {
                // Cache pruning is best effort.
            }
        }
    }
}

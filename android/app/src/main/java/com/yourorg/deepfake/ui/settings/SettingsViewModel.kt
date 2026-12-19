package com.yourorg.deepfake.ui.settings

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.api.ModelsPayloadDto
import com.yourorg.deepfake.data.local.Preferences
import com.yourorg.deepfake.data.local.PrivacyPreferences
import com.yourorg.deepfake.data.repository.AnalysisRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class SettingsUiState(
    val privacy: PrivacyPreferences = PrivacyPreferences(),
    val models: ModelsPayloadDto? = null,
    val modelsLoading: Boolean = true,
    val modelsError: String? = null,
)

@HiltViewModel
class SettingsViewModel @Inject constructor(
    private val preferences: Preferences,
    private val analysisRepository: AnalysisRepository,
) : ViewModel() {

    private val _state = MutableStateFlow(SettingsUiState())
    val state: StateFlow<SettingsUiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            preferences.privacy.collect { privacy ->
                _state.update { it.copy(privacy = privacy) }
            }
        }
        loadModels()
    }

    fun loadModels() {
        viewModelScope.launch {
            _state.update { it.copy(modelsLoading = true, modelsError = null) }
            try {
                val models = analysisRepository.getModels()
                _state.update { it.copy(modelsLoading = false, models = models) }
            } catch (e: ApiException) {
                _state.update { it.copy(modelsLoading = false, modelsError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(modelsLoading = false, modelsError = e.message ?: "Model performance could not be loaded.") }
            }
        }
    }

    fun setCacheRetentionDays(days: Int) = preferences.setCacheRetentionDays(days)

    fun setTrainingConsent(enabled: Boolean) = preferences.setTrainingConsent(enabled)

    fun setRecordingConsent(enabled: Boolean) = preferences.setRecordingConsent(enabled)
}

package com.yourorg.deepfake.ui.verification

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.api.JobSummaryDto
import com.yourorg.deepfake.data.api.TrustedIdentityDto
import com.yourorg.deepfake.data.api.VerificationEventRequest
import com.yourorg.deepfake.data.api.VerificationSessionDetailDto
import com.yourorg.deepfake.data.api.VerificationSessionSummaryDto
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

data class EnrollmentNotice(val kind: String, val label: String, val enrollmentCode: String?, val notice: String?)

data class NewSessionForm(
    val claimedIdentity: String = "",
    val channel: String = "VIDEO_CALL",
    val method: String = "TRUSTED_CALLBACK",
    val identityId: Long? = null,
    val requestText: String = "",
    val audioAnalysisId: Long? = null,
    val videoAnalysisId: Long? = null,
)

data class VerificationUiState(
    val loading: Boolean = true,
    val identities: List<TrustedIdentityDto> = emptyList(),
    val sessions: List<VerificationSessionSummaryDto> = emptyList(),
    val jobs: List<JobSummaryDto> = emptyList(),
    val selected: VerificationSessionDetailDto? = null,
    val loadError: String? = null,
    val sessionError: String? = null,
    val sessionLoading: Boolean = false,
    val form: NewSessionForm = NewSessionForm(),
    val formError: String? = null,
    val creatingSession: Boolean = false,
    val identityBusy: Boolean = false,
    val identityError: String? = null,
    val enrollmentNotice: EnrollmentNotice? = null,
    val eventBusy: Boolean = false,
    val eventError: String? = null,
    val actionNotice: String? = null,
    val successNotice: String? = null,
)

@HiltViewModel
class VerificationViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val repository: VerificationRepository,
) : ViewModel() {

    private val _state = MutableStateFlow(VerificationUiState())
    val state: StateFlow<VerificationUiState> = _state.asStateFlow()
    private val initialSessionId: Long = savedStateHandle.get<Long>("sessionId") ?: -1L

    init {
        loadAll()
    }

    fun loadAll() {
        viewModelScope.launch {
            _state.update { it.copy(loading = true, loadError = null) }
            try {
                coroutineScope {
                    val identitiesDeferred = async { repository.listIdentities() }
                    val sessionsDeferred = async { repository.listSessions(limit = 30) }
                    val jobsDeferred = async { repository.completedJobs() }
                    val identities = identitiesDeferred.await()
                    val sessions = sessionsDeferred.await()
                    val jobs = jobsDeferred.await()
                    _state.update {
                        it.copy(
                            loading = false,
                            identities = identities,
                            sessions = sessions,
                            jobs = jobs,
                        )
                    }
                }
                if (initialSessionId > 0L && _state.value.selected == null) selectSession(initialSessionId)
            } catch (e: ApiException) {
                _state.update { it.copy(loading = false, loadError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(loading = false, loadError = e.message ?: "Verification data could not be loaded.") }
            }
        }
    }

    private suspend fun refreshSessions() {
        try {
            val sessions = repository.listSessions(limit = 30)
            _state.update { it.copy(sessions = sessions) }
        } catch (_: Exception) {
            // Keep the existing session list; the active session stays visible.
        }
    }

    fun selectSession(sessionId: Long) {
        viewModelScope.launch {
            _state.update { it.copy(sessionLoading = true, sessionError = null, eventError = null, actionNotice = null, successNotice = null) }
            try {
                val detail = repository.getSession(sessionId)
                _state.update { it.copy(sessionLoading = false, selected = detail) }
            } catch (e: ApiException) {
                _state.update { it.copy(sessionLoading = false, sessionError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(sessionLoading = false, sessionError = e.message ?: "The session could not be loaded.") }
            }
        }
    }

    fun closeSession() {
        _state.update { it.copy(selected = null, sessionError = null, eventError = null, actionNotice = null, successNotice = null) }
    }

    fun dismissLoadError() = _state.update { it.copy(loadError = null) }
    fun dismissFormError() = _state.update { it.copy(formError = null) }
    fun dismissIdentityError() = _state.update { it.copy(identityError = null) }
    fun dismissEnrollmentNotice() = _state.update { it.copy(enrollmentNotice = null) }
    fun dismissSessionError() = _state.update { it.copy(sessionError = null) }
    fun dismissEventError() = _state.update { it.copy(eventError = null) }

    // ---------------------------------------------------------------- form

    fun updateClaimedIdentity(value: String) = _state.update { it.copy(form = it.form.copy(claimedIdentity = value), formError = null) }
    fun updateRequestText(value: String) = _state.update { it.copy(form = it.form.copy(requestText = value), formError = null) }
    fun updateChannel(value: String) = _state.update { it.copy(form = it.form.copy(channel = value), formError = null) }
    fun updateMethod(value: String) {
        _state.update { state ->
            val required = requiredKindForMethod(value)
            val stillValid = state.identities.any { it.id == state.form.identityId && it.kind == required && it.isActive }
            val fallback = state.identities.firstOrNull { it.kind == required && it.isActive }?.id
            state.copy(form = state.form.copy(method = value, identityId = if (stillValid) state.form.identityId else fallback), formError = null)
        }
    }

    fun updateIdentitySelection(identityId: Long?) = _state.update { it.copy(form = it.form.copy(identityId = identityId), formError = null) }
    fun updateAudioAnalysisId(id: Long?) = _state.update { it.copy(form = it.form.copy(audioAnalysisId = id), formError = null) }
    fun updateVideoAnalysisId(id: Long?) = _state.update { it.copy(form = it.form.copy(videoAnalysisId = id), formError = null) }

    fun createSession() {
        val current = _state.value
        if (current.creatingSession) return
        val form = current.form
        if (form.claimedIdentity.isBlank()) {
            _state.update { it.copy(formError = "Describe who or what is claiming to make this request.") }
            return
        }
        val requiredKind = requiredKindForMethod(form.method)
        val identity = current.identities.firstOrNull { it.id == form.identityId && it.kind == requiredKind && it.isActive }
        if (identity == null) {
            _state.update {
                it.copy(
                    formError = "Add an active ${if (requiredKind == "TRUSTED_CONTACT") "trusted contact" else "registered identity"} before creating this session."
                )
            }
            return
        }
        _state.update { it.copy(creatingSession = true, formError = null, successNotice = null) }
        viewModelScope.launch {
            try {
                val detail = repository.createSession(
                    claimedIdentity = form.claimedIdentity,
                    channel = form.channel,
                    requestText = form.requestText,
                    method = form.method,
                    trustedIdentityId = identity.id,
                    audioAnalysisId = form.audioAnalysisId,
                    videoAnalysisId = form.videoAnalysisId,
                )
                _state.update {
                    it.copy(
                        creatingSession = false,
                        selected = detail,
                        form = NewSessionForm(method = it.form.method, channel = it.form.channel, identityId = identity.id),
                        eventError = null,
                        actionNotice = null,
                        successNotice = "Verification session created. Complete the independent confirmation step below.",
                    )
                }
                refreshSessions()
            } catch (e: ApiException) {
                _state.update { it.copy(creatingSession = false, formError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(creatingSession = false, formError = e.message ?: "The session could not be created.") }
            }
        }
    }

    // ---------------------------------------------------------------- identities

    fun createIdentity(kind: String, label: String, identifier: String, onSuccess: () -> Unit = {}) {
        if (_state.value.identityBusy) return
        if (label.isBlank()) {
            _state.update { it.copy(identityError = "Enter a label for this identity.") }
            return
        }
        if (identifier.isBlank()) {
            _state.update { it.copy(identityError = "Enter a phone number, account or other identifier.") }
            return
        }
        _state.update { it.copy(identityBusy = true, identityError = null) }
        viewModelScope.launch {
            try {
                val result = repository.createIdentity(kind, label, identifier)
                val updatedIdentities = listOf(result.identity) + _state.value.identities.filter { it.id != result.identity.id }
                _state.update { state ->
                    val stillValid = state.form.identityId?.let { id -> updatedIdentities.any { it.id == id && it.isActive } } == true
                    state.copy(
                        identityBusy = false,
                        identities = updatedIdentities,
                        enrollmentNotice = EnrollmentNotice(
                            kind = result.identity.kind,
                            label = result.identity.label,
                            enrollmentCode = result.enrollmentCode,
                            notice = result.enrollmentNotice,
                        ),
                        form = if (result.identity.kind == requiredKindForMethod(state.form.method) && !stillValid) {
                            state.form.copy(identityId = result.identity.id)
                        } else {
                            state.form
                        },
                    )
                }
                onSuccess()
            } catch (e: ApiException) {
                _state.update { it.copy(identityBusy = false, identityError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(identityBusy = false, identityError = e.message ?: "The identity could not be saved.") }
            }
        }
    }

    fun deleteIdentity(identityId: Long) {
        viewModelScope.launch {
            try {
                repository.deleteIdentity(identityId)
                val remaining = _state.value.identities.filter { it.id != identityId }
                _state.update { state ->
                    val stillValid = remaining.any { it.id == state.form.identityId && it.isActive }
                    state.copy(
                        identities = remaining,
                        identityError = null,
                        form = if (stillValid) state.form else state.form.copy(identityId = null),
                    )
                }
            } catch (e: ApiException) {
                _state.update { it.copy(identityError = e.message) }
            } catch (e: Exception) {
                _state.update { it.copy(identityError = e.message ?: "The identity could not be deleted.") }
            }
        }
    }

    // ---------------------------------------------------------------- events

    fun recordEvent(request: VerificationEventRequest) {
        val session = _state.value.selected ?: return
        if (_state.value.eventBusy) return
        _state.update { it.copy(eventBusy = true, eventError = null, actionNotice = null, successNotice = null) }
        viewModelScope.launch {
            try {
                val detail = repository.recordEvent(session.id, request)
                _state.update { it.copy(eventBusy = false, selected = detail, actionNotice = "Outcome recorded for session ${detail.sessionId}.") }
                refreshSessions()
            } catch (e: ApiException) {
                _state.update { it.copy(eventBusy = false, eventError = e.message) }
                try {
                    val refreshed = repository.getSession(session.id)
                    _state.update { it.copy(selected = refreshed) }
                } catch (_: Exception) {
                    // Keep the existing session visible.
                }
                refreshSessions()
            } catch (e: Exception) {
                _state.update { it.copy(eventBusy = false, eventError = e.message ?: "The outcome could not be recorded.") }
            }
        }
    }

    companion object {
        fun requiredKindForMethod(method: String): String =
            if (method == "REGISTERED_IDENTITY") "REGISTERED_IDENTITY" else "TRUSTED_CONTACT"
    }
}

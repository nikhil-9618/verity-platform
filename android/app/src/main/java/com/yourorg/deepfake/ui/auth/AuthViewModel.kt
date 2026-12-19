package com.yourorg.deepfake.ui.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.api.SessionEvents
import com.yourorg.deepfake.data.api.UserDto
import com.yourorg.deepfake.data.repository.AuthRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

enum class AuthMode { LOGIN, REGISTER }

data class AuthFormState(
    val mode: AuthMode = AuthMode.LOGIN,
    val email: String = "",
    val password: String = "",
    val submitting: Boolean = false,
    val emailError: String? = null,
    val passwordError: String? = null,
    val generalError: String? = null,
)

sealed interface AuthUiState {
    data object Checking : AuthUiState
    data class Unauthenticated(val notice: String? = null) : AuthUiState
    data class Authenticated(val user: UserDto) : AuthUiState
}

@HiltViewModel
class AuthViewModel @Inject constructor(
    private val repository: AuthRepository,
    private val sessionEvents: SessionEvents,
) : ViewModel() {

    private val _uiState = MutableStateFlow<AuthUiState>(AuthUiState.Checking)
    val uiState: StateFlow<AuthUiState> = _uiState.asStateFlow()

    private val _form = MutableStateFlow(AuthFormState())
    val form: StateFlow<AuthFormState> = _form.asStateFlow()

    init {
        viewModelScope.launch {
            sessionEvents.expired.collect { reason ->
                _form.value = AuthFormState()
                _uiState.value = AuthUiState.Unauthenticated(reason)
            }
        }
        viewModelScope.launch {
            try {
                val user = repository.restoreSession()
                _uiState.value = if (user != null) AuthUiState.Authenticated(user) else AuthUiState.Unauthenticated()
            } catch (e: ApiException) {
                _uiState.value = if (e.statusCode == 401 || e.statusCode == 403) {
                    AuthUiState.Unauthenticated("Your session expired. Sign in again.")
                } else {
                    // The server is unreachable: do not pretend to be signed in, and do not fake a session.
                    AuthUiState.Unauthenticated("Could not restore your session: ${e.message}")
                }
            } catch (_: Exception) {
                _uiState.value = AuthUiState.Unauthenticated()
            }
        }
    }

    fun updateEmail(value: String) {
        _form.update { it.copy(email = value, emailError = null, generalError = null) }
    }

    fun updatePassword(value: String) {
        _form.update { it.copy(password = value, passwordError = null, generalError = null) }
    }

    fun toggleMode() {
        _form.update {
            it.copy(
                mode = if (it.mode == AuthMode.LOGIN) AuthMode.REGISTER else AuthMode.LOGIN,
                password = "",
                emailError = null,
                passwordError = null,
                generalError = null,
            )
        }
    }

    fun submit() {
        val current = _form.value
        if (current.submitting) return
        val email = current.email.trim()
        val emailError = when {
            email.isEmpty() -> "Enter your email address."
            !EMAIL_PATTERN.matches(email) -> "Enter a valid email address."
            else -> null
        }
        val passwordError = when {
            current.password.isEmpty() -> "Enter your password."
            current.mode == AuthMode.REGISTER && current.password.length < 12 -> "Use at least 12 characters."
            else -> null
        }
        if (emailError != null || passwordError != null) {
            _form.update { it.copy(emailError = emailError, passwordError = passwordError, generalError = null) }
            return
        }
        _form.update { it.copy(submitting = true, emailError = null, passwordError = null, generalError = null) }
        viewModelScope.launch {
            try {
                val user = if (current.mode == AuthMode.LOGIN) {
                    repository.login(email, current.password)
                } else {
                    repository.register(email, current.password)
                }
                _form.update { AuthFormState() }
                _uiState.value = AuthUiState.Authenticated(user)
            } catch (e: ApiException) {
                val message = e.message
                val lower = message.lowercase()
                when {
                    e.statusCode == 401 -> _form.update { it.copy(submitting = false, passwordError = "Invalid email or password.") }
                    e.statusCode == 409 -> _form.update { it.copy(submitting = false, emailError = "An account with this email already exists.") }
                    e.statusCode == 422 && lower.contains("password") -> _form.update { it.copy(submitting = false, passwordError = message) }
                    e.statusCode == 422 && lower.contains("email") -> _form.update { it.copy(submitting = false, emailError = message) }
                    else -> _form.update { it.copy(submitting = false, generalError = message) }
                }
            } catch (e: Exception) {
                _form.update { it.copy(submitting = false, generalError = e.message ?: "Something went wrong. Try again.") }
            }
        }
    }

    fun signOut(onDone: () -> Unit = {}) {
        viewModelScope.launch {
            repository.logout()
            _form.value = AuthFormState()
            _uiState.value = AuthUiState.Unauthenticated("You signed out. Cached results are cleared on this device.")
            onDone()
        }
    }

    private companion object {
        val EMAIL_PATTERN = Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$")
    }
}

package com.yourorg.deepfake.ui.auth

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.PrimaryButton
import com.yourorg.deepfake.ui.components.WorkbenchTextField
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors

/**
 * Login and Register share one plain two-field form. No marketing copy, no
 * illustration. Field errors appear directly under the failing field.
 */
@Composable
fun AuthScreen(viewModel: AuthViewModel, notice: String? = null, modifier: Modifier = Modifier) {
    val form by viewModel.form.collectAsStateWithLifecycle()
    val isRegister = form.mode == AuthMode.REGISTER
    val submitLabel = if (isRegister) "Create account" else "Sign in"
    val toggleInteraction = remember { MutableInteractionSource() }

    Box(
        modifier = modifier
            .fillMaxSize()
            .background(WorkbenchColors.Ink950)
            .imePadding(),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier = Modifier
                .widthIn(max = 420.dp)
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 24.dp)
                .verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("DEEPFAKE VERIFICATION", style = KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(6.dp))
            Text(
                if (isRegister) "Create account" else "Sign in",
                style = MaterialTheme.typography.headlineMedium,
                color = WorkbenchColors.TextStrong,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(18.dp))
            Surface(
                modifier = Modifier.fillMaxWidth(),
                color = WorkbenchColors.Panel.copy(alpha = 0.8f),
                shape = RoundedCornerShape(10.dp),
                border = androidx.compose.foundation.BorderStroke(1.dp, WorkbenchColors.Border),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    if (!notice.isNullOrBlank()) {
                        InlineAlert(tone = AlertTone.Info, message = notice)
                        Spacer(Modifier.height(12.dp))
                    }
                    if (!form.generalError.isNullOrBlank()) {
                        InlineAlert(tone = AlertTone.Error, message = form.generalError)
                        Spacer(Modifier.height(12.dp))
                    }
                    if (isRegister) {
                        WorkbenchTextField(
                            value = form.fullName,
                            onValueChange = viewModel::updateFullName,
                            label = "Full name",
                            placeholder = "Alex Morgan",
                            error = form.nameError,
                            enabled = !form.submitting,
                            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                        )
                        Spacer(Modifier.height(12.dp))
                    }
                    WorkbenchTextField(
                        value = form.code,
                        onValueChange = viewModel::updateCode,
                        label = "Secret code",
                        placeholder = "4 letters or numbers",
                        error = form.codeError,
                        enabled = !form.submitting,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, imeAction = ImeAction.Next),
                    )
                    Spacer(Modifier.height(12.dp))
                    WorkbenchTextField(
                        value = form.password,
                        onValueChange = viewModel::updatePassword,
                        label = "Password",
                        placeholder = if (isRegister) "More than 6 characters" else "Password for this code",
                        error = form.passwordError,
                        enabled = !form.submitting,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                    )
                    Spacer(Modifier.height(16.dp))
                    PrimaryButton(
                        text = submitLabel,
                        onClick = viewModel::submit,
                        loading = form.submitting,
                        enabled = !form.submitting,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(12.dp))
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Text(
                            text = if (isRegister) "Already have an account? Sign in" else "Need an account? Create account",
                            style = MaterialTheme.typography.labelMedium,
                            color = WorkbenchColors.Cyan,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier
                                .clip(RoundedCornerShape(4.dp))
                                .clickable(
                                    enabled = !form.submitting,
                                    interactionSource = toggleInteraction,
                                    indication = null,
                                    onClick = viewModel::toggleMode,
                                )
                                .padding(6.dp),
                        )
                    }
                }
            }
            Spacer(Modifier.height(14.dp))
            Text(
                "Results are model output, not proof. Audio and video findings stay separate.",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Faint,
                textAlign = TextAlign.Center,
            )
        }
    }
}


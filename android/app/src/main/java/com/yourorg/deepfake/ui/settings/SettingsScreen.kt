package com.yourorg.deepfake.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yourorg.deepfake.BuildConfig
import com.yourorg.deepfake.data.api.MetricsDto
import com.yourorg.deepfake.data.api.ModelEntryDto
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.KeyValue
import com.yourorg.deepfake.ui.components.LoadingRow
import com.yourorg.deepfake.ui.components.ScreenHeader
import com.yourorg.deepfake.ui.components.SecondaryButton
import com.yourorg.deepfake.ui.components.SectionHeader
import com.yourorg.deepfake.ui.components.StatusChip
import com.yourorg.deepfake.ui.components.TextLink
import com.yourorg.deepfake.ui.components.WorkbenchCard
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.MonoStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.util.Formatters

private val SETTINGS_TABS = listOf("ACCOUNT" to "Account", "PRIVACY" to "Privacy", "PERFORMANCE" to "Model performance")

@Composable
fun SettingsScreen(
    userEmail: String?,
    onSignOut: () -> Unit,
    modifier: Modifier = Modifier,
    viewModel: SettingsViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    var tab by rememberSaveable { mutableStateOf("ACCOUNT") }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ScreenHeader(
            kicker = "Device and account",
            title = "Settings",
            description = "Account details, local privacy preferences and separate audio and video model performance.",
        )
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SETTINGS_TABS.forEach { (value, label) ->
                val selected = tab == value
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .background(if (selected) WorkbenchColors.Cyan.copy(alpha = 0.12f) else WorkbenchColors.Ink950.copy(alpha = 0.4f))
                        .border(1.dp, if (selected) WorkbenchColors.Cyan else WorkbenchColors.BorderStrong, RoundedCornerShape(6.dp))
                        .clickable { tab = value }
                        .padding(horizontal = 12.dp, vertical = 7.dp),
                ) {
                    Text(label, style = MaterialTheme.typography.labelMedium, color = if (selected) WorkbenchColors.Cyan else WorkbenchColors.Text)
                }
            }
        }

        when (tab) {
            "ACCOUNT" -> AccountTab(userEmail = userEmail, onSignOut = onSignOut)
            "PRIVACY" -> PrivacyTab(state = state, viewModel = viewModel)
            else -> PerformanceTab(state = state, viewModel = viewModel)
        }
        Spacer(Modifier.height(10.dp))
    }
}

@Composable
private fun AccountTab(userEmail: String?, onSignOut: () -> Unit) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Session",
            title = "Account",
            description = "Signed in with the backend account stored securely on this device.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            KeyValue("Secret code", userEmail ?: "—")
            KeyValue("API base URL", BuildConfig.API_BASE_URL, mono = true)
            Text(
                "The base URL is compiled into the ${if (BuildConfig.DEBUG) "debug" else "release"} build type. It is not editable at runtime and no API key is stored in the APK.",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Muted,
            )
            Text(
                "Tokens are stored in EncryptedSharedPreferences. Signing out clears the tokens, the refresh cookie and all cached analysis results on this device.",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Muted,
            )
            SecondaryButton(text = "Sign out", onClick = onSignOut, danger = true)
        }
    }
}

@Composable
private fun PrivacyTab(state: SettingsUiState, viewModel: SettingsViewModel) {
    val privacy = state.privacy
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Local preferences",
            title = "Privacy",
            description = "These preferences are stored on this device only. They do not change server-side retention and they do not start recording or training uploads.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column {
                Text("Local cache retention", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                Spacer(Modifier.height(4.dp))
                Text(
                    "Keeps cached analysis results on this device for the selected number of days. Older rows are pruned by cache maintenance; the server retention is controlled by the backend.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Muted,
                )
                Spacer(Modifier.height(6.dp))
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(7, 30, 90, 365).forEach { days ->
                        val selected = privacy.cacheRetentionDays == days
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .background(if (selected) WorkbenchColors.Cyan.copy(alpha = 0.12f) else WorkbenchColors.Ink950.copy(alpha = 0.4f))
                                .border(1.dp, if (selected) WorkbenchColors.Cyan else WorkbenchColors.BorderStrong, RoundedCornerShape(6.dp))
                                .clickable { viewModel.setCacheRetentionDays(days) }
                                .padding(horizontal = 10.dp, vertical = 6.dp),
                        ) {
                            Text("$days days", style = MaterialTheme.typography.labelMedium, color = if (selected) WorkbenchColors.Cyan else WorkbenchColors.Text)
                        }
                    }
                }
            }
            HorizontalRule()
            ConsentToggleRow(
                title = "Training data consent",
                checked = privacy.trainingConsent,
                onCheckedChange = viewModel::setTrainingConsent,
                description = "Off by default. This toggle only records your preference. It does not upload recordings, media, identity data or results for training.",
            )
            HorizontalRule()
            ConsentToggleRow(
                title = "Recording consent",
                checked = privacy.recordingConsent,
                onCheckedChange = viewModel::setRecordingConsent,
                description = "Off by default. Recording stays off in this app. Live analysis never writes microphone audio or camera frames to disk. A separate explicit consent checkbox is still required on the Real-time monitor for every live session.",
            )
            InlineAlert(
                tone = AlertTone.Info,
                message = "Consent is required before any microphone or camera capture. Revoking consent on the Real-time monitor stops the active live session.",
            )
        }
    }
}

@Composable
private fun ConsentToggleRow(title: String, checked: Boolean, onCheckedChange: (Boolean) -> Unit, description: String) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .clickable { onCheckedChange(!checked) }
            .padding(vertical = 2.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Checkbox(
            checked = checked,
            onCheckedChange = { onCheckedChange(it) },
            colors = CheckboxDefaults.colors(
                checkedColor = WorkbenchColors.Cyan,
                uncheckedColor = WorkbenchColors.Muted,
                checkmarkColor = WorkbenchColors.Ink950,
            ),
        )
        Spacer(Modifier.width(6.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
            Spacer(Modifier.height(2.dp))
            Text(description, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            Spacer(Modifier.height(2.dp))
            Text(if (checked) "Preference saved: ON (local only)" else "Preference saved: OFF", style = MonoSmallStyle, color = if (checked) WorkbenchColors.Amber else WorkbenchColors.Faint)
        }
    }
}

@Composable
private fun PerformanceTab(state: SettingsUiState, viewModel: SettingsViewModel) {
    val models = state.models
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Reported by backend",
            title = "Model performance",
            description = "Metrics come from GET /api/v1/models. Audio and video models are listed and measured separately. Missing metrics are shown as not reported, never estimated on the device.",
            trailing = { TextLink("Refresh", onClick = viewModel::loadModels) },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (state.modelsLoading && models == null) LoadingRow("Loading model performance…")
            if (state.modelsError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Model performance unavailable", message = state.modelsError) {
                    TextLink("Try again", onClick = viewModel::loadModels)
                }
            }
            if (models != null) {
                val hasDevelopmentModel = (models.audio + models.video).any {
                    it.status.contains("DEVELOPMENT", ignoreCase = true) || it.status.contains("CALIBRATION", ignoreCase = true)
                }
                if (hasDevelopmentModel) {
                    InlineAlert(
                        tone = AlertTone.Warning,
                        title = "Development calibration models",
                        message = "One or more models are marked as development calibration only. Their reported numbers are not validation for real-world operational decisions.",
                    )
                }
                models.separationPolicy?.takeIf { it.isNotBlank() }?.let { policy ->
                    Text(policy, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                }
                ModelGroup(title = "Audio models", entries = models.audio, defaultArch = models.defaults["audio"])
                ModelGroup(title = "Video models", entries = models.video, defaultArch = models.defaults["video"])
            }
        }
    }
}

@Composable
private fun ModelGroup(title: String, entries: List<ModelEntryDto>, defaultArch: String?) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title.uppercase(), style = KickerStyle, color = WorkbenchColors.Cyan)
        if (entries.isEmpty()) {
            EmptyPanel("No $title returned", "The backend returned no entries for this media type.")
        }
        entries.forEach { entry -> ModelEntryCard(entry = entry, isDefault = defaultArch == entry.architecture) }
    }
}

@Composable
private fun ModelEntryCard(entry: ModelEntryDto, isDefault: Boolean) {
    val statusColor = when {
        entry.status.contains("ERROR", ignoreCase = true) || entry.weightsPresent == false -> WorkbenchColors.Rose
        entry.status.contains("DEVELOPMENT", ignoreCase = true) || entry.status.contains("CALIBRATION", ignoreCase = true) -> WorkbenchColors.Amber
        entry.weightsPresent == true -> WorkbenchColors.Green
        else -> WorkbenchColors.Muted
    }
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(WorkbenchColors.Ink950.copy(alpha = 0.4f))
            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
            .padding(11.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(entry.architecture.ifBlank { "unnamed model" }, style = MonoStyle.copy(fontWeight = FontWeight.SemiBold), color = WorkbenchColors.TextStrong)
            if (isDefault) StatusChip("default", color = WorkbenchColors.Cyan)
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            StatusChip(entry.status, color = statusColor)
            Text(
                "version ${entry.modelVersion ?: "—"} · weights ${if (entry.weightsPresent == true) "present" else "missing"} · metadata ${if (entry.metadataPresent == true) "present" else "missing"}",
                style = MonoSmallStyle,
                color = WorkbenchColors.Muted,
            )
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            KeyValue("Dataset", entry.dataset?.let { "$it (${entry.datasetKind ?: "kind unknown"})" } ?: "—")
            KeyValue("Scope", entry.metricsScope ?: "Not reported")
            KeyValue("Thresholds", "${entry.thresholdLow?.let { Formatters.score(it) } ?: "—"} / ${entry.thresholdHigh?.let { Formatters.score(it) } ?: "—"}", mono = true)
        }
        entry.notes?.takeIf { it.isNotBlank() }?.let { notes ->
            Text(notes, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
        }
        MetricsTable(label = "Validation metrics", metrics = entry.validationMetrics)
        MetricsTable(label = "Test metrics", metrics = entry.testMetrics)
    }
}

@Composable
private fun MetricsTable(label: String, metrics: MetricsDto?) {
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(label.uppercase(), style = KickerStyle, color = WorkbenchColors.Cyan)
            if (metrics == null) {
                Spacer(Modifier.width(8.dp))
                Text("not reported", style = MonoSmallStyle, color = WorkbenchColors.Faint)
            }
        }
        if (metrics != null) {
            Spacer(Modifier.height(4.dp))
            Box(Modifier.horizontalScroll(rememberScrollState())) {
                Column(Modifier.widthIn(min = 860.dp)) {
                    Row(Modifier.padding(bottom = 3.dp)) {
                        MetricHeader("Samples", 62.dp)
                        MetricHeader("Threshold", 74.dp)
                        MetricHeader("Accuracy", 74.dp)
                        MetricHeader("Precision", 74.dp)
                        MetricHeader("Recall", 68.dp)
                        MetricHeader("F1", 68.dp)
                        MetricHeader("FAR", 68.dp)
                        MetricHeader("FRR", 68.dp)
                        MetricHeader("ROC AUC", 74.dp)
                        MetricHeader("Avg precision", 86.dp)
                        MetricHeader("EER", 68.dp)
                    }
                    HorizontalRule()
                    Row(Modifier.padding(vertical = 5.dp)) {
                        MetricCell(metrics.samples?.toString() ?: "—", 62.dp)
                        MetricCell(Formatters.score(metrics.threshold), 74.dp)
                        MetricCell(Formatters.percent(metrics.accuracy), 74.dp)
                        MetricCell(Formatters.percent(metrics.precision), 74.dp)
                        MetricCell(Formatters.percent(metrics.recall), 68.dp)
                        MetricCell(Formatters.score(metrics.f1), 68.dp)
                        MetricCell(Formatters.percent(metrics.far, 2), 68.dp)
                        MetricCell(Formatters.percent(metrics.frr, 2), 68.dp)
                        MetricCell(Formatters.score(metrics.rocAuc), 74.dp)
                        MetricCell(Formatters.score(metrics.averagePrecision), 86.dp)
                        MetricCell(Formatters.percent(metrics.eer, 2), 68.dp)
                    }
                }
            }
        }
    }
}

@Composable
private fun MetricHeader(text: String, width: Dp) {
    Text(text.uppercase(), style = KickerStyle, modifier = Modifier.width(width).padding(end = 6.dp), maxLines = 1)
}

@Composable
private fun MetricCell(text: String, width: Dp) {
    Text(
        text,
        style = MonoSmallStyle.copy(color = WorkbenchColors.Text),
        modifier = Modifier.width(width).padding(end = 6.dp),
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
    )
}

package com.yourorg.deepfake.ui.verification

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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yourorg.deepfake.data.api.JobSummaryDto
import com.yourorg.deepfake.data.api.MediaFindingDto
import com.yourorg.deepfake.data.api.TrustedIdentityDto
import com.yourorg.deepfake.data.api.VerificationEventRequest
import com.yourorg.deepfake.data.api.VerificationSessionDetailDto
import com.yourorg.deepfake.data.api.VerificationSessionSummaryDto
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.KeyValue
import com.yourorg.deepfake.ui.components.LoadingRow
import com.yourorg.deepfake.ui.components.PrimaryButton
import com.yourorg.deepfake.ui.components.ScreenHeader
import com.yourorg.deepfake.ui.components.SecondaryButton
import com.yourorg.deepfake.ui.components.SectionHeader
import com.yourorg.deepfake.ui.components.StatusChip
import com.yourorg.deepfake.ui.components.TextLink
import com.yourorg.deepfake.ui.components.WorkbenchCard
import com.yourorg.deepfake.ui.components.WorkbenchTextField
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.util.Formatters

private val CHANNELS = listOf(
    "VIDEO_CALL" to "Video call",
    "VOICE_MESSAGE" to "Voice message",
    "PHONE_CALL" to "Phone call",
    "TEXT_MESSAGE" to "Text message",
    "EMAIL" to "Email",
    "OTHER" to "Other",
)

private val METHODS = listOf(
    "TRUSTED_CALLBACK" to "Trusted callback",
    "CHALLENGE_RESPONSE" to "Challenge-response",
    "REGISTERED_IDENTITY" to "Registered identity",
)

@Composable
fun VerificationScreen(
    onOpenJob: (mediaType: String, analysisId: Long) -> Unit,
    onOpenReport: (String) -> Unit,
    modifier: Modifier = Modifier,
    viewModel: VerificationViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ScreenHeader(
            kicker = "Identity and context",
            title = "Communication verification",
            description = "Run a separate verification workflow alongside media findings. Media findings, identity status and request indicators are never merged into one score.",
        )

        if (state.loading) {
            LoadingRow("Loading trusted identities, sessions and completed jobs…")
        }
        if (state.loadError != null) {
            InlineAlert(tone = AlertTone.Error, title = "Verification data unavailable", message = state.loadError) {
                Spacer(Modifier.height(4.dp))
                TextLink("Try again", onClick = viewModel::loadAll)
            }
        }

        state.enrollmentNotice?.let { notice ->
            EnrollmentNoticeCard(notice = notice, onDismiss = viewModel::dismissEnrollmentNotice)
        }
        state.successNotice?.let { InlineAlert(tone = AlertTone.Success, message = it) }

        if (state.sessionLoading) {
            LoadingRow("Loading verification session…")
        }
        if (state.sessionError != null) {
            InlineAlert(tone = AlertTone.Error, title = "Session unavailable", message = state.sessionError) {
                TextLink("Dismiss", onClick = viewModel::dismissSessionError, color = WorkbenchColors.Muted)
            }
        }

        val selected = state.selected
        if (selected != null) {
            SessionDetailCard(
                session = selected,
                eventBusy = state.eventBusy,
                eventError = state.eventError,
                actionNotice = state.actionNotice,
                onRecordEvent = viewModel::recordEvent,
                onDismissEventError = viewModel::dismissEventError,
                onOpenReport = onOpenReport,
                onOpenJob = onOpenJob,
            )
            TextLink("Close this session and start another", onClick = viewModel::closeSession)
        } else if (!state.loading) {
            NewSessionCard(state = state, viewModel = viewModel)
            TrustedIdentitiesCard(state = state, viewModel = viewModel)
            RecentSessionsCard(sessions = state.sessions, onOpen = viewModel::selectSession)
        } else {
            RecentSessionsCard(sessions = state.sessions, onOpen = viewModel::selectSession)
        }
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun EnrollmentNoticeCard(notice: EnrollmentNotice, onDismiss: () -> Unit) {
    InlineAlert(
        tone = AlertTone.Success,
        title = if (notice.enrollmentCode != null) "Enrollment code shown once — store it securely" else "Trusted contact saved",
    ) {
        Text("Identity: ${notice.label} (${notice.kind})", style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Text)
        if (notice.enrollmentCode != null) {
            Spacer(Modifier.height(6.dp))
            Text(notice.enrollmentCode, style = MonoSmallStyle.copy(fontSize = MaterialTheme.typography.titleMedium.fontSize), color = WorkbenchColors.Cyan, fontWeight = FontWeight.SemiBold)
        }
        if (!notice.notice.isNullOrBlank()) {
            Spacer(Modifier.height(4.dp))
            Text(notice.notice, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
        }
        Spacer(Modifier.height(4.dp))
        TextLink("Dismiss", onClick = onDismiss)
    }
}

@Composable
private fun SelectChip(text: String, selected: Boolean, onClick: () -> Unit, enabled: Boolean = true) {
    val border = if (selected) WorkbenchColors.Cyan else WorkbenchColors.BorderStrong
    val background = if (selected) WorkbenchColors.Cyan.copy(alpha = 0.12f) else WorkbenchColors.Ink950.copy(alpha = 0.4f)
    val content = when {
        !enabled -> WorkbenchColors.Faint
        selected -> WorkbenchColors.Cyan
        else -> WorkbenchColors.Text
    }
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(background)
            .border(1.dp, border, RoundedCornerShape(6.dp))
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    ) {
        Text(text, style = MaterialTheme.typography.labelMedium, color = content)
    }
}

@Composable
private fun NewSessionCard(state: VerificationUiState, viewModel: VerificationViewModel) {
    val form = state.form
    val requiredKind = VerificationViewModel.requiredKindForMethod(form.method)
    val matching = state.identities.filter { it.kind == requiredKind && it.isActive }
    val audioJobs = state.jobs.filter { it.mediaType == "AUDIO" }
    val videoJobs = state.jobs.filter { it.mediaType == "VIDEO" }

    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "New workflow",
            title = "Open a verification session",
            description = "Link completed audio or video analyses (optional). Audio and video findings stay separate. The workflow records your independent confirmation; it does not place calls or send messages.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            WorkbenchTextField(
                value = form.claimedIdentity,
                onValueChange = viewModel::updateClaimedIdentity,
                label = "Claimed identity",
                placeholder = "For example: Finance Director (claimed by caller)",
                enabled = !state.creatingSession,
                error = state.formError?.takeIf { form.claimedIdentity.isBlank() && it.contains("claim", ignoreCase = true) },
            )
            Column {
                Text("Channel", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                Spacer(Modifier.height(5.dp))
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CHANNELS.forEach { (value, label) ->
                        SelectChip(label, selected = form.channel == value, onClick = { viewModel.updateChannel(value) }, enabled = !state.creatingSession)
                    }
                }
            }
            Column {
                Text("Verification method", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                Spacer(Modifier.height(5.dp))
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    METHODS.forEach { (value, label) ->
                        SelectChip(label, selected = form.method == value, onClick = { viewModel.updateMethod(value) }, enabled = !state.creatingSession)
                    }
                }
            }
            Column {
                Text(
                    "Trusted identity (${if (requiredKind == "TRUSTED_CONTACT") "trusted contact" else "registered identity"})",
                    style = MaterialTheme.typography.labelMedium,
                    color = WorkbenchColors.Muted,
                )
                Spacer(Modifier.height(5.dp))
                if (matching.isEmpty()) {
                    InlineAlert(
                        tone = AlertTone.Warning,
                        message = "No active ${if (requiredKind == "TRUSTED_CONTACT") "trusted contact" else "registered identity"} is saved. Add one in Trusted identities below before creating this session.",
                    )
                } else {
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        matching.forEach { identity ->
                            SelectChip(
                                "${identity.label} · ${identity.identifier}",
                                selected = form.identityId == identity.id,
                                onClick = { viewModel.updateIdentitySelection(identity.id) },
                                enabled = !state.creatingSession,
                            )
                        }
                    }
                }
            }
            WorkbenchTextField(
                value = form.requestText,
                onValueChange = viewModel::updateRequestText,
                label = "Request text under review (optional)",
                placeholder = "Paste the message or describe the request. The backend extracts explainable request indicators.",
                singleLine = false,
                minLines = 3,
                enabled = !state.creatingSession,
            )
            Column {
                Text("Linked completed analysis jobs (optional, uses the numeric analysis ID)", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                Spacer(Modifier.height(5.dp))
                JobSelector(label = "Audio job", jobs = audioJobs, selectedId = form.audioAnalysisId, enabled = !state.creatingSession, onSelect = viewModel::updateAudioAnalysisId)
                Spacer(Modifier.height(6.dp))
                JobSelector(label = "Video job", jobs = videoJobs, selectedId = form.videoAnalysisId, enabled = !state.creatingSession, onSelect = viewModel::updateVideoAnalysisId)
            }
            if (state.formError != null && !(form.claimedIdentity.isBlank() && state.formError.contains("claim", ignoreCase = true))) {
                InlineAlert(tone = AlertTone.Error, title = "Session was not created", message = state.formError) {
                    TextLink("Dismiss", onClick = viewModel::dismissFormError, color = WorkbenchColors.Muted)
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                PrimaryButton(
                    text = "Create verification session",
                    onClick = viewModel::createSession,
                    loading = state.creatingSession,
                    enabled = !state.creatingSession,
                )
                if (form.claimedIdentity.isNotBlank() || form.requestText.isNotBlank()) {
                    Text("Detection is not identity proof.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Faint)
                }
            }
        }
    }
}

@Composable
private fun JobSelector(label: String, jobs: List<JobSummaryDto>, selectedId: Long?, enabled: Boolean, onSelect: (Long?) -> Unit) {
    Column {
        Text(label, style = KickerStyle)
        Spacer(Modifier.height(3.dp))
        if (jobs.isEmpty()) {
            Text("No completed jobs of this type.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Faint)
        } else {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SelectChip("None", selected = selectedId == null, onClick = { onSelect(null) }, enabled = enabled)
                jobs.forEach { job ->
                    SelectChip(
                        "#${job.id} · ${job.jobId ?: "job"} · ${job.originalFilename ?: "file"}",
                        selected = selectedId == job.id,
                        onClick = { onSelect(job.id) },
                        enabled = enabled,
                    )
                }
            }
        }
    }
}

@Composable
private fun TrustedIdentitiesCard(state: VerificationUiState, viewModel: VerificationViewModel) {
    var showForm by remember { mutableStateOf(false) }
    var kind by remember { mutableStateOf("TRUSTED_CONTACT") }
    var label by remember { mutableStateOf("") }
    var identifier by remember { mutableStateOf("") }
    var pendingDelete by remember { mutableStateOf<TrustedIdentityDto?>(null) }

    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Directory",
            title = "Trusted identities",
            description = "A trusted contact is a previously verified phone number or account used for callbacks and challenges. A registered identity gets a one-time enrollment code at creation.",
            trailing = {
                SecondaryButton(text = if (showForm) "Hide form" else "Add identity", onClick = { showForm = !showForm }, enabled = !state.identityBusy)
            },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.identityError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Trusted identity problem", message = state.identityError) {
                    TextLink("Dismiss", onClick = viewModel::dismissIdentityError, color = WorkbenchColors.Muted)
                }
            }
            if (showForm) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(WorkbenchColors.Ink950.copy(alpha = 0.4f))
                        .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                        .padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        SelectChip("Trusted contact", selected = kind == "TRUSTED_CONTACT", onClick = { kind = "TRUSTED_CONTACT" }, enabled = !state.identityBusy)
                        SelectChip("Registered identity", selected = kind == "REGISTERED_IDENTITY", onClick = { kind = "REGISTERED_IDENTITY" }, enabled = !state.identityBusy)
                    }
                    WorkbenchTextField(value = label, onValueChange = { label = it }, label = "Label", placeholder = "For example: Alice - finance", enabled = !state.identityBusy)
                    WorkbenchTextField(
                        value = identifier,
                        onValueChange = { identifier = it },
                        label = "Identifier (phone number, account, email)",
                        placeholder = "+1 555 0100 or account ID",
                        enabled = !state.identityBusy,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        PrimaryButton(
                            text = "Save identity",
                            onClick = {
                                viewModel.createIdentity(kind, label, identifier) {
                                    label = ""
                                    identifier = ""
                                    showForm = false
                                }
                            },
                            loading = state.identityBusy,
                            enabled = !state.identityBusy,
                        )
                        SecondaryButton(text = "Cancel", onClick = { showForm = false; label = ""; identifier = "" }, enabled = !state.identityBusy)
                    }
                }
            }
            if (state.identities.isEmpty()) {
                EmptyPanel("No trusted identities", "Add a trusted contact or registered identity before you create a verification session.")
            } else {
                state.identities.forEach { identity ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(identity.label, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                            Spacer(Modifier.height(2.dp))
                            Text(
                                "${Formatters.prettyLabel(identity.kind)} · ${identity.identifier}" + if (identity.hasEnrollmentSecret) " · enrollment code set" else "",
                                style = MonoSmallStyle,
                                color = WorkbenchColors.Muted,
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        SecondaryButton(text = "Delete", onClick = { pendingDelete = identity }, danger = true)
                    }
                }
            }
        }
    }

    pendingDelete?.let { identity ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("Delete trusted identity?") },
            text = { Text("Delete \"${identity.label}\"? Pending verification sessions must be resolved first. Future sessions cannot use this identity.") },
            confirmButton = {
                TextButton(onClick = {
                    viewModel.deleteIdentity(identity.id)
                    pendingDelete = null
                }) { Text("Delete", color = WorkbenchColors.Rose) }
            },
            dismissButton = { TextButton(onClick = { pendingDelete = null }) { Text("Cancel") } },
            containerColor = WorkbenchColors.Panel,
            titleContentColor = WorkbenchColors.TextStrong,
            textContentColor = WorkbenchColors.Text,
        )
    }
}

@Composable
private fun RecentSessionsCard(sessions: List<VerificationSessionSummaryDto>, onOpen: (Long) -> Unit) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "History",
            title = "Verification sessions",
            description = "Open a session to view the independent confirmation step, events and assessment.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (sessions.isEmpty()) {
                EmptyPanel("No verification sessions", "Create a session above. Sessions and their audit events appear here.")
            } else {
                sessions.forEach { session ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(6.dp))
                            .clickable { onOpen(session.id) }
                            .padding(vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(session.claimedIdentity, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                            Spacer(Modifier.height(2.dp))
                            Text(
                                "${session.sessionId ?: "#${session.id}"} · ${Formatters.prettyLabel(session.verificationMethod)} · ${Formatters.dateTime(session.createdAt)}",
                                style = MonoSmallStyle,
                                color = WorkbenchColors.Muted,
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        StatusChip(session.status, color = statusColor(session.status))
                    }
                    HorizontalRule()
                }
            }
        }
    }
}

@Composable
private fun SessionDetailCard(
    session: VerificationSessionDetailDto,
    eventBusy: Boolean,
    eventError: String?,
    actionNotice: String?,
    onRecordEvent: (VerificationEventRequest) -> Unit,
    onDismissEventError: () -> Unit,
    onOpenReport: (String) -> Unit,
    onOpenJob: (String, Long) -> Unit,
) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Verification session",
            title = session.claimedIdentity,
            description = "${session.sessionId ?: "#${session.id}"} · opened ${Formatters.dateTime(session.createdAt)} · expires ${Formatters.dateTime(session.expiresAt)}",
            trailing = {
                StatusChip(session.status, color = statusColor(session.status))
                if (!session.reportId.isNullOrBlank()) TextLink("Open report", onClick = { onOpenReport(session.reportId) })
            },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                KeyValue("Channel", Formatters.prettyLabel(session.channel))
                KeyValue("Method", session.verificationMethodLabel ?: Formatters.prettyLabel(session.verificationMethod))
                KeyValue("Trusted identity", session.trustedIdentity?.let { "${it.label} · ${it.identifier}" } ?: "—")
                KeyValue("Identity status", session.identityStatus, valueColor = statusColor(session.identityStatus))
            }

            Column {
                Text("Request text under review", style = KickerStyle)
                Spacer(Modifier.height(4.dp))
                Box(
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(WorkbenchColors.Ink950.copy(alpha = 0.45f))
                        .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                        .padding(10.dp),
                ) {
                    Text(
                        session.requestText.ifBlank { "No request text was supplied." },
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (session.requestText.isBlank()) WorkbenchColors.Faint else WorkbenchColors.Text,
                    )
                }
            }

            // Separate findings: audio line, video line, identity line. Never combined.
            FindingLine(
                label = "Audio finding",
                finding = session.mediaFindings.audio,
                onOpenJob = { jobId -> parseAnalysisId(jobId)?.let { onOpenJob("AUDIO", it) } },
            )
            FindingLine(
                label = "Video finding",
                finding = session.mediaFindings.video,
                onOpenJob = { jobId -> parseAnalysisId(jobId)?.let { onOpenJob("VIDEO", it) } },
            )
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
                    .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                    .padding(10.dp),
            ) {
                Text("Identity verification: ${session.identityStatus}", style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                Spacer(Modifier.height(3.dp))
                Text(identityExplanation(session.identityStatus), style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
            Text(
                session.note ?: "Media findings, identity status and request indicators are separate sections and are never merged into one score.",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Faint,
            )
        }
    }

    SessionAssessmentCard(session)
    VerificationStepsCard(
        session = session,
        eventBusy = eventBusy,
        eventError = eventError,
        actionNotice = actionNotice,
        onRecordEvent = onRecordEvent,
        onDismissEventError = onDismissEventError,
    )
    RecommendedActionsCard(session)
    SessionEventsCard(session)
    SessionLimitationsCard(session.limitations)
}

private fun parseAnalysisId(jobId: String?): Long? {
    if (jobId.isNullOrBlank()) return null
    return Regex("(\\d+)$").find(jobId.trim())?.groupValues?.getOrNull(1)?.toLongOrNull()?.takeIf { it > 0 }
}

@Composable
private fun FindingLine(label: String, finding: MediaFindingDto, onOpenJob: (String) -> Unit) {
    val available = finding.classification.isNotBlank() && finding.classification != "NOT_AVAILABLE"
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
            .padding(10.dp),
    ) {
        if (available) {
            Text(
                "$label: ${finding.classification}" + (finding.score?.let { " · score ${Formatters.score(it)}" } ?: ""),
                style = MaterialTheme.typography.titleSmall,
                color = classColor(finding.classification),
            )
            Spacer(Modifier.height(3.dp))
            Text(
                "job ${finding.jobId ?: "—"} · model ${finding.architecture ?: "—"} ${finding.modelVersion ?: ""} · ${finding.modelStatus ?: "status unknown"}".trim(),
                style = MonoSmallStyle,
                color = WorkbenchColors.Faint,
            )
            if (finding.jobId != null && parseAnalysisId(finding.jobId) != null) {
                Spacer(Modifier.height(3.dp))
                TextLink("Open ${label.substringBefore(" ").lowercase()} analysis", onClick = { onOpenJob(finding.jobId) })
            }
        } else {
            Text("$label: NOT AVAILABLE", style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.Faint)
            Spacer(Modifier.height(3.dp))
            Text(
                if (finding.jobId != null) "Linked job ${finding.jobId} is ${finding.status?.lowercase() ?: "unavailable"}." else "No completed ${label.substringBefore(" ").lowercase()} analysis is linked to this session.",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Muted,
            )
        }
    }
}

@Composable
private fun SessionAssessmentCard(session: VerificationSessionDetailDto) {
    val indicators = session.requestIndicators
    val urgentPayment = "URGENT_PAYMENT" in indicators
    val unusualRequest = "UNUSUAL_REQUEST" in indicators
    val sensitiveInfo = "SENSITIVE_INFORMATION_REQUEST" in indicators
    val unusualInstructions = indicators.any { it in setOf("URGENCY_PRESSURE", "SECRECY_REQUEST", "AUTHORITY_CLAIM", "NEW_PAYMENT_DETAILS") }

    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Plain-prose review",
            title = "Request indicators and assessment",
            description = "The checkboxes reflect rule matches computed by the backend from the request text. They are read-only here, explainable rules (not a fraud probability).",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            IndicatorCheckbox("Urgent payment", urgentPayment)
            IndicatorCheckbox("Unusual request", unusualRequest)
            IndicatorCheckbox("Sensitive info", sensitiveInfo)
            IndicatorCheckbox("Unusual instructions", unusualInstructions)
            if (session.indicatorDetails.isNotEmpty()) {
                Spacer(Modifier.height(4.dp))
                session.indicatorDetails.forEach { indicator ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(6.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                            .padding(9.dp),
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(indicator.title.ifBlank { indicator.code }, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong, modifier = Modifier.weight(1f))
                            StatusChip(indicator.severity, color = when (indicator.severity) {
                                "high" -> WorkbenchColors.Rose
                                "medium" -> WorkbenchColors.Amber
                                else -> WorkbenchColors.Muted
                            })
                        }
                        Spacer(Modifier.height(3.dp))
                        Text(indicator.explanation, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                        if (indicator.matchedTerms.isNotEmpty()) {
                            Spacer(Modifier.height(3.dp))
                            Text("Matched: ${indicator.matchedTerms.joinToString(", ")}", style = MonoSmallStyle, color = WorkbenchColors.Faint)
                        }
                    }
                }
            }
            Spacer(Modifier.height(6.dp))
            Text("ASSESSMENT", style = KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(2.dp))
            assessmentParagraphs(session).forEach { paragraph ->
                Text(paragraph, style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Text)
                Spacer(Modifier.height(4.dp))
            }
        }
    }
}

@Composable
private fun IndicatorCheckbox(label: String, checked: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().height(34.dp)) {
        Checkbox(
            checked = checked,
            onCheckedChange = null,
            enabled = false,
            colors = CheckboxDefaults.colors(
                checkedColor = WorkbenchColors.Cyan.copy(alpha = 0.65f),
                uncheckedColor = WorkbenchColors.BorderStrong,
                checkmarkColor = WorkbenchColors.Ink950,
                disabledCheckedColor = WorkbenchColors.Cyan.copy(alpha = 0.65f),
                disabledUncheckedColor = WorkbenchColors.BorderStrong,
            ),
        )
        Spacer(Modifier.width(4.dp))
        Text(label, style = MaterialTheme.typography.bodyMedium, color = if (checked) WorkbenchColors.Text else WorkbenchColors.Muted)
    }
}

private fun assessmentParagraphs(session: VerificationSessionDetailDto): List<String> {
    val audio = session.mediaFindings.audio
    val video = session.mediaFindings.video
    val paragraphs = mutableListOf<String>()
    paragraphs += when (session.identityStatus) {
        "VERIFIED" -> "Identity is VERIFIED for this session through the selected independent method. ${session.verificationResult.note ?: ""}".trim()
        "PENDING" -> "Identity is still PENDING. The independent confirmation step has not been completed, so the request should not be treated as verified."
        "FAILED" -> "Identity verification FAILED for this session. ${session.verificationResult.note ?: "The independent step did not confirm the request."}".trim()
        "EXPIRED" -> "The verification window EXPIRED before confirmation. Treat identity as unverified."
        else -> "Identity status is ${session.identityStatus}."
    }
    paragraphs += if (audio.classification != "NOT_AVAILABLE") {
        "The linked audio analysis is ${audio.classification}${audio.score?.let { " (score ${Formatters.score(it)})" } ?: ""}. This is an audio-only model output."
    } else {
        "No completed audio analysis is linked. This is not a clean audio finding."
    }
    paragraphs += if (video.classification != "NOT_AVAILABLE") {
        "The linked video analysis is ${video.classification}${video.score?.let { " (score ${Formatters.score(it)})" } ?: ""}. This is a video-only model output and is not combined with audio."
    } else {
        "No completed video analysis is linked. This is not a clean video finding."
    }
    paragraphs += if (session.requestIndicators.isEmpty()) {
        "The request text triggered no rule-based indicators. That does not prove the request is safe."
    } else {
        "The request text triggered rule-based indicators: ${session.requestIndicators.joinToString(", ") { Formatters.prettyLabel(it) }}. These are explainable patterns, not a probability of fraud."
    }
    paragraphs += "Media findings, identity status and request indicators are separate. Detection is not identity proof, and a verified identity does not make suspicious media genuine."
    return paragraphs
}

@Composable
private fun VerificationStepsCard(
    session: VerificationSessionDetailDto,
    eventBusy: Boolean,
    eventError: String?,
    actionNotice: String?,
    onRecordEvent: (VerificationEventRequest) -> Unit,
    onDismissEventError: () -> Unit,
) {
    val pending = session.status == "PENDING"
    var openStep by remember(session.id, session.status) { mutableStateOf(if (pending) session.verificationMethod else null) }
    val steps = listOf(
        Triple("TRUSTED_CALLBACK", "Trusted callback", "Call the previously registered number yourself and ask for the callback reference."),
        Triple("CHALLENGE_RESPONSE", "Challenge-response", "Send the one-time challenge through an independently trusted channel and confirm the returned code."),
        Triple("REGISTERED_IDENTITY", "Registered identity", "Confirm the request through the registered account using the one-time enrollment code."),
    )
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Independent confirmation",
            title = "Verification steps",
            description = "This session uses ${session.verificationMethodLabel ?: Formatters.prettyLabel(session.verificationMethod)}. The system records your outcome; it does not place calls or send messages.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (actionNotice != null) InlineAlert(tone = AlertTone.Success, message = actionNotice)
            if (eventError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Confirmation could not be recorded", message = eventError) {
                    TextLink("Dismiss", onClick = onDismissEventError, color = WorkbenchColors.Muted)
                }
            }
            if (!pending) {
                val verified = session.status == "VERIFIED"
                InlineAlert(
                    tone = if (verified) AlertTone.Success else AlertTone.Error,
                    title = if (verified) "Identity verified for this session" else "Verification ${session.status.lowercase()}",
                    message = session.verificationResult.note ?: identityExplanation(session.status),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                    KeyValue("Verified at", Formatters.dateTime(session.verificationResult.verifiedAt))
                    KeyValue("Failed attempts", "${session.verificationResult.failedAttempts} of ${session.verificationResult.maxAttempts}")
                }
            }
            steps.forEach { (code, title, detail) ->
                val current = session.verificationMethod == code
                val stepStatus = when {
                    !current -> "Not used in this session"
                    session.status == "VERIFIED" -> "Confirmed for this session"
                    pending -> "Current step — pending"
                    else -> "Not confirmed (${session.status.lowercase()})"
                }
                Column(
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
                        .border(1.dp, if (current) WorkbenchColors.Cyan.copy(alpha = 0.35f) else WorkbenchColors.Border, RoundedCornerShape(8.dp))
                        .padding(11.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(
                            checked = current && session.status == "VERIFIED",
                            onCheckedChange = null,
                            enabled = false,
                            colors = CheckboxDefaults.colors(
                                disabledCheckedColor = WorkbenchColors.Green,
                                checkmarkColor = WorkbenchColors.Ink950,
                                disabledUncheckedColor = WorkbenchColors.BorderStrong,
                            ),
                        )
                        Spacer(Modifier.width(4.dp))
                        Column(Modifier.weight(1f)) {
                            Text(title, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                            Text(stepStatus, style = MaterialTheme.typography.bodySmall, color = if (current) WorkbenchColors.Cyan else WorkbenchColors.Faint)
                        }
                        Spacer(Modifier.width(8.dp))
                        SecondaryButton(
                            text = "Record outcome",
                            onClick = { openStep = if (openStep == code) null else code },
                            enabled = current && pending && !eventBusy,
                        )
                    }
                    Text(detail, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                    if (openStep == code && current && pending) {
                        StepForm(
                            session = session,
                            eventBusy = eventBusy,
                            onRecordEvent = onRecordEvent,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun StepForm(
    session: VerificationSessionDetailDto,
    eventBusy: Boolean,
    onRecordEvent: (VerificationEventRequest) -> Unit,
) {
    var challengeCode by remember(session.id) { mutableStateOf("") }
    var callbackReference by remember(session.id) { mutableStateOf("") }
    var callbackOutcome by remember(session.id) { mutableStateOf("confirmed") }
    var attested by remember(session.id) { mutableStateOf(false) }
    var enrollmentCode by remember(session.id) { mutableStateOf("") }

    LaunchedEffect(session.status, session.verificationResult.failedAttempts) {
        if (session.status != "PENDING") {
            challengeCode = ""
            callbackReference = ""
            attested = false
            enrollmentCode = ""
        }
    }

    Column(Modifier.fillMaxWidth().padding(top = 4.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        when (session.verificationMethod) {
            "TRUSTED_CALLBACK" -> {
                val callback = session.callback
                if (callback != null) {
                    InlineAlert(tone = AlertTone.Info, message = callback.instruction ?: "Call the previously registered number yourself and ask for the callback reference.") {
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "Callback reference to ask for: ${callback.reference ?: "—"}",
                            style = MonoSmallStyle.copy(fontSize = MaterialTheme.typography.bodyMedium.fontSize),
                            color = WorkbenchColors.Cyan,
                        )
                        Text(
                            "Registered number: ${callback.registeredIdentifierMasked ?: "—"} (${callback.contactLabel ?: "trusted contact"})",
                            style = MonoSmallStyle,
                            color = WorkbenchColors.Muted,
                        )
                    }
                }
                WorkbenchTextField(
                    value = callbackReference,
                    onValueChange = { callbackReference = it },
                    label = "Callback reference received",
                    placeholder = "CB-...",
                    enabled = !eventBusy,
                )
                Column {
                    Text("Callback outcome", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                    Spacer(Modifier.height(4.dp))
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("confirmed" to "Confirmed", "no_answer" to "No answer", "identity_mismatch" to "Identity mismatch", "declined" to "Declined").forEach { (value, label) ->
                            SelectChip(label, selected = callbackOutcome == value, onClick = { callbackOutcome = value }, enabled = !eventBusy)
                        }
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth().clickable(enabled = !eventBusy) { attested = !attested },
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(
                        checked = attested,
                        onCheckedChange = null,
                        enabled = !eventBusy,
                        colors = CheckboxDefaults.colors(checkedColor = WorkbenchColors.Cyan, checkmarkColor = WorkbenchColors.Ink950, uncheckedColor = WorkbenchColors.Muted),
                    )
                    Spacer(Modifier.width(4.dp))
                    Text(
                        "I called the previously registered number myself. I did not call a number supplied in the suspicious message.",
                        style = MaterialTheme.typography.bodySmall,
                        color = WorkbenchColors.Text,
                    )
                }
                PrimaryButton(
                    text = "Record callback outcome",
                    onClick = {
                        onRecordEvent(
                            VerificationEventRequest(
                                eventType = "CONFIRM_CALLBACK",
                                reference = callbackReference.trim(),
                                outcome = callbackOutcome,
                                attested = true,
                            )
                        )
                    },
                    loading = eventBusy,
                    enabled = !eventBusy && callbackReference.isNotBlank() && attested,
                )
            }
            "CHALLENGE_RESPONSE" -> {
                val challenge = session.challenge
                if (challenge != null) {
                    InlineAlert(tone = AlertTone.Info, message = challenge.instruction ?: "Send the one-time challenge through an independently trusted channel.") {
                        Spacer(Modifier.height(4.dp))
                        Text("One-time challenge to deliver", style = KickerStyle)
                        Text(
                            challenge.code ?: "—",
                            style = MonoSmallStyle.copy(fontSize = MaterialTheme.typography.headlineMedium.fontSize),
                            color = WorkbenchColors.Cyan,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text("Expires ${Formatters.dateTime(challenge.expiresAt)}", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                    }
                }
                WorkbenchTextField(
                    value = challengeCode,
                    onValueChange = { challengeCode = it },
                    label = "Code returned by the recipient",
                    placeholder = "CHAL-XXXXXX",
                    enabled = !eventBusy,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text),
                )
                PrimaryButton(
                    text = "Confirm challenge",
                    onClick = { onRecordEvent(VerificationEventRequest(eventType = "CONFIRM_CHALLENGE", code = challengeCode.trim())) },
                    loading = eventBusy,
                    enabled = !eventBusy && challengeCode.isNotBlank(),
                )
            }
            "REGISTERED_IDENTITY" -> {
                session.registeredIdentityStep?.let { step ->
                    InlineAlert(tone = AlertTone.Info, message = step.instruction ?: "Confirm the request through the registered account and enter the enrollment code.") {
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "Registered identity: ${step.registeredIdentity ?: "—"} · ${step.registeredIdentifierMasked ?: "—"}",
                            style = MonoSmallStyle,
                            color = WorkbenchColors.Cyan,
                        )
                    }
                }
                WorkbenchTextField(
                    value = enrollmentCode,
                    onValueChange = { enrollmentCode = it },
                    label = "Enrollment code",
                    placeholder = "ENR-XXXX-XXXX-XXXX",
                    enabled = !eventBusy,
                )
                PrimaryButton(
                    text = "Confirm registered identity",
                    onClick = { onRecordEvent(VerificationEventRequest(eventType = "CONFIRM_REGISTERED_IDENTITY", enrollmentCode = enrollmentCode.trim())) },
                    loading = eventBusy,
                    enabled = !eventBusy && enrollmentCode.isNotBlank(),
                )
            }
        }
        Text(
            "Failed attempts: ${session.verificationResult.failedAttempts} of ${session.verificationResult.maxAttempts}. Wrong codes or references consume attempts.",
            style = MonoSmallStyle,
            color = WorkbenchColors.Faint,
        )
    }
}

private fun actionInfo(code: String): Pair<String, String> = when (code) {
    "DO_NOT_TRANSFER_FUNDS" -> "Do not transfer funds" to "Do not send money or change payment details based on this request."
    "DO_NOT_SHARE_SENSITIVE_INFORMATION" -> "Do not share sensitive information" to "Do not send passwords, one-time codes, identity documents or financial details in response."
    "VERIFY_USING_TRUSTED_CHANNEL" -> "Verify using a trusted channel" to "Contact the person or organization through a number, account or app you already trust. Never use contact details supplied in the suspicious message."
    "DO_NOT_ACT_ON_REQUEST_YET" -> "Do not act yet" to "Pause the request until identity and the context are independently confirmed."
    "DO_NOT_ACT_ON_REQUEST" -> "Do not act on this request" to "The verification attempt failed or expired. Do not carry out the request."
    "DO_NOT_ACCEPT_MEDIA_AS_PROOF" -> "Do not treat the media as proof" to "At least one linked media pipeline raised a suspicious finding. Do not use the recording as proof of identity or authorization."
    "ESCALATE_SECURITY_REVIEW" -> "Escalate for security review" to "Report the incident to your security or fraud team and preserve the original message and any transfer details."
    "TREAT_MEDIA_AS_INCONCLUSIVE" -> "Treat linked media as inconclusive" to "An inconclusive finding is not evidence that the media is genuine. Rely on the independent verification result."
    "FOLLOW_ORGANIZATION_APPROVAL_PROCESS" -> "Follow the normal approval process" to "Identity was verified for this session. Continue with your organization's usual payment, change-control or information-release approvals."
    "PROCEED_WITH_NORMAL_CAUTION" -> "Proceed with normal caution" to "No blocking condition was found in this session. Verification reduces risk; it does not remove it."
    else -> Formatters.prettyLabel(code) to "Follow your organization's security policy."
}

@Composable
private fun RecommendedActionsCard(session: VerificationSessionDetailDto) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Recommended handling",
            title = "Recommended actions",
            description = "Generated from the separate findings above and ordered by priority.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (session.recommendedAction.isEmpty()) {
                Text("No actions were generated.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            } else {
                session.recommendedAction.forEachIndexed { index, code ->
                    val (title, detail) = actionInfo(code)
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                            .padding(10.dp),
                    ) {
                        Box(
                            Modifier
                                .width(24.dp)
                                .height(24.dp)
                                .clip(RoundedCornerShape(6.dp))
                                .border(1.dp, WorkbenchColors.BorderStrong, RoundedCornerShape(6.dp)),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text("${index + 1}", style = MonoSmallStyle, color = WorkbenchColors.Text)
                        }
                        Spacer(Modifier.width(9.dp))
                        Column(Modifier.weight(1f)) {
                            Text(title, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                            Spacer(Modifier.height(2.dp))
                            Text(detail, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                            Spacer(Modifier.height(2.dp))
                            Text(code, style = MonoSmallStyle, color = WorkbenchColors.Faint)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SessionEventsCard(session: VerificationSessionDetailDto) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Audit trail",
            title = "Session events",
            description = "Append-only record of workflow actions for this session.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (session.events.isEmpty()) {
                Text("No events recorded.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            } else {
                session.events.reversed().forEach { event ->
                    Column(Modifier.fillMaxWidth()) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(event.eventType, style = MonoSmallStyle, color = WorkbenchColors.Cyan)
                            if (!event.outcome.isNullOrBlank()) StatusChip(event.outcome, color = statusColor(event.outcome))
                        }
                        Spacer(Modifier.height(2.dp))
                        Text(event.detail ?: "", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                        Text(Formatters.dateTime(event.createdAt), style = MonoSmallStyle, color = WorkbenchColors.Faint)
                    }
                    HorizontalRule()
                }
            }
        }
    }
}

@Composable
private fun SessionLimitationsCard(limitations: List<String>) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(kicker = "Interpretation boundaries", title = "Limitations")
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            (limitations + listOf("Detection is not identity proof.")).distinct().forEach { item ->
                Text("•  $item", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
        }
    }
}

private fun identityExplanation(status: String): String = when (status) {
    "PENDING" -> "Not yet verified. Complete the independent confirmation step."
    "VERIFIED" -> "The recipient confirmed identity through the selected independent method for this session."
    "FAILED" -> "Identity was not confirmed. The attempts failed or the callback did not confirm the request."
    "EXPIRED" -> "The verification window expired before a confirmation was received."
    "COMPLETED" -> "The session is complete."
    else -> "Status is not recognized."
}

private fun statusColor(status: String): Color = when (status.uppercase()) {
    "VERIFIED", "COMPLETED" -> WorkbenchColors.Green
    "PENDING", "RUNNING" -> WorkbenchColors.Amber
    "FAILED", "EXPIRED", "ERROR" -> WorkbenchColors.Rose
    else -> WorkbenchColors.Muted
}

private fun classColor(classification: String): Color = when (classification.uppercase()) {
    "SUSPICIOUS" -> WorkbenchColors.Rose
    "GENUINE" -> WorkbenchColors.Green
    "INCONCLUSIVE" -> WorkbenchColors.Amber
    else -> WorkbenchColors.Text
}

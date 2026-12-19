package com.yourorg.deepfake.ui.reports

import android.content.ClipData
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yourorg.deepfake.data.api.ReportSnapshotDto
import com.yourorg.deepfake.data.api.ReportSummaryDto
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.KeyValue
import com.yourorg.deepfake.ui.components.LoadingRow
import com.yourorg.deepfake.ui.components.PrimaryButton
import com.yourorg.deepfake.ui.components.ScreenHeader
import com.yourorg.deepfake.ui.components.SectionHeader
import com.yourorg.deepfake.ui.components.StatusChip
import com.yourorg.deepfake.ui.components.TextLink
import com.yourorg.deepfake.ui.components.WorkbenchCard
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.MonoStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.util.Formatters

/**
 * Reports screen. Document-style viewer with separate Audio, Video, Identity
 * and Limitations sections. The PDF is fetched through authenticated
 * GET /reports/{id}/pdf and shared via FileProvider. No raw storage URL is shown.
 */
@Composable
fun ReportsScreen(
    modifier: Modifier = Modifier,
    viewModel: ReportsViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val context = LocalContext.current

    LaunchedEffect(state.shareUri) {
        val uri = state.shareUri ?: return@LaunchedEffect
        try {
            val send = Intent(Intent.ACTION_SEND).apply {
                type = "application/pdf"
                putExtra(Intent.EXTRA_STREAM, uri)
                clipData = ClipData.newUri(context.contentResolver, "Forensic report PDF", uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(Intent.createChooser(send, "Share PDF"))
            viewModel.onShareLaunched()
        } catch (e: Exception) {
            viewModel.onShareFailed(e.message ?: "No app is available to share the PDF.")
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (state.selected != null || state.reportLoading || state.reportError != null) {
            ReportViewer(state = state, viewModel = viewModel)
        } else {
            ReportsList(state = state, viewModel = viewModel)
        }
        Spacer(Modifier.height(10.dp))
    }
}

@Composable
private fun ReportsList(state: ReportsUiState, viewModel: ReportsViewModel) {
    ScreenHeader(
        kicker = "Evidence documents",
        title = "Reports",
        description = "Open a report to read separate Audio, Video, Identity and Limitations sections, or share the backend-rendered PDF.",
        actions = {
            PrimaryButton(text = "Refresh", onClick = viewModel::loadReports, enabled = !state.loading)
        },
    )
    if (state.listError != null) {
        InlineAlert(tone = AlertTone.Error, title = "Reports unavailable", message = state.listError) {
            TextLink("Try again", onClick = viewModel::loadReports)
        }
    }
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Library",
            title = "Generated reports",
            description = "Analysis reports and verification reports are listed separately by kind.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (state.loading && state.reports.isEmpty()) {
                LoadingRow("Loading reports…")
            } else if (state.reports.isEmpty()) {
                EmptyPanel("No reports yet", "Reports are created by the backend when an analysis completes or a verification session closes.")
            } else {
                state.reports.forEach { report ->
                    ReportRow(report = report, onOpen = { viewModel.openReport(report.reportId) })
                    HorizontalRule()
                }
            }
        }
    }
}

@Composable
private fun ReportRow(report: ReportSummaryDto, onOpen: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(6.dp))
            .clickable(onClick = onOpen)
            .padding(vertical = 9.dp, horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(report.title.ifBlank { report.reportId }, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
            Spacer(Modifier.height(2.dp))
            Text(
                "${report.reportId} · ${Formatters.dateTime(report.createdAt)}" + (report.analysisJobId?.let { " · job $it" } ?: "") + (report.verificationSessionId?.let { " · session $it" } ?: ""),
                style = MonoSmallStyle,
                color = WorkbenchColors.Muted,
            )
        }
        Spacer(Modifier.width(8.dp))
        StatusChip(report.kind, color = if (report.kind == "VERIFICATION") WorkbenchColors.Violet else WorkbenchColors.Cyan)
        Spacer(Modifier.width(6.dp))
        Text("Open", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Cyan)
    }
}

@Composable
private fun ReportViewer(state: ReportsUiState, viewModel: ReportsViewModel) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        TextLink("Back to reports", onClick = viewModel::closeReport)
        Spacer(Modifier.weight(1f))
        PrimaryButton(
            text = "Share PDF",
            onClick = viewModel::sharePdf,
            loading = state.shareBusy,
            enabled = !state.shareBusy && state.selected != null,
        )
    }
    if (state.shareError != null) {
        InlineAlert(tone = AlertTone.Error, title = "PDF share failed", message = state.shareError)
    }
    if (state.reportLoading) {
        LoadingRow("Loading report…")
    }
    if (state.reportError != null) {
        InlineAlert(tone = AlertTone.Error, title = "Report unavailable", message = state.reportError) {
            Spacer(Modifier.height(4.dp))
            TextLink("Try again", onClick = viewModel::retryOpenReport)
        }
    }
    val report = state.selected ?: return

    ScreenHeader(
        kicker = "Report ${report.reportId ?: ""}",
        title = report.title ?: "Forensic report",
        description = "${Formatters.prettyLabel(report.kind)} report · generated ${Formatters.dateTime(report.generatedAt ?: report.createdAt)}",
    )
    val disclaimer = report.disclaimer ?: "This report records model outputs, evidence and verification events. Detection is not identity proof. Audio and video findings are separate and never merged."
    InlineAlert(tone = AlertTone.Warning, title = "Detection is not identity proof", message = disclaimer)

    val audio = report.audioFindings
    val video = report.videoFindings
    MediaFindingsSection(
        sectionNumber = "01",
        title = "Audio findings",
        findings = audio,
        isAudio = true,
        emptyMessage = "This report has no audio findings. That is not a clean audio result, and no audio score is shown.",
    )
    MediaFindingsSection(
        sectionNumber = "02",
        title = "Video findings",
        findings = video,
        isAudio = false,
        emptyMessage = "This report has no video findings. That is not a clean video result, and no video score is shown.",
    )
    IdentitySection(report = report)
    LimitationsSection(limitations = report.limitations, disclaimer = disclaimer)
}

@Composable
private fun MediaFindingsSection(
    sectionNumber: String,
    title: String,
    findings: Map<String, Any?>?,
    isAudio: Boolean,
    emptyMessage: String,
) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Section $sectionNumber",
            title = title,
            description = if (isAudio) "Audio-only model output. Never combined with video." else "Video-only model output. Never combined with audio.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (findings == null) {
                Text(emptyMessage, style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Muted)
                return@Column
            }
            val classification = findings.text("classification") ?: "UNKNOWN"
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Classification: $classification", style = MaterialTheme.typography.titleMedium, color = classificationColor(classification))
                if (classification == "NOT_AVAILABLE" || classification == "INCONCLUSIVE") StatusChip(classification, color = WorkbenchColors.Amber)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                KeyValue("Score", findings.text("score") ?: "—", mono = true)
                KeyValue(
                    "Threshold range",
                    "${findings.text("threshold_low") ?: "—"} – ${findings.text("threshold_high") ?: "—"}",
                    mono = true,
                )
                KeyValue("Aggregation", findings.text("aggregation") ?: "—")
            }
            findings.text("score_interpretation")?.let { interpretation ->
                Text(interpretation, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
            val jobId = findings.text("job_id")
            if (jobId != null) Text("Job: $jobId", style = MonoSmallStyle, color = WorkbenchColors.Faint)
            if (isAudio) {
                Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                    KeyValue("Duration", findings.text("duration_seconds")?.let { Formatters.seconds(it.toDoubleOrNull()) } ?: "—", mono = true)
                    KeyValue("Window", findings.text("window_seconds")?.let { Formatters.seconds(it.toDoubleOrNull()) } ?: "—", mono = true)
                    KeyValue("Hop", findings.text("hop_seconds")?.let { Formatters.seconds(it.toDoubleOrNull()) } ?: "—", mono = true)
                }
            } else {
                val videoInfo = findings.map("video")
                if (videoInfo != null) {
                    Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                        KeyValue("Duration", videoInfo.text("duration_seconds")?.let { Formatters.seconds(it.toDoubleOrNull()) } ?: "—", mono = true)
                        KeyValue("Frames sampled", videoInfo.text("sampled_frames") ?: videoInfo.text("frames_sampled") ?: "—", mono = true)
                        KeyValue("Frames with face", videoInfo.text("face_frames") ?: videoInfo.text("frames_with_face") ?: "—", mono = true)
                    }
                }
            }
            findings.text("reason")?.let { reason ->
                Text("Reason: $reason", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }

            val model = findings.map("model_information")
            if (model != null) {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(6.dp))
                        .background(WorkbenchColors.Ink950.copy(alpha = 0.4f))
                        .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                        .padding(10.dp),
                ) {
                    Text("MODEL INFORMATION", style = KickerStyle, color = WorkbenchColors.Cyan)
                    Spacer(Modifier.height(4.dp))
                    Text(
                        "architecture ${model.text("architecture") ?: "—"} · version ${model.text("model_version") ?: "—"}",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Text,
                    )
                    Text(
                        "status ${model.text("model_status") ?: "—"} · dataset ${model.text("dataset") ?: "—"} (${model.text("dataset_kind") ?: "—"})",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Muted,
                    )
                    Text(
                        "calibrated probability: ${model.text("score_is_calibrated_probability") ?: "—"} · processing ${model.text("processing_ms") ?: "—"} ms",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Faint,
                    )
                }
            }

            val flags = findings.stringList("flags")
            if (flags.isNotEmpty()) {
                BulletBlock("Flags", flags)
            }
            val timestamps = findings.numberList("suspicious_timestamps")
            if (timestamps.isNotEmpty()) {
                BulletBlock("Suspicious timestamps", timestamps.map { Formatters.clockSeconds(it) })
            }
            val evidence = findings.mapList("evidence")
            if (evidence.isNotEmpty()) {
                Spacer(Modifier.height(2.dp))
                Text("EVIDENCE REFERENCES", style = KickerStyle, color = WorkbenchColors.Cyan)
                evidence.forEach { item ->
                    val label = item.text("label") ?: item.text("type") ?: "Evidence"
                    val start = item.text("start_seconds")?.toDoubleOrNull()
                    val end = item.text("end_seconds")?.toDoubleOrNull()
                    val range = if (start != null) "${Formatters.clockSeconds(start)} – ${Formatters.clockSeconds(end)}" else ""
                    val score = item.text("score")?.toDoubleOrNull()?.let { "score ${Formatters.score(it)}" } ?: ""
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(6.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.3f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                            .padding(8.dp),
                    ) {
                        Text("$label ${if (range.isNotBlank()) "· $range" else ""}", style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                        Text(
                            listOfNotNull(item.text("type"), score.ifBlank { null }, if (item.text("has_artifact") == "true") "artifact available" else "no artifact").joinToString(" · "),
                            style = MonoSmallStyle,
                            color = WorkbenchColors.Muted,
                        )
                        item.text("description")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted) }
                    }
                }
            }
            val findingsLimitations = findings.stringList("limitations")
            if (findingsLimitations.isNotEmpty()) {
                BulletBlock("Pipeline limitations", findingsLimitations)
            }
        }
    }
}

@Composable
private fun IdentitySection(report: ReportSnapshotDto) {
    val verification = report.verification
    val linked = report.linkedVerificationSessions
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Section 03",
            title = "Identity and context",
            description = "Verification session facts and rule-based request indicators. This section is separate from media findings.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (verification == null) {
                Text("This report has no embedded identity verification section.", style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Muted)
            } else {
                val identityStatus = verification.text("identity_status") ?: verification.text("status") ?: "UNKNOWN"
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Identity status: $identityStatus", style = MaterialTheme.typography.titleMedium, color = verificationColor(identityStatus))
                    StatusChip(verification.text("status") ?: "UNKNOWN", color = verificationColor(identityStatus))
                }
                KeyValue("Claimed identity", verification.text("claimed_identity") ?: "—")
                Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                    KeyValue("Session", verification.text("session_id") ?: "—", mono = true)
                    KeyValue("Method", verification.text("verification_method_label") ?: Formatters.prettyLabel(verification.text("verification_method")))
                    KeyValue("Channel", Formatters.prettyLabel(verification.text("channel")))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                    KeyValue("Verified at", Formatters.dateTime(verification.text("verified_at")), mono = false)
                    KeyValue("Expires", Formatters.dateTime(verification.text("expires_at")), mono = false)
                }
                verification.map("trusted_identity")?.let { identity ->
                    Text(
                        "Trusted identity: ${identity.text("label") ?: "—"} · ${identity.text("identifier") ?: "—"} (${Formatters.prettyLabel(identity.text("kind"))})",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Muted,
                    )
                }
                verification.text("verification_note")?.let { note ->
                    Text("Verification note: $note", style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Text)
                }
                verification.text("request_text")?.takeIf { it.isNotBlank() }?.let { text ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(6.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.4f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                            .padding(10.dp),
                    ) {
                        Text("REQUEST TEXT UNDER REVIEW", style = KickerStyle)
                        Spacer(Modifier.height(3.dp))
                        Text(text, style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Text)
                    }
                }
                val indicators = verification.stringList("request_indicators")
                BulletBlock(
                    "Request indicators (rule-based)",
                    if (indicators.isEmpty()) listOf("No rule-based indicator matched.") else indicators.map { Formatters.prettyLabel(it) + " ($it)" },
                )
                val indicatorDetails = verification.mapList("indicator_details")
                indicatorDetails.forEach { detail ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(6.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.3f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                            .padding(9.dp),
                    ) {
                        Text("${detail.text("title") ?: detail.text("code")} · ${detail.text("severity") ?: ""}", style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                        Text(detail.text("explanation") ?: "", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                    }
                }
                val actions = verification.stringList("recommended_action")
                if (actions.isNotEmpty()) {
                    Spacer(Modifier.height(2.dp))
                    Text("RECOMMENDED ACTIONS", style = KickerStyle, color = WorkbenchColors.Cyan)
                    actions.forEachIndexed { index, code ->
                        Text("${index + 1}. ${actionLabel(code)} ($code)", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Text)
                    }
                }
            }
            if (linked.isNotEmpty()) {
                Spacer(Modifier.height(2.dp))
                Text("LINKED VERIFICATION SESSIONS", style = KickerStyle, color = WorkbenchColors.Cyan)
                linked.forEach { session ->
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(6.dp))
                            .background(WorkbenchColors.Ink950.copy(alpha = 0.3f))
                            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                            .padding(9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(session.text("claimed_identity") ?: "Verification session", style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.TextStrong)
                            Text(
                                "${session.text("session_id") ?: "—"} · ${Formatters.prettyLabel(session.text("verification_method"))}",
                                style = MonoSmallStyle,
                                color = WorkbenchColors.Muted,
                            )
                        }
                        StatusChip(session.text("status") ?: "UNKNOWN", color = verificationColor(session.text("status") ?: ""))
                    }
                }
            }
        }
    }
}

@Composable
private fun LimitationsSection(limitations: List<String>, disclaimer: String) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Section 04",
            title = "Limitations",
            description = "Read these limits before using the report for any decision.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            (limitations + listOf(disclaimer, "Detection is not identity proof.")).filter { it.isNotBlank() }.distinct().forEach { item ->
                Text("•  $item", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
        }
    }
}

@Composable
private fun BulletBlock(title: String, items: List<String>) {
    Column(Modifier.fillMaxWidth()) {
        Text(title.uppercase(), style = KickerStyle, color = WorkbenchColors.Cyan)
        Spacer(Modifier.height(3.dp))
        items.forEach { item ->
            Text("•  $item", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
        }
    }
}

private fun actionLabel(code: String): String = when (code) {
    "DO_NOT_TRANSFER_FUNDS" -> "Do not transfer funds"
    "DO_NOT_SHARE_SENSITIVE_INFORMATION" -> "Do not share sensitive information"
    "VERIFY_USING_TRUSTED_CHANNEL" -> "Verify using a trusted channel"
    "DO_NOT_ACT_ON_REQUEST_YET" -> "Do not act yet"
    "DO_NOT_ACT_ON_REQUEST" -> "Do not act on this request"
    "DO_NOT_ACCEPT_MEDIA_AS_PROOF" -> "Do not treat the media as proof"
    "ESCALATE_SECURITY_REVIEW" -> "Escalate for security review"
    "TREAT_MEDIA_AS_INCONCLUSIVE" -> "Treat linked media as inconclusive"
    "FOLLOW_ORGANIZATION_APPROVAL_PROCESS" -> "Follow the normal approval process"
    "PROCEED_WITH_NORMAL_CAUTION" -> "Proceed with normal caution"
    else -> Formatters.prettyLabel(code)
}

private fun classificationColor(classification: String): androidx.compose.ui.graphics.Color = when (classification.uppercase()) {
    "SUSPICIOUS" -> WorkbenchColors.Rose
    "GENUINE" -> WorkbenchColors.Green
    "INCONCLUSIVE", "NOT_AVAILABLE" -> WorkbenchColors.Amber
    else -> WorkbenchColors.Text
}

private fun verificationColor(status: String): androidx.compose.ui.graphics.Color = when (status.uppercase()) {
    "VERIFIED", "COMPLETED" -> WorkbenchColors.Green
    "PENDING" -> WorkbenchColors.Amber
    "FAILED", "EXPIRED" -> WorkbenchColors.Rose
    else -> WorkbenchColors.Muted
}

// ---------------------------------------------------------------- map helpers

private fun Map<String, Any?>?.text(key: String): String? {
    val value = this?.get(key) ?: return null
    return when (value) {
        is String -> value
        is Number, is Boolean -> value.toString()
        else -> null
    }
}

@Suppress("UNCHECKED_CAST")
private fun Map<String, Any?>?.map(key: String): Map<String, Any?>? = this?.get(key) as? Map<String, Any?>

@Suppress("UNCHECKED_CAST")
private fun Map<String, Any?>?.mapList(key: String): List<Map<String, Any?>> =
    (this?.get(key) as? List<*>)?.mapNotNull { it as? Map<String, Any?> } ?: emptyList()

private fun Map<String, Any?>?.stringList(key: String): List<String> =
    (this?.get(key) as? List<*>)?.mapNotNull { it?.toString() } ?: emptyList()

private fun Map<String, Any?>?.numberList(key: String): List<Double> =
    (this?.get(key) as? List<*>)?.mapNotNull { (it as? Number)?.toDouble() ?: it?.toString()?.toDoubleOrNull() } ?: emptyList()

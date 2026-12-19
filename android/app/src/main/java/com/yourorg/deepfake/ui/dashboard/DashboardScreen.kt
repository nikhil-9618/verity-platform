package com.yourorg.deepfake.ui.dashboard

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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.ExperimentalMaterialApi
import androidx.compose.material.pullrefresh.PullRefreshIndicator
import androidx.compose.material.pullrefresh.pullRefresh
import androidx.compose.material.pullrefresh.rememberPullRefreshState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yourorg.deepfake.data.api.JobSummaryDto
import com.yourorg.deepfake.data.api.ModelEntryDto
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.LoadingRow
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
import java.util.Locale

@OptIn(ExperimentalMaterialApi::class)
@Composable
fun DashboardScreen(
    onOpenJob: (mediaType: String, analysisId: Long) -> Unit,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier,
    viewModel: DashboardViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val pullState = rememberPullRefreshState(refreshing = state.refreshing, onRefresh = { viewModel.refresh() })

    Box(modifier = modifier.fillMaxSize().pullRefresh(pullState)) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                ScreenHeader(
                    kicker = "Overview",
                    title = "Dashboard",
                    description = "Separate audio and video findings from the backend. Pull down to refresh.",
                )
            }
            item {
                SummaryLine(state = state, onOpenSettings = onOpenSettings)
            }
            if (state.error != null) {
                item {
                    InlineAlert(
                        tone = AlertTone.Error,
                        title = "Dashboard summary unavailable",
                        message = state.error,
                    ) {
                        TextLink("Try again", onClick = { viewModel.refresh() })
                    }
                }
            }
            item {
                RecentInvestigationsCard(
                    state = state,
                    onOpenJob = onOpenJob,
                    onRetry = { viewModel.refresh() },
                )
            }
            item {
                ModelStatusCard(state = state, onOpenSettings = onOpenSettings, onRetry = { viewModel.refresh() })
            }
            item { Spacer(Modifier.height(8.dp)) }
        }
        PullRefreshIndicator(
            refreshing = state.refreshing,
            state = pullState,
            modifier = Modifier.align(Alignment.TopCenter),
            contentColor = WorkbenchColors.Cyan,
            backgroundColor = WorkbenchColors.Panel,
        )
    }
}

@Composable
private fun SummaryLine(state: DashboardState, onOpenSettings: () -> Unit) {
    val summary = state.summary
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
            if (state.loading && summary == null) {
                LoadingRow("Loading analysis summary…")
            } else if (summary != null) {
                val total = String.format(Locale.US, "%,d", summary.totalAnalyses)
                val suspicious = summary.suspiciousFindings.audio + summary.suspiciousFindings.video
                val pendingText = state.pendingVerifications?.let { it.toString() } ?: "—"
                Text(
                    "$total analyses · $suspicious suspicious · $pendingText pending verification",
                    style = MaterialTheme.typography.titleMedium,
                    color = WorkbenchColors.TextStrong,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    "Suspicious counts are separate: audio ${summary.suspiciousFindings.audio}, video ${summary.suspiciousFindings.video}. No combined score is computed.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Muted,
                )
                if (state.pendingError != null) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Pending verification count unavailable: ${state.pendingError}",
                        style = MaterialTheme.typography.bodySmall,
                        color = WorkbenchColors.Rose,
                    )
                }
            } else {
                Text("Summary could not be loaded.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
        }
    }
}

@Composable
private fun RecentInvestigationsCard(
    state: DashboardState,
    onOpenJob: (String, Long) -> Unit,
    onRetry: () -> Unit,
) {
    val rows: List<JobSummaryDto> = state.summary?.recent ?: emptyList()
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Recent investigations",
            title = "Latest analysis jobs",
            description = "Row tap opens the audio or video result. Scores stay separate by media type.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (state.loading && state.summary == null) {
                LoadingRow("Loading recent investigations…")
            } else if (rows.isEmpty()) {
                EmptyPanel(
                    title = "No analyses yet",
                    message = "Use Audio Analyzer or Video Analyzer to upload a file. Finished jobs appear here.",
                )
            } else {
                Box(Modifier.horizontalScroll(rememberScrollState())) {
                    Column(Modifier.widthIn(min = 620.dp)) {
                        TableHeader(listOf("Job ID" to 150.dp, "Type" to 70.dp, "Status" to 100.dp, "Score" to 70.dp, "Timestamp" to 150.dp, "File" to 180.dp))
                        rows.forEach { job ->
                            HorizontalRule()
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { onOpenJob(job.mediaType, job.id) }
                                    .padding(vertical = 9.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                TableCell(job.jobId ?: "#${job.id}", 150.dp, mono = true)
                                TableCell(job.mediaType, 70.dp, color = if (job.mediaType == "AUDIO") WorkbenchColors.Cyan else WorkbenchColors.Violet)
                                TableCell(job.status, 100.dp, color = statusColor(job.status))
                                TableCell(Formatters.score(job.score), 70.dp, mono = true)
                                TableCell(Formatters.dateTime(job.createdAt), 150.dp, small = true)
                                TableCell(job.originalFilename ?: "—", 180.dp, small = true)
                            }
                        }
                    }
                }
            }
            if (state.error != null && state.summary == null) {
                Spacer(Modifier.height(8.dp))
                TextLink("Retry loading", onClick = onRetry)
            }
        }
    }
}

@Composable
private fun TableHeader(columns: List<Pair<String, androidx.compose.ui.unit.Dp>>) {
    Row(Modifier.padding(vertical = 4.dp)) {
        columns.forEach { (title, width) ->
            Text(title.uppercase(), style = KickerStyle, modifier = Modifier.width(width))
        }
    }
}

@Composable
private fun TableCell(text: String, width: androidx.compose.ui.unit.Dp, mono: Boolean = false, small: Boolean = false, color: Color = WorkbenchColors.Text) {
    Text(
        text = text,
        modifier = Modifier.width(width).padding(end = 8.dp),
        style = if (mono) MonoStyle.copy(color = color) else if (small) MaterialTheme.typography.bodySmall.copy(color = color) else MaterialTheme.typography.bodyMedium.copy(color = color),
        maxLines = 1,
        overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
    )
}

private fun statusColor(status: String): Color = when (status.uppercase()) {
    "COMPLETED" -> WorkbenchColors.Green
    "FAILED" -> WorkbenchColors.Rose
    "RUNNING" -> WorkbenchColors.Cyan
    else -> WorkbenchColors.Amber
}

@Composable
private fun ModelStatusCard(state: DashboardState, onOpenSettings: () -> Unit, onRetry: () -> Unit) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Model status",
            title = "Configured pipelines",
            description = "Status comes from GET /api/v1/models. Missing weights are shown as errors, never replaced.",
            trailing = { TextLink("Model performance", onClick = onOpenSettings) },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (state.modelsError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Model status unavailable", message = state.modelsError) {
                    TextLink("Try again", onClick = onRetry)
                }
            }
            val models = state.models
            if (models == null) {
                if (state.loading) LoadingRow("Loading model status…")
            } else {
                val audioDefault = models.defaults["audio"]
                val videoDefault = models.defaults["video"]
                ModelGroup(
                    title = "Audio",
                    defaultArch = audioDefault,
                    entries = models.audio,
                )
                Spacer(Modifier.height(8.dp))
                ModelGroup(
                    title = "Video",
                    defaultArch = videoDefault,
                    entries = models.video,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    "Audio and video models are independent. Thresholds and scores are never merged.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Faint,
                )
            }
        }
    }
}

@Composable
private fun ModelGroup(title: String, defaultArch: String?, entries: List<ModelEntryDto>) {
    Column(Modifier.fillMaxWidth().padding(top = 6.dp)) {
        Text(title.uppercase(), style = KickerStyle, color = WorkbenchColors.Cyan)
        Spacer(Modifier.height(4.dp))
        if (entries.isEmpty()) {
            Text("No model entries returned.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
        }
        entries.forEach { entry ->
            val ready = entry.weightsPresent == true
            val stateLabel = when {
                entry.weightsPresent == false -> "ERROR · weights missing"
                entry.weightsPresent == true -> "READY"
                else -> "UNKNOWN"
            }
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 4.dp)
                    .clip(RoundedCornerShape(6.dp))
                    .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
                    .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
                    .padding(horizontal = 10.dp, vertical = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(entry.architecture, style = MonoStyle, color = WorkbenchColors.TextStrong, fontWeight = FontWeight.SemiBold)
                        if (defaultArch == entry.architecture) {
                            Spacer(Modifier.width(6.dp))
                            StatusChip("default", color = WorkbenchColors.Cyan)
                        }
                    }
                    Spacer(Modifier.height(2.dp))
                    Text(
                        "version ${entry.modelVersion ?: "—"} · ${entry.status}",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Faint,
                    )
                }
                Spacer(Modifier.width(8.dp))
                Text(
                    stateLabel,
                    style = MonoSmallStyle,
                    color = if (ready) WorkbenchColors.Green else WorkbenchColors.Rose,
                    textAlign = androidx.compose.ui.text.style.TextAlign.End,
                )
            }
        }
    }
}

package com.yourorg.deepfake.ui.video

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import com.yourorg.deepfake.domain.model.EvidenceInfo
import com.yourorg.deepfake.domain.model.VideoResult
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.CollapsibleSection
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.FrameTimelineChart
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.KeyValue
import com.yourorg.deepfake.ui.components.LoadingRow
import com.yourorg.deepfake.ui.components.PrimaryButton
import com.yourorg.deepfake.ui.components.RemoteImage
import com.yourorg.deepfake.ui.components.ScreenHeader
import com.yourorg.deepfake.ui.components.SecondaryButton
import com.yourorg.deepfake.ui.components.SectionHeader
import com.yourorg.deepfake.ui.components.TextLink
import com.yourorg.deepfake.ui.components.WorkbenchCard
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.MonoStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.util.Formatters
import kotlinx.coroutines.delay
import java.io.File
import kotlin.math.roundToLong

@Composable
fun VideoScreen(
    onOpenReport: (String) -> Unit,
    modifier: Modifier = Modifier,
    viewModel: VideoViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        viewModel.onFilePicked(uri)
    }
    val busy = state.stage in setOf(
        VideoStage.Validating, VideoStage.Uploading, VideoStage.Queued,
        VideoStage.Running, VideoStage.Loading,
    )
    val context = LocalContext.current
    var player by remember { mutableStateOf<ExoPlayer?>(null) }
    var isPlaying by remember { mutableStateOf(false) }
    val playbackPath = state.playbackPath
    val result = state.result
    val durationMs = (((result?.videoInfo?.durationSeconds ?: result?.media?.durationSeconds ?: 0.0) * 1000.0).toLong()).coerceAtLeast(1L)
    val fps = (result?.videoInfo?.fps ?: 30.0).coerceAtLeast(1.0)
    val frameMs = (1000.0 / fps).roundToLong().coerceAtLeast(1L)

    DisposableEffect(playbackPath) {
        val created = if (playbackPath != null) {
            ExoPlayer.Builder(context).build().also { exo ->
                exo.setMediaItem(MediaItem.fromUri(Uri.fromFile(File(playbackPath))))
                exo.seekTo(state.playbackPositionMs.coerceAtLeast(0L))
                exo.prepare()
                exo.addListener(object : Player.Listener {
                    override fun onIsPlayingChanged(playing: Boolean) {
                        isPlaying = playing
                    }
                })
            }
        } else {
            null
        }
        player = created
        onDispose {
            created?.let {
                viewModel.updatePlaybackPosition(it.currentPosition.coerceAtLeast(0L))
                it.release()
            }
            player = null
            isPlaying = false
        }
    }
    LaunchedEffect(playbackPath, player) {
        val active = player ?: return@LaunchedEffect
        while (true) {
            viewModel.updatePlaybackPosition(active.currentPosition.coerceAtLeast(0L))
            delay(200)
        }
    }

    val seekToMs: (Long) -> Unit = { raw ->
        val active = player
        val target = raw.coerceIn(0L, durationMs)
        if (active != null) {
            active.pause()
            active.seekTo(target)
            viewModel.updatePlaybackPosition(target)
        }
    }
    val stepFrames: (Int) -> Unit = { frames ->
        val active = player ?: player
        if (active != null) {
            val target = (active.currentPosition + frames * frameMs).coerceIn(0L, durationMs)
            active.pause()
            active.seekTo(target)
            viewModel.updatePlaybackPosition(target)
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ScreenHeader(
            kicker = "Independent pipeline · Video only",
            title = "Video analyzer",
            description = "Upload one video for face-focused video scoring. This finding is never merged with an audio finding and does not establish identity.",
        )

        WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
            SectionHeader(
                kicker = "Input",
                title = "Video file",
                description = "MP4, MOV or AVI · up to 500 MB · up to 120 seconds. File signature is checked, not only the extension.",
            )
            Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PrimaryButton(
                        text = if (state.result == null && state.selectedName == null) "Pick video file" else "Pick another file",
                        onClick = { launcher.launch(arrayOf("video/*")) },
                        enabled = !busy,
                    )
                    if (busy) {
                        SecondaryButton(text = "Cancel", onClick = viewModel::cancelActive, danger = true)
                    } else if (state.selectedName != null || state.result != null) {
                        SecondaryButton(text = "Clear", onClick = viewModel::clearWorkspace)
                    }
                }
                if (state.selectedName != null) {
                    Spacer(Modifier.height(8.dp))
                    Text(
                        buildString {
                            append(state.selectedName)
                            state.selectedFormat?.let { append(" · $it") }
                            state.selectedSize?.let { append(" · ${Formatters.bytes(it)}") }
                        },
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Muted,
                    )
                }
                if (state.stage == VideoStage.Uploading) {
                    Spacer(Modifier.height(10.dp))
                    LinearProgressIndicator(
                        progress = { state.uploadProgress.coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxWidth().height(4.dp),
                        color = WorkbenchColors.Cyan,
                        trackColor = WorkbenchColors.Border,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        "Uploading ${(state.uploadProgress * 100).toInt()}% · uploads cannot resume after a drop; a retry starts from zero.",
                        style = MaterialTheme.typography.bodySmall,
                        color = WorkbenchColors.Muted,
                    )
                } else if (state.stage == VideoStage.Validating) {
                    LoadingRow("Validating file signature, size and duration…")
                } else if (state.stage == VideoStage.Queued || state.stage == VideoStage.Running) {
                    LoadingRow(
                        if (state.stage == VideoStage.Queued) "Analysis queued. Waiting for a worker…" else "Video model is sampling frames and scoring faces…"
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "Limitations: Cross-dataset performance may degrade. The server may enforce a lower upload limit (default 50 MB); any rejection is shown inline. Detection is not identity proof.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Amber,
                )
            }
        }

        if (state.error != null) {
            InlineAlert(tone = AlertTone.Error, title = "Video analysis problem", message = state.error) {
                Spacer(Modifier.height(4.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (state.job != null) TextLink("Try again", onClick = viewModel::refresh)
                    TextLink("Dismiss", onClick = viewModel::dismissError, color = WorkbenchColors.Muted)
                }
            }
        }
        if (state.notice != null) {
            InlineAlert(tone = AlertTone.Warning, message = state.notice)
        }

        if (result != null) {
            VideoResultBlock(result = result, onOpenReport = onOpenReport)
            VideoPlaybackCard(
                result = result,
                state = state,
                player = player,
                isPlaying = isPlaying,
                durationMs = durationMs,
                frameMs = frameMs,
                onTogglePlay = {
                    val active = player
                    if (active != null) {
                        if (active.isPlaying) active.pause() else {
                            if (active.currentPosition >= durationMs - 250) active.seekTo(0)
                            active.play()
                        }
                    }
                },
                onStepFrames = stepFrames,
                onSliderSeek = { ms ->
                    player?.seekTo(ms)
                    viewModel.updatePlaybackPosition(ms)
                },
                onRetryPlayback = viewModel::retryPreparePlayback,
            ) { seconds ->
                player?.pause()
                player?.seekTo((seconds * 1000).toLong().coerceIn(0L, durationMs))
                viewModel.updatePlaybackPosition((seconds * 1000).toLong().coerceIn(0L, durationMs))
            }

            FrameTimelineCard(
                result = result,
                currentTimeSeconds = state.playbackPositionMs / 1000.0,
                onSeekSeconds = { seconds ->
                    player?.pause()
                    player?.seekTo((seconds * 1000).toLong().coerceIn(0L, durationMs))
                    viewModel.updatePlaybackPosition((seconds * 1000).toLong().coerceIn(0L, durationMs))
                },
            )

            EvidencePanel(result = result, onSeek = { seconds ->
                player?.pause()
                player?.seekTo((seconds * 1000).toLong().coerceIn(0L, durationMs))
                viewModel.updatePlaybackPosition((seconds * 1000).toLong().coerceIn(0L, durationMs))
            })

            LimitationsCard(result = result)
        } else if (!busy && state.stage == VideoStage.Idle) {
            EmptyPanel(
                title = "No video result yet",
                message = "Pick a video file above. The independent video finding, player, frame strip, timeline markers and evidence appear here.",
            )
        }
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun VideoResultBlock(result: VideoResult, onOpenReport: (String) -> Unit) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Independent video finding",
            title = "Video authenticity result",
            description = "This classification comes only from the video pipeline. It is not merged with any audio finding and does not establish identity.",
            trailing = {
                if (!result.reportId.isNullOrBlank()) TextLink("Open report", onClick = { onOpenReport(result.reportId) })
            },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            InlineAlert(
                tone = if (result.modelStatus?.contains("DEVELOPMENT", ignoreCase = true) == true) AlertTone.Warning else AlertTone.Info,
                title = "Model status: ${result.modelStatus ?: "UNKNOWN"}",
                message = "Detection is not identity proof. A GENUINE result only means this model found no manipulation signal above its threshold. One suspicious frame is never conclusive. Model scope: ${result.dataset ?: "not recorded"}.",
            )
            Spacer(Modifier.height(12.dp))
            Text("Classification: ${result.classification}", style = MaterialTheme.typography.titleMedium, color = WorkbenchColors.TextStrong)
            Spacer(Modifier.height(4.dp))
            Text("Score: ${Formatters.score(result.score)}", style = MonoStyle.copy(fontSize = MaterialTheme.typography.titleSmall.fontSize), color = WorkbenchColors.TextStrong)
            Spacer(Modifier.height(4.dp))
            Text("Model: ${result.architecture ?: "—"} · ${result.modelVersion ?: "—"}", style = MonoStyle, color = WorkbenchColors.Text)
            Spacer(Modifier.height(4.dp))
            Text(
                "Thresholds: low ${Formatters.score(result.thresholdLow)} · high ${Formatters.score(result.thresholdHigh)} · ${if (result.scoreIsCalibratedProbability) "calibrated probability" else "decision score, not a probability"}",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Muted,
            )
            Spacer(Modifier.height(10.dp))
            Text("Why this result: ${result.reason ?: "No explanation was recorded."}", style = MaterialTheme.typography.bodyMedium, color = WorkbenchColors.Text)
            if (!result.scoreInterpretation.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(result.scoreInterpretation, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
            Spacer(Modifier.height(12.dp))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                KeyValue("Job ID", result.jobId, mono = true)
                KeyValue("Duration", Formatters.seconds(result.videoInfo.durationSeconds ?: result.media?.durationSeconds))
                KeyValue("Sampled frames", "${result.videoInfo.sampledFrames ?: result.timeline.size} of ${result.videoInfo.frameCount ?: "—"}")
                KeyValue("Face frames", "${result.videoInfo.faceFrames ?: result.timeline.count { it.faceDetected }}")
                KeyValue("Aggregation", result.aggregation ?: "—")
                KeyValue("Processing", Formatters.ms(result.processingMs))
            }
            Spacer(Modifier.height(12.dp))
            Text("Suspicious frames", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
            Spacer(Modifier.height(4.dp))
            if (result.suspiciousTimestamps.isEmpty()) {
                Text("No sampled frame crossed the high threshold. This does not prove the video is genuine.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            } else {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    result.suspiciousTimestamps.forEach { item ->
                        Box(
                            Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .background(WorkbenchColors.Rose.copy(alpha = 0.12f))
                                .border(1.dp, WorkbenchColors.Rose.copy(alpha = 0.35f), RoundedCornerShape(6.dp))
                                .padding(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Text(
                                "${Formatters.seconds(item.timestampSeconds ?: 0.0)} · ${Formatters.score(item.score)}",
                                style = MonoSmallStyle,
                                color = WorkbenchColors.Rose,
                            )
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
            HorizontalRule()
            Spacer(Modifier.height(8.dp))
            CollapsibleSection(title = "Model metadata") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    KeyValue("Architecture", result.architecture ?: "—", mono = true)
                    KeyValue("Model version", result.modelVersion ?: "—", mono = true)
                    KeyValue("Model status", result.modelStatus ?: "—", mono = true)
                    KeyValue("Dataset", result.dataset ?: "—")
                    KeyValue("Dataset kind", result.datasetKind ?: "—", mono = true)
                    KeyValue("Score interpretation", result.scoreInterpretation ?: "—")
                    KeyValue("Calibrated probability", if (result.scoreIsCalibratedProbability) "Yes" else "No", mono = true)
                    KeyValue("Frame dimensions", "${result.videoInfo.width ?: "—"}×${result.videoInfo.height ?: "—"} · ${result.videoInfo.fps ?: "—"} fps")
                    KeyValue("Face detector", result.videoInfo.faceDetector ?: "—", mono = true)
                    KeyValue("Sampling interval", Formatters.seconds(result.videoInfo.samplingIntervalSeconds))
                    KeyValue("Analysis ID", result.analysisId.toString(), mono = true)
                    if (result.flags.isNotEmpty()) KeyValue("Flags", result.flags.joinToString(", "), mono = true)
                }
            }
        }
    }
}

@Composable
private fun VideoPlaybackCard(
    result: VideoResult,
    state: VideoUiState,
    player: ExoPlayer?,
    isPlaying: Boolean,
    durationMs: Long,
    frameMs: Long,
    onTogglePlay: () -> Unit,
    onStepFrames: (Int) -> Unit,
    onSliderSeek: (Long) -> Unit,
    onRetryPlayback: () -> Unit,
    onSeekSeconds: (Double) -> Unit,
) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Playback",
            title = "Video preview",
            description = "Playback uses a private cache copy fetched through the authenticated API. It is deleted when you leave this screen.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (player != null) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .aspectRatio(16f / 9f)
                        .clip(RoundedCornerShape(8.dp))
                        .background(Color.Black)
                        .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp)),
                ) {
                    AndroidView(
                        factory = { ctx ->
                            PlayerView(ctx).apply {
                                useController = false
                                resizeMode = AspectRatioFrameLayout.RESIZE_MODE_FIT
                                setShutterBackgroundColor(android.graphics.Color.BLACK)
                            }
                        },
                        update = { view -> view.player = player },
                        modifier = Modifier.fillMaxSize(),
                    )
                }
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    SecondaryButton(text = "◀◀ −10 f", onClick = { onStepFrames(-10) })
                    SecondaryButton(text = "◀ −1 f", onClick = { onStepFrames(-1) })
                    SecondaryButton(text = if (isPlaying) "Pause" else "▶ Play", onClick = onTogglePlay)
                    SecondaryButton(text = "+1 f ▶", onClick = { onStepFrames(1) })
                    SecondaryButton(text = "+10 f ▶▶", onClick = { onStepFrames(10) })
                }
                Spacer(Modifier.height(4.dp))
                Text(
                    "${Formatters.clock(state.playbackPositionMs)} / ${Formatters.clock(durationMs)} · step ${"%.2f".format(result.videoInfo.fps ?: 30.0)} fps (${frameMs} ms per frame)",
                    style = MonoSmallStyle,
                    color = WorkbenchColors.Muted,
                )
                Slider(
                    value = state.playbackPositionMs.coerceIn(0L, durationMs).toFloat(),
                    onValueChange = { value -> onSliderSeek(value.toLong()) },
                    valueRange = 0f..durationMs.toFloat(),
                    colors = SliderDefaults.colors(
                        thumbColor = WorkbenchColors.Cyan,
                        activeTrackColor = WorkbenchColors.Cyan,
                        inactiveTrackColor = WorkbenchColors.Border,
                    ),
                )
                Text("Frame stepping pauses playback and moves by ±1 or ±10 frames. Rotation keeps the job and playback position.", style = MonoSmallStyle, color = WorkbenchColors.Faint)
            } else if (state.playbackPreparing) {
                LoadingRow("Preparing private playback copy…")
            } else if (state.playbackError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Playback unavailable", message = state.playbackError) {
                    Spacer(Modifier.height(4.dp))
                    TextLink("Retry playback", onClick = onRetryPlayback)
                }
            } else {
                EmptyPanel("Playback not ready", "The video result loaded without a playback copy. Use Open report for the evidence record.")
            }
            Spacer(Modifier.height(10.dp))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                KeyValue("File", result.media?.originalFilename ?: "—")
                KeyValue("SHA-256", result.media?.sha256?.take(16)?.plus("…") ?: "—", mono = true)
                KeyValue("Uploaded", Formatters.dateTime(result.media?.createdAt))
                KeyValue("Retention ends", Formatters.dateTime(result.media?.expiresAt))
            }
        }
    }
}

@Composable
private fun FrameTimelineCard(
    result: VideoResult,
    currentTimeSeconds: Double,
    onSeekSeconds: (Double) -> Unit,
) {
    val duration = (result.videoInfo.durationSeconds ?: result.media?.durationSeconds ?: result.timeline.maxOfOrNull { it.timestampSeconds } ?: 1.0).coerceAtLeast(0.1)
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Frame timeline",
            title = "Score over time",
            description = "Tap the timeline or a suspicious marker to seek. Bars show face-frame scores; dashed lines are thresholds. Dots mark sampled frames with no detected face.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (result.timeline.isEmpty()) {
                EmptyPanel("No sampled frames", "The backend did not return a frame timeline for this video.")
            } else {
                FrameTimelineChart(
                    timeline = result.timeline,
                    thresholdLow = result.thresholdLow,
                    thresholdHigh = result.thresholdHigh,
                    currentTimeSeconds = currentTimeSeconds,
                    onSeekFraction = { fraction -> onSeekSeconds(fraction * duration) },
                )
                Spacer(Modifier.height(10.dp))
                Text("Suspicious frame markers (tap to seek)", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                Spacer(Modifier.height(4.dp))
                if (result.suspiciousTimestamps.isEmpty()) {
                    Text("No markers.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                } else {
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        result.suspiciousTimestamps.forEach { item ->
                            val seconds = item.timestampSeconds ?: 0.0
                            Box(
                                Modifier
                                    .clip(RoundedCornerShape(6.dp))
                                    .background(WorkbenchColors.Rose.copy(alpha = 0.14f))
                                    .border(1.dp, WorkbenchColors.Rose.copy(alpha = 0.4f), RoundedCornerShape(6.dp))
                                    .clickable { onSeekSeconds(seconds) }
                                    .padding(horizontal = 9.dp, vertical = 5.dp),
                            ) {
                                Text("${Formatters.seconds(seconds)} · ${Formatters.score(item.score)}", style = MonoSmallStyle, color = WorkbenchColors.Rose)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun EvidencePanel(result: VideoResult, onSeek: (Double) -> Unit) {
    val frameEvidence = result.evidence.filter { it.type == "VIDEO_FRAME" && !it.artifactUrl.isNullOrBlank() }
    val timelineImage = result.evidence.firstOrNull { it.type == "VIDEO_TIMELINE" && !it.artifactUrl.isNullOrBlank() }
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Evidence panel",
            title = "Face crops and timeline montage",
            description = "Private evidence fetched through the authenticated API. A suspicious frame is review evidence, not proof that the full video is manipulated.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            Text(
                "Video finding: ${result.classification} · score ${Formatters.score(result.score)} · model ${result.architecture ?: "—"} ${result.modelVersion ?: ""}",
                style = MaterialTheme.typography.bodyMedium,
                color = WorkbenchColors.Text,
            )
            Spacer(Modifier.height(4.dp))
            Text("Suspicious frame list: ${result.suspiciousTimestamps.size} frame(s) above the high threshold. One suspicious frame is never shown as conclusive.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            Spacer(Modifier.height(12.dp))
            Text("FRAME STRIP (TAP TO SEEK)", style = com.yourorg.deepfake.ui.theme.KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(6.dp))
            if (frameEvidence.isEmpty()) {
                EmptyPanel("No frame crops saved", "No high-scoring face frame artifacts were returned for this video.")
            } else {
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    frameEvidence.forEach { item ->
                        FrameStripItem(item = item, onSeek = onSeek)
                    }
                }
                Spacer(Modifier.height(10.dp))
                frameEvidence.chunked(2).forEach { rowItems ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        rowItems.forEach { item ->
                            Column(
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(WorkbenchColors.Ink950.copy(alpha = 0.4f))
                                    .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                                    .padding(8.dp),
                            ) {
                                RemoteImage(
                                    url = item.artifactUrl,
                                    contentDescription = "Saved face crop at ${Formatters.seconds(item.startSeconds)}",
                                    modifier = Modifier.fillMaxWidth().height(110.dp),
                                )
                                Spacer(Modifier.height(6.dp))
                                Text(
                                    "t = ${Formatters.seconds(item.startSeconds)} · score ${Formatters.score(item.score)}",
                                    style = MonoSmallStyle,
                                    color = WorkbenchColors.Cyan,
                                )
                                if (!item.description.isNullOrBlank()) {
                                    Spacer(Modifier.height(3.dp))
                                    Text(item.description, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                                }
                            }
                        }
                        if (rowItems.size == 1) Spacer(Modifier.weight(1f))
                    }
                    Spacer(Modifier.height(10.dp))
                }
            }
            Spacer(Modifier.height(6.dp))
            Text("TIMELINE MONTAGE", style = com.yourorg.deepfake.ui.theme.KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(6.dp))
            if (timelineImage == null) {
                EmptyPanel("No timeline montage", "The backend did not return a saved timeline image for this video.")
            } else {
                RemoteImage(
                    url = timelineImage.artifactUrl,
                    contentDescription = "Saved timeline montage with face boxes and scores",
                    modifier = Modifier.fillMaxWidth().height(190.dp),
                )
                if (!timelineImage.description.isNullOrBlank()) {
                    Spacer(Modifier.height(5.dp))
                    Text(timelineImage.description, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Faint)
                }
            }
        }
    }
}

@Composable
private fun FrameStripItem(item: EvidenceInfo, onSeek: (Double) -> Unit) {
    Column(
        modifier = Modifier
            .width(112.dp)
            .clip(RoundedCornerShape(6.dp))
            .background(WorkbenchColors.Ink950)
            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp))
            .clickable { onSeek(item.startSeconds ?: 0.0) }
            .padding(4.dp),
    ) {
        RemoteImage(
            url = item.artifactUrl,
            contentDescription = "Frame strip thumbnail at ${Formatters.seconds(item.startSeconds)}",
            modifier = Modifier.fillMaxWidth().height(62.dp),
        )
        Spacer(Modifier.height(4.dp))
        Text(Formatters.seconds(item.startSeconds), style = MonoSmallStyle, color = WorkbenchColors.Cyan)
        Text("score ${Formatters.score(item.score)}", style = MonoSmallStyle, color = WorkbenchColors.Rose)
    }
}

@Composable
private fun LimitationsCard(result: VideoResult) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Interpretation boundaries",
            title = "Limitations",
            description = "Read these before you act on a video finding.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            (listOf("Detection is not identity proof. Cross-dataset performance may degrade.") + result.limitations).distinct().forEach { item ->
                Text("•  $item", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
        }
    }
}

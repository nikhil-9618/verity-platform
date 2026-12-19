package com.yourorg.deepfake.ui.audio

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import com.yourorg.deepfake.domain.model.AudioResult
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.CollapsibleSection
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.KeyValue
import com.yourorg.deepfake.ui.components.LoadingRow
import com.yourorg.deepfake.ui.components.PrimaryButton
import com.yourorg.deepfake.ui.components.ScreenHeader
import com.yourorg.deepfake.ui.components.SecondaryButton
import com.yourorg.deepfake.ui.components.SectionHeader
import com.yourorg.deepfake.ui.components.SpectrogramCanvas
import com.yourorg.deepfake.ui.components.TextLink
import com.yourorg.deepfake.ui.components.WaveformCanvas
import com.yourorg.deepfake.ui.components.WorkbenchCard
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.MonoStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.util.Formatters
import kotlinx.coroutines.delay
import java.io.File

@Composable
fun AudioScreen(
    onOpenReport: (String) -> Unit,
    modifier: Modifier = Modifier,
    viewModel: AudioViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        viewModel.onFilePicked(uri)
    }
    val busy = state.stage in setOf(
        AudioStage.Validating, AudioStage.Uploading, AudioStage.Queued,
        AudioStage.Running, AudioStage.Loading,
    )
    val context = LocalContext.current
    var player by remember { mutableStateOf<ExoPlayer?>(null) }
    var isPlaying by remember { mutableStateOf(false) }
    val playbackPath = state.playbackPath
    val durationMs = (((state.result?.durationSeconds ?: state.result?.waveformDuration ?: 0.0) * 1000.0).toLong()).coerceAtLeast(1L)

    // Player lives at screen level so both the waveform controls and the segments table can seek it.
    DisposableEffect(playbackPath) {
        val created = if (playbackPath != null) {
            ExoPlayer.Builder(context).build().also { exo ->
                exo.setMediaItem(MediaItem.fromUri(Uri.fromFile(File(playbackPath))))
                exo.prepare()
                exo.seekTo(state.playbackPositionMs.coerceAtLeast(0L))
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
            delay(250)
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
            kicker = "Independent pipeline · Audio only",
            title = "Audio analyzer",
            description = "Upload one audio file for an audio-only finding. This result is never merged with a video result.",
        )

        WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
            SectionHeader(
                kicker = "Input",
                title = "Audio file",
                description = "WAV, MP3, FLAC or M4A · up to 100 MB · up to 300 seconds. File signature is checked, not only the extension.",
            )
            Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PrimaryButton(
                        text = if (state.result == null && state.selectedName == null) "Pick audio file" else "Pick another file",
                        onClick = { launcher.launch(arrayOf("audio/*")) },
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
                if (state.stage == AudioStage.Uploading) {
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
                } else if (state.stage == AudioStage.Validating) {
                    LoadingRow("Validating file signature, size and duration…")
                } else if (state.stage == AudioStage.Queued || state.stage == AudioStage.Running) {
                    LoadingRow(
                        if (state.stage == AudioStage.Queued) "Analysis queued. Waiting for a worker…" else "Audio model is analyzing the file…"
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "Limitations: Cross-dataset performance may degrade. Detection is not identity proof.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Amber,
                )
            }
        }

        if (state.error != null) {
            InlineAlert(tone = AlertTone.Error, title = "Audio analysis problem", message = state.error) {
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

        val result = state.result
        if (result != null) {
            AudioResultBlock(result = result, onOpenReport = onOpenReport)
            AudioVisuals(
                result = result,
                state = state,
                player = player,
                isPlaying = isPlaying,
                onSeek = { ms -> player?.seekTo(ms); viewModel.updatePlaybackPosition(ms) },
                onRetryPlayback = viewModel::retryPreparePlayback,
            )
            SegmentsCard(
                result = result,
                playbackPositionMs = state.playbackPositionMs,
                canSeek = player != null,
                playbackError = state.playbackError,
                onSeek = { seconds ->
                    val ms = (seconds * 1000).toLong()
                    player?.seekTo(ms)
                    player?.play()
                    viewModel.updatePlaybackPosition(ms)
                },
            )
            LimitationsCard(result = result)
        } else if (!busy && state.stage == AudioStage.Idle) {
            EmptyPanel(
                title = "No audio result yet",
                message = "Pick an audio file above. The independent finding, waveform, spectrogram and segment table appear here.",
            )
        }
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun AudioResultBlock(result: AudioResult, onOpenReport: (String) -> Unit) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Independent audio finding",
            title = "Audio authenticity result",
            description = "This classification comes only from the audio pipeline. It is not merged with any video finding.",
            trailing = {
                if (!result.reportId.isNullOrBlank()) TextLink("Open report", onClick = { onOpenReport(result.reportId) })
            },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            InlineAlert(
                tone = if (result.modelStatus?.contains("DEVELOPMENT", ignoreCase = true) == true) AlertTone.Warning else AlertTone.Info,
                title = "Model status: ${result.modelStatus ?: "UNKNOWN"}",
                message = "Detection is not identity proof. A GENUINE result only means this model did not find a signal above its threshold. Model scope: ${result.dataset ?: "not recorded"}.",
            )
            Spacer(Modifier.height(12.dp))
            Text("Classification: ${result.classification}", style = MaterialTheme.typography.titleMedium, color = WorkbenchColors.TextStrong)
            Spacer(Modifier.height(4.dp))
            Text("Score: ${Formatters.score(result.score)}", style = MonoStyle.copy(fontSize = MaterialTheme.typography.titleSmall.fontSize), color = WorkbenchColors.TextStrong)
            Spacer(Modifier.height(4.dp))
            Text(
                "Model: ${result.architecture ?: "—"} · ${result.modelVersion ?: "—"}",
                style = MonoStyle,
                color = WorkbenchColors.Text,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                "Thresholds: low ${Formatters.score(result.thresholdLow)} · high ${Formatters.score(result.thresholdHigh)} · ${if (result.scoreIsCalibratedProbability) "calibrated probability" else "decision score, not a probability"}",
                style = MaterialTheme.typography.bodySmall,
                color = WorkbenchColors.Muted,
            )
            Spacer(Modifier.height(10.dp))
            Text(
                "Why this result: ${result.reason ?: "No explanation was recorded."}",
                style = MaterialTheme.typography.bodyMedium,
                color = WorkbenchColors.Text,
            )
            if (!result.scoreInterpretation.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(result.scoreInterpretation, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
            Spacer(Modifier.height(12.dp))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                KeyValue("Job ID", result.jobId, mono = true)
                KeyValue("Duration", Formatters.seconds(result.durationSeconds))
                KeyValue("Windows", "${result.segments.size}")
                KeyValue("Aggregation", result.aggregation ?: "—")
                KeyValue("Processing", Formatters.ms(result.processingMs))
            }
            Spacer(Modifier.height(14.dp))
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
                    KeyValue("Analysis ID", result.analysisId.toString(), mono = true)
                    KeyValue("Sample rate", result.sampleRate?.let { "$it Hz" } ?: "—", mono = true)
                    if (result.flags.isNotEmpty()) KeyValue("Flags", result.flags.joinToString(", "), mono = true)
                }
            }
        }
    }
}

@Composable
private fun AudioVisuals(
    result: AudioResult,
    state: AudioUiState,
    player: ExoPlayer?,
    isPlaying: Boolean,
    onSeek: (Long) -> Unit,
    onRetryPlayback: () -> Unit,
) {
    val durationMs = (((result.durationSeconds ?: result.waveformDuration ?: 0.0) * 1000.0).toLong()).coerceAtLeast(1L)
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Visual review",
            title = "Waveform and Log-Mel spectrogram",
            description = "Plots are drawn from the backend result. They are display helpers, not proof of manipulation.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (result.waveform.isEmpty()) {
                EmptyPanel("Waveform not available", "The backend result did not include waveform buckets.")
            } else {
                WaveformCanvas(
                    buckets = result.waveform,
                    durationSeconds = result.waveformDuration ?: result.durationSeconds,
                    playheadSeconds = if (player != null) state.playbackPositionMs / 1000.0 else null,
                )
            }
            Spacer(Modifier.height(12.dp))
            val spectrogram = result.spectrogram
            if (spectrogram == null) {
                EmptyPanel("Spectrogram not available", "The backend result did not include a Log-Mel spectrogram.")
            } else {
                SpectrogramCanvas(spectrogram)
            }
            Spacer(Modifier.height(12.dp))
            if (player != null) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SecondaryButton(
                        text = if (isPlaying) "Pause" else "Play",
                        onClick = {
                            if (player.isPlaying) player.pause() else {
                                if (player.currentPosition >= durationMs - 250) player.seekTo(0)
                                player.play()
                            }
                        },
                    )
                    Text(
                        "${Formatters.clock(state.playbackPositionMs)} / ${Formatters.clock(durationMs)}",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Muted,
                    )
                }
                Slider(
                    value = state.playbackPositionMs.coerceIn(0L, durationMs).toFloat(),
                    onValueChange = { value -> onSeek(value.toLong()) },
                    valueRange = 0f..durationMs.toFloat(),
                    colors = SliderDefaults.colors(
                        thumbColor = WorkbenchColors.Cyan,
                        activeTrackColor = WorkbenchColors.Cyan,
                        inactiveTrackColor = WorkbenchColors.Border,
                    ),
                )
                Text("Playback uses a private copy in app cache. It is deleted when you leave this screen.", style = MonoSmallStyle, color = WorkbenchColors.Faint)
            } else if (state.playbackPreparing) {
                LoadingRow("Preparing private playback copy…")
            } else if (state.playbackError != null) {
                InlineAlert(tone = AlertTone.Error, message = state.playbackError) {
                    TextLink("Retry playback", onClick = onRetryPlayback)
                }
            }
        }
    }
}

@Composable
private fun SegmentsCard(
    result: AudioResult,
    playbackPositionMs: Long,
    canSeek: Boolean,
    playbackError: String?,
    onSeek: (Double) -> Unit,
) {
    var seekNotice by remember { mutableStateOf<String?>(null) }
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Windowed decisions",
            title = "Segments",
            description = "Overlapping audio windows. Tap a row to seek playback to its start. A single window is not conclusive.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            if (result.segments.isEmpty()) {
                EmptyPanel("No segment rows", "No windowed results were returned for this file.")
            } else {
                Box(Modifier.horizontalScroll(rememberScrollState())) {
                    Column(Modifier.widthIn(min = 520.dp)) {
                        Row(Modifier.padding(vertical = 4.dp)) {
                            HeaderCell("Start", 66.dp)
                            HeaderCell("End", 66.dp)
                            HeaderCell("Duration", 72.dp)
                            HeaderCell("Class", 112.dp)
                            HeaderCell("Score", 66.dp)
                        }
                        HorizontalRule()
                        val currentSeconds = playbackPositionMs / 1000.0
                        result.segments.forEach { segment ->
                            val active = currentSeconds >= segment.startSeconds && currentSeconds < segment.endSeconds
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(4.dp))
                                    .background(if (active) WorkbenchColors.Cyan.copy(alpha = 0.08f) else Color.Transparent)
                                    .clickable {
                                        if (canSeek) {
                                            seekNotice = null
                                            onSeek(segment.startSeconds)
                                        } else {
                                            seekNotice = if (playbackError != null) {
                                                "Tap-to-seek is unavailable because playback failed to load."
                                            } else {
                                                "Playback is still loading. Try tap-to-seek again in a moment."
                                            }
                                        }
                                    }
                                    .padding(vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Cell(Formatters.clockSeconds(segment.startSeconds), 66.dp, mono = true, color = WorkbenchColors.Cyan)
                                Cell(Formatters.clockSeconds(segment.endSeconds), 66.dp, mono = true)
                                Cell(Formatters.seconds((segment.endSeconds - segment.startSeconds).coerceAtLeast(0.0)), 72.dp, mono = true)
                                Cell(segment.classification, 112.dp, color = when (segment.classification) {
                                    "SUSPICIOUS" -> WorkbenchColors.Rose
                                    "GENUINE" -> WorkbenchColors.Green
                                    else -> WorkbenchColors.Amber
                                })
                                Cell(Formatters.score(segment.score), 66.dp, mono = true)
                            }
                            HorizontalRule()
                        }
                    }
                }
                if (seekNotice != null) {
                    Spacer(Modifier.height(6.dp))
                    Text(seekNotice!!, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Amber)
                } else if (!canSeek) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        if (playbackError != null) "Playback is unavailable. See the message above the segments." else "Tap-to-seek becomes active after the private playback copy is ready.",
                        style = MaterialTheme.typography.bodySmall,
                        color = WorkbenchColors.Faint,
                    )
                }
            }
        }
    }
}

@Composable
private fun HeaderCell(text: String, width: Dp) {
    Text(text.uppercase(), style = KickerStyle, modifier = Modifier.widthIn(min = width).padding(end = 8.dp))
}

@Composable
private fun Cell(text: String, width: Dp, mono: Boolean = false, color: Color = WorkbenchColors.Text) {
    Text(
        text = text,
        modifier = Modifier.widthIn(min = width).padding(end = 8.dp),
        style = (if (mono) MonoStyle else MaterialTheme.typography.bodySmall).copy(color = color),
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
    )
}

@Composable
private fun LimitationsCard(result: AudioResult) {
    WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(
            kicker = "Interpretation boundaries",
            title = "Limitations",
            description = "Read these before you act on an audio finding.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            (listOf("Detection is not identity proof. Cross-dataset performance may degrade.") + result.limitations).distinct().forEach { item ->
                Row {
                    Text("•", color = WorkbenchColors.Faint, style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(0.dp))
                    Text("  $item", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
                }
            }
        }
    }
}

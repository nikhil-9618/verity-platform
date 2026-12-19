package com.yourorg.deepfake.ui.realtime

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.SystemClock
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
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
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yourorg.deepfake.data.realtime.CameraFrameConverter
import com.yourorg.deepfake.data.realtime.StreamStatus
import com.yourorg.deepfake.ui.components.AlertTone
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.HorizontalRule
import com.yourorg.deepfake.ui.components.InlineAlert
import com.yourorg.deepfake.ui.components.KeyValue
import com.yourorg.deepfake.ui.components.LiveWaveformCanvas
import com.yourorg.deepfake.ui.components.PrimaryButton
import com.yourorg.deepfake.ui.components.ProvisionalChip
import com.yourorg.deepfake.ui.components.ScreenHeader
import com.yourorg.deepfake.ui.components.SecondaryButton
import com.yourorg.deepfake.ui.components.SectionHeader
import com.yourorg.deepfake.ui.components.StatusChip
import com.yourorg.deepfake.ui.components.WorkbenchCard
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.util.Formatters
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.suspendCancellableCoroutine
import java.util.concurrent.Executors
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

@Composable
fun RealtimeScreen(
    modifier: Modifier = Modifier,
    viewModel: RealtimeViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var micGranted by remember { mutableStateOf(hasPermission(context, Manifest.permission.RECORD_AUDIO)) }
    var cameraGranted by remember { mutableStateOf(hasPermission(context, Manifest.permission.CAMERA)) }

    val micLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        micGranted = granted
        if (granted) viewModel.startAudio() else viewModel.onPermissionDenied("audio")
    }
    val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        cameraGranted = granted
        if (granted) viewModel.startVideo() else viewModel.onPermissionDenied("video")
    }

    val anyActive = state.audioActive || state.videoActive

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        ScreenHeader(
            kicker = "Provisional live pipeline",
            title = "Real-time monitor",
            description = "Live audio and live video are analyzed separately. Live results are provisional and streams are never stored.",
        )

        InlineAlert(
            tone = AlertTone.Warning,
            title = "Live findings are provisional",
            message = "All results are PROVISIONAL until sufficient evidence. Streams are not stored.",
        )

        WorkbenchCard(modifier = Modifier.fillMaxWidth()) {
            SectionHeader(kicker = "Control bar", title = "Session controls")
            Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(WorkbenchColors.Ink950.copy(alpha = 0.45f))
                        .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
                        .clickable(enabled = !anyActive) { viewModel.setConsent(!state.consentGiven) }
                        .padding(horizontal = 8.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(
                        checked = state.consentGiven,
                        onCheckedChange = null,
                        enabled = !anyActive,
                        colors = CheckboxDefaults.colors(
                            checkedColor = WorkbenchColors.Cyan,
                            uncheckedColor = WorkbenchColors.Muted,
                            checkmarkColor = WorkbenchColors.Ink950,
                            disabledCheckedColor = WorkbenchColors.Cyan.copy(alpha = 0.6f),
                        ),
                    )
                    Spacer(Modifier.width(6.dp))
                    Column(Modifier.weight(1f)) {
                        Text(
                            "I consent to live analysis. Recording is off.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = WorkbenchColors.Text,
                        )
                        Text(
                            "Consent applies to this live session only. Microphone and camera are used only after you press Start.",
                            style = MaterialTheme.typography.bodySmall,
                            color = WorkbenchColors.Faint,
                        )
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    PrimaryButton(
                        text = "Start audio",
                        onClick = {
                            if (hasPermission(context, Manifest.permission.RECORD_AUDIO)) {
                                micGranted = true
                                viewModel.startAudio()
                            } else {
                                micLauncher.launch(Manifest.permission.RECORD_AUDIO)
                            }
                        },
                        enabled = state.consentGiven && !state.audioActive,
                    )
                    PrimaryButton(
                        text = "Start video",
                        onClick = {
                            if (hasPermission(context, Manifest.permission.CAMERA)) {
                                cameraGranted = true
                                viewModel.startVideo()
                            } else {
                                cameraLauncher.launch(Manifest.permission.CAMERA)
                            }
                        },
                        enabled = state.consentGiven && !state.videoActive,
                    )
                    SecondaryButton(
                        text = "Stop all",
                        onClick = viewModel::stopAll,
                        enabled = anyActive || state.consentGiven,
                        danger = true,
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "On-device audio screening uses the lightweight TFLite CNN. Live video sends sampled camera frames to the backend WebSocket. The backend final classification for a recording comes only from an uploaded file analysis.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Muted,
                )
            }
        }

        // Stacked on portrait and side by side on landscape.
        if (androidx.compose.ui.platform.LocalConfiguration.current.orientation == android.content.res.Configuration.ORIENTATION_LANDSCAPE) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                AudioPane(state = state, modifier = Modifier.weight(1f))
                VideoPane(
                    state = state,
                    cameraGranted = cameraGranted,
                    onFrame = viewModel::onVideoFrame,
                    onCameraError = viewModel::onCameraError,
                    onFrameInterval = viewModel::setVideoFrameInterval,
                    modifier = Modifier.weight(1f),
                )
            }
        } else {
            AudioPane(state = state, modifier = Modifier.fillMaxWidth())
            VideoPane(
                state = state,
                cameraGranted = cameraGranted,
                onFrame = viewModel::onVideoFrame,
                onCameraError = viewModel::onCameraError,
                onFrameInterval = viewModel::setVideoFrameInterval,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        Spacer(Modifier.height(10.dp))
    }
}

private fun hasPermission(context: Context, permission: String): Boolean =
    ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

private fun streamColor(status: StreamStatus): Color = when (status) {
    StreamStatus.LIVE -> WorkbenchColors.Green
    StreamStatus.CONNECTING -> WorkbenchColors.Amber
    StreamStatus.TERMINATED -> WorkbenchColors.Rose
    StreamStatus.OFF -> WorkbenchColors.Faint
}

@Composable
private fun AudioPane(state: RealtimeUiState, modifier: Modifier = Modifier) {
    WorkbenchCard(modifier = modifier) {
        SectionHeader(
            kicker = "Audio pane",
            title = "Live audio",
            description = "AudioRecord captures 16 kHz mono PCM. Overlapping 2 s windows (1 s hop) run through the on-device TFLite CNN; each window is also sent to the backend audio WebSocket for provisional re-evaluation. No audio is written to disk.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            val model = state.onDeviceModel
            if (model == null) {
                Text("On-device model status is unknown.", style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Rose)
            } else if (model.available) {
                Text(
                    "On-device model: ${model.architecture} · ${model.modelVersion} · ${model.modelStatus}",
                    style = MonoSmallStyle,
                    color = WorkbenchColors.Muted,
                )
                Text(
                    "Thresholds ${Formatters.score(model.thresholdLow)} / ${Formatters.score(model.thresholdHigh)} · this model version is not the backend model",
                    style = MonoSmallStyle,
                    color = WorkbenchColors.Faint,
                )
            } else {
                InlineAlert(tone = AlertTone.Error, title = "On-device model unavailable", message = model.reason ?: "audio_cnn.tflite is missing.")
            }
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusChip("Stream ${state.audioStream.name}", color = streamColor(state.audioStream))
                ProvisionalChip()
                if (!state.audioActive) StatusChip("Inactive", color = WorkbenchColors.Faint)
            }
            Spacer(Modifier.height(8.dp))
            if (state.audioError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Live audio problem", message = state.audioError)
                Spacer(Modifier.height(8.dp))
            }
            if (state.audioNotice != null) {
                InlineAlert(tone = AlertTone.Warning, message = state.audioNotice)
                Spacer(Modifier.height(8.dp))
            }
            LiveWaveformCanvas(levels = state.audioLevels)
            Spacer(Modifier.height(10.dp))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                val onDevice = state.audioLatest
                val backend = state.audioBackendLatest
                KeyValue(
                    "On-device latest (PROVISIONAL)",
                    onDevice?.let { "${it.classification} · score ${Formatters.score(it.score)} · latency ${it.latencyMs?.toInt() ?: "—"} ms" } ?: "No window yet",
                    valueColor = WorkbenchColors.Cyan,
                )
                KeyValue(
                    "Backend latest (PROVISIONAL)",
                    backend?.let { "${it.classification} · score ${Formatters.score(it.score)} · latency ${it.latencyMs?.toInt() ?: "—"} ms" } ?: "—",
                    valueColor = WorkbenchColors.Amber,
                )
                KeyValue(
                    "Stream latency readings",
                    "On-device ${onDevice?.latencyMs?.toInt() ?: "—"} ms · backend ${backend?.latencyMs?.toInt() ?: "—"} ms",
                    mono = true,
                )
            }
            Spacer(Modifier.height(12.dp))
            Text("ROLLING RESULTS (NEWEST FIRST, ALL PROVISIONAL)", style = KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(6.dp))
            if (state.audioRows.isEmpty()) {
                EmptyPanel(
                    title = if (state.audioActive) "Waiting for the first audio window…" else "No live audio session",
                    message = if (state.audioActive) "Send about two seconds of speech. The first provisional row appears when the first 2 s window is complete." else "Enable consent and press Start audio. Live rows and latency readings appear here.",
                )
            } else {
                Box(Modifier.horizontalScroll(rememberScrollState())) {
                    Column(Modifier.widthIn(min = 620.dp)) {
                        Row(Modifier.padding(vertical = 4.dp)) {
                            HeaderCell("Time", 66.dp)
                            HeaderCell("Source", 88.dp)
                            HeaderCell("Class", 112.dp)
                            HeaderCell("Score", 66.dp)
                            HeaderCell("Latency", 74.dp)
                            HeaderCell("Model", 168.dp)
                            HeaderCell("Label", 64.dp)
                        }
                        HorizontalRule()
                        state.audioRows.take(30).forEach { row ->
                            Row(Modifier.padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                                BodyCell(Formatters.clock(row.timestampMs), 66.dp, mono = true, color = WorkbenchColors.Cyan)
                                BodyCell(row.source, 88.dp, mono = true, color = if (row.source == "ON-DEVICE") WorkbenchColors.Text else WorkbenchColors.Amber)
                                BodyCell(row.classification, 112.dp, color = classColor(row.classification))
                                BodyCell(Formatters.score(row.score), 66.dp, mono = true)
                                BodyCell(row.latencyMs?.let { "${it.toInt()} ms" } ?: "—", 74.dp, mono = true)
                                BodyCell(row.model ?: "—", 168.dp, mono = true, small = true)
                                Box(Modifier.width(64.dp)) { StatusChip("PROV", color = WorkbenchColors.Amber) }
                            }
                            HorizontalRule()
                        }
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "Every row is provisional, including backend rows. A short window is not conclusive evidence. Backpressure drops are reported inline and never filled with a fake row.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Faint,
                )
            }
        }
    }
}

@Composable
private fun VideoPane(
    state: RealtimeUiState,
    cameraGranted: Boolean,
    onFrame: (ByteArray, Long) -> Unit,
    onCameraError: (String) -> Unit,
    onFrameInterval: (Long) -> Unit,
    modifier: Modifier = Modifier,
) {
    WorkbenchCard(modifier = modifier) {
        SectionHeader(
            kicker = "Video pane",
            title = "Live video",
            description = "CameraX preview stays on this device. Sampled JPEG frames are sent to the backend video WebSocket for provisional face scoring. Frames are held in memory only and are never recorded.",
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusChip("Stream ${state.videoStream.name}", color = streamColor(state.videoStream))
                ProvisionalChip()
                if (!state.videoActive) StatusChip("Inactive", color = WorkbenchColors.Faint)
            }
            Spacer(Modifier.height(8.dp))
            if (state.videoError != null) {
                InlineAlert(tone = AlertTone.Error, title = "Live video problem", message = state.videoError)
                Spacer(Modifier.height(8.dp))
            }
            if (state.videoNotice != null) {
                InlineAlert(tone = AlertTone.Warning, message = state.videoNotice)
                Spacer(Modifier.height(8.dp))
            }
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(16f / 9f)
                    .clip(RoundedCornerShape(8.dp))
                    .background(Color.Black)
                    .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp)),
                contentAlignment = Alignment.Center,
            ) {
                if (state.videoActive && cameraGranted) {
                    CameraPreview(
                        active = true,
                        intervalMs = state.videoFrameIntervalMs,
                        onFrame = onFrame,
                        onError = onCameraError,
                        modifier = Modifier.fillMaxSize(),
                    )
                } else {
                    Text(
                        if (state.videoActive) "Waiting for camera permission…" else "Camera preview appears after Start video and camera permission.",
                        style = MaterialTheme.typography.bodySmall,
                        color = WorkbenchColors.Muted,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.padding(16.dp),
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Frame send interval", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
                SecondaryButton(
                    text = "500 ms",
                    onClick = { onFrameInterval(500L) },
                    enabled = !state.videoActive,
                )
                SecondaryButton(
                    text = "1000 ms",
                    onClick = { onFrameInterval(1000L) },
                    enabled = !state.videoActive,
                )
            }
            Spacer(Modifier.height(10.dp))
            val summary = state.videoStreamSummary
            val latest = state.videoLatest
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                KeyValue(
                    "Stream label (PROVISIONAL)",
                    summary?.let { it.classification } ?: "—",
                    valueColor = summary?.let { classColor(it.classification) } ?: WorkbenchColors.Muted,
                )
                KeyValue(
                    "Evidence",
                    summary?.let {
                        if (it.sufficientEvidence) "${it.faceFrames} face frames in rolling window"
                        else "Collecting face-frame evidence (${it.faceFrames} of ${it.minFaceFrames})"
                    } ?: "No face-frame result yet",
                )
                KeyValue("Latest latency", latest?.latencyMs?.let { "${it.toInt()} ms" } ?: "—", mono = true)
                KeyValue("Median score", summary?.medianScore?.let { Formatters.score(it) } ?: "—", mono = true)
            }
            if (summary?.temporalAlert == true && !summary.temporalNote.isNullOrBlank()) {
                Spacer(Modifier.height(6.dp))
                InlineAlert(tone = AlertTone.Warning, title = "Temporal heuristic flag", message = summary.temporalNote)
            }
            Spacer(Modifier.height(10.dp))
            Text("ROLLING FRAME RESULTS (NEWEST FIRST, ALL PROVISIONAL)", style = KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(6.dp))
            if (state.videoRows.isEmpty()) {
                EmptyPanel(
                    title = if (state.videoActive) "Waiting for the first frame result…" else "No live video session",
                    message = if (state.videoActive) "Face the camera in good light. Each sampled frame is scored by the backend; the stream label stays INCONCLUSIVE until enough face frames are collected." else "Enable consent and press Start video. Preview and provisional frame rows appear here.",
                )
            } else {
                Box(Modifier.horizontalScroll(rememberScrollState())) {
                    Column(Modifier.widthIn(min = 680.dp)) {
                        Row(Modifier.padding(vertical = 4.dp)) {
                            HeaderCell("Time", 66.dp)
                            HeaderCell("Face", 64.dp)
                            HeaderCell("Frame class", 108.dp)
                            HeaderCell("Stream", 108.dp)
                            HeaderCell("Score", 64.dp)
                            HeaderCell("Face frames", 88.dp)
                            HeaderCell("Latency", 72.dp)
                            HeaderCell("Label", 64.dp)
                        }
                        HorizontalRule()
                        state.videoRows.take(30).forEach { row ->
                            Row(Modifier.padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                                BodyCell(Formatters.clock(row.timestampMs), 66.dp, mono = true, color = WorkbenchColors.Cyan)
                                BodyCell(if (row.faceDetected) "yes" else "no face", 64.dp, color = if (row.faceDetected) WorkbenchColors.Text else WorkbenchColors.Faint)
                                BodyCell(row.classification, 108.dp, color = classColor(row.classification))
                                BodyCell(if (row.streamSufficient) row.streamClassification ?: "—" else "collecting", 108.dp, color = if (row.streamSufficient) classColor(row.streamClassification ?: "") else WorkbenchColors.Faint)
                                BodyCell(Formatters.score(row.score), 64.dp, mono = true)
                                BodyCell("${row.faceFrames}/${row.minFaceFrames}", 88.dp, mono = true)
                                BodyCell(row.latencyMs?.let { "${it.toInt()} ms" } ?: "—", 72.dp, mono = true)
                                Box(Modifier.width(64.dp)) { StatusChip("PROV", color = WorkbenchColors.Amber) }
                            }
                            HorizontalRule()
                        }
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "A single frame and a short rolling window are not conclusive. Stream drops are shown as TERMINATED, and existing rows stay provisional.",
                    style = MaterialTheme.typography.bodySmall,
                    color = WorkbenchColors.Faint,
                )
            }
        }
    }
}

@Composable
private fun HeaderCell(text: String, width: Dp) {
    Text(text.uppercase(), style = KickerStyle, modifier = Modifier.width(width).padding(end = 8.dp))
}

@Composable
private fun BodyCell(text: String, width: Dp, mono: Boolean = false, small: Boolean = false, color: Color = WorkbenchColors.Text) {
    val style = when {
        mono && small -> MonoSmallStyle.copy(color = color)
        mono -> MonoSmallStyle.copy(color = color, fontSize = androidx.compose.ui.unit.TextUnit(12f, androidx.compose.ui.unit.TextUnitType.Sp))
        else -> MaterialTheme.typography.bodySmall.copy(color = color)
    }
    Text(text, modifier = Modifier.width(width).padding(end = 8.dp), style = style, maxLines = 1, overflow = TextOverflow.Ellipsis)
}

private fun classColor(classification: String): Color = when (classification.uppercase()) {
    "SUSPICIOUS" -> WorkbenchColors.Rose
    "GENUINE" -> WorkbenchColors.Green
    "INCONCLUSIVE" -> WorkbenchColors.Amber
    else -> WorkbenchColors.Text
}

/**
 * CameraX preview + ImageAnalysis for live sampling. Frames are compressed to
 * JPEG in memory and passed to the ViewModel; nothing is written to disk.
 */
@Composable
private fun CameraPreview(
    active: Boolean,
    intervalMs: Long,
    onFrame: (ByteArray, Long) -> Unit,
    onError: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val currentOnFrame by rememberUpdatedState(onFrame)
    val currentOnError by rememberUpdatedState(onError)
    val currentInterval by rememberUpdatedState(intervalMs)
    val previewView = remember {
        PreviewView(context).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FIT_CENTER
        }
    }
    AndroidView(factory = { previewView }, modifier = modifier)

    LaunchedEffect(active) {
        if (!active) return@LaunchedEffect
        var provider: ProcessCameraProvider? = null
        val executor = Executors.newSingleThreadExecutor()
        try {
            provider = context.awaitCameraProvider()
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(previewView.surfaceProvider) }
            val analysis = ImageAnalysis.Builder()
                .setTargetResolution(Size(640, 480))
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            val startedAt = SystemClock.elapsedRealtime()
            var lastSent = 0L
            analysis.setAnalyzer(executor) { image ->
                try {
                    val now = SystemClock.elapsedRealtime()
                    if (now - lastSent >= currentInterval) {
                        lastSent = now
                        val jpeg = CameraFrameConverter.toJpeg(image, 65)
                        if (jpeg != null) currentOnFrame(jpeg, now - startedAt)
                    }
                } catch (_: Exception) {
                    // A single frame conversion failure must not kill the analyzer.
                } finally {
                    image.close()
                }
            }
            val selector = if (provider.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA)) {
                CameraSelector.DEFAULT_FRONT_CAMERA
            } else {
                CameraSelector.DEFAULT_BACK_CAMERA
            }
            provider.bindToLifecycle(lifecycleOwner, selector, preview, analysis)
        } catch (e: Exception) {
            currentOnError("Camera could not start: ${e.message ?: e.javaClass.simpleName}")
        }
        try {
            awaitCancellation()
        } finally {
            try {
                provider?.unbindAll()
            } catch (_: Exception) {
                // ignore
            }
            executor.shutdownNow()
        }
    }
}

private suspend fun Context.awaitCameraProvider(): ProcessCameraProvider = suspendCancellableCoroutine { continuation ->
    val future = ProcessCameraProvider.getInstance(this)
    future.addListener(
        {
            try {
                continuation.resume(future.get())
            } catch (e: Exception) {
                continuation.resumeWithException(e)
            }
        },
        ContextCompat.getMainExecutor(this),
    )
}

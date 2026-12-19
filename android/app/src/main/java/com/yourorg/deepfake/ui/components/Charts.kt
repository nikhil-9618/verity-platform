package com.yourorg.deepfake.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp
import com.yourorg.deepfake.domain.model.SpectrogramData
import com.yourorg.deepfake.domain.model.VideoFrameResult
import com.yourorg.deepfake.domain.model.WaveBucket
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import kotlin.math.max
import kotlin.math.min

@Composable
fun WaveformCanvas(
    buckets: List<WaveBucket>,
    durationSeconds: Double?,
    modifier: Modifier = Modifier,
    playheadSeconds: Double? = null,
) {
    Column(modifier = modifier.fillMaxWidth()) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(120.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(WorkbenchColors.Ink950)
                .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp)),
        ) {
            Canvas(Modifier.fillMaxWidth().height(120.dp)) {
                val midY = size.height / 2f
                drawLine(WorkbenchColors.Border, Offset(0f, midY), Offset(size.width, midY), strokeWidth = 1f)
                if (buckets.isEmpty()) return@Canvas
                val maxAbs = max(0.01f, buckets.maxOf { max(kotlin.math.abs(it.min), kotlin.math.abs(it.max)).toFloat() })
                val step = size.width / buckets.size
                val barWidth = max(1.5f, step * 0.72f)
                buckets.forEachIndexed { index, bucket ->
                    val x = index * step + step / 2f
                    val top = midY - (bucket.max.toFloat() / maxAbs) * (midY - 6f)
                    val bottom = midY - (bucket.min.toFloat() / maxAbs) * (midY - 6f)
                    drawLine(
                        color = WorkbenchColors.Cyan.copy(alpha = 0.85f),
                        start = Offset(x, min(top, bottom)),
                        end = Offset(x, max(top, bottom)),
                        strokeWidth = barWidth,
                        cap = StrokeCap.Round,
                    )
                }
                if (playheadSeconds != null && durationSeconds != null && durationSeconds > 0) {
                    val x = (playheadSeconds / durationSeconds).coerceIn(0.0, 1.0).toFloat() * size.width
                    drawLine(WorkbenchColors.Amber, Offset(x, 0f), Offset(x, size.height), strokeWidth = 2.5f)
                }
            }
        }
        Spacer(Modifier.height(4.dp))
        TimeRuler(durationSeconds ?: buckets.lastOrNull()?.t ?: 0.0)
    }
}

@Composable
fun TimeRuler(durationSeconds: Double, modifier: Modifier = Modifier) {
    val marks = 5
    Row(modifier = modifier.fillMaxWidth(), horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween) {
        repeat(marks) { index ->
            val value = durationSeconds * index / (marks - 1).coerceAtLeast(1)
            Text(
                text = if (value >= 60) "${(value / 60).toInt()}:${"%02d".format((value % 60).toInt())}" else "%.1fs".format(value),
                style = MonoSmallStyle,
                color = WorkbenchColors.Faint,
            )
        }
    }
}

@Composable
fun SpectrogramCanvas(data: SpectrogramData, modifier: Modifier = Modifier) {
    Column(modifier = modifier.fillMaxWidth()) {
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(150.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(WorkbenchColors.Ink950)
                .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp)),
        ) {
            if (data.values.isEmpty()) return@Canvas
            val rows = data.values.size
            val cols = max(1, data.values.firstOrNull()?.size ?: 1)
            val cellW = size.width / cols
            val cellH = size.height / rows
            for (r in 0 until rows) {
                val row = data.values[r]
                for (c in 0 until cols) {
                    val v = row.getOrNull(c)?.coerceIn(0f, 1f) ?: 0f
                    // Low energy dark blue, mid energy teal, high energy warm yellow.
                    val color = when {
                        v < 0.5f -> lerpColor(Color(0xFF0B1220), Color(0xFF0E7490), v * 2f)
                        v < 0.8f -> lerpColor(Color(0xFF0E7490), Color(0xFF22D3EE), (v - 0.5f) / 0.3f)
                        else -> lerpColor(Color(0xFF22D3EE), Color(0xFFFDE68A), (v - 0.8f) / 0.2f)
                    }
                    // Row 0 is the lowest Mel band in torchaudio; draw it at the bottom.
                    drawRect(color = color, topLeft = Offset(c * cellW, size.height - (r + 1) * cellH), size = Size(cellW + 0.5f, cellH + 0.5f))
                }
            }
        }
        Spacer(Modifier.height(4.dp))
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = androidx.compose.foundation.layout.Arrangement.SpaceBetween) {
            Text("low freq", style = MonoSmallStyle, color = WorkbenchColors.Faint)
            Text("${data.melBins} Mel bands · dB ${"%.1f".format(data.dbMin)} to ${"%.1f".format(data.dbMax)}", style = MonoSmallStyle, color = WorkbenchColors.Faint)
            Text("high freq", style = MonoSmallStyle, color = WorkbenchColors.Faint)
        }
    }
}

private fun lerpColor(a: Color, b: Color, t: Float): Color {
    val f = t.coerceIn(0f, 1f)
    return Color(
        red = a.red + (b.red - a.red) * f,
        green = a.green + (b.green - a.green) * f,
        blue = a.blue + (b.blue - a.blue) * f,
        alpha = 1f,
    )
}

/** Frame score bars with threshold lines and a tappable playhead marker. */
@Composable
fun FrameTimelineChart(
    timeline: List<VideoFrameResult>,
    thresholdLow: Double,
    thresholdHigh: Double,
    modifier: Modifier = Modifier,
    currentTimeSeconds: Double? = null,
    onSeekFraction: ((Float) -> Unit)? = null,
) {
    val duration = max(0.1, timeline.maxOfOrNull { it.timestampSeconds } ?: 0.1)
    Column(modifier = modifier.fillMaxWidth()) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(140.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(WorkbenchColors.Ink950)
                .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp)),
        ) {
            Canvas(
                Modifier
                    .fillMaxWidth()
                    .height(140.dp)
                    .then(
                        if (onSeekFraction != null) {
                            Modifier.pointerInput(Unit) {
                                detectTapGestures { offset ->
                                    onSeekFraction((offset.x / size.width.toFloat()).coerceIn(0f, 1f))
                                }
                            }
                        } else {
                            Modifier
                        }
                    ),
            ) {
                val topPad = 12.dp.toPx()
                val bottomPad = 14.dp.toPx()
                val chartHeight = size.height - topPad - bottomPad
                fun yFor(score: Double): Float = topPad + (1f - score.coerceIn(0.0, 1.0).toFloat()) * chartHeight
                // Threshold lines.
                drawLine(WorkbenchColors.Amber.copy(alpha = 0.65f), Offset(0f, yFor(thresholdLow)), Offset(size.width, yFor(thresholdLow)), strokeWidth = 1f)
                drawLine(WorkbenchColors.Rose.copy(alpha = 0.75f), Offset(0f, yFor(thresholdHigh)), Offset(size.width, yFor(thresholdHigh)), strokeWidth = 1f)
                if (timeline.isEmpty()) return@Canvas
                val slot = size.width / timeline.size
                val barW = max(2f, slot * 0.68f)
                timeline.forEachIndexed { index, frame ->
                    val score = frame.score ?: return@forEachIndexed
                    val x = index * slot + slot / 2f
                    val y = yFor(score)
                    val color = when (frame.classification.uppercase()) {
                        "SUSPICIOUS" -> WorkbenchColors.RoseDeep
                        "GENUINE" -> WorkbenchColors.GreenDeep
                        else -> WorkbenchColors.Amber
                    }
                    drawLine(color, Offset(x, topPad + chartHeight), Offset(x, y), strokeWidth = barW, cap = StrokeCap.Round)
                    if (!frame.faceDetected) {
                        drawCircle(WorkbenchColors.Faint, radius = 2f, center = Offset(x, topPad + chartHeight))
                    }
                }
                if (currentTimeSeconds != null) {
                    val x = ((currentTimeSeconds / duration).coerceIn(0.0, 1.0)).toFloat() * size.width
                    drawLine(WorkbenchColors.Cyan, Offset(x, 0f), Offset(x, size.height), strokeWidth = 2f)
                }
            }
        }
        Spacer(Modifier.height(4.dp))
        TimeRuler(duration)
    }
}

/** Rolling audio waveform for the live monitor. */
@Composable
fun LiveWaveformCanvas(levels: List<Float>, modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(96.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(WorkbenchColors.Ink950)
            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp)),
    ) {
        Canvas(Modifier.fillMaxWidth().height(96.dp)) {
            val midY = size.height / 2f
            drawLine(WorkbenchColors.Border, Offset(0f, midY), Offset(size.width, midY), strokeWidth = 1f)
            if (levels.isEmpty()) return@Canvas
            val visible = levels.takeLast(160)
            val step = size.width / 160f
            val path = Path()
            visible.forEachIndexed { index, level ->
                val x = index * step
                val amplitude = level.coerceIn(0f, 1f) * (midY - 6f)
                path.moveTo(x, midY - amplitude)
                path.lineTo(x, midY + amplitude)
            }
            drawPath(path, WorkbenchColors.Cyan, style = Stroke(width = max(1.4f, step * 0.55f), cap = StrokeCap.Round))
            if (visible.size < 160) {
                for (index in visible.size until 160) {
                    val x = index * step
                    drawLine(WorkbenchColors.Border, Offset(x, midY - 2f), Offset(x, midY + 2f), strokeWidth = 1f)
                }
            }
        }
    }
}

@Composable
fun MeterRow(label: String, value: String, modifier: Modifier = Modifier, color: Color = WorkbenchColors.Text) {
    Row(modifier = modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Text(label, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted, modifier = Modifier.width(150.dp))
        Text(value, style = MaterialTheme.typography.bodySmall, color = color)
    }
}

@Composable
fun ChartLegend(modifier: Modifier = Modifier) {
    Row(modifier = modifier.fillMaxWidth(), horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(14.dp)) {
        LegendDot("Genuine", WorkbenchColors.Green)
        LegendDot("Inconclusive", WorkbenchColors.Amber)
        LegendDot("Suspicious", WorkbenchColors.Rose)
    }
}

@Composable
private fun LegendDot(label: String, color: Color) {
    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        Box(Modifier.width(8.dp).height(8.dp).clip(RoundedCornerShape(2.dp)).background(color))
        Spacer(Modifier.width(5.dp))
        Text(label.uppercase(), style = MonoSmallStyle, color = WorkbenchColors.Faint)
    }
}

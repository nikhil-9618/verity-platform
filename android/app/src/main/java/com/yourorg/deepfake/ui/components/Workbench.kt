package com.yourorg.deepfake.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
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
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors

enum class AlertTone { Error, Warning, Info, Success }

@Composable
fun ScreenHeader(
    kicker: String,
    title: String,
    description: String? = null,
    modifier: Modifier = Modifier,
    actions: (@Composable () -> Unit)? = null,
) {
    Row(
        modifier = modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.Bottom,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(kicker.uppercase(), style = KickerStyle, color = WorkbenchColors.Cyan)
            Spacer(Modifier.height(4.dp))
            Text(title, style = MaterialTheme.typography.headlineMedium, color = WorkbenchColors.TextStrong)
            if (!description.isNullOrBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(description, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            }
        }
        if (actions != null) {
            Spacer(Modifier.width(12.dp))
            actions()
        }
    }
}

@Composable
fun WorkbenchCard(
    modifier: Modifier = Modifier,
    padding: Int = 0,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier,
        color = WorkbenchColors.Panel.copy(alpha = 0.72f),
        shape = RoundedCornerShape(10.dp),
        border = BorderStroke(1.dp, WorkbenchColors.Border),
    ) {
        Column(modifier = Modifier.padding(padding.dp), content = content)
    }
}

@Composable
fun SectionHeader(
    kicker: String,
    title: String,
    modifier: Modifier = Modifier,
    description: String? = null,
    trailing: (@Composable RowScope.() -> Unit)? = null,
) {
    Column(modifier = modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(kicker.uppercase(), style = KickerStyle)
                Spacer(Modifier.height(2.dp))
                Text(title, style = MaterialTheme.typography.titleMedium, color = WorkbenchColors.TextStrong)
            }
            if (trailing != null) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically, content = trailing)
            }
        }
        if (!description.isNullOrBlank()) {
            Spacer(Modifier.height(4.dp))
            Text(description, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
        }
        Spacer(Modifier.height(10.dp))
        Box(Modifier.fillMaxWidth().height(1.dp).background(WorkbenchColors.Border))
    }
}

@Composable
fun InlineAlert(
    tone: AlertTone,
    message: String? = null,
    modifier: Modifier = Modifier,
    title: String? = null,
    content: (@Composable ColumnScope.() -> Unit)? = null,
) {
    val (accent, background) = when (tone) {
        AlertTone.Error -> WorkbenchColors.Rose to Color(0x1AFB7185)
        AlertTone.Warning -> WorkbenchColors.Amber to Color(0x1AF59E0B)
        AlertTone.Info -> WorkbenchColors.Cyan to Color(0x1422D3EE)
        AlertTone.Success -> WorkbenchColors.Green to Color(0x1A34D399)
    }
    Surface(
        modifier = modifier.fillMaxWidth(),
        color = background,
        shape = RoundedCornerShape(8.dp),
        border = BorderStroke(1.dp, accent.copy(alpha = 0.38f)),
    ) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 10.dp)) {
            if (!title.isNullOrBlank()) {
                Text(title, style = MaterialTheme.typography.titleSmall, color = accent)
                if (message != null || content != null) Spacer(Modifier.height(4.dp))
            }
            if (message != null) {
                Text(message, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Text)
            }
            content?.invoke(this)
        }
    }
}

@Composable
fun StatusChip(text: String, modifier: Modifier = Modifier, color: Color = WorkbenchColors.Cyan) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(4.dp))
            .border(1.dp, color.copy(alpha = 0.45f), RoundedCornerShape(4.dp))
            .background(color.copy(alpha = 0.10f))
            .padding(horizontal = 7.dp, vertical = 2.dp),
    ) {
        Text(
            text.uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = color,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
fun ProvisionalChip(modifier: Modifier = Modifier) {
    StatusChip(text = "PROVISIONAL", modifier = modifier, color = WorkbenchColors.Amber)
}

@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    loading: Boolean = false,
    icon: ImageVector? = null,
) {
    Button(
        onClick = onClick,
        modifier = modifier,
        enabled = enabled && !loading,
        shape = RoundedCornerShape(8.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = WorkbenchColors.Cyan,
            contentColor = Color(0xFF04131A),
            disabledContainerColor = WorkbenchColors.BorderStrong.copy(alpha = 0.5f),
            disabledContentColor = WorkbenchColors.Faint,
        ),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 14.dp, vertical = 10.dp),
    ) {
        if (loading) {
            CircularProgressIndicator(modifier = Modifier.size(14.dp), strokeWidth = 2.dp, color = Color(0xFF04131A))
            Spacer(Modifier.width(8.dp))
        } else if (icon != null) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge, maxLines = 1)
    }
}

@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    icon: ImageVector? = null,
    danger: Boolean = false,
) {
    val border = if (danger) WorkbenchColors.Rose.copy(alpha = 0.45f) else WorkbenchColors.BorderStrong
    val content = if (danger) WorkbenchColors.Rose else WorkbenchColors.Text
    OutlinedButton(
        onClick = onClick,
        modifier = modifier,
        enabled = enabled,
        shape = RoundedCornerShape(8.dp),
        border = BorderStroke(1.dp, border),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = content),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 12.dp, vertical = 8.dp),
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(15.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge, maxLines = 1)
    }
}

@Composable
fun WorkbenchTextField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    error: String? = null,
    placeholder: String? = null,
    enabled: Boolean = true,
    singleLine: Boolean = true,
    minLines: Int = 1,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    visualTransformation: VisualTransformation = VisualTransformation.None,
    supportingText: String? = null,
) {
    Column(modifier = modifier) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Muted)
        Spacer(Modifier.height(4.dp))
        OutlinedTextField(
            value = value,
            onValueChange = onValueChange,
            modifier = Modifier.fillMaxWidth(),
            enabled = enabled,
            isError = error != null,
            singleLine = singleLine,
            minLines = if (singleLine) 1 else minLines,
            placeholder = placeholder?.let { { Text(it, color = WorkbenchColors.Faint, style = MaterialTheme.typography.bodySmall) } },
            keyboardOptions = keyboardOptions,
            visualTransformation = visualTransformation,
            textStyle = MaterialTheme.typography.bodyMedium,
            shape = RoundedCornerShape(8.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = WorkbenchColors.Cyan,
                unfocusedBorderColor = WorkbenchColors.BorderStrong,
                focusedContainerColor = WorkbenchColors.Ink950,
                unfocusedContainerColor = WorkbenchColors.Ink950,
                disabledContainerColor = WorkbenchColors.Ink950.copy(alpha = 0.6f),
                errorBorderColor = WorkbenchColors.Rose,
                cursorColor = WorkbenchColors.Cyan,
                focusedTextColor = WorkbenchColors.TextStrong,
                unfocusedTextColor = WorkbenchColors.Text,
            ),
        )
        if (error != null) {
            Spacer(Modifier.height(3.dp))
            Text(error, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Rose)
        } else if (!supportingText.isNullOrBlank()) {
            Spacer(Modifier.height(3.dp))
            Text(supportingText, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Faint)
        }
    }
}

@Composable
fun KeyValue(label: String, value: String, modifier: Modifier = Modifier, mono: Boolean = false, valueColor: Color = WorkbenchColors.Text) {
    Column(modifier = modifier) {
        Text(label.uppercase(), style = KickerStyle)
        Spacer(Modifier.height(2.dp))
        Text(
            value,
            style = if (mono) MonoStyle.copy(color = valueColor) else MaterialTheme.typography.bodyMedium.copy(color = valueColor),
        )
    }
}

@Composable
fun EmptyPanel(title: String, message: String, modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(8.dp))
            .background(WorkbenchColors.Ink950.copy(alpha = 0.35f))
            .padding(horizontal = 16.dp, vertical = 22.dp),
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.fillMaxWidth()) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = WorkbenchColors.Text)
            Spacer(Modifier.height(4.dp))
            Text(message, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
        }
    }
}

@Composable
fun LoadingRow(label: String, modifier: Modifier = Modifier) {
    Row(modifier = modifier.fillMaxWidth().padding(vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp, color = WorkbenchColors.Cyan)
        Spacer(Modifier.width(10.dp))
        Text(label, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
    }
}

@Composable
fun HorizontalRule(modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().height(1.dp).background(WorkbenchColors.Border))
}

@Composable
fun CollapsibleSection(
    title: String,
    modifier: Modifier = Modifier,
    initiallyExpanded: Boolean = false,
    content: @Composable () -> Unit,
) {
    var expanded by rememberSaveable { mutableStateOf(initiallyExpanded) }
    Column(modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(6.dp))
                .clickable { expanded = !expanded }
                .padding(vertical = 8.dp, horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(title, style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Text)
            Text(if (expanded) "Hide" else "Show", style = MaterialTheme.typography.labelMedium, color = WorkbenchColors.Cyan)
        }
        if (expanded) {
            Spacer(Modifier.height(4.dp))
            content()
        }
    }
}

@Composable
fun TextLink(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, color: Color = WorkbenchColors.Cyan) {
    Text(
        text,
        modifier = modifier.clip(RoundedCornerShape(4.dp)).clickable(onClick = onClick).padding(vertical = 4.dp, horizontal = 2.dp),
        color = color,
        style = MaterialTheme.typography.labelMedium,
        fontWeight = FontWeight.SemiBold,
    )
}

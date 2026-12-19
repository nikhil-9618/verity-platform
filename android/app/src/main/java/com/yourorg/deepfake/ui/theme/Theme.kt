package com.yourorg.deepfake.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

object WorkbenchColors {
    val Ink950 = Color(0xFF070B12)
    val Ink900 = Color(0xFF0B1220)
    val Panel = Color(0xFF0F172A)
    val PanelSoft = Color(0xFF111C31)
    val Border = Color(0xFF1E293B)
    val BorderStrong = Color(0xFF334155)
    val Text = Color(0xFFE2E8F0)
    val TextStrong = Color(0xFFF8FAFC)
    val Muted = Color(0xFF94A3B8)
    val Faint = Color(0xFF64748B)
    val Cyan = Color(0xFF22D3EE)
    val CyanSoft = Color(0xFF67E8F9)
    val Green = Color(0xFF34D399)
    val GreenDeep = Color(0xFF059669)
    val Amber = Color(0xFFF59E0B)
    val Rose = Color(0xFFFB7185)
    val RoseDeep = Color(0xFFE11D48)
    val Violet = Color(0xFFA78BFA)
}

private val WorkbenchScheme = darkColorScheme(
    primary = WorkbenchColors.Cyan,
    onPrimary = Color(0xFF04131A),
    primaryContainer = Color(0xFF0E3A47),
    onPrimaryContainer = Color(0xFFCFFAFE),
    secondary = WorkbenchColors.CyanSoft,
    onSecondary = Color(0xFF04131A),
    background = WorkbenchColors.Ink950,
    onBackground = WorkbenchColors.Text,
    surface = WorkbenchColors.Ink900,
    onSurface = WorkbenchColors.Text,
    surfaceVariant = WorkbenchColors.Panel,
    onSurfaceVariant = WorkbenchColors.Muted,
    outline = WorkbenchColors.BorderStrong,
    outlineVariant = WorkbenchColors.Border,
    error = WorkbenchColors.Rose,
    onError = Color(0xFF2A050D),
    errorContainer = Color(0xFF3B0D18),
    onErrorContainer = Color(0xFFFFE4E6),
    tertiary = WorkbenchColors.Green,
    onTertiary = Color(0xFF052018),
)

private val WorkbenchTypography = Typography(
    displayLarge = TextStyle(fontSize = 30.sp, lineHeight = 36.sp, fontWeight = FontWeight.SemiBold),
    headlineMedium = TextStyle(fontSize = 22.sp, lineHeight = 28.sp, fontWeight = FontWeight.SemiBold),
    titleLarge = TextStyle(fontSize = 18.sp, lineHeight = 24.sp, fontWeight = FontWeight.SemiBold),
    titleMedium = TextStyle(fontSize = 15.sp, lineHeight = 20.sp, fontWeight = FontWeight.SemiBold),
    titleSmall = TextStyle(fontSize = 13.sp, lineHeight = 18.sp, fontWeight = FontWeight.SemiBold),
    bodyLarge = TextStyle(fontSize = 14.sp, lineHeight = 20.sp),
    bodyMedium = TextStyle(fontSize = 13.sp, lineHeight = 19.sp),
    bodySmall = TextStyle(fontSize = 12.sp, lineHeight = 17.sp),
    labelLarge = TextStyle(fontSize = 13.sp, lineHeight = 18.sp, fontWeight = FontWeight.SemiBold),
    labelMedium = TextStyle(fontSize = 11.sp, lineHeight = 15.sp, fontWeight = FontWeight.Medium),
    labelSmall = TextStyle(fontSize = 10.sp, lineHeight = 14.sp, fontWeight = FontWeight.Medium, letterSpacing = 0.8.sp),
)

val MonoStyle = TextStyle(fontFamily = FontFamily.Monospace, fontSize = 12.sp, lineHeight = 17.sp)
val MonoSmallStyle = TextStyle(fontFamily = FontFamily.Monospace, fontSize = 10.sp, lineHeight = 14.sp)
val KickerStyle = TextStyle(
    fontSize = 10.sp,
    lineHeight = 14.sp,
    fontWeight = FontWeight.SemiBold,
    letterSpacing = 1.1.sp,
    color = WorkbenchColors.Faint,
)

@Composable
fun DeepfakeTheme(content: @Composable () -> Unit) {
    @Suppress("UNUSED_VARIABLE")
    val dark = isSystemInDarkTheme()
    MaterialTheme(
        colorScheme = WorkbenchScheme,
        typography = WorkbenchTypography,
        content = content,
    )
}

package com.yourorg.deepfake.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.yourorg.deepfake.ui.audio.AudioScreen
import com.yourorg.deepfake.ui.auth.AuthScreen
import com.yourorg.deepfake.ui.auth.AuthUiState
import com.yourorg.deepfake.ui.auth.AuthViewModel
import com.yourorg.deepfake.ui.components.EmptyPanel
import com.yourorg.deepfake.ui.components.LoadingRow
import com.yourorg.deepfake.ui.dashboard.DashboardScreen
import com.yourorg.deepfake.ui.realtime.RealtimeScreen
import com.yourorg.deepfake.ui.reports.ReportsScreen
import com.yourorg.deepfake.ui.settings.SettingsScreen
import com.yourorg.deepfake.ui.theme.DeepfakeTheme
import com.yourorg.deepfake.ui.theme.KickerStyle
import com.yourorg.deepfake.ui.theme.MonoSmallStyle
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import com.yourorg.deepfake.ui.verification.VerificationScreen
import com.yourorg.deepfake.ui.video.VideoScreen
import kotlinx.coroutines.launch

object Routes {
    const val DASHBOARD = "dashboard"
    const val AUDIO = "audio?analysisId={analysisId}"
    const val VIDEO = "video?analysisId={analysisId}"
    const val VERIFICATION = "verification?sessionId={sessionId}"
    const val REALTIME = "realtime"
    const val REPORTS = "reports?reportId={reportId}"
    const val SETTINGS = "settings"

    fun audio(analysisId: Long? = null): String = if (analysisId == null) "audio" else "audio?analysisId=$analysisId"
    fun video(analysisId: Long? = null): String = if (analysisId == null) "video" else "video?analysisId=$analysisId"
    fun verification(sessionId: Long? = null): String = if (sessionId == null) "verification" else "verification?sessionId=$sessionId"
    fun reports(reportId: String? = null): String = if (reportId.isNullOrBlank()) "reports" else "reports?reportId=${android.net.Uri.encode(reportId)}"
}

private data class Destination(val base: String, val route: String, val label: String, val hint: String)

private val DESTINATIONS = listOf(
    Destination("dashboard", Routes.DASHBOARD, "Dashboard", "Summary, recent jobs, model status"),
    Destination("audio", Routes.audio(), "Audio Analyzer", "Upload audio and read audio-only findings"),
    Destination("video", Routes.video(), "Video Analyzer", "Upload video and read video-only findings"),
    Destination("verification", Routes.verification(), "Communication Verification", "Trusted callback, challenge, registered identity"),
    Destination("realtime", Routes.REALTIME, "Real-Time Monitor", "Provisional live audio and video"),
    Destination("reports", Routes.reports(), "Reports", "Separate sections and PDF share"),
    Destination("settings", Routes.SETTINGS, "Settings", "Account, privacy, model performance"),
)

/**
 * Root of the app. Authentication gates the whole workbench. The drawer and
 * top bar wrap the seven-screen workbench; routes only expose those screens.
 */
@Composable
fun AppRoot() {
    val authViewModel: AuthViewModel = hiltViewModel()
    val authState by authViewModel.uiState.collectAsStateWithLifecycle()

    DeepfakeTheme {
        Surface(modifier = Modifier.fillMaxSize(), color = WorkbenchColors.Ink950) {
            when (val state = authState) {
                AuthUiState.Checking -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    LoadingRow("Restoring your session…")
                }
                is AuthUiState.Unauthenticated -> AuthScreen(viewModel = authViewModel, notice = state.notice)
                is AuthUiState.Authenticated -> WorkbenchShell(
                    userEmail = state.user.loginCode ?: state.user.email,
                    onSignOut = { authViewModel.signOut() },
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun WorkbenchShell(
    userEmail: String?,
    onSignOut: () -> Unit,
    navController: NavHostController = rememberNavController(),
) {
    val drawerState = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentBase = backStackEntry?.destination?.route?.substringBefore("?") ?: Routes.DASHBOARD
    val currentDestination = DESTINATIONS.firstOrNull { it.base == currentBase }

    fun openTopLevel(destination: Destination) {
        navController.navigate(destination.route) {
            popUpTo(Routes.DASHBOARD) { inclusive = destination.base == "dashboard" }
            launchSingleTop = true
        }
    }

    ModalNavigationDrawer(
        drawerState = drawerState,
        drawerContent = {
            ModalDrawerSheet(
                drawerContainerColor = WorkbenchColors.Ink900,
            ) {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 16.dp)) {
                    Text("DEEPFAKE VERIFICATION", style = KickerStyle, color = WorkbenchColors.Cyan, modifier = Modifier.padding(horizontal = 8.dp))
                    Spacer(Modifier.height(4.dp))
                    Text("Workbench", style = MaterialTheme.typography.titleLarge, color = WorkbenchColors.TextStrong, modifier = Modifier.padding(horizontal = 8.dp))
                    Spacer(Modifier.height(14.dp))
                    DESTINATIONS.forEach { destination ->
                        val selected = currentBase == destination.base
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(8.dp))
                                .background(if (selected) WorkbenchColors.Cyan.copy(alpha = 0.12f) else Color.Transparent)
                                .clickable {
                                    scope.launch { drawerState.close() }
                                    if (!selected) openTopLevel(destination)
                                }
                                .padding(horizontal = 10.dp, vertical = 9.dp),
                        ) {
                            Text(
                                destination.label,
                                style = MaterialTheme.typography.titleSmall,
                                color = if (selected) WorkbenchColors.Cyan else WorkbenchColors.Text,
                            )
                            Text(destination.hint, style = MaterialTheme.typography.bodySmall, color = WorkbenchColors.Faint)
                        }
                        Spacer(Modifier.height(3.dp))
                    }
                    Spacer(Modifier.height(12.dp))
                    Text(
                        "Audio and video findings stay separate. Detection is not identity proof.",
                        style = MaterialTheme.typography.bodySmall,
                        color = WorkbenchColors.Faint,
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        userEmail ?: "Signed in",
                        style = MonoSmallStyle,
                        color = WorkbenchColors.Muted,
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                }
            }
        },
    ) {
        Scaffold(
            containerColor = WorkbenchColors.Ink950,
            topBar = {
                TopAppBar(
                    title = {
                        Text(
                            currentDestination?.label ?: "Deepfake Verification",
                            style = MaterialTheme.typography.titleMedium,
                            color = WorkbenchColors.TextStrong,
                        )
                    },
                    navigationIcon = {
                        IconButton(onClick = { scope.launch { if (drawerState.isClosed) drawerState.open() else drawerState.close() } }) {
                            Icon(Icons.Default.Menu, contentDescription = "Open navigation", tint = WorkbenchColors.Text)
                        }
                    },
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = WorkbenchColors.Ink900,
                        titleContentColor = WorkbenchColors.TextStrong,
                        navigationIconContentColor = WorkbenchColors.Text,
                        actionIconContentColor = WorkbenchColors.Text,
                    ),
                )
            },
        ) { padding ->
            NavHost(
                navController = navController,
                startDestination = Routes.DASHBOARD,
                modifier = Modifier.fillMaxSize().padding(padding),
            ) {
                composable(Routes.DASHBOARD) {
                    DashboardScreen(
                        onOpenJob = { mediaType, analysisId ->
                            navController.navigate(if (mediaType.equals("AUDIO", ignoreCase = true)) Routes.audio(analysisId) else Routes.video(analysisId))
                        },
                        onOpenSettings = { navController.navigate(Routes.SETTINGS) { launchSingleTop = true } },
                    )
                }
                composable(
                    route = Routes.AUDIO,
                    arguments = listOf(navArgument("analysisId") { type = NavType.LongType; defaultValue = -1L }),
                ) {
                    AudioScreen(
                        onOpenReport = { reportId -> navController.navigate(Routes.reports(reportId)) },
                    )
                }
                composable(
                    route = Routes.VIDEO,
                    arguments = listOf(navArgument("analysisId") { type = NavType.LongType; defaultValue = -1L }),
                ) {
                    VideoScreen(
                        onOpenReport = { reportId -> navController.navigate(Routes.reports(reportId)) },
                    )
                }
                composable(
                    route = Routes.VERIFICATION,
                    arguments = listOf(navArgument("sessionId") { type = NavType.LongType; defaultValue = -1L }),
                ) {
                    VerificationScreen(
                        onOpenJob = { mediaType, analysisId ->
                            navController.navigate(if (mediaType.equals("AUDIO", ignoreCase = true)) Routes.audio(analysisId) else Routes.video(analysisId))
                        },
                        onOpenReport = { reportId -> navController.navigate(Routes.reports(reportId)) },
                    )
                }
                composable(Routes.REALTIME) {
                    RealtimeScreen()
                }
                composable(
                    route = Routes.REPORTS,
                    arguments = listOf(navArgument("reportId") { type = NavType.StringType; defaultValue = "" }),
                ) {
                    ReportsScreen()
                }
                composable(Routes.SETTINGS) {
                    SettingsScreen(
                        userEmail = userEmail,
                        onSignOut = {
                            onSignOut()
                        },
                    )
                }
                // Any unknown route falls back to an honest empty state; no fabricated screens.
                composable("{unknown}") {
                    Box(Modifier.fillMaxSize().padding(16.dp), contentAlignment = Alignment.Center) {
                        EmptyPanel("Screen not found", "Use the drawer to open one of the seven workbench screens.")
                    }
                }
            }
        }
    }
}

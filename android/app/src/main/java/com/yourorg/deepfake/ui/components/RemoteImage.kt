package com.yourorg.deepfake.ui.components

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.yourorg.deepfake.data.repository.RemoteImageLoader
import com.yourorg.deepfake.ui.theme.WorkbenchColors
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent

@EntryPoint
@InstallIn(SingletonComponent::class)
interface ImageLoaderEntryPoint {
    fun remoteImageLoader(): RemoteImageLoader
}

private data class ImageState(val bitmap: Bitmap? = null, val loading: Boolean = true, val failed: Boolean = false)

/**
 * Loads a private evidence image through the authenticated client. It never
 * shows a raw backend storage URL. A missing artifact renders an inline failure.
 */
@Composable
fun RemoteImage(url: String?, contentDescription: String?, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val loader = remember(context) {
        EntryPointAccessors.fromApplication(context.applicationContext, ImageLoaderEntryPoint::class.java).remoteImageLoader()
    }
    val state by produceState(ImageState(loading = url != null), key1 = url) {
        if (url.isNullOrBlank()) {
            value = ImageState(loading = false, failed = true)
            return@produceState
        }
        value = ImageState(loading = true)
        val bitmap = loader.load(url)
        value = if (bitmap != null) ImageState(bitmap = bitmap, loading = false) else ImageState(loading = false, failed = true)
    }
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .background(WorkbenchColors.Ink950)
            .border(1.dp, WorkbenchColors.Border, RoundedCornerShape(6.dp)),
        contentAlignment = Alignment.Center,
    ) {
        when {
            state.bitmap != null -> Image(
                bitmap = state.bitmap!!.asImageBitmap(),
                contentDescription = contentDescription,
                modifier = Modifier.fillMaxWidth(),
                contentScale = ContentScale.Fit,
            )
            state.loading -> Text("Loading image…", style = androidx.compose.material3.MaterialTheme.typography.bodySmall, color = WorkbenchColors.Muted)
            else -> Text("Image unavailable", style = androidx.compose.material3.MaterialTheme.typography.bodySmall, color = WorkbenchColors.Rose)
        }
    }
}


package com.yourorg.deepfake.data.repository

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.yourorg.deepfake.data.api.absoluteApiUrl
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import javax.inject.Inject
import javax.inject.Singleton

/** Loads private evidence images with the authenticated OkHttp client. */
@Singleton
class RemoteImageLoader @Inject constructor(private val client: OkHttpClient) {
    suspend fun load(url: String): Bitmap? = withContext(Dispatchers.IO) {
        try {
            val request = Request.Builder().url(absoluteApiUrl(url)).get().build()
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) return@withContext null
                val bytes = response.body?.bytes() ?: return@withContext null
                if (bytes.size > 12 * 1024 * 1024) return@withContext null
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            }
        } catch (_: Exception) {
            null
        }
    }
}

package com.yourorg.deepfake.data.api

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.yourorg.deepfake.BuildConfig
import com.yourorg.deepfake.data.local.TokenStore
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import okhttp3.Authenticator
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.Route
import java.util.concurrent.TimeUnit

/** Emits when refresh fails or a token is revoked; the UI returns to Login. */
class SessionEvents {
    private val _expired = MutableSharedFlow<String>(extraBufferCapacity = 2)
    val expired = _expired.asSharedFlow()

    fun notifyExpired(reason: String = "Your session expired. Sign in again.") {
        _expired.tryEmit(reason)
    }
}

class AuthInterceptor(private val tokenStore: TokenStore) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val original = chain.request()
        val path = original.url.encodedPath
        val skip = path.endsWith("/auth/code-login") ||
            path.endsWith("/auth/code-register") ||
            path.endsWith("/auth/refresh") ||
            path.endsWith("/auth/logout")
        if (skip || original.header("Authorization") != null) return chain.proceed(original)
        val token = tokenStore.accessToken
        if (token.isNullOrBlank()) return chain.proceed(original)
        val authorized = original.newBuilder().header("Authorization", "Bearer $token").build()
        return chain.proceed(authorized)
    }
}

/**
 * Persists the backend refresh cookie in EncryptedSharedPreferences. Login does
 * not return the refresh token in the JSON body; it is only sent as an
 * HttpOnly cookie, so the jar must keep it across process restarts.
 */
class EncryptedCookieJar(context: Context) : CookieJar {
    private val prefs: SharedPreferences = EncryptedSharedPreferences.create(
        context,
        "deepfake_cookies",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )

    private fun key(cookie: Cookie): String = "${cookie.name}|${cookie.domain}|${cookie.path}"

    @Synchronized
    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        if (cookies.isEmpty()) return
        val editor = prefs.edit()
        cookies.forEach { editor.putString(key(it), it.toString()) }
        editor.apply()
    }

    @Synchronized
    override fun loadForRequest(url: HttpUrl): List<Cookie> {
        val now = System.currentTimeMillis()
        val result = mutableListOf<Cookie>()
        val expired = mutableListOf<String>()
        prefs.all.forEach { (k, value) ->
            val cookie = (value as? String)?.let { Cookie.parse(url, it) }
            if (cookie == null || cookie.expiresAt < now) {
                expired += k
            } else if (cookie.matches(url)) {
                result += cookie
            }
        }
        if (expired.isNotEmpty()) {
            val editor = prefs.edit()
            expired.forEach { editor.remove(it) }
            editor.apply()
        }
        return result
    }

    @Synchronized
    fun hasCookies(): Boolean = prefs.all.isNotEmpty()

    @Synchronized
    fun clear() {
        prefs.edit().clear().apply()
    }
}

/**
 * One 401 retry after a synchronous refresh. Refresh uses a bare OkHttp client
 * with the encrypted cookie jar. A failed refresh clears tokens and reports
 * session expiry so the app can route to Login.
 */
class TokenAuthenticator(
    private val tokenStore: TokenStore,
    private val cookieJar: EncryptedCookieJar,
    private val sessionEvents: SessionEvents,
    private val moshi: com.squareup.moshi.Moshi,
    private val baseUrl: String = BuildConfig.API_BASE_URL,
) : Authenticator {

    private val lock = Any()
    private val refreshClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .cookieJar(cookieJar)
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .build()
    }

    override fun authenticate(route: Route?, response: Response): Request? {
        val request = response.request
        val path = request.url.encodedPath
        if (path.endsWith("/auth/code-login") || path.endsWith("/auth/code-register") || path.endsWith("/auth/refresh") || path.endsWith("/auth/logout")) {
            return null
        }
        if (responseCount(response) >= 2) return null
        val failedToken = request.header("Authorization")?.removePrefix("Bearer ")?.trim()
        synchronized(lock) {
            val current = tokenStore.accessToken
            if (!current.isNullOrBlank() && current != failedToken) {
                return request.newBuilder().header("Authorization", "Bearer $current").build()
            }
            val refreshed = refresh()
            return if (refreshed.isNullOrBlank()) null else request.newBuilder().header("Authorization", "Bearer $refreshed").build()
        }
    }

    private fun refresh(): String? {
        val refreshRequest = Request.Builder()
            .url(baseUrl.trimEnd('/') + "/auth/refresh")
            .post("{}".toRequestBody("application/json".toMediaType()))
            .header("Accept", "application/json")
            .build()
        return try {
            refreshClient.newCall(refreshRequest).execute().use { response ->
                val body = response.body?.string()
                if (!response.isSuccessful || body.isNullOrBlank()) {
                    failSession()
                    return null
                }
                val adapter = moshi.adapter(AuthResponse::class.java)
                val auth = adapter.fromJson(body) ?: run {
                    failSession()
                    return null
                }
                tokenStore.saveSession(auth.accessToken, auth.user)
                auth.accessToken
            }
        } catch (_: Exception) {
            // Network failure during refresh cannot be recovered here; send the user to Login.
            failSession()
            null
        }
    }

    private fun failSession() {
        tokenStore.clear()
        cookieJar.clear()
        sessionEvents.notifyExpired()
    }

    private fun responseCount(response: Response): Int {
        var count = 1
        var prior = response.priorResponse
        while (prior != null) {
            count += 1
            prior = prior.priorResponse
        }
        return count
    }
}

/** Rewrites relative API paths returned by the backend to the configured base URL. */
fun absoluteApiUrl(path: String, baseUrl: String = BuildConfig.API_BASE_URL): String {
    if (path.startsWith("http://") || path.startsWith("https://")) return path
    val base = baseUrl.trimEnd('/')
    return if (path.startsWith("/")) base + path else "$base/$path"
}

/** Parses the host part for the optional certificate pin documentation. */
fun hostOfBaseUrl(baseUrl: String = BuildConfig.API_BASE_URL): String? = baseUrl.toHttpUrlOrNull()?.host

package com.yourorg.deepfake.data.repository

import com.yourorg.deepfake.data.api.ApiException
import com.yourorg.deepfake.data.api.DeepfakeApi
import com.yourorg.deepfake.data.api.CodeLoginRequest
import com.yourorg.deepfake.data.api.CodeRegisterRequest
import com.yourorg.deepfake.data.api.UserDto
import com.yourorg.deepfake.data.api.apiCall
import com.yourorg.deepfake.data.api.EncryptedCookieJar
import com.yourorg.deepfake.data.local.CachedJobDao
import com.yourorg.deepfake.data.local.TokenStore
import com.squareup.moshi.Moshi
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class AuthRepository @Inject constructor(
    private val api: DeepfakeApi,
    private val tokenStore: TokenStore,
    private val cookieJar: EncryptedCookieJar,
    private val moshi: Moshi,
    private val jobCacheDao: CachedJobDao,
) {
    val cachedUser: UserDto? get() = tokenStore.user

    private fun save(accessToken: String, user: UserDto): UserDto {
        tokenStore.saveSession(accessToken, user)
        return user
    }

    suspend fun login(code: String, password: String): UserDto = apiCall(moshi) {
        val auth = api.login(CodeLoginRequest(code.trim().uppercase(), password))
        save(auth.accessToken, auth.user)
    }

    suspend fun register(fullName: String, code: String, password: String): UserDto = apiCall(moshi) {
        val auth = api.register(CodeRegisterRequest(fullName.trim(), code.trim().uppercase(), password))
        save(auth.accessToken, auth.user)
    }

    /** Validates a stored session. A 401 triggers the authenticator's refresh path. */
    suspend fun restoreSession(): UserDto? {
        if (!tokenStore.hasSessionHints() && !cookieJar.hasCookies()) return null
        return try {
            val user = apiCall(moshi) { api.me() }
            tokenStore.user?.let { tokenStore.saveSession(tokenStore.accessToken.orEmpty(), user) }
            user
        } catch (e: ApiException) {
            if (e.statusCode == 401 || e.statusCode == 403) {
                tokenStore.clear()
                cookieJar.clear()
            }
            throw e
        }
    }

    suspend fun logout() {
        try {
            api.logout()
        } catch (_: Exception) {
            // Local sign-out must still succeed if the server cannot be reached.
        } finally {
            tokenStore.clear()
            cookieJar.clear()
            try {
                jobCacheDao.clear()
            } catch (_: Exception) {
                // Cache cleanup is best effort.
            }
        }
    }
}

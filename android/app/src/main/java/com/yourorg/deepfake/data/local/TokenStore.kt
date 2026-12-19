package com.yourorg.deepfake.data.local

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.squareup.moshi.Moshi
import com.yourorg.deepfake.data.api.UserDto
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Access token and cached user profile in EncryptedSharedPreferences.
 * Tokens are never logged and are not exported in backups.
 */
@Singleton
class TokenStore @Inject constructor(context: Context, private val moshi: Moshi) {
    private val prefs = EncryptedSharedPreferences.create(
        context,
        "deepfake_tokens",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )

    var accessToken: String?
        get() = prefs.getString(KEY_ACCESS, null)
        set(value) {
            prefs.edit().apply {
                if (value.isNullOrBlank()) remove(KEY_ACCESS) else putString(KEY_ACCESS, value)
            }.apply()
        }

    val user: UserDto?
        get() = prefs.getString(KEY_USER, null)?.let {
            try {
                moshi.adapter(UserDto::class.java).fromJson(it)
            } catch (_: Exception) {
                null
            }
        }

    fun saveSession(accessToken: String, user: UserDto) {
        prefs.edit()
            .putString(KEY_ACCESS, accessToken)
            .putString(KEY_USER, moshi.adapter(UserDto::class.java).toJson(user))
            .apply()
    }

    fun hasSessionHints(): Boolean = !accessToken.isNullOrBlank() || user != null

    fun clear() {
        prefs.edit().clear().apply()
    }

    private companion object {
        const val KEY_ACCESS = "access_token"
        const val KEY_USER = "auth_user_json"
    }
}

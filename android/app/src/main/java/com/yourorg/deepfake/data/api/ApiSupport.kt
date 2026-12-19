package com.yourorg.deepfake.data.api

import com.squareup.moshi.Moshi
import com.squareup.moshi.Types
import retrofit2.HttpException
import java.io.IOException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

/** A user-presentable API failure. Status 0 means the server could not be reached. */
class ApiException(val statusCode: Int, override val message: String) : Exception(message)

object ApiErrorParser {
    private fun detailText(any: Any?): String? = when (any) {
        null -> null
        is String -> any
        is Map<*, *> -> {
            val msg = any["msg"] ?: any["detail"] ?: any["message"]
            msg?.toString()
        }
        is List<*> -> any.mapNotNull { detailText(it) }.joinToString(" · ").ifBlank { null }
        else -> any.toString()
    }

    fun parse(body: String?, fallback: String, moshi: Moshi): String {
        if (body.isNullOrBlank()) return fallback
        return try {
            val type = Types.newParameterizedType(Map::class.java, String::class.java, Any::class.java)
            val adapter = moshi.adapter<Map<String, Any?>>(type)
            val map = adapter.fromJson(body)
            detailText(map?.get("detail") ?: map?.get("message"))?.takeIf { it.isNotBlank() } ?: fallback
        } catch (_: Exception) {
            body.take(300).ifBlank { fallback }
        }
    }
}

suspend fun <T> apiCall(moshi: Moshi, block: suspend () -> T): T {
    try {
        return block()
    } catch (e: HttpException) {
        val body = try {
            e.response()?.errorBody()?.string()
        } catch (_: Exception) {
            null
        }
        val fallback = when (e.code()) {
            401 -> "Your session is not valid. Sign in again."
            403 -> "Your account cannot perform this action."
            404 -> "The requested item was not found."
            413 -> "The file is larger than the server upload limit."
            422 -> "The request was rejected. Check the values and try again."
            else -> "The server returned an error (${e.code()})."
        }
        throw ApiException(e.code(), ApiErrorParser.parse(body, fallback, moshi))
    } catch (e: SocketTimeoutException) {
        throw ApiException(0, "The server took too long to answer. Try again.")
    } catch (e: UnknownHostException) {
        throw ApiException(0, "Cannot reach the API server. Check the connection and the server address.")
    } catch (e: IOException) {
        throw ApiException(0, "Network error: ${e.message ?: "the connection was interrupted"}. Check your connection and try again.")
    }
}

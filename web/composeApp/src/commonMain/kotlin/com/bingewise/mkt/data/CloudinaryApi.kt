package com.bingewise.mkt.data

import com.bingewise.mkt.local.util.epochMillis
import io.ktor.client.HttpClient
import io.ktor.client.statement.bodyAsText
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.request.forms.FormDataContent
import io.ktor.http.Parameters
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
data class CloudinaryUploadResult(
    @SerialName("secure_url") val secureUrl: String? = null,
    val error: CloudinaryError? = null
)

@Serializable
data class CloudinaryError(val message: String? = null)

/**
 * Cloudinary upload signature: sha1 of the sorted params string with the
 * secret appended. We only send `timestamp`, so the string is just that.
 */
internal fun cloudinarySignature(timestamp: Long, apiSecret: String): String =
    sha1Hex("timestamp=$timestamp$apiSecret")

/**
 * Signed uploads from local.credentials (`cloudinary.cloudName/apiKey/apiSecret`
 * in local.properties). Returns the public `secure_url` Buffer can fetch.
 */
class CloudinaryApi(
    private val client: HttpClient,
    private val cloudName: String,
    private val apiKey: String,
    private val apiSecret: String
) {
    private val json = Json { ignoreUnknownKeys = true }

    val isConfigured: Boolean =
        cloudName.isNotBlank() && apiKey.isNotBlank() && apiSecret.isNotBlank()

    suspend fun uploadPng(bytes: ByteArray): String {
        check(isConfigured) {
            "Cloudinary is not configured — add cloudinary.cloudName, cloudinary.apiKey and " +
                "cloudinary.apiSecret to local.properties."
        }
        val timestamp = epochMillis() / 1000
        val form = Parameters.build {
            append("file", bytesToDataUrl("image/png", bytes))
            append("api_key", apiKey)
            append("timestamp", timestamp.toString())
            append("signature", cloudinarySignature(timestamp, apiSecret))
        }
        val raw = client.post("https://api.cloudinary.com/v1_1/$cloudName/image/upload") {
            setBody(FormDataContent(form))
        }.bodyAsText()
        val result = runCatching { json.decodeFromString<CloudinaryUploadResult>(raw) }
            .getOrElse { throw IllegalStateException("Cloudinary upload failed: $raw") }
        return result.secureUrl
            ?: throw IllegalStateException(result.error?.message ?: "Cloudinary upload failed: $raw")
    }
}

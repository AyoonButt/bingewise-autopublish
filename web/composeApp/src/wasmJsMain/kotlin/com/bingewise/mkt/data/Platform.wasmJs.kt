package com.bingewise.mkt.data

import io.ktor.client.HttpClient
import io.ktor.client.engine.js.Js
import io.ktor.client.plugins.contentnegotiation.ContentNegotiation
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.plugins.logging.LogLevel
import io.ktor.client.plugins.logging.Logger
import io.ktor.client.plugins.logging.Logging
import io.ktor.serialization.kotlinx.json.json
import kotlin.JsFun
import kotlin.js.ExperimentalWasmJsInterop
import kotlin.io.encoding.Base64
import kotlin.io.encoding.ExperimentalEncodingApi
import kotlinx.serialization.json.Json
import kotlinx.browser.document
import org.w3c.dom.HTMLAnchorElement
import com.bingewise.mkt.ui.log.StudioLog
import kotlinx.coroutines.delay

actual fun platformHttpClient(timeoutMillis: Long): HttpClient = HttpClient(Js) {
    install(HttpTimeout) {
        requestTimeoutMillis = timeoutMillis
        connectTimeoutMillis = 10_000
        socketTimeoutMillis = timeoutMillis
    }
    install(ContentNegotiation) {
        json(
            Json {
                ignoreUnknownKeys = true
                isLenient = true
                coerceInputValues = true
            }
        )
    }
    install(Logging) {
        logger = object : Logger {
            override fun log(message: String) {
                val line = redactHttpLog(message)
                println("Ktor: $line")
                StudioLog.info("http", line)
            }
        }
        level = LogLevel.BODY
    }
}

actual suspend fun fetchRustLogs(limit: Int): String? {
    if (!startFetchRustLogs(limit)) return null // not in the Tauri shell
    repeat(75) { // ~15s polling budget for the invoke() promise
        delay(200)
        rustLogsError().asJsStringOrNull()?.let { err ->
            StudioLog.error("rust-bridge", "get_logs failed: $err")
            return ""
        }
        rustLogsResult().asJsStringOrNull()?.let { return it }
    }
    StudioLog.error("rust-bridge", "get_logs timed out after 15s")
    return ""
}

actual suspend fun clearRustLogs(): Boolean {
    if (!startClearRustLogs()) return false // not in the Tauri shell
    repeat(75) {
        delay(200)
        rustLogsError().asJsStringOrNull()?.let { err ->
            StudioLog.error("rust-bridge", "clear_logs failed: $err")
            return false
        }
        if (rustLogsResult() != null) return true
    }
    StudioLog.error("rust-bridge", "clear_logs timed out after 15s")
    return false
}

private fun redactHttpLog(message: String): String = message
    .replace(Regex("(\\\"(?:accessToken|refreshToken|accessJwt|refreshJwt|password)\\\"\\s*:\\s*\\\")[^\\\"]*(\\\")"), "$1[REDACTED]$2")
    .replace(Regex("(?i)(authorization\\s*:\\s*bearer\\s+)[^\\s\\r\\n]+"), "$1[REDACTED]")
    .replace(Regex("(?i)(api_key=)[^&\\s]+"), "$1[REDACTED]")

@OptIn(ExperimentalEncodingApi::class)
actual suspend fun bytesToDataUrl(mimeType: String, bytes: ByteArray): String =
    "data:$mimeType;base64," + Base64.encode(bytes)

actual fun downloadFileToBrowser(filename: String, bytes: ByteArray, mimeType: String) {
    val base64String = Base64.encode(bytes)
    // A webview ignores the anchor `download` attribute, so ask the desktop shell
    // for a native save dialog instead. Falls through to the browser download
    // when running in a plain browser tab.
    if (saveViaDesktopShell(filename, base64String)) return
    val url = "data:$mimeType;base64,$base64String"
    val anchor = document.createElement("a") as HTMLAnchorElement
    anchor.href = url
    anchor.download = filename
    anchor.click()
}

/** @return true when the Tauri shell handles the download. */
@OptIn(ExperimentalWasmJsInterop::class)
@JsFun(
    """(filename, bodyB64) => {
    if (!window.__TAURI_INTERNALS__) return false;
    window.__TAURI_INTERNALS__.invoke('save_download', { filename: filename, bodyB64: bodyB64 })
        .then(function (path) { console.log('[tauri-bridge] saved ' + (path || 'nothing (cancelled)')); })
        .catch(function (error) { console.error('[tauri-bridge] save failed: ' + error); });
    return true;
}"""
)
private external fun saveViaDesktopShell(filename: String, bodyB64: String): Boolean
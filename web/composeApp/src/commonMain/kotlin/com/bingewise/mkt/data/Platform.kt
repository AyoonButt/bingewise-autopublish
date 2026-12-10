package com.bingewise.mkt.data

import io.ktor.client.HttpClient

/** Platform HttpClient (wasmJs: Ktor Wasm engine with JSON content negotiation). */
expect fun platformHttpClient(): HttpClient

/** Encodes bytes as a browser data URL ("data:image/png;base64,..."). */
expect suspend fun bytesToDataUrl(mimeType: String, bytes: ByteArray): String

/** Triggers a browser native download dialog for raw file bytes. */
expect fun downloadFileToBrowser(filename: String, bytes: ByteArray, mimeType: String = "image/png")
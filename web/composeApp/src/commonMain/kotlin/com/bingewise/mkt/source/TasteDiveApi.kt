package com.bingewise.mkt.source

import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.parameter
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * Minimal typed client for the TasteDive recommendation API.
 * Docs: https://tastedive.com/read/api
 *
 * Requires a free API key from tastedive.com (set in StudioConfig).
 * Uses the dev-server proxy to dodge CORS in the browser.
 */
class TasteDiveApi(
    private val client: HttpClient,
    private val apiKey: String,
    private val viaDevProxy: Boolean = false
) {
    private val base = if (viaDevProxy) "/tastedive" else "https://tastedive.com"

    /**
     * Get recommendations similar to the given query.
     *
     * @param query comma-separated titles, e.g. "Inception, The Matrix, Interstellar"
     * @param type optional filter: "movies", "shows", or null for mixed
     * @param limit max results (default 20)
     * @param info set to 1 for verbose info (Wikipedia, YouTube)
     */
    suspend fun getSimilar(
        query: String,
        type: String? = null,
        limit: Int = 20,
        info: Int = 1
    ): TasteDiveResponse =
        client.get("$base/api/similar") {
            parameter("q", query.trim())
            parameter("k", apiKey)
            parameter("limit", limit.coerceIn(1, 20))
            parameter("info", info)
            if (type != null) parameter("type", type)
        }.body()
}

@Serializable
data class TasteDiveResponse(
    @SerialName("Similar") val similar: TasteDiveSimilar = TasteDiveSimilar()
)

@Serializable
data class TasteDiveSimilar(
    @SerialName("Info") val info: List<TasteDiveItem> = emptyList(),
    @SerialName("Results") val results: List<TasteDiveItem> = emptyList()
)

@Serializable
data class TasteDiveItem(
    @SerialName("Name") val name: String = "",
    @SerialName("Type") val type: String = "",
    @SerialName("wTeaser") val wTeaser: String? = null,
    @SerialName("wUrl") val wUrl: String? = null,
    @SerialName("yUrl") val yUrl: String? = null,
    @SerialName("yID") val yId: String? = null
)

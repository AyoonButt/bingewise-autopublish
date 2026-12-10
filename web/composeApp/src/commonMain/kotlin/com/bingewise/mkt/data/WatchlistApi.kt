package com.bingewise.mkt.data

import com.bingewise.mkt.model.BINGEWISE_API_BASE
import com.bingewise.mkt.model.LoginRequest
import com.bingewise.mkt.model.LoginResponse
import com.bingewise.mkt.model.PublishWatchlistRequest
import com.bingewise.mkt.model.PublishWatchlistResultDto
import com.bingewise.mkt.model.WatchlistDetailDto
import com.bingewise.mkt.model.WatchlistDto
import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.parameter
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.contentType
import io.ktor.http.isSuccess

class WatchlistApi(private val client: HttpClient, private val baseUrl: String = BINGEWISE_API_BASE) {

    /** Public discovery feed: GET /api/watchlists/public?q=&limit= */
    suspend fun searchPublic(query: String?, limit: Int = 20): List<WatchlistDto> {
        val response = client.get("$baseUrl/api/watchlists/public") {
            query?.takeIf { it.isNotBlank() }?.let { parameter("q", it) }
            parameter("limit", limit)
        }
        if (!response.status.isSuccess()) throw WatchlistApiException("search failed: ${response.status.value}")
        return response.body()
    }

    /** Public detail (anonymous works for public lists): GET /api/watchlists/{id} */
    suspend fun detail(watchlistId: Long): WatchlistDetailDto {
        val response = client.get("$baseUrl/api/watchlists/$watchlistId")
        if (!response.status.isSuccess()) throw WatchlistApiException("detail failed: ${response.status.value}")
        return response.body()
    }

    /** Exchange app credentials for a Bearer access token: POST /api/auth/login */
    suspend fun login(username: String, password: String): LoginResponse {
        val response = client.post("$baseUrl/api/auth/login") {
            contentType(ContentType.Application.Json)
            setBody(LoginRequest(username, password))
        }
        if (!response.status.isSuccess()) throw WatchlistApiException("login failed: ${response.status.value}")
        return response.body()
    }

    /** Atomic publish (create + ranked items + deep link): POST /api/watchlists/publish */
    suspend fun publishWatchlist(token: String, request: PublishWatchlistRequest): PublishWatchlistResultDto {
        val response = client.post("$baseUrl/api/watchlists/publish") {
            header(HttpHeaders.Authorization, "Bearer $token")
            contentType(ContentType.Application.Json)
            setBody(request)
        }
        if (!response.status.isSuccess()) throw WatchlistApiException("publish failed: ${response.status.value}")
        return response.body()
    }
}

class WatchlistApiException(message: String) : Exception(message)
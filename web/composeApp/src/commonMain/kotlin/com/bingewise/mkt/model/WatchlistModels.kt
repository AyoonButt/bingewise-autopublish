package com.bingewise.mkt.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class WatchlistDto(
    @SerialName("id") val id: Long = 0,
    @SerialName("name") val name: String = "",
    @SerialName("description") val description: String? = null,
    @SerialName("coverColor") val coverColor: String? = null,
    @SerialName("isPublic") val isPublic: Boolean = false,
    @SerialName("isOwner") val isOwner: Boolean = true,
    @SerialName("userId") val userId: Int = 0,
    @SerialName("ownerId") val ownerId: Int = 0,
    @SerialName("ownerUsername") val ownerUsername: String? = null,
    @SerialName("ownerName") val ownerName: String? = null,
    @SerialName("ownerAvatarUrl") val ownerAvatarUrl: String? = null,
    @SerialName("itemCount") val itemCount: Int = 0,
    @SerialName("collaboratorCount") val collaboratorCount: Int = 0,
    @SerialName("createdAt") val createdAt: Long = 0,
    @SerialName("updatedAt") val updatedAt: Long = 0
)

@Serializable
data class WatchlistDetailDto(
    @SerialName("watchlist") val watchlist: WatchlistDto,
    @SerialName("items") val items: List<WatchlistMediaItemDto> = emptyList(),
    @SerialName("collaborators") val collaborators: List<WatchlistCollaboratorDto> = emptyList()
)

@Serializable
data class WatchlistMediaItemDto(
    @SerialName("id") val id: Long = 0,
    @SerialName("watchlistId") val watchlistId: Long = 0,
    @SerialName("tmdbId") val tmdbId: Int = 0,
    @SerialName("mediaType") val mediaType: String = "",
    @SerialName("title") val title: String = "",
    @SerialName("posterPath") val posterPath: String? = null,
    @SerialName("backdropPath") val backdropPath: String? = null,
    @SerialName("overview") val overview: String? = null,
    @SerialName("releaseYear") val releaseYear: Int? = null,
    @SerialName("voteAverage") val voteAverage: Double? = null,
    @SerialName("addedAt") val addedAt: Long = 0,
    @SerialName("addedBy") val addedBy: Int? = null,
    @SerialName("position") val position: Int? = null
)

@Serializable
data class WatchlistCollaboratorDto(
    @SerialName("userId") val userId: Int = 0,
    @SerialName("username") val username: String? = null,
    @SerialName("name") val name: String? = null,
    @SerialName("avatarUrl") val avatarUrl: String? = null,
    @SerialName("role") val role: String = "collaborator",
    @SerialName("addedBy") val addedBy: Int? = null,
    @SerialName("addedAt") val addedAt: Long = 0
)

@Serializable
data class LoginRequest(
    @SerialName("username") val username: String,
    @SerialName("password") val password: String
)

@Serializable
data class LoginResponse(
    @SerialName("accessToken") val accessToken: String = "",
    @SerialName("refreshToken") val refreshToken: String? = null,
    @SerialName("tokenType") val tokenType: String = "Bearer",
    @SerialName("expiresIn") val expiresIn: Long = 0,
    @SerialName("user") val user: LoginUserDto? = null
)

@Serializable
data class LoginUserDto(
    @SerialName("id") val id: Int = 0,
    @SerialName("username") val username: String = "",
    @SerialName("email") val email: String? = null,
    @SerialName("name") val name: String? = null,
    @SerialName("roles") val roles: List<String> = emptyList()
)

@Serializable
data class AddWatchlistItemRequest(
    @SerialName("tmdbId") val tmdbId: Int,
    @SerialName("mediaType") val mediaType: String,
    @SerialName("title") val title: String,
    @SerialName("posterPath") val posterPath: String? = null,
    @SerialName("backdropPath") val backdropPath: String? = null,
    @SerialName("overview") val overview: String? = null,
    @SerialName("releaseYear") val releaseYear: Int? = null,
    @SerialName("position") val position: Int? = null
)

@Serializable
data class PublishWatchlistRequest(
    @SerialName("name") val name: String,
    @SerialName("description") val description: String? = null,
    @SerialName("coverColor") val coverColor: String? = null,
    @SerialName("isPublic") val isPublic: Boolean = false,
    @SerialName("items") val items: List<AddWatchlistItemRequest>
)

@Serializable
data class PublishWatchlistResultDto(
    @SerialName("watchlist") val watchlist: WatchlistDto,
    @SerialName("addedItems") val addedItems: Int = 0,
    @SerialName("skippedItems") val skippedItems: Int = 0,
    @SerialName("deepLink") val deepLink: String = ""
)

const val BINGEWISE_API_BASE = ""
const val TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p"

fun posterUrl(path: String?, size: String = "w500"): String? =
    path?.takeIf { it.isNotEmpty() }?.let { "$TMDB_IMAGE_BASE/$size$it" }
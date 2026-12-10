package com.bingewise.shared.domain.model

/**
 * Minimal stand-ins for the domain models the (vendored) WatchlistStoryCard
 * composable is written against. Kept in the same package so the shared card
 * source stays byte-identical to the app that owns it.
 */
data class WatchlistDto(
    val id: Long = 0L,
    val name: String = "",
    val description: String? = null,
    val itemCount: Int = 0,
    val coverColor: String? = null
)

data class WatchlistMediaItemDto(
    val id: Long = 0L,
    val title: String = "",
    val posterPath: String? = null,
    val backdropPath: String? = null,
    val releaseYear: Int? = null,
    val voteAverage: Double? = null
)
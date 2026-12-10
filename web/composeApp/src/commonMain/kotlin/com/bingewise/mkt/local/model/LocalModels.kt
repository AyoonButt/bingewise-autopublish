package com.bingewise.mkt.local.model

import kotlinx.serialization.Serializable

/** Mirror of `project_schema_plan.md` §4.2 DDL — local lab store entities. */

@Serializable
data class SourcePost(
    val id: Long = 0,
    val instance: String,
    val lemmyPostId: Int,
    val author: String,
    val community: String,
    val permalink: String,
    val title: String,
    val body: String? = null,
    val url: String? = null,
    val score: Int = 0,
    val numComments: Int = 0,
    val createdUtc: Long = 0,
    val listConfidence: Double = 0.0,
    val fetchedAt: Long = 0,
    val rawJson: String? = null,
    val sourceKind: String = "bluesky" // bluesky|lemmy
)

@Serializable
data class SourceListItem(
    val id: Long = 0,
    val lemmyPostId: Long,
    val rank: Int,
    val rawText: String,
    val titleCandidate: String,
    val parsedMediaType: String? = null, // 'movie' | 'tv' | null(unknown)
    val confidence: Double = 0.0,
    val reviewState: String = "pending" // pending|approved|rejected|auto
)

@Serializable
data class LocalMedia(
    val tmdbId: Int,
    val mediaType: String, // 'movie' | 'tv'
    val title: String,
    val overview: String? = null,
    val posterPath: String? = null,
    val backdropPath: String? = null,
    val releaseYear: Int? = null,
    val releaseDate: String? = null,
    val genreIds: String? = null, // CSV
    val voteAverage: Double? = null,
    val voteCount: Int? = null,
    val popularity: Double? = null,
    val runtime: Int? = null,
    val originalLanguage: String? = null,
    val resolutionConfidence: Double = 0.0,
    val reviewState: String = "pending", // pending|approved|rejected|auto
    val sourceItemId: Long? = null,
    val resolvedAt: Long = 0
)

@Serializable
data class LocalWatchlist(
    val watchlistId: Long = 0,
    val name: String,
    val description: String? = null,
    val coverColor: String? = null,
    val isPublic: Boolean = false,
    val sourceKind: String = "manual", // lemmy|tmdb|manual
    val sourcePostId: Long? = null,
    val sourceParams: String? = null, // JSON, raw
    val orderingBy: String = "editorial", // editorial|vote-aggregate
    val publishedBackendId: Long? = null,
    val shareDeepLink: String? = null,
    val publishedAt: Long? = null,
    val createdAt: Long = 0,
    val updatedAt: Long = 0
)

@Serializable
data class LocalWatchlistItem(
    val id: Long = 0,
    val watchlistId: Long,
    val rank: Int,
    val tmdbId: Int,
    val mediaType: String,
    val title: String,
    val posterPath: String? = null,
    val backdropPath: String? = null,
    val overview: String? = null,
    val releaseYear: Int? = null,
    val sourceItemId: Long? = null,
    val addedAt: Long = 0
)

@Serializable
data class SocialPostRun(
    val postId: Long = 0,
    val watchlistId: Long,
    val postFormat: String, // countdown|try_these|spotlight|versus|theme|bundle
    val platform: String,
    val coverVariant: String,
    val badgeMode: String = "none",
    val frameCount: Int,
    val needsCta: Boolean = true,
    val copyLines: String? = null, // JSON { eyebrow, headline, cta }
    val itemIds: List<Long> = emptyList(), // ordered item selection; empty = all (legacy rows)
    val status: String = "draft", // draft|rendered|queued|published|failed|retry
    val attemptCount: Int = 0,
    val lastError: String? = null,
    val lastErrorAt: Long? = null,
    val schedulingProvider: String? = null, // 'buffer'
    val scheduledAt: String? = null, // ISO-8601
    val publishedAt: Long? = null,
    val createdAt: Long = 0,
    val updatedAt: Long = 0
)

@Serializable
data class UnresolvedWatchlistItem(
    val id: Long = 0,
    val watchlistId: Long,
    val rank: Int,
    val title: String,
    val reason: String, // "no_tmdb_match" | "missing_media_record" | "below_threshold" | "rejected"
    val addedAt: Long = 0
)

@Serializable
data class GeneratedAsset(
    val id: Long = 0,
    val postId: Long,
    val watchlistId: Long,
    val frameIndex: Int,
    val cardRole: String, // cover|body|cta
    val templateId: String,
    val platform: String,
    val width: Int,
    val height: Int,
    val bytesKey: String, // OPFS/IDB blob key
    val mimeType: String = "image/png",
    val status: String = "draft", // draft|staged|queued|published|failed|retry
    val attemptCount: Int = 0,
    val lastError: String? = null,
    val scheduledAt: String? = null,
    val createdAt: Long = 0
)
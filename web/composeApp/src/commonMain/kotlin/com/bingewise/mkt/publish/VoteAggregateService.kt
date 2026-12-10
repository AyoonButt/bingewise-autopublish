package com.bingewise.mkt.publish

import com.bingewise.mkt.local.db.MediaRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.util.epochMillis
import com.bingewise.mkt.source.TmdbApi
import com.bingewise.mkt.source.TmdbTitle
import io.ktor.client.HttpClient

/**
 * Vote-aggregate signal: builds a `source_kind=tmdb` watchlist from TMDB's own
 * catalog, ordered by the stored `vote_average` (with `vote_count` tiebreak).
 * Sets `ordering_by=vote-aggregate` per the two-signal model.
 */
class VoteAggregateService(
    private val client: HttpClient,
    private val db: StudioDb
) {
    suspend fun buildTopMovies(
        apiKey: String,
        viaDevProxy: Boolean,
        count: Int = 12,
        name: String? = null,
        voteCountGte: Int = 500
    ): Long {
        val tmdb = TmdbApi(client, apiKey, viaDevProxy)
        val hits = tmdb.discoverMovies("vote_average.desc", voteCountGte, count * 2)
            .sortedWith(
                compareByDescending<TmdbTitle> { it.voteAverage ?: 0.0 }
                    .thenByDescending { it.voteCount ?: 0 }
            )
            .take(count)

        val mediaRows = hits.map { hit ->
            MediaRepo(db).upsert(hit.toMedia())
        }

        return WatchlistRepo(db).create(
            name = name?.takeIf { it.isNotBlank() } ?: "TMDB Top $count",
            description = "TMDB discover · sort vote_average.desc · vote_count >= $voteCountGte",
            coverColor = "#0EA5E9",
            isPublic = true,
            sourceKind = "tmdb",
            sourcePostId = null,
            sourceParams = """{"type":"tmdb","sort":"vote_average.desc","vote_count_gte":$voteCountGte}""",
            orderingBy = "vote-aggregate",
            items = mediaRows
                .filter { !it.posterPath.isNullOrBlank() }
                .mapIndexed { index, m ->
                LocalWatchlistItem(
                    watchlistId = 0,
                    rank = index + 1,
                    tmdbId = m.tmdbId,
                    mediaType = m.mediaType,
                    title = m.title,
                    posterPath = m.posterPath,
                    backdropPath = m.backdropPath,
                    overview = m.overview,
                    releaseYear = m.releaseYear,
                    addedAt = epochMillis()
                )
            }
        )
    }

    private fun TmdbTitle.toMedia(): LocalMedia = LocalMedia(
        tmdbId = id,
        mediaType = inferredType(),
        title = displayTitle(),
        overview = overview,
        posterPath = posterPath,
        backdropPath = backdropPath,
        releaseYear = year(),
        releaseDate = airDate(),
        genreIds = genreIds.takeIf { it.isNotEmpty() }?.joinToString(","),
        voteAverage = voteAverage,
        voteCount = voteCount,
        popularity = popularity,
        originalLanguage = originalLanguage,
        resolutionConfidence = 1.0,
        reviewState = "auto",
        resolvedAt = epochMillis()
    )
}
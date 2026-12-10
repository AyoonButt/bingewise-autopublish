package com.bingewise.mkt.publish

import com.bingewise.mkt.data.WatchlistApi
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.model.AddWatchlistItemRequest
import com.bingewise.mkt.model.PublishWatchlistRequest
import io.ktor.client.HttpClient

/**
 * Publishes a generated local watchlist to the app via the already-backed
 * publish endpoint, then records the backend id + deep link on the local row.
 */
class WatchlistCreationService(private val client: HttpClient) {
    private val api = WatchlistApi(client)

    suspend fun publishGenerated(
        db: StudioDb,
        token: String,
        watchlistId: Long,
        nameOverride: String? = null,
        selectedItemIds: List<Long>? = null
    ): PublishResult {
        val w = WatchlistRepo(db).get(watchlistId) ?: throw IllegalStateException("watchlist $watchlistId not found")
        val allItems = WatchlistRepo(db).itemsFor(watchlistId)
        val items = if (selectedItemIds != null) {
            selectedItemIds.mapNotNull { id -> allItems.find { it.id == id } }
        } else {
            allItems
        }
        val resolved = items.filter { it.tmdbId != 0 }
        if (resolved.isEmpty()) throw IllegalStateException("nothing resolved yet — add a TMDB key and re-run")

        val request = PublishWatchlistRequest(
            name = nameOverride?.takeIf { it.isNotBlank() } ?: w.name,
            coverColor = w.coverColor ?: "#F59E0B",
            isPublic = w.isPublic,
            items = resolved.mapIndexed { index, item ->
                AddWatchlistItemRequest(
                    tmdbId = item.tmdbId,
                    mediaType = item.mediaType,
                    title = item.title,
                    posterPath = item.posterPath,
                    backdropPath = item.backdropPath,
                    overview = item.overview,
                    releaseYear = item.releaseYear,
                    position = if (selectedItemIds != null) index + 1 else item.rank
                )
            }
        )
        val result = api.publishWatchlist(token, request)
        WatchlistRepo(db).markPublished(watchlistId, result.watchlist.id, result.deepLink.takeIf { it.isNotBlank() })
        return PublishResult(result.watchlist.id, result.addedItems, result.skippedItems, result.deepLink)
    }
}

data class PublishResult(val backendId: Long, val addedItems: Int, val skippedItems: Int, val deepLink: String)
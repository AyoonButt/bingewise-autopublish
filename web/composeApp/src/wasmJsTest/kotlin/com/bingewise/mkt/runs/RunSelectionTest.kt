package com.bingewise.mkt.runs

import com.bingewise.mkt.local.db.Persistence
import com.bingewise.mkt.local.db.SocialPostRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalWatchlistItem
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals

class RunSelectionTest {
    private class MemoryPersistence : Persistence {
        private var blob: String? = null
        override suspend fun read(): String? = blob
        override suspend fun write(blob: String) { this.blob = blob }
    }

    private fun item(rank: Int) = LocalWatchlistItem(
        watchlistId = 0,
        rank = rank,
        tmdbId = rank,
        mediaType = "movie",
        title = "Pick $rank"
    )

    private suspend fun seedWatchlist(db: StudioDb): Pair<Long, List<LocalWatchlistItem>> {
        val wlId = WatchlistRepo(db).create(
            name = "Test list",
            description = null,
            coverColor = null,
            isPublic = false,
            sourceKind = "manual",
            sourcePostId = null,
            sourceParams = null,
            orderingBy = "editorial",
            items = listOf(item(1), item(2), item(3), item(4))
        )
        return wlId to WatchlistRepo(db).itemsFor(wlId)
    }

    @Test
    fun keepsOnlySelectedItemsInGivenOrder() = runTest {
        val persistence = MemoryPersistence()
        val db = StudioDb(persistence)
        val (wlId, items) = seedWatchlist(db)

        val run = RunService(db).createForWatchlist(
            watchlistId = wlId,
            formats = listOf(PostFormat.COUNTDOWN),
            selectedItemIds = listOf(items[2].id, items[0].id)
        ).single()

        assertEquals(listOf(items[2].id, items[0].id), run.itemIds)
        assertEquals(listOf(items[2].id, items[0].id), itemsForRun(run, items).map { it.id })
        assertEquals(4, run.frameCount)

        val reloaded = SocialPostRepo(StudioDb(persistence)).byWatchlist(wlId).single()
        assertEquals(run.itemIds, reloaded.itemIds)
        assertEquals(run.itemIds, itemsForRun(reloaded, items).map { it.id })
    }

    @Test
    fun legacyRunsWithoutStoredSelectionStillShowEveryItem() = runTest {
        val db = StudioDb(MemoryPersistence())
        val (wlId, items) = seedWatchlist(db)
        val run = RunService(db).createForWatchlist(
            watchlistId = wlId,
            formats = listOf(PostFormat.SPOTLIGHT)
        ).single().copy(itemIds = emptyList())

        assertEquals(items.map { it.id }, itemsForRun(run, items).map { it.id })
    }
}

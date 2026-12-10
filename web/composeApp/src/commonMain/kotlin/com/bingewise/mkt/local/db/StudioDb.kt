package com.bingewise.mkt.local.db

import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlist
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SocialPostRun
import com.bingewise.mkt.local.model.SourceListItem
import com.bingewise.mkt.local.model.SourcePost
import com.bingewise.mkt.local.model.UnresolvedWatchlistItem
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * Persistence seam (Domain B §4.1). The wasmJs driver today is a localStorage-backed
 * JSON document store under `LocalStore`; the wa-sqlite/sqlite-wasm driver is swappable
 * here without touching any repository above it.
 */
interface Persistence {
    suspend fun read(): String?
    suspend fun write(blob: String)
}

expect fun platformPersistence(): Persistence

@Serializable
data class DbSnapshot(
    val version: Int = 1,
    val kv: MutableMap<String, String> = mutableMapOf(),
    val sourcePosts: MutableList<SourcePost> = mutableListOf(),
    val sourceListItems: MutableList<SourceListItem> = mutableListOf(),
    val media: MutableList<LocalMedia> = mutableListOf(),
    val watchlists: MutableList<LocalWatchlist> = mutableListOf(),
    val watchlistItems: MutableList<LocalWatchlistItem> = mutableListOf(),
    val socialPosts: MutableList<SocialPostRun> = mutableListOf(),
    val generatedAssets: MutableList<GeneratedAsset> = mutableListOf(),
    val assetBlobs: MutableMap<String, String> = mutableMapOf(),
    val unresolvedItems: MutableList<UnresolvedWatchlistItem> = mutableListOf()
)

class StudioDb(
    private val persistence: Persistence = platformPersistence()
) {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
    private var snap: DbSnapshot? = null

    suspend fun <T> transaction(block: DbSnapshot.() -> T): T {
        if (snap == null) snap = load()
        val s = snap!!
        val result = s.block()
        persistence.write(json.encodeToString(DbSnapshot.serializer(), s))
        return result
    }

    /**
     * Like [transaction], but persists only when [block] reports that it changed
     * the snapshot. Re-snapshotting identical bytes (reopening a run's preview)
     * then costs no whole-document rewrite at all.
     */
    suspend fun <T> transactionIfChanged(block: DbSnapshot.() -> Pair<T, Boolean>): T {
        if (snap == null) snap = load()
        val s = snap!!
        val (result, changed) = s.block()
        if (changed) persistence.write(json.encodeToString(DbSnapshot.serializer(), s))
        return result
    }

    /** Read-only accessor: loads the snapshot but never writes back. */
    suspend fun <T> query(block: DbSnapshot.() -> T): T {
        if (snap == null) snap = load()
        return snap!!.block()
    }

    suspend fun clear() {
        println("StudioDb: clearing database")
        snap = DbSnapshot()
        persistence.write(json.encodeToString(DbSnapshot.serializer(), snap!!))
    }

    private suspend fun load(): DbSnapshot =
        persistence.read()?.let { raw ->
            println("StudioDb: loading snapshot (${raw.length} chars)")
            runCatching { json.decodeFromString<DbSnapshot>(raw) }.onFailure {
                println("StudioDb: FAILED to decode snapshot: ${it.message}")
            }.getOrNull()
        } ?: DbSnapshot().also { println("StudioDb: no existing snapshot found, starting fresh") }
}
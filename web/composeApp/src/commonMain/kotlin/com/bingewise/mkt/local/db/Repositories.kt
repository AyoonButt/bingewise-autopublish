package com.bingewise.mkt.local.db

import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlist
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SocialPostRun
import com.bingewise.mkt.local.model.SourceListItem
import com.bingewise.mkt.local.model.SourcePost
import com.bingewise.mkt.local.model.UnresolvedWatchlistItem
import com.bingewise.mkt.local.util.base64ToBytes
import com.bingewise.mkt.local.util.bytesToBase64
import com.bingewise.mkt.local.util.epochMillis

/**
 * Turns a raw title (post title / request) into a presentable watchlist name:
 * marker noise removed, request/question lead-ins dropped, whitespace collapsed,
 * a single trailing punctuation stripped, first letter capitalized, length capped.
 */
internal fun cleanWatchlistTitle(raw: String): String {
    if (raw.isBlank()) return "Untitled watchlist"
    var t = raw.trim().replace(RUNNING_WS, " ")
    t = MARKER_NOISE.replace(t, "")
    t = REQUEST_LEAD_INS.replace(t, "")
    t = t.trimEnd('?', '!', '.', ',', ';', ':').trim()
    t = t.replaceFirstChar { it.uppercase() }
    if (t.length > 70) t = t.take(67).trim() + "…"
    return t.ifBlank { "Untitled watchlist" }
}

data class UnresolvedItem(
    val rank: Int,
    val title: String,
    val reason: String // "no_tmdb_match" | "missing_media_record" | "below_threshold" | "rejected"
)

data class WatchlistDiagnostics(
    val watchlist: LocalWatchlist,
    val totalItems: Int,
    val resolvedCount: Int,
    val unresolvedCount: Int,
    val pendingReviewCount: Int,
    val rejectedCount: Int,
    val unresolvedItems: List<UnresolvedItem>
)

private val RUNNING_WS = Regex("\\s{2,}")
private val MARKER_NOISE = Regex("^[#*➤·>•\\- ]+\\s*")
private val REQUEST_LEAD_INS = Regex(
    "^(what are some|what are the best|what is the best|what do you|what about|" +
        "can anyone recommend|does anyone recommend|could anyone|anyone recommend|" +
        "recommend me|recommendations for|recommendations of|suggestions for|suggestions of|" +
        "looking for|recs for|similar to|is there any)\\s+",
    RegexOption.IGNORE_CASE
)

class KvMetaRepo(private val db: StudioDb) {
    suspend fun get(key: String): String? = db.query { kv[key] }
    suspend fun set(key: String, value: String) {
        db.transaction { kv[key] = value }
    }
}

class SourceRepo(private val db: StudioDb) {
    /** Upserts a feed in one persistence transaction and returns its local post rows. */
    suspend fun ingest(posts: List<Pair<SourcePost, List<SourceListItem>>>): List<SourcePost> = db.transaction {
        posts.map { (post, items) ->
            val existing = sourcePosts.indexOfFirst {
                it.instance == post.instance && it.lemmyPostId == post.lemmyPostId
            }
            val stored = if (existing >= 0) {
                post.copy(id = sourcePosts[existing].id).also { sourcePosts[existing] = it }
            } else {
                post.copy(id = nextId(sourcePosts) { it.id }).also { sourcePosts.add(it) }
            }
            sourceListItems.removeAll { it.lemmyPostId == stored.id }
            items.forEachIndexed { index, item ->
                sourceListItems.add(
                    item.copy(
                        id = nextId(sourceListItems) { it.id },
                        lemmyPostId = stored.id,
                        rank = index + 1
                    )
                )
            }
            stored
        }
    }

    /** Upsert on (instance, lemmyPostId); returns the row id. */
    suspend fun upsertPost(post: SourcePost): Long = db.transaction {
        val existing = sourcePosts.indexOfFirst { it.instance == post.instance && it.lemmyPostId == post.lemmyPostId }
        if (existing >= 0) {
            val merged = post.copy(id = sourcePosts[existing].id)
            sourcePosts[existing] = merged
            merged.id
        } else {
            val id = nextId(sourcePosts) { it.id }
            val row = post.copy(id = id)
            sourcePosts.add(row)
            id
        }
    }

    suspend fun replaceItems(postId: Long, items: List<SourceListItem>) {
        db.transaction {
            sourceListItems.removeAll { it.lemmyPostId == postId }
            items.forEachIndexed { index, item ->
                sourceListItems.add(
                    item.copy(id = nextId(sourceListItems) { it.id }, lemmyPostId = postId, rank = index + 1)
                )
            }
        }
    }

    suspend fun getPost(id: Long): SourcePost? = db.query { sourcePosts.find { it.id == id } }

    suspend fun itemsFor(postId: Long): List<SourceListItem> =
        db.query { sourceListItems.filter { it.lemmyPostId == postId }.sortedBy { it.rank } }

    /** Posts passing the availability-gate floor, best-score first. */
    suspend fun postsPassingGate(minConfidence: Double, sourceKind: String? = null): List<SourcePost> = db.query {
        sourcePosts
            .filter { it.listConfidence >= minConfidence && (sourceKind == null || it.sourceKind == sourceKind) }
            .sortedByDescending { it.score }
    }

    suspend fun postCount(): Int = db.query { sourcePosts.size }

    suspend fun allPosts(): List<SourcePost> = db.query { sourcePosts.toList() }
}

class MediaRepo(private val db: StudioDb) {
    suspend fun upsertAll(entries: List<LocalMedia>): List<LocalMedia> = db.transaction {
        entries.map { entry ->
            val merged = entry.copy(resolvedAt = epochMillis())
            val existing = media.indexOfFirst { it.tmdbId == merged.tmdbId && it.mediaType == merged.mediaType }
            if (existing >= 0) media[existing] = merged else media.add(merged)
            merged
        }
    }

    /** Upsert on (tmdbId, mediaType). */
    suspend fun upsert(entry: LocalMedia): LocalMedia = db.transaction {
        val existing = media.indexOfFirst { it.tmdbId == entry.tmdbId && it.mediaType == entry.mediaType }
        if (existing >= 0) {
            val merged = entry.copy(resolvedAt = epochMillis())
            media[existing] = merged
            merged
        } else {
            val merged = entry.copy(resolvedAt = epochMillis())
            media.add(merged)
            merged
        }
    }

    suspend fun find(tmdbId: Int, mediaType: String): LocalMedia? =
        db.query { media.find { it.tmdbId == tmdbId && it.mediaType == mediaType } }

    suspend fun reviewQueue(): List<LocalMedia> =
        db.query { media.filter { it.reviewState == "pending" } }

    suspend fun setReview(tmdbId: Int, mediaType: String, state: String) {
        db.transaction {
            val idx = media.indexOfFirst { it.tmdbId == tmdbId && it.mediaType == mediaType }
            if (idx >= 0) media[idx] = media[idx].copy(reviewState = state)
        }
    }

    suspend fun allMedia(): List<LocalMedia> = db.query { media.toList() }

    suspend fun count(): Int = db.query { media.size }

    /** Clears all stored TMDB resolution data — media entries, review queue, diagnostics. */
    suspend fun clearAll() = db.transaction { media.clear() }
}

class WatchlistRepo(private val db: StudioDb) {
    /** Creates a watchlist + ranked items in one write transaction. */
    suspend fun create(
        name: String,
        description: String?,
        coverColor: String?,
        isPublic: Boolean,
        sourceKind: String,
        sourcePostId: Long?,
        sourceParams: String?,
        orderingBy: String,
        items: List<LocalWatchlistItem>,
        unresolvedItems: List<LocalWatchlistItem> = emptyList()
    ): Long = db.transaction {
        val now = epochMillis()
        val id = nextId(watchlists) { it.watchlistId }
        watchlists.add(
            LocalWatchlist(
                watchlistId = id,
                name = cleanWatchlistTitle(name),
                description = description,
                coverColor = coverColor,
                isPublic = isPublic,
                sourceKind = sourceKind,
                sourcePostId = sourcePostId,
                sourceParams = sourceParams,
                orderingBy = orderingBy,
                createdAt = now,
                updatedAt = now
            )
        )
        items.forEachIndexed { index, item ->
            watchlistItems.add(
                item.copy(
                    id = nextId(watchlistItems) { it.id },
                    watchlistId = id,
                    rank = index + 1,
                    addedAt = now
                )
            )
        }
        unresolvedItems.forEach { item ->
            this@transaction.unresolvedItems.add(
                UnresolvedWatchlistItem(
                    id = nextId(this@transaction.unresolvedItems) { it.id },
                    watchlistId = id,
                    rank = item.rank,
                    title = item.title,
                    reason = "no_tmdb_match",
                    addedAt = now
                )
            )
        }
        id
    }

    suspend fun list(): List<LocalWatchlist> = db.query { watchlists.sortedByDescending { it.createdAt } }

    suspend fun itemsFor(watchlistId: Long): List<LocalWatchlistItem> =
        db.query { watchlistItems.filter { it.watchlistId == watchlistId }.sortedBy { it.rank } }

    suspend fun get(id: Long): LocalWatchlist? = db.query { watchlists.find { it.watchlistId == id } }

    suspend fun rename(id: Long, name: String) {
        db.transaction {
            val index = watchlists.indexOfFirst { it.watchlistId == id }
            if (index < 0) return@transaction
            watchlists[index] = watchlists[index].copy(
                name = cleanWatchlistTitle(name),
                updatedAt = epochMillis()
            )
        }
    }

    suspend fun updateWatchlist(id: Long, name: String? = null, description: String? = null, coverColor: String? = null) {
        db.transaction {
            val index = watchlists.indexOfFirst { it.watchlistId == id }
            if (index < 0) return@transaction
            val w = watchlists[index]
            watchlists[index] = w.copy(
                name = if (name != null) cleanWatchlistTitle(name) else w.name,
                description = description,
                coverColor = coverColor ?: w.coverColor,
                updatedAt = epochMillis()
            )
        }
    }

    suspend fun deleteItem(itemId: Long) {
        db.transaction {
            val item = watchlistItems.firstOrNull { it.id == itemId } ?: return@transaction
            val wlId = item.watchlistId
            watchlistItems.removeAll { it.id == itemId }
            // Re-rank remaining items
            val remaining = watchlistItems.filter { it.watchlistId == wlId }.sortedBy { it.rank }
            remaining.forEachIndexed { index, item ->
                val idx = watchlistItems.indexOfFirst { it.id == item.id }
                if (idx >= 0) watchlistItems[idx] = watchlistItems[idx].copy(rank = index + 1)
            }
        }
    }

    suspend fun deleteWatchlist(id: Long) {
        db.transaction {
            watchlists.removeAll { it.watchlistId == id }
            watchlistItems.removeAll { it.watchlistId == id }
            unresolvedItems.removeAll { it.watchlistId == id }
        }
    }

    suspend fun deleteAll() {
        db.transaction {
            watchlists.clear()
            watchlistItems.clear()
            unresolvedItems.clear()
        }
    }

    suspend fun markPublished(id: Long, backendId: Long, deepLink: String?) {
        db.transaction {
            val w = watchlists.firstOrNull { it.watchlistId == id } ?: return@transaction
            val updated = w.copy(
                publishedBackendId = backendId,
                shareDeepLink = deepLink,
                publishedAt = epochMillis(),
                updatedAt = epochMillis()
            )
            watchlists[watchlists.indexOf(w)] = updated
        }
    }

    suspend fun diagnostics(): List<WatchlistDiagnostics> = db.query {
        val mediaIndex = media.associateBy { (it.tmdbId to it.mediaType) }
        val storedUnresolved = unresolvedItems.groupBy { it.watchlistId }
        watchlists.map { wl ->
            val items = watchlistItems.filter { it.watchlistId == wl.watchlistId }.sortedBy { it.rank }
            val resolved = items.count { it.tmdbId != 0 }
            val unresolvedItemsList = mutableListOf<UnresolvedItem>()
            var pendingReview = 0
            var rejected = 0

            for (item in items) {
                if (item.tmdbId == 0) {
                    unresolvedItemsList += UnresolvedItem(item.rank, item.title, "no_tmdb_match")
                } else {
                    val m = mediaIndex[item.tmdbId to item.mediaType]
                    when {
                        m == null -> unresolvedItemsList += UnresolvedItem(item.rank, item.title, "missing_media_record")
                        m.reviewState == "pending" -> pendingReview++
                        m.reviewState == "rejected" -> {
                            rejected++
                            unresolvedItemsList += UnresolvedItem(item.rank, item.title, "rejected")
                        }
                    }
                }
            }

            // Include items that were filtered out during watchlist creation
            val storedForWatchlist = storedUnresolved[wl.watchlistId] ?: emptyList()
            for (item in storedForWatchlist) {
                unresolvedItemsList += UnresolvedItem(item.rank, item.title, item.reason)
            }

            WatchlistDiagnostics(
                watchlist = wl,
                totalItems = items.size + storedForWatchlist.size,
                resolvedCount = resolved,
                unresolvedCount = unresolvedItemsList.size,
                pendingReviewCount = pendingReview,
                rejectedCount = rejected,
                unresolvedItems = unresolvedItemsList
            )
        }
    }
}

fun <T> nextId(items: List<T>, selector: (T) -> Long): Long =
    (items.maxOfOrNull(selector) ?: 0L) + 1L

class SocialPostRepo(private val db: StudioDb) {
    suspend fun create(post: SocialPostRun): Long = db.transaction {
        val id = nextId(socialPosts) { it.postId }
        socialPosts.add(post.copy(postId = id, createdAt = epochMillis(), updatedAt = epochMillis()))
        id
    }

    suspend fun updateStatus(
        postId: Long,
        status: String,
        schedulingProvider: String? = null,
        scheduledAt: String? = null,
        error: String? = null
    ) {
        db.transaction {
            val i = socialPosts.indexOfFirst { it.postId == postId }
            if (i < 0) return@transaction
            val p = socialPosts[i]
            socialPosts[i] = p.copy(
                status = status,
                schedulingProvider = schedulingProvider ?: p.schedulingProvider,
                scheduledAt = scheduledAt ?: p.scheduledAt,
                lastError = error ?: p.lastError,
                lastErrorAt = if (error != null) epochMillis() else p.lastErrorAt,
                updatedAt = epochMillis()
            )
        }
    }

    suspend fun updateCopyLines(postId: Long, copyLines: String) {
        db.transaction {
            val i = socialPosts.indexOfFirst { it.postId == postId }
            if (i < 0) return@transaction
            socialPosts[i] = socialPosts[i].copy(
                copyLines = copyLines,
                updatedAt = epochMillis()
            )
        }
    }

    suspend fun byWatchlist(watchlistId: Long): List<SocialPostRun> =
        db.query { socialPosts.filter { it.watchlistId == watchlistId }.sortedBy { it.createdAt } }

    suspend fun get(postId: Long): SocialPostRun? =
        db.query { socialPosts.find { it.postId == postId } }
}

class AssetRepo(private val db: StudioDb) {
    /** Stores the row; if bytes provided they are snapshotted under a blob key. */
    suspend fun saveWithBytes(row: GeneratedAsset, bytes: ByteArray?): Long = db.transaction {
        val id = nextId(generatedAssets) { it.id }
        val key = bytes?.let { b ->
            val k = "asset:$id"
            assetBlobs[k] = bytesToBase64(b)
            k
        }
        generatedAssets.add(row.copy(id = id, bytesKey = key ?: row.bytesKey))
        id
    }

    suspend fun byRun(postId: Long): List<GeneratedAsset> =
        db.query { generatedAssets.filter { it.postId == postId }.sortedBy { it.frameIndex } }

    /**
     * Replaces the snapshot for the same run/frame/role/platform (row id preserved).
     * Returns the existing id without writing when the bytes are unchanged.
     */
    suspend fun upsertSnapshot(row: GeneratedAsset, bytes: ByteArray): Long = db.transactionIfChanged {
        val existing = generatedAssets.find {
            it.postId == row.postId && it.frameIndex == row.frameIndex &&
                it.cardRole == row.cardRole && it.platform.equals(row.platform, ignoreCase = true)
        }
        val encoded = bytesToBase64(bytes)
        if (existing == null) {
            val id = nextId(generatedAssets) { it.id }
            val key = "asset:$id"
            assetBlobs[key] = encoded
            generatedAssets.add(row.copy(id = id, bytesKey = key))
            return@transactionIfChanged id to true
        }
        if (assetBlobs[existing.bytesKey] == encoded) return@transactionIfChanged existing.id to false
        existing.bytesKey.takeIf { it.isNotBlank() }?.let { assetBlobs.remove(it) }
        val key = existing.bytesKey.ifBlank { "asset:${existing.id}" }
        assetBlobs[key] = encoded
        val idx = generatedAssets.indexOfFirst { it.id == existing.id }
        generatedAssets[idx] = row.copy(id = existing.id, bytesKey = key, createdAt = existing.createdAt)
        existing.id to true
    }

    suspend fun byWatchlist(watchlistId: Long): List<GeneratedAsset> =
        db.query { generatedAssets.filter { it.watchlistId == watchlistId }.sortedBy { it.id } }

    suspend fun bytesFor(bytesKey: String?): ByteArray? {
        if (bytesKey.isNullOrBlank()) return null
        return db.query { assetBlobs[bytesKey]?.let { runCatching { base64ToBytes(it) }.getOrNull() } }
    }
}
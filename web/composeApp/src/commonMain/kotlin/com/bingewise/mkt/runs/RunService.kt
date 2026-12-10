package com.bingewise.mkt.runs

import com.bingewise.mkt.local.db.AssetRepo
import com.bingewise.mkt.local.db.SocialPostRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.local.model.SocialPostRun
import com.bingewise.mkt.local.util.epochMillis
import com.bingewise.mkt.model.PlatformPreset
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/**
 * Creates publish-ready runs for a generated watchlist and snapshots rendered assets
 * into `generated_assets`. Swiper skeleton: cover (frame 0) + HERO bodies + optional CTA.
 * Snapshot rule (§9): assets are publish-time snapshots; only still-draft runs re-render.
 */
class RunService(private val db: StudioDb) {
    private val json = Json { ignoreUnknownKeys = true }

    /**
     * Creates runs for a watchlist. If [selectedItemIds] is provided, only those items
     * (in the given order) are included. Otherwise all items are used.
     * If [customCopy] is provided per format, it overrides the auto-generated copy.
     */
    suspend fun createForWatchlist(
        watchlistId: Long,
        formats: List<PostFormat>,
        selectedCoverVariants: Map<PostFormat, com.bingewise.mkt.model.StoryCardVariant> = emptyMap(),
        selectedPlatforms: Map<PostFormat, com.bingewise.mkt.model.PlatformPreset> = emptyMap(),
        selectedItemIds: List<Long>? = null,
        customCopy: Map<PostFormat, CopyLines>? = null
    ): List<SocialPostRun> {
        if (formats.isEmpty()) return emptyList()
        val allItems = WatchlistRepo(db).itemsFor(watchlistId)
        val items = selectedItemIds?.mapNotNull { id -> allItems.find { it.id == id } } ?: allItems
        val itemCount = items.size
        val name = WatchlistRepo(db).get(watchlistId)?.name ?: "Watchlist"
        val repo = SocialPostRepo(db)
        formats.forEach { format ->
            val coverVariant = selectedCoverVariants[format]
                ?.takeIf { it in format.coverVariants }
                ?: format.defaultCoverVariant
            // Frame count = list length, capped at max.
            // For TRY_THESE, the cover item (first) is excluded from body frames.
            // For SPOTLIGHT/VERSUS, fixed counts (1 and 2).
            val platform = selectedPlatforms[format] ?: format.defaultPlatform
            val bodyCount = when (format) {
                PostFormat.TRY_THESE -> (itemCount - 1).coerceAtMost(MAX_FRAMES)
                PostFormat.SPOTLIGHT -> 1
                PostFormat.VERSUS -> 2
                else -> itemCount.coerceAtMost(MAX_FRAMES)
            }
            repo.create(
                SocialPostRun(
                    watchlistId = watchlistId,
                    postFormat = format.name,
                    platform = platform.label,
                    coverVariant = coverVariant.name,
                    badgeMode = format.badgeMode,
                    frameCount = 1 + bodyCount + if (format.needsCta) 1 else 0,
                    needsCta = format.needsCta,
                    copyLines = json.encodeToString(customCopy?.get(format) ?: copyLines(format, name, bodyCount)),
                    itemIds = items.map { it.id },
                    status = "draft"
                )
            )
        }
        return repo.byWatchlist(watchlistId)
    }

    /** Snapshots the rendered cover PNG for one platform into a generated_assets row. */
    suspend fun snapshotCover(run: SocialPostRun, platform: PlatformPreset, png: ByteArray): Long =
        AssetRepo(db).upsertSnapshot(
            row = generatedAsset(run, platform, frameIndex = 0, cardRole = "cover"),
            bytes = png
        )

    /** Snapshots a body (pick) frame PNG for one platform into a generated_assets row. */
    suspend fun snapshotFrame(run: SocialPostRun, platform: PlatformPreset, frameIndex: Int, png: ByteArray): Long =
        AssetRepo(db).upsertSnapshot(
            row = generatedAsset(run, platform, frameIndex, "body"),
            bytes = png
        )

    /** Snapshots the CTA frame PNG (last frame) for one platform. */
    suspend fun snapshotCta(run: SocialPostRun, platform: PlatformPreset, png: ByteArray): Long =
        AssetRepo(db).upsertSnapshot(
            row = generatedAsset(run, platform, run.frameCount - 1, "cta"),
            bytes = png
        )

    private fun generatedAsset(run: SocialPostRun, platform: PlatformPreset, frameIndex: Int, cardRole: String) =
        GeneratedAsset(
            postId = run.postId,
            watchlistId = run.watchlistId,
            frameIndex = frameIndex,
            cardRole = cardRole,
            templateId = run.coverVariant,
            platform = platform.label,
            width = platform.width,
            height = platform.height,
            bytesKey = "",
            mimeType = "image/png",
            status = "draft",
            createdAt = epochMillis()
        )

    suspend fun markQueued(postId: Long, provider: String, scheduledAtIso: String?) =
        SocialPostRepo(db).updateStatus(postId, "queued", provider, scheduledAtIso)

    suspend fun markPublished(postId: Long) = SocialPostRepo(db).updateStatus(postId, "published")

    suspend fun markFailed(postId: Long, error: String) =
        SocialPostRepo(db).updateStatus(postId, "failed", error = error)

    suspend fun updateCopyLines(postId: Long, copy: CopyLines) {
        SocialPostRepo(db).updateCopyLines(postId, json.encodeToString(copy))
    }

    private fun copyLines(format: PostFormat, name: String, count: Int): CopyLines = when (format) {
        PostFormat.COUNTDOWN -> CopyLines(
            eyebrow = "WATCHLIST · CURATED",
            headline = "${count} picks, ranked",
            cta = "Open the full watchlist"
        )
        PostFormat.TRY_THESE -> CopyLines(
            eyebrow = "WATCHLIST · $name",
            headline = "If you like this vibe, try these $count.",
            cta = "Open the full watchlist"
        )
        PostFormat.SPOTLIGHT -> CopyLines(
            eyebrow = "WATCHLIST · $name",
            headline = "One to watch tonight",
            cta = "Add to your watchlist"
        )
        PostFormat.VERSUS -> CopyLines(
            eyebrow = "WATCHLIST · $name",
            headline = "Which one wins?",
            cta = "Open the full watchlist"
        )
        PostFormat.THEME -> CopyLines(
            eyebrow = "WATCHLIST · $name",
            headline = "Hidden gems from $name",
            cta = null
        )
        PostFormat.BUNDLE -> CopyLines(
            eyebrow = "WATCHLIST · $name",
            headline = "The bundle: $name",
            cta = null
        )
    }

    companion object {
        /** Global max frame cap — list length determines actual count, never exceeds this. */
        const val MAX_FRAMES: Int = 8
    }
}

@Serializable
data class CopyLines(
    val eyebrow: String = "",
    val headline: String = "",
    val cta: String? = null
)
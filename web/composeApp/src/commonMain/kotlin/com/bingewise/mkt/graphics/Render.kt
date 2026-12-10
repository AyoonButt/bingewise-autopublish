package com.bingewise.mkt.graphics

import com.bingewise.mkt.model.StoryCardVariant

/**
 * Everything the Skia renderer needs, platform-agnostic. Posters are raw
 * encoded bytes (parallel to [posterCount]); null = draw a placeholder block.
 * [backdrops] holds landscape artwork when available (renderers fall back to
 * posters when a backdrop slot is empty).
 *
 * CTA assets (from bingewise-autopublish):
 * - [logoBytes]: BingeWise logo PNG
 * - [appStoreBadgeBytes]: Apple App Store badge PNG
 * - [googlePlayBadgeBytes]: Google Play badge PNG
 */
data class RenderStoryCardInput(
    val width: Int,
    val height: Int,
    val accent: Int,
    val watchlistName: String,
    val itemCount: Int,
    val seed: Int,
    val variant: StoryCardVariant = StoryCardVariant.COLLAGE,
    val posters: List<ByteArray?> = emptyList(),
    val backdrops: List<ByteArray?> = emptyList(),
    val itemTitles: List<String> = emptyList(),
    val itemYears: List<Int?> = emptyList(),
    val itemRatings: List<Double?> = emptyList(),
    val description: String? = null,
    val logoBytes: ByteArray? = null,
    val appStoreBadgeBytes: ByteArray? = null,
    val googlePlayBadgeBytes: ByteArray? = null,
    val ctaText: String = "Open the full watchlist"
) {
    val posterCount: Int get() = posters.size
}

/** Renders a story-card polaroid composition to an encoded PNG (wasmJs: Skia). */
expect fun renderStoryCard(input: RenderStoryCardInput): ByteArray

/**
 * Scales a captured 1080x1920 story PNG into an exact platform box.
 * (See the legacy [renderStoryCard] keepers below.)
 */
expect fun resizeStoryPng(bytes: ByteArray, width: Int, height: Int): ByteArray

/**
 * CTA asset bundle — loaded once and passed to [RenderStoryCardInput].
 * Platform-specific: wasmJs loads from resources/ on the classpath.
 */
data class CtaAssets(
    val logoBytes: ByteArray?,
    val appStoreBadgeBytes: ByteArray?,
    val googlePlayBadgeBytes: ByteArray?
)

/** Loads the three CTA PNGs (logo + store badges) from platform resources. */
expect fun loadCtaAssets(): CtaAssets

/** Async version for wasmJs — loads resources via fetch(). Returns null if unavailable. */
expect suspend fun loadCtaAssetsAsync(): CtaAssets?
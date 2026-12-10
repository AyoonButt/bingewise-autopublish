package com.bingewise.mkt.runs

import com.bingewise.mkt.model.PlatformPreset
import com.bingewise.mkt.model.StoryCardVariant

/**
 * The six editorial post formats (code enum, never a table). Tables only store the
 * resolved string. Maps `post_formats_design.md` §3 / §4.
 */
enum class PostFormat(
    val intent: String,
    val defaultPlatform: PlatformPreset,
    val badgeMode: String,
    val needsCta: Boolean,
    val coverVariants: List<StoryCardVariant>
) {
    COUNTDOWN(
        "Top-N — rank is the message",
        PlatformPreset.INSTAGRAM, "rank", true,
        StoryCardVariant.entries.filter { it != StoryCardVariant.CTA }
    ),
    TRY_THESE(
        "Anchor-led — if you like X, try Y",
        PlatformPreset.INSTAGRAM, "none", true,
        StoryCardVariant.entries.filter { it != StoryCardVariant.CTA }
    ),
    SPOTLIGHT(
        "One pick per post, deeper why",
        PlatformPreset.TIKTOK, "none", true,
        StoryCardVariant.entries.filter { it != StoryCardVariant.CTA }
    ),
    VERSUS(
        "Two picks compared",
        PlatformPreset.INSTAGRAM, "labels", true,
        StoryCardVariant.entries.filter { it != StoryCardVariant.CTA }
    ),
    THEME(
        "Hidden-gems batch, no order value",
        PlatformPreset.PINTEREST, "none", false,
        StoryCardVariant.entries.filter { it != StoryCardVariant.CTA }
    ),
    BUNDLE(
        "Genre / decade / franchise / awards",
        PlatformPreset.PINTEREST, "small", false,
        StoryCardVariant.entries.filter { it != StoryCardVariant.CTA }
    )
}

val PostFormat.defaultCoverVariant: StoryCardVariant
    get() = coverVariants.first()

/** §4 default body frames when a variant sits in the cover slot. */
fun defaultCoverFrames(variant: StoryCardVariant): Int = when (variant) {
    StoryCardVariant.HERO -> 1
    StoryCardVariant.EDITORIAL_SPREAD -> 3
    StoryCardVariant.PODIUM_3D -> 3
    StoryCardVariant.FAN -> 5
    StoryCardVariant.MARQUEE_LIGHTBOX -> 7
    StoryCardVariant.RED_CARPET_GALLERY -> 6
    StoryCardVariant.POLAROID_SCATTER -> 5
    StoryCardVariant.VHS_RETRO -> 5
    StoryCardVariant.FILM_STRIP -> 6
    StoryCardVariant.STREAMING_UI -> 6
    StoryCardVariant.COLLAGE -> 5
    StoryCardVariant.CTA -> 1 // CTA is always a single frame, never used as cover
}
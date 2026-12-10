package com.bingewise.mkt.model

/**
 * Available story card designs. Each maps to a pixel layout in the Skia
 * renderer, mirroring the in-app WatchlistStoryCard variants.
 *
 * CTA variant: splash screen with logo, watchlist name, CTA text,
 * and store badges (App Store + Google Play). Uses assets from
 * bingewise-autopublish.
 */
enum class StoryCardVariant(val label: String) {
    COLLAGE("Collage"),
    HERO("Hero"),
    FAN("Fan"),
    MARQUEE_LIGHTBOX("Marquee Lightbox"),
    RED_CARPET_GALLERY("Red Carpet Gallery"),
    EDITORIAL_SPREAD("Editorial Spread"),
    POLAROID_SCATTER("Polaroid Scatter"),
    PODIUM_3D("Podium 3D"),
    VHS_RETRO("VHS Retro"),
    FILM_STRIP("Film Strip"),
    STREAMING_UI("Streaming UI"),
    CTA("Call to Action")
}
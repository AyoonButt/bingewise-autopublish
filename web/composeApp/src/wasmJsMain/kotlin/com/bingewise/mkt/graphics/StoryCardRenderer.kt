package com.bingewise.mkt.graphics

import com.bingewise.mkt.model.StoryCardVariant
import org.jetbrains.skia.Data
import org.jetbrains.skia.EncodedImageFormat
import org.jetbrains.skia.Surface

/** Dispatches a story-card render to the Skia implementation for [input.variant]. */
actual fun renderStoryCard(input: RenderStoryCardInput): ByteArray {
    val surface = Surface.makeRasterN32Premul(input.width, input.height)
    val painter = CardPainter(surface.canvas, input.width, input.height)

    when (input.variant) {
        StoryCardVariant.COLLAGE -> painter.renderFramed(input, fan = false)
        StoryCardVariant.FAN -> painter.renderFramed(input, fan = true)
        StoryCardVariant.HERO -> painter.renderHero(input)
        StoryCardVariant.PODIUM_3D -> painter.renderPodium3D(input)
        StoryCardVariant.STREAMING_UI -> painter.renderStreamingUi(input)
        StoryCardVariant.MARQUEE_LIGHTBOX -> painter.renderMarqueeLightbox(input)
        StoryCardVariant.RED_CARPET_GALLERY -> painter.renderRedCarpetGallery(input)
        StoryCardVariant.EDITORIAL_SPREAD -> painter.renderEditorialSpread(input)
        StoryCardVariant.VHS_RETRO -> painter.renderVhsRetro(input)
        StoryCardVariant.FILM_STRIP -> painter.renderFilmStrip(input)
        StoryCardVariant.POLAROID_SCATTER -> return renderPolaroidScatter(input)
        StoryCardVariant.CTA -> painter.renderCtaFrame(input)
    }

    val data: Data? = surface.makeImageSnapshot().encodeToData(EncodedImageFormat.PNG)
    surface.close()
    return data?.bytes ?: ByteArray(0)
}
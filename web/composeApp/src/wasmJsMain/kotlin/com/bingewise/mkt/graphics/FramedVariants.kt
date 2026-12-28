package com.bingewise.mkt.graphics

import org.jetbrains.skia.Image
import org.jetbrains.skia.Rect

/**
 * Shared framed shell (header / poster area / title block / footer) used by
 * COLLAGE and FAN. Returns the centered content area the poster layout draws
 * into, after drawing the chrome.
 */
private fun CardPainter.framedChrome(
    input: RenderStoryCardInput,
    content: (gw: Float, gh: Float, ox: Float, oy: Float) -> Unit
) {
    val padX = sx(72f)
    val padY = sy(72f)
    val maxW = (w - padX * 2f).coerceAtLeast(1f)

    val headerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val headerLH = headerFont.safeLineHeight()
    storyHeader(padY + headerLH / 2f)

    val spacer = sy(56f)
    val nameFont = font(fz(68f), weight = org.jetbrains.skia.FontWeight.BLACK)
    val nameLH = nameFont.safeLineHeight()
    val descFont = font(fz(32f))
    val dLH = descFont.safeLineHeight()
    val descLines = input.description?.takeIf { it.isNotBlank() }?.let {
        wrapFitText(it, maxW, { textWidth(descFont, it) }, 3)
    }
    val pillFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val pillH = 2f * sx(14f) + pillFont.safeLineHeight()
    val showPill = input.itemCount > 1
    val titleH = nameLH * 2 +
        (if (descLines != null) sx(20f) + dLH * descLines.size + sx(20f) else sx(20f)) +
        (if (showPill) pillH else 0f)

    val footerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.MEDIUM)
    val footerLH = footerFont.safeLineHeight()

    val contentTop = padY + headerLH + spacer
    val contentH = (h - padY - footerLH - spacer * 2f - titleH - contentTop).coerceAtLeast(1f)
    val gw = (w - padX * 2f).coerceAtLeast(1f)

    content(gw, contentH, padX, contentTop)

    storyTitleBlock(
        input.accent, input.watchlistName, input.description, input.itemCount,
        centerY = contentTop + contentH + spacer + titleH / 2f,
        maxW = maxW
    )
    storyFooter(contentTop + contentH + spacer + titleH + spacer + footerLH / 2f, maxW)
}

internal fun CardPainter.storyPosterCard(image: Image?, dst: Rect, corner: Float) {
    rrect(dst.left, dst.top, dst.width, dst.height, corner, fill(withAlpha(0xFFFFFFFF.toInt(), 0.08f)))
    if (image != null) {
        canvas.save()
        canvas.clipRRect(
            org.jetbrains.skia.RRect.makeXYWH(dst.left, dst.top, dst.width, dst.height, corner, corner)
        )
        imageCover(image, dst)
        canvas.restore()
    } else {
        val f = font(sx(80f), weight = org.jetbrains.skia.FontWeight.BLACK)
        textVCentered("?", dst.left + dst.width / 2f, dst.top + dst.height / 2f, f, fill(withAlpha(0xFFFFFFFF.toInt(), 0.3f)))
    }
}

internal fun CardPainter.renderFramed(input: RenderStoryCardInput, fan: Boolean) {
    sharedBackground(input.accent)
    // Match WatchlistStoryCard.kt's poster caps before layout math: FAN uses
    // `posters.take(4)` and COLLAGE/FILM_STRIP receive `items.take(12)`.
    val shownCount = input.posterCount.coerceAtMost(if (fan) 4 else 12)
    framedChrome(input) { gw, gh, ox, oy ->
        val spacing = sx(16f)
        if (fan) {
            val poses = fanLayout(shownCount, gw, gh, sx(40f))
            poses.forEachIndexed { i, pose ->
                val img = decodeImage(input.posters.getOrNull(i))
                canvas.save()
                canvas.translate(ox + pose.x, oy + pose.y)
                canvas.rotate(pose.rotation, 0f, 0f)
                canvas.translate(0f, sx(40f) / 2f)
                val dst = Rect.makeXYWH(-pose.w / 2f, -pose.h / 2f, pose.w, pose.h)
                rrectShadow(dst.left, dst.top, dst.width, dst.height, sx(28f), 0f, sy(24f), sx(32f), 1f, 0x66000000.toInt())
                storyPosterCard(img, dst, sx(12f))
                canvas.restore()
            }
        } else {
            collageLayout(shownCount, gw, gh, spacing).forEachIndexed { i, box ->
                val img = decodeImage(input.posters.getOrNull(i))
                val dst = Rect.makeXYWH(ox + box.x, oy + box.y, box.w, box.h)
                storyPosterCard(img, dst, sx(12f))
            }
        }
    }
}
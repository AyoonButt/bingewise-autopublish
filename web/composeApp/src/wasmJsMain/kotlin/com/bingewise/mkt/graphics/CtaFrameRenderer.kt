package com.bingewise.mkt.graphics

import org.jetbrains.skia.Font
import org.jetbrains.skia.FontWeight
import org.jetbrains.skia.Rect

/**
 * CTA frame renderer — splash screen with logo, watchlist name, CTA text,
 * and store badges (App Store + Google Play).
 *
 * Matches the end card from bingewise-autopublish's niche_styler.py:
 * - Darkened background
 * - BingeWise logo centered
 * - Tagline below logo
 * - Store badges side by side
 */
internal fun CardPainter.renderCtaFrame(
    input: RenderStoryCardInput
) {
    // Dark background with accent gradient
    canvas.drawRect(
        Rect.makeWH(w.toFloat(), h.toFloat()),
        vGrad(0f, h.toFloat(), withAlpha(input.accent, 0.35f), 0xFF0E0E13.toInt(), 0xFF0E0E13.toInt(), withAlpha(input.accent, 0.45f))
    )

    val padX = sx(72f)
    val padY = sy(72f)
    val maxW = (w - padX * 2f).coerceAtLeast(1f)

    // Helper: line height with fallback when Skia metrics return 0
    fun lineHeight(font: Font): Float {
        val m = font.metrics
        val a = if (m.ascent != 0f) -m.ascent else font.size * 0.8f
        val d = if (m.descent != 0f) m.descent else font.size * 0.2f
        return a + d
    }

    // Header
    val headerFont = font(fz(28f), weight = FontWeight.BOLD)
    storyHeader(padY + lineHeight(headerFont) / 2f)

    // Footer
    val footerFont = font(fz(28f), weight = FontWeight.MEDIUM)
    val footerCenter = h - padY - lineHeight(footerFont) / 2f
    storyFooter(footerCenter, maxW)

    // Center content area
    val centerY = h * 0.42f

    // Logo (from input)
    val logoImage = decodeImage(input.logoBytes)
    if (logoImage != null) {
        val logoW = sx(200f)
        val logoH = logoW * logoImage.height / logoImage.width
        val logoX = cx - logoW / 2f
        val logoY = centerY - logoH - sy(40f)
        imageCover(logoImage, Rect.makeXYWH(logoX, logoY, logoW, logoH))
    }

    // CTA text (from input.ctaText)
    val textToDraw = input.ctaText.ifBlank { "Open the full watchlist" }
    val ctaFont = font(fz(36f), weight = FontWeight.MEDIUM)
    val ctaY = centerY + sy(40f)
    textCentered(textToDraw, cx, ctaY, ctaFont, fill(withAlpha(0xFFFFFFFF.toInt(), 0.9f)))

    // Website URL
    val urlFont = font(fz(24f), weight = FontWeight.NORMAL)
    val urlY = ctaY + lineHeight(ctaFont) + sy(16f)
    textCentered("bingewise.net", cx, urlY, urlFont, fill(withAlpha(0xFFFFFFFF.toInt(), 0.6f)))

    // Store badges (from input)
    val appStoreImage = decodeImage(input.appStoreBadgeBytes)
    val googlePlayImage = decodeImage(input.googlePlayBadgeBytes)

    if (appStoreImage != null && googlePlayImage != null) {
        val badgeH = sy(80f)
        val appStoreW = badgeH * appStoreImage.width / appStoreImage.height
        val googlePlayW = badgeH * googlePlayImage.width / googlePlayImage.height
        val gap = sx(24f)
        val totalW = appStoreW + gap + googlePlayW
        val badgeY = urlY + lineHeight(urlFont) + sy(24f)
        val startX = cx - totalW / 2f

        imageCover(appStoreImage, Rect.makeXYWH(startX, badgeY, appStoreW, badgeH))
        imageCover(googlePlayImage, Rect.makeXYWH(startX + appStoreW + gap, badgeY, googlePlayW, badgeH))
    }
}

package com.bingewise.mkt.graphics

import org.jetbrains.skia.Font
import org.jetbrains.skia.FontWeight
import org.jetbrains.skia.Path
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

    // Website URL — high-contrast pill/button with accent arrow badge.
    val urlText = "bingewise.net"
    val urlFont = font(fz(54f), weight = FontWeight.BOLD)
    val urlTw = textWidth(urlFont, urlText)
    val iconD = sx(54f)
    val iconGap = sx(20f)
    val urlPadX = sx(44f)
    val pillH = sy(118f)
    val pillW = (urlTw + iconD + iconGap + urlPadX * 2f).coerceAtMost(maxW)
    val pillX = cx - pillW / 2f
    val pillY = ctaY + lineHeight(ctaFont) + sy(22f)
    rrect(pillX, pillY, pillW, pillH, pillH / 2f, fill(0xFFFFFFFF.toInt()))
    strokeRRect(
        pillX, pillY, pillW, pillH, pillH / 2f,
        stroke(mixColor(input.accent, 0xFFFFFFFF.toInt(), 0.55f), sx(3f))
    )
    val iconCx = pillX + urlPadX + iconD / 2f
    val iconCy = pillY + pillH / 2f
    circle(iconCx, iconCy, iconD / 2f, fill(input.accent))
    val arrowW = sx(12f)
    val arrowH = sx(10f)
    val arrow = Path().apply {
        moveTo(iconCx - arrowW, iconCy)
        lineTo(iconCx, iconCy - arrowH)
        lineTo(iconCx, iconCy - arrowH / 2f)
        lineTo(iconCx + arrowW, iconCy - arrowH / 2f)
        lineTo(iconCx + arrowW, iconCy + arrowH / 2f)
        lineTo(iconCx, iconCy + arrowH / 2f)
        lineTo(iconCx, iconCy + arrowH)
        closePath()
    }
    canvas.drawPath(arrow, fill(0xFFFFFFFF.toInt()))
    val textX = iconCx + iconD / 2f + iconGap + urlTw / 2f
    textVCentered(urlText, textX, iconCy, urlFont, fill(0xFF181626.toInt()))

    // Store badges (from input)
    val appStoreImage = decodeImage(input.appStoreBadgeBytes)
    val googlePlayImage = decodeImage(input.googlePlayBadgeBytes)

    if (appStoreImage != null && googlePlayImage != null) {
        val badgeH = sy(80f)
        val appStoreW = badgeH * appStoreImage.width / appStoreImage.height
        val googlePlayW = badgeH * googlePlayImage.width / googlePlayImage.height
        val gap = sx(24f)
        val totalW = appStoreW + gap + googlePlayW
        val badgeY = pillY + pillH + sy(34f)
        val startX = cx - totalW / 2f

        imageCover(appStoreImage, Rect.makeXYWH(startX, badgeY, appStoreW, badgeH))
        imageCover(googlePlayImage, Rect.makeXYWH(startX + appStoreW + gap, badgeY, googlePlayW, badgeH))
    }
}

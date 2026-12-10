package com.bingewise.mkt.graphics

import org.jetbrains.skia.Font
import org.jetbrains.skia.FontWeight
import org.jetbrains.skia.Rect

/** Shared accent-tinted dark background used by the framed variants. */
fun CardPainter.sharedBackground(accent: Int) {
    canvas.drawRect(
        Rect.makeWH(w.toFloat(), h.toFloat()),
        vGrad(0f, h.toFloat(), withAlpha(accent, 0.35f), 0xFF0E0E13.toInt(), 0xFF0E0E13.toInt(), withAlpha(accent, 0.45f))
    )
}

/** "BINGEWISE" masthead in the framed layouts. */
fun CardPainter.storyHeader(centerY: Float, color: Int = 0xD9FFFFFF.toInt()) {
    val f = font(fz(28f), weight = FontWeight.BOLD)
    textSpacedCentered("BINGEWISE", cx, centerY, f, fill(color), sx(10f))
}

/** Safe line-height calculation that falls back to estimated values when Skia metrics are zero. */
private fun safeLH(font: Font): Float {
    val m = font.metrics
    val a = if (m.ascent != 0f) -m.ascent else font.size * 0.8f
    val d = if (m.descent != 0f) m.descent else font.size * 0.2f
    return a + d
}

private fun safeAscent(font: Font): Float {
    val a = font.metrics.ascent
    return if (a != 0f) a else -(font.size * 0.8f)
}

private fun safeDescent(font: Font): Float {
    val d = font.metrics.descent
    return if (d != 0f) d else font.size * 0.2f
}

private fun CardPainter.countPill(accent: Int, count: Int, centerY: Float, maxW: Float) {
    val text = "$count TITLES"
    val f = font(fz(28f), weight = FontWeight.BOLD)
    val tw = textWidth(f, text) + sx(3f) * (text.length - 1)
    val padX = sx(36f)
    val padY = sx(14f)
    val pillW = tw + padX * 2f
    val pillH = padY * 2f + safeLH(f)
    rrect(cx - pillW / 2f, centerY - pillH / 2f, pillW, pillH, pillH / 2f, fill(withAlpha(accent, 0.85f)))
    textSpacedCentered(text, cx, centerY - (safeAscent(f) + safeDescent(f)) / 2f, f, fill(0xFFFFFFFF.toInt()), sx(3f))
}

/**
 * Shared title block: watchlist name (up to 2 lines), optional description
 * (up to 3 lines) and an "N TITLES" accent pill, all stacked centered on
 * [centerY].
 */
fun CardPainter.storyTitleBlock(
    accent: Int,
    name: String,
    description: String?,
    count: Int,
    centerY: Float,
    maxW: Float
) {
    val nameFont = font(fz(68f), weight = FontWeight.BLACK)
    val descFont = font(fz(32f))
    val nameLH = safeLH(nameFont)
    val dLH = safeLH(descFont)

    val nameLines = wrapFitText(name, maxW, { textWidth(nameFont, it) }, 2)
    val descLines = description?.takeIf { it.isNotBlank() }?.let {
        wrapFitText(it, maxW, { textWidth(descFont, it) }, 3)
    }

    val gap = sx(20f).coerceAtLeast(0f)
    val descGap = if (descLines != null) sx(20f) else 0f
    val pillH = 2f * sx(14f) + safeLH(nameFont)
    val showPill = count > 1
    val total = (nameLH * nameLines.size) +
        (if (descLines != null) gap + dLH * descLines.size else 0f) +
        (if (descLines != null) descGap else gap) +
        (if (showPill) pillH else 0f)

    var y = centerY - total / 2f - safeAscent(nameFont)
    for (line in nameLines) {
        textCentered(line, cx, y, nameFont, fill(0xFFFFFFFF.toInt()))
        y += nameLH
    }
    if (descLines != null) {
        y += gap
        for (line in descLines) {
            textCentered(line, cx, y, descFont, fill(withAlpha(0xFFFFFFFF.toInt(), 0.8f)))
            y += dLH
        }
        y += descGap
    } else {
        y += gap
    }
    if (showPill) {
        countPill(accent, count, y + pillH / 2f, maxW)
    }
}

/** "Check out this watchlist on BingeWise" footer line. */
fun CardPainter.storyFooter(centerY: Float, maxW: Float) {
    val f = font(fz(28f), weight = FontWeight.MEDIUM)
    textVCentered("Check out this watchlist on BingeWise", cx, centerY, f, fill(withAlpha(0xFFFFFFFF.toInt(), 0.7f)))
}
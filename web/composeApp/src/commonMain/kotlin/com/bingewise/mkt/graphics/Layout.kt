package com.bingewise.mkt.graphics

import kotlin.math.abs
import kotlin.math.min

/** One polaroid photo placement inside the scatter area, in px. */
data class PolaroidSpec(
    val left: Float,
    val top: Float,
    val width: Float,
    val height: Float,
    val rotation: Float
)

/**
 * Port of the in-app `PolaroidScatterLayout` maths: per-watchlist-index pseudo
 * random scatter (deterministic on [seed]) sized by item count so the frame
 * stays filled.
 */
fun polaroidScatter(count: Int, canvasW: Int, canvasH: Int, seed: Int = 0): List<PolaroidSpec> {
    val topPad = canvasH * 0.09375f   // 180/1920
    val bottomPad = canvasH * 0.1458f // 280/1920
    val regionH = canvasH - topPad - bottomPad
    val halfW = canvasW / 2f
    val halfH = regionH / 2f

    val baseW = when {
        count <= 2 -> 430f
        count <= 4 -> 370f
        count <= 6 -> 320f
        count <= 9 -> 280f
        else -> 250f
    }

    return List(count) { index ->
        val mix = seed.toLong() * 31L + index
        val s1 = ((mix * 37L + 11L) % 100L).toInt()
        val s2 = ((mix * 13L + 29L) % 100L).toInt()
        val s3 = ((mix * 23L + 47L) % 100L).toInt()
        val s4 = ((mix * 31L + 7L) % 100L).toInt()

        val width = baseW * (0.78f + s1 * 0.005f)
        val cardH = width / 0.66f + 24f
        val dxMax = (halfW - (width / 2f + 24f)).coerceAtLeast(0f)
        val dyMax = (halfH - (cardH / 2f + 12f)).coerceAtLeast(0f)
        val dx = ((s3 - 50) / 50f) * min(width * 1.2f, dxMax)
        val dy = ((s4 - 50) / 50f) * min(width * 1.5f, dyMax)

        PolaroidSpec(
            left = halfW + dx - width / 2f,
            top = topPad + halfH + dy - cardH / 2f,
            width = width,
            height = cardH,
            rotation = -25f + s2 * 0.5f
        )
    }
}

/**
 * AARRGGBB (#FF00897B) from prod or RRGGBB (#00897B) — normalised to ARGB Int.
 * Malformed input falls back to a BingeWise blue.
 */
fun parseCoverColor(color: String?): Int {
    var c = color?.trim()?.removePrefix("#")?.lowercase() ?: ""
    if (c.length == 8) c = c.substring(2) // drop alpha channel (alpha-first)
    if (c.length != 6) return argb(1f, 21, 101, 192)
    val r = c.substring(0, 2).toIntOrNull(16) ?: 21
    val g = c.substring(2, 4).toIntOrNull(16) ?: 101
    val b = c.substring(4, 6).toIntOrNull(16) ?: 192
    return argb(1f, r, g, b)
}

fun argb(alpha: Float, r: Int, g: Int, b: Int): Int {
    val a = (alpha.coerceIn(0f, 1f) * 255).toInt()
    return (a shl 24) or ((r and 0xff) shl 16) or ((g and 0xff) shl 8) or (b and 0xff)
}

fun mixColor(a: Int, b: Int, t: Float): Int {
    val t = t.coerceIn(0f, 1f)
    fun ch(sh: Int) = ((a shr sh) and 0xff).toFloat().let { x ->
        (((x + (((b shr sh) and 0xff) - x) * t)).toInt() and 0xff)
    }
    return argb(1f, ch(16), ch(8), ch(0))
}

/** Fits line, appending a single ellipsis character when it overflows [maxWidth]. */
fun fitText(text: String, maxWidth: Float, measure: (String) -> Float): String {
    if (measure(text) <= maxWidth) return text
    var n = text.length
    while (n > 1 && measure(text.substring(0, n) + "\u2026") > maxWidth) n--
    return text.substring(0, n) + "\u2026"
}

fun wrapFitText(text: String, maxWidth: Float, measure: (String) -> Float, maxLines: Int): List<String> {
    val out = mutableListOf<String>()
    var remaining = text
    while (out.size < maxLines && remaining.isNotEmpty()) {
        if (measure(remaining) <= maxWidth) {
            out.add(remaining)
            remaining = ""
            break
        }
        var end = remaining.lastIndexOf(' ')
        if (end <= 0) end = remaining.length
        while (end > 0 && measure(remaining.substring(0, end)) > maxWidth) {
            end = remaining.lastIndexOf(' ', end - 1)
            if (end <= 0) { end = remaining.length; break }
        }
        val line = remaining.substring(0, end)
        val last = out.size == maxLines - 1
        out.add(if (last) fitText(line.trim(), maxWidth, measure) else line.trim())
        remaining = remaining.substring(end).trim()
    }
    return out
}

/** Pixel box (left/top in unscaled "1080x1920 design" units). */
data class PxBox(val x: Float, val y: Float, val w: Float, val h: Float)

/** Standard poster cell aspect (width/height), mirrors the app's 0.66. */
const val POSTER_ASPECT = 0.66f

/**
 * Collage grid layout: mirrors CollagePosters sizing for 1, 2, 3, 4 and
 * arbitrary (3-column) counts inside a gw x gh area with [spacing] gaps.
 */
fun collageLayout(count: Int, gw: Float, gh: Float, spacing: Float): List<PxBox> {
    if (count == 0) return emptyList()
    fun cellH(w: Float) = w / POSTER_ASPECT
    return when (count) {
        1 -> {
            val w = minOf(gw, gh * 0.66f)
            listOf(PxBox((gw - w) / 2f, (gh - cellH(w)) / 2f, w, cellH(w)))
        }
        2 -> {
            val w = minOf((gw - spacing) / 2f, gh * 0.66f)
            val total = w * 2f + spacing
            listOf(
                PxBox((gw - total) / 2f, (gh - cellH(w)) / 2f, w, cellH(w)),
                PxBox((gw - total) / 2f + w + spacing, (gh - cellH(w)) / 2f, w, cellH(w))
            )
        }
        3 -> {
            val rightW = minOf((gw - spacing) * 0.4545f, (gh - spacing) * 0.33f)
            val leftW = minOf((gw - spacing) - rightW, gh * 0.66f)
            val totalW = leftW + spacing + rightW
            val x0 = (gw - totalW) / 2f
            val leftH = cellH(leftW)
            val rightCellH = cellH(rightW)
            val rightH = rightCellH * 2f + spacing
            val top = (gh - maxOf(leftH, rightH)) / 2f
            listOf(
                PxBox(x0, top, leftW, leftH),
                PxBox(x0 + leftW + spacing, top, rightW, rightCellH),
                PxBox(x0 + leftW + spacing, top + rightCellH + spacing, rightW, rightCellH)
            )
        }
        4 -> {
            val cw = minOf((gw - spacing) / 2f, (gh - spacing) / 2f * 0.66f)
            val ch = cellH(cw)
            val totalW = cw * 2f + spacing
            val x0 = (gw - totalW) / 2f
            val x1 = x0 + cw + spacing
            val top = (gh - (ch * 2f + spacing)) / 2f
            listOf(
                PxBox(x0, top, cw, ch),
                PxBox(x1, top, cw, ch),
                PxBox(x0, top + ch + spacing, cw, ch),
                PxBox(x1, top + ch + spacing, cw, ch)
            )
        }
        else -> {
            val cols = 3
            val rows = (count + cols - 1) / cols
            val cw = minOf(
                (gw - spacing * (cols - 1)) / cols,
                (gh - spacing * (rows - 1)) / rows * 0.66f
            )
            val gridW = cw * cols + spacing * (cols - 1)
            val gridH = cellH(cw) * rows + spacing * (rows - 1)
            val ox = (gw - gridW) / 2f
            val oy = (gh - gridH) / 2f
            List(count) { i ->
                val r = i / cols
                val c = i % cols
                PxBox(ox + c * (cw + spacing), oy + r * (cellH(cw) + spacing), cw, cellH(cw))
            }
        }
    }
}

/**
 * One fan-of-cards pose. Rotates a card of w x h (poster aspect) around the
 * cell center (x, y). [cellH] is the padded footprint used by the original
 * sizing math.
 */
data class FanPose(
    val x: Float,
    val y: Float,
    val w: Float,
    val h: Float,
    val rotation: Float,
    val cellH: Float
)

/** Fan layout mirrors FanPosters: overlapping rotated cards around center.
 * Mobile caps the fan at 4 posters (`posters.take(4)`) before sizing; keep the
 * same cap here or 8-15 item watchlists shrink every card vs mobile. */
fun fanLayout(count: Int, gw: Float, gh: Float, topPad: Float): List<FanPose> {
    if (count <= 0) return emptyList()
    val n = count.coerceAtMost(4)
    val stepFraction = 0.28f
    val bboxFactor = if (n == 1) 1f else 1.35f
    val maxW = gw / ((n - 1) * stepFraction + bboxFactor)
    val maxH = (gh - topPad) * 0.66f
    val cardWidth = minOf(maxW, maxH)
    val step = cardWidth * stepFraction
    val maxAngle = when (n) { 1, 2 -> 8f; 3 -> 12f; else -> 16f }
    val cardHeight = cardWidth / POSTER_ASPECT
    return List(n) { i ->
        val t = if (n == 1) 0.5f else i / (n - 1f)
        val angle = -maxAngle + t * 2f * maxAngle
        val xOff = (i - (n - 1) / 2f) * step
        FanPose(
            x = gw / 2f + xOff,
            y = gh / 2f,
            w = cardWidth,
            h = cardHeight,
            rotation = angle,
            cellH = cardHeight + topPad
        )
    }
}

/**
 * Film-strip metrics mirrors FilmStripLayout: adaptive rows so any count fits
 * the available area (cells shrink when [contentH] exceeds the area height).
 * All inputs in unscaled px.
 */
data class FilmStripMetrics(
    val cols: Int,
    val rows: Int,
    val cellW: Float,
    val cellH: Float,
    val stripH: Float,
    val scale: Float
)

fun filmStripMetrics(
    total: Int,
    gw: Float,
    gh: Float,
    rowMargin: Float = 40f,
    cellSpacing: Float = 24f,
    rowSpacing: Float = 24f,
    holeBand: Float = 36f,
    cols: Int = 3,
    cellAspect: Float = 9f / 16f
): FilmStripMetrics {
    val rows = (total + cols - 1) / cols
    val availW = (gw - rowMargin * 2f - cellSpacing * (cols - 1)).coerceAtLeast(1f)
    val cellW = availW / cols
    val cellH = cellW * cellAspect
    val stripH = cellH + holeBand * 2f
    val contentH = stripH * rows + rowSpacing * (rows - 1)
    val scale = if (contentH > gh) gh / contentH else 1f
    return FilmStripMetrics(cols, rows, cellW, cellH, stripH, scale)
}

/**
 * VHS book-cover dimensions mirrors VHSBookCover. Returns (coverW, coverH)
 * for n stacked backdrop cards inside a gw x gh area.
 */
fun vhsCoverDims(gw: Float, gh: Float, n: Int): Pair<Float, Float> {
    val stripH = 52f
    val gap = 0f
    val denom = n.coerceAtLeast(1)
    val cardAspect = 21f / 9f
    val maxCoverH = (gh - 520f).coerceAtLeast(260f)
    val coverW = minOf(
        gw * 0.6f,
        (maxCoverH - stripH - gap * (n - 1).coerceAtLeast(0)) * (cardAspect / denom)
    )
    val coverH = coverW * (1f / cardAspect) * denom +
        stripH + gap * (n - 1).coerceAtLeast(0)
    return coverW to coverH
}
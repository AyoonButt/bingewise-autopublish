package com.bingewise.mkt.graphics

import org.jetbrains.skia.FontWeight
import org.jetbrains.skia.Image
import org.jetbrains.skia.Path
import org.jetbrains.skia.RRect
import org.jetbrains.skia.Rect

private fun CardPainter.filmArea(
    input: RenderStoryCardInput,
    content: (top: Float, bottom: Float, gw: Float) -> Unit
) {
    val padX = 72f
    val padY = 72f
    val headerF = font(28f, weight = FontWeight.BOLD)
    val headerLH = headerF.safeLineHeight()
    designHeader(padY + headerLH / 2f)

    val spacer = 56f
    val maxW = 1080f - 2f * padX
    val nameF = font(68f, weight = FontWeight.BLACK)
    val nameLH = nameF.safeLineHeight()
    val pillF = font(28f, weight = FontWeight.BOLD)
    val pillH = 2f * 14f + (pillF.safeLineHeight())
    val showPill = input.itemCount > 1
    val titleH = nameLH * 2 + 20f + (if (showPill) pillH else 0f)
    val footerF = font(28f, weight = FontWeight.MEDIUM)
    val footerLH = footerF.safeLineHeight()

    val top = padY + headerLH + spacer
    val bottom = 1920f - padY - footerLH - spacer * 2f - titleH
    content(top, bottom, 1080f - 2f * padX)

    designTitleBlock(
        input.accent, input.watchlistName, input.description, input.itemCount,
        centerX = 540f,
        centerY = bottom + spacer + titleH / 2f,
        maxW = maxW
    )
    designFooter(1920f - padY - footerLH / 2f)
}

/** FILM_STRIP: adaptive 35mm film strips with landscape frames. */
internal fun CardPainter.renderFilmStrip(input: RenderStoryCardInput) {
    inDesign {
        canvas.drawRect(Rect.makeWH(1080f, 1920f), fill(0xFF0F0F0F.toInt()))
        filmArea(input) { top, bottom, gw ->
            // Mobile passes items.take(12) to Film Strip; cap here too.
            val total = input.posterCount.coerceAtMost(12)
            if (total == 0) return@filmArea
            val m = filmStripMetrics(total, gw, bottom - top)
            rowsFrom(m, top, bottom, gw) { row, rowIndex ->
                val stripY = row
                val finalStripH = m.stripH * m.scale
                // Black strip body
                canvas.drawRect(Rect.makeXYWH(0f, stripY, 1080f, finalStripH), fill(0xFF000000.toInt()))
                // White sprocket holes (fixed pixel sizes, like the original)
                val holeColor = fill(withAlpha(0xFFFFFFFF.toInt(), 0.8f))
                var x = 16f
                val holeW = 32f
                val holeH = 20f
                val holeSpacing = 56f
                val margin = 14f
                while (x < 1080f) {
                    canvas.drawRRect(RRect.makeXYWH(x, stripY + margin, holeW, holeH, 6f, 6f), holeColor)
                    canvas.drawRRect(RRect.makeXYWH(x, stripY + finalStripH - margin - holeH, holeW, holeH, 6f, 6f), holeColor)
                    x += holeSpacing
                }
                // 16:9 frames centered between the sprocket rows.
                val cellW = m.cellW * m.scale
                val cellH = m.cellH * m.scale
                val rowW = m.cols * cellW + (m.cols - 1) * 24f
                val startX = (1080f - rowW) / 2f
                val cellTop = stripY + 36f * m.scale
                for (i in 0 until m.cols) {
                    val idx = rowIndex * m.cols + i
                    val bytes = input.backdrops.getOrNull(idx) ?: input.posters.getOrNull(idx)
                    val img = decodeImage(bytes)
                    val cx0 = startX + i * (cellW + 24f)
                    if (idx < total) {
                        drawFilmCell(img, Rect.makeXYWH(cx0, cellTop, cellW, cellH))
                    }
                }
            }
        }
    }
}

private fun CardPainter.drawFilmCell(img: Image?, dst: Rect) {
    val cornerR = 8f
    canvas.drawRRect(RRect.makeXYWH(dst.left, dst.top, dst.width, dst.height, cornerR, cornerR), fill(withAlpha(0xFFFFFFFF.toInt(), 0.08f)))
    if (img != null) {
        canvas.save()
        canvas.clipRRect(RRect.makeXYWH(dst.left, dst.top, dst.width, dst.height, cornerR, cornerR))
        imageCover(img, dst)
        canvas.restore()
    }
    canvas.drawRRect(RRect.makeXYWH(dst.left, dst.top, dst.width, dst.height, cornerR, cornerR), stroke(withAlpha(0xFFFFFFFF.toInt(), 0.12f), 2f))
}

private fun CardPainter.rowsFrom(
    m: FilmStripMetrics,
    top: Float,
    bottom: Float,
    gw: Float,
    drawRow: (Float, Int) -> Unit
) {
    val finalStripH = m.stripH * m.scale
    val rowSpacing = 24f
    val contentH = finalStripH * m.rows + rowSpacing * (m.rows - 1)
    var y = (top + (bottom - top) / 2f - contentH / 2f).coerceAtLeast(top)
    for (r in 0 until m.rows) {
        drawRow(y, r)
        y += finalStripH + rowSpacing
    }
}

/** VHS_RETRO: one 3D book cover facing a retro, blurred backdrop. */
internal fun CardPainter.renderVhsRetro(input: RenderStoryCardInput) {
    inDesign {
        val heroUrl = input.backdrops.getOrNull(0) ?: input.posters.getOrNull(0)
        val hero = decodeImage(heroUrl)
        if (hero != null) {
            imageCover(hero, Rect.makeWH(1080f, 1920f), blur(8f))
        } else {
            canvas.drawRect(Rect.makeWH(1080f, 1920f), fill(0xFF0E0E13.toInt()))
        }
        canvas.drawRect(Rect.makeWH(1080f, 1920f), fill(0x99000000.toInt()))

        val padX = 72f
        val padY = 72f
        val headerF = font(28f, weight = FontWeight.BOLD)
        val headerLH = headerF.safeLineHeight()
        designHeader(padY + headerLH / 2f)

        val spacer = 56f
        val maxW = 1080f - 2f * padX
        val titleH = 2f * 78f + 20f + (2f * 14f + 40f)
        val footerF = font(28f, weight = FontWeight.MEDIUM)
        val footerLH = footerF.safeLineHeight()
        val footerCenter = 1920f - padY - footerLH / 2f

        val midTop = padY + headerLH + spacer
        val midBottom = footerCenter - footerLH / 2f - spacer - titleH - 56f

        val tapes = input.posterCount.coerceAtMost(4)
        val (coverW, coverH) = vhsCoverDims(1080f - 2f * padX, (midBottom - midTop).coerceAtLeast(400f), tapes)
        val depthX = 48f
        val depthY = 32f

        val coverCenterX = 540f
        val coverCenterY = (midTop + (midBottom - midTop - coverH - depthY - 36f) / 2f) + coverH / 2f + depthY / 2f

        // Rotated cover group (rotate -6deg about center, offset y +6).
        canvas.save()
        canvas.translate(coverCenterX, coverCenterY + 6f)
        canvas.rotate(-6f)
        drawVhsBox(coverW, coverH, depthX, depthY)
        // Front face stack.
        canvas.save()
        canvas.translate(depthX, 0f)
        drawCoverFront(input, coverW, coverH, tapes)
        canvas.restore()
        canvas.restore()

        // Retro tracking box
        val trackFont = font(32f, "monospace")
        val trackLH = trackFont.safeLineHeight()
        val trackText = "PLAY ►   SP"
        val trackTextW = trackFont.measureTextWidth(trackText)
        val trackW = trackTextW + 48f
        val trackH = trackLH + 16f
        val trackX = 540f - trackW / 2f
        val trackY = coverCenterY + coverH / 2f + depthY / 2f + 36f
        canvas.drawRRect(RRect.makeXYWH(trackX, trackY, trackW, trackH, 4f, 4f), fill(0xFF000000.toInt()))
        canvas.drawRRect(
            RRect.makeXYWH(trackX, trackY, trackW, trackH, 4f, 4f),
            stroke(withAlpha(0xFFFFFFFF.toInt(), 0.5f), 2f, cap = org.jetbrains.skia.PaintStrokeCap.BUTT)
        )
        textVCentered(trackText, 540f, trackY + trackH / 2f, trackFont, fill(0xFFFFFFFF.toInt()))

        val titleCenter = footerCenter - footerLH / 2f - spacer - titleH / 2f
        designTitleBlock(input.accent, input.watchlistName, input.description, input.itemCount, 540f, titleCenter, maxW)
        designFooter(footerCenter)
    }
}

private fun CardPainter.drawVhsBox(coverW: Float, coverH: Float, depthX: Float, depthY: Float) {
    val W = coverW
    val H = coverH
    // Soft shadow on the box footprint.
    val footprint = Rect.makeLTRB(-depthX, 0f, W + depthX, H + depthY)
    rectShadow(footprint.left, footprint.top, footprint.width, footprint.height, 0f, 0f, 24f, 12f, 0x33000000.toInt())

    // Left spine (black plastic).
    val spine = Path().apply {
        moveTo(0f, depthY); lineTo(depthX, 0f); lineTo(depthX, H); lineTo(0f, H + depthY); closePath()
    }
    canvas.drawPath(spine, fill(0xFF111111.toInt()))

    // Spine label (white sticker).
    val labelTop = H * 0.15f
    val labelBottom = H * 0.85f
    val label = Path().apply {
        moveTo(0f, labelTop + depthY); lineTo(depthX, labelTop); lineTo(depthX, labelBottom); lineTo(0f, labelBottom + depthY); closePath()
    }
    canvas.drawPath(label, fill(0xFFEEEEEE.toInt()))

    // Bottom side (black plastic / pages).
    val bottom = Path().apply {
        moveTo(0f, H + depthY); lineTo(depthX, H); lineTo(depthX + W, H); lineTo(W, H + depthY); closePath()
    }
    canvas.drawPath(bottom, fill(0xFF222222.toInt()))

    // Front white sleeve + artwork.
    canvas.drawRect(Rect.makeXYWH(depthX, 0f, W, H), fill(0xFFFFFFFF.toInt()))
    drawVhsFrontImage(depthX, 0f, W, H)
}

private fun CardPainter.drawVhsFrontImage(x: Float, y: Float, w: Float, h: Float) {
    canvas.drawRect(Rect.makeXYWH(x + 4f, y + 4f, w - 8f, h - 8f), fill(0xFF888888.toInt()))
}

private fun CardPainter.drawCoverFront(input: RenderStoryCardInput, coverW: Float, coverH: Float, tapes: Int) {
    val stripH = 52f
    val n = tapes.coerceAtLeast(1)
    // "N MOVIE COLLECTION" strip
    canvas.drawRect(Rect.makeXYWH(0f, 0f, coverW, stripH), fill(input.accent))
    val stripF = font(24f, "monospace", FontWeight.BLACK)
    val text = if (input.itemCount > n) "${input.itemCount} MOVIE COLLECTION" else "$n MOVIE COLLECTION"
    val tw = stripF.measureTextWidth(text) + 3f * (text.length - 1)
    textSpacedCentered(text, coverW / 2f, stripH / 2f - (stripF.safeAscent() + stripF.safeDescent()) / 2f, stripF, fill(0xFFFFFFFF.toInt()), 3f)

    // Flush-stacked backdrop cards below the strip.
    val cardH = (coverH - stripH) / n
    for (i in 0 until n) {
        val bytes = input.backdrops.getOrNull(i) ?: input.posters.getOrNull(i)
        val img = decodeImage(bytes)
        val y = stripH + i * cardH
        if (img != null) {
            canvas.save()
            canvas.clipRect(Rect.makeXYWH(0f, y, coverW, cardH))
            imageCover(img, Rect.makeXYWH(0f, y, coverW, cardH))
            canvas.restore()
        } else {
            canvas.drawRect(Rect.makeXYWH(0f, y, coverW, cardH), fill(0xFF2A2A33.toInt()))
        }
    }
}
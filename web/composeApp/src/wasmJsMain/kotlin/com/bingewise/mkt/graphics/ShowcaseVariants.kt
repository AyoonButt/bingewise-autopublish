package com.bingewise.mkt.graphics

import org.jetbrains.skia.FontWeight
import org.jetbrains.skia.Paint
import org.jetbrains.skia.PaintMode
import org.jetbrains.skia.PaintStrokeCap
import org.jetbrains.skia.Path
import org.jetbrains.skia.RRect
import org.jetbrains.skia.Rect
import org.jetbrains.skia.Shader

/**
 * Draws everything in the canonical 1080x1920 design space, scaling the whole
 * canvas by (kx, ky). Lets the geometry-heavy layouts reuse their original
 * pixel coordinates verbatim.
 */
internal fun CardPainter.inDesign(block: CardPainter.() -> Unit) {
    canvas.save()
    canvas.scale(kx, ky)
    block()
    canvas.restore()
}

internal fun CardPainter.designTitleBlock(
    accent: Int,
    name: String,
    description: String?,
    count: Int,
    centerX: Float,
    centerY: Float,
    maxW: Float
) {
    val nameFont = font(68f, weight = FontWeight.BLACK)
    val descFont = font(32f)
    val nameLH = nameFont.safeLineHeight()
    val dLH = descFont.safeLineHeight()
    val nameLines = wrapFitText(name, maxW, { nameFont.measureTextWidth(it) }, 2)
    val descLines = description?.takeIf { it.isNotBlank() }?.let {
        wrapFitText(it, maxW, { descFont.measureTextWidth(it) }, 3)
    }
    val gap = 20f
    val pillFont = font(28f, weight = FontWeight.BOLD)
    val pillH = 2f * 14f + (pillFont.safeLineHeight())
    val showPill = count > 1
    val total = nameLH * nameLines.size +
        (if (descLines != null) gap + dLH * descLines.size + gap else gap) +
        (if (showPill) pillH else 0f)
    var y = centerY - total / 2f - nameFont.safeAscent()
    for (line in nameLines) {
        textCentered(line, centerX, y, nameFont, fill(0xFFFFFFFF.toInt()))
        y += nameLH
    }
    if (descLines != null) {
        y += gap
        for (line in descLines) {
            textCentered(line, centerX, y, descFont, fill(withAlpha(0xFFFFFFFF.toInt(), 0.8f)))
            y += dLH
        }
        y += gap
    } else {
        y += gap
    }
    if (showPill) {
        val pillText = "$count TITLES"
        val pillTextW = pillFont.measureTextWidth(pillText) + 3f * (pillText.length - 1)
        val pillW = pillTextW + 2f * 36f
        rrect(centerX - pillW / 2f, y, pillW, pillH, pillH / 2f, fill(withAlpha(accent, 0.85f)))
        textSpacedCentered(pillText, centerX, y + pillH / 2f - (pillFont.safeAscent() + pillFont.safeDescent()) / 2f, pillFont, fill(0xFFFFFFFF.toInt()), 3f)
    }
}

internal fun CardPainter.designHeader(centerY: Float, centerX: Float = 540f) {
    val f = font(28f, weight = FontWeight.BOLD)
    textSpacedCentered("BINGEWISE", centerX, centerY - (f.safeAscent() + f.safeDescent()) / 2f, f, fill(withAlpha(0xFFFFFFFF.toInt(), 0.85f)), 10f)
}

internal fun CardPainter.designFooter(centerY: Float, centerX: Float = 540f) {
    val f = font(28f, weight = FontWeight.MEDIUM)
    textVCentered("Check out this watchlist on BingeWise", centerX, centerY, f, fill(withAlpha(0xFFFFFFFF.toInt(), 0.7f)))
}

/** MARQUEE_LIGHTBOX: rolling amber signboard + neon lightbox posters. */
internal fun CardPainter.renderMarqueeLightbox(input: RenderStoryCardInput) {
    inDesign {
        canvas.drawRect(Rect.makeWH(1080f, 1920f), fill(0xFF070A12.toInt()))
        canvas.drawRect(
            Rect.makeWH(1080f, 1920f),
            rGrad(540f, 960f, 1400f, intArrayOf(withAlpha(0xFFFFC107.toInt(), 0.22f), 0x00000000.toInt()))
        )

        val pad = 48f
        val footerFont = font(28f, weight = FontWeight.MEDIUM)
        val footerLH = footerFont.safeLineHeight()

        // --- Marquee signboard ---
        val signTop = pad + 16f
        val signFont = font(28f, "monospace", FontWeight.BLACK)
        val signLH = signFont.safeLineHeight()
        val maxTextW = (1080f - 2f * pad - 2f * 32f - 8f).coerceAtLeast(1f)
        val lines = wrapFitText("NOW SHOWING: ${input.watchlistName.uppercase()}", maxTextW, { signFont.measureTextWidth(it) }, 2).let { it.ifEmpty { listOf("") } }
        val signW = 1080f - 2f * pad
        val signBodyH = 28f * 2f + signLH * lines.size + 6f
        val signX = pad
        val signY = signTop

        // Backlit amber bloom behind the board.
        canvas.drawRRect(
            RRect.makeXYWH(signX - 14f, signY - 14f, signW + 28f, signBodyH + 28f, 32f, 32f),
            blur(20f).apply { color = withAlpha(0xFFFFC107.toInt(), 0.5f) }
        )
        // Signboard body with amber border.
        canvas.drawRRect(RRect.makeXYWH(signX, signY, signW, signBodyH, 32f, 32f), fill(0xFF141422.toInt()))
        canvas.drawRRect(
            RRect.makeXYWH(signX, signY, signW, signBodyH, 32f, 32f),
            stroke(0xFFFFC107.toInt(), 4f)
        )
        // Lightbulbs around the perimeter.
        val bulbColor = 0xFFFFE082.toInt()
        val bulb = fill(bulbColor)
        var x = signX + 20f
        while (x < signX + signW - 20f) {
            circle(x, signY + 12f, 6f, bulb)
            circle(x, signY + signBodyH - 12f, 6f, bulb)
            x += 24f
        }
        var y = signY + 20f
        while (y < signY + signBodyH - 20f) {
            circle(signX + 12f, y, 6f, bulb)
            circle(signX + signW - 12f, y, 6f, bulb)
            y += 24f
        }
        // Signboard text, centered.
        val signPaint = fill(0xFFFFC107.toInt())
        var baseline = signY + signBodyH / 2f - signLH * lines.size / 2f - signFont.safeAscent()
        for (line in lines) {
            textSpacedCentered(line, 540f, baseline + signFont.safeAscent(), signFont, signPaint, 4f)
            baseline += signLH
        }

        // --- Lightbox area ---
        val areaTop = signY + signBodyH + 44f
        val footerCenter = 1920f - pad - footerLH / 2f
        val areaBottom = 1920f - pad - 36f - footerLH

        val shown = input.posterCount.coerceAtMost(3)
        val gap = 20f
        val panelW = (1080f - 2f * pad - 2f * gap) / 3f
        val regionW = panelW - 24f
        val posterH = regionW / POSTER_ASPECT
        val bodyH = posterH + 24f
        val titleFont = font(18f, weight = FontWeight.BLACK)
        val titleLH = titleFont.safeLineHeight()
        val colH = bodyH + 14f + titleLH * 2f
        val shownTitles = input.itemTitles.take(shown).map { t ->
            wrapFitText(t.trim().uppercase(), panelW, { titleFont.measureTextWidth(it) }, 2).let { it.ifEmpty { listOf("") } }
        }
        val rowH = (bodyH + 14f + titleLH * shownTitles.maxOf { it.size }).coerceAtLeast(1f)
        val rowTopC = areaTop + (areaBottom - areaTop - rowH) / 2f

        repeat(shown) { i ->
            val neon = when (i % 3) {
                0 -> 0xFFFFD54F.toInt()
                1 -> 0xFF00E5FF.toInt()
                else -> 0xFFFF4081.toInt()
            }
            val panelX = pad + i * (panelW + gap)
            val fitted = shownTitles[i]
            val bodyY = rowTopC + (rowH - (bodyH + 14f + titleLH * fitted.size)) / 2f

            // Neon bloom behind the lightbox panel.
            canvas.drawRRect(
                RRect.makeXYWH(panelX - 16f, bodyY - 16f, panelW + 32f, bodyH + 32f, 30f, 30f),
                blur(24f).apply { color = withAlpha(neon, 0.5f) }
            )
            // Inner backlit panel gradient.
            canvas.drawRRect(
                RRect.makeXYWH(panelX, bodyY, panelW, bodyH, 24f, 24f),
                vGrad(bodyY, bodyY + bodyH, withAlpha(neon, 0.30f), 0xFF0B0B14.toInt(), 0xFF0B0B14.toInt(), withAlpha(neon, 0.18f))
            )
            // Neon tube: soft outer + bright core.
            canvas.drawRRect(RRect.makeXYWH(panelX, bodyY, panelW, bodyH, 24f, 24f), stroke(withAlpha(neon, 0.55f), 12f))
            canvas.drawRRect(RRect.makeXYWH(panelX, bodyY, panelW, bodyH, 24f, 24f), stroke(neon, 4f))
            // Black glass interior.
            canvas.drawRRect(RRect.makeXYWH(panelX + 4f, bodyY + 4f, panelW - 8f, bodyH - 8f, 20f, 20f), fill(0xFF000000.toInt()))
            val region = Rect.makeXYWH(panelX + 12f, bodyY + 12f, regionW, posterH)

            // Poster.
            val img = decodeImage(input.posters.getOrNull(i))
            if (img != null) {
                canvas.save()
                canvas.clipRRect(RRect.makeXYWH(region.left, region.top, region.width, region.height, 14f, 14f))
                imageCover(img, region)
                canvas.restore()
            } else {
                canvas.drawRRect(RRect.makeXYWH(region.left, region.top, region.width, region.height, 14f, 14f), fill(0xFF101018.toInt()))
            }
            // Backlit radial glow bleeding inward.
            canvas.drawRect(
                region,
                rGrad(region.left + region.width / 2f, region.top + region.height / 2f, region.width * 0.85f, intArrayOf(withAlpha(neon, 0.28f), 0x00000000.toInt()))
            )
            // Diagonal glass glare.
            canvas.drawRect(
                region,
                lGrad(region.left + region.width * 0.08f, region.top, region.left + region.width * 0.9f, region.bottom, intArrayOf(withAlpha(0xFFFFFFFF.toInt(), 0.28f), withAlpha(0xFFFFFFFF.toInt(), 0.06f), 0x00000000.toInt()))
            )
            // Glossy reflection streak across the top.
            canvas.drawRect(
                Rect.makeLTRB(region.left, region.top, region.right, region.top + 40f),
                vGrad(region.top, region.top + 40f, withAlpha(0xFFFFFFFF.toInt(), 0.30f), 0x00000000.toInt())
            )

            // Title below the panel.
            val titleY = bodyY + bodyH + 14f
            var ty = titleY - fitted.size * titleLH / 2f - titleFont.safeAscent()
            for (line in fitted) {
                textCentered(line, panelX + panelW / 2f, ty + titleFont.safeAscent(), titleFont, fill(0xFFFFFFFF.toInt()))
                ty += titleLH
            }
        }

        designFooter(footerCenter)
    }
}

/** RED_CARPET_GALLERY: 5° perspective theatre wall, gold stanchions + velvet ropes. */
internal fun CardPainter.renderRedCarpetGallery(input: RenderStoryCardInput) {
    inDesign {
        val W = 1080f
        val H = 1920f
        val accent = input.accent

        canvas.drawRect(Rect.makeWH(W, H), fill(accent))
        canvas.drawRect(
            Rect.makeWH(W, H),
            vGrad(0f, H * 0.60f, withAlpha(0xFFFFF4D6.toInt(), 0.32f), 0x00000000.toInt())
        )

        // Chrome sizing
        val headerF = font(28f, weight = FontWeight.BOLD)
        val headerLH = headerF.safeLineHeight()
        val titleF = font(68f, weight = FontWeight.BLACK)
        val titleLH = titleF.safeLineHeight()
        val pillF = font(28f, weight = FontWeight.BOLD)
        val pillH = 2f * 14f + (pillF.safeLineHeight())
        val footerF = font(28f, weight = FontWeight.MEDIUM)
        val footerLH = footerF.safeLineHeight()

        val padX = 40f
        val showPill = input.itemCount > 1
        val titleBlockH = titleLH * 2 + 20f + (if (showPill) pillH else 0f)
        val galleryTop = 44f + headerLH + 20f + titleBlockH + 24f
        val taglineFont = font(18f, weight = FontWeight.BOLD)
        val taglineLH = taglineFont.safeLineHeight()
        val galleryBottom = H - 32f - footerLH - 20f - taglineLH - 16f
        val gh = (galleryBottom - galleryTop).coerceAtLeast(200f)
        val gw = W

        // Header + title
        designHeader(44f + headerLH / 2f, W / 2f)
        val titleCenterY = 44f + headerLH + 20f + titleBlockH / 2f
        designTitleBlock(accent, input.watchlistName, input.description, input.itemCount, W / 2f, titleCenterY, W - 2f * padX)

        // --- Perspective gallery (verbatim port of the app's geometry) ---
        val tan5 = 0.0875f // tan(5°)
        val deltaY = gw * tan5
        val offsetInnerPx = minOf(350f, gh * 0.22f)

        val yTopOuterLeft = 10f
        val yTopOuterRight = yTopOuterLeft + deltaY
        val yTopInnerLeft = yTopOuterLeft + offsetInnerPx
        val yTopInnerRight = yTopOuterRight + offsetInnerPx
        val yBottomOuterLeft = gh * 0.80f
        val yBottomOuterRight = yBottomOuterLeft - deltaY
        val yBottomOuterMid = (yBottomOuterLeft + yBottomOuterRight) / 2f
        val yBottomInnerLeft = yBottomOuterLeft - offsetInnerPx
        val yBottomInnerRight = yBottomOuterRight - offsetInnerPx

        val brassGold = 0xFFD4AF37.toInt()
        val velvetRed = 0xFFB71C1C.toInt()

        // Ceiling region
        val ceilingPath = Path().apply {
            moveTo(0f, 0f); lineTo(gw, 0f); lineTo(gw, yTopOuterRight); lineTo(0f, yTopOuterLeft); closePath()
        }
        canvas.drawPath(ceilingPath, fill(0xFF181820.toInt()))

        // Upper picture-rail trim
        val topTrimPath = Path().apply {
            moveTo(0f, yTopOuterLeft); lineTo(gw, yTopOuterRight); lineTo(gw, yTopInnerRight); lineTo(0f, yTopInnerLeft); closePath()
        }
        canvas.drawPath(topTrimPath, vGrad(yTopOuterLeft, yTopInnerLeft, 0xFF22162B.toInt(), 0xFF160E22.toInt()))

        // Inner gallery wall
        val wallPath = Path().apply {
            moveTo(0f, yTopInnerLeft); lineTo(gw, yTopInnerRight); lineTo(gw, yBottomInnerRight); lineTo(0f, yBottomInnerLeft); closePath()
        }
        canvas.drawPath(wallPath, vGrad(yTopInnerLeft, yBottomInnerLeft, 0xFF281834.toInt(), 0xFF100A18.toInt()))

        // Lower wainscoting trim
        val bottomTrimPath = Path().apply {
            moveTo(0f, yBottomInnerLeft); lineTo(gw, yBottomInnerRight); lineTo(gw, yBottomOuterRight); lineTo(0f, yBottomOuterLeft); closePath()
        }
        canvas.drawPath(bottomTrimPath, vGrad(yBottomInnerLeft, yBottomOuterLeft, 0xFF1A0E22.toInt(), 0xFF2E1A3C.toInt()))

        // The two 5° boundary lines
        canvas.drawLine(0f, yTopOuterLeft, gw, yTopOuterRight, fill(0xFF2A2A33.toInt()).apply { strokeWidth = 3.5f; mode = org.jetbrains.skia.PaintMode.STROKE })
        canvas.drawLine(0f, yBottomOuterLeft, gw, yBottomOuterRight, fill(0xFF800000.toInt()).apply { strokeWidth = 3.5f; mode = org.jetbrains.skia.PaintMode.STROKE })

        // Red carpet floor
        val carpetPath = Path().apply {
            moveTo(0f, yBottomOuterLeft); lineTo(gw, yBottomOuterRight); lineTo(gw, gh); lineTo(0f, gh); closePath()
        }
        canvas.drawPath(
            carpetPath,
            vGrad(minOf(yBottomOuterLeft, yBottomOuterRight), gh, 0xFF3A0000.toInt(), 0xFF800000.toInt(), 0xFFCC0000.toInt())
        )

        // Gold stanchions + ropes
        val postW = 17f
        val postH = 256f
        val headW = postW * 1.9f
        val goldLight = 0xFFFFE37F.toInt()
        val goldDark = 0xFF8C6D15.toInt()

        fun drawStanchion(centerX: Float, topY: Float) {
            val left = centerX - postW / 2f
            val headLeft = centerX - headW / 2f
            val ropePegY = topY + postH * 0.09f
            val baseTop = topY + postH * 0.82f
            val baseW = postW * 4.2f
            val baseH = postH * 0.14f
            canvas.drawOval(Rect.makeLTRB(centerX - baseW / 2f - 2f, baseTop + 1f, centerX - baseW / 2f - 2f + baseW + 4f, baseTop + 1f + baseH + 2f), fill(0xFF2A0000.toInt()))
            canvas.drawOval(Rect.makeLTRB(centerX - baseW / 2f, baseTop, centerX + baseW / 2f, baseTop + baseH), vGrad(baseTop, baseTop + baseH, goldLight, brassGold, goldDark))
            canvas.drawOval(Rect.makeLTRB(centerX - baseW * 0.38f, baseTop + baseH * 0.18f, centerX + baseW * 0.38f, baseTop + baseH * 0.18f + baseH * 0.22f), fill(withAlpha(0xFFFFFFFF.toInt(), 0.35f)))
            canvas.drawRRect(RRect.makeXYWH(left, topY + postH * 0.16f, postW, baseTop - topY - postH * 0.16f, 3f, 3f), lGrad(left, 0f, left + postW, 0f, intArrayOf(goldLight, brassGold, goldDark)))
            val headTop = topY + postH * 0.05f
            val headH = postH * 0.09f
            canvas.drawRRect(RRect.makeXYWH(headLeft, headTop, headW, headH, 3f, 3f), lGrad(headLeft, 0f, headLeft + headW, 0f, intArrayOf(goldLight, brassGold, goldDark)))
            circle(centerX, headTop - 3f, 8f, fill(brassGold))
            circle(centerX - 2.5f, headTop - 3f - 2.5f, 3f, fill(goldLight))
            canvas.drawRect(Rect.makeLTRB(centerX - 2.5f, ropePegY - 3.5f, centerX + 2.5f, ropePegY + 3.5f), lGrad(centerX - 2.5f, 0f, centerX + 2.5f, 0f, intArrayOf(goldLight, goldDark)))
        }

        fun drawRope(path: Path) {
            canvas.drawPath(path, stroke(velvetRed, 7f))
            canvas.drawPath(path, stroke(0xFFE53935.toInt(), 2.2f))
        }

        val midCenterX = gw * 0.5f
        val midTopY = yBottomOuterMid - postH * 0.4f
        drawStanchion(midCenterX, midTopY)
        val midRopeEndY = midTopY + postH * 0.09f
        val leftCenterX = 56f
        val leftTopY = yBottomOuterLeft - postH * 0.4f
        drawStanchion(leftCenterX, leftTopY)
        val leftRopeEndY = leftTopY + postH * 0.09f
        val rightCenterX = gw - 56f
        val rightTopY = yBottomOuterRight - postH * 0.4f
        drawStanchion(rightCenterX, rightTopY)
        val rightRopeEndY = rightTopY + postH * 0.09f

        val ropeSpan = midCenterX - leftCenterX

        canvas.save()
        canvas.clipRect(Rect.makeLTRB(0f, 0f, gw, gh))
        fun sagRope(startX: Float, startY: Float, endX: Float, endY: Float) {
            val p = Path().apply {
                moveTo(startX, startY)
                val ctrlX = (startX + endX) / 2f
                val ctrlY = (startY + endY) / 2f + postH * 0.7f
                quadTo(ctrlX, ctrlY, endX, endY)
            }
            drawRope(p)
        }
        sagRope(leftCenterX, leftRopeEndY, leftCenterX - ropeSpan, yBottomOuterLeft - postH * 0.4f + postH * 0.09f)
        sagRope(leftCenterX, leftRopeEndY, midCenterX, midRopeEndY)
        sagRope(midCenterX, midRopeEndY, rightCenterX, rightRopeEndY)
        sagRope(rightCenterX, rightRopeEndY, rightCenterX + ropeSpan, yBottomOuterRight - postH * 0.4f + postH * 0.09f)
        canvas.restore()

        // --- Trapezoid posters touching the 350px inner offset lines ---
        val shown = input.posterCount.coerceAtMost(3)
        val paddingPx = 16f
        val gapPx = 12f
        val totalGaps = gapPx * (shown - 1).coerceAtLeast(0)
        val basePosterW = (gw - paddingPx * 2f - totalGaps) / shown.coerceAtLeast(1)

        val pitch = basePosterW + gapPx
        val heights = List(shown) { idx ->
            val x = paddingPx + idx * pitch
            val yTop = yTopInnerLeft + x * tan5
            val yBottom = yBottomInnerLeft - x * tan5
            (yBottom - yTop).coerceAtLeast(10f)
        }
        val refH = if (heights.isEmpty()) 1f else heights[heights.size / 2]
        val widths = List(shown) { idx -> (basePosterW * (heights[idx] / refH)).coerceAtLeast(20f) }
        val totalW = widths.sum() + totalGaps
        var cursorX = (gw - totalW) / 2f

        repeat(shown) { idx ->
            val xLeft = cursorX
            cursorX += widths[idx] + gapPx
            val yTopL = yTopInnerLeft + xLeft * tan5
            val yBottomL = yBottomInnerLeft - xLeft * tan5
            val boxH = (yBottomL - yTopL).coerceAtLeast(10f)
            val boxW = widths[idx]
            val boxY = yTopL

            val trapezoid = Path().apply {
                moveTo(0f, 0f)
                lineTo(boxW, boxW * tan5)
                lineTo(boxW, boxH - boxW * tan5)
                lineTo(0f, boxH)
                closePath()
            }

            val img = decodeImage(input.posters.getOrNull(idx))
            canvas.save()
            canvas.translate(xLeft, boxY)
            canvas.save()
            canvas.clipPath(trapezoid)
            if (img != null) {
                // cover-fit to the box bounds
                val sw = img.width.toFloat()
                val sh = img.height.toFloat()
                val scale = maxOf(boxW / sw, boxH / sh)
                val dw = sw * scale
                val dh = sh * scale
                canvas.drawImageRect(
                    img,
                    Rect.makeWH(sw, sh),
                    Rect.makeXYWH((boxW - dw) / 2f, (boxH - dh) / 2f, dw, dh),
                    fill(0xFF1A1424.toInt())
                )
            } else {
                canvas.drawRect(Rect.makeWH(boxW, boxH), fill(0xFF1A1424.toInt()))
            }
            canvas.restore()

            // Gold beveled picture frame along the trapezoid perimeter.
            val goldLightC = 0xFFFFF8E1.toInt()
            val goldBright = 0xFFFFD54F.toInt()
            val goldCore = 0xFFD4AF37.toInt()
            val goldShadow = 0xFF8C6D15.toInt()
            val goldDeep = 0xFF5A4310.toInt()
            canvas.drawPath(trapezoid, stroke(withAlpha(0xFF000000.toInt(), 0.5f), 30f))
            canvas.drawPath(trapezoid, stroke(withAlpha(0xFF000000.toInt(), 0.28f), 18f))
            val strokeGrad = { colors: IntArray, width: Float ->
                Paint().apply {
                    isAntiAlias = true
                    mode = PaintMode.STROKE
                    strokeWidth = width
                    shader = Shader.makeLinearGradient(0f, 0f, boxW, boxH, colors)
                }
            }
            // Outer bevel edge (dark, recessed outer rim)
            canvas.drawPath(trapezoid, strokeGrad(intArrayOf(goldDeep, goldShadow, goldDeep), 26f))
            // Main thick gold bevel with diagonal metal sheen
            canvas.drawPath(trapezoid, strokeGrad(intArrayOf(goldLightC, goldBright, goldCore, goldShadow, goldBright), 18f))
            // Inner highlight lip (bright rim hugging the artwork)
            canvas.drawPath(trapezoid, strokeGrad(intArrayOf(0xFFFFFFFF.toInt(), goldLightC, goldLightC, goldCore), 6f))
            canvas.drawPath(trapezoid, stroke(withAlpha(0xFF000000.toInt(), 0.45f), 3f))
            canvas.drawPath(trapezoid, stroke(withAlpha(0xFF000000.toInt(), 0.25f), 8f))
            canvas.restore()
        }

        // Premiere tagline + footer
        val tagline = "• OFFICIAL PREMIERE SELECTION •"
        textSpacedCentered(tagline, W / 2f, galleryBottom + 16f - taglineFont.safeAscent(), taglineFont, fill(accent), 3f)

        val footerY = H - 32f - footerLH / 2f
        val f = font(28f, weight = FontWeight.MEDIUM)
        textVCentered("Check out this watchlist on BingeWise", W / 2f, footerY, f, fill(withAlpha(0xFFFFFFFF.toInt(), 0.7f)))
    }
}

/** EDITORIAL_SPREAD: zine masthead, two-tier poster rows and a bottom rule line. */
internal fun CardPainter.renderEditorialSpread(input: RenderStoryCardInput) {
    inDesign {
        val W = 1080f
        val H = 1920f
        val ink = 0xFF111111.toInt()
        val gray = 0xFF666666.toInt()

        canvas.drawRect(Rect.makeWH(W, H), fill(0xFFF4F2ED.toInt()))
        val pad = 48f
        val contentW = W - 2f * pad

        // Masthead
        val zineFont = font(64f, "serif", FontWeight.BLACK)
        val zineLH = zineFont.safeLineHeight()
        var y = pad + zineLH / 2f
        textVCentered("BingeWise Zine", pad, y, zineFont, fill(ink))
        y += zineLH / 2f
        canvas.drawRect(Rect.makeLTRB(pad, y, W - pad, y + 3f), fill(ink))
        y += 3f + 28f

        // Row 1: featured poster (left) + headline column (right)
        val rowGap = 24f
        val leftW = (contentW - rowGap) * 1.1f / 2f
        val rightW = (contentW - rowGap) * 0.9f / 2f

        val featured = input.posters.getOrNull(0)
        val featuredTitle = input.itemTitles.getOrNull(0).orEmpty()

        // Featured poster in a 3px-bordered, 4px-padded frame.
        val frameMargin = 3f
        val whitePad = 4f
        val posterW = leftW - 2f * frameMargin - 2f * whitePad
        val posterH = posterW / POSTER_ASPECT
        val frameY = y
        canvas.drawRect(Rect.makeLTRB(pad, frameY, pad + leftW, frameY + posterH + 2f * (frameMargin + whitePad)), fill(ink))
        canvas.drawRect(Rect.makeLTRB(pad + frameMargin, frameY + frameMargin, pad + leftW - frameMargin, frameY + posterH + 2f * frameMargin + 2f * whitePad), fill(0xFFFFFFFF.toInt()))
        val posterRect = Rect.makeLTRB(
            pad + frameMargin + whitePad,
            frameY + frameMargin + whitePad,
            pad + leftW - frameMargin - whitePad,
            frameY + frameMargin + whitePad + posterH
        )
        val img = decodeImage(featured)
        if (img != null) {
            imageCover(img, posterRect, fill(0xFFFFFFFF.toInt()))
        } else {
            canvas.drawRect(posterRect, fill(0xFFFFFFFF.toInt()))
        }

        // Featured title + year
        val featTitleFont = font(24f, weight = FontWeight.BLACK)
        val featTitleLH = featTitleFont.safeLineHeight()
        val yearF = font(18f, "monospace")
        val yearLH = yearF.safeLineHeight()
        val frameH = posterH + 2f * (frameMargin + whitePad)
        val titleTop = frameY + frameH + 10f
        textBaseline(fitText(featuredTitle.uppercase(), leftW) { featTitleFont.measureTextWidth(it) }, pad, titleTop - featTitleFont.safeAscent(), featTitleFont, fill(ink))
        val yearTop = titleTop + featTitleLH
        textBaseline("${input.itemYears.getOrNull(0)?.toString() ?: "—"} • FEATURED PICK", pad, yearTop - yearF.safeAscent(), yearF, fill(gray))
        val leftColH = frameH + 10f + featTitleLH + yearLH

        // Headline column (right of featured) — name NOT uppercased, top-aligned column.
        val headlineX = pad + leftW + rowGap
        val headlineW = rightW
        val headlineFont = font(38f, weight = FontWeight.BLACK)
        val headlineLH = 44f
        val headlineLines = wrapFitText("THE CURATED WATCHLIST", headlineW, { headlineFont.measureTextWidth(it) }, 2).let { it.ifEmpty { listOf("") } }
        val listNameFont = font(32f, "serif")
        val listNameLH = listNameFont.safeLineHeight()
        var hy = frameY
        for (line in headlineLines) {
            textBaseline(line, headlineX, hy - headlineFont.safeAscent(), headlineFont, fill(ink))
            hy += headlineLH
        }
        hy += 16f
        val listLines = wrapFitText(input.watchlistName, headlineW, { listNameFont.measureTextWidth(it) }, 6).take(3)
        for (line in listLines) {
            textBaseline(line, headlineX, hy - listNameFont.safeAscent(), listNameFont, fill(0xFF333333.toInt()))
            hy += listNameLH
        }
        val rightColH = headlineLines.size * headlineLH + 16f + listLines.size * listNameLH
        val row1H = maxOf(leftColH, rightColH)

        // Row 2: two secondary posters
        val row2Gap = rowGap
        val row2PosterW = (contentW - row2Gap) / 2f
        val row2FrameMargin = 2f
        val row2WhitePad = 4f
        val row2InnerW = row2PosterW - 2f * row2FrameMargin - 2f * row2WhitePad
        val row2PosterH = row2InnerW / POSTER_ASPECT
        val row2Y = frameY + row1H + 28f

        val col2TitleFont = font(20f, weight = FontWeight.BOLD)
        val col2TitleLH = col2TitleFont.safeLineHeight()
        val col2YearF = font(16f, "monospace")
        val col2YearLH = col2YearF.safeLineHeight()

        for (i in 0 until 2) {
            val cx0 = pad + i * (row2PosterW + row2Gap)
            canvas.drawRect(Rect.makeLTRB(cx0, row2Y, cx0 + row2PosterW, row2Y + row2InnerH2(row2PosterH, row2FrameMargin, row2WhitePad)), fill(ink))
            canvas.drawRect(
                Rect.makeLTRB(cx0 + row2FrameMargin, row2Y + row2FrameMargin, cx0 + row2PosterW - row2FrameMargin, row2Y + row2FrameMargin + row2InnerH2(row2PosterH, row2FrameMargin, row2WhitePad) - row2FrameMargin),
                fill(0xFFFFFFFF.toInt())
            )
            val innerRect = Rect.makeLTRB(
                cx0 + row2FrameMargin + row2WhitePad,
                row2Y + row2FrameMargin + row2WhitePad,
                cx0 + row2PosterW - row2FrameMargin - row2WhitePad,
                row2Y + row2FrameMargin + row2WhitePad + row2PosterH
            )
            val img2 = decodeImage(input.posters.getOrNull(i + 1))
            if (img2 != null) {
                imageCover(img2, innerRect, fill(0xFFFFFFFF.toInt()))
            } else {
                canvas.drawRect(innerRect, fill(0xFFFFFFFF.toInt()))
            }
            val title2 = input.itemTitles.getOrNull(i + 1).orEmpty().uppercase()
                val t2y = row2Y + row2InnerH2(row2PosterH, row2FrameMargin, row2WhitePad) + 8f
                textBaseline(fitText(title2, row2PosterW) { col2TitleFont.measureTextWidth(it) }, cx0, t2y - col2TitleFont.safeAscent(), col2TitleFont, fill(ink))
                textBaseline(input.itemYears.getOrNull(i + 1)?.toString() ?: "—", cx0, t2y + col2TitleLH - col2YearF.safeAscent(), col2YearF, fill(gray))
            }

        // Bottom rule + footer row
        val row2ColumnH = row2InnerH2(row2PosterH, row2FrameMargin, row2WhitePad) + 8f + col2TitleLH + col2YearLH
        val ruleY = row2Y + row2ColumnH + 16f
        canvas.drawRect(Rect.makeLTRB(pad, ruleY, W - pad, ruleY + 3f), fill(ink))
        val footerNameFont = font(28f, weight = FontWeight.BLACK)
        val footerNameLH = footerNameFont.safeLineHeight()
        val fy = ruleY + 3f + 12f
        textBaseline(fitText(input.watchlistName.uppercase(), contentW) { footerNameFont.measureTextWidth(it) }, pad, fy - footerNameFont.safeAscent(), footerNameFont, fill(ink))
        val volF = font(18f, "monospace", FontWeight.BOLD)
        val volLH = volF.safeLineHeight()
        val nameCenter = fy + footerNameLH / 2f
        val volBaseline = nameCenter - volLH / 2f - volF.safeAscent()
        textBaseline("VOL. 01 ISSUE 3 / EDITORIAL", W - pad - volF.measureTextWidth("VOL. 01 ISSUE 3 / EDITORIAL"), volBaseline, volF, fill(gray))
    }
}

private fun row2InnerH2(posterH: Float, margin: Float, whitePad: Float): Float =
    posterH + 2f * margin + 2f * whitePad
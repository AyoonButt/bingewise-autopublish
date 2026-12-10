package com.bingewise.mkt.graphics

import org.jetbrains.skia.Canvas
import org.jetbrains.skia.Data
import org.jetbrains.skia.EncodedImageFormat
import org.jetbrains.skia.Font
import org.jetbrains.skia.FontMgr
import org.jetbrains.skia.FontStyle
import org.jetbrains.skia.Image
import org.jetbrains.skia.Paint
import org.jetbrains.skia.RRect
import org.jetbrains.skia.Rect
import org.jetbrains.skia.Surface

internal fun renderPolaroidScatter(input: RenderStoryCardInput): ByteArray {
    val w = input.width
    val h = input.height
    val surface = Surface.makeRasterN32Premul(w, h)
    val canvas = surface.canvas

    drawBackground(canvas, w, h, input.accent)

    val base = w.toFloat()
    val centerX = w / 2f

    drawBrand(canvas, "BINGEWISE", centerX, 0.075f * h, fontBold(0.045f * base))
    val titleFont = fontBold(0.10f * base)
    val titleMaxW = 0.90f * w
    val titleLines = wrapFitText(input.watchlistName.uppercase(), titleMaxW, { titleFont.measureTextWidth(it) }, 2)
    val titleLH = titleFont.safeLineHeight()
    var titleY = 0.150f * h - (titleLines.size - 1) * titleLH / 2f
    for (line in titleLines) {
        val fitted = fitText(line, titleMaxW) { titleFont.measureTextWidth(it) }
        canvas.drawString(fitted, centerX - textWidth(titleFont, fitted) / 2f, titleY, titleFont, titlePaint())
        titleY += titleLH
    }

    if (input.itemCount > 1) {
        drawPill(canvas, "${input.itemCount} TITLES", centerX, 0.220f * h, fontMedium(0.045f * base), input.accent, 0.055f * w)
    }

    val specs = polaroidScatter(input.itemCount, w, h, input.seed)
    drawPolaroids(canvas, input, specs)

    drawCentered(
        canvas,
        "WHAT I'M WATCHING \u00B7 BINGEWISE",
        centerX,
        h - 0.055f * h,
        fontMedium(0.042f * base),
        footerPaint(),
        0.9f * w
    )

    val data: Data? = surface.makeImageSnapshot().encodeToData(EncodedImageFormat.PNG)
    surface.close()
    return data?.bytes ?: ByteArray(0)
}

private fun fontBold(size: Float): Font = Font(FontMgr.default.matchFamilyStyle("sans-serif", FontStyle.BOLD), size)

private fun fontMedium(size: Float): Font = Font(FontMgr.default.matchFamilyStyle("sans-serif", FontStyle.NORMAL), size)

private fun textWidth(font: Font, text: String): Float = font.measureTextWidth(text)

private fun drawBackground(canvas: Canvas, w: Int, h: Int, accent: Int) {
    val dark = 0xFF0E0E13.toInt()
    val a35 = withAlpha(accent, 0.35f)
    val a45 = withAlpha(accent, 0.45f)
    canvas.drawRect(Rect.makeWH(w.toFloat(), h.toFloat()), Paint().apply { color = dark })

    // Vertical 4-stop gradient (accent .35 → dark → dark → accent .45).
    val bands = 48
    for (i in 0 until bands) {
        val t = i.toFloat() / (bands - 1)
        val c = when {
            t < 1f / 3f -> mixInt(a35, dark, (t * 3f).coerceIn(0f, 1f))
            t < 2f / 3f -> dark
            else -> mixInt(dark, a45, ((t - 2f / 3f) * 3f).coerceIn(0f, 1f))
        }
        val y0 = h * i / bands
        val y1 = h * (i + 1) / bands
        canvas.drawRect(Rect.makeLTRB(0f, y0.toFloat(), w.toFloat(), y1.toFloat()), Paint().apply { color = c })
    }
}

private fun drawBrand(canvas: Canvas, text: String, centerX: Float, y: Float, font: Font) {
    val paint = Paint().apply { color = 0xE6FFFFFF.toInt() }
    val spacing = font.size * 0.35f
    val total = text.fold(0f) { acc, ch -> acc + textWidth(font, ch.toString()) + spacing } - spacing
    var x = centerX - total / 2f
    for (ch in text) {
        val chS = ch.toString()
        canvas.drawString(chS, x, y, font, paint)
        x += textWidth(font, chS) + spacing
    }
}

private fun drawCentered(canvas: Canvas, text: String, centerX: Float, y: Float, font: Font, paint: Paint, maxWidth: Float) {
    val fitted = fitText(text, maxWidth) { font.measureTextWidth(it) }
    canvas.drawString(fitted, centerX - textWidth(font, fitted) / 2f, y, font, paint)
}

private fun drawPill(canvas: Canvas, text: String, centerX: Float, y: Float, font: Font, accent: Int, hPadRatio: Float) {
    val textW = textWidth(font, text)
    val pad = font.size * hPadRatio
    val w = textW + pad * 2f
    val hh = font.size * 1.9f
    val fill = Paint().apply { color = accent; isAntiAlias = true }
    canvas.drawRRect(RRect.makeXYWH(centerX - w / 2f, y - hh / 2f, w, hh, hh / 2f), fill)
    val textPaint = Paint().apply { color = 0xFFFFFFFF.toInt() }
    canvas.drawString(text, centerX - textW / 2f, y + font.size * 0.36f, font, textPaint)
}

private fun titlePaint(): Paint = Paint().apply { color = 0xFFFFFFFF.toInt() }
private fun footerPaint(): Paint = Paint().apply { color = 0xB3FFFFFF.toInt() }

private fun drawPolaroids(canvas: Canvas, input: RenderStoryCardInput, specs: List<PolaroidSpec>) {
    specs.forEachIndexed { i, spec ->
        // The polaroid is a white frame (10dp padding) around an image of the
        // spec width at the StoryPoster 0.66 aspect.
        val frameW = spec.width + 20f
        val frameH = spec.width / 0.66f + 20f
        val imgW = spec.width
        val imgH = spec.width / 0.66f

        canvas.save()
        canvas.translate(spec.left + spec.width / 2f, spec.top + spec.height / 2f)
        canvas.rotate(spec.rotation, 0f, 0f)

        // Soft drop shadow (shadowElevation 18, shape rounded 6).
        val shadow = Paint().apply {
            isAntiAlias = true
            imageFilter = org.jetbrains.skia.ImageFilter.makeBlur(18f, 18f, org.jetbrains.skia.FilterTileMode.CLAMP)
            color = withAlpha(0xFF000000.toInt(), 0.35f)
        }
        canvas.drawRRect(RRect.makeXYWH(-frameW / 2f, -frameH / 2f + 4f, frameW, frameH, 6f), shadow)

        // White frame.
        canvas.drawRRect(RRect.makeXYWH(-frameW / 2f, -frameH / 2f, frameW, frameH, 6f), Paint().apply { color = 0xFFFFFFFF.toInt(); isAntiAlias = true })

        // Artwork clipped to rounded 4, exactly the 0.66 portrait area.
        canvas.save()
        canvas.clipRRect(RRect.makeXYWH(-imgW / 2f, -imgH / 2f, imgW, imgH, 4f))
        val image = input.posters.getOrNull(i)?.let { bytes -> runCatching { Image.makeFromEncoded(bytes) }.getOrNull() }
        if (image != null) {
            val sw = image.width.toFloat()
            val sh = image.height.toFloat()
            val scale = maxOf(imgW / sw, imgH / sh)
            val dw = sw * scale
            val dh = sh * scale
            canvas.drawImageRect(
                image,
                Rect.makeWH(sw, sh),
                Rect.makeXYWH(-imgW / 2f + (imgW - dw) / 2f, -imgH / 2f + (imgH - dh) / 2f, dw, dh),
                Paint()
            )
        } else {
            canvas.drawRect(Rect.makeXYWH(-imgW / 2f, -imgH / 2f, imgW, imgH), Paint().apply { color = 0xFFFFFFFF.toInt() })
        }
        canvas.restore()

        canvas.restore()
    }
}
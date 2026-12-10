package com.bingewise.mkt.graphics

import org.jetbrains.skia.Image
import org.jetbrains.skia.Rect

private fun CardPainter.heroSource(input: RenderStoryCardInput): Image? =
    decodeImage(input.backdrops.getOrNull(0)) ?: decodeImage(input.posters.getOrNull(0))

/** HERO: full-bleed landscape artwork behind a scrim, title anchored bottom. */
internal fun CardPainter.renderHero(input: RenderStoryCardInput) {
    val hero = heroSource(input)
    if (hero != null) {
        imageCover(hero, Rect.makeWH(w.toFloat(), h.toFloat()))
    } else {
        canvas.drawRect(Rect.makeWH(w.toFloat(), h.toFloat()), vGrad(0f, h.toFloat(), withAlpha(input.accent, 0.6f), 0xFF0E0E13.toInt()))
    }
    canvas.drawRect(
        Rect.makeWH(w.toFloat(), h.toFloat()),
        vGrad(0f, h.toFloat(), 0x73000000.toInt(), 0x00000000.toInt(), 0x8C000000.toInt(), 0xE6000000.toInt())
    )

    val padX = sx(72f)
    val padY = sy(72f)
    val maxW = (w - padX * 2f).coerceAtLeast(1f)
    val headerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val headerLH = headerFont.safeLineHeight()
    storyHeader(padY + headerLH / 2f)

    val footerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.MEDIUM)
    val footerLH = footerFont.safeLineHeight()
    val spacer = sy(56f)
    val footerCenter = h - padY - footerLH / 2f
    storyFooter(footerCenter, maxW)

    val nameFont = font(fz(68f), weight = org.jetbrains.skia.FontWeight.BLACK)
    val nameLH = nameFont.safeLineHeight()
    val descFont = font(fz(32f))
    val dLH = descFont.safeLineHeight()
    val descLines = input.description?.takeIf { it.isNotBlank() }?.let {
        wrapFitText(it, maxW, { textWidth(descFont, it) }, 3)
    }
    val pillFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val pillH = 2f * sx(14f) + (pillFont.safeLineHeight())
    val showPill = input.itemCount > 1
    val titleH = nameLH * 2 +
        (if (descLines != null) sx(20f) + dLH * descLines.size + sx(20f) else sx(20f)) +
        (if (showPill) pillH else 0f)
    val titleCenter = footerCenter - footerLH / 2f - spacer - titleH / 2f
    storyTitleBlock(input.accent, input.watchlistName, input.description, input.itemCount, titleCenter, maxW)
}

/** PODIUM_3D: angled 3-poster podium with the rank-1 card centered and up-scaled. */
internal fun CardPainter.renderPodium3D(input: RenderStoryCardInput) {
    val backdrop = decodeImage(input.backdrops.getOrNull(0))
    if (backdrop != null) {
        imageCover(backdrop, Rect.makeWH(w.toFloat(), h.toFloat()))
        canvas.drawRect(Rect.makeWH(w.toFloat(), h.toFloat()), fill(0x99000000.toInt()))
    } else {
        sharedBackground(input.accent)
    }

    val padX = sx(72f)
    val padY = sy(72f)
    val maxW = (w - padX * 2f).coerceAtLeast(1f)
    val headerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val headerLH = headerFont.safeLineHeight()
    storyHeader(padY + headerLH / 2f)

    val footerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.MEDIUM)
    val footerLH = footerFont.safeLineHeight()
    val spacer = sy(56f)
    val footerCenter = h - padY - footerLH / 2f

    val nameFont = font(fz(68f), weight = org.jetbrains.skia.FontWeight.BLACK)
    val nameLH = nameFont.safeLineHeight()
    val pillFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val pillH = 2f * sx(14f) + (pillFont.safeLineHeight())
    val showPill = input.itemCount > 1
    val titleH = nameLH * 2 + sx(20f) + (if (showPill) pillH else 0f)
    val titleCenter = footerCenter - footerLH / 2f - spacer - titleH / 2f

    val headerBottom = padY + headerLH
    val titleTop = titleCenter - titleH / 2f
    val centerW = sx(380f)
    val sideW = sx(300f)
    val centerH = centerW / POSTER_ASPECT
    val sideH = sideW / POSTER_ASPECT
    val rowH = centerH
    val areaTop = headerBottom + (titleTop - headerBottom - rowH) / 2f
    val areaCenterY = areaTop + rowH / 2f

    // Left/right card positions (centered in the Row box via CenterStart/End + offset ±16).
    val leftCenterX = padX + sx(16f) + sideW / 2f
    val rightCenterX = w - padX - sx(16f) - sideW / 2f

    // Outline rank number behind the center card.
    val rankFont = font(fz(160f), weight = org.jetbrains.skia.FontWeight.BLACK)
    textVCentered("1", cx, areaCenterY, rankFont, fill(withAlpha(0xFFFFFFFF.toInt(), 0.08f)))

    // Left (rank 2) — rotationY=25 ≈ skew + scale, alpha 0.7.
    val leftImg = decodeImage(input.posters.getOrNull(1))
    canvas.save()
    canvas.translate(leftCenterX, areaCenterY)
    canvas.skew(0.22f, 0f)
    canvas.scale(0.85f, 0.85f)
    canvas.saveLayer(Rect.makeXYWH(-sideW, -sideH, sideW * 2f, sideH * 2f),
        fill(withAlpha(0xFFFFFFFF.toInt(), 0.7f)))
    storyPosterCard(leftImg, Rect.makeXYWH(-sideW / 2f, -sideH / 2f, sideW, sideH), sx(16f))
    canvas.restore()
    canvas.restore()

    // Right (rank 3) — mirrored skew.
    val rightImg = decodeImage(input.posters.getOrNull(2))
    canvas.save()
    canvas.translate(rightCenterX, areaCenterY)
    canvas.skew(-0.22f, 0f)
    canvas.scale(0.85f, 0.85f)
    canvas.saveLayer(Rect.makeXYWH(-sideW, -sideH, sideW * 2f, sideH * 2f),
        fill(withAlpha(0xFFFFFFFF.toInt(), 0.7f)))
    storyPosterCard(rightImg, Rect.makeXYWH(-sideW / 2f, -sideH / 2f, sideW, sideH), sx(16f))
    canvas.restore()
    canvas.restore()

    // Center (rank 1), up-scaled with an elevated shadow.
    val centerImg = decodeImage(input.posters.getOrNull(0))
    val centerCard = Rect.makeXYWH(cx - centerW / 2f, areaTop, centerW, centerH)
    rrectShadow(centerCard.left, centerCard.top, centerCard.width, centerCard.height, sx(16f), 0f, sy(24f), sx(40f), 2f, 0x55000000.toInt())
    canvas.save()
    canvas.translate(cx, areaCenterY)
    canvas.scale(1.1f, 1.1f)
    storyPosterCard(centerImg, Rect.makeXYWH(-centerW / 2f, -centerH / 2f, centerW, centerH), sx(16f))
    canvas.restore()

    storyTitleBlock(input.accent, input.watchlistName, input.description, input.itemCount, titleCenter, maxW)
    storyFooter(footerCenter, maxW)
}

/** STREAMING_UI: Netflix-style list with hero poster + rail. */
internal fun CardPainter.renderStreamingUi(input: RenderStoryCardInput) {
    canvas.drawRect(Rect.makeWH(w.toFloat(), h.toFloat()), fill(0xFF0A0A0F.toInt()))

    val hero = decodeImage(input.backdrops.getOrNull(0)) ?: decodeImage(input.posters.getOrNull(0))
    if (hero != null) {
        canvas.saveLayer(Rect.makeWH(w.toFloat(), h.toFloat()), fill(withAlpha(0xFFFFFFFF.toInt(), 0.25f)))
        imageCover(hero, Rect.makeWH(w.toFloat(), h.toFloat()), blur(sx(32f)))
        canvas.restore()
    }
    canvas.saveLayer(Rect.makeWH(w.toFloat(), h.toFloat()), fill(withAlpha(0xFFFFFFFF.toInt(), 0.2f)))
    canvas.drawRect(Rect.makeWH(w.toFloat(), h.toFloat()), rGrad(cx, cy, minOf(w, h) / 2f, intArrayOf(input.accent, 0x00000000.toInt())))
    canvas.restore()

    val padX = sx(64f)
    val padY = sy(64f)
    val gw = (w - padX * 2f).coerceAtLeast(1f)
    val maxW = gw

    // Header row
    val hFont = font(fz(14f), weight = org.jetbrains.skia.FontWeight.BLACK)
    val hLH = hFont.safeLineHeight()
    val headerTop = padY
    val brandTracked = { t: String -> var s = 0f; for (ch in t) s += textWidth(hFont, ch.toString()); s + sx(2f) * (t.length - 1) }
    textSpacedCentered("BINGEWISE", padX + brandTracked("BINGEWISE") / 2f, headerTop - hFont.safeAscent(), hFont, fill(input.accent), sx(2f))
    textCentered("MY LIST", w - padX - textWidth(hFont, "MY LIST") / 2f, headerTop - hFont.safeAscent(), hFont, fill(withAlpha(0xFFFFFFFF.toInt(), 0.6f)))

    // Rail sizes
    val titleFont = font(fz(32f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val titleLH = titleFont.safeLineHeight()
    val railSpacing = sx(20f)
    val cellW = (gw - railSpacing * 3f) / 4f
    val cellH = cellW / POSTER_ASPECT
    val railBlock = titleLH + sy(24f) + cellH

    val footerFont = font(fz(28f), weight = org.jetbrains.skia.FontWeight.MEDIUM)
    val footerLH = footerFont.safeLineHeight()
    val footerCenter = h - padY - footerLH / 2f

    // Vertical flow: header + 48 | featured (weight) | 48 | rail | 56 | footer.
    val railTitleTop = h - padY - footerLH - sy(56f) - railBlock
    val railY = railTitleTop + titleLH + sy(24f)
    val featuredTop = padY + hLH + sy(48f)
    val featuredBottom = railTitleTop - sy(48f)
    val featuredH = (featuredBottom - featuredTop).coerceAtLeast(1f)

    // Featured column (poster + spacer 32 + controls) centered in the area.
    val heroPosterW = sx(520f)
    val heroPosterH = heroPosterW / POSTER_ASPECT
    val btnFont = font(fz(24f), weight = org.jetbrains.skia.FontWeight.BOLD)
    val btnLH = btnFont.safeLineHeight()
    val btnH = sy(16f) * 2f + btnLH
    val playText = "▶ Play"
    val saveText = "+ Save"
    val playW = textWidth(btnFont, playText) + sx(48f) * 2f
    val saveW = textWidth(btnFont, saveText) + sx(48f) * 2f
    val controlGap = sx(16f)
    val columnH = heroPosterH + sy(32f) + btnH
    val hy = featuredTop + (featuredH - columnH) / 2f
    val hx = cx - heroPosterW / 2f

    val heroImg = decodeImage(input.posters.getOrNull(0))
    rrectShadow(hx, hy, heroPosterW, heroPosterH, sx(16f), 0f, sy(24f), sx(40f), 1f, 0x66000000.toInt())
    storyPosterCard(heroImg, Rect.makeXYWH(hx, hy, heroPosterW, heroPosterH), sx(16f))

    // TOP 10 badge (offset -8, 20 from the poster's top-left corner).
    val topF = font(fz(12f), weight = org.jetbrains.skia.FontWeight.BLACK)
    val topH = topF.safeLineHeight()
    val bigF = font(fz(24f), weight = org.jetbrains.skia.FontWeight.BLACK)
    val bigH = bigF.safeLineHeight()
    val badgeW = maxOf(textWidth(topF, "TOP"), textWidth(bigF, "10")) + sx(12f) * 2f
    val badgeH = sy(6f) * 2f + topH + bigH
    val badgeX = hx - sx(8f)
    val badgeY = hy + sy(20f)
    rrect(badgeX, badgeY, badgeW, badgeH, sx(4f), fill(input.accent))
    textCentered("TOP", badgeX + badgeW / 2f, badgeY + sy(6f) - topF.safeAscent(), topF, fill(0xFFFFFFFF.toInt()))
    textCentered("10", badgeX + badgeW / 2f, badgeY + sy(6f) + topH - bigF.safeAscent(), bigF, fill(0xFFFFFFFF.toInt()))

    // Controls (group centered, gap 16).
    val groupW = playW + controlGap + saveW
    val playX = cx - groupW / 2f
    val saveX = playX + playW + controlGap
    val controlY = hy + heroPosterH + sy(32f)
    rrect(playX, controlY, playW, btnH, sx(8f), fill(0xFFFFFFFF.toInt()))
    textVCentered(playText, playX + playW / 2f, controlY + btnH / 2f, btnFont, fill(0xFF000000.toInt()))
    rrect(saveX, controlY, saveW, btnH, sx(8f), fill(withAlpha(0xFFFFFFFF.toInt(), 0.2f)))
    textVCentered(saveText, saveX + saveW / 2f, controlY + btnH / 2f, btnFont, fill(0xFFFFFFFF.toInt()))

    // Rail
    val title = "Trending in ${input.watchlistName}"
    val fittedTitle = fitText(title, maxW) { textWidth(titleFont, it) }
    textBaseline(fittedTitle, padX, railTitleTop - titleFont.safeAscent(), titleFont, fill(0xFFFFFFFF.toInt()))
    repeat(4) { i ->
        if (i >= input.posterCount) return@repeat
        val img = decodeImage(input.posters.getOrNull(i + 1))
        val x = padX + i * (cellW + railSpacing)
        storyPosterCard(img, Rect.makeXYWH(x, railY, cellW, cellH), sx(8f))
    }

    storyFooter(footerCenter, maxW)
}
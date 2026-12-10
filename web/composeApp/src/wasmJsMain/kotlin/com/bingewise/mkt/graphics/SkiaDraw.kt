package com.bingewise.mkt.graphics

import org.jetbrains.skia.Canvas
import org.jetbrains.skia.FilterTileMode
import org.jetbrains.skia.Font
import org.jetbrains.skia.FontMgr
import org.jetbrains.skia.FontMetrics
import org.jetbrains.skia.FontSlant
import org.jetbrains.skia.FontStyle
import org.jetbrains.skia.FontWeight
import org.jetbrains.skia.FontWidth
import org.jetbrains.skia.Image
import org.jetbrains.skia.ImageFilter
import org.jetbrains.skia.Paint
import org.jetbrains.skia.PaintMode
import org.jetbrains.skia.PaintStrokeCap
import org.jetbrains.skia.RRect
import org.jetbrains.skia.Rect
import org.jetbrains.skia.Shader
import org.jetbrains.skia.Data
import org.jetbrains.skia.Typeface
import marketing_studio.composeapp.generated.resources.Res
import kotlin.js.ExperimentalWasmJsInterop
import kotlin.JsFun

/**
 * Shared Skia drawing helpers for the story-card renderers. All layouts are
 * designed on a 1080x1920 canvas (the original is composed under Density(1f));
 * [CardPainter] scales every "design px" by width/height factors so a layout
 * translates cleanly to any platform preset (1000x1500, 1080x1350, …).
 *
 * Text rendering uses the browser's Canvas 2D API (via [drawTextViaBrowser])
 * because Skia's `drawString` silently fails in wasmJs builds.
 */
class CardPainter(val canvas: Canvas, val w: Int, val h: Int) {
    val kx = w / 1080f
    val ky = h / 1920f
    val cx = w / 2f
    val cy = h / 2f

    fun sx(v: Float): Float = v * kx
    fun sy(v: Float): Float = v * ky
    fun fz(sp: Float): Float = sp * kx
    fun px(v: Float): Float = v.roundToNearestPixel()

    fun font(size: Float, family: String = "sans-serif", weight: Int = FontWeight.NORMAL): Font {
        val style = FontStyle(weight.coerceIn(0, 1000), FontWidth.NORMAL, FontSlant.UPRIGHT)
        val face = loadedTypeface(weight)
            ?: FontMgr.default.matchFamilyStyle(family, style)
            ?: FontMgr.default.matchFamilyStyle(family, FontStyle.NORMAL)
            ?: FontMgr.default.matchFamilyStyle("sans-serif", FontStyle.NORMAL)
        return Font(face, size)
    }

    fun metrics(font: Font): FontMetrics = font.metrics

    fun textWidth(font: Font, text: String): Float {
        val skiaWidth = font.measureTextWidth(text)
        if (skiaWidth > 0f) return skiaWidth
        return browserMeasureText(text, font.size, weightName(font))
    }

    fun fill(color: Int): Paint = Paint().apply { this.color = color; isAntiAlias = true }
    fun fill(alpha: Float, color: Int): Paint = fill(withAlpha(color, alpha))

    fun stroke(color: Int, width: Float, cap: PaintStrokeCap = PaintStrokeCap.ROUND): Paint =
        Paint().apply {
            this.color = color; isAntiAlias = true; mode = PaintMode.STROKE
            strokeWidth = width; this.strokeCap = cap
        }

    fun vGrad(y0: Float, y1: Float, vararg colors: Int): Paint =
        Paint().apply { isAntiAlias = true; shader = Shader.makeLinearGradient(0f, y0, 0f, y1, colors) }

    fun lGrad(x0: Float, y0: Float, x1: Float, y1: Float, colors: IntArray): Paint =
        Paint().apply { isAntiAlias = true; shader = Shader.makeLinearGradient(x0, y0, x1, y1, colors) }

    fun rGrad(x: Float, y: Float, radius: Float, colors: IntArray): Paint =
        Paint().apply { isAntiAlias = true; shader = Shader.makeRadialGradient(x, y, radius, colors) }

    fun blur(sigma: Float): Paint =
        Paint().apply { isAntiAlias = true; imageFilter = ImageFilter.makeBlur(sigma, sigma, FilterTileMode.CLAMP) }

    fun rect(x: Float, y: Float, w: Float, h: Float, paint: Paint) {
        canvas.drawRect(Rect.makeXYWH(x, y, w, h), paint)
    }

    fun rrect(x: Float, y: Float, w: Float, h: Float, r: Float, paint: Paint) {
        canvas.drawRRect(RRect.makeXYWH(x, y, w, h, r, r), paint)
    }

    fun strokeRRect(x: Float, y: Float, w: Float, h: Float, r: Float, paint: Paint) {
        canvas.drawRRect(RRect.makeXYWH(x, y, w, h, r, r), paint)
    }

    fun circle(x: Float, y: Float, radius: Float, paint: Paint) {
        canvas.drawCircle(x, y, radius, paint)
    }

    fun rectShadow(x: Float, y: Float, w: Float, h: Float, dx: Float, dy: Float, blur: Float, spread: Float, color: Int) {
        canvas.drawRectShadowNoclip(Rect.makeXYWH(x, y, w, h), dx, dy, blur, spread, color)
    }

    fun rrectShadow(x: Float, y: Float, w: Float, h: Float, radius: Float, dx: Float, dy: Float, blur: Float, spread: Float, color: Int) {
        rectShadow(x, y, w, h, dx, dy, blur, spread, color)
    }

    // ─── Text rendering via browser Canvas 2D API ───────────────────────

    private fun weightName(font: Font): String {
        val w = font.typeface?.fontStyle?.weight ?: 400
        return when {
            w >= 900 -> "900"
            w >= 800 -> "800"
            w >= 700 -> "bold"
            w >= 600 -> "600"
            w >= 500 -> "500"
            else -> "normal"
        }
    }

    private fun cssColor(argb: Int): String {
        val r = (argb shr 16) and 0xFF
        val g = (argb shr 8) and 0xFF
        val b = argb and 0xFF
        val a = ((argb ushr 24) and 0xFF) / 255.0
        return "rgba($r,$g,$b,$a)"
    }

    /**
     * Draws [text] at baseline position ([x], [y]) using the browser's
     * Canvas 2D API. The rendered pixels are captured as a PNG and drawn
     * onto the Skia canvas as an image.
     */
    private fun drawTextViaBrowser(text: String, x: Float, y: Float, font: Font, paint: Paint) {
        if (text.isEmpty()) return
        val dataUrl = browserRenderText(text, font.size, weightName(font), cssColor(paint.color))
        val pngBytes = kotlin.io.encoding.Base64.decode(dataUrl)
        val image = decodeImage(pngBytes) ?: return
        // The browser canvas renders with textBaseline='top', so the image top
        // corresponds to the top of the text. In Skia, [y] is the alphabetic baseline.
        // Approximate ascent as -fontSize * 0.8 when Skia metrics are unavailable.
        val m = font.metrics
        val ascent = if (m.ascent != 0f) m.ascent else -(font.size * 0.8f)
        canvas.drawImage(image, x, y + ascent)
    }

    fun textBaseline(text: String, x: Float, y: Float, font: Font, paint: Paint) {
        drawTextViaBrowser(text, x, y, font, paint)
    }

    fun textCentered(text: String, x: Float, y: Float, font: Font, paint: Paint) {
        val tw = textWidth(font, text)
        drawTextViaBrowser(text, x - tw / 2f, y, font, paint)
    }

    fun textVCentered(text: String, x: Float, y: Float, font: Font, paint: Paint) {
        val m = metrics(font)
        val ascent = if (m.ascent != 0f) m.ascent else -(font.size * 0.8f)
        val descent = if (m.descent != 0f) m.descent else font.size * 0.2f
        val baseline = y - (ascent + descent) / 2f
        val tw = textWidth(font, text)
        drawTextViaBrowser(text, x - tw / 2f, baseline, font, paint)
    }

    fun textInBox(text: String, box: Rect, font: Font, paint: Paint, maxLines: Int = 1, centerY: Float = box.top + box.height / 2f) {
        val m = metrics(font)
        val ascent = if (m.ascent != 0f) m.ascent else -(font.size * 0.8f)
        val descent = if (m.descent != 0f) m.descent else font.size * 0.2f
        val lineHeight = (-ascent + descent)
        val lines = wrapFitText(text, box.width, { textWidth(font, it) }, maxLines)
        val total = lineHeight * lines.size - if (lines.isEmpty()) 0f else descent
        var lineY = centerY - total / 2f - ascent
        for (line in lines) {
            drawTextViaBrowser(line, box.left + box.width / 2f - textWidth(font, line) / 2f, lineY, font, paint)
            lineY += lineHeight
        }
    }

    fun textSpacedCentered(text: String, x: Float, y: Float, font: Font, paint: Paint, tracking: Float) {
        if (text.isEmpty()) return
        var total = 0f
        for (ch in text) total += textWidth(font, ch.toString())
        total += tracking * (text.length - 1)
        var curX = x - total / 2f
        for (ch in text) {
            val cs = ch.toString()
            drawTextViaBrowser(cs, curX, y, font, paint)
            curX += textWidth(font, cs) + tracking
        }
    }

    // ─── Image drawing (unchanged) ───────────────────────────────────────

    fun imageCover(image: Image, dst: Rect, paint: Paint? = null) {
        val sw = image.width.toFloat()
        val sh = image.height.toFloat()
        val scale = maxOf(dst.width / sw, dst.height / sh)
        val dw = sw * scale
        val dh = sh * scale
        val dx = dst.left + (dst.width - dw) / 2f
        val dy = dst.top + (dst.height - dh) / 2f
        canvas.drawImageRect(image, Rect.makeWH(sw, sh), Rect.makeXYWH(dx, dy, dw, dh), paint ?: Paint())
    }

    fun poster(image: Image?, dst: Rect, radius: Float = 0f, fallbackBg: Int = 0xFF14203D.toInt(), placeholder: Boolean = true) {
        if (radius > 0f && image != null) {
            canvas.save()
            canvas.clipRRect(RRect.makeXYWH(dst.left, dst.top, dst.width, dst.height, radius, radius))
            imageCover(image, dst)
            canvas.restore()
            return
        }
        if (image != null) { imageCover(image, dst); return }
        if (!placeholder) return
        canvas.drawRRect(RRect.makeXYWH(dst.left, dst.top, dst.width, dst.height, radius, radius), fill(fallbackBg))
        val label = "NO POSTER"
        val capFont = font(sx(30f), weight = FontWeight.MEDIUM)
        val capPaint = fill(0x8AFFFFFF.toInt())
        textVCentered(label, dst.left + dst.width / 2f, dst.top + dst.height / 2f, capFont, capPaint)
    }
}

// ─── Browser Canvas 2D text helpers ──────────────────────────────────────

/** CSS font-weight string for the numeric Skia weight. */
private fun weightName(font: Font): String {
    val w = font.typeface?.fontStyle?.weight ?: 400
    return when {
        w >= 900 -> "900"; w >= 800 -> "800"; w >= 700 -> "bold"
        w >= 600 -> "600"; w >= 500 -> "500"; else -> "normal"
    }
}

/**
 * Renders [text] using the browser's Canvas 2D API and returns the result
 * as a base64-encoded PNG string (without the `data:image/png;base64,` prefix).
 *
 * Uses `textBaseline = 'top'` so the caller must account for ascent when
 * positioning the resulting image on the Skia canvas.
 */
@OptIn(ExperimentalWasmJsInterop::class)
@JsFun("""(text, fontSize, fontWeight, color) => {
    var c = document.createElement('canvas');
    c.width = 4096; c.height = 512;
    var ctx = c.getContext('2d');
    var font = fontWeight + ' ' + Math.round(fontSize) + 'px Montserrat, sans-serif';
    ctx.font = font;
    ctx.fillStyle = color;
    ctx.textBaseline = 'top';
    ctx.fillText(text, 0, 0);
    var m = ctx.measureText(text);
    var w = Math.ceil(m.width) + 4;
    var h = Math.ceil(fontSize * 1.4) + 4;
    if (w < 1) w = 1; if (h < 1) h = 1;
    var r = document.createElement('canvas');
    r.width = w; r.height = h;
    var rc = r.getContext('2d');
    rc.font = font;
    rc.fillStyle = color;
    rc.textBaseline = 'top';
    rc.fillText(text, 2, 2);
    var url = r.toDataURL('image/png');
    return url.substring(url.indexOf(',') + 1);
}""")
private external fun browserRenderText(text: String, fontSize: Float, fontWeight: String, color: String): String

/**
 * Measures [text] width in pixels using the browser's Canvas 2D API.
 * Used as a fallback when Skia's [Font.measureTextWidth] returns 0.
 */
@OptIn(ExperimentalWasmJsInterop::class)
@JsFun("""(text, fontSize, fontWeight) => {
    var c = document.createElement('canvas');
    var ctx = c.getContext('2d');
    ctx.font = fontWeight + ' ' + Math.round(fontSize) + 'px Montserrat, sans-serif';
    return ctx.measureText(text).width;
}""")
private external fun browserMeasureText(text: String, fontSize: Float, fontWeight: String): Float

// ─── Misc helpers ────────────────────────────────────────────────────────

fun withAlpha(color: Int, alpha: Float): Int {
    val a = (alpha.coerceIn(0f, 1f) * 255).toInt()
    return (a shl 24) or (color and 0x00FFFFFF)
}

fun mixInt(a: Int, b: Int, t: Float): Int {
    fun ch(sh: Int): Int = (((a shr sh) and 0xff) * (1f - t) + ((b shr sh) and 0xff) * t).toInt().coerceIn(0, 255)
    return (ch(24) shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
}

private fun Float.roundToNearestPixel(): Float = kotlin.math.round(this)

internal fun decodeImage(bytes: ByteArray?): Image? =
    bytes?.let { runCatching { Image.makeFromEncoded(it) }.getOrNull() }

// ─── Safe font metrics (fallback when Skia typeface has 0 glyphs) ───────

/** Like [FontMetrics.ascent] but falls back to -size*0.8 when the typeface is broken. */
internal fun Font.safeAscent(): Float {
    val a = metrics.ascent
    return if (a != 0f) a else -(size * 0.8f)
}

/** Like [FontMetrics.descent] but falls back to size*0.2 when the typeface is broken. */
internal fun Font.safeDescent(): Float {
    val d = metrics.descent
    return if (d != 0f) d else size * 0.2f
}

/** Positive line height (-ascent + descent) with fallback. */
internal fun Font.safeLineHeight(): Float = -safeAscent() + safeDescent()

// ─── Skia font cache (used for metrics + fallback measurement) ──────────

private object SkiaFontCache {
    private var regular: Typeface? = null
    private var bold: Typeface? = null

    fun isLoaded(): Boolean = regular != null || bold != null

    fun putRegular(bytes: ByteArray) {
        if (!isFontData(bytes)) return
        val data = Data.makeFromBytes(bytes)
        regular = FontMgr.default.makeFromData(data)
    }

    fun putBold(bytes: ByteArray) {
        if (!isFontData(bytes)) return
        val data = Data.makeFromBytes(bytes)
        bold = FontMgr.default.makeFromData(data)
    }

    fun forWeight(weight: Int): Typeface? =
        if (weight >= FontWeight.BOLD) (bold ?: regular) else (regular ?: bold)
}

private fun loadedTypeface(weight: Int): Typeface? = SkiaFontCache.forWeight(weight)

/**
 * Guards against handing garbage (e.g. an HTML error page saved as a .ttf) to
 * Skia's font parser, which traps the wasm runtime (SIGILL) instead of failing
 * gracefully. Accepts TrueType/OpenType collections and single fonts.
 */
private fun isFontData(bytes: ByteArray): Boolean {
    if (bytes.size < 4) return false
    val b0 = bytes[0].toInt() and 0xFF
    val b1 = bytes[1].toInt() and 0xFF
    val b2 = bytes[2].toInt() and 0xFF
    val b3 = bytes[3].toInt() and 0xFF
    // 0x00010000, 'true', 'typ1', 'OTTO', 'ttcf'
    return (b0 == 0x00 && b1 == 0x01 && b2 == 0x00 && b3 == 0x00) ||
        (b0 == 't'.code && b1 == 'r'.code && b2 == 'u'.code && b3 == 'e'.code) ||
        (b0 == 't'.code && b1 == 'y'.code && b2 == 'p'.code && b3 == '1'.code) ||
        (b0 == 'O'.code && b1 == 'T'.code && b2 == 'T'.code && b3 == 'O'.code) ||
        (b0 == 't'.code && b1 == 't'.code && b2 == 'c'.code && b3 == 'f'.code)
}

/** Pre-loads Montserrat fonts from Compose resources for Skia metrics. */
suspend fun preloadSkiaFonts() {
    if (SkiaFontCache.isLoaded()) return
    try {
        val regularBytes = Res.readBytes("font/montserrat_regular.ttf")
        if (!isFontData(regularBytes)) {
            println("MKT Skia font preload skipped montserrat_regular.ttf: not font data (${regularBytes.size} bytes)")
        }
        SkiaFontCache.putRegular(regularBytes)
        val boldBytes = Res.readBytes("font/montserrat_extrabold.ttf")
        if (!isFontData(boldBytes)) {
            println("MKT Skia font preload skipped montserrat_extrabold.ttf: not font data (${boldBytes.size} bytes)")
        }
        SkiaFontCache.putBold(boldBytes)
        println("MKT Skia fonts preloaded (${regularBytes.size} + ${boldBytes.size} bytes)")
    } catch (e: Throwable) {
        println("MKT Skia font preload failed: ${e::class.simpleName}: ${e.message}")
    }
}
package com.bingewise.mkt.graphics

import org.jetbrains.skia.ColorSpace
import org.jetbrains.skia.EncodedImageFormat
import org.jetbrains.skia.Image
import org.jetbrains.skia.ImageInfo
import org.jetbrains.skia.Paint
import org.jetbrains.skia.Rect
import org.jetbrains.skia.Surface
import io.ktor.client.call.body
import io.ktor.client.request.get
import com.bingewise.mkt.data.platformHttpClient

/** Loads the three CTA PNGs from wasmJs resources/. */
actual fun loadCtaAssets(): CtaAssets {
    // wasmJs: resources are served by the dev server. Synchronous XHR is not
    // available in Kotlin/Wasm's type system, so we return nulls and let the
    // renderer fall back to the logo-less CTA frame. The badge images can be
    // loaded asynchronously later if needed.
    return CtaAssets(logoBytes = null, appStoreBadgeBytes = null, googlePlayBadgeBytes = null)
}

/** Async version for wasmJs — loads resources via Ktor HttpClient. */
actual suspend fun loadCtaAssetsAsync(): CtaAssets? {
    // Also preload Skia fonts for canvas text rendering.
    preloadSkiaFonts()
    return try {
        val client = platformHttpClient()
        
        val logo = try {
            client.get("/assets/branding/logo.png").body<ByteArray>()
        } catch (e: Exception) {
            println("MKT CTA logo load failed: ${e.message}")
            null
        }
        
        val appStore = try {
            client.get("/assets/badges/app_store.png").body<ByteArray>()
        } catch (e: Exception) {
            println("MKT CTA app store badge load failed: ${e.message}")
            null
        }
        
        val googlePlay = try {
            client.get("/assets/badges/google_play.png").body<ByteArray>()
        } catch (e: Exception) {
            println("MKT CTA google play badge load failed: ${e.message}")
            null
        }
        
        client.close()
        
        CtaAssets(logoBytes = logo, appStoreBadgeBytes = appStore, googlePlayBadgeBytes = googlePlay)
    } catch (e: Exception) {
        println("MKT CTA asset load failed: ${e.message}")
        null
    }
}

/**
 * Scales a captured 1080x1920 story card into an exact platform box. Like the
 * legacy Skia painters, the design fills the box (non-uniform scale when the
 * aspect differs), so the TikTok 9:16 preset is untouched.
 */
actual fun resizeStoryPng(bytes: ByteArray, width: Int, height: Int): ByteArray {
    if (bytes.isEmpty()) {
        println("MKT resize got EMPTY input ($width x $height)")
        return bytes
    }
    val img = Image.makeFromEncoded(bytes)
    if (img == null) {
        println("MKT resize decode FAILED for ${bytes.size}-byte png ($width x $height)")
        return bytes
    }
    // Optimization: if the source already matches the target exactly, just return it
    if (img.width == width && img.height == height) {
        return bytes
    }

    val srcW = img.width.toFloat()
    val srcH = img.height.toFloat()

    // Create an explicit image info configuration with standard sRGB color space attached to unify rendering curves.
    val info = ImageInfo.makeN32Premul(width, height, ColorSpace.sRGB)
    val surface = Surface.makeRaster(info)
    val canvas = surface.canvas

    canvas.drawImageRect(
        img,
        Rect.makeWH(srcW, srcH),
        Rect.makeWH(width.toFloat(), height.toFloat()),
        Paint()
    )
    val data = surface.makeImageSnapshot().encodeToData(EncodedImageFormat.PNG)
    surface.close()
    val out = data?.bytes ?: bytes
    println("MKT resize ${img.width}x${img.height} -> ${width}x$height png ${out.size} bytes")
    return out
}
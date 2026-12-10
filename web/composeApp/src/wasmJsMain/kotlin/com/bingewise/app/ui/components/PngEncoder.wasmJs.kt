package com.bingewise.app.ui.components

import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asSkiaBitmap
import org.jetbrains.skia.EncodedImageFormat
import org.jetbrains.skia.Image

/**
 * Skia (wasm) backend for PNG encoding. Compose's [ImageBitmap] on this target
 * is skia-backed with premultiplied ARGB_8888 pixels; re-homed into a BGRA_N32
 * premultiplied bitmap (byte-identical on this little-endian target) and
 * encoded directly to PNG.
 */
internal actual fun encodePng(image: ImageBitmap): ByteArray? {
    // Encode straight from the Skia bitmap behind the ImageBitmap. Copying it
    // out through toPixelMap() moved 8 MB per capture (2M pixels, per-channel)
    // before the encoder had even started.
    return try {
        if (image.width <= 0 || image.height <= 0) return null
        Image.makeFromBitmap(image.asSkiaBitmap())
            .encodeToData(EncodedImageFormat.PNG)
            ?.bytes
    } catch (e: Exception) {
        null
    }
}
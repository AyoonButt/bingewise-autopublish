package com.bingewise.app.ui.components

import androidx.compose.ui.graphics.Canvas
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.toComposeImageBitmap
import androidx.compose.ui.graphics.toPixelMap
import org.jetbrains.skia.Image
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull

class PngEncodeTest {
    @Test
    fun encodesTheDrawPixelsAtTheSameSize() {
        val bitmap = ImageBitmap(32, 48)
        val paint = Paint().apply { color = Color(0xFFFF0000) }
        Canvas(bitmap).drawRect(left = 0f, top = 0f, right = 32f, bottom = 48f, paint = paint)

        val png = assertNotNull(encodePng(bitmap))
        val decoded = assertNotNull(Image.makeFromEncoded(png))
        assertEquals(32, decoded.width)
        assertEquals(48, decoded.height)

        val pixel = decoded.toComposeImageBitmap().toPixelMap()[16, 24]
        assertEquals(1f, pixel.red, 0.01f)
        assertEquals(0f, pixel.green, 0.01f)
        assertEquals(0f, pixel.blue, 0.01f)
    }
}

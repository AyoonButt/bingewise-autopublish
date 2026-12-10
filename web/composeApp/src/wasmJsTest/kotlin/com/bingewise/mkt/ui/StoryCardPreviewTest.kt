package com.bingewise.mkt.ui

import com.bingewise.mkt.graphics.RenderStoryCardInput
import com.bingewise.mkt.graphics.renderStoryCard
import com.bingewise.mkt.model.StoryCardVariant
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class StoryCardPreviewTest {
    @Test
    fun ctaUsesSkiaRendererInsteadOfComposeCardVariant() {
        assertNull(composeCardVariant(StoryCardVariant.CTA))
        assertNotNull(composeCardVariant(StoryCardVariant.COLLAGE))
    }

    @Test
    fun ctaRendererReturnsPngAtRequestedDimensions() {
        val width = 1000
        val height = 1500
        val png = renderStoryCard(
            RenderStoryCardInput(
                width = width,
                height = height,
                accent = 0xFF1565C0.toInt(),
                watchlistName = "Test watchlist",
                itemCount = 3,
                seed = 1,
                variant = StoryCardVariant.CTA
            )
        )

        assertTrue(png.size >= 24, "CTA renderer returned an empty or truncated PNG")
        assertEquals(0x89, png[0].toInt() and 0xFF)
        assertEquals(0x50, png[1].toInt() and 0xFF)
        assertEquals(width, readPngInt(png, 16))
        assertEquals(height, readPngInt(png, 20))
    }

    private fun readPngInt(bytes: ByteArray, offset: Int): Int =
        ((bytes[offset].toInt() and 0xFF) shl 24) or
            ((bytes[offset + 1].toInt() and 0xFF) shl 16) or
            ((bytes[offset + 2].toInt() and 0xFF) shl 8) or
            (bytes[offset + 3].toInt() and 0xFF)
}

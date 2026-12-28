package com.bingewise.mkt.graphics

import kotlin.math.abs
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class FanLayoutTest {
    @Test
    fun fanCapsAtFourCardsLikeMobileFanPosters() {
        // An 8-item watchlist used to size the fan using all 8 items, shrinking
        // each card to ~283px; mobile caps at 4 first (card width ~427px).
        val poses = fanLayout(count = 8, gw = 936f, gh = 1200f, topPad = 40f)
        assertEquals(4, poses.size)
        val expectedW = minOf(936f / (3f * 0.28f + 1.35f), (1200f - 40f) * 0.66f)
        assertTrue(abs(poses[0].w - expectedW) < 0.01f, "card width was ${poses[0].w}")
        assertEquals(-16f, poses.first().rotation)
        assertEquals(16f, poses.last().rotation)
    }

    @Test
    fun fanEmptyListHasNoPoses() {
        assertEquals(0, fanLayout(count = 0, gw = 936f, gh = 1200f, topPad = 40f).size)
    }
}

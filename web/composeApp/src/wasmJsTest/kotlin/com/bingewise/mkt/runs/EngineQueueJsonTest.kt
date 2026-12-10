package com.bingewise.mkt.runs

import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.local.model.SocialPostRun
import kotlinx.serialization.json.jsonPrimitive
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class EngineQueueJsonTest {

    private fun run(status: String = "draft") = SocialPostRun(
        postId = 77,
        watchlistId = 5,
        postFormat = "COUNTDOWN",
        platform = "Instagram",
        coverVariant = "COLLAGE",
        badgeMode = "rank",
        frameCount = 6,
        needsCta = true,
        copyLines = """{"eyebrow":"WATCHLIST","headline":"5 picks, ranked","cta":"Open"}""",
        itemIds = listOf(1L, 2L, 3L),
        status = status,
        scheduledAt = "2026-12-24T18:00:00Z"
    )

    @Test
    fun mapsRunOntoSharedContract() {
        val json = run().toEngineQueueJson(
            frames = listOf(
                GeneratedAsset(postId = 77, watchlistId = 5, frameIndex = 1, cardRole = "body",
                    templateId = "HERO", platform = "Instagram", width = 1080, height = 1920, bytesKey = "k1"),
                GeneratedAsset(postId = 77, watchlistId = 5, frameIndex = 0, cardRole = "cover",
                    templateId = "COLLAGE", platform = "Instagram", width = 1080, height = 1350, bytesKey = "k0")
            ),
            mediaUrls = listOf("https://cdn/cover.png"),
            watchlistName = "Sci-fi essentials"
        )
        assertEquals("studio_77", json["run_id"]!!.jsonPrimitive.content)
        assertEquals("slideshow", json["media_type"]!!.jsonPrimitive.content)
        assertEquals("COUNTDOWN", json["post_format"]!!.jsonPrimitive.content)
        assertEquals("5 picks, ranked", json["caption"]!!.jsonPrimitive.content)
        assertEquals("2026-12-24T18:00:00Z", json["scheduled_at"]!!.jsonPrimitive.content)
    }

    @Test
    fun statusVocabularyCollapsesToSharedSet() {
        assertEquals("draft", run("rendered").toEngineQueueJson()["status"]!!.jsonPrimitive.content)
        assertEquals("failed", run("retry").toEngineQueueJson()["status"]!!.jsonPrimitive.content)
        assertEquals("queued", run("queued").toEngineQueueJson()["status"]!!.jsonPrimitive.content)
        assertTrue(run("published").toEngineQueueJson()["status"]!!.jsonPrimitive.content == "published")
    }
}

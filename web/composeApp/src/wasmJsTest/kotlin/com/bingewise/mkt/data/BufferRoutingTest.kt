package com.bingewise.mkt.data

import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.model.PlatformPreset
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class BufferRoutingTest {
    private fun asset(platform: String, role: String = "cover", id: Long = 1, frameIndex: Int = 0) =
        GeneratedAsset(
            id = id,
            postId = 7,
            watchlistId = 3,
            frameIndex = frameIndex,
            cardRole = role,
            templateId = "COLLAGE",
            platform = platform,
            width = 1000,
            height = 1500,
            bytesKey = "asset:$id"
        )

    private fun profile(service: String, id: String = "p-$service") =
        BufferProfile(id = id, service = service, formattedUsername = "@$service")

    @Test
    fun picksCoverForRequestedPlatformNotFirstAsset() {
        val assets = listOf(asset("Instagram"), asset("Pinterest", id = 2))
        assertEquals(2, coverSnapshotFor(assets, PlatformPreset.PINTEREST)?.id)
        assertEquals(1, coverSnapshotFor(assets, PlatformPreset.INSTAGRAM)?.id)
    }

    @Test
    fun neverFallsBackToAnotherPlatformsCover() {
        val assets = listOf(asset("Instagram"), asset("TikTok", id = 2))
        assertNull(coverSnapshotFor(assets, PlatformPreset.PINTEREST))
    }

    @Test
    fun ignoresNonCoverRoles() {
        val assets = listOf(asset("Pinterest", role = "body", id = 2))
        assertNull(coverSnapshotFor(assets, PlatformPreset.PINTEREST))
    }

    @Test
    fun matchesBufferChannelByService() {
        val profiles = listOf(profile("twitter"), profile("pinterest"))
        assertEquals("p-pinterest", bufferProfileFor(profiles, PlatformPreset.PINTEREST)?.id)
        assertEquals("p-Pinterest", bufferProfileFor(listOf(profile("Pinterest")), PlatformPreset.PINTEREST)?.id)
        assertNull(bufferProfileFor(profiles, PlatformPreset.INSTAGRAM))
    }

    @Test
    fun framesAreFilteredByPlatformAndSortedCoverToCta() {
        val assets = listOf(
            asset("Instagram", role = "cta", id = 1, frameIndex = 3),
            asset("Instagram", role = "body", id = 2, frameIndex = 2),
            asset("Instagram", role = "cover", id = 3, frameIndex = 0),
            asset("Instagram", role = "body", id = 4, frameIndex = 1),
            asset("TikTok", role = "cover", id = 5, frameIndex = 0),
        )
        assertEquals(
            listOf(3L, 4L, 2L, 1L),
            frameAssetsFor(assets, PlatformPreset.INSTAGRAM).map { it.id }
        )
        assertEquals(listOf(5L), frameAssetsFor(assets, PlatformPreset.TIKTOK).map { it.id })
    }

    @Test
    fun framesIgnoreUnknownRoles() {
        val assets = listOf(
            asset("Instagram", role = "cover", id = 1, frameIndex = 0),
            asset("Instagram", role = "screenshot", id = 2, frameIndex = 5),
        )
        assertEquals(listOf(1L), frameAssetsFor(assets, PlatformPreset.INSTAGRAM).map { it.id })
    }

    @Test
    fun pinterestSendsCoverOnlyWhileOtherPlatformsSendAllFrames() {
        val assets = listOf(
            asset("Pinterest", role = "cover", id = 1, frameIndex = 0),
            asset("Pinterest", role = "body", id = 2, frameIndex = 1),
            asset("Pinterest", role = "cta", id = 3, frameIndex = 2),
            asset("Instagram", role = "cover", id = 4, frameIndex = 0),
            asset("Instagram", role = "body", id = 5, frameIndex = 1),
        )
        assertEquals(listOf(1L), assetsToSend(assets, PlatformPreset.PINTEREST).map { it.id })
        assertEquals(listOf(4L, 5L), assetsToSend(assets, PlatformPreset.INSTAGRAM).map { it.id })
        assertEquals(emptyList(), assetsToSend(assets, PlatformPreset.TIKTOK))
    }

    @Test
    fun platformLabelsRoundTripAndCarryBufferServices() {
        PlatformPreset.entries.forEach { preset ->
            assertEquals(preset, PlatformPreset.fromLabel(preset.label))
        }
        assertEquals("pinterest", PlatformPreset.PINTEREST.bufferService)
        assertEquals("instagram", PlatformPreset.INSTAGRAM.bufferService)
        assertEquals("tiktok", PlatformPreset.TIKTOK.bufferService)
    }
}

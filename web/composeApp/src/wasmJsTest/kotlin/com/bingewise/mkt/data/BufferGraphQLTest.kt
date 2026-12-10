package com.bingewise.mkt.data

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class BufferGraphQLTest {
    private fun primitive(obj: JsonObject, key: String): String? =
        obj[key]?.let { it as? JsonPrimitive }?.content

    @Test
    fun parsesOrganizations() {
        val orgs = parseOrganizations(
            """{"data":{"account":{"id":"a","email":"e","organizations":[{"id":"org-1","name":"My org"}]}}}"""
        )
        assertEquals(listOf("org-1"), orgs)
    }

    @Test
    fun organizationErrorsThrow() {
        assertFailsWith<IllegalStateException> {
            parseOrganizations("""{"errors":[{"message":"Access token is not valid"}]}""")
        }
    }

    @Test
    fun parsesChannelsToProfiles() {
        val profiles = parseChannels(
            """{"data":{"channels":[
              {"id":"c1","service":"tiktok","name":"bingewise.official"},
              {"id":"c2","service":"pinterest","name":"board"}
            ]}}"""
        )
        assertEquals(2, profiles.size)
        assertEquals(BufferProfile("c1", "tiktok", "bingewise.official"), profiles[0])
        assertEquals(BufferProfile("c2", "pinterest", "board"), profiles[1])
    }

    @Test
    fun parsesCreatePostSuccess() {
        val r = parseCreatePost("""{"data":{"createPost":{"post":{"id":"p1","status":"scheduled"}}}}""")
        assertTrue(r.success)
        assertEquals("p1", r.id)
    }

    @Test
    fun parsesMutationError() {
        val r = parseCreatePost("""{"data":{"createPost":{"message":"TikTok does not support this."}}}""")
        assertFalse(r.success)
        assertEquals("TikTok does not support this.", r.message)
    }

    @Test
    fun parsesTopLevelErrors() {
        val r = parseCreatePost("""{"errors":[{"message":"boom"}]}""")
        assertFalse(r.success)
        assertEquals("boom", r.message)
    }

    @Test
    fun parsesPinterestBoards() {
        val boards = parsePinterestBoards(
            """{"data":{"channel":{"metadata":{"boards":[{"serviceId":"svc-1"},{"serviceId":"svc-2"}]}}}}"""
        )
        assertEquals(listOf("svc-1", "svc-2"), boards)
    }

    @Test
    fun createPostInputQueuesWithOrderedAssets() {
        val obj = createPostInput(
            channelId = "ch1",
            text = "hello",
            mediaUrls = listOf("https://a/1.png", "https://a/2.png"),
            scheduledAtIso = null
        )
        assertEquals("addToQueue", primitive(obj, "mode"))
        assertEquals("automatic", primitive(obj, "schedulingType"))
        assertNull(obj["dueAt"])
        assertNull(obj["metadata"])
        val assets = obj["assets"]!!.jsonArray
        assertEquals(2, assets.size)
        assertEquals(
            "https://a/1.png",
            primitive(assets[0].jsonObject["image"]!!.jsonObject, "url")
        )
        assertEquals(
            "https://a/2.png",
            primitive(assets[1].jsonObject["image"]!!.jsonObject, "url")
        )
    }

    @Test
    fun createPostInputSchedulesWithMetadata() {
        val obj = createPostInput(
            channelId = "ch1",
            text = "t",
            mediaUrls = emptyList(),
            scheduledAtIso = "2026-10-01T00:00:00.000Z",
            meta = BufferPostMeta(
                pinterestBoardId = "b1",
                pinterestTitle = "Pin title",
                pinterestUrl = "https://x"
            )
        )
        assertEquals("customScheduled", primitive(obj, "mode"))
        assertEquals("2026-10-01T00:00:00.000Z", primitive(obj, "dueAt"))
        val meta = obj["metadata"]!!.jsonObject
        val pinterest = meta["pinterest"]!!.jsonObject
        assertEquals("b1", primitive(pinterest, "boardServiceId"))
        assertEquals("Pin title", primitive(pinterest, "title"))
        assertEquals("https://x", primitive(pinterest, "url"))
        assertNull(meta["tiktok"])
    }

    @Test
    fun createPostInputAddsTiktokTitleWhenPresent() {
        val obj = createPostInput(
            channelId = "ch1",
            text = "t",
            mediaUrls = emptyList(),
            scheduledAtIso = null,
            meta = BufferPostMeta(tiktokTitle = "TikTok title")
        )
        val meta = obj["metadata"]!!.jsonObject
        assertEquals("TikTok title", primitive(meta["tiktok"]!!.jsonObject, "title"))
        assertNull(meta["pinterest"])
    }

    @Test
    fun cloudinarySignatureMatchesSha1() {
        assertEquals(
            "a19159be938ace23b141e1f058a58eca0f0d99e3",
            cloudinarySignature(1700000000L, "testSecret")
        )
    }
}

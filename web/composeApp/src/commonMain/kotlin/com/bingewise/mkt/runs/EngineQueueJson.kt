package com.bingewise.mkt.runs

import com.bingewise.mkt.local.model.GeneratedAsset
import com.bingewise.mkt.local.model.SocialPostRun
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray

/**
 * Serializes a studio run (SocialPostRun + its generated-asset frames) into
 * the shared engine run contract consumed by the autopublish-side queue
 * (marketing/bridge.py `import_studio_run` / `RunQueue`).
 *
 * This is a pure mapping over existing models — no new run logic. Status
 * mapping: studio rendered/retry collapse onto the shared vocabulary
 * (rendered -> draft: snapshots exist but nothing is approved to publish;
 * retry -> failed: terminal until a human re-queues it).
 */
fun SocialPostRun.toEngineQueueJson(
    frames: List<GeneratedAsset> = emptyList(),
    mediaUrls: List<String> = emptyList(),
    deepLink: String? = null,
    watchlistName: String = ""
): JsonObject {
    val copy = runCatching {
        copyLines?.takeIf { it.isNotBlank() }?.let {
            Json { ignoreUnknownKeys = true }.decodeFromString<JsonObject>(it)
        }
    }.getOrNull()
    val sharedStatus = when (status.lowercase()) {
        "queued" -> "queued"
        "published" -> "published"
        "failed", "retry" -> "failed"
        else -> "draft" // draft | rendered | staged | anything else
    }
    return buildJsonObject {
        put("run_id", "studio_$postId")
        put("media_type", "slideshow")
        put("status", sharedStatus)
        put("platform", platform)
        scheduledAt?.let { put("scheduled_at", it) }
        put("watchlist_name", watchlistName)
        put("post_format", postFormat)
        put("cover_variant", coverVariant)
        put("badge_mode", badgeMode)
        put("frame_count", frameCount)
        put("needs_cta", needsCta)
        put("attempts", attemptCount)
        lastError?.let { put("error", it) }
        schedulingProvider?.let { put("provider", it) }
        deepLink?.let { put("deep_link", it) }
        copy?.let { put("copy_lines", it) }
        put("caption", copy?.get("headline")?.let { it.toString().trim('"') } ?: "")
        putJsonArray("item_ids") { itemIds.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } }
        putJsonArray("media_urls") { mediaUrls.forEach { add(kotlinx.serialization.json.JsonPrimitive(it)) } }
        putJsonArray("frames") {
            frames
                .filter { it.cardRole in setOf("cover", "body", "cta") }
                .sortedBy { it.frameIndex }
                .forEach { frame ->
                    add(buildJsonObject {
                        put("index", frame.frameIndex)
                        put("role", frame.cardRole)
                        put("variant", frame.templateId)
                        put("width", frame.width)
                        put("height", frame.height)
                        put("mime_type", frame.mimeType)
                        put("bytes_key", frame.bytesKey)
                    })
                }
        }
        put("source", "marketing-studio")
    }
}

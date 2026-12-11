package com.bingewise.mkt.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.ui.log.StudioLog
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.http.ContentType
import io.ktor.http.contentType
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

private data class QueueRunUi(
    val runId: String,
    val mediaType: String,
    val status: String,
    val platform: String,
    val scheduledAt: String?,
    val caption: String,
    val detail: String,
)

/**
 * Queue & Publishing destination: the shared engine queue (slideshow + video
 * runs) served by engine/server.py. Approve drafts, schedule them, publish
 * now (direct R2/IG or via Buffer), enqueue a niche campaign week, or create
 * a manual video run from a server-local mp4 path.
 */
@Composable
fun QueueSection() {
    val scope = rememberCoroutineScope()
    // Publishing (especially video upload) can take minutes — well over the 30s default.
    val client = remember { platformHttpClient(600_000) }

    var baseUrl by remember { mutableStateOf("http://127.0.0.1:8790") }
    var token by remember { mutableStateOf("") }
    var mediaFilter by remember { mutableStateOf<String?>(null) } // null = all
    var providerDirect by remember { mutableStateOf(true) }
    var scheduleAt by remember { mutableStateOf("") }

    var runs by remember { mutableStateOf<List<QueueRunUi>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var statusText by remember { mutableStateOf<String?>(null) }

    var campaignSlug by remember { mutableStateOf("") }
    var campaignWeekStart by remember { mutableStateOf("") }

    var videoSlug by remember { mutableStateOf("") }
    var videoPath by remember { mutableStateOf("") }
    var videoCaption by remember { mutableStateOf("") }
    var videoScheduledAt by remember { mutableStateOf("") }

    fun origin() = baseUrl.trim().trimEnd('/')

    fun parseRuns(text: String): List<QueueRunUi> =
        Json.parseToJsonElement(text).jsonArray.map { el ->
            val obj = el.jsonObject
            fun field(name: String) = obj[name]?.jsonPrimitive?.contentOrNull
            val mediaType = field("media_type") ?: "slideshow"
            val detail = if (mediaType == "video") {
                listOfNotNull(
                    field("source_slug"),
                    obj["frames"]?.jsonArray?.let { "${it.size} frames" },
                ).joinToString(" · ")
            } else {
                val frames = obj["frames"]?.jsonArray?.size
                listOfNotNull(frames?.let { "$it frames" }, field("post_format")).joinToString(" · ")
            }
            QueueRunUi(
                runId = field("run_id") ?: "?",
                mediaType = mediaType,
                status = field("status") ?: "?",
                platform = field("platform") ?: "?",
                scheduledAt = field("scheduled_at"),
                caption = field("caption") ?: "",
                detail = detail,
            )
        }

    fun refresh() {
        loading = true
        error = null
        scope.launch {
            runCatching {
                val qs = mediaFilter?.let { "?media_type=$it" } ?: ""
                client.get(origin() + "/queue" + qs) {
                    if (token.isNotBlank()) header("X-Engine-Token", token.trim())
                }.body<String>()
            }.onSuccess { text ->
                runCatching { runs = parseRuns(text) }
                    .onFailure { error = "could not parse queue response: ${it.message}" }
                loading = false
            }.onFailure {
                StudioLog.error("queue", "refresh failed: ${it.message}")
                error = (it.message ?: "request failed") + " — is the engine server running at $baseUrl?"
                loading = false
            }
        }
    }

    LaunchedEffect(Unit) { refresh() }

    fun act(label: String, path: String, bodyJson: String? = null) {
        loading = true
        error = null
        scope.launch {
            runCatching {
                val text = client.post(origin() + path) {
                    contentType(ContentType.Application.Json)
                    if (token.isNotBlank()) header("X-Engine-Token", token.trim())
                    if (bodyJson != null) setBody(bodyJson)
                }.body<String>()
                Json.parseToJsonElement(text).jsonObject
            }.onSuccess { obj ->
                val err = obj["error"]?.jsonPrimitive?.contentOrNull
                if (err != null) {
                    error = err
                    StudioLog.error("queue", "$label failed: $err")
                } else {
                    statusText = when (label) {
                        "publish" -> "Published: ${obj["video_url"]?.jsonPrimitive?.contentOrNull ?: obj["run_id"]?.jsonPrimitive?.contentOrNull ?: "ok"}"
                        "campaign" -> "Enqueued ${obj["count"]?.jsonPrimitive?.contentOrNull ?: "?"} campaign run(s) for ${campaignSlug.trim()}"
                        "create video" -> "Created video run ${obj["run_id"]?.jsonPrimitive?.contentOrNull ?: "?"}"
                        else -> "$label ok"
                    }
                    StudioLog.info("queue", "$label ok")
                    refresh()
                }
                loading = false
            }.onFailure {
                StudioLog.error("queue", "$label failed: ${it.message}")
                error = it.message ?: "$label failed"
                loading = false
            }
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        StudioSectionCard(
            title = "Engine queue",
            subtitle = "Slideshow and video runs waiting in the shared queue. Approve a draft, optionally schedule it, then publish direct (R2 → IG/TikTok) or via Buffer.",
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    baseUrl, { baseUrl = it },
                    label = { Text("Engine server URL") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    token, { token = it },
                    label = { Text("Engine token (optional)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(null to "All", "slideshow" to "Slideshow", "video" to "Video").forEach { (value, label) ->
                    if (mediaFilter == value) {
                        Button(onClick = { mediaFilter = value; refresh() }) { Text(label) }
                    } else {
                        OutlinedButton(onClick = { mediaFilter = value; refresh() }) { Text(label) }
                    }
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Publish via:", style = MaterialTheme.typography.bodySmall)
                if (providerDirect) {
                    Button(onClick = { providerDirect = true }) { Text("Direct") }
                    OutlinedButton(onClick = { providerDirect = false }) { Text("Buffer") }
                } else {
                    OutlinedButton(onClick = { providerDirect = true }) { Text("Direct") }
                    Button(onClick = { providerDirect = false }) { Text("Buffer") }
                }
            }
            OutlinedTextField(
                scheduleAt, { scheduleAt = it },
                label = { Text("Schedule ISO-8601 for Schedule buttons (blank = ASAP)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { refresh() }, enabled = !loading) { Text("Refresh queue") }
                if (loading) CircularProgressIndicator(Modifier.width(18.dp))
            }
            error?.let { StudioErrorText(it) }
            statusText?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
        }

        if (runs.isEmpty() && !loading) {
            StudioSectionCard(title = "Runs") {
                Text(
                    "No runs in the queue" + (mediaFilter?.let { " for media_type=$it" } ?: "") +
                        ". Source a slideshow (Reddit/Lemmy/Bluesky tabs), enqueue a campaign week below, or let the video watcher register runs.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        } else {
            LazyColumn(Modifier.fillMaxWidth().height(420.dp)) {
                items(runs) { run ->
                    StudioSectionCard(
                        title = "${run.mediaType} · ${run.status}",
                        subtitle = "${run.runId} · ${run.platform}" + if (run.detail.isNotBlank()) " · ${run.detail}" else "",
                    ) {
                        if (run.caption.isNotBlank()) {
                            Text(
                                run.caption.replace('\n', ' ').take(160),
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        Text(
                            "Scheduled: ${run.scheduledAt ?: "now (ASAP)"}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            OutlinedButton(
                                onClick = { act("approve", "/queue/${run.runId}/approve", "{}") },
                                enabled = !loading && run.status == "draft",
                            ) { Text("Approve") }
                            OutlinedButton(
                                onClick = {
                                    val body = buildJsonObject {
                                        put("scheduled_at", scheduleAt.trim())
                                    }.toString()
                                    act("schedule", "/queue/${run.runId}/schedule", body)
                                },
                                enabled = !loading && scheduleAt.isNotBlank() &&
                                    (run.status == "draft" || run.status == "queued"),
                            ) { Text("Schedule") }
                            Button(
                                onClick = {
                                    val provider = if (providerDirect) "direct" else "buffer"
                                    act("publish", "/queue/${run.runId}/publish?provider=$provider", "{}")
                                },
                                enabled = !loading && (run.status == "draft" || run.status == "queued"),
                            ) { Text("Publish now") }
                        }
                    }
                }
            }
        }

        StudioSectionCard(
            title = "Campaign week",
            subtitle = "Enqueues one week of dated slideshow + video drafts (capture days included) for a niche slug.",
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    campaignSlug, { campaignSlug = it },
                    label = { Text("Niche slug (e.g. neon_cyberpunk)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    campaignWeekStart, { campaignWeekStart = it },
                    label = { Text("Week start YYYY-MM-DD (optional)") },
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
            }
            Button(
                onClick = {
                    val body = buildJsonObject {
                        put("slug", campaignSlug.trim())
                        if (campaignWeekStart.isNotBlank()) put("week_start", campaignWeekStart.trim())
                    }.toString()
                    act("campaign", "/source/campaign", body)
                },
                enabled = !loading && campaignSlug.isNotBlank(),
            ) { Text("Enqueue campaign week") }
        }

        StudioSectionCard(
            title = "New video run",
            subtitle = "Register an existing mp4 on the engine host as a video run, then approve/publish it above. The publisher uploads it to R2 first (direct) or hands the R2 URL to Buffer.",
        ) {
            OutlinedTextField(
                videoSlug, { videoSlug = it },
                label = { Text("Source slug / niche") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                videoPath, { videoPath = it },
                label = { Text("Video path on engine host (e.g. /Users/.../processed_videos/clip.mp4)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                videoCaption, { videoCaption = it },
                label = { Text("Caption") },
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                videoScheduledAt, { videoScheduledAt = it },
                label = { Text("Scheduled ISO-8601 (optional)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Button(
                onClick = {
                    val body = buildJsonObject {
                        put("media_type", "video")
                        put("source_slug", videoSlug.trim())
                        put("caption", videoCaption.trim())
                        put("video_path", videoPath.trim())
                        if (videoScheduledAt.isNotBlank()) put("scheduled_at", videoScheduledAt.trim())
                    }.toString()
                    act("create video", "/queue", body)
                },
                enabled = !loading && videoSlug.isNotBlank() && videoPath.isNotBlank() && videoCaption.isNotBlank(),
            ) { Text("Create video run") }
        }
    }
}

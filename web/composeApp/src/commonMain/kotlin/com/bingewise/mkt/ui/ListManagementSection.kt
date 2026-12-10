package com.bingewise.mkt.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Surface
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.data.downloadFileToBrowser
import com.bingewise.mkt.local.db.MediaRepo
import com.bingewise.mkt.local.db.SocialPostRepo
import com.bingewise.mkt.local.db.SourceRepo
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalWatchlist
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SocialPostRun
import com.bingewise.mkt.model.PlatformPreset
import com.bingewise.mkt.publish.WatchlistCreationService
import com.bingewise.mkt.runs.RunService
import io.ktor.client.HttpClient
import kotlinx.coroutines.launch

private val sourceColors = mapOf(
    "bluesky" to Color(0xFF0EA5E9),
    "lemmy" to Color(0xFF0F766E),
    "tmdb" to Color(0xFF7C3AED),
    "manual" to Color(0xFF6B7280)
)

@Composable
fun ListManagementSection(
    db: StudioDb,
    client: HttpClient
) {
    var watchlists by remember { mutableStateOf<List<LocalWatchlist>>(emptyList()) }
    var itemCounts by remember { mutableStateOf<Map<Long, Int>>(emptyMap()) }
    var selectedWlId by remember { mutableStateOf<Long?>(null) }
    var runs by remember { mutableStateOf<List<SocialPostRun>>(emptyList()) }
    var watchlistItems by remember { mutableStateOf<List<LocalWatchlistItem>>(emptyList()) }
    var previewingRun by remember { mutableStateOf<Long?>(null) }
    var platformByRun by remember { mutableStateOf<Map<Long, PlatformPreset>>(emptyMap()) }
    var boardStatus by remember { mutableStateOf<String?>(null) }
    var showDraftCreator by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(Unit) {
        val wlRepo = WatchlistRepo(db)
        watchlists = wlRepo.list()
        val counts = mutableMapOf<Long, Int>()
        for (wl in watchlists) {
            counts[wl.watchlistId] = wlRepo.itemsFor(wl.watchlistId).size
        }
        itemCounts = counts
    }

    LaunchedEffect(selectedWlId) {
        if (selectedWlId == null) {
            runs = emptyList()
            watchlistItems = emptyList()
            showDraftCreator = false
            return@LaunchedEffect
        }
        showDraftCreator = false
        previewingRun = null
        watchlistItems = WatchlistRepo(db).itemsFor(selectedWlId!!)
        runs = SocialPostRepo(db).byWatchlist(selectedWlId!!)
    }

    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("All Lists", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "${watchlists.size} lists from all sources",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (watchlists.isNotEmpty()) {
                var confirmWipe by remember { mutableStateOf(false) }
                OutlinedButton(
                    onClick = { confirmWipe = !confirmWipe },
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                ) {
                    Text("Wipe all lists")
                }
                if (confirmWipe) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Delete all ${watchlists.size} lists?", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                        OutlinedButton(
                            onClick = {
                                scope.launch {
                                    WatchlistRepo(db).deleteAll()
                                    confirmWipe = false
                                    selectedWlId = null
                                }
                            },
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                        ) { Text("Yes, wipe all") }
                        OutlinedButton(onClick = { confirmWipe = false }) { Text("Cancel") }
                    }
                }

                OutlinedButton(
                    onClick = {
                        scope.launch {
                            exportExtractionData(db)
                        }
                    }
                ) {
                    Text("Export extraction data")
                }
            }

            HorizontalDivider()

            if (watchlists.isEmpty()) {
                Text(
                    "No lists yet. Run a pipeline or create a list from TMDB to get started.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            } else {
                watchlists.forEach { wl ->
                    val sourceColor = sourceColors[wl.sourceKind] ?: Color(0xFF6B7280)
                    val count = itemCounts[wl.watchlistId] ?: 0
                    val isSelected = wl.watchlistId == selectedWlId

                    ListRow(
                        watchlist = wl,
                        itemCount = count,
                        sourceColor = sourceColor,
                        isSelected = isSelected,
                        onClick = {
                            selectedWlId = if (selectedWlId == wl.watchlistId) null else wl.watchlistId
                            previewingRun = null
                        }
                    )
                }
            }

            // Show runs + preview for selected watchlist
            if (selectedWlId != null && watchlistItems.isNotEmpty()) {
                HorizontalDivider()
                val wl = watchlists.find { it.watchlistId == selectedWlId }
                Text(
                    wl?.name ?: "Watchlist",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Medium
                )

                if (showDraftCreator) {
                    DraftCreationSection(
                        db = db,
                        watchlistId = selectedWlId!!,
                        onCreated = {
                            showDraftCreator = false
                            scope.launch {
                                runs = SocialPostRepo(db).byWatchlist(selectedWlId!!)
                                previewingRun = runs.lastOrNull()?.postId
                            }
                        },
                        onCancel = { showDraftCreator = false }
                    )
                } else {
                    if (runs.isNotEmpty()) {
                        runs.forEach { run ->
                            val platform = platformByRun[run.postId]
                                ?: PlatformPreset.fromLabel(run.platform)
                                ?: PlatformPreset.INSTAGRAM
                            RunRow(
                                db = db,
                                client = client,
                                run = run,
                                platform = platform,
                                previewExpanded = previewingRun == run.postId,
                                onPreview = { previewingRun = if (previewingRun == run.postId) null else run.postId },
                                onQueue = {
                                    scope.launch {
                                        boardStatus = queueViaBuffer(db, client, run, platform)
                                    }
                                },
                                onQueueAll = {
                                    scope.launch {
                                        val results = mutableListOf<String>()
                                        for (p in PlatformPreset.entries) {
                                            results += queueViaBuffer(db, client, run, p)
                                        }
                                        boardStatus = results.joinToString("\n")
                                    }
                                }
                            )
                            if (previewingRun == run.postId) {
                                PostPreview(
                                    db = db,
                                    run = run,
                                    items = watchlistItems,
                                    platform = platform,
                                    onPlatformChange = { platformByRun = platformByRun + (run.postId to it) },
                                    onCopySave = { copy ->
                                        scope.launch {
                                            RunService(db).updateCopyLines(run.postId, copy)
                                            selectedWlId?.let { runs = SocialPostRepo(db).byWatchlist(it) }
                                        }
                                    }
                                )
                            }
                        }
                        HorizontalDivider()
                    }

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            onClick = { showDraftCreator = true }
                        ) {
                            Text(if (runs.isEmpty()) "Create drafts" else "Create more drafts")
                        }
                        val config = remember { StudioConfig(db) }
                        OutlinedButton(
                            onClick = {
                                busy = true
                                boardStatus = null
                                scope.launch {
                                    runCatching {
                                        val token = config.getOrRefreshAppToken(client)
                                        // Use the most recent draft's item order and headline.
                                        val latestRun = runs.lastOrNull()
                                        val headline = latestRun?.copyLines?.let { raw ->
                                            runCatching {
                                                kotlinx.serialization.json.Json { ignoreUnknownKeys = true }
                                                    .decodeFromString<com.bingewise.mkt.runs.CopyLines>(raw)
                                            }.getOrNull()?.headline
                                        }
                                        val selectedItemIds = latestRun?.itemIds
                                        WatchlistCreationService(client).publishGenerated(
                                            db, token, selectedWlId!!,
                                            nameOverride = headline,
                                            selectedItemIds = selectedItemIds
                                        )
                                    }
                                        .onSuccess { res ->
                                            boardStatus = "Published — ${res.addedItems} items" +
                                                (if (res.deepLink.isNotBlank()) " · ${res.deepLink}" else "")
                                        }
                                        .onFailure { boardStatus = "Publish failed: ${it.message}" }
                                    busy = false
                                }
                            },
                            enabled = watchlistItems.isNotEmpty() && !busy
                        ) { Text(if (busy) "Publishing…" else "Publish watchlist") }
                    }
                }

                boardStatus?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
            }
        }
    }
}

@Composable
private fun ListRow(
    watchlist: LocalWatchlist,
    itemCount: Int,
    sourceColor: Color,
    isSelected: Boolean,
    onClick: () -> Unit
) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(8.dp),
        color = if (isSelected) MaterialTheme.colorScheme.primaryContainer else Color.Transparent,
        border = BorderStroke(
            1.dp,
            if (isSelected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant
        )
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                Modifier.size(8.dp)
                    .clip(RoundedCornerShape(4.dp))
                    .background(sourceColor)
            )
            Spacer(Modifier.width(8.dp))

            Column(Modifier.weight(1f)) {
                Text(
                    watchlist.name,
                    fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Medium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    "$itemCount items · ${watchlist.sourceKind}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            if (isSelected) {
                Text(
                    "▾",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary
                )
            }
        }
    }
}

private fun escapeJson(s: String?): String {
    if (s == null) return "null"
    return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + "\""
}

private suspend fun exportExtractionData(db: StudioDb) {
    val watchlistRepo = WatchlistRepo(db)
    val sourceRepo = SourceRepo(db)
    val mediaRepo = MediaRepo(db)

    val watchlists = watchlistRepo.list()
    val mediaList = mediaRepo.allMedia()
    val mediaMap = mediaList.associateBy { it.tmdbId to it.mediaType }

    val sb = StringBuilder()
    sb.append("[\n")

    watchlists.forEachIndexed { wlIndex, wl ->
        val items = watchlistRepo.itemsFor(wl.watchlistId)
        val sourcePost = wl.sourcePostId?.let { sourceRepo.getPost(it) }
        val sourceItems = wl.sourcePostId?.let { sourceRepo.itemsFor(it) } ?: emptyList()

        val resolvedCount = items.count { it.tmdbId != 0 }
        val unresolvedCount = items.size - resolvedCount

        sb.append("  {\n")
        sb.append("    \"id\": ${wl.watchlistId},\n")
        sb.append("    \"name\": ${escapeJson(wl.name)},\n")
        sb.append("    \"description\": ${escapeJson(wl.description)},\n")
        sb.append("    \"sourceKind\": ${escapeJson(wl.sourceKind)},\n")
        sb.append("    \"sourcePostId\": ${wl.sourcePostId ?: "null"},\n")
        sb.append("    \"sourceParams\": ${escapeJson(wl.sourceParams)},\n")
        sb.append("    \"orderingBy\": ${escapeJson(wl.orderingBy)},\n")
        sb.append("    \"totalItems\": $resolvedCount,\n")
        sb.append("    \"unresolvedItems\": $unresolvedCount,\n")
        sb.append("    \"sourcePostAuthor\": ${escapeJson(sourcePost?.author)},\n")
        sb.append("    \"sourcePostCommunity\": ${escapeJson(sourcePost?.community)},\n")
        sb.append("    \"sourcePostPermalink\": ${escapeJson(sourcePost?.permalink)},\n")
        sb.append("    \"sourcePostTitle\": ${escapeJson(sourcePost?.title)},\n")
        sb.append("    \"sourcePostBody\": ${escapeJson(sourcePost?.body)},\n")
        sb.append("    \"items\": [\n")

        items.forEachIndexed { itemIndex, item ->
            val media = if (item.tmdbId != 0) mediaMap[item.tmdbId to item.mediaType] else null
            val sourceItem = sourceItems.find { it.id == item.sourceItemId }

            sb.append("      {\n")
            sb.append("        \"rank\": ${item.rank},\n")
            sb.append("        \"title\": ${escapeJson(item.title)},\n")
            sb.append("        \"rawText\": ${escapeJson(sourceItem?.rawText)},\n")
            sb.append("        \"tmdbId\": ${item.tmdbId},\n")
            sb.append("        \"mediaType\": ${escapeJson(item.mediaType)},\n")
            sb.append("        \"resolved\": ${item.tmdbId != 0},\n")
            sb.append("        \"tmdbTitle\": ${escapeJson(media?.title)},\n")
            sb.append("        \"tmdbOverview\": ${escapeJson(media?.overview?.take(200))},\n")
            sb.append("        \"tmdbVoteAverage\": ${media?.voteAverage ?: "null"},\n")
            sb.append("        \"tmdbPopularity\": ${media?.popularity ?: "null"},\n")
            sb.append("        \"resolutionConfidence\": ${media?.resolutionConfidence ?: "null"},\n")
            sb.append("        \"reviewState\": ${escapeJson(media?.reviewState)}\n")
            sb.append("      }${if (itemIndex < items.lastIndex) "," else ""}\n")
        }

        sb.append("    ]\n")
        sb.append("  }${if (wlIndex < watchlists.lastIndex) "," else ""}\n")
    }

    sb.append("]\n")

    val bytes = sb.toString().encodeToByteArray()
    downloadFileToBrowser("watchlist_extraction_data.json", bytes, "application/json")
}

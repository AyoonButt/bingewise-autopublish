package com.bingewise.mkt.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.SourceRepo
import com.bingewise.mkt.local.db.SocialPostRepo
import com.bingewise.mkt.local.db.MediaRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SocialPostRun
import com.bingewise.mkt.local.model.SourcePost
import com.bingewise.mkt.model.WatchlistDetailDto
import com.bingewise.mkt.model.WatchlistMediaItemDto as ApiMediaItem
import com.bingewise.mkt.model.WatchlistDto as ApiWatchlistDto
import com.bingewise.mkt.pipeline.LemmyListParser
import com.bingewise.mkt.pipeline.PipelineReport
import com.bingewise.mkt.pipeline.PipelineService
import com.bingewise.mkt.source.LemmyApi
import com.bingewise.mkt.source.LemmyCommunitySearchResult
import com.bingewise.shared.domain.model.WatchlistMediaItemDto as CardMediaItem
import kotlin.math.roundToInt
import kotlinx.coroutines.launch

/** Curated list of Lemmy communities focused on movies and TV. */
private val lemmyCommunityCatalog = listOf(
    LemmyCommunitySearchResult("movies", "lemmy.world", "Movies", "Movie discussion and recommendations"),
    LemmyCommunitySearchResult("film", "lemmy.world", "Film", "Film discussion, reviews, and analysis"),
    LemmyCommunitySearchResult("cinema", "lemmy.world", "Cinema", "Cinema and film appreciation"),
    LemmyCommunitySearchResult("asklemmy", "lemmy.world", "Ask Lemmy", "General Q&A — great for recommendation requests"),
    LemmyCommunitySearchResult("moviesuggestions", "lemmy.world", "Movie Suggestions", "Individual movie suggestion posts with ratings"),
    LemmyCommunitySearchResult("sciencefiction", "lemmy.world", "Science Fiction", "Sci-fi books, movies, and shows"),
    LemmyCommunitySearchResult("horror", "lemmy.world", "Horror", "Horror movies, books, and culture"),
    LemmyCommunitySearchResult("anime", "lemmy.ml", "Anime", "Anime discussion"),
    LemmyCommunitySearchResult("television", "lemmy.world", "Television", "TV show discussion"),
    LemmyCommunitySearchResult("startrek", "lemmy.world", "Star Trek", "Star Trek franchise"),
    LemmyCommunitySearchResult("marvel", "lemmy.world", "Marvel", "Marvel movies and comics"),
)

private val palette = listOf(0xFF1F2937L, 0xFF7C3AEDL, 0xFF0EA5E9L, 0xFF0F766EL, 0xFFB91C1CL, 0xFFA16207L, 0xFF7E22CEL)

private fun postSwatch(p: SourcePost): Long = palette[(p.lemmyPostId.coerceAtLeast(0)) % palette.size]

private fun percent(x: Double): String = "${(x * 100).roundToInt()}%"

private fun LocalWatchlistItem.toCard() = CardMediaItem(
    id = sourceItemId ?: rank.toLong(),
    title = title,
    posterPath = posterPath,
    backdropPath = backdropPath,
    releaseYear = releaseYear
)

private fun toDetail(name: String, items: List<LocalWatchlistItem>): WatchlistDetailDto = WatchlistDetailDto(
    watchlist = ApiWatchlistDto(
        id = name.hashCode().toLong(),
        name = name,
        itemCount = items.size,
        coverColor = "#F59E0B"
    ),
    items = items.map { item ->
        ApiMediaItem(
            id = item.sourceItemId ?: item.rank.toLong(),
            watchlistId = item.watchlistId,
            tmdbId = item.tmdbId,
            mediaType = item.mediaType,
            title = item.title,
            posterPath = item.posterPath,
            backdropPath = item.backdropPath,
            overview = item.overview,
            releaseYear = item.releaseYear,
            position = item.rank
        )
    }
)

/**
 * Lemmy pipeline section: fetch posts from a Lemmy community, parse lists,
 * resolve against TMDB, and produce a local watchlist.
 */
@Composable
fun LemmySection(
    db: StudioDb,
    onUseInEditor: (WatchlistDetailDto) -> Unit = {}
) {
    val scope = rememberCoroutineScope()
    val client = remember { platformHttpClient() }
    val config = remember { StudioConfig(db) }
    val pipeline = remember { PipelineService(db) }

    var instance by remember { mutableStateOf("lemmy.world") }
    var selectedCommunity by remember { mutableStateOf(lemmyCommunityCatalog.first()) }
    var communityText by remember { mutableStateOf("") }
    var communityMenuExpanded by remember { mutableStateOf(false) }
    var customQuery by remember { mutableStateOf("") }
    var useCustom by remember { mutableStateOf(false) }

    var running by remember { mutableStateOf(false) }
    var runError by remember { mutableStateOf<String?>(null) }
    var report by remember { mutableStateOf<PipelineReport?>(null) }
    var passingPosts by remember { mutableStateOf<List<SourcePost>>(emptyList()) }
    var selectedSourcePostId by remember { mutableStateOf<Long?>(null) }
    var watchlistId by remember { mutableStateOf<Long?>(null) }
    var watchlistName by remember { mutableStateOf("") }
    var watchlistItems by remember { mutableStateOf<List<LocalWatchlistItem>>(emptyList()) }
    var postRuns by remember { mutableStateOf<List<SocialPostRun>>(emptyList()) }
    var reviewQueue by remember { mutableStateOf<List<LocalMedia>>(emptyList()) }

    LaunchedEffect(Unit) {
        val saved = config.selectedLemmyCommunity()
        val match = lemmyCommunityCatalog.firstOrNull { it.qualifiedName == saved }
        if (match != null) {
            selectedCommunity = match
            communityText = match.name
        } else if (saved.contains("@")) {
            useCustom = true
            val parts = saved.removePrefix("!").split("@")
            customQuery = parts.getOrElse(0) { "" }
            instance = parts.getOrElse(1) { "lemmy.world" }
            communityText = customQuery
        }
    }

    fun effectiveCommunity(): String = if (useCustom) customQuery else selectedCommunity.name
    fun effectiveInstance(): String = if (useCustom) instance else selectedCommunity.instance

    suspend fun refresh() {
        passingPosts = SourceRepo(db).postsPassingGate(LemmyListParser.GATE, sourceKind = "lemmy")
        if (passingPosts.isNotEmpty()) {
            selectedSourcePostId = selectedSourcePostId?.let { current ->
                passingPosts.firstOrNull { it.id == current }?.id
            } ?: passingPosts.maxByOrNull { it.score }?.id
        } else {
            selectedSourcePostId = null
        }
        val id = watchlistId
        if (id != null) {
            WatchlistRepo(db).get(id)?.let {
                watchlistName = it.name
                watchlistItems = WatchlistRepo(db).itemsFor(id)
            }
            postRuns = SocialPostRepo(db).byWatchlist(id)
        } else {
            watchlistName = ""
            watchlistItems = emptyList()
            postRuns = emptyList()
        }
        reviewQueue = MediaRepo(db).reviewQueue()
    }

    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Lemmy Pipeline", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "Fetches posts from a Lemmy community, keeps posts clearing the list_confidence gate (>= 0.7), " +
                    "parses ranked items, resolves titles against TMDB, and writes a local watchlist.",
                style = MaterialTheme.typography.bodySmall
            )

            // Community dropdown + instance field
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.weight(1f)) {
                    OutlinedButton(
                        onClick = { communityMenuExpanded = true },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(Modifier.fillMaxWidth()) {
                            Text("Community", style = MaterialTheme.typography.labelSmall)
                            Text(
                                communityText.ifBlank { "Select community" },
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                    DropdownMenu(
                        expanded = communityMenuExpanded,
                        onDismissRequest = { communityMenuExpanded = false }
                    ) {
                        lemmyCommunityCatalog.forEach { option ->
                            DropdownMenuItem(
                                text = {
                                    Column {
                                        Text("!${option.name}@${option.instance}")
                                        Text(
                                            "${option.title} — ${option.description}",
                                            style = MaterialTheme.typography.bodySmall
                                        )
                                    }
                                },
                                onClick = {
                                    selectedCommunity = option
                                    communityText = option.name
                                    instance = option.instance
                                    useCustom = false
                                    communityMenuExpanded = false
                                    scope.launch { config.setSelectedLemmyCommunity(option.qualifiedName) }
                                }
                            )
                        }
                        DropdownMenuItem(
                            text = {
                                Column {
                                    Text("Custom community…")
                                    Text("Type a community name below", style = MaterialTheme.typography.bodySmall)
                                }
                            },
                            onClick = {
                                useCustom = true
                                communityText = customQuery
                                communityMenuExpanded = false
                            }
                        )
                    }
                }
                OutlinedTextField(
                    instance, { instance = it },
                    label = { Text("Instance") }, singleLine = true,
                    modifier = Modifier.weight(1f)
                )
            }

            if (useCustom) {
                OutlinedTextField(
                    customQuery, {
                        customQuery = it
                        communityText = it
                    },
                    label = { Text("Community name (e.g. movies)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
            }

            // Run pipeline (anchored — harvests comments from recommendation request posts)
            Button(
                onClick = {
                    running = true
                    runError = null
                    report = null
                    scope.launch {
                        runCatching {
                            pipeline.runAnchoredCommunityPipeline(
                                effectiveInstance(),
                                effectiveCommunity(),
                                sourceKind = "lemmy"
                            )
                        }
                            .onSuccess { r ->
                                report = r
                                watchlistId = r.watchlistId
                                scope.launch { config.setSelectedLemmyCommunity("!${effectiveCommunity()}@${effectiveInstance()}") }
                                refresh()
                            }
                            .onFailure { runError = "Pipeline failed: ${it.message}" }
                        running = false
                    }
                },
                enabled = effectiveCommunity().isNotBlank() && effectiveInstance().isNotBlank() && !running
            ) {
                if (running) CircularProgressIndicator(Modifier.size(18.dp)) else Text("Run pipeline")
            }

            // Search for lists (advanced — parses post bodies directly)
            OutlinedButton(
                onClick = {
                    running = true
                    runError = null
                    report = null
                    scope.launch {
                        val community = effectiveCommunity()
                        val inst = effectiveInstance()
                        runCatching {
                            pipeline.runCommunityPipeline(
                                inst,
                                community,
                                preferredSourcePostId = selectedSourcePostId,
                                sourceKind = "lemmy",
                                fallbackQueries = listOf("movie recommendations", "tv recommendations", "what to watch")
                            )
                        }
                            .onSuccess { r ->
                                report = r
                                watchlistId = r.watchlistId
                                scope.launch { config.setSelectedLemmyCommunity("!$community@$inst") }
                                refresh()
                            }
                            .onFailure { runError = "List search failed: ${it.message}" }
                        running = false
                    }
                },
                enabled = effectiveCommunity().isNotBlank() && effectiveInstance().isNotBlank() && !running
            ) {
                Text("Search for lists (advanced)")
            }

            runError?.let { Text(it, color = MaterialTheme.colorScheme.error) }

            report?.let { r ->
                HorizontalDivider()
                Text("Run report", style = MaterialTheme.typography.titleSmall)
                Text(
                    "Fetched ${r.fetchedCount} · passed gate ${r.passedGateCount} · " +
                        "resolved ${r.resolvedCount} · pending ${r.pendingCount}",
                    fontWeight = FontWeight.Medium
                )
                r.watchlistName?.let { Text("Watchlist: $it (id ${r.watchlistId})") }
                r.warnings.forEach {
                    Text("⚠ $it", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
                if (r.watchlistId == null && r.warnings.isNotEmpty()) {
                    Card(
                        Modifier.fillMaxWidth(),
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)
                    ) {
                        Text(
                            "No results found. The pipeline ran but could not harvest any suggestions. " +
                                "Try a different community or query.",
                            modifier = Modifier.padding(12.dp),
                            color = MaterialTheme.colorScheme.onErrorContainer
                        )
                    }
                }
            }

            if (passingPosts.isNotEmpty()) {
                HorizontalDivider()
                Text("Posts clearing the gate", style = MaterialTheme.typography.titleSmall)
                Text(
                    "Select a post to use as source for the next pipeline run",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary
                )
                passingPosts.forEach { p ->
                    LemmyGatePostRow(
                        p,
                        selected = p.id == selectedSourcePostId,
                        onClick = { selectedSourcePostId = p.id }
                    )
                }
            }
        }
    }

    // Watchlist result card
    watchlistId?.let { wid ->
        Card(Modifier.fillMaxWidth().padding(12.dp)) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                var watchlistDesc by remember(wid) { mutableStateOf("") }
                var watchlistCoverColor by remember(wid) { mutableStateOf("#1F2937") }
                LaunchedEffect(wid) {
                    WatchlistRepo(db).get(wid)?.let {
                        watchlistDesc = it.description ?: ""
                        watchlistCoverColor = it.coverColor ?: "#1F2937"
                    }
                }

                OutlinedTextField(
                    value = watchlistName,
                    onValueChange = { watchlistName = it },
                    label = { Text("Watchlist title") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = watchlistDesc,
                    onValueChange = { watchlistDesc = it },
                    label = { Text("Description") },
                    modifier = Modifier.fillMaxWidth()
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedTextField(
                        value = watchlistCoverColor,
                        onValueChange = { watchlistCoverColor = it },
                        label = { Text("Cover color (hex)") },
                        singleLine = true,
                        modifier = Modifier.weight(1f)
                    )
                    Box(
                        Modifier.size(36.dp).background(
                            try { Color(watchlistCoverColor.removePrefix("#").toLong(16)) } catch (_: Throwable) { Color.Gray },
                            RoundedCornerShape(4.dp)
                        )
                    )
                }
                Button(
                    onClick = {
                        scope.launch {
                            runCatching { WatchlistRepo(db).updateWatchlist(wid, watchlistName, watchlistDesc, watchlistCoverColor) }
                                .onSuccess { refresh() }
                        }
                    },
                    enabled = watchlistName.isNotBlank()
                ) { Text("Save") }

                Text("${watchlistItems.size} items", style = MaterialTheme.typography.bodySmall)

                if (watchlistItems.isNotEmpty()) {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        watchlistItems.forEach { item ->
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(4.dp)
                            ) {
                                Text(
                                    "${item.rank}. ${item.title}",
                                    style = MaterialTheme.typography.bodySmall,
                                    modifier = Modifier.weight(1f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                if (item.tmdbId != 0 && item.posterPath != null) {
                                    OutlinedButton(
                                        onClick = { onUseInEditor(toDetail(watchlistName, listOf(item))) },
                                        modifier = Modifier.height(28.dp)
                                    ) { Text("Preview", style = MaterialTheme.typography.labelSmall) }
                                }
                                OutlinedButton(
                                    onClick = {
                                        scope.launch {
                                            runCatching { WatchlistRepo(db).deleteItem(item.id) }
                                                .onSuccess { refresh() }
                                        }
                                    },
                                    modifier = Modifier.height(24.dp)
                                ) { Text("\u00D7", style = MaterialTheme.typography.labelSmall) }
                            }
                        }
                    }
                }

                val editorReady = watchlistItems.filter { it.tmdbId != 0 && it.posterPath != null }
                Button(
                    onClick = { onUseInEditor(toDetail(watchlistName, editorReady)) },
                    enabled = editorReady.isNotEmpty()
                ) { Text("Use in editor (cards/render)") }
                if (watchlistItems.size != editorReady.size) {
                    Text(
                        "${watchlistItems.size - editorReady.size} item(s) without posters won't render.",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
            }
        }
    }
}

@Composable
private fun LemmyGatePostRow(
    p: SourcePost,
    selected: Boolean,
    onClick: () -> Unit
) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(8.dp),
        color = if (selected) MaterialTheme.colorScheme.primaryContainer else Color.Transparent,
        border = BorderStroke(
            1.dp,
            if (selected) MaterialTheme.colorScheme.primary else Color.Transparent.copy(alpha = 0.25f)
        )
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                Modifier.size(10.dp)
                    .background(Color(postSwatch(p)))
            )
            Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f)) {
                Text(p.title, fontWeight = FontWeight.Medium)
                Text(
                    "@${p.community} · score ${p.score} · confidence ${percent(p.listConfidence)}" +
                        (p.permalink.takeIf { it.isNotEmpty() }?.let { " · $it" } ?: ""),
                    style = MaterialTheme.typography.bodySmall
                )
            }
            if (selected) {
                Text("Selected", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}

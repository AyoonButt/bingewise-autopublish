package com.bingewise.mkt.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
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
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.bingewise.mkt.data.BufferApi
import com.bingewise.mkt.data.BufferPostMeta
import com.bingewise.mkt.data.CloudinaryApi
import com.bingewise.mkt.data.assetsToSend
import com.bingewise.mkt.data.bufferProfileFor
import com.bingewise.mkt.data.bytesToDataUrl
import com.bingewise.mkt.data.coverSnapshotFor
import com.bingewise.mkt.data.platformHttpClient
import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import com.bingewise.mkt.local.config.CommunityHealth
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.AssetRepo
import com.bingewise.mkt.local.db.MediaRepo
import com.bingewise.mkt.local.db.SocialPostRepo
import com.bingewise.mkt.local.db.SourceRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistDiagnostics
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SocialPostRun
import com.bingewise.mkt.local.model.SourcePost
import com.bingewise.mkt.model.PlatformPreset
import com.bingewise.mkt.model.StoryCardVariant
import com.bingewise.mkt.model.WatchlistDetailDto
import com.bingewise.mkt.model.WatchlistDto as ApiWatchlistDto
import com.bingewise.mkt.model.WatchlistMediaItemDto as ApiMediaItem
import com.bingewise.mkt.pipeline.LemmyListParser
import com.bingewise.mkt.pipeline.PipelineReport
import com.bingewise.mkt.pipeline.PipelineService
import com.bingewise.mkt.publish.CommunitySeedService

import com.bingewise.mkt.publish.WatchlistCreationService
import com.bingewise.mkt.runs.CopyLines
import com.bingewise.mkt.runs.PostFormat
import com.bingewise.mkt.runs.RunService
import com.bingewise.mkt.runs.defaultCoverVariant
import com.bingewise.mkt.runs.itemsForRun
import com.bingewise.mkt.graphics.CtaAssets
import com.bingewise.mkt.graphics.RenderStoryCardInput
import com.bingewise.mkt.graphics.loadCtaAssets
import com.bingewise.mkt.graphics.loadCtaAssetsAsync
import com.bingewise.mkt.graphics.renderStoryCard
import com.bingewise.app.ui.sheets.WatchlistPalette
import com.bingewise.app.ui.sheets.toHex
import com.bingewise.shared.domain.model.WatchlistDto as CardWatchlist
import com.bingewise.shared.domain.model.WatchlistMediaItemDto as CardMediaItem
import kotlin.math.roundToInt
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json

private data class SourceCommunityOption(
    val name: String,
    val query: String,
    val description: String,
    val fallbackQueries: List<String> = listOf("movie recommendations", "tv recommendations", "what to watch")
)

private val communityCatalog = listOf(
    // Tier 1: Proven high performers (wl>=1 from real API data)
    SourceCommunityOption("Best animated movies", "best animated movies", "Top animated films — highest hit rate",
        listOf("best animated movies", "animated movies ranked", "best animation films", "pixar ranked", "best anime movies")),
    SourceCommunityOption("TV shows ranked", "tv shows ranked", "Ranked TV lists — strong structured results",
        listOf("tv shows ranked", "best tv shows ranked", "tv series ranked", "top tv shows", "tv tier list")),
    SourceCommunityOption("Best movies ranked", "best movies ranked", "Ranked movie lists",
        listOf("best movies ranked", "movies ranked", "movie ranking", "films ranked", "movie tier list")),
    SourceCommunityOption("Best comedy movies", "best comedy movies", "Top comedy picks",
        listOf("best comedy movies", "comedy movies ranked", "funniest movies ranked", "best comedies", "comedy tier list")),
    SourceCommunityOption("Best movies 2024", "best movies 2024", "Year-specific ranked lists",
        listOf("best movies 2024", "best movies 2023", "2024 movies ranked", "best films 2024", "2024 movies worth watching")),
    SourceCommunityOption("Best TV shows", "best tv shows", "Top TV picks",
        listOf("best tv shows", "best series", "best tv series", "must watch tv shows", "tv shows to watch")),
    // Tier 2: "best + genre" pattern — consistent items, some watchlists
    SourceCommunityOption("Best sci-fi movies", "best sci fi movies", "Top science-fiction picks",
        listOf("best sci fi movies", "sci fi movies ranked", "best science fiction", "top sci fi films", "sci fi tier list")),
    SourceCommunityOption("Best action movies", "best action movies", "Top action picks",
        listOf("best action movies", "action movies ranked", "best blockbusters", "action tier list", "top action films")),
    SourceCommunityOption("Best anime", "best anime", "Top anime picks",
        listOf("best anime", "anime ranked", "best anime movies", "anime tier list", "essential anime")),
    SourceCommunityOption("Best drama movies", "best drama movies", "Top drama picks",
        listOf("best drama movies", "drama movies ranked", "best dramatic films", "drama tier list")),
    SourceCommunityOption("Best horror movies", "best horror movies", "Top horror picks",
        listOf("best horror movies", "horror movies ranked", "scariest movies", "horror tier list", "top horror films")),
    SourceCommunityOption("Best thriller movies", "best thriller movies", "Top thriller picks",
        listOf("best thriller movies", "thriller movies ranked", "best suspense movies", "thriller tier list")),
    SourceCommunityOption("Best documentaries", "best documentaries", "Top documentary picks",
        listOf("best documentaries", "documentaries ranked", "documentary tier list", "must watch documentaries")),
    SourceCommunityOption("Best fantasy movies", "best fantasy movies", "Top fantasy picks",
        listOf("best fantasy movies", "fantasy movies ranked", "fantasy tier list", "epic fantasy movies")),
    SourceCommunityOption("Best romance movies", "best romance movies", "Top romance picks",
        listOf("best romance movies", "romance movies ranked", "romance tier list", "best love stories")),
    SourceCommunityOption("Best war movies", "best war movies", "Top war picks",
        listOf("best war movies", "war movies ranked", "war tier list", "best military movies")),
    SourceCommunityOption("Best Netflix movies", "best netflix movies", "Top Netflix picks",
        listOf("best netflix movies", "netflix movies ranked", "best netflix shows", "netflix tier list")),
    // Tier 3: Essential/watchlist-format queries
    SourceCommunityOption("Must watch movies", "must watch movies", "Essential watchlists",
        listOf("must watch movies", "films to watch before you die", "essential movies", "movie bucket list", "movies everyone should watch")),
    SourceCommunityOption("What to watch", "what to watch", "General recommendations",
        listOf("what to watch", "movies to watch", "watchlist", "movie night", "weekend movies")),
    SourceCommunityOption("Top 10 movies", "top 10 movies", "Numbered best-of lists",
        listOf("top 10 movies", "top 10 films", "top 5 movies", "top ten movies", "my top 10")),
    // Tier 4: Bare genre — lower hit rate but wide coverage
    SourceCommunityOption("Horror movies", "horror movies", "Horror films",
        listOf("horror movies", "scary movies", "horror films", "supernatural horror")),
    SourceCommunityOption("Sci-fi movies", "sci fi movies", "Science-fiction films",
        listOf("sci fi movies", "science fiction movies", "space movies")),
    SourceCommunityOption("Comedy movies", "comedy movies", "Comedy films",
        listOf("comedy movies", "funny movies", "comedy films")),
    SourceCommunityOption("Action movies", "action movies", "Action and blockbusters",
        listOf("action movies", "action films", "blockbuster movies")),
    SourceCommunityOption("Anime", "anime movies", "Anime films",
        listOf("anime movies", "anime series", "japanese animation")),
    SourceCommunityOption("Favorite movies", "favorite movies", "Personal favorites",
        listOf("favorite movies", "my favorite movies", "movies i love")),
    // Tier 5: Niche/specific
    SourceCommunityOption("Hidden gems", "hidden gem movies", "Underseen picks",
        listOf("hidden gem movies", "underrated movies", "criminally underrated")),
    SourceCommunityOption("Star Wars", "star wars movies", "Star Wars universe",
        listOf("star wars movies", "star wars ranked")),
    SourceCommunityOption("Superheroes", "superhero movies", "Marvel, DC, comics",
        listOf("superhero movies", "marvel movies ranked", "dc movies ranked")),
    // Tier 6: TV-specific
    SourceCommunityOption("Crime TV", "crime tv shows", "Crime series",
        listOf("crime tv shows", "crime series ranked", "best crime tv")),
    SourceCommunityOption("Sitcoms", "sitcom recommendations", "Comedy TV",
        listOf("sitcom recommendations", "best sitcoms", "comedy series ranked")),
)

/**
 * Source -> parse -> resolve -> watchlist -> runs -> publish pipeline lab.
 * Reads/writes the local Domain B store; everything stays local until you
 * explicitly publish to the app or queue to Buffer.
 */
@Composable
fun PipelineSection(
    db: StudioDb,
    onUseInEditor: (WatchlistDetailDto) -> Unit = {}
) {
    val scope = rememberCoroutineScope()
    val client = remember { platformHttpClient() }
    val config = remember { StudioConfig(db) }
    val pipeline = remember { PipelineService(db) }
    val runs = remember { RunService(db) }

    var instance by remember { mutableStateOf("bsky.social") }
    var community by remember { mutableStateOf(communityCatalog.first().query) }
    var communityLabel by remember { mutableStateOf(communityCatalog.first().name) }
    var fallbackQueries by remember { mutableStateOf(communityCatalog.first().fallbackQueries) }
    var viaProxy by remember { mutableStateOf(false) }
    var running by remember { mutableStateOf(false) }
    var runError by remember { mutableStateOf<String?>(null) }
    var report by remember { mutableStateOf<PipelineReport?>(null) }
    var passingPosts by remember { mutableStateOf<List<SourcePost>>(emptyList()) }
    var selectedSourcePostId by remember { mutableStateOf<Long?>(null) }
    var watchlistId by remember {
        mutableStateOf<Long?>(
            try {
                kotlinx.browser.window.localStorage.getItem("mkt_last_watchlist_id")?.toLongOrNull()
            } catch (_: Throwable) { null }
        )
    }
    var watchlistName by remember { mutableStateOf("") }
    var watchlistItems by remember { mutableStateOf<List<LocalWatchlistItem>>(emptyList()) }
    var reviewQueue by remember { mutableStateOf<List<LocalMedia>>(emptyList()) }

    var postRuns by remember { mutableStateOf<List<SocialPostRun>>(emptyList()) }
    var showDraftCreator by remember { mutableStateOf(false) }
    var platformByRun by remember { mutableStateOf<Map<Long, PlatformPreset>>(emptyMap()) }
    var boardStatus by remember { mutableStateOf<String?>(null) }
    var seedHealth by remember { mutableStateOf<List<CommunityHealth>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var previewingRun by remember { mutableStateOf<Long?>(null) }
    var communityMenuExpanded by remember { mutableStateOf(false) }
    var allWatchlists by remember { mutableStateOf<List<Pair<Long, String>>>(emptyList()) }
    var diagnostics by remember { mutableStateOf<List<WatchlistDiagnostics>>(emptyList()) }
    var multiPostGroups by remember { mutableStateOf<List<String>>(emptyList()) }
    var watchlistMenuExpanded by remember { mutableStateOf(false) }

    /** Reset runs/preview state when switching watchlists. */
    fun resetRunState() {
        postRuns = emptyList()
        previewingRun = null
        showDraftCreator = false
    }

    /** Load watchlist data by id and reset run state. */
    suspend fun selectWatchlist(id: Long?) {
        watchlistId = id
        resetRunState()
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
        allWatchlists = WatchlistRepo(db).list().map { it.watchlistId to it.name }
    }

    LaunchedEffect(watchlistId) {
        try {
            if (watchlistId != null) kotlinx.browser.window.localStorage.setItem("mkt_last_watchlist_id", watchlistId.toString())
            else kotlinx.browser.window.localStorage.removeItem("mkt_last_watchlist_id")
        } catch (_: Throwable) {}
    }

    LaunchedEffect(Unit) {
        viaProxy = config.viaDevProxy()
        reviewQueue = MediaRepo(db).reviewQueue()
        seedHealth = config.getSeedHealth()
        allWatchlists = WatchlistRepo(db).list().map { it.watchlistId to it.name }
        diagnostics = WatchlistRepo(db).diagnostics()
        watchlistId?.let { selectWatchlist(it) }
    }

    suspend fun refresh() {
        passingPosts = SourceRepo(db).postsPassingGate(LemmyListParser.GATE, sourceKind = "bluesky")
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
        allWatchlists = WatchlistRepo(db).list().map { it.watchlistId to it.name }
        diagnostics = WatchlistRepo(db).diagnostics()
    }

    /** Target platform for a run: last picked tab, else the format's default platform. */
    fun platformFor(run: SocialPostRun): PlatformPreset =
        platformByRun[run.postId] ?: PlatformPreset.fromLabel(run.platform) ?: PlatformPreset.INSTAGRAM

    suspend fun reloadRuns() {
        val id = watchlistId
        if (id != null) postRuns = SocialPostRepo(db).byWatchlist(id)
    }

    // Pipeline card ---------------------------------------------------------
    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Pipeline Lab", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "Searches Bluesky movie and TV posts, keeps posts clearing the list_confidence gate (≥ 0.7), " +
                    "parses ranked items, resolves titles against TMDB, and writes a local watchlist.",
                style = MaterialTheme.typography.bodySmall
            )

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.weight(1f)) {
                    OutlinedButton(
                        onClick = { communityMenuExpanded = true },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(Modifier.fillMaxWidth()) {
                            Text("Bluesky search", style = MaterialTheme.typography.labelSmall)
                            Text(
                                communityLabel,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                    DropdownMenu(
                        expanded = communityMenuExpanded,
                        onDismissRequest = { communityMenuExpanded = false }
                    ) {
                        communityCatalog.forEach { option ->
                            DropdownMenuItem(
                                text = {
                                    Column {
                                        Text(option.name)
                                        Text(option.description, style = MaterialTheme.typography.bodySmall)
                                    }
                                },
                                onClick = {
                                    community = option.query
                                    communityLabel = option.name
                                    fallbackQueries = option.fallbackQueries
                                    communityMenuExpanded = false
                                }
                            )
                        }
                    }
                }
                OutlinedTextField(
                    instance, { instance = it },
                    label = { Text("Instance") }, singleLine = true,
                    modifier = Modifier.weight(1f)
                )
            }

            Button(
                onClick = {
                    running = true
                    runError = null
                    report = null
                    scope.launch {
                        runCatching {
                            pipeline.runCommunityPipeline(
                                instance.trim(),
                                community.trim(),
                                preferredSourcePostId = selectedSourcePostId,
                                sourceKind = "bluesky",
                                fallbackQueries = fallbackQueries
                            )
                        }
                            .onSuccess { r ->
                                report = r
                                scope.launch { selectWatchlist(r.watchlistId) }
                            }
                            .onFailure { runError = "Pipeline failed: ${it.message}" }
                        running = false
                    }
                },
                enabled = community.isNotBlank() && instance.isNotBlank() && !running
            ) {
                if (running) CircularProgressIndicator(Modifier.size(18.dp))
                else Text("Search for lists")
            }

            OutlinedButton(
                onClick = {
                    running = true
                    runError = null
                    report = null
                    scope.launch {
                        runCatching {
                            pipeline.runAnchoredCommunityPipeline(
                                instance.trim(),
                                community.trim(),
                                sourceKind = "bluesky"
                            )
                        }
                            .onSuccess { r ->
                                report = r
                                scope.launch { selectWatchlist(r.watchlistId) }
                            }
                            .onFailure { runError = "List search failed: ${it.message}" }
                        running = false
                    }
                },
                enabled = community.isNotBlank() && instance.isNotBlank() && !running
            ) {
                Text("Find recommendation threads")
            }

            runError?.let { Text(it, color = MaterialTheme.colorScheme.error) }

            report?.let { r ->
                HorizontalDivider()
                Text("Run report", style = MaterialTheme.typography.titleSmall)
                Text("Fetched ${r.fetchedCount} · passed gate ${r.passedGateCount} · " +
                    "resolved ${r.resolvedCount} · pending ${r.pendingCount}", fontWeight = FontWeight.Medium)
                if (r.pagesFetched > 0 || r.queriesTried > 0) {
                    Text(
                        "Pages fetched: ${r.pagesFetched} · Queries tried: ${r.queriesTried} · Posts evaluated: ${r.postsEvaluated}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                if (r.watchlistNames.size > 1) {
                    Text("Created ${r.watchlistNames.size} watchlists:", fontWeight = FontWeight.Medium)
                    r.watchlistNames.forEachIndexed { idx, name ->
                        val wlId = r.watchlistIds.getOrNull(idx)
                        Text(
                            "• $name (id $wlId)",
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.padding(start = 8.dp)
                        )
                    }
                } else {
                    r.watchlistName?.let { Text("Watchlist: $it (id ${r.watchlistId})") }
                }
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
                    GatePostRow(
                        p,
                        selected = p.id == selectedSourcePostId,
                        onClick = { selectedSourcePostId = p.id }
                    )
                }
            }
        }
    }

    // Additional sources card -------------------------------------------------
    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Community seed", style = MaterialTheme.typography.titleMedium)

            Row(verticalAlignment = Alignment.CenterVertically) {
                Button(
                    onClick = {
                        busy = true
                        boardStatus = null
                        scope.launch {
                            runCatching { CommunitySeedService(client, db).refresh(viaProxy) }
                                .onSuccess { h ->
                                    seedHealth = h
                                    boardStatus = "${h.count { it.reachable }}/${h.size} seed communities reachable."
                                }
                                .onFailure { boardStatus = "seed refresh failed: ${it.message}" }
                            busy = false
                        }
                    },
                    enabled = !busy
                ) { Text("Refresh community seed (health check)") }
                if (busy) Spacer(Modifier.width(8.dp))
                if (busy) CircularProgressIndicator(Modifier.size(18.dp))
            }

            seedHealth.forEach { h ->
                Text(
                    "${h.community} — ${if (h.reachable) "reachable · ${h.posts} posts · top ${h.topScore} " +
                        (h.topPost?.take(40)?.let { "· $it" } ?: "") else "unreachable: ${h.error ?: "?"}"}",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (h.reachable) Color.Unspecified else MaterialTheme.colorScheme.error
                )
            }
        }
    }

    // Local watchlist + runs + publish card ---------------------------------
    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Watchlist", style = MaterialTheme.typography.titleMedium)

            // Watchlist selector dropdown
            if (allWatchlists.isNotEmpty()) {
                Box {
                    OutlinedButton(
                        onClick = { watchlistMenuExpanded = true },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(Modifier.fillMaxWidth()) {
                            Text("Active watchlist", style = MaterialTheme.typography.labelSmall)
                            Text(
                                watchlistName.ifBlank { "Select a watchlist…" },
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                    DropdownMenu(
                        expanded = watchlistMenuExpanded,
                        onDismissRequest = { watchlistMenuExpanded = false }
                    ) {
                        allWatchlists.forEach { (id, name) ->
                            DropdownMenuItem(
                                text = { Text(name, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                                onClick = {
                                    scope.launch { selectWatchlist(id) }
                                    watchlistMenuExpanded = false
                                }
                            )
                        }
                    }
                }
            }

            if (watchlistId != null) {
                val wid = watchlistId!!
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
                                .onSuccess {
                                    boardStatus = "Watchlist saved."
                                    refresh()
                                }
                                .onFailure { boardStatus = "Save failed: ${it.message}" }
                        }
                    },
                    enabled = watchlistName.isNotBlank() && !busy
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
                                    "${item.rank}. ${item.title}" +
                                        if (item.tmdbId == 0) " (unresolved)" else "",
                                    style = MaterialTheme.typography.bodySmall,
                                    modifier = Modifier.weight(1f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                OutlinedButton(
                                    onClick = {
                                        scope.launch {
                                            runCatching { WatchlistRepo(db).deleteItem(item.id) }
                                                .onSuccess {
                                                    boardStatus = "Removed \"${item.title}\"."
                                                    selectWatchlist(wid)
                                                }
                                                .onFailure { boardStatus = "Remove failed: ${it.message}" }
                                        }
                                    },
                                    modifier = Modifier.height(24.dp)
                                ) { Text("\u00D7", style = MaterialTheme.typography.labelSmall) }
                            }
                        }
                    }
                }

                // Reflect the most recent draft's selection + order when handing off
                // to the editor, so its live preview matches the new watchlist.
                val latestDraftRun = postRuns.lastOrNull()
                val editorItems = if (latestDraftRun != null) {
                    itemsForRun(latestDraftRun, watchlistItems)
                } else {
                    watchlistItems
                }.filter { it.tmdbId != 0 && it.posterPath != null }
                val hasResolved = editorItems.isNotEmpty()
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = { onUseInEditor(toDetail(watchlistName, editorItems)) },
                        enabled = hasResolved
                    ) { Text("Use in editor") }
                    Button(
                        onClick = {
                            busy = true
                            boardStatus = null
                            scope.launch {
                                runCatching {
                                    val token = config.getOrRefreshAppToken(client)
                                    WatchlistCreationService(client).publishGenerated(db, token, wid)
                                }
                                    .onSuccess { res ->
                                        boardStatus = "Published — ${res.addedItems} items" +
                                            (if (res.deepLink.isNotBlank()) " · ${res.deepLink}" else "")
                                        refresh()
                                    }
                                    .onFailure { boardStatus = "Publish failed: ${it.message}" }
                                busy = false
                            }
                        },
                        enabled = watchlistItems.isNotEmpty() && !busy
                    ) { Text(if (busy) "Publishing…" else "Publish to app") }
                }
                if (!hasResolved && watchlistItems.isNotEmpty()) {
                    Text(
                        "Some items lack TMDB posters — they'll be included but won't render in cards.",
                        style = MaterialTheme.typography.bodySmall
                    )
                }

                HorizontalDivider()

                if (showDraftCreator) {
                    DraftCreationSection(
                        db = db,
                        watchlistId = wid,
                        onCreated = {
                            showDraftCreator = false
                            scope.launch {
                                selectWatchlist(wid)
                                previewingRun = postRuns.lastOrNull()?.postId
                            }
                        },
                        onCancel = { showDraftCreator = false }
                    )
                } else {
                    Text("Runs (post formats)", style = MaterialTheme.typography.titleMedium)

                    postRuns.forEach { run ->
                        val platform = platformFor(run)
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
                                    refresh()
                                }
                            },
                            onQueueAll = {
                                scope.launch {
                                    val results = mutableListOf<String>()
                                    for (p in PlatformPreset.entries) {
                                        results += queueViaBuffer(db, client, run, p)
                                    }
                                    boardStatus = results.joinToString("\n")
                                    refresh()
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
                                        reloadRuns()
                                    }
                                }
                            )
                        }
                    }

                    Button(
                        onClick = { showDraftCreator = true }
                    ) {
                        Text("Create drafts")
                    }
                }
            }
        }
    }

    // Review queue card -----------------------------------------------------
    if (reviewQueue.isNotEmpty()) {
        Card(Modifier.fillMaxWidth().padding(12.dp)) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("TMDB resolution review queue (${reviewQueue.size} pending)", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Auto-approval skipped these (below 0.75 movie / 0.70 tv). Approve or reject.",
                    style = MaterialTheme.typography.bodySmall
                )
                reviewQueue.forEach { m ->
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Column(Modifier.weight(1f)) {
                            Text("${m.title} (${m.mediaType})", fontWeight = FontWeight.Medium)
                            Text("match ${percent(m.resolutionConfidence)} · tmdb #${m.tmdbId}", style = MaterialTheme.typography.bodySmall)
                        }
                        OutlinedButton(onClick = {
                            scope.launch {
                                MediaRepo(db).setReview(m.tmdbId, m.mediaType, "rejected")
                                reviewQueue = MediaRepo(db).reviewQueue()
                            }
                        }) { Text("Reject") }
                        Spacer(Modifier.width(2.dp))
                        Button(onClick = {
                            scope.launch {
                                MediaRepo(db).setReview(m.tmdbId, m.mediaType, "approved")
                                reviewQueue = MediaRepo(db).reviewQueue()
                            }
                        }) { Text("Approve") }
                    }
                }
            }
        }
    }

    // Watchlist diagnostics card ----------------------------------------------
    if (diagnostics.isNotEmpty()) {
        Card(Modifier.fillMaxWidth().padding(12.dp)) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("Watchlist TMDB Diagnostics", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    OutlinedButton(onClick = {
                        scope.launch {
                            MediaRepo(db).clearAll()
                            diagnostics = WatchlistRepo(db).diagnostics()
                            reviewQueue = MediaRepo(db).reviewQueue()
                        }
                    }) { Text("Reset TMDB data", style = MaterialTheme.typography.labelSmall) }
                }
                Text(
                    "Per-watchlist breakdown of TMDB match status.",
                    style = MaterialTheme.typography.bodySmall
                )
                diagnostics.forEachIndexed { index, diag ->
                    val hasIssues = diag.unresolvedCount > 0 || diag.pendingReviewCount > 0
                    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Row(
                            Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(diag.watchlist.name, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                            Text(
                                "${diag.resolvedCount}/${diag.totalItems} resolved",
                                style = MaterialTheme.typography.bodySmall,
                                color = if (hasIssues) MaterialTheme.colorScheme.error else Color.Unspecified
                            )
                        }
                        if (hasIssues) {
                            val reasons = mutableListOf<String>()
                            val noMatchCount = diag.unresolvedItems.count { it.reason == "no_tmdb_match" }
                            if (noMatchCount > 0) reasons += "$noMatchCount with no TMDB match"
                            val missingMediaCount = diag.unresolvedItems.count { it.reason == "missing_media_record" }
                            if (missingMediaCount > 0) reasons += "$missingMediaCount with missing media record"
                            if (diag.pendingReviewCount > 0) reasons += "${diag.pendingReviewCount} below threshold"
                            if (diag.rejectedCount > 0) reasons += "${diag.rejectedCount} rejected"
                            Text(
                                reasons.joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error
                            )
                            diag.unresolvedItems.forEach { item ->
                                Text(
                                    "  #${item.rank} ${item.title} — ${item.reason.replace("_", " ")}",
                                    style = MaterialTheme.typography.bodySmall,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                        }
                    }
                    if (index < diagnostics.lastIndex) {
                        HorizontalDivider()
                    }
                }
            }
        }
    }

    // Multi-post list detection diagnostic ------------------------------------
    LaunchedEffect(diagnostics) {
        if (diagnostics.isNotEmpty()) {
            val sourceRepo = SourceRepo(db)
            val allPosts = sourceRepo.allPosts()
            val postsByAuthor = allPosts.groupBy { it.author }
            val candidates = mutableListOf<String>()
            
            for ((author, posts) in postsByAuthor) {
                if (posts.size < 3) continue
                
                val numberedPosts = posts.filter { post ->
                    val text = post.title.lowercase().trim()
                    text.matches(Regex("^\\s*#?\\d{1,3}\\s*[.)\\]]?\\s+.*")) ||
                    text.matches(Regex("^\\s*\\d{1,3}\\s*[.)\\]]\\s+.*"))
                }
                
                if (numberedPosts.size >= 3) {
                    candidates += "$author: ${numberedPosts.size} numbered posts"
                }
                
                val hashtagGroups = mutableMapOf<String, MutableList<SourcePost>>()
                for (post in posts) {
                    val hashtags = Regex("#\\w+").findAll(post.title.lowercase()).map { it.value }.toList()
                    for (tag in hashtags) {
                        hashtagGroups.getOrPut(tag) { mutableListOf() }.add(post)
                    }
                }
                for ((tag, groupPosts) in hashtagGroups) {
                    if (groupPosts.size >= 3) {
                        candidates += "$author: ${groupPosts.size} posts with $tag"
                    }
                }
            }
            
            multiPostGroups = candidates
        }
    }

    if (multiPostGroups.isNotEmpty()) {
        Card(Modifier.fillMaxWidth().padding(12.dp)) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Multi-Post List Detection", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text(
                    "Found ${multiPostGroups.size} potential multi-post list patterns in existing data.",
                    style = MaterialTheme.typography.bodySmall
                )
                multiPostGroups.take(10).forEach { candidate ->
                    Text("  \u2022 $candidate", style = MaterialTheme.typography.bodySmall)
                }
                if (multiPostGroups.size > 10) {
                    Text("  ... and ${multiPostGroups.size - 10} more", style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }

    boardStatus?.let {
        Text("⚠ $it", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(horizontal = 14.dp))
    }
}

@Composable
internal fun FormatPicker(
    selected: Set<PostFormat>,
    selectedVariants: Map<PostFormat, StoryCardVariant>,
    selectedPlatforms: Map<PostFormat, com.bingewise.mkt.model.PlatformPreset>,
    onFormatsChanged: (Set<PostFormat>) -> Unit,
    onVariantsChanged: (Map<PostFormat, StoryCardVariant>) -> Unit,
    onPlatformsChanged: (Map<PostFormat, com.bingewise.mkt.model.PlatformPreset>) -> Unit
) {
    PostFormat.entries.forEach { format ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(
                checked = format in selected,
                onCheckedChange = { on ->
                    if (on) onFormatsChanged(selected + format) else onFormatsChanged(selected - format)
                }
            )
            Column {
                Text(format.name, fontWeight = FontWeight.Medium)
                Text(
                    "${format.intent} · max ${RunService.MAX_FRAMES} body cards · badge=${format.badgeMode}",
                    style = MaterialTheme.typography.bodySmall
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    // Platform picker
                    Text("Platform:", style = MaterialTheme.typography.labelSmall)
                    val currentPlatform = selectedPlatforms[format] ?: format.defaultPlatform
                    var platformExpanded by remember(format) { mutableStateOf(false) }
                    Box {
                        OutlinedButton(onClick = { platformExpanded = true }, modifier = Modifier.height(28.dp)) {
                            Text(currentPlatform.label, style = MaterialTheme.typography.labelSmall)
                        }
                        DropdownMenu(expanded = platformExpanded, onDismissRequest = { platformExpanded = false }) {
                            com.bingewise.mkt.model.PlatformPreset.entries.forEach { platform ->
                                DropdownMenuItem(
                                    text = { Text(platform.label) },
                                    onClick = {
                                        onPlatformsChanged(selectedPlatforms + (format to platform))
                                        platformExpanded = false
                                    }
                                )
                            }
                        }
                    }
                    // Cover variant picker
                    Text("Cover:", style = MaterialTheme.typography.labelSmall)
                    var expanded by remember(format) { mutableStateOf(false) }
                    Box {
                        OutlinedButton(onClick = { expanded = true }, modifier = Modifier.height(28.dp)) {
                            Text((selectedVariants[format] ?: format.defaultCoverVariant).label, style = MaterialTheme.typography.labelSmall)
                        }
                        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                            format.coverVariants.forEach { variant ->
                                DropdownMenuItem(
                                    text = { Text(variant.label) },
                                    onClick = {
                                        onVariantsChanged(selectedVariants + (format to variant))
                                        expanded = false
                                    }
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun RunRow(
    db: StudioDb,
    client: io.ktor.client.HttpClient,
    run: SocialPostRun,
    platform: PlatformPreset,
    previewExpanded: Boolean,
    onPreview: () -> Unit,
    onQueue: () -> Unit,
    onQueueAll: () -> Unit = {}
) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Column(Modifier.weight(1f)) {
            Text("${run.postFormat} · ${platform.label} · ${run.frameCount} frames · cover ${run.coverVariant}", fontWeight = FontWeight.Medium)
            Text("status=${run.status} · badge=${run.badgeMode} · needs_cta=${run.needsCta}", style = MaterialTheme.typography.bodySmall)
        }
        OutlinedButton(onClick = { onPreview() }) { Text(if (previewExpanded) "Hide preview" else "Preview post") }
        OutlinedButton(onClick = { onQueueAll() }) { Text("Queue All") }
        Button(onClick = { onQueue() }) { Text("Queue ${platform.label}") }
    }
}

/**
 * Full-post preview: the cover frame rendered live in the run's cover variant, then
 * one pick frame per remaining frame with its generated hook line (plus CTA frame when
 * the format needs one), and the external caption exactly as Buffer would receive it.
 *
 * Shows platform tabs (Instagram, TikTok, Pinterest) and a watchlist color picker.
 * The captured cover is snapshotted per platform so "Queue via Buffer" can send the
 * matching image to the matching Buffer channel.
 */
@Composable
fun PostPreview(
    db: StudioDb,
    run: SocialPostRun,
    items: List<LocalWatchlistItem>,
    platform: PlatformPreset,
    onPlatformChange: (PlatformPreset) -> Unit,
    onCopySave: (CopyLines) -> Unit
) {
    val savedCopy = run.copyLines
        ?.let { raw -> runCatching { Json { ignoreUnknownKeys = true }.decodeFromString<CopyLines>(raw) }.getOrNull() }
    var editingCopy by remember(run.postId) { mutableStateOf(false) }
    var localCopyLines by remember(run.postId, savedCopy) { mutableStateOf(savedCopy ?: CopyLines()) }
    val saveCopy by rememberUpdatedState(onCopySave)
    val currentCopy by rememberUpdatedState(localCopyLines)
    val currentSaved by rememberUpdatedState(savedCopy)
    DisposableEffect(run.postId) {
        onDispose { if (currentCopy != currentSaved) saveCopy(currentCopy) }
    }

    val runItems = itemsForRun(run, items)
    val deepLink by produceState<String?>(null, key1 = run.postId) {
        value = WatchlistRepo(db).get(run.watchlistId)?.shareDeepLink
    }
    val mediaMap by produceState<Map<Pair<Int, String>, Double>>(emptyMap(), key1 = run.postId) {
        value = MediaRepo(db).allMedia().associate { (it.tmdbId to it.mediaType) to (it.voteAverage ?: 0.0) }
    }
    val coverVariant = run.coverVariant.takeIf { it.isNotBlank() }?.let { v ->
        runCatching { StoryCardVariant.valueOf(v) }.getOrNull()
    } ?: StoryCardVariant.COLLAGE
    val defaultAccent = palette[(run.postId % palette.size.toLong()).toInt().coerceAtLeast(0)].toInt()

    // Color picker state
    var accentColorHex by remember(run.postId) { mutableStateOf("#FF6D00") }

    // Per-frame bytes. Keyed on the run only, so tweaking the copy, colour or
    // platform re-renders over the last frame instead of blanking the preview
    // while the new capture is in flight.
    var coverBytes by remember(run.postId) { mutableStateOf<ByteArray?>(null) }
    var heroFrameBytes by remember(run.postId) { mutableStateOf<Map<Int, ByteArray>>(emptyMap()) }
    var ctaFrameBytes by remember(run.postId, platform) { mutableStateOf<ByteArray?>(null) }
    var ctaAssets by remember { mutableStateOf(loadCtaAssets()) }
    var skiaFontsLoaded by remember { mutableStateOf(false) }

    // Load CTA assets and Skia fonts asynchronously (for wasmJs where sync load returns nulls)
    LaunchedEffect(run.postId) {
        val async = loadCtaAssetsAsync() // also preloads Skia fonts
        if (async != null) ctaAssets = async
        skiaFontsLoaded = true
    }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        // Header
        Text(
            "${run.postFormat} · ${run.frameCount} frames · ${run.coverVariant}",
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.SemiBold
        )

        // Accent color picker
        Text("Accent color", style = MaterialTheme.typography.labelMedium)
        Row(
            Modifier.horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            WatchlistPalette.forEach { color ->
                val hex = color.toHex().drop(3)
                val isSelected = accentColorHex.equals(hex, ignoreCase = true)
                Box(
                    Modifier
                        .size(32.dp)
                        .clip(RoundedCornerShape(6.dp))
                        .background(color)
                        .then(
                            if (isSelected) Modifier.border(2.dp, Color.White, RoundedCornerShape(6.dp))
                            else Modifier
                        )
                        .clickable { accentColorHex = hex }
                )
            }
        }

        // Platform tabs
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            PlatformPreset.entries.forEach { p ->
                if (platform == p) {
                    Button(onClick = { onPlatformChange(p) }) { Text(p.label) }
                } else {
                    OutlinedButton(onClick = { onPlatformChange(p) }) { Text(p.label) }
                }
            }
        }
        Text(
            platform.hint,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        // Frame previews — lazy horizontal scroll with navigation arrows
        val accentInt = remember(accentColorHex, defaultAccent) {
            runCatching {
                val hex = accentColorHex.removePrefix("#").trim()
                (0xFF000000L or hex.toLong(16)).toInt()
            }.getOrDefault(defaultAccent)
        }
        val total = run.frameCount.coerceAtLeast(1)
        val listState = rememberLazyListState()
        val coroutineScope = rememberCoroutineScope()
        
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // Left arrow
            OutlinedButton(
                onClick = {
                    val currentIndex = listState.firstVisibleItemIndex
                    if (currentIndex > 0) {
                        coroutineScope.launch {
                            listState.animateScrollToItem(currentIndex - 1)
                        }
                    }
                },
                enabled = listState.firstVisibleItemIndex > 0,
                modifier = Modifier.size(32.dp)
            ) {
                Text("\u2190", style = MaterialTheme.typography.labelSmall)
            }
            
            Spacer(modifier = Modifier.width(4.dp))
            
            LazyRow(
                state = listState,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.weight(1f)
            ) {
            // Frame 0: cover
            item(key = "cover-${run.postId}") {
                PreviewFrameCard("1 / ${run.frameCount} · cover") {
                    StoryCardComposeHost(
                        watchlist = CardWatchlist(
                            id = run.watchlistId,
                            name = localCopyLines.headline.ifBlank { run.postFormat },
                            itemCount = runItems.size,
                            coverColor = accentColorHex
                        ),
                        items = runItems.map { it.toCard(mediaMap) },
                        variant = coverVariant,
                        revision = run.postId.toInt(),
                        targetWidth = platform.width,
                        targetHeight = platform.height,
                        modifier = Modifier.width(1.dp)
                    ) { png ->
                        coverBytes = png
                        coroutineScope.launch { RunService(db).snapshotCover(run, platform, png) }
                    }

                    coverBytes?.let {
                        WatchlistImagePreview(bytes = it, modifier = Modifier.width(240.dp))
                    }
                }
            }

            // Body + CTA frames
            items(
                count = total - 1,
                key = { idx -> "frame-${run.postId}-${idx + 1}" }
            ) { idx ->
                val i = idx + 1
                if (run.needsCta && i == total - 1) {
                    PreviewFrameCard("${i + 1} / $total · cta") {
                        val ctaPng = remember(run.postId, accentInt, localCopyLines.cta, localCopyLines.headline, platform, ctaAssets, runItems.size, skiaFontsLoaded) {
                            renderStoryCard(
                                RenderStoryCardInput(
                                    width = platform.width,
                                    height = platform.height,
                                    accent = accentInt,
                                    watchlistName = localCopyLines.headline.ifBlank { run.postFormat },
                                    itemCount = runItems.size,
                                    seed = run.postId.toInt(),
                                    variant = StoryCardVariant.CTA,
                                    logoBytes = ctaAssets.logoBytes,
                                    appStoreBadgeBytes = ctaAssets.appStoreBadgeBytes,
                                    googlePlayBadgeBytes = ctaAssets.googlePlayBadgeBytes,
                                    ctaText = localCopyLines.cta?.takeIf { it.isNotBlank() } ?: "Open the full watchlist"
                                )
                            )
                        }
                        ctaFrameBytes = ctaPng
                        LaunchedEffect(ctaPng, run.postId, platform) {
                            RunService(db).snapshotCta(run, platform, ctaPng)
                        }
                        WatchlistImagePreview(bytes = ctaPng, modifier = Modifier.width(240.dp))
                    }
                } else {
                    // TRY_THESE: first item is the cover/hero, so body starts at index 1
                    val bodyOffset = if (run.postFormat == PostFormat.TRY_THESE.name) 1 else 0
                    val pick = runItems.getOrNull(i - 1 + bodyOffset)
                    PreviewFrameCard("${i + 1} / $total · pick #$i") {
                        if (pick != null && pick.posterPath != null) {
                            StoryCardComposeHost(
                                watchlist = CardWatchlist(
                                    id = run.watchlistId * 1000L + i,
                                    name = pick.title,
                                    itemCount = 1,
                                    coverColor = accentColorHex
                                ),
                                items = listOf(pick.toCard(mediaMap)),
                                variant = StoryCardVariant.HERO,
                                revision = run.postId.toInt() + i,
                                targetWidth = platform.width,
                                targetHeight = platform.height,
                                modifier = Modifier.width(1.dp)
                            ) { png ->
                                heroFrameBytes = heroFrameBytes + (i to png)
                                coroutineScope.launch { RunService(db).snapshotFrame(run, platform, i, png) }
                            }

                            heroFrameBytes[i]?.let { png ->
                                WatchlistImagePreview(bytes = png, modifier = Modifier.width(240.dp))
                            }
                        } else {
                            StoryFrame(
                                kicker = "#$i",
                                title = pick?.title ?: "Pick #$i",
                                body = "One you'll keep coming back to.",
                                accent = Color(accentInt)
                            )
                        }
                    }
                }
            }
            }
            
            Spacer(modifier = Modifier.width(4.dp))
            
            // Right arrow
            OutlinedButton(
                onClick = {
                    val currentIndex = listState.firstVisibleItemIndex
                    if (currentIndex < total - 1) {
                        coroutineScope.launch {
                            listState.animateScrollToItem(currentIndex + 1)
                        }
                    }
                },
                enabled = listState.firstVisibleItemIndex < total - 1,
                modifier = Modifier.size(32.dp)
            ) {
                Text("\u2192", style = MaterialTheme.typography.labelSmall)
            }
        }

        // Copy text editing
        HorizontalDivider()
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text("Post caption", style = MaterialTheme.typography.titleSmall)
            OutlinedButton(
                onClick = {
                    editingCopy = !editingCopy
                    if (!editingCopy) saveCopy(localCopyLines)
                },
                modifier = Modifier.height(28.dp)
            ) {
                Text(if (editingCopy) "Done" else "Edit copy", style = MaterialTheme.typography.labelSmall)
            }
        }

        if (editingCopy) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(
                    value = localCopyLines.eyebrow,
                    onValueChange = { localCopyLines = localCopyLines.copy(eyebrow = it) },
                    label = { Text("Eyebrow") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = localCopyLines.headline,
                    onValueChange = { localCopyLines = localCopyLines.copy(headline = it) },
                    label = { Text("Headline") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                if (run.needsCta) {
                    OutlinedTextField(
                        value = localCopyLines.cta ?: "",
                        onValueChange = { localCopyLines = localCopyLines.copy(cta = it.ifBlank { null }) },
                        label = { Text("CTA text") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                }
            }
        }

        val caption = buildString {
            localCopyLines.headline.takeIf { it.isNotBlank() }?.let { append(it); append(" ") }
            deepLink?.let { append(it) }
        }.trim()
        if (!editingCopy) {
            Text(
                caption.ifBlank { "— no caption copy yet —" },
                style = MaterialTheme.typography.bodyMedium
            )
        }
    }
}

@Composable
private fun PreviewFrameCard(label: String, content: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(label, style = MaterialTheme.typography.labelSmall)
        Box { content() }
    }
}

@Composable
private fun StoryFrame(
    kicker: String,
    title: String,
    body: String?,
    accent: Color,
    cta: String? = null
) {
    Box(
        Modifier.width(240.dp)
            .aspectRatio(9f / 16f)
            .clip(RoundedCornerShape(14.dp))
            .background(Color(0xFF0B0F19))
            .padding(18.dp),
        contentAlignment = Alignment.CenterStart
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(
                kicker.uppercase(), 
                color = accent, 
                fontSize = 12.sp, 
                fontWeight = FontWeight.Black,
                fontFamily = FontFamily.SansSerif,
                letterSpacing = 2.sp
            )
            Text(
                title, color = Color.White, fontSize = 21.sp,
                fontWeight = FontWeight.Black, maxLines = 2, 
                overflow = TextOverflow.Ellipsis,
                fontFamily = FontFamily.SansSerif,
                lineHeight = 24.sp
            )
            body?.let {
                Text(
                    it, color = Color(0xFFD1D5DB), fontSize = 14.sp, lineHeight = 19.sp,
                    maxLines = 4, overflow = TextOverflow.Ellipsis,
                    fontFamily = FontFamily.Serif
                )
            }
            Spacer(Modifier.weight(1f))
            cta?.let {
                Text(
                    it, color = accent, fontSize = 14.sp, fontWeight = FontWeight.Black,
                    textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth(),
                    fontFamily = FontFamily.SansSerif
                )
            }
        }
    }
}

/**
 * Renders all frames (cover + body + CTA) for a run/platform using the Skia
 * renderer and stores the snapshots. Returns null on success, or an error string.
 * Called automatically by [queueViaBuffer] when snapshots don't exist yet.
 */
private suspend fun renderAndSnapshot(
    db: StudioDb,
    client: io.ktor.client.HttpClient,
    run: SocialPostRun,
    platform: PlatformPreset
): String? {
    val wl = WatchlistRepo(db).get(run.watchlistId) ?: return "${run.postFormat}: watchlist not found"
    val items = WatchlistRepo(db).itemsFor(run.watchlistId)
    val runItems = if (run.itemIds.isNotEmpty()) {
        run.itemIds.mapNotNull { id -> items.find { it.id == id } }
    } else items
    if (runItems.isEmpty()) return "${run.postFormat}: no items in run"

    val savedCopy = run.copyLines?.let { raw ->
        runCatching { Json { ignoreUnknownKeys = true }.decodeFromString<CopyLines>(raw) }.getOrNull()
    }
    val accentColor = wl.coverColor?.let { hex ->
        runCatching { (0xFF000000L or hex.removePrefix("#").trim().toLong(16)).toInt() }.getOrNull()
    } ?: 0xFFF59E0B.toInt()

    val coverVariant = runCatching {
        com.bingewise.mkt.model.StoryCardVariant.valueOf(run.coverVariant)
    }.getOrDefault(com.bingewise.mkt.model.StoryCardVariant.COLLAGE)

    val httpClient = io.ktor.client.HttpClient()

    // Load poster images from TMDB.
    val posterBytes = mutableMapOf<Int, ByteArray>()
    val backdropBytes = mutableMapOf<Int, ByteArray>()
    for (item in runItems.take(12)) {
        item.posterPath?.let { path ->
            runCatching {
                val url = "https://image.tmdb.org/t/p/w500$path"
                posterBytes[item.tmdbId] = httpClient.get(url).body()
            }
        }
        item.backdropPath?.let { path ->
            runCatching {
                val url = "https://image.tmdb.org/t/p/w780$path"
                backdropBytes[item.tmdbId] = httpClient.get(url).body()
            }
        }
    }
    httpClient.close()

    val mediaRepo = MediaRepo(db)
    val runService = RunService(db)

    fun itemPoster(item: LocalWatchlistItem): ByteArray? = posterBytes[item.tmdbId]
    fun itemBackdrop(item: LocalWatchlistItem): ByteArray? = backdropBytes[item.tmdbId]

    // Frame 0: cover
    val coverInput = RenderStoryCardInput(
        width = platform.width,
        height = platform.height,
        accent = accentColor,
        watchlistName = savedCopy?.headline?.ifBlank { run.postFormat } ?: run.postFormat,
        itemCount = runItems.size,
        seed = run.postId.toInt(),
        variant = coverVariant,
        posters = runItems.map { itemPoster(it) },
        backdrops = runItems.map { itemBackdrop(it) },
        itemTitles = runItems.map { it.title },
        itemYears = runItems.map { it.releaseYear },
        itemRatings = runItems.map { mediaRepo.find(it.tmdbId, it.mediaType)?.voteAverage }
    )
    val coverPng = renderStoryCard(coverInput)
    runService.snapshotCover(run, platform, coverPng)

    // Body frames
    val bodyOffset = if (run.postFormat == PostFormat.TRY_THESE.name) 1 else 0
    val bodyCount = (run.frameCount - 1 - if (run.needsCta) 1 else 0).coerceAtLeast(0)
    val ctaAssets = loadCtaAssetsAsync() ?: loadCtaAssets()

    for (i in 1..bodyCount) {
        val pick = runItems.getOrNull(i - 1 + bodyOffset) ?: continue
        val heroInput = RenderStoryCardInput(
            width = platform.width,
            height = platform.height,
            accent = accentColor,
            watchlistName = pick.title,
            itemCount = 1,
            seed = run.postId.toInt() + i,
            variant = com.bingewise.mkt.model.StoryCardVariant.HERO,
            posters = listOf(itemPoster(pick)),
            backdrops = listOf(itemBackdrop(pick)),
            itemTitles = listOf(pick.title),
            itemYears = listOf(pick.releaseYear),
            itemRatings = listOf(mediaRepo.find(pick.tmdbId, pick.mediaType)?.voteAverage)
        )
        val framePng = renderStoryCard(heroInput)
        runService.snapshotFrame(run, platform, i, framePng)
    }

    // CTA frame
    if (run.needsCta) {
        val ctaInput = RenderStoryCardInput(
            width = platform.width,
            height = platform.height,
            accent = accentColor,
            watchlistName = savedCopy?.headline?.ifBlank { run.postFormat } ?: run.postFormat,
            itemCount = runItems.size,
            seed = run.postId.toInt(),
            variant = com.bingewise.mkt.model.StoryCardVariant.CTA,
            logoBytes = ctaAssets.logoBytes,
            appStoreBadgeBytes = ctaAssets.appStoreBadgeBytes,
            googlePlayBadgeBytes = ctaAssets.googlePlayBadgeBytes,
            ctaText = savedCopy?.cta ?: "Open the full watchlist"
        )
        val ctaPng = renderStoryCard(ctaInput)
        runService.snapshotCta(run, platform, ctaPng)
    }

    return null // success
}

suspend fun queueViaBuffer(
    db: StudioDb,
    client: io.ktor.client.HttpClient,
    run: SocialPostRun,
    platform: PlatformPreset
): String {
    val cfg = StudioConfig(db)
    val bufToken = cfg.bufferAccessToken()
    if (bufToken.isBlank()) return "Buffer API key missing from local.properties (buffer.apiKey)."
    val uploader = CloudinaryApi(client, cfg.cloudinaryCloudName(), cfg.cloudinaryApiKey(), cfg.cloudinaryApiSecret())
    if (!uploader.isConfigured) {
        return "${run.postFormat}: Cloudinary not configured — add cloudinary.cloudName, cloudinary.apiKey and cloudinary.apiSecret to local.properties."
    }

    // Auto-publish the watchlist to the app if not already published (ensures deep link exists).
    val watchlist = WatchlistRepo(db).get(run.watchlistId)
    val editedHeadline = run.copyLines?.let { raw ->
        runCatching { Json { ignoreUnknownKeys = true }.decodeFromString<CopyLines>(raw) }.getOrNull()?.headline
    }
    if (watchlist?.publishedBackendId == null || watchlist.publishedBackendId == 0L) {
        runCatching {
            val appToken = cfg.getOrRefreshAppToken(client)
            WatchlistCreationService(client).publishGenerated(db, appToken, run.watchlistId, nameOverride = editedHeadline, selectedItemIds = run.itemIds)
        }.onFailure {
            println("MKT auto-publish skipped: ${it.message}")
        }
    }

    val repo = AssetRepo(db)
    var assets = repo.byRun(run.postId)

    // Auto-render frames if snapshots don't exist yet.
    if (coverSnapshotFor(assets, platform) == null) {
        val renderResult = renderAndSnapshot(db, client, run, platform)
        if (renderResult != null) return renderResult
        assets = repo.byRun(run.postId) // reload after rendering
    }
    // Cover → body frames → CTA; single image for Pinterest, multi-image elsewhere.
    val frames = assetsToSend(assets, platform)
    val mediaUrls = mutableListOf<String>()
    for (frame in frames) {
        val bytes = repo.bytesFor(frame.bytesKey)
            ?: return "${run.postFormat}: ${platform.label} frame ${frame.frameIndex} (${frame.cardRole}) bytes are missing."
        val url = runCatching { uploader.uploadPng(bytes) }
            .getOrElse { return "${run.postFormat}: Cloudinary upload failed: ${it.message}" }
        mediaUrls += url
    }
    val api = BufferApi(client, bufToken)
    val profiles = runCatching { api.profiles() }
        .getOrElse { return "${run.postFormat}: profiles: ${it.message}" }
    val profile = bufferProfileFor(profiles, platform)
        ?: return "${run.postFormat}: no Buffer ${platform.label} channel connected (Buffer returned: ${profiles.joinToString { it.service }.ifBlank { "none" }})."
    val lines = run.copyLines?.let { raw -> runCatching { Json { ignoreUnknownKeys = true }.decodeFromString<CopyLines>(raw) }.getOrNull() }
    val deepLink = WatchlistRepo(db).get(run.watchlistId)?.shareDeepLink

    // Generate channel-specific tags from watchlist content.
    val wlItems = WatchlistRepo(db).itemsFor(run.watchlistId)
    val mediaMap = wlItems.mapNotNull { item ->
        MediaRepo(db).find(item.tmdbId, item.mediaType)
    }
    val tags = generateTags(watchlist?.name ?: "", mediaMap, platform)
    val description = generateDescription(mediaMap)

    // Build caption per platform best practices.
    val text = when (platform) {
        PlatformPreset.INSTAGRAM -> buildCaptionInstagram(lines, description, deepLink, tags)
        PlatformPreset.TIKTOK -> buildCaptionTiktok(lines, description, deepLink, tags)
        PlatformPreset.PINTEREST -> buildCaptionPinterest(lines, description, deepLink, tags)
        else -> buildCaptionGeneric(lines, description, deepLink, tags)
    }
    val meta = when (platform) {
        PlatformPreset.PINTEREST -> {
            val boards = runCatching { api.pinterestBoards(profile.id) }
                .getOrElse { return "${run.postFormat}: Pinterest boards: ${it.message}" }
            val boardId = boards.firstOrNull()
                ?: return "${run.postFormat}: Pinterest channel has no board — create one in Buffer first."
            BufferPostMeta(
                pinterestBoardId = boardId,
                pinterestTitle = lines?.headline?.takeIf { it.isNotBlank() }?.take(100),
                pinterestUrl = deepLink
            )
        }
        PlatformPreset.TIKTOK -> BufferPostMeta(
            tiktokTitle = lines?.headline?.takeIf { it.isNotBlank() }?.take(100)
        )
        PlatformPreset.INSTAGRAM -> BufferPostMeta(
            instagramPostType = "post"
        )
        else -> BufferPostMeta()
    }
    val result = runCatching {
        api.schedule(profile.id, text.ifBlank { run.postFormat }, mediaUrls, scheduledAtIso = null, meta = meta)
    }.getOrElse { return "${run.postFormat}: schedule failed: ${it.message}" }
    return if (result.success) {
        SocialPostRepo(db).updateStatus(run.postId, "queued", "buffer", null)
        "${run.postFormat}: queued ${mediaUrls.size} image(s) to ${platform.label} @${profile.formattedUsername}"
    } else "${run.postFormat}: failed (${result.message ?: result.code})"
}

private val TMDB_GENRE_TAGS = mapOf(
    28 to "Action", 12 to "Adventure", 16 to "Animation", 35 to "Comedy",
    80 to "Crime", 99 to "Documentary", 18 to "Drama", 10751 to "Family",
    14 to "Fantasy", 36 to "History", 27 to "Horror", 10402 to "Music",
    9648 to "Mystery", 10749 to "Romance", 878 to "SciFi", 10770 to "TvMovie",
    53 to "Thriller", 10752 to "War", 37 to "Western",
    10759 to "Action", 10762 to "Kids", 10763 to "News", 10764 to "Reality",
    10765 to "SciFi", 10766 to "Soap", 10767 to "Talk", 10768 to "War"
)

/** Short description derived from the top-rated items' overviews. */
private fun generateDescription(media: List<com.bingewise.mkt.local.model.LocalMedia>): String {
    if (media.isEmpty()) return ""
    val count = media.size
    // Top genres.
    val genreCounts = mutableMapOf<String, Int>()
    media.flatMap { it.genreIds?.split(",")?.mapNotNull { id -> id.trim().toIntOrNull() }.orEmpty() }
        .forEach { gid -> TMDB_GENRE_TAGS[gid]?.let { genreCounts[it] = (genreCounts[it] ?: 0) + 1 } }
    val topGenres = genreCounts.entries.sortedByDescending { it.value }.take(2).map { it.key.lowercase() }
    // Decade range.
    val years = media.mapNotNull { it.releaseYear }.sorted()
    val decadeRange = if (years.size >= 2 && years.last() - years.first() > 10) {
        "${(years.first() / 10) * 10}s–${(years.last() / 10) * 10}s"
    } else if (years.isNotEmpty()) {
        "${(years.first() / 10) * 10}s"
    } else ""
    // Average rating.
    val avg = media.mapNotNull { it.voteAverage }.average()
    val ratingStr = if (avg > 0) "averaging ${(avg * 10).toInt() / 10.0}/10" else ""
    // Build a single compelling line.
    val genreStr = if (topGenres.size >= 2) "${topGenres[0]} and ${topGenres[1]}" else topGenres.firstOrNull() ?: ""
    return buildString {
        append("$count curated picks")
        if (genreStr.isNotBlank()) append(" spanning $genreStr")
        if (decadeRange.isNotBlank()) append(" from the $decadeRange")
        if (ratingStr.isNotBlank()) append(", $ratingStr on TMDB")
    }
}

// ─── Platform-specific caption builders ──────────────────────────────────

/**
 * Instagram: hook in first 125 chars, short punchy caption, 5 hashtags max.
 * Links aren't clickable — CTA to save/share instead.
 */
private fun buildCaptionInstagram(
    lines: CopyLines?,
    description: String,
    deepLink: String?,
    tags: String
): String = buildString {
    // Hook (headline) — shows before "more"
    lines?.headline?.takeIf { it.isNotBlank() }?.let { append(it) }
    // Brief description if available
    description.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append("\n")
        append(it)
    }
    // CTA
    if (isNotEmpty()) append("\n\n")
    append("Save this for your next movie night")
    deepLink?.let { append(" \u2022 Link in bio") }
    // 5 hashtags max
    tags.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append("\n")
        append(it)
    }
}.trim()

/**
 * TikTok: keyword-rich, punchy,5 hashtags max.
 * Links aren't clickable — CTA to follow/save.
 */
private fun buildCaptionTiktok(
    lines: CopyLines?,
    description: String,
    deepLink: String?,
    tags: String
): String = buildString {
    lines?.headline?.takeIf { it.isNotBlank() }?.let { append(it) }
    description.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append("\n")
        append(it)
    }
    if (isNotEmpty()) append("\n\n")
    append("Follow for more recommendations")
    tags.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append("\n")
        append(it)
    }
}.trim()

/**
 * Pinterest: SEO-optimized, 220-320 chars, natural language, keywords front-loaded.
 * Link is in the pin's destination URL (metadata), not in description.
 * Minimal/no hashtags — Pinterest uses natural language SEO.
 */
private fun buildCaptionPinterest(
    lines: CopyLines?,
    description: String,
    deepLink: String?,
    tags: String
): String = buildString {
    // Headline as title (handled separately in pinterestTitle metadata)
    // Description: keyword-rich, natural language, 220-300 chars
    lines?.headline?.takeIf { it.isNotBlank() }?.let { append(it) }
    description.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append(". ")
        append(it)
    }
    if (isNotEmpty()) append(". ")
    append("Discover the full curated list and save your favorites.")
}.trim().take(320)

private fun buildCaptionGeneric(
    lines: CopyLines?,
    description: String,
    deepLink: String?,
    tags: String
): String = buildString {
    lines?.headline?.takeIf { it.isNotBlank() }?.let { append(it) }
    description.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append("\n")
        append(it)
    }
    deepLink?.let {
        if (isNotEmpty()) append("\n")
        append(it)
    }
    tags.takeIf { it.isNotBlank() }?.let {
        if (isNotEmpty()) append("\n\n")
        append(it)
    }
}.trim()

private fun generateTags(
    watchlistName: String,
    media: List<com.bingewise.mkt.local.model.LocalMedia>,
    platform: PlatformPreset
): String {
    val tags = mutableListOf<String>()

    // Pinterest uses natural language SEO, not hashtags.
    if (platform == PlatformPreset.PINTEREST) return ""

    // Genre tags from TMDB data (top 2 by frequency).
    val genreCounts = mutableMapOf<String, Int>()
    media.flatMap { it.genreIds?.split(",")?.mapNotNull { id -> id.trim().toIntOrNull() }.orEmpty() }
        .forEach { gid -> TMDB_GENRE_TAGS[gid]?.let { genreCounts[it] = (genreCounts[it] ?: 0) + 1 } }
    genreCounts.entries.sortedByDescending { it.value }.take(2).forEach { tags.add("#${it.key}") }

    // Content type tag.
    val hasMovies = media.any { it.mediaType == "movie" }
    val hasTv = media.any { it.mediaType == "tv" }
    when {
        hasMovies && hasTv -> tags.add("#MoviesAndTV")
        hasMovies -> tags.add("#Movies")
        hasTv -> tags.add("#TVShows")
    }

    // Platform-specific discovery tag (1-2 to fill up to 5 total).
    when (platform) {
        PlatformPreset.INSTAGRAM -> {
            tags.add("#Watchlist")
            tags.add("#WhatToWatch")
        }
        PlatformPreset.TIKTOK -> {
            tags.add("#MovieTok")
            tags.add("#WhatToWatch")
        }
        else -> {}
    }

    // Cap at 5 (Instagram and TikTok enforce this limit).
    return tags.distinct().take(5).joinToString(" ")
}

@Composable
private fun GatePostRow(
    p: SourcePost,
    selected: Boolean,
    onClick: () -> Unit
) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(8.dp),
        color = if (selected) MaterialTheme.colorScheme.primaryContainer else Color.Transparent,
        border = BorderStroke(1.dp, if (selected) MaterialTheme.colorScheme.primary else Color.Transparent.copy(alpha = 0.25f))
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

private val palette = listOf(0xFF1F2937L, 0xFF7C3AEDL, 0xFF0EA5E9L, 0xFF0F766EL, 0xFFB91C1CL, 0xFFA16207L, 0xFF7E22CEL)

private fun postSwatch(p: SourcePost): Long = palette[(p.lemmyPostId.coerceAtLeast(0)) % palette.size]

private fun LocalWatchlistItem.toCard(mediaMap: Map<Pair<Int, String>, Double> = emptyMap()) = CardMediaItem(
    id = sourceItemId ?: rank.toLong(),
    title = title,
    posterPath = posterPath,
    backdropPath = backdropPath,
    releaseYear = releaseYear,
    voteAverage = mediaMap[tmdbId to mediaType]
)

private fun percent(x: Double): String = "${(x * 100).roundToInt()}%"

/** Packs a generated local watchlist into the existing editor's detail model. */
private fun toDetail(name: String, items: List<LocalWatchlistItem>): WatchlistDetailDto = WatchlistDetailDto(
    watchlist = ApiWatchlistDto(
        id = name.hashCode().toLong(),
        name = name,
        itemCount = items.size,
        coverColor = "#F59E0B"
    ),
    items = items.mapIndexed { index, item ->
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
            position = index + 1
        )
    }
)
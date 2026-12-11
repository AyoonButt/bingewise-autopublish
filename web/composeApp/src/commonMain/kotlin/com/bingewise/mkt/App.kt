package com.bingewise.mkt

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.TabRowDefaults
import androidx.compose.material3.TabRowDefaults.tabIndicatorOffset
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
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.data.BufferApi
import com.bingewise.mkt.data.BufferProfile
import com.bingewise.mkt.data.CloudinaryApi
import com.bingewise.mkt.data.WatchlistApi
import com.bingewise.mkt.data.downloadFileToBrowser
import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.graphics.parseCoverColor
import com.bingewise.mkt.graphics.resizeStoryPng
import com.bingewise.mkt.graphics.loadCtaAssetsAsync
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.model.AddWatchlistItemRequest
import com.bingewise.mkt.model.PlatformPreset
import com.bingewise.mkt.model.PublishWatchlistRequest
import com.bingewise.mkt.model.StoryCardVariant
import com.bingewise.mkt.model.WatchlistDetailDto
import com.bingewise.mkt.model.WatchlistDto as ApiWatchlistDto
import com.bingewise.mkt.model.WatchlistMediaItemDto as ApiMediaItem
import com.bingewise.mkt.ui.StoryCardComposeHost
import com.bingewise.mkt.ui.PipelineSection
import com.bingewise.mkt.ui.LemmySection
import com.bingewise.mkt.ui.RedditSection
import com.bingewise.mkt.ui.TmdbListsSection
import com.bingewise.mkt.ui.TmdbRecommendationsSection
import com.bingewise.mkt.ui.ListManagementSection
import com.bingewise.mkt.ui.WatchlistImagePreview
import com.bingewise.shared.domain.model.WatchlistDto as CardWatchlist
import com.bingewise.shared.domain.model.WatchlistMediaItemDto as CardMediaItem
import kotlinx.coroutines.launch

@Composable
fun MarketingStudioApp() {
    MaterialTheme {
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Text("Marketing Studio", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Text(
                "Generate story-card marketing images from public BingeWise watchlists, then post/schedule them to Pinterest, Instagram and TikTok via Buffer.",
                style = MaterialTheme.typography.bodyMedium
            )

            AppState()
        }
    }
}

@Composable
private fun AppState() {
    val scope = rememberCoroutineScope()
    val client = remember { platformHttpClient() }
    val api = remember { WatchlistApi(client) }
    val studioDb = remember { StudioDb() }
    val config = remember { StudioConfig(studioDb) }

    var query by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<ApiWatchlistDto>?>(null) }
    var searching by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    var detail by remember { mutableStateOf<WatchlistDetailDto?>(null) }
    var loadingDetail by remember { mutableStateOf(false) }

    var preset by remember { mutableStateOf(PlatformPreset.INSTAGRAM) }
    var variant by remember { mutableStateOf(StoryCardVariant.COLLAGE) }
    var storyRevision by remember { mutableStateOf(0) }
    var caption by remember { mutableStateOf("") }
    var linkUrl by remember { mutableStateOf("") }
    var scheduleAt by remember { mutableStateOf("") }
    var generated by remember { mutableStateOf<Map<PlatformPreset, ByteArray>>(emptyMap()) }
    var generationError by remember { mutableStateOf<String?>(null) }

    var token by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { token = config.bufferAccessToken() }
    var profiles by remember { mutableStateOf<List<BufferProfile>>(emptyList()) }
    var selectedProfiles by remember { mutableStateOf<Set<String>>(emptySet()) }
    var loadingProfiles by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf<String?>(null) }
    var scheduling by remember { mutableStateOf(false) }

    var appUsername by remember { mutableStateOf("sample") }
    var appPassword by remember { mutableStateOf("B@rca2131fcb") }
    var appToken by remember { mutableStateOf<String?>(null) }
    var publishName by remember { mutableStateOf("") }
    var publishPublic by remember { mutableStateOf(true) }
    var publishing by remember { mutableStateOf(false) }
    var publishStatus by remember { mutableStateOf<String?>(null) }

    var selectedSourceTab by remember {
        mutableStateOf(
            try {
                kotlinx.browser.window.localStorage.getItem("mkt_last_tab")?.toIntOrNull() ?: 0
            } catch (_: Throwable) { 0 }
        )
    }

    LaunchedEffect(selectedSourceTab) {
        try {
            kotlinx.browser.window.localStorage.setItem("mkt_last_tab", selectedSourceTab.toString())
        } catch (_: Throwable) {}
    }
    val sourceTabs = listOf("Bluesky", "TMDB Lists", "Recommendations", "Lemmy", "Reddit", "All Lists")

    var demoRun by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        if (demoRun) return@LaunchedEffect
        demoRun = true
        runCatching { api.searchPublic("oscars") }
            .onSuccess { list ->
                println("MKT demo: search found ${list.size} results")
                val first = list.firstOrNull()
                if (first == null) println("MKT demo: no results")
                else runCatching { api.detail(first.id) }
                    .onSuccess { d ->
                        println("MKT demo: detail '${d.watchlist.name}' ${d.items.size} items")
                        detail = d
                        generated = emptyMap()
                    }
                    .onFailure { println("MKT demo detail FAILED: ${it.message}") }
            }
            .onFailure { println("MKT demo search FAILED: ${it.message}") }
    }

    LaunchedEffect(Unit) {
        runCatching { api.login(appUsername.trim(), appPassword) }
            .onSuccess { r ->
                appToken = r.accessToken.takeIf { it.isNotBlank() }
                publishStatus = if (appToken != null)
                    "Logged in as ${r.user?.username ?: "?"} (token expires in ${r.expiresIn}s)"
                else "Login returned no access token"
            }
            .onFailure { publishStatus = "login failed: ${it.message}" }
    }

    LaunchedEffect(detail?.watchlist?.id) {
        if (publishName.isBlank()) detail?.let { publishName = it.watchlist.name }
    }

    TabRow(
        selectedTabIndex = selectedSourceTab,
        containerColor = MaterialTheme.colorScheme.surfaceVariant,
        contentColor = MaterialTheme.colorScheme.onSurfaceVariant,
        indicator = { tabPositions ->
            if (selectedSourceTab < tabPositions.size) {
                TabRowDefaults.SecondaryIndicator(
                    modifier = Modifier.tabIndicatorOffset(tabPositions[selectedSourceTab]),
                    color = MaterialTheme.colorScheme.primary
                )
            }
        }
    ) {
        sourceTabs.forEachIndexed { index, title ->
            Tab(
                selected = selectedSourceTab == index,
                onClick = { selectedSourceTab = index },
                text = { Text(title) }
            )
        }
    }

    when (selectedSourceTab) {
        0 -> PipelineSection(studioDb) { d ->
            detail = d
            generated = emptyMap()
            caption = caption.ifBlank {
                "My ${d.watchlist.name} watchlist \u2014 what are you adding tonight? \u23EB  #bingewise #watchnight"
            }
        }
        1 -> TmdbListsSection(studioDb) { watchlistId ->
            scope.launch {
                runCatching { WatchlistApi(client).detail(watchlistId) }
                    .onSuccess { d ->
                        detail = d
                        generated = emptyMap()
                    }
            }
        }
        2 -> TmdbRecommendationsSection(studioDb) { watchlistId ->
            scope.launch {
                runCatching { WatchlistApi(client).detail(watchlistId) }
                    .onSuccess { d ->
                        detail = d
                        generated = emptyMap()
                    }
            }
        }
        3 -> LemmySection(studioDb) { d ->
            detail = d
            generated = emptyMap()
            caption = caption.ifBlank {
                "My ${d.watchlist.name} watchlist \u2014 what are you adding tonight? \u23EB  #bingewise #watchnight"
            }
        }
        4 -> RedditSection()
        5 -> ListManagementSection(studioDb, client)
    }

    WatchlistSearchSection(query, { query = it }, searching) { q ->
        searching = true
        error = null
        scope.launch {
            runCatching { api.searchPublic(q) }
                .onSuccess { results = it }
                .onFailure { error = it.message ?: "search failed" }
            searching = false
        }
    }

    results?.let { list ->
        LazyColumn(Modifier.fillMaxWidth().height(if (list.size > 5) 260.dp else (56 * list.size + 8).dp)) {
            items(list) { wl ->
                Row(
                    Modifier.fillMaxWidth().padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Box(
                        Modifier.width(18.dp).height(18.dp).clip(RoundedCornerShape(4.dp))
                            .background(Color(parseCoverColor(wl.coverColor)))
                    )
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(wl.name, fontWeight = FontWeight.SemiBold)
                        Text("${wl.itemCount} items · id ${wl.id}", style = MaterialTheme.typography.bodySmall)
                    }
                    Button(onClick = {
                        loadingDetail = true
                        scope.launch {
                            runCatching { api.detail(wl.id) }
                                .onSuccess { d ->
                                    detail = d
                                    generated = emptyMap()
                                    caption = caption.ifBlank {
                                        "My ${d.watchlist.name} watchlist \u2014 what are you adding tonight? \u23EB  #bingewise #watchnight"
                                    }
                                }
                                .onFailure { error = it.message ?: "load failed" }
                            loadingDetail = false
                        }
                    }) { Text("Load") }
                }
            }
        }
    }

    if (loadingDetail) Row(verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(Modifier.width(22.dp).height(22.dp))
        Spacer(Modifier.width(8.dp))
        Text("Loading watchlist + posters…")
    }
    error?.let { Text(it, color = MaterialTheme.colorScheme.error) }

    detail?.let { d ->
        Card(Modifier.fillMaxWidth().padding(12.dp)) {
            Text(d.watchlist.name, style = MaterialTheme.typography.titleLarge)
            Text("${d.items.size} items · cover ${d.watchlist.coverColor}", style = MaterialTheme.typography.bodyMedium)
        }

        Text("Platform", style = MaterialTheme.typography.titleMedium)
        Row {
            PlatformPreset.entries.forEach {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = preset == it, onClick = { preset = it })
                    Text(it.label)
                }
                Spacer(Modifier.width(10.dp))
            }
        }
        Text(preset.hint, style = MaterialTheme.typography.bodySmall)

        Text("Variant", style = MaterialTheme.typography.titleMedium)
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            StoryCardVariant.entries.forEach { v ->
                if (variant == v) Button(onClick = { variant = v }) { Text(v.label) }
                else OutlinedButton(onClick = { variant = v }) { Text(v.label) }
            }
        }

        OutlinedTextField(caption, { caption = it }, label = { Text("Caption") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(linkUrl, { linkUrl = it }, label = { Text("Link URL (optional)") }, modifier = Modifier.fillMaxWidth())

        if (generationError != null) Text(generationError!!, color = MaterialTheme.colorScheme.error)

        // The "live" card IS the original WatchlistStoryCard composable, drawn
        // at its native 1080x1920 and captured once its posters resolve.
        val cardWatchlist = CardWatchlist(
            id = d.watchlist.id,
            name = d.watchlist.name,
            description = d.watchlist.description,
            itemCount = d.items.size,
            coverColor = d.watchlist.coverColor
        )
        val cardItems = d.items.map {
            CardMediaItem(id = it.id, title = it.title, posterPath = it.posterPath, backdropPath = it.backdropPath)
        }
        StoryCardComposeHost(
            watchlist = cardWatchlist,
            items = cardItems,
            variant = variant,
            revision = storyRevision,
            targetWidth = preset.width,
            targetHeight = preset.height,
            modifier = Modifier.width(300.dp),
            onCaptureStarted = {
                generated = emptyMap()
                generationError = null
            },
            onCaptureError = { generationError = it }
        ) { png ->
            generated = PlatformPreset.entries.associateWith { p -> 
                if (p == preset) png else resizeStoryPng(png, p.width, p.height)
            }
        }

        // The scaled 1080x1920 live card doesn't paint in Wasm, so show the
        // generated PNG for the currently selected platform preset instead.
        Text("Preview (${preset.label}, ${preset.width}x${preset.height})", style = MaterialTheme.typography.titleMedium)
        generated[preset]?.let { rendered ->
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                WatchlistImagePreview(
                    bytes = rendered,
                    modifier = Modifier.width(420.dp)
                )
            }
        }

        Button(onClick = { storyRevision++ }) { Text("Re-capture all presets") }

        Spacer(Modifier.height(8.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            PlatformPreset.entries.forEach { p ->
                val hasImage = generated[p] != null
Button(
                        onClick = {
                            val rawPng = generated[p]
                            if (rawPng != null) {
                                val sanitizedName = d.watchlist.name.replace(" ", "_")
                                downloadFileToBrowser("${sanitizedName}_${variant.name}_${p.label}.png", rawPng)
                            }
                        },
                        enabled = hasImage,
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("Download ${p.label}")
                    }
                }
            }

        HorizontalDivider()

        Text("Publish to app", style = MaterialTheme.typography.titleMedium)
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                appUsername, { appUsername = it },
                label = { Text("App username") },
                modifier = Modifier.weight(1f)
            )
            Spacer(Modifier.width(8.dp))
            OutlinedTextField(
                appPassword, { appPassword = it },
                label = { Text("App password") },
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.weight(1f)
            )
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Button(
                onClick = {
                    publishing = true
                    scope.launch {
                        runCatching { api.login(appUsername.trim(), appPassword) }
                            .onSuccess { r ->
                                appToken = r.accessToken.takeIf { it.isNotBlank() }
                                publishStatus = if (appToken != null)
                                    "Logged in as ${r.user?.username ?: "?"} (token expires in ${r.expiresIn}s)"
                                else "Login returned no access token"
                            }
                            .onFailure { publishStatus = "login failed: ${it.message}" }
                        publishing = false
                    }
                },
                enabled = !publishing
            ) { Text(if (appToken != null) "Re-login" else "Login") }
            if (appToken != null) {
                Spacer(Modifier.width(8.dp))
                Text("Authenticated ✓", style = MaterialTheme.typography.bodySmall)
            }
        }

        OutlinedTextField(
            publishName, { publishName = it },
            label = { Text("Watchlist name (created in app)") },
            modifier = Modifier.fillMaxWidth()
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(
                checked = publishPublic,
                onCheckedChange = { publishPublic = it }
            )
            Text("Public list (gets a shareable deep link)")
        }
        Button(
            onClick = {
                publishing = true
                publishStatus = null
                scope.launch {
                    val req = PublishWatchlistRequest(
                        name = publishName.trim(),
                        description = d.watchlist.description,
                        coverColor = d.watchlist.coverColor,
                        isPublic = publishPublic,
                        items = publishItemsFrom(d.items)
                    )
                    runCatching { api.publishWatchlist(appToken.orEmpty(), req) }
                        .onSuccess { res ->
                            publishStatus =
                                "Published ${res.addedItems} items (${res.skippedItems} dupes skipped)\n${res.deepLink}"
                            linkUrl = res.deepLink
                            caption =
                                "My ${res.watchlist.name} watchlist \u2014 what are you adding tonight? \u23EB  #bingewise #watchnight  ${res.deepLink}"
                        }
                        .onFailure { publishStatus = "publish failed: ${it.message}" }
                    publishing = false
                }
            },
            enabled = appToken != null && publishName.isNotBlank() && d.items.isNotEmpty() && !publishing
        ) { Text(if (publishing) "Publishing…" else "Publish to app") }
        publishStatus?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
    }

    HorizontalDivider()

    Text("Buffer", style = MaterialTheme.typography.titleMedium)
    if (token.isBlank()) {
        Text(
            "Buffer access token missing — add buffer.apiKey to local.properties.",
            style = MaterialTheme.typography.bodySmall
        )
    }
    Button(
        onClick = {
            loadingProfiles = true
            scope.launch {
                runCatching { BufferApi(client, token).profiles() }
                    .onSuccess { profiles = it }
                    .onFailure { status = "profiles: ${it.message}" }
                loadingProfiles = false
            }
        },
        enabled = token.isNotBlank()
    ) { Text("Load profiles") }
    if (loadingProfiles) CircularProgressIndicator(Modifier.width(22.dp).height(22.dp))

    profiles.forEach { p ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(
                checked = p.id in selectedProfiles,
                onCheckedChange = { on ->
                    selectedProfiles = if (on) selectedProfiles + p.id else selectedProfiles - p.id
                }
            )
            Text("${p.service} — @${p.formattedUsername}")
        }
    }

    OutlinedTextField(
        scheduleAt,
        { scheduleAt = it },
        label = { Text("Schedule at ISO-8601 (optional, blank = queue now)") },
        modifier = Modifier.fillMaxWidth()
    )

    Button(
        onClick = {
            scheduling = true
            status = null
            scope.launch {
                val buf = BufferApi(client, token)
                val uploader = CloudinaryApi(
                    client,
                    config.cloudinaryCloudName(),
                    config.cloudinaryApiKey(),
                    config.cloudinaryApiSecret()
                )
                val sb = StringBuilder()
                if (!uploader.isConfigured) {
                    sb.append("Cloudinary not configured — add cloudinary.* to local.properties\n")
                }
                for (p in profiles.filter { it.id in selectedProfiles }) {
                    if (!uploader.isConfigured) break
                    val image = generated[presetForService(p.service)] ?: generated.values.firstOrNull()
                    if (image == null) { sb.append("${p.service}: no image yet\n"); continue }
                    val upload = runCatching { uploader.uploadPng(image) }
                    val url = upload.getOrNull()
                    if (url == null) {
                        sb.append("${p.service}: upload failed (${upload.exceptionOrNull()?.message})\n")
                        continue
                    }
                    val body = buf.schedule(
                        profileId = p.id,
                        text = caption,
                        mediaUrls = listOf(url),
                        scheduledAtIso = scheduleAt.takeIf { it.isNotBlank() },
                        linkUrl = linkUrl.takeIf { it.isNotBlank() }
                    )
                    sb.append("${p.service}: ${if (body.success) "queued ✓" else "failed (${body.message ?: body.code})"}\n")
                }
                status = sb.toString().ifBlank { "no profiles selected" }
                scheduling = false
            }
        },
        enabled = token.isNotBlank() && selectedProfiles.isNotEmpty() && generated.isNotEmpty()
    ) {
        Text(if (scheduling) "Scheduling…" else "Queue to selected profiles")
    }
    if (scheduling) CircularProgressIndicator(Modifier.width(22.dp).height(22.dp))
    status?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
}

private fun presetForService(service: String): PlatformPreset =
    PlatformPreset.entries.find { it.bufferService == service.lowercase() } ?: PlatformPreset.INSTAGRAM

private fun publishItemsFrom(items: List<ApiMediaItem>): List<AddWatchlistItemRequest> {
    val seen = mutableSetOf<Pair<Int, String>>()
    return items.mapIndexedNotNull { index, item ->
        val key = item.tmdbId to item.mediaType
        if (!seen.add(key)) null
        else AddWatchlistItemRequest(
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
}

@Composable
private fun WatchlistSearchSection(
    query: String,
    onQuery: (String) -> Unit,
    searching: Boolean,
    onSearch: (String) -> Unit
) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        OutlinedTextField(query, onQuery, label = { Text("Search watchlists (public)") }, modifier = Modifier.weight(1f))
        Spacer(Modifier.width(10.dp))
        Button(onClick = { onSearch(query) }, enabled = query.isNotBlank() && !searching) {
            if (searching) CircularProgressIndicator(Modifier.width(16.dp).height(16.dp)) else Text("Search")
        } 
    }
}
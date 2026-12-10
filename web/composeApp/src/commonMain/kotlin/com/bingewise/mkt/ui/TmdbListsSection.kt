package com.bingewise.mkt.ui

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
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.MediaRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.util.epochMillis
import com.bingewise.mkt.source.TmdbApi
import com.bingewise.mkt.source.TmdbTitle
import kotlinx.coroutines.launch
import kotlin.math.round

/** Descriptor for a browsable TMDB list source. */
private data class TmdbListSource(
    val label: String,
    val description: String,
    val fetch: suspend TmdbApi.(page: Int) -> com.bingewise.mkt.source.TmdbSearchResponse
)

private val tmdbListSources = listOf(
    TmdbListSource("Popular Movies", "Movies ordered by popularity") { moviePopularPaged(it) },
    TmdbListSource("Top Rated Movies", "Movies ordered by rating") { movieTopRatedPaged(it) },
    TmdbListSource("Now Playing", "Currently in theaters") { movieNowPlayingPaged(it) },
    TmdbListSource("Upcoming", "Coming soon to theaters") { movieUpcomingPaged(it) },
    TmdbListSource("Trending Movies (week)", "Trending this week") { trendingPaged("movie", "week", it) },
    TmdbListSource("Popular TV", "TV shows ordered by popularity") { tvPopularPaged(it) },
    TmdbListSource("Top Rated TV", "TV shows ordered by rating") { tvTopRatedPaged(it) },
    TmdbListSource("Trending TV (week)", "Trending TV this week") { trendingPaged("tv", "week", it) },
)

private val tmdbGenreMap = mapOf(
    "Action" to 28, "Adventure" to 12, "Animation" to 16, "Comedy" to 35,
    "Crime" to 80, "Documentary" to 99, "Drama" to 18, "Family" to 10751,
    "Fantasy" to 14, "Horror" to 27, "Music" to 10402, "Mystery" to 9648,
    "Romance" to 10749, "Science Fiction" to 878, "Thriller" to 53, "War" to 10752, "Western" to 37
)

private data class TmdbCollectionPreset(val name: String, val id: Int)

private val tmdbCollectionPresets = listOf(
    TmdbCollectionPreset("Marvel Cinematic Universe", 86311),
    TmdbCollectionPreset("Star Wars", 10),
    TmdbCollectionPreset("The Lord of the Rings", 119),
    TmdbCollectionPreset("Harry Potter", 1241),
    TmdbCollectionPreset("Spider-Man (Sony)", 382512),
    TmdbCollectionPreset("X-Men", 37165),
    TmdbCollectionPreset("Batman (Nolan)", 466508),
    TmdbCollectionPreset("Batman (DCU)", 1077023),
    TmdbCollectionPreset("Superman (DCU)", 1077022),
    TmdbCollectionPreset("Wizarding World", 322580),
    TmdbCollectionPreset("Jurassic Park", 342772),
    TmdbCollectionPreset("Fast & Furious", 9485),
    TmdbCollectionPreset("Mission: Impossible", 82346),
    TmdbCollectionPreset("Pixar", 1029),
    TmdbCollectionPreset("Disney Animation", 386831),
    TmdbCollectionPreset("Alien", 8091),
    TmdbCollectionPreset("Predator", 36654),
    TmdbCollectionPreset("Terminator", 528),
    TmdbCollectionPreset("Die Hard", 356037),
    TmdbCollectionPreset("Indiana Jones", 196),
    TmdbCollectionPreset("Back to the Future", 644),
    TmdbCollectionPreset("James Bond (Daniel Craig)", 611502),
    TmdbCollectionPreset("Mission: Impossible (1-7)", 55640),
    TmdbCollectionPreset("The Hunger Games", 12469),
    TmdbCollectionPreset("Divergent", 136754),
    TmdbCollectionPreset("The Twilight Saga", 9891),
    TmdbCollectionPreset("Pirates of the Caribbean", 295904),
    TmdbCollectionPreset("How to Train Your Dragon", 11565),
    TmdbCollectionPreset("The Hunger Games", 12469),
    TmdbCollectionPreset("Rocky / Creed", 269149),
    TmdbCollectionPreset("John Wick", 400930),
    TmdbCollectionPreset("Despicable Me / Minions", 215163),
    TmdbCollectionPreset("Transformers", 87067),
    TmdbCollectionPreset("The Conjuring Universe", 637749),
)

/**
 * TMDB Lists section: browse curated TMDB lists, public list IDs, and collections
 * with pagination. Select items and build a local watchlist.
 */
@Composable
fun TmdbListsSection(
    db: StudioDb,
    onWatchlistCreated: (Long) -> Unit = {}
) {
    val scope = rememberCoroutineScope()
    val client = remember { platformHttpClient() }
    val config = remember { StudioConfig(db) }

    var apiKey by remember { mutableStateOf("") }
    var viaProxy by remember { mutableStateOf(false) }

    // List source state
    var sourceMenuExpanded by remember { mutableStateOf(false) }
    var selectedSourceIndex by remember { mutableStateOf(0) }
    var customListId by remember { mutableStateOf("") }
    var selectedCollection by remember { mutableStateOf<TmdbCollectionPreset?>(null) }
    var useCustomList by remember { mutableStateOf(false) }
    var useCollection by remember { mutableStateOf(false) }
    var collectionMenuExpanded by remember { mutableStateOf(false) }

    // Pagination state
    var currentPage by remember { mutableStateOf(1) }
    var totalPages by remember { mutableStateOf(1) }
    var totalResults by remember { mutableStateOf(0) }

    // Results state
    var results by remember { mutableStateOf<List<TmdbTitle>>(emptyList()) }
    var selectedIds by remember { mutableStateOf(setOf<Int>()) }
    var listName by remember { mutableStateOf("") }

    // Loading state
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var savedMessage by remember { mutableStateOf<String?>(null) }

    fun tmdb(): TmdbApi? {
        if (apiKey.isBlank()) return null
        return TmdbApi(client, apiKey, viaProxy)
    }

    fun loadPage(page: Int) {
        val api = tmdb() ?: return
        loading = true
        error = null
        scope.launch {
            runCatching {
                val resp: com.bingewise.mkt.source.TmdbSearchResponse = when {
                    useCustomList -> {
                        val id = customListId.toIntOrNull() ?: throw IllegalArgumentException("List ID must be a number")
                        val list = api.getList(id, page)
                        com.bingewise.mkt.source.TmdbSearchResponse(
                            page = list.page,
                            results = list.results,
                            totalPages = list.totalPages,
                            totalResults = list.totalResults
                        )
                    }
                    useCollection -> {
                        val id = selectedCollection?.id ?: throw IllegalArgumentException("Select a collection")
                        val coll = api.getCollection(id)
                        // Collections return parts as a flat list, not paginated — slice manually
                        val start = (page - 1) * 20
                        val pageResults = coll.parts.drop(start).take(20)
                        com.bingewise.mkt.source.TmdbSearchResponse(
                            page = page,
                            results = pageResults,
                            totalPages = (coll.parts.size + 19) / 20,
                            totalResults = coll.parts.size
                        )
                    }
                    else -> {
                        val src = tmdbListSources[selectedSourceIndex]
                        src.fetch(api, page)
                    }
                }
                results = resp.results
                currentPage = resp.page
                totalPages = resp.totalPages
                totalResults = resp.totalResults
                if (listName.isBlank()) {
                    listName = when {
                        useCustomList -> "TMDB List #${customListId}"
                        useCollection -> selectedCollection?.name ?: "TMDB Collection"
                        else -> tmdbListSources[selectedSourceIndex].label
                    }
                }
            }.onFailure { error = "Failed to load: ${it.message}" }
            loading = false
        }
    }

    LaunchedEffect(Unit) {
        apiKey = config.tmdbApiKey()
        viaProxy = config.viaDevProxy()
    }

    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("TMDB Lists", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "Browse TMDB's curated lists, public user lists, and collections. " +
                    "Select items and build a watchlist.",
                style = MaterialTheme.typography.bodySmall
            )

            // Source selector
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.weight(1f)) {
                    OutlinedButton(
                        onClick = { sourceMenuExpanded = true },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(Modifier.fillMaxWidth()) {
                            Text("Source", style = MaterialTheme.typography.labelSmall)
                            Text(
                                when {
                                    useCustomList -> "Custom List #${customListId.ifBlank { "…" }}"
                                    useCollection -> selectedCollection?.name ?: "Collection…"
                                    else -> tmdbListSources[selectedSourceIndex].label
                                },
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                    DropdownMenu(
                        expanded = sourceMenuExpanded,
                        onDismissRequest = { sourceMenuExpanded = false }
                    ) {
                        tmdbListSources.forEachIndexed { index, src ->
                            DropdownMenuItem(
                                text = {
                                    Column {
                                        Text(src.label)
                                        Text(src.description, style = MaterialTheme.typography.bodySmall)
                                    }
                                },
                                onClick = {
                                    selectedSourceIndex = index
                                    useCustomList = false
                                    useCollection = false
                                    sourceMenuExpanded = false
                                    currentPage = 1
                                    results = emptyList()
                                    selectedIds = emptySet()
                                }
                            )
                        }
                        DropdownMenuItem(
                            text = {
                                Column {
                                    Text("Custom TMDB List…")
                                    Text("Enter a public list ID below", style = MaterialTheme.typography.bodySmall)
                                }
                            },
                            onClick = {
                                useCustomList = true
                                useCollection = false
                                sourceMenuExpanded = false
                                results = emptyList()
                                selectedIds = emptySet()
                            }
                        )
                        DropdownMenuItem(
                            text = {
                                Column {
                                    Text("Collection…")
                                    Text("Choose from popular franchises", style = MaterialTheme.typography.bodySmall)
                                }
                            },
                            onClick = {
                                useCollection = true
                                useCustomList = false
                                sourceMenuExpanded = false
                                collectionMenuExpanded = true
                                results = emptyList()
                                selectedIds = emptySet()
                            }
                        )
                    }
                }
            }

            // Custom list / collection input
            if (useCustomList) {
                OutlinedTextField(
                    customListId, { customListId = it },
                    label = { Text("TMDB List ID (e.g. 8209876)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
            }
            if (useCollection) {
                Box {
                    OutlinedButton(
                        onClick = { collectionMenuExpanded = true },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(Modifier.fillMaxWidth()) {
                            Text("Collection", style = MaterialTheme.typography.labelSmall)
                            Text(selectedCollection?.name ?: "Choose a collection…", maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    DropdownMenu(
                        expanded = collectionMenuExpanded,
                        onDismissRequest = { collectionMenuExpanded = false }
                    ) {
                        tmdbCollectionPresets.forEach { preset ->
                            DropdownMenuItem(
                                text = { Text(preset.name) },
                                onClick = {
                                    selectedCollection = preset
                                    collectionMenuExpanded = false
                                    results = emptyList()
                                    selectedIds = emptySet()
                                }
                            )
                        }
                    }
                }
            }

            // Load button
            Button(
                onClick = { loadPage(1); selectedIds = emptySet() },
                enabled = !loading && !saving && apiKey.isNotBlank() &&
                    (useCustomList && customListId.isNotBlank() ||
                     useCollection && selectedCollection != null ||
                     !useCustomList && !useCollection)
            ) {
                if (loading) CircularProgressIndicator(Modifier.size(18.dp)) else Text("Load list")
            }

            if (apiKey.isBlank()) {
                Text("TMDB API key not configured.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }

            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }

            // Pagination + results
            if (results.isNotEmpty()) {
                HorizontalDivider()

                // Pagination controls
                Row(
                    Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    OutlinedButton(
                        onClick = { loadPage(currentPage - 1) },
                        enabled = currentPage > 1 && !loading
                    ) { Text("Back") }

                    Text(
                        "Page $currentPage / $totalPages · $totalResults total",
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.Medium
                    )

                    OutlinedButton(
                        onClick = { loadPage(currentPage + 1) },
                        enabled = currentPage < totalPages && !loading
                    ) { Text("Next") }
                }

                // Selection controls
                Row(
                    Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedButton(
                        onClick = { selectedIds = results.map { it.id }.toSet() },
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.primary)
                    ) { Text("Select all (${results.size})") }

                    OutlinedButton(
                        onClick = { selectedIds = emptySet() },
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                    ) { Text("Clear") }

                    Spacer(Modifier.weight(1f))

                    Text(
                        "${selectedIds.size} selected",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.SemiBold
                    )
                }

                // Results list
                results.forEach { title ->
                    val isSelected = title.id in selectedIds
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable {
                                selectedIds = if (isSelected) selectedIds - title.id else selectedIds + title.id
                            }
                            .padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = isSelected,
                            onCheckedChange = { checked ->
                                selectedIds = if (checked) selectedIds + title.id else selectedIds - title.id
                            }
                        )
                        Column(Modifier.weight(1f).padding(start = 4.dp)) {
                            Text(
                                title.displayTitle(),
                                fontWeight = FontWeight.Medium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text(
                                buildString {
                                    title.year()?.let { append("$it · ") }
                                    title.inferredType().let { append(it) }
                                    title.voteAverage?.let { append(" · TMDB ${round(it * 10) / 10.0}") }
                                },
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }

                // Build watchlist from selection
                if (selectedIds.isNotEmpty()) {
                    HorizontalDivider()
                    OutlinedTextField(
                        listName, { listName = it },
                        label = { Text("Watchlist name") }, singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                    Button(
                        onClick = {
                            saving = true
                            savedMessage = null
                            scope.launch {
                                runCatching {
                                    val selected = results.filter { it.id in selectedIds }
                                    val mediaRows = selected.map { hit ->
                                        MediaRepo(db).upsert(hit.toMedia())
                                    }
                                    val watchlistId = WatchlistRepo(db).create(
                                        name = listName.ifBlank { "TMDB Selection" },
                                        description = "TMDB list · ${selected.size} items",
                                        coverColor = "#0EA5E9",
                                        isPublic = true,
                                        sourceKind = "tmdb",
                                        sourcePostId = null,
                                        sourceParams = """{"source":"tmdb-list","ids":${selectedIds}}""",
                                        orderingBy = "tmdb-list",
                                        items = mediaRows.mapIndexed { index, m ->
                                            LocalWatchlistItem(
                                                watchlistId = 0,
                                                rank = index + 1,
                                                tmdbId = m.tmdbId,
                                                mediaType = m.mediaType,
                                                title = m.title,
                                                posterPath = m.posterPath,
                                                backdropPath = m.backdropPath,
                                                overview = m.overview,
                                                releaseYear = m.releaseYear,
                                                addedAt = epochMillis()
                                            )
                                        }
                                    )
                                    savedMessage = "Created watchlist '${listName.ifBlank { "TMDB Selection" }}' with ${selected.size} items (id $watchlistId)"
                                    onWatchlistCreated(watchlistId)
                                }.onFailure { savedMessage = "Failed to create watchlist: ${it.message}" }
                                saving = false
                            }
                        },
                        enabled = !saving && listName.isNotBlank()
                    ) {
                        if (saving) CircularProgressIndicator(Modifier.size(18.dp))
                        else Text("Build watchlist (${selectedIds.size} items)")
                    }
                    savedMessage?.let {
                        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                    }
                }
            }
        }
    }
}

private fun TmdbTitle.toMedia(): LocalMedia = LocalMedia(
    tmdbId = id,
    mediaType = inferredType(),
    title = displayTitle(),
    overview = overview,
    posterPath = posterPath,
    backdropPath = backdropPath,
    releaseYear = year(),
    releaseDate = airDate(),
    genreIds = genreIds.takeIf { it.isNotEmpty() }?.joinToString(","),
    voteAverage = voteAverage,
    voteCount = voteCount,
    popularity = popularity,
    originalLanguage = originalLanguage,
    resolutionConfidence = 1.0,
    reviewState = "auto",
    resolvedAt = epochMillis()
)

package com.bingewise.mkt.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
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
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlin.math.round

/**
 * TMDB Recommendations section: search for seed titles, pick them,
 * then fetch TMDB /recommendations for each to discover similar content.
 */
@Composable
fun TmdbRecommendationsSection(
    db: StudioDb,
    onWatchlistCreated: (Long) -> Unit
) {
    val scope = rememberCoroutineScope()
    val client = remember { platformHttpClient() }
    val config = remember(db) { StudioConfig(db) }

    var tmdbKeyValue by remember { mutableStateOf("") }
    var viaDevProxy by remember { mutableStateOf(true) }

    // Seed search state
    var seedQuery by remember { mutableStateOf("") }
    var seedSearchResults by remember { mutableStateOf<List<TmdbTitle>>(emptyList()) }
    var seedSearching by remember { mutableStateOf(false) }
    var seedSelected by remember { mutableStateOf(setOf<Int>()) } // indices into seedSearchResults

    // Recommendations state
    var recResults by remember { mutableStateOf<List<TmdbTitle>>(emptyList()) }
    var recLoading by remember { mutableStateOf(false) }
    var recError by remember { mutableStateOf<String?>(null) }
    var selectedIndices by remember { mutableStateOf(setOf<Int>()) }

    // Watchlist creation state
    var watchlistName by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }
    var savedMessage by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        tmdbKeyValue = config.tmdbApiKey()
        viaDevProxy = config.viaDevProxy()
    }

    fun tmdb(): TmdbApi? {
        if (tmdbKeyValue.isBlank()) return null
        return TmdbApi(client, tmdbKeyValue, viaDevProxy)
    }

    Card(Modifier.fillMaxWidth().padding(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("TMDB Recommendations", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "Search for movies or shows you like, pick 1–5 seed titles, then get TMDB's recommendations.",
                style = MaterialTheme.typography.bodySmall
            )

            if (tmdbKeyValue.isBlank()) {
                Text(
                    "TMDB API key not configured.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error
                )
            }

            // ── Seed search ───────────────────────────────────────────────────
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    seedQuery, { seedQuery = it },
                    label = { Text("Search for a title") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
                Button(
                    onClick = {
                        val api = tmdb() ?: return@Button
                        seedSearching = true
                        recError = null
                        scope.launch {
                            runCatching {
                                val movies = api.searchMovie(seedQuery)
                                val tv = api.searchTv(seedQuery)
                                seedSearchResults = (movies + tv).sortedByDescending { it.popularity ?: 0.0 }.take(20)
                            }.onFailure { recError = "Search failed: ${it.message}" }
                            seedSearching = false
                        }
                    },
                    enabled = seedQuery.isNotBlank() && !seedSearching && !recLoading
                ) {
                    if (seedSearching) CircularProgressIndicator(Modifier.size(18.dp))
                    else Text("Search")
                }
            }

            // ── Seed selection ────────────────────────────────────────────────
            if (seedSearchResults.isNotEmpty()) {
                Text(
                    "Pick seed titles (${seedSelected.size} selected):",
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold
                )

                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    OutlinedButton(onClick = { seedSelected = seedSearchResults.indices.toSet() }) { Text("All") }
                    OutlinedButton(onClick = { seedSelected = emptySet() }) { Text("Clear") }
                    Spacer(Modifier.weight(1f))
                    if (seedSelected.size >= 1) {
                        Button(
                            onClick = {
                                val api = tmdb() ?: return@Button
                                recLoading = true
                                recError = null
                                recResults = emptyList()
                                selectedIndices = emptySet()
                                scope.launch {
                                    runCatching {
                                        val seeds = seedSelected.map { seedSearchResults[it] }
                                        val allRecs = coroutineScope {
                                            seeds.map { seed ->
                                                async {
                                                    val recs = when (seed.inferredType()) {
                                                        "tv" -> api.tvRecommendations(seed.id)
                                                        else -> api.movieRecommendations(seed.id)
                                                    }
                                                    recs
                                                }
                                            }.awaitAll().flatten()
                                        }
                                        // Dedupe by TMDB id, exclude seeds
                                        val seedIds = seeds.map { it.id }.toSet()
                                        val deduped = allRecs
                                            .filter { it.id !in seedIds }
                                            .distinctBy { it.id }
                                            .sortedByDescending { it.voteCount ?: 0 }
                                        recResults = deduped
                                    }.onFailure { recError = "Recommendations failed: ${it.message}" }
                                    recLoading = false
                                }
                            },
                            enabled = seedSelected.size >= 1 && !recLoading
                        ) {
                            Text("Get recommendations for ${seedSelected.size} seed${if (seedSelected.size > 1) "s" else ""}")
                        }
                    }
                }

                seedSearchResults.forEachIndexed { index, title ->
                    val isSel = index in seedSelected
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable { seedSelected = if (isSel) seedSelected - index else seedSelected + index }
                            .padding(vertical = 2.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = isSel,
                            onCheckedChange = { checked ->
                                seedSelected = if (checked) seedSelected + index else seedSelected - index
                            }
                        )
                        Column(Modifier.weight(1f).padding(start = 4.dp)) {
                            Text(title.displayTitle(), style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(
                                buildString {
                                    title.year()?.let { append("$it · ") }
                                    append(title.inferredType())
                                    title.voteAverage?.let { append(" · TMDB ${round(it * 10) / 10.0}") }
                                },
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
            }

            // ── Loading / error ───────────────────────────────────────────────
            if (recLoading) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(16.dp))
                    Spacer(Modifier.width(8.dp))
                    Text("Fetching recommendations…", style = MaterialTheme.typography.bodySmall)
                }
            }
            recError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }

            // ── Recommendation results ────────────────────────────────────────
            if (recResults.isNotEmpty()) {
                HorizontalDivider()
                Text(
                    "${recResults.size} recommendations",
                    style = MaterialTheme.typography.bodySmall,
                    fontWeight = FontWeight.Medium
                )

                // Selection controls
                Row(
                    Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedButton(
                        onClick = { selectedIndices = recResults.indices.toSet() },
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.primary)
                    ) { Text("Select all") }

                    OutlinedButton(
                        onClick = { selectedIndices = emptySet() },
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                    ) { Text("Clear") }

                    Spacer(Modifier.weight(1f))

                    Text(
                        "${selectedIndices.size} selected",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.SemiBold
                    )
                }

                // Result items
                recResults.forEachIndexed { index, title ->
                    val isSelected = index in selectedIndices
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable {
                                selectedIndices = if (isSelected) selectedIndices - index else selectedIndices + index
                            }
                            .padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = isSelected,
                            onCheckedChange = { checked ->
                                selectedIndices = if (checked) selectedIndices + index else selectedIndices - index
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
                                    append(title.inferredType())
                                    title.voteAverage?.let { append(" · TMDB ${round(it * 10) / 10.0}") }
                                },
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }

                // Build watchlist
                if (selectedIndices.isNotEmpty()) {
                    HorizontalDivider()
                    OutlinedTextField(
                        watchlistName, { watchlistName = it },
                        label = { Text("Watchlist name") }, singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                    Button(
                        onClick = {
                            saving = true
                            savedMessage = null
                            scope.launch {
                                runCatching {
                                    val selected = selectedIndices.map { recResults[it] }
                                    val mediaRows = selected.map { it.toMedia() }
                                    val finalName = watchlistName.ifBlank { "TMDB Recommendations" }
                                    val watchlistId = WatchlistRepo(db).create(
                                        name = finalName,
                                        description = "TMDB recommendations · ${selected.size} items",
                                        coverColor = "#7C3AED",
                                        isPublic = true,
                                        sourceKind = "tmdb",
                                        sourcePostId = null,
                                        sourceParams = """{"source":"tmdb_recommendations","seeds":${seedSelected.map { seedSearchResults[it].id }}}""",
                                        orderingBy = "recommendations",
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
                                    savedMessage = "Created '$finalName' with ${selected.size} items (id $watchlistId)"
                                    onWatchlistCreated(watchlistId)
                                }.onFailure { savedMessage = "Failed: ${it.message}" }
                                saving = false
                            }
                        },
                        enabled = !saving && watchlistName.isNotBlank()
                    ) {
                        if (saving) CircularProgressIndicator(Modifier.size(18.dp))
                        else Text("Build watchlist (${selectedIndices.size} items)")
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

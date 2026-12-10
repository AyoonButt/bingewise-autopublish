package com.bingewise.mkt.pipeline

import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.MediaRepo
import com.bingewise.mkt.local.db.SourceRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.db.WatchlistRepo
import com.bingewise.mkt.local.db.cleanWatchlistTitle
import com.bingewise.mkt.local.model.LocalMedia
import com.bingewise.mkt.local.model.LocalWatchlistItem
import com.bingewise.mkt.local.model.SourceListItem
import com.bingewise.mkt.local.model.SourcePost
import com.bingewise.mkt.local.util.epochMillis
import com.bingewise.mkt.source.BlueskySessionApi
import com.bingewise.mkt.source.BlueskyApi
import com.bingewise.mkt.source.SourceProviderFactory
import com.bingewise.mkt.source.BlueskySourceProvider
import com.bingewise.mkt.source.LemmyApi
import com.bingewise.mkt.source.TmdbApi
import com.bingewise.mkt.source.TmdbTitle
import io.ktor.client.HttpClient
import kotlin.math.round

private fun round2(x: Double): String = (round(x * 100) / 100).toString()

/** Step 4: Minimum TMDB resolution confidence — candidates below this are rejected entirely. */
private const val MIN_RESOLUTION_CONFIDENCE = 0.50

/** Step 5: Maximum allowed duplicate TMDB entries per watchlist (deduplication). */
private const val MAX_DUPLICATES_PER_TITLE = 1

/**
 * Orchestrates one ingest round: fetch community posts -> gate by list_confidence ->
 * parse into items -> resolve against TMDB -> materialize a watchlist.
 * See `watchlist_pipeline_plan.md`: Sources also TL (stage 0.1/0.2, /1.0).
 */
class PipelineService(
    private val db: StudioDb,
    private val client: HttpClient = sharedHttpClient()
) {

    private val lemmyParser = LemmyListParser()
    private val config = StudioConfig(db)
    private val sources = SourceRepo(db)
    private val media = MediaRepo(db)
    private val watchlists = WatchlistRepo(db)

    suspend fun runCommunityPipeline(
        instance: String,
        community: String,
        preferredSourcePostId: Long? = null,
        sourceKind: String = "bluesky",
        fallbackQueries: List<String> = emptyList()
    ): PipelineReport {
        val warnings = mutableListOf<String>()
        val proxy = config.viaDevProxy()
        val accessJwt = if (sourceKind == "bluesky") {
            authenticateBluesky(proxy, warnings)
        } else {
            ""
        }
        if (sourceKind == "bluesky" && accessJwt.isBlank()) {
            return PipelineReport(
                sourcePostId = null,
                fetchedCount = 0,
                passedGateCount = 0,
                watchlistId = null,
                watchlistName = null,
                resolvedCount = 0,
                pendingCount = 0,
                warnings = warnings
            )
        }
        val listParser: MediaListParser = if (sourceKind == "bluesky") BlueskyListParser() else lemmyParser
        val provider = SourceProviderFactory.of(sourceKind, client, proxy, accessJwt)
        val views = try {
            provider.fetchTopPosts(
                instance,
                community,
                fallbackQueries = fallbackQueries
            )
        } catch (t: Throwable) {
            return PipelineReport(
                sourcePostId = null,
                fetchedCount = 0,
                passedGateCount = 0,
                watchlistId = null,
                watchlistName = null,
                resolvedCount = 0,
                pendingCount = 0,
                warnings = listOf(
                    "Fetch failed for $sourceKind $community@$instance: ${t.message ?: t::class.simpleName} " +
                        "(likely browser CORS — needs a dev-server sidecar/proxy)"
                )
            )
        }

        // Track pagination info from Bluesky provider
        val blueskyProvider = provider as? BlueskySourceProvider
        val pagesFetched = blueskyProvider?.lastPagesFetched ?: 0
        val queriesTried = blueskyProvider?.lastQueriesTried ?: 0
        val postsEvaluated = blueskyProvider?.lastPostsEvaluated ?: views.size

        if (views.isEmpty()) {
            warnings += "No posts returned for $community@$instance."
        }

        var passedGate = 0
        var filteredByQuality = 0
        val ingestedPosts = views.mapNotNull { view ->
            // Step 1+2: Pre-ingestion content classifier + multi-signal validation
            val quality = PostQualityFilter.evaluate(
                title = view.title,
                body = view.body,
                community = view.community,
                score = view.score
            )
            if (!quality.passed) {
                filteredByQuality++
                return@mapNotNull null
            }

            val parsed = listParser.parseList(view.body ?: view.title, view.title)
            val confidence = listParser.computeListConfidence(
                view.title, view.body, parsed.size, view.score
            )
            if (confidence >= LemmyListParser.GATE) passedGate++

            val post = SourcePost(
                instance = view.instance,
                lemmyPostId = sourceKey(view.sourceId),
                author = view.author,
                community = view.community,
                permalink = view.permalink,
                title = view.title,
                body = view.body,
                url = view.url,
                score = view.score,
                numComments = view.numComments,
                createdUtc = 0,
                listConfidence = confidence,
                fetchedAt = epochMillis(),
                rawJson = view.rawJson,
                sourceKind = sourceKind
            )
            post to parsed.map { pick ->
                SourceListItem(
                    lemmyPostId = 0,
                    rank = pick.rank,
                    rawText = pick.rawText,
                    titleCandidate = pick.titleCandidate,
                    parsedMediaType = pick.parsedMediaType,
                    confidence = pick.confidence,
                    reviewState = "pending"
                )
            }
        }
        val storedPosts = sources.ingest(ingestedPosts)

        if (filteredByQuality > 0) {
            warnings += "$filteredByQuality posts filtered by content classifier (non-media content)."
        }

        if (passedGate == 0) {
            warnings += "No post cleared the list_confidence gate (${LemmyListParser.GATE}) for " +
                "$community@$instance."
        }

        val gatePassing = storedPosts.filter { it.listConfidence >= LemmyListParser.GATE }
        val preferred = preferredSourcePostId?.let { id -> gatePassing.firstOrNull { it.id == id } }

        if (gatePassing.isEmpty()) {
            config.touchIngestRun()
            return PipelineReport(
                sourcePostId = null,
                fetchedCount = views.size,
                passedGateCount = 0,
                watchlistId = null,
                watchlistName = null,
                resolvedCount = 0,
                pendingCount = 0,
                warnings = warnings,
                pagesFetched = pagesFetched,
                queriesTried = queriesTried,
                postsEvaluated = postsEvaluated
            )
        }

        val tmdbKey = config.tmdbApiKey()
        val createdIds = mutableListOf<Long>()
        val createdNames = mutableListOf<String>()
        var totalResolved = 0
        var totalPending = 0

        for (post in gatePassing) {
            val items = sources.itemsFor(post.id)
            val outcome = resolveAndBuild(items, tmdbKey, proxy, warnings)

            val hasRankedItems = items.any { it.rank > 0 }
            val orderingStyle = if (hasRankedItems) "ranked" else "unordered"

            val wlId = watchlists.create(
                name = post.title,
                description = "From ${post.title} (${post.community}@${post.instance}) — confidence " + round2(post.listConfidence),
                coverColor = pipelineCoverColor(post),
                isPublic = true,
                sourceKind = sourceKind,
                sourcePostId = post.id,
                sourceParams = """{"type":"$sourceKind","author":"${post.author}","community":"${post.community}","permalink":"${post.permalink}","ordering":"$orderingStyle"}""",
                orderingBy = orderingStyle,
                items = outcome.items,
                unresolvedItems = outcome.unresolvedItems
            )
            createdIds += wlId
            createdNames += post.title
            totalResolved += outcome.resolved
            totalPending += outcome.pending
        }

        config.touchIngestRun()

        return PipelineReport(
            sourcePostId = preferred?.id ?: gatePassing.first().id,
            fetchedCount = views.size,
            passedGateCount = passedGate,
            watchlistId = createdIds.firstOrNull(),
            watchlistName = createdNames.firstOrNull(),
            resolvedCount = totalResolved,
            pendingCount = totalPending,
            warnings = warnings,
            pagesFetched = pagesFetched,
            queriesTried = queriesTried,
            postsEvaluated = postsEvaluated,
            watchlistIds = createdIds,
            watchlistNames = createdNames
        )
    }

    /**
     * Anchored-comment harvest: on a "movies like X" request post the answers live in
     * the comment tree. Picks the highest-scored anchored post in the community's top
     * feed, harvests its top-level comments, and builds a watchlist from them.
     */
    suspend fun runAnchoredCommunityPipeline(
        instance: String,
        community: String,
        leafLimit: Int = 50,
        sourceKind: String = "bluesky"
    ): PipelineReport {
        if (sourceKind == "bluesky") {
            return runBlueskyAnchoredPipeline(instance, community, leafLimit)
        }
        val warnings = mutableListOf<String>()
        val proxy = config.viaDevProxy()
        val api = LemmyApi(client, proxy)

        val views = try {
            api.listCommunityTop(instance, community.trim().removePrefix("!"))
        } catch (t: Throwable) {
            return PipelineReport(
                sourcePostId = null, fetchedCount = 0, passedGateCount = 0,
                watchlistId = null, watchlistName = null,
                resolvedCount = 0, pendingCount = 0,
                warnings = listOf("Fetch failed for $community@$instance: ${t.message ?: t::class.simpleName}")
            )
        }

        val request = views.asSequence()
            .filter { !it.post.deleted && !it.post.removed }
            .filter { lemmyParser.isAnchoredRequest(it.post.name, it.post.body) }
            .maxByOrNull { it.counts.score }
        if (request == null) {
            config.touchIngestRun()
            return PipelineReport(
                sourcePostId = null, fetchedCount = views.size, passedGateCount = 0,
                watchlistId = null, watchlistName = null,
                resolvedCount = 0, pendingCount = 0,
                warnings = warnings + "No \"movies like X\" request post found in $community@$instance top feed."
            )
        }

        val re = request
        val requestedPost = SourcePost(
            instance = instance.lowercase(),
            lemmyPostId = re.post.id,
            author = re.creator.name,
            community = re.community.name,
            permalink = "${re.community.actorId}/post/${re.post.id}",
            title = re.post.name,
            body = re.post.body,
            url = re.post.url,
            score = re.counts.score,
            numComments = re.counts.comments,
            createdUtc = 0,
            listConfidence = 0.6, // not a body list; gate not applicable
            fetchedAt = epochMillis(),
            rawJson = null,
            sourceKind = "lemmy"
        )
        val postId = sources.upsertPost(requestedPost)

        val comments = try {
            api.listComments(instance, re.post.id, leafLimit)
        } catch (t: Throwable) {
            warnings += "Comment fetch failed for post ${re.post.id}: ${t.message ?: t::class.simpleName}"
            emptyList()
        }

        val suggestions = lemmyParser.harvestAnchoredComments(comments)
        if (suggestions.isEmpty()) {
            warnings += "No usable top-level suggestions harvested for ${re.post.name}. " +
                "Try a different community or query."
            config.touchIngestRun()
            return PipelineReport(
                sourcePostId = postId,
                fetchedCount = comments.size,
                passedGateCount = 0,
                watchlistId = null,
                watchlistName = null,
                resolvedCount = 0,
                pendingCount = 0,
                warnings = warnings
            )
        }

        val items = suggestions.mapIndexed { index, s ->
            SourceListItem(
                lemmyPostId = postId,
                rank = index + 1,
                rawText = s.rawText,
                titleCandidate = s.titleCandidate,
                parsedMediaType = null,
                confidence = s.confidence,
                reviewState = "pending"
            )
        }
        sources.replaceItems(postId, items)

        val tmdbKey = config.tmdbApiKey()
        val outcome = resolveAndBuild(items, tmdbKey, proxy, warnings)

        val watchlistId = watchlists.create(
            name = "Answers · " + cleanWatchlistTitle(requestedPost.title),
            description = "Anchored harvest: ${requestedPost.title} (${requestedPost.community}@${requestedPost.instance}) — " +
                "${suggestions.size} suggestions by community vote",
            coverColor = pipelineCoverColor(requestedPost),
            isPublic = true,
            sourceKind = "lemmy",
            sourcePostId = postId,
            sourceParams = """{"type":"lemmy_anchor","author":"${re.creator.name}","community":"${re.community.name}","permalink":"${re.community.actorId}/post/${re.post.id}","post_id":${re.post.id},"ordering":"unordered"}""",
            orderingBy = "unordered",
            items = outcome.items,
            unresolvedItems = outcome.unresolvedItems
        )

        config.touchIngestRun()

        return PipelineReport(
            sourcePostId = postId,
            fetchedCount = comments.size,
            passedGateCount = if (suggestions.isNotEmpty()) 1 else 0,
            watchlistId = watchlistId,
            watchlistName = "Answers · ${re.post.name}",
            resolvedCount = outcome.resolved,
            pendingCount = outcome.pending,
            warnings = warnings
        )
    }

    private suspend fun resolveAndBuild(
        items: List<SourceListItem>,
        tmdbKey: String,
        proxy: Boolean,
        warnings: MutableList<String>
    ): BuildOutcome {
        var resolved = 0
        var pendingCount = 0
        val allBuiltItems = mutableListOf<LocalWatchlistItem>()
        val resolvedEntries = mutableListOf<LocalMedia>()

        if (tmdbKey.isNotBlank()) {
            val tmdb = TmdbApi(client, tmdbKey, proxy)
            for (item in items) {
                val resolvedEntry = resolveItem(tmdb, item, warnings)
                if (resolvedEntry == null) {
                    pendingCount++
                    allBuiltItems += unresolvedBuiltItem(item)
                } else {
                    if (resolvedEntry.reviewState == "auto") resolved++ else pendingCount++
                    resolvedEntries += resolvedEntry
                    allBuiltItems += resolvedBuiltItem(item, resolvedEntry)
                }
            }
            media.upsertAll(resolvedEntries)
        } else {
            warnings += "No TMDB API key in kv_meta (tmdb.api_key) — items stored unresolved."
            items.forEach { allBuiltItems += unresolvedBuiltItem(it) }
        }

        val resolvedItems = mutableListOf<LocalWatchlistItem>()
        val unresolvedItems = mutableListOf<LocalWatchlistItem>()
        val seenTmdbIds = mutableSetOf<Int>()
        var dedupCount = 0
        for (item in allBuiltItems) {
            if (item.tmdbId == 0) {
                unresolvedItems += item
            } else if (item.posterPath.isNullOrBlank()) {
                warnings += "Removed \"${item.title}\" — no poster image on TMDB."
                unresolvedItems += item
            } else if (item.tmdbId in seenTmdbIds) {
                // Step 5: Deduplication — drop duplicate TMDB entries, keep the first (highest-ranked).
                dedupCount++
                unresolvedItems += item
            } else {
                seenTmdbIds += item.tmdbId
                resolvedItems += item
            }
        }
        if (dedupCount > 0) {
            warnings += "$dedupCount duplicate TMDB entries removed."
        }

        return BuildOutcome(resolved, pendingCount, resolvedItems, resolvedEntries, unresolvedItems)
    }

    private suspend fun resolveItem(
        tmdb: TmdbApi,
        item: SourceListItem,
        warnings: MutableList<String>
    ): LocalMedia? {
        val rawCandidate = item.titleCandidate
        val extractedYear = YEAR_INLINE.find(rawCandidate)?.groupValues?.get(1)?.toIntOrNull()
            ?: PARENTHETICAL_YEAR.find(rawCandidate)?.groupValues?.get(1)?.toIntOrNull()
        
        // Multi-stage search strategy
        val strategies = mutableListOf<String>()
        strategies.add(rawCandidate) // 1. Literal search

        // 2. Quoted content search (if any)
        QUOTED_ONLY.find(rawCandidate)?.groupValues?.get(1)?.let { strategies.add(it) }

        // 3. Colon/Question split search (take the part after the marker)
        if (rawCandidate.contains(':')) strategies.add(rawCandidate.substringAfter(':').trim())
        if (rawCandidate.contains('?')) strategies.add(rawCandidate.substringAfter('?').trim())

        // 4. Referential extraction: "X movies" -> "X"
        REFERENTIAL_PATTERN.find(rawCandidate.lowercase())?.groupValues?.get(1)?.let { strategies.add(it.trim()) }

        // 5. Suffix-cleaned search (strip platform and media-type suffixes)
        val suffixes = listOf("(Netflix)", "(HBO)", "(Amazon)", "(Hulu)", "(Disney+)", "anime", "series", "movie", "film", "show")
        var currentlyCleaned = rawCandidate
        suffixes.forEach { s ->
            currentlyCleaned = currentlyCleaned.replace(Regex("(?i)\\s*\\(?$s\\)?"), "").trim()
        }
        if (currentlyCleaned != rawCandidate && currentlyCleaned.length >= 2) strategies.add(currentlyCleaned)

        // 6. Year-stripped search (completely remove any (YYYY) pattern)
        val yearStripped = YEAR_INLINE.replace(rawCandidate, "").trim()
        if (yearStripped != rawCandidate && yearStripped.length >= 2) strategies.add(yearStripped)

        // 7. Season-stripped search (strip "S01", "S02", etc.)
        val seasonStripped = SEASON_SUFFIX.replace(rawCandidate, "").trim()
        if (seasonStripped != rawCandidate && seasonStripped.length >= 2) strategies.add(seasonStripped)

        // 7. Slash-split: try each side of "/" separately
        if (rawCandidate.contains('/')) {
            rawCandidate.split('/').forEach { side ->
                val s = side.trim()
                if (s.length >= 2) strategies.add(s)
            }
        }

        // 8. Abbreviation expansion
        val expanded = expandAbbreviations(rawCandidate)
        if (expanded != rawCandidate) strategies.add(expanded)

        val distinctStrategies = strategies.filter { it.length >= 2 }.distinct()
        var bestMatch: Triple<String, TmdbTitle, Double>? = null

        // Use parsed type hint to filter search endpoints when available.
        // This prevents cross-type confusion (e.g. Italian movie vs HBO TV show).
        val typeHint = item.parsedMediaType

        println("[resolve] \"${rawCandidate.take(40)}\" typeHint=$typeHint strategies=$distinctStrategies")

        for (query in distinctStrategies) {
            // Try searching WITH year first, but if it returns nothing, IMMEDIATELY retry WITHOUT year.
            // TMDB search is extremely brittle when a year is provided but off by even 1.
            suspend fun executeSearch(y: Int?): Pair<List<TmdbTitle>, List<TmdbTitle>> {
                val m = if (typeHint != "tv") {
                    safeSearch({ tmdb.searchMovie(query, y) }, warnings, "movie:${query.take(20)}")
                } else emptyList()
                val t = if (typeHint != "movie") {
                    safeSearch({ tmdb.searchTv(query, y) }, warnings, "tv:${query.take(20)}")
                } else emptyList()
                return m to t
            }

            var (movieHits, tvHits) = executeSearch(extractedYear)
            if (movieHits.isEmpty() && tvHits.isEmpty() && extractedYear != null) {
                // Year-limited search failed; retry broad search
                val retried = executeSearch(null)
                movieHits = retried.first
                tvHits = retried.second
            }

            // Fallback: when typeHint filtered the search and returned nothing,
            // also try the other type (e.g. "anime" in title sets typeHint="tv"
            // but the title might be a movie)
            if (typeHint != null && movieHits.isEmpty() && tvHits.isEmpty()) {
                val m = safeSearch({ tmdb.searchMovie(query, null) }, warnings, "movie_fallback:${query.take(20)}")
                val t = safeSearch({ tmdb.searchTv(query, null) }, warnings, "tv_fallback:${query.take(20)}")
                movieHits = m
                tvHits = t
            }

            println("[resolve]   query=\"$query\" movieHits=${movieHits.size} tvHits=${tvHits.size}")

            val candidates = movieHits.map { Triple("movie", it, lemmyParser.resolveMatch(query, it.displayTitle())) } +
                tvHits.map { Triple("tv", it, lemmyParser.resolveMatch(query, it.displayTitle())) }

            // Combined score: match quality (primary) + popularity bonus (secondary).
            // Popularity is normalized with log scale so it doesn't overwhelm match quality,
            // but still breaks ties in favor of well-known titles.
            val currentBest = candidates.maxByOrNull { (_, title, matchQuality) ->
                val popBonus = kotlin.math.ln((title.popularity ?: 1.0) + 1.0) / 20.0
                matchQuality + popBonus
            }

            if (currentBest != null) {
                println("[resolve]   best: [${currentBest.first}] '${currentBest.second.displayTitle()}' score=${currentBest.third} pop=${currentBest.second.popularity}")
            } else {
                println("[resolve]   no candidates")
            }

            // Compare using combined score (match quality + popularity bonus)
            if (currentBest != null) {
                val currentScore = currentBest.third + kotlin.math.ln((currentBest.second.popularity ?: 1.0) + 1.0) / 20.0
                val bestScore = bestMatch?.let { it.third + kotlin.math.ln((it.second.popularity ?: 1.0) + 1.0) / 20.0 } ?: 0.0
                if (currentScore > bestScore) {
                    bestMatch = currentBest
                }
            }
            
            // If we found a very strong match (>= 0.9), stop early
            if (bestMatch != null && bestMatch.third >= 0.9) break
        }

        // Fallback: if no match found, try genre-based discover search using key words from title
        if (bestMatch == null) {
            val genreQuery = extractGenreKeywords(rawCandidate)
            if (genreQuery != null) {
                val genreId = GENRE_NAME_TO_ID[genreQuery]
                val fallbackHits = safeSearch({
                    tmdb.discoverMoviesPaged(
                        sortBy = "vote_average.desc",
                        voteCountGte = 100,
                        withGenres = genreId,
                        page = 1
                    ).results
                }, warnings, "genre_fallback:$genreQuery")
                val fallbackBest = fallbackHits
                    .map { Triple("movie", it, lemmyParser.resolveMatch(rawCandidate, it.displayTitle())) }
                    .maxByOrNull { it.third }
                if (fallbackBest != null && fallbackBest.third >= LemmyListParser.MOVIE_THRESHOLD) {
                    bestMatch = fallbackBest
                }
            }
        }

        // Fallback: franchise name prefix — for items like "The Empire Strikes Back" or
        // "The Next Generation" where users omit the franchise name (Star Wars, Star Trek).
        if (bestMatch == null) {
            for ((prefix, keywords) in FRANCHISE_PREFIXES) {
                if (keywords.any { rawCandidate.contains(it, ignoreCase = true) }) {
                    val prefixedQuery = "$prefix $rawCandidate"
                    val m = safeSearch({ tmdb.searchMovie(prefixedQuery, null) }, warnings, "franchise_movie:${prefixedQuery.take(20)}")
                    val t = safeSearch({ tmdb.searchTv(prefixedQuery, null) }, warnings, "franchise_tv:${prefixedQuery.take(20)}")
                    val franchiseCandidates = m.map { Triple("movie", it, lemmyParser.resolveMatch(rawCandidate, it.displayTitle())) } +
                        t.map { Triple("tv", it, lemmyParser.resolveMatch(rawCandidate, it.displayTitle())) }
                    val franchiseBest = franchiseCandidates
                        .map { Triple(it.first, it.second, it.third) }
                        .maxByOrNull { it.third + kotlin.math.ln((it.second.popularity ?: 1.0) + 1.0) / 20.0 }
                    if (franchiseBest != null) {
                        val fScore = franchiseBest.third + kotlin.math.ln((franchiseBest.second.popularity ?: 1.0) + 1.0) / 20.0
                        val currentScore = bestMatch?.let { it.third + kotlin.math.ln((it.second.popularity ?: 1.0) + 1.0) / 20.0 } ?: 0.0
                        if (fScore > currentScore) {
                            println("[resolve]   franchise match: [${franchiseBest.first}] '${franchiseBest.second.displayTitle()}' score=${franchiseBest.third}")
                            bestMatch = franchiseBest
                        }
                    }
                    if (bestMatch != null) break
                }
            }
        }

        // Tiebreaker: when two results have the same score, prefer the one with
        // higher popularity to avoid picking obscure foreign titles over well-known ones.
        if (bestMatch != null && typeHint == null) {
            val tiedCandidates = listOf(bestMatch!!)
            // (No re-search needed — we already have the best. Just note the tiebreaker
            // is applied inline below by using popularity as a secondary sort key.)
        }

        val (mediaType, hit, quality) = bestMatch ?: run {
            println("[resolve] RESULT: \"${rawCandidate.take(40)}\" → NO MATCH (all strategies exhausted)")
            return null
        }

        // Step 4: Reject weak TMDB matches entirely — never auto-resolve or store.
        if (quality < MIN_RESOLUTION_CONFIDENCE) {
            println("[resolve] RESULT: \"${rawCandidate.take(40)}\" → REJECTED quality=$quality < $MIN_RESOLUTION_CONFIDENCE (matched '${hit.displayTitle()}' id=${hit.id})")
            warnings += "Rejected \"${rawCandidate.take(40)}\" — TMDB match quality $quality below minimum ($MIN_RESOLUTION_CONFIDENCE)."
            return null
        }

        println("[resolve] RESULT: \"${rawCandidate.take(40)}\" → OK quality=$quality [${mediaType}] '${hit.displayTitle()}' id=${hit.id}")

        val threshold = if (mediaType == "tv") LemmyListParser.TV_THRESHOLD else LemmyListParser.MOVIE_THRESHOLD
        val state = if (quality >= threshold) "auto" else "pending"

        return LocalMedia(
                tmdbId = hit.id,
                mediaType = mediaType,
                title = hit.displayTitle(),
                overview = hit.overview,
                posterPath = hit.posterPath,
                backdropPath = hit.backdropPath,
                releaseYear = hit.year(),
                releaseDate = hit.airDate(),
                genreIds = hit.genreIds.takeIf { it.isNotEmpty() }?.joinToString(","),
                voteAverage = hit.voteAverage,
                voteCount = hit.voteCount,
                popularity = hit.popularity,
                originalLanguage = hit.originalLanguage,
                resolutionConfidence = quality,
                reviewState = state,
                sourceItemId = item.id,
                resolvedAt = epochMillis()
            )
    }

    private suspend fun safeSearch(
        search: suspend () -> List<TmdbTitle>,
        warnings: MutableList<String>,
        context: String
    ): List<TmdbTitle> =
        try {
            search()
        } catch (e: Throwable) {
            println("[resolve] SAFE_SEARCH ERROR ($context): ${e.message ?: e::class.simpleName}")
            warnings += "TMDB search failed ($context): ${e.message ?: e::class.simpleName}"
            emptyList()
        }

    private fun resolvedBuiltItem(item: SourceListItem, media: LocalMedia) = LocalWatchlistItem(
        watchlistId = 0,
        rank = item.rank,
        tmdbId = media.tmdbId,
        mediaType = media.mediaType,
        title = media.title,
        posterPath = media.posterPath,
        backdropPath = media.backdropPath,
        overview = media.overview,
        releaseYear = media.releaseYear,
        sourceItemId = item.id,
        addedAt = epochMillis()
    )

    private fun unresolvedBuiltItem(item: SourceListItem) = LocalWatchlistItem(
        watchlistId = 0,
        rank = item.rank,
        tmdbId = 0,
        mediaType = item.parsedMediaType ?: "movie",
        title = cleanForStorage(item.titleCandidate),
        releaseYear = null,
        sourceItemId = item.id,
        addedAt = epochMillis()
    )

    private fun cleanForStorage(title: String): String = YEAR_INLINE.replace(title, "").trim().trimEnd('.')

    private fun pipelineCoverColor(post: SourcePost): String {
        val palette = listOf("#1F2937", "#7C3AED", "#0EA5E9", "#0F766E", "#B91C1C", "#A16207", "#7E22CE")
        return palette[(post.lemmyPostId.coerceAtLeast(0)) % palette.size]
    }

    private suspend fun runBlueskyAnchoredPipeline(
        instance: String,
        query: String,
        replyLimit: Int
    ): PipelineReport {
        val warnings = mutableListOf<String>()
        val proxy = config.viaDevProxy()
        val accessJwt = authenticateBluesky(proxy, warnings)
        if (accessJwt.isBlank()) {
            return PipelineReport(null, 0, 0, null, null, 0, 0, warnings)
        }

        val api = BlueskyApi(client, proxy, accessJwt)
        val posts = try {
            api.searchPosts(query.ifBlank { "movies like" }, replyLimit).first
        } catch (t: Throwable) {
            return PipelineReport(
                null, 0, 0, null, null, 0, 0,
                listOf("Bluesky request search failed: ${t.message ?: t::class.simpleName}")
            )
        }
        val request = posts
            .filter { lemmyParser.isAnchoredRequest(it.record.text, it.record.text) }
            .maxByOrNull { it.likeCount + it.repostCount + it.replyCount }
        if (request == null) {
            return PipelineReport(
                null, posts.size, 0, null, null, 0, 0,
                listOf("No Bluesky recommendation-request post found for '$query'.")
            )
        }

        val postId = sourceKey(request.uri).toLong()
        val requestedPost = SourcePost(
            instance = "bsky",
            lemmyPostId = postId.toInt(),
            author = request.author.displayName?.takeIf { it.isNotBlank() } ?: request.author.handle,
            community = query,
            permalink = "https://bsky.app/profile/${request.author.handle}/post/${request.uri.substringAfterLast('/')}",
            title = request.record.text.lineSequence().firstOrNull()?.trim().orEmpty(),
            body = request.record.text,
            score = request.likeCount + request.repostCount + request.replyCount,
            numComments = request.replyCount,
            createdUtc = 0,
            listConfidence = 0.6,
            fetchedAt = epochMillis(),
            rawJson = null,
            sourceKind = "bluesky"
        )
        val storedPostId = sources.upsertPost(requestedPost)

        val postTitle = request.record.text.lineSequence().firstOrNull { it.isNotBlank() }?.trim().orEmpty()

        val suggestions = try {
            BlueskyListParser().harvestThreadReplies(api.getPostThread(request.uri, replyLimit), postTitle)
        } catch (t: Throwable) {
            warnings += "Bluesky thread fetch failed: ${t.message ?: t::class.simpleName}"
            emptyList()
        }
        if (suggestions.isEmpty()) {
            warnings += "No usable direct replies harvested from the Bluesky thread. " +
                "Try a different post or community."
            config.touchIngestRun()
            return PipelineReport(
                sourcePostId = storedPostId,
                fetchedCount = posts.size,
                passedGateCount = 0,
                watchlistId = null,
                watchlistName = null,
                resolvedCount = 0,
                pendingCount = 0,
                warnings = warnings
            )
        }

        val items = suggestions.mapIndexed { index, suggestion ->
            SourceListItem(
                lemmyPostId = storedPostId,
                rank = index + 1,
                rawText = suggestion.rawText,
                titleCandidate = suggestion.titleCandidate,
                confidence = suggestion.confidence,
                reviewState = "pending"
            )
        }
        sources.replaceItems(storedPostId, items)
        val outcome = resolveAndBuild(items, config.tmdbApiKey(), proxy, warnings)

        // Create master watchlist with all items
        val watchlistId = watchlists.create(
            name = "Answers · " + cleanWatchlistTitle(requestedPost.title),
            description = "Bluesky thread harvest: ${requestedPost.title} — ${suggestions.size} direct replies",
            coverColor = pipelineCoverColor(requestedPost),
            isPublic = true,
            sourceKind = "bluesky",
            sourcePostId = storedPostId,
            sourceParams = """{"type":"bluesky_thread","permalink":"${requestedPost.permalink}","post_uri":"${request.uri}","ordering":"unordered"}""",
            orderingBy = "unordered",
            items = outcome.items,
            unresolvedItems = outcome.unresolvedItems
        )

        config.touchIngestRun()
        return PipelineReport(
            sourcePostId = storedPostId,
            fetchedCount = posts.size,
            passedGateCount = if (suggestions.isNotEmpty()) 1 else 0,
            watchlistId = watchlistId,
            watchlistName = requestedPost.title,
            resolvedCount = outcome.resolved,
            pendingCount = outcome.pending,
            warnings = warnings
        )
    }

    private fun sourceKey(sourceId: String): Int =
        sourceId.hashCode().let { if (it == Int.MIN_VALUE) 0 else kotlin.math.abs(it) }

    private suspend fun authenticateBluesky(proxy: Boolean, warnings: MutableList<String>): String {
        val handle = config.blueskyHandle()
        val password = config.blueskyAppPassword()
        if (handle.isBlank() || password.isBlank()) {
            warnings += "Bluesky credentials are missing from local.properties."
            return ""
        }

        return runCatching {
            BlueskySessionApi(client, proxy).createSession(handle, password).also {
                config.setBlueskyAccessJwt(it.accessJwt)
            }.accessJwt
        }.getOrElse {
            warnings += "Bluesky authentication failed: ${it.message ?: it::class.simpleName}"
            ""
        }
    }
}

data class PipelineReport(
    val sourcePostId: Long?,
    val fetchedCount: Int,
    val passedGateCount: Int,
    val watchlistId: Long?,
    val watchlistName: String?,
    val resolvedCount: Int,
    val pendingCount: Int,
    val warnings: List<String>,
    /** Number of pages fetched across all queries. */
    val pagesFetched: Int = 0,
    /** Number of queries tried (primary + fallbacks). */
    val queriesTried: Int = 0,
    /** Number of posts evaluated before filtering. */
    val postsEvaluated: Int = 0,
    /** All watchlist IDs created (for per-post watchlist creation). */
    val watchlistIds: List<Long> = emptyList(),
    /** All watchlist names created. */
    val watchlistNames: List<String> = emptyList()
)

private class BuildOutcome(
    val resolved: Int,
    val pending: Int,
    val items: List<LocalWatchlistItem>,
    val resolvedMedia: List<LocalMedia> = emptyList(),
    val unresolvedItems: List<LocalWatchlistItem> = emptyList()
)

private val YEAR_INLINE = Regex("\\s*\\((19\\d{2}|20\\d{2})\\)")
private val PARENTHETICAL_YEAR = Regex("\\((\\d{4})(?:\\s*[-–—]\\s*\\d{4})?\\)")
private val QUOTED_ONLY = Regex("['\"\u201C\u201D]([^'\"\u201C\u201D]{2,80})['\"\u201C\u201D]")
private val REFERENTIAL_PATTERN = Regex("(?i)(.*?)\\s+(?:movies|films|series|shows|cartoon|collection|franchise)\\b")
private val SEASON_SUFFIX = Regex("(?i)\\s*\\b(?:S\\d{1,2}|Season\\s+\\d{1,2})\\s*$")
private val PLATFORM_SUFFIX = Regex(
    "(?i)\\s*\\(\\s*(?:netflix|hulu|peacock|hbo|max|disney\\+?|disney plus|" +
        "prime|prime video|paramount\\+?|paramount plus|" +
        "apple tv\\+?|apple tv plus|crave|fx|ctv|nbc|abc|cbs|" +
        "syfy|amc|bbc|starz|britbox|shudder|mubi|crunchyroll|funimation|" +
        "the cw|cw|fox|tnt|tbs|usa network|bravo|e!|" +
        "youtube premium|amazon|fubuhulu|tubi|pluto|roku)\\s*\\)\\s*$"
)
private val SEARCH_ABBREVIATIONS = mapOf(
    // Star Trek
    "tng" to "the next generation",
    "ds9" to "deep space nine",
    "voy" to "star trek voyager",
    "ent" to "star trek enterprise",
    "tos" to "the original series",
    "snw" to "strange new worlds",
    "ld" to "lower decks",
    "disc" to "star trek discovery",
    "prod" to "prodigy",
    "s31" to "section 31",
    // Star Wars
    "anh" to "a new hope",
    "esb" to "the empire strikes back",
    "rotj" to "return of the jedi",
    "tpm" to "the phantom menace",
    "aotc" to "attack of the clones",
    "rots" to "revenge of the sith",
    "tfa" to "the force awakens",
    "tlj" to "the last jedi",
    "tros" to "the rise of skywalker",
    // LOTR
    "lotr" to "lord of the rings",
    "fotr" to "fellowship of the ring",
    "t2t" to "the two towers",
    "rotk" to "return of the king",
    // Marvel
    "gotg" to "guardians of the galaxy",
    "amtw" to "ant-man and the wasp",
    "amtwq" to "ant-man and the wasp quantumania",
    "dp" to "deadpool",
    "f4" to "fantastic four",
    // DC
    "jla" to "justice league",
    // Anime/cartoon
    "aot" to "attack on titan",
    "snk" to "attack on titan",
    "atla" to "avatar the last airbender",
    "tla" to "the last airbender",
    "fmab" to "fullmetal alchemist brotherhood",
    "fma" to "fullmetal alchemist",
    "opm" to "one punch man",
    "mha" to "my hero academia",
    "jjk" to "jujutsu kaisen",
    "hxh" to "hunter x hunter",
    "sao" to "sword art online",
    "re0" to "re:zero",
    "kny" to "demon slayer",
    "ds" to "demon slayer",
    "7ds" to "the seven deadly sins",
    "dbz" to "dragon ball z",
    "dbgt" to "dragon ball gt",
    "dbs" to "dragon ball super",
    "nar" to "naruto",
    "op" to "one piece",
    "ttt" to "that time i got reincarnated as a slime",
    "tg" to "that time i got reincarnated as a slime",
    "sg" to "stargate",
    // TV
    "got" to "game of thrones",
    "hotd" to "house of the dragon",
    "tlou" to "the last of us",
    "twd" to "the walking dead",
    "ftwd" to "fear the walking dead",
    "oitnb" to "orange is the new black",
    "bcs" to "better call saul",
    "brba" to "breaking bad",
    "mando" to "the mandalorian",
    "bb" to "breaking bad",
    "sw" to "star wars",
    "st" to "star trek",
    "bbt" to "the big bang theory",
    "himym" to "how i met your mother",
    "ncis" to "ncis",
    "csi" to "csi",
    "suv" to "special victims unit",
    "got" to "game of thrones"
)

private fun expandAbbreviations(title: String): String {
    var result = title
    for ((abbr, full) in SEARCH_ABBREVIATIONS) {
        val pattern = Regex("\\b${Regex.escape(abbr)}\\b", RegexOption.IGNORE_CASE)
        result = pattern.replace(result, full)
    }
    return result
}

private val GENRE_KEYWORDS = mapOf(
    "horror" to "horror", "comedy" to "comedy", "drama" to "drama",
    "action" to "action", "thriller" to "thriller", "romance" to "romance",
    "sci-fi" to "science fiction", "scifi" to "science fiction",
    "animation" to "animation", "animated" to "animation",
    "documentary" to "documentary", "anime" to "animation",
    "fantasy" to "fantasy", "adventure" to "adventure",
    "mystery" to "mystery", "crime" to "crime",
    "western" to "western", "war" to "war",
    "musical" to "music"
)

/** TMDB genre ID lookup for discover API. */
private val GENRE_NAME_TO_ID = mapOf(
    "action" to 28, "adventure" to 12, "animation" to 16,
    "comedy" to 35, "crime" to 80, "documentary" to 99,
    "drama" to 18, "family" to 10751, "fantasy" to 14,
    "history" to 36, "horror" to 27, "music" to 10402,
    "mystery" to 9648, "romance" to 10749, "science fiction" to 878,
    "tv movie" to 10770, "thriller" to 53, "war" to 10752, "western" to 37
)

/** Franchise prefix fallback — when a title doesn't match but contains a known keyword,
 *  try prepending the franchise name. Key = prefix to prepend, value = keywords that trigger it. */
private val FRANCHISE_PREFIXES = listOf(
    "Star Wars" to listOf(
        "empire strikes back", "return of the jedi", "phantom menace",
        "attack of the clones", "revenge of the sith", "force awakens",
        "last jedi", "rise of skywalker", "rogue one", "solo:",
        "a new hope"
    ),
    "Star Trek" to listOf(
        "next generation", "deep space nine", "voyager", "enterprise",
        "picard", "strange new worlds", "lower decks", "discovery",
        "origins", "section 31"
    ),
    "Avengers" to listOf(
        "endgame", "infinity war", "age of ultron"
    ),
    "Captain America" to listOf(
        "winter soldier", "civil war", "first avenger"
    ),
    "Iron Man" to listOf(
        "iron man 2", "iron man 3"
    ),
    "Thor" to listOf(
        "ragnarok", "love and thunder", "the dark world"
    ),
    "Ant-Man" to listOf(
        "quantumania", "ant-man and the wasp"
    ),
    "Doctor Strange" to listOf(
        "multiverse of madness"
    ),
    "Black Panther" to listOf(
        "wakanda forever"
    ),
    "The Lord of the Rings" to listOf(
        "fellowship of the ring", "two towers", "return of the king"
    ),
    "The Hobbit" to listOf(
        "unexpected journey", "desolation of smaug", "battle of the five armies"
    ),
    "Fantastic Beasts" to listOf(
        "where to find them", "crimes of grindelwald", "secrets of dumbledore"
    ),
    "The Matrix" to listOf(
        "reloaded", "revolutions", "resurrections"
    ),
    "John Wick" to listOf(
        "chapter 2", "chapter 3", "chapter 4"
    ),
    "Mission: Impossible" to listOf(
        "rogue nation", "fallout", "dead reckoning"
    ),
    "Jurassic Park" to listOf(
        "lost world", "jurassic world", "fallen kingdom", "dominion"
    ),
    "Fast and Furious" to listOf(
        "fast five", "fast six", "fast and furious 7", "fast x"
    ),
    "Batman" to listOf(
        "dark knight", "begins", "dark knight rises", "batman v superman"
    ),
    "Spider-Man" to listOf(
        "far from home", "no way home", "homecoming",
        "into the spider-verse", "across the spider-verse", "beyond the spider-verse",
        "tobey", "andrew", "miles morales"
    ),
    "The Amazing Spider-Man" to listOf(
        "the amazing spider-man"
    ),
    "Superman" to listOf(
        "returns", "man of steel"
    ),
    "Wonder Woman" to listOf(
        "1984"
    ),
    "Aquaman" to listOf(
        "lost kingdom"
    ),
    "The Flash" to listOf(
        "the flash"
    ),
    "Shazam" to listOf(
        "fury of the gods"
    ),
    "Justice League" to listOf(
        " Snyder cut"
    ),
    "Black Adam" to listOf(),
    "The Amazing Spider-Man" to listOf(
        "the amazing spider-man"
    ),
    "X-Men" to listOf(
        "days of future past", "apocalypse", "dark phoenix", "first class", "logan"
    ),
    "Twilight" to listOf(
        "new moon", "eclipse", "breaking dawn"
    ),
    "Guardians of the Galaxy" to listOf(
        "volume 2", "volume 3"
    ),
    "The Hunger Games" to listOf(
        "catching fire", "mockingjay", "ballad of songbirds and snakes"
    ),
    "Divergent" to listOf(
        "insurgent", "allegiant"
    ),
    "The Maze Runner" to listOf(
        "scorch trials", "death cure"
    ),
    "Planet of the Apes" to listOf(
        "rise of", "dawn of", "war for", "kingdom of"
    ),
    "Terminator" to listOf(
        "dark fate", "genisys", "judgment day", "salvation"
    ),
    "Alien" to listOf(
        "prometheus", "covenant", "aliens", "isolation", "romulus"
    ),
    "Predator" to listOf(
        "prey"
    ),
    "Blade Runner" to listOf(
        "2049"
    ),
    "Rambo" to listOf(
        "first blood", "last blood"
    ),
    "Rocky" to listOf(
        "balboa", "creed"
    ),
    "Indiana Jones" to listOf(
        "kingdom of the crystal skull", "dial of destiny",
        "temple of doom", "last crusade", "raiders of the lost ark"
    ),
    "Ghostbusters" to listOf(
        "afterlife", "frozen empire"
    ),
    "How to Train Your Dragon" to listOf(
        "hidden world", "the hidden world"
    ),
    "Kung Fu Panda" to listOf(
        "secrets of the furious five", "the three", "the fourth"
    ),
    "Toy Story" to listOf(
        "3", "4"
    ),
    "Despicable Me" to listOf(
        "minions", "minions: the rise of gru"
    ),
    "Ice Age" to listOf(
        "continental drift", "collision course", "dawn of the dinosaurs"
    ),
    "Shrek" to listOf(
        "forever after", "the third"
    ),
    "Narnia" to listOf(
        "prince caspian", "voyage of the dawn treader"
    ),
    "Die Hard" to listOf(
        "with a vengeance", "live free or die hard", "a good day to die hard"
    ),
    "Bourne" to listOf(
        "identity", "supremacy", "ultimatum", "legacy", "jason bourne"
    ),
    "Kingsman" to listOf(
        "golden circle", "the secret service"
    ),
    "Conjuring" to listOf(
        "the nun", "annabelle", "the devil made me do it"
    ),
    "Insidious" to listOf(
        "chapter 2", "chapter 3", "the red door"
    ),
    "Saw" to listOf(
        "chapter", "x", "ii", "iii"
    ),
    "Scream" to listOf(
        "vi", "v", "4"
    ),
    "Halloween" to listOf(
        "kills", "ends"
    ),
    "Friday the 13th" to listOf(
        "part"
    ),
    "Nightmare on Elm Street" to listOf(
        "dream warriors", "new nightmare"
    ),
    "Karate Kid" to listOf(
        "cobra kai"
    ),
    "Creed" to listOf(
        "ii", "iii"
    ),
    "Transformers" to listOf(
        "rise of the beasts", "age of extinction", "dark of the moon",
        "revenge of the fallen", "the last knight"
    ),
    "Hotel Transylvania" to listOf(
        "summer vacation", "transformania"
    ),
    "Pitch Perfect" to listOf(
        "2", "3"
    ),
    "Taken" to listOf(
        "2", "3"
    ),
    "Now You See Me" to listOf(
        "2"
    ),
    "Incredibles" to listOf(
        "2"
    ),
    "Finding" to listOf(
        "nemo", "dory"
    ),
    "Cars" to listOf(
        "2", "3"
    ),
    "Madagascar" to listOf(
        "escape 2 africa", "3 europe's most wanted"
    ),
    "Pirates of the Caribbean" to listOf(
        "dead man's chest", "at world's end", "on stranger tides",
        "dead men tell no tales"
    ),
    "Beetlejuice" to listOf(
        "beetlejuice beetlejuice"
    ),
    "Top Gun" to listOf(
        "maverick"
    ),
    "Paddington" to listOf(
        "2", "3"
    ),
    "Night at the Museum" to listOf(
        "2", "3"
    ),
    "Horrible Bosses" to listOf(
        "2"
    ),
    "The Expendables" to listOf(
        "2", "3", "4"
    ),
    "The Equalizer" to listOf(
        "2", "3"
    ),
    "Den of Thieves" to listOf(
        "2"
    ),
    "Bad Boys" to listOf(
        "ride or die", "for life"
    ),
    "Sonic the Hedgehog" to listOf(
        "2", "3"
    ),
    "Teenage Mutant Ninja Turtles" to listOf(
        "mutant mayhem", "out of the shadows", "secret of the ooze"
    ),
    "My Hero Academia" to listOf(
        "two heroes", "heroes rising", "world heroes mission",
        "you're next"
    ),
    "Dragon Ball" to listOf(
        "super hero", "super: broly", "resurrection f",
        "battle of gods"
    ),
    "Naruto" to listOf(
        "shippuden", "the last", "boruto"
    ),
    "One Piece" to listOf(
        "stampede", "red"
    ),
    "Demon Slayer" to listOf(
        "mugen train", "to the hashira training", "finity castle"
    ),
    "Jujutsu Kaisen" to listOf(
        "zero"
    ),
    "Conjuring" to listOf(
        "the nun", "annabelle", "the devil made me do it",
        "creation", "comes home"
    ),
    "Insidious" to listOf(
        "chapter 2", "chapter 3", "the red door"
    ),
    "Saw" to listOf(
        "x", "ii", "iii", "iv", "v", "vi"
    ),
    "Scream" to listOf(
        "vi", "v", "4"
    ),
    "Halloween" to listOf(
        "kills", "ends"
    ),
    "A Quiet Place" to listOf(
        "day one", "part ii"
    ),
    "The Purge" to listOf(
        "election year", "anarchy", "forever purge"
    ),
    "John Wick" to listOf(
        "chapter 2", "chapter 3", "chapter 4", "chapter 5"
    ),
    "Mission: Impossible" to listOf(
        "rogue nation", "fallout", "dead reckoning", "reckoning"
    ),
    "Pirates of the Caribbean" to listOf(
        "dead man's chest", "at world's end", "on stranger tides",
        "dead men tell no tales"
    ),
    "Fast and Furious" to listOf(
        "fast five", "fast six", "fast and furious 7", "fast x",
        "fast & furious", "tokyo drift"
    ),
    "Jurassic Park" to listOf(
        "lost world", "jurassic world", "fallen kingdom", "dominion"
    ),
    "Despicable Me" to listOf(
        "minions", "minions: the rise of gru"
    ),
    "Hotel Transylvania" to listOf(
        "summer vacation", "transformania"
    ),
    "How to Train Your Dragon" to listOf(
        "hidden world", "the hidden world"
    ),
    "Kung Fu Panda" to listOf(
        "secrets of the furious five", "the three", "the fourth"
    ),
    "Madagascar" to listOf(
        "escape 2 africa", "3 europe's most wanted"
    ),
    "Shrek" to listOf(
        "forever after", "the third"
    ),
    "Narnia" to listOf(
        "prince caspian", "voyage of the dawn treader"
    ),
    "Ice Age" to listOf(
        "continental drift", "collision course", "dawn of the dinosaurs"
    ),
    "Toy Story" to listOf(
        "3", "4"
    ),
    "Cars" to listOf(
        "2", "3"
    ),
    "Incredibles" to listOf(
        "2"
    ),
    "Finding" to listOf(
        "nemo", "dory"
    ),
    "Die Hard" to listOf(
        "with a vengeance", "live free or die hard", "a good day to die hard"
    ),
    "Bourne" to listOf(
        "identity", "supremacy", "ultimatum", "legacy", "jason bourne"
    ),
    "Kingsman" to listOf(
        "golden circle", "the secret service"
    ),
    "Terminator" to listOf(
        "dark fate", "genisys", "judgment day", "salvation"
    ),
    "Alien" to listOf(
        "prometheus", "covenant", "aliens", "isolation", "romulus"
    ),
    "Predator" to listOf(
        "prey"
    ),
    "Blade Runner" to listOf(
        "2049"
    ),
    "Rocky" to listOf(
        "balboa", "creed"
    ),
    "Creed" to listOf(
        "ii", "iii"
    ),
    "Indiana Jones" to listOf(
        "kingdom of the crystal skull", "dial of destiny",
        "temple of doom", "last crusade", "raiders of the lost ark"
    ),
    "Ghostbusters" to listOf(
        "afterlife", "frozen empire"
    ),
    "Rambo" to listOf(
        "first blood", "last blood"
    ),
    "Transformers" to listOf(
        "rise of the beasts", "age of extinction", "dark of the moon",
        "revenge of the fallen", "the last knight"
    ),
    "Planet of the Apes" to listOf(
        "rise of", "dawn of", "war for", "kingdom of"
    ),
    "Beetlejuice" to listOf(
        "beetlejuice beetlejuice"
    ),
    "Top Gun" to listOf(
        "maverick"
    ),
    "Karate Kid" to listOf(
        "cobra kai"
    ),
    "Now You See Me" to listOf(
        "2"
    ),
    "Pitch Perfect" to listOf(
        "2", "3"
    ),
    "Taken" to listOf(
        "2", "3"
    ),
    "The Maze Runner" to listOf(
        "scorch trials", "death cure"
    ),
    "The Hunger Games" to listOf(
        "catching fire", "mockingjay", "ballad of songbirds and snakes"
    ),
    "Divergent" to listOf(
        "insurgent", "allegiant"
    ),
    "Fantastic Beasts" to listOf(
        "where to find them", "crimes of grindelwald", "secrets of dumbledore"
    ),
    "The Lord of the Rings" to listOf(
        "fellowship of the ring", "two towers", "return of the king"
    ),
    "The Hobbit" to listOf(
        "unexpected journey", "desolation of smaug", "battle of the five armies"
    ),
    "The Matrix" to listOf(
        "reloaded", "revolutions", "resurrections"
    ),
    "Twilight" to listOf(
        "new moon", "eclipse", "breaking dawn"
    ),
    "Guardians of the Galaxy" to listOf(
        "volume 2", "volume 3"
    ),
    "Avengers" to listOf(
        "endgame", "infinity war", "age of ultron"
    ),
    "Captain America" to listOf(
        "winter soldier", "civil war", "first avenger"
    ),
    "Iron Man" to listOf(
        "iron man 2", "iron man 3"
    ),
    "Thor" to listOf(
        "ragnarok", "love and thunder", "the dark world"
    ),
    "Ant-Man" to listOf(
        "quantumania", "ant-man and the wasp"
    ),
    "Doctor Strange" to listOf(
        "multiverse of madness"
    ),
    "Black Panther" to listOf(
        "wakanda forever"
    ),
    "X-Men" to listOf(
        "days of future past", "apocalypse", "dark phoenix", "first class", "logan"
    ),
    "Star Wars" to listOf(
        "empire strikes back", "return of the jedi", "phantom menace",
        "attack of the clones", "revenge of the sith", "force awakens",
        "last jedi", "rise of skywalker", "rogue one", "solo:",
        "a new hope"
    ),
    "Star Trek" to listOf(
        "next generation", "deep space nine", "voyager", "enterprise",
        "picard", "strange new worlds", "lower decks", "discovery",
        "origins", "section 31"
    )
)

private fun extractGenreKeywords(title: String): String? {
    val lower = title.lowercase()
    for ((keyword, _) in GENRE_KEYWORDS) {
        if (lower.contains(keyword)) return keyword
    }
    return null
}

private var sharedClient: HttpClient? = null
private fun sharedHttpClient(): HttpClient =
    sharedClient ?: platformHttpClient().also { sharedClient = it }
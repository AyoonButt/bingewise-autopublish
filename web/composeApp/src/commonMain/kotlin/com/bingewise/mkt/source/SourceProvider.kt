package com.bingewise.mkt.source

import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.parameter
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.request.bearerAuth
import io.ktor.http.ContentType
import io.ktor.http.contentType
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Source abstraction for feed providers. */
interface SourceProvider {
    val kind: String

    suspend fun fetchTopPosts(
        instance: String,
        community: String,
        limit: Int = 50,
        fallbackQueries: List<String> = emptyList()
    ): List<NormalizedSourcePost>
}

data class NormalizedSourcePost(
    val instance: String,
    val sourceId: String,
    val author: String,
    val community: String,
    val title: String,
    val body: String? = null,
    val url: String? = null,
    val permalink: String,
    val score: Int = 0,
    val numComments: Int = 0,
    val createdAtIso: String? = null,
    val rawJson: String? = null,
    val sourceKind: String = "source"
)

class LemmySourceProvider(
    private val client: HttpClient,
    private val viaDevProxy: Boolean = false
) : SourceProvider {
    override val kind: String = "lemmy"

    override suspend fun fetchTopPosts(
        instance: String,
        community: String,
        limit: Int,
        fallbackQueries: List<String>
    ): List<NormalizedSourcePost> {
        val api = LemmyApi(client, viaDevProxy)
        val allViews = mutableListOf<LemmyPostView>()
        val seenIds = mutableSetOf<Int>()

        // Fetch from primary community
        val primaryViews = api.listCommunityTop(instance, community.trim().removePrefix("!"), limit)
        for (view in primaryViews) {
            if (seenIds.add(view.post.id)) allViews += view
        }

        // Fetch from fallback communities (Lemmy fallbackQueries are community names)
        for (fallback in fallbackQueries) {
            if (fallback.isBlank()) continue
            val views = try {
                api.listCommunityTop(instance, fallback.trim().removePrefix("!"), limit)
            } catch (_: Throwable) {
                emptyList()
            }
            for (view in views) {
                if (seenIds.add(view.post.id)) allViews += view
            }
        }

        return allViews.map { view ->
            NormalizedSourcePost(
                instance = instance.lowercase(),
                sourceId = view.post.id.toString(),
                author = view.creator.name,
                community = view.community.name,
                title = view.post.name,
                body = view.post.body,
                url = view.post.url,
                permalink = "${view.community.actorId}/post/${view.post.id}",
                score = view.counts.score,
                numComments = view.counts.comments,
                createdAtIso = view.post.published,
                rawJson = null,
                sourceKind = kind
            )
        }
    }
}

class BlueskySourceProvider(
    private val client: HttpClient,
    private val viaDevProxy: Boolean = false,
    private val accessJwt: String = ""
) : SourceProvider {
    override val kind: String = "bluesky"
    private var api: BlueskyApi? = null

    /** Pagination tracking — populated after fetchTopPosts. */
    val lastQueriesTried: Int get() = api?.lastQueriesTried ?: 0
    val lastPagesFetched: Int get() = api?.lastPagesFetched ?: 0
    val lastPostsEvaluated: Int get() = api?.lastPostsEvaluated ?: 0

    override suspend fun fetchTopPosts(
        instance: String,
        community: String,
        limit: Int,
        fallbackQueries: List<String>
    ): List<NormalizedSourcePost> {
        val blueskyApi = BlueskyApi(client, viaDevProxy, accessJwt)
        api = blueskyApi
        val posts = blueskyApi.searchPostsWithFallbacks(community, fallbackQueries, limit)
        return posts.map { post ->
            val postText = post.record.text
            val isRequest = isRequestStylePost(postText)

            // Check for thread-chain: fetch thread and combine self-reply text
            val combinedBody = try {
                val thread = blueskyApi.getPostThread(post.uri, depth = 2)
                val selfReplies = collectSelfReplies(thread, post.author.handle)
                val allReplies = mutableListOf<String>()
                if (selfReplies.isNotEmpty()) {
                    allReplies += selfReplies
                }
                // For request-style posts, also harvest replies from other users
                if (isRequest && post.replyCount > 0) {
                    val otherReplies = collectOtherReplies(thread, post.author.handle)
                    if (otherReplies.isNotEmpty()) {
                        allReplies += otherReplies
                    }
                }
                if (allReplies.isNotEmpty()) {
                    (listOf(postText) + allReplies).joinToString("\n")
                } else {
                    postText
                }
            } catch (_: Throwable) {
                postText
            }
            val postUri = post.uri.substringAfterLast('/')
            NormalizedSourcePost(
                instance = "bsky",
                sourceId = post.uri,
                author = post.author.displayName?.takeIf { it.isNotBlank() } ?: post.author.handle,
                community = community.trim().removePrefix("!").ifBlank { "movies" },
                title = postText.lineSequence().firstOrNull { it.isNotBlank() }?.trim().orEmpty(),
                body = combinedBody,
                permalink = "https://bsky.app/profile/${post.author.handle}/post/$postUri",
                score = post.likeCount + post.repostCount + post.replyCount,
                numComments = post.replyCount,
                createdAtIso = post.record.createdAt ?: post.indexedAt,
                rawJson = null,
                sourceKind = kind
            )
        }
    }

    /** Detect if a post is asking for recommendations/lists rather than providing one. */
    private fun isRequestStylePost(text: String): Boolean {
        val lower = text.lowercase().trim()
        return REQUEST_STYLE.containsMatchIn(lower) ||
            TOP_N_PATTERN.containsMatchIn(lower)
    }

    /** Recursively collect text from self-replies (same author replying to themselves). */
    private fun collectSelfReplies(thread: BlueskyThreadView, authorHandle: String): List<String> {
        val results = mutableListOf<String>()
        for (reply in thread.replies) {
            if (reply.post.author.handle == authorHandle) {
                results += reply.post.record.text
                results += collectSelfReplies(reply, authorHandle)
            }
        }
        return results
    }

    /** Collect top-level replies from OTHER users (sorted by engagement). */
    private fun collectOtherReplies(thread: BlueskyThreadView, authorHandle: String, limit: Int = 30): List<String> {
        val results = mutableListOf<Pair<String, Int>>()
        for (reply in thread.replies) {
            if (reply.post.author.handle != authorHandle) {
                val score = reply.post.likeCount + reply.post.repostCount + reply.post.replyCount
                results += reply.post.record.text to score
            }
        }
        return results.sortedByDescending { it.second }.take(limit).map { it.first }
    }

    private companion object {
        val REQUEST_STYLE = Regex(
            "(?i)\\b(name your|share your|list your|give me your|what are your|what's your|drop your|" +
                "recommend|suggestion|looking for|what should i watch|what to watch|" +
                "favorite|favourite|best|top|rank|tier list|gut instinct)" +
                "\\b"
        )
        val TOP_N_PATTERN = Regex(
            "(?i)\\d+\\s+(?:top|favorite|favourite|best|must)\\b"
        )
    }
}

class BlueskyApi(
    private val client: HttpClient,
    private val viaDevProxy: Boolean = false,
    private val accessJwt: String = ""
) {
    private val base = if (viaDevProxy) "/bluesky" else "https://bsky.social"

    /** Pagination tracking — populated after searchPostsWithFallbacks. */
    var lastQueriesTried: Int = 0
        private set
    var lastPagesFetched: Int = 0
        private set
    var lastPostsEvaluated: Int = 0
        private set

    /**
     * Single page of search results. Returns posts and an optional cursor for the next page.
     */
    suspend fun searchPosts(query: String, limit: Int = 50, cursor: String? = null): Pair<List<BlueskyPostView>, String?> {
        val response = client.get("$base/xrpc/app.bsky.feed.searchPosts") {
            if (accessJwt.isNotBlank()) bearerAuth(accessJwt)
            parameter("q", query.trim().ifBlank { "movies" })
            parameter("limit", limit.coerceIn(1, 100))
            parameter("sort", "top")
            parameter("lang", "en")
            if (cursor != null) parameter("cursor", cursor)
        }.body<BlueskySearchPostsResponse>()
        return response.posts to response.cursor
    }

    /**
     * Paginated search: fetches up to [maxPages] pages for a single query.
     * Stops early if no cursor is returned or no new posts are found.
     */
    suspend fun searchPostsPaginated(query: String, limit: Int = 50, maxPages: Int = 2): List<BlueskyPostView> {
        val allPosts = mutableListOf<BlueskyPostView>()
        var cursor: String? = null
        repeat(maxPages) { page ->
            val (posts, nextCursor) = searchPosts(query, limit, cursor)
            if (posts.isEmpty()) return@repeat
            allPosts += posts
            lastPagesFetched++
            cursor = nextCursor
            if (cursor == null) return@repeat
        }
        return allPosts
    }

    suspend fun getPostThread(uri: String, depth: Int = 6): BlueskyThreadView =
        client.get("$base/xrpc/app.bsky.feed.getPostThread") {
            if (accessJwt.isNotBlank()) bearerAuth(accessJwt)
            parameter("uri", uri)
            parameter("depth", depth.coerceIn(0, 100))
        }.body<BlueskyThreadResponse>().thread

    /**
     * Searches across primary + fallback queries, aggregating all results instead
     * of early-terminating on the first query that returns posts. Deduplicates by
     * URI and filters for list-worthy content.
     */
    suspend fun searchPostsWithFallbacks(
        primaryQuery: String,
        fallbackQueries: List<String>,
        limit: Int
    ): List<BlueskyPostView> {
        // Reset pagination tracking
        lastQueriesTried = 0
        lastPagesFetched = 0
        lastPostsEvaluated = 0

        val seenUris = mutableSetOf<String>()
        val aggregated = mutableListOf<BlueskyPostView>()

        for (query in listOf(primaryQuery).plus(fallbackQueries).distinct().filter { it.isNotBlank() }) {
            lastQueriesTried++
            val posts = searchPostsPaginated(query, limit, maxPages = 2)
            lastPostsEvaluated += posts.size
            for (post in posts) {
                if (seenUris.add(post.uri) && isLikelyListPost(post)) {
                    aggregated += post
                }
            }
        }
        return aggregated
    }

    /**
     * Relaxed filter: passes posts that have explicit list structure OR content
     * that the parser can extract titles from (quoted titles, year patterns,
     * media keywords with short lines). Rejects pure conversational requests
     * and metadata captions.
     */
    private fun isLikelyListPost(post: BlueskyPostView): Boolean {
        val text = post.record.text.trim()
        if (text.isBlank()) return false

        val lines = text.lines().map { it.trim() }.filter { it.isNotBlank() }
        val hasNumberedItems = lines.any { NUMBERED_ITEM.matches(it) }
        val hasBulletedItems = lines.any { BULLET_ITEM.matches(it) }

        // Explicit numbered/bullet structure — always pass
        if (hasNumberedItems || hasBulletedItems) return true

        // Quoted titles — parser can extract these
        val hasQuotedTitles = QUOTED_TITLE.containsMatchIn(text)
        if (hasQuotedTitles) return true

        // Title (year) patterns — parser can extract these
        val hasYearTitles = YEAR_TITLE_PATTERN.containsMatchIn(text)
        if (hasYearTitles) return true

        // Media keywords + multiple short lines — conversational list
        val hasMediaKeywords = MEDIA_KEYWORDS.containsMatchIn(text)
        val shortLines = lines.count { it.length in 3..60 }
        if (hasMediaKeywords && shortLines >= 3) return true

        return false
    }

    private companion object {
        val NUMBERED_ITEM = Regex("^\\s*\\d{1,3}\\s*[.)]\\s+.*")
        val BULLET_ITEM = Regex("^\\s*[-*•▪◦·→>]\\s+.*")
        val QUOTED_TITLE = Regex("[\"\u201C][^\"\u201D]{2,80}[\"\u201D]")
        val YEAR_TITLE_PATTERN = Regex("[A-Z][^()]{2,60}\\s*\\(\\d{4}\\)")
        val MEDIA_KEYWORDS = Regex("(?i)\\b(movie|film|show|anime|series|watch|director|actor)\\b")
    }
}

class BlueskySessionApi(
    private val client: HttpClient,
    private val viaDevProxy: Boolean = false
) {
    private val base = if (viaDevProxy) "/bluesky" else "https://bsky.social"

    suspend fun createSession(identifier: String, appPassword: String): BlueskySession =
        client.post("$base/xrpc/com.atproto.server.createSession") {
            contentType(ContentType.Application.Json)
            setBody(BlueskySessionRequest(identifier, appPassword))
        }.body()
}

@Serializable
data class BlueskySessionRequest(
    val identifier: String,
    val password: String
)

@Serializable
data class BlueskySession(
    val accessJwt: String,
    val refreshJwt: String? = null,
    val handle: String
)

@Serializable
data class BlueskySearchPostsResponse(
    val posts: List<BlueskyPostView> = emptyList(),
    val cursor: String? = null
)

@Serializable
data class BlueskyThreadResponse(
    val thread: BlueskyThreadView
)

@Serializable
data class BlueskyThreadView(
    val post: BlueskyPostView,
    val replies: List<BlueskyThreadView> = emptyList()
)

@Serializable
data class BlueskyPostView(
    val uri: String,
    val author: BlueskyAuthor,
    val record: BlueskyPostRecord,
    @SerialName("likeCount") val likeCount: Int = 0,
    @SerialName("repostCount") val repostCount: Int = 0,
    @SerialName("replyCount") val replyCount: Int = 0,
    val indexedAt: String? = null
)

@Serializable
data class BlueskyAuthor(
    val handle: String,
    val displayName: String? = null
)

@Serializable
data class BlueskyPostRecord(
    val text: String = "",
    val createdAt: String? = null
)

object SourceProviderFactory {
    fun of(kind: String, client: HttpClient, viaDevProxy: Boolean = false, accessJwt: String = ""): SourceProvider = when (kind.lowercase()) {
        "bluesky", "atproto" -> BlueskySourceProvider(client, viaDevProxy, accessJwt)
        else -> LemmySourceProvider(client, viaDevProxy)
    }
}
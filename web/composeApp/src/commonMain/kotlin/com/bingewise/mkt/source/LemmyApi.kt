package com.bingewise.mkt.source

import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.client.request.parameter
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Search result for a Lemmy community, normalized for dropdown display. */
data class LemmyCommunitySearchResult(
    val name: String,
    val instance: String,
    val title: String = "",
    val description: String = "",
    val subscribers: Int = 0
) {
    /** "name@instance" format used by the pipeline. */
    val qualifiedName: String get() = "!$name@$instance"
}

/** Minimal typed client for the Lemmy `/api/v3` surface. */
class LemmyApi(
    private val client: HttpClient,
    private val viaDevProxy: Boolean = false
) {

    suspend fun listCommunityTop(
        instance: String,
        communityName: String,
        limit: Int = 50
    ): List<LemmyPostView> {
        // Dev-server proxy mode routes /lemmy -> https://lemmy.world (fixed host),
        // so the instance arg is ignored there.
        val url = if (viaDevProxy) "/lemmy/api/v3/post/list"
                  else "https://$instance/api/v3/post/list"
        val response = client.get(url) {
            parameter("type_", "All")
            parameter("sort", "TopAll")
            parameter("limit", limit)
            parameter("community_name", communityName)
        }
        return response.body<LemmyPostListResponse>().posts
    }

    /**
     * Search for communities on a given instance.
     * Lemmy v3 `GET /api/v3/community/search` returns communities matching the query.
     */
    suspend fun searchCommunities(
        instance: String,
        query: String,
        limit: Int = 20
    ): List<LemmyCommunitySearchResult> {
        val url = if (viaDevProxy) "/lemmy/api/v3/community/search"
                  else "https://$instance/api/v3/community/search"
        val response = client.get(url) {
            parameter("q", query)
            parameter("type_", "All")
            parameter("sort", "TopAll")
            parameter("listing_type", "All")
            parameter("limit", limit.coerceIn(1, 50))
        }
        return response.body<LemmyCommunitySearchResponse>().communities.map { cv ->
            LemmyCommunitySearchResult(
                name = cv.community.name,
                instance = instance,
                title = cv.community.title,
                description = cv.community.description.orEmpty(),
                subscribers = cv.counts.subscribers
            )
        }
    }

    /** Top-level + nested comments for one post, best-first. Lemmy caps requests at 50. */
    suspend fun listComments(
        instance: String,
        postId: Int,
        limit: Int = 50,
        sort: String = "Top"
    ): List<LemmyCommentView> {
        val url = if (viaDevProxy) "/lemmy/api/v3/comment/list"
                  else "https://$instance/api/v3/comment/list"
        val response = client.get(url) {
            parameter("post_id", postId)
            parameter("type_", "All")
            parameter("sort", sort)
            parameter("limit", limit.coerceIn(1, 50))
        }
        return response.body<LemmyCommentListResponse>().comments
    }
}

@Serializable
data class LemmyCommentListResponse(
    @SerialName("comments") val comments: List<LemmyCommentView> = emptyList()
)

@Serializable
data class LemmyCommentView(
    @SerialName("comment") val comment: LemmyComment,
    @SerialName("creator") val creator: LemmyCreator,
    @SerialName("community") val community: LemmyCommunity = LemmyCommunity(name = "", actorId = ""),
    @SerialName("counts") val counts: LemmyCommentCounts = LemmyCommentCounts()
)

@Serializable
data class LemmyComment(
    @SerialName("id") val id: Int,
    @SerialName("post_id") val postId: Int = 0,
    /** Dot-separated chain, e.g. "0.5" = top-level, "0.5.12" = reply. Top-level iff one separator. */
    @SerialName("path") val path: String? = null,
    @SerialName("content") val content: String,
    @SerialName("removed") val removed: Boolean = false,
    @SerialName("deleted") val deleted: Boolean = false
)

@Serializable
data class LemmyCommentCounts(
    @SerialName("score") val score: Int = 0,
    @SerialName("child_count") val childCount: Int = 0
)

@Serializable
data class LemmyPostListResponse(
    @SerialName("posts") val posts: List<LemmyPostView> = emptyList()
)

@Serializable
data class LemmyPostView(
    @SerialName("post") val post: LemmyPost,
    @SerialName("creator") val creator: LemmyCreator,
    @SerialName("community") val community: LemmyCommunity,
    @SerialName("counts") val counts: LemmyCounts
)

@Serializable
data class LemmyPost(
    @SerialName("id") val id: Int,
    @SerialName("name") val name: String,
    @SerialName("body") val body: String? = null,
    @SerialName("url") val url: String? = null,
    @SerialName("published") val published: String? = null,
    @SerialName("deleted") val deleted: Boolean = false,
    @SerialName("removed") val removed: Boolean = false
)

@Serializable
data class LemmyCreator(
    @SerialName("id") val id: Int = 0,
    @SerialName("name") val name: String
)

@Serializable
data class LemmyCommunity(
    @SerialName("id") val id: Int = 0,
    @SerialName("name") val name: String,
    @SerialName("actor_id") val actorId: String
)

@Serializable
data class LemmyCounts(
    @SerialName("score") val score: Int = 0,
    @SerialName("comments") val comments: Int = 0,
    @SerialName("upvotes") val upvotes: Int = 0,
    @SerialName("downvotes") val downvotes: Int = 0
)

@Serializable
data class LemmyCommunitySearchResponse(
    @SerialName("communities") val communities: List<LemmyCommunityView> = emptyList()
)

@Serializable
data class LemmyCommunityView(
    @SerialName("community") val community: LemmyCommunityDetail,
    @SerialName("counts") val counts: LemmyCommunityCounts = LemmyCommunityCounts()
)

@Serializable
data class LemmyCommunityDetail(
    @SerialName("id") val id: Int = 0,
    @SerialName("name") val name: String,
    @SerialName("title") val title: String = "",
    @SerialName("description") val description: String? = null,
    @SerialName("actor_id") val actorId: String = "",
    @SerialName("icon") val icon: String? = null
)

@Serializable
data class LemmyCommunityCounts(
    @SerialName("subscribers") val subscribers: Int = 0,
    @SerialName("posts") val posts: Int = 0,
    @SerialName("comments") val comments: Int = 0
)
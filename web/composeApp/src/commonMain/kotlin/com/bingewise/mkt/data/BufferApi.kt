package com.bingewise.mkt.data

import io.ktor.client.HttpClient
import io.ktor.client.statement.bodyAsText
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.request.header
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.contentType
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

const val BUFFER_API_BASE = "https://api.buffer.com"

@Serializable
data class BufferProfile(
    val id: String = "",
    val service: String = "",
    @SerialName("formatted_username") val formattedUsername: String = ""
)

@Serializable
data class BufferCreateResult(
    val success: Boolean = false,
    val code: String? = null,
    val message: String? = null,
    val id: String? = null
)

/** Network-specific extras for createPost (`metadata` on the mutation). */
data class BufferPostMeta(
    val pinterestBoardId: String? = null,
    val pinterestTitle: String? = null,
    val pinterestUrl: String? = null,
    val tiktokTitle: String? = null,
    val instagramPostType: String? = null,
    val instagramShouldShareToFeed: Boolean = true,
    val instagramFirstComment: String? = null
)

@Serializable
data class GqlRequest(val query: String, val variables: JsonObject? = null)

@Serializable
data class GqlError(val message: String = "")

@Serializable
data class AccountResponse(val data: AccountData? = null, val errors: List<GqlError>? = null)

@Serializable
data class AccountData(val account: AccountNode? = null)

@Serializable
data class AccountNode(val organizations: List<Organization> = emptyList())

@Serializable
data class Organization(val id: String)

@Serializable
data class ChannelsResponse(val data: ChannelsData? = null, val errors: List<GqlError>? = null)

@Serializable
data class ChannelsData(val channels: List<ChannelNode> = emptyList())

@Serializable
data class ChannelNode(val id: String, val service: String = "", val name: String = "")

@Serializable
data class ChannelQueryResponse(val data: ChannelQueryData? = null, val errors: List<GqlError>? = null)

@Serializable
data class ChannelQueryData(val channel: QueriedChannel? = null)

@Serializable
data class QueriedChannel(val metadata: ChannelMeta? = null)

@Serializable
data class ChannelMeta(val boards: List<PinterestBoard> = emptyList())

@Serializable
data class PinterestBoard(@SerialName("serviceId") val serviceId: String = "")

@Serializable
data class CreatePostResponse(val data: CreatePostData? = null, val errors: List<GqlError>? = null)

@Serializable
data class CreatePostData(val createPost: CreatePostUnion? = null)

@Serializable
data class CreatePostUnion(val post: CreatedPost? = null, val message: String? = null)

@Serializable
data class CreatedPost(val id: String, val status: String? = null, val text: String? = null)

internal const val ACCOUNT_QUERY = """query { account { id email organizations { id name } } }"""

internal const val CHANNELS_QUERY =
    """query Channels(${'$'}orgId: OrganizationId!) { channels(input: { organizationId: ${'$'}orgId }) { id service name } }"""

internal const val CHANNEL_QUERY =
    """query Channel(${'$'}channelId: ChannelId!) { channel(input: { id: ${'$'}channelId }) { metadata { ... on PinterestMetadata { boards { serviceId } } } } }"""

internal const val CREATE_POST_MUTATION =
    """mutation CreatePost(${'$'}input: CreatePostInput!) { createPost(input: ${'$'}input) { ... on PostActionSuccess { post { id status text } } ... on MutationError { message } } }"""

internal fun parseOrganizations(raw: String): List<String> {
    val json = Json { ignoreUnknownKeys = true }
    val response = json.decodeFromString<AccountResponse>(raw)
    val error = response.errors?.firstOrNull()?.message
    if (error != null) throw IllegalStateException("Buffer: $error")
    return response.data?.account?.organizations?.map { it.id }
        ?: throw IllegalStateException("Buffer: unexpected response")
}

internal fun parseChannels(raw: String): List<BufferProfile> {
    val json = Json { ignoreUnknownKeys = true }
    val response = json.decodeFromString<ChannelsResponse>(raw)
    val error = response.errors?.firstOrNull()?.message
    if (error != null) throw IllegalStateException("Buffer: $error")
    return response.data?.channels?.map { BufferProfile(it.id, it.service, it.name) }
        ?: throw IllegalStateException("Buffer: unexpected response")
}

internal fun parsePinterestBoards(raw: String): List<String> {
    val json = Json { ignoreUnknownKeys = true }
    val response = json.decodeFromString<ChannelQueryResponse>(raw)
    val error = response.errors?.firstOrNull()?.message
    if (error != null) throw IllegalStateException("Buffer: $error")
    return response.data?.channel?.metadata?.boards?.map { it.serviceId }.orEmpty()
}

internal fun parseCreatePost(raw: String): BufferCreateResult {
    val json = Json { ignoreUnknownKeys = true }
    val response = json.decodeFromString<CreatePostResponse>(raw)
    val union = response.data?.createPost
    val post = union?.post
    if (post != null) return BufferCreateResult(success = true, id = post.id)
    union?.message?.let { return BufferCreateResult(success = false, message = it) }
    response.errors?.firstOrNull()?.message?.let { return BufferCreateResult(success = false, message = it) }
    return BufferCreateResult(success = false, message = "unexpected Buffer response: $raw")
}

/** Builds the `CreatePostInput` variables payload (pure — unit tested). */
internal fun createPostInput(
    channelId: String,
    text: String,
    mediaUrls: List<String>,
    scheduledAtIso: String?,
    meta: BufferPostMeta = BufferPostMeta()
): JsonObject = buildJsonObject {
    put("channelId", channelId)
    put("text", text)
    put("schedulingType", "automatic")
    put("mode", if (scheduledAtIso == null) "addToQueue" else "customScheduled")
    scheduledAtIso?.let { put("dueAt", it) }
    putJsonArray("assets") {
        mediaUrls.forEach { url ->
            add(buildJsonObject { putJsonObject("image") { put("url", url) } })
        }
    }
    val hasMeta = meta.pinterestBoardId != null || !meta.tiktokTitle.isNullOrBlank() || meta.instagramPostType != null
    if (hasMeta) {
        putJsonObject("metadata") {
            meta.pinterestBoardId?.let { boardId ->
                putJsonObject("pinterest") {
                    put("boardServiceId", boardId)
                    meta.pinterestTitle?.takeIf { it.isNotBlank() }?.let { put("title", it) }
                    meta.pinterestUrl?.takeIf { it.isNotBlank() }?.let { put("url", it) }
                }
            }
            meta.tiktokTitle?.takeIf { it.isNotBlank() }?.let { title ->
                putJsonObject("tiktok") { put("title", title) }
            }
            meta.instagramPostType?.let { type ->
                putJsonObject("instagram") {
                    put("type", type)
                    put("shouldShareToFeed", meta.instagramShouldShareToFeed)
                    meta.instagramFirstComment?.takeIf { it.isNotBlank() }?.let { put("firstComment", it) }
                }
            }
        }
    }
}

/**
 * Buffer GraphQL client. The token is a personal API key from
 * https://publish.buffer.com/settings/api, sent as `Authorization: Bearer`.
 *
 * Browsers can't reach api.buffer.com directly (no CORS headers), so the default
 * base is the webpack dev-server proxy at `/buffer` (see build.gradle.kts).
 */
class BufferApi(
    private val client: HttpClient,
    private val token: String,
    private val viaDevProxy: Boolean = true
) {
    private val base = if (viaDevProxy) "/buffer" else BUFFER_API_BASE

    private suspend fun gql(query: String, variables: JsonObject? = null): String =
        client.post(base) {
            contentType(ContentType.Application.Json)
            header(HttpHeaders.Authorization, "Bearer $token")
            setBody(GqlRequest(query, variables))
        }.bodyAsText()

    /** Connected Buffer channels mapped to the legacy profile shape (service matching). */
    suspend fun profiles(): List<BufferProfile> {
        val orgId = parseOrganizations(gql(ACCOUNT_QUERY)).firstOrNull()
            ?: throw IllegalStateException("Buffer: account has no organization")
        return parseChannels(
            gql(CHANNELS_QUERY, buildJsonObject { put("orgId", orgId) })
        )
    }

    /** Board ids for a Pinterest channel — required (`boardServiceId`) when creating a pin. */
    suspend fun pinterestBoards(channelId: String): List<String> =
        parsePinterestBoards(gql(CHANNEL_QUERY, buildJsonObject { put("channelId", channelId) }))

    /**
     * Creates a post for one channel.
     * @param mediaUrls public https URLs (Cloudinary) — Buffer fetches them itself.
     * @param scheduledAtIso null = add to the channel's Buffer queue.
     * @param linkUrl appended to the post text (legacy link_url has no GraphQL equivalent).
     */
    suspend fun schedule(
        profileId: String,
        text: String,
        mediaUrls: List<String>,
        scheduledAtIso: String? = null,
        linkUrl: String? = null,
        meta: BufferPostMeta = BufferPostMeta()
    ): BufferCreateResult {
        val fullText = if (linkUrl.isNullOrBlank()) text else text.trimEnd() + "\n" + linkUrl
        val variables = buildJsonObject {
            put("input", createPostInput(profileId, fullText, mediaUrls, scheduledAtIso, meta))
        }
        return parseCreatePost(gql(CREATE_POST_MUTATION, variables))
    }
}

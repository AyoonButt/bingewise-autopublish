package com.bingewise.mkt.local.config

import com.bingewise.mkt.data.WatchlistApi
import com.bingewise.mkt.local.db.KvMetaRepo
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.util.epochMillis
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/**
 * Reads/writes pipeline config through `kv_meta` (see `project_schema_plan.md` §4.2).
 */
class StudioConfig(private val db: StudioDb) {
    private val kv = KvMetaRepo(db)
    private val json = Json { ignoreUnknownKeys = true }

    suspend fun tmdbApiKey(): String = BuildSecrets.TMDB_API_KEY
    suspend fun setTmdbApiKey(key: String) { /* ignored, read from local.properties */ }

    /** Route Lemmy/TMDB calls through the dev-server proxy (sidecar) to dodge CORS. */
    suspend fun viaDevProxy(): Boolean = true
    suspend fun setViaDevProxy(on: Boolean) = kv.set(NETWORK_PROXY, if (on) "true" else "false")

    suspend fun namespace(): String = kv.get(NAMESPACE) ?: DEFAULT_NAMESPACE

    suspend fun sampleCredentials(): Pair<String, String> =
        (kv.get(AUTH_USERNAME) ?: "sample") to (kv.get(AUTH_PASSWORD) ?: "B@rca2131fcb")

    suspend fun setSampleCredentials(username: String, password: String) {
        kv.set(AUTH_USERNAME, username)
        kv.set(AUTH_PASSWORD, password)
    }

    suspend fun blueskyHandle(): String = kv.get(BLUESKY_HANDLE)?.takeIf { it.isNotBlank() } ?: BuildSecrets.BLUESKY_HANDLE
    suspend fun blueskyAppPassword(): String = kv.get(BLUESKY_APP_PASSWORD)?.takeIf { it.isNotBlank() } ?: BuildSecrets.BLUESKY_APP_PASSWORD
    suspend fun blueskyAccessJwt(): String = kv.get(BLUESKY_ACCESS_JWT) ?: ""

    suspend fun setBlueskyCredentials(handle: String, appPassword: String) {
        kv.set(BLUESKY_HANDLE, handle.trim())
        kv.set(BLUESKY_APP_PASSWORD, appPassword.trim())
        kv.set(BLUESKY_ACCESS_JWT, "")
    }

    suspend fun setBlueskyAccessJwt(accessJwt: String) = kv.set(BLUESKY_ACCESS_JWT, accessJwt)

    /** Community seed list as "community@instance" entries ("!movies@lemmy.world"). */
    suspend fun communitySeed(): List<String> {
        val raw = kv.get(COMMUNITY_SEED) ?: return defaultSeed()
        return runCatching { json.decodeFromString<List<String>>(raw) }.getOrElse { defaultSeed() }
    }

    suspend fun setCommunitySeed(entries: List<String>) =
        kv.set(COMMUNITY_SEED, json.encodeToString(entries))

    /** Last selected Lemmy community for the pipeline UI. */
    suspend fun selectedLemmyCommunity(): String = kv.get(LEMMY_COMMUNITY) ?: defaultLemmyCommunity()
    suspend fun setSelectedLemmyCommunity(community: String) = kv.set(LEMMY_COMMUNITY, community)

    /** Last community-seed health check, set by CommunitySeedService.refresh(). */
    suspend fun getSeedHealth(): List<CommunityHealth> {
        val raw = kv.get(SEED_HEALTH) ?: return emptyList()
        return runCatching { json.decodeFromString<List<CommunityHealth>>(raw) }.getOrElse { emptyList() }
    }

    suspend fun setSeedHealth(health: List<CommunityHealth>) =
        kv.set(SEED_HEALTH, json.encodeToString(health))

    suspend fun touchIngestRun() = kv.set(INGEST_LAST_RUN, epochMillis().toString())

    suspend fun ingestLastRun(): Long? = kv.get(INGEST_LAST_RUN)?.toLongOrNull()

    /** TasteDive API key (free key from tastedive.com, set in local.properties). */
    suspend fun tasteDiveApiKey(): String = BuildSecrets.TASTEDIVE_API_KEY
    suspend fun setTasteDiveApiKey(key: String) { /* ignored, read from local.properties */ }

    /** Buffer access token (set in local.properties as `buffer.apiKey`). */
    suspend fun bufferAccessToken(): String = BuildSecrets.BUFFER_API_KEY

    /** Cached app access token with expiry (avoids repeated logins). */
    suspend fun appAccessToken(): String? = kv.get(APP_ACCESS_TOKEN)
    suspend fun appTokenExpiresAt(): Long = kv.get(APP_TOKEN_EXPIRES)?.toLongOrNull() ?: 0
    suspend fun setAppAccessToken(token: String, expiresInSeconds: Long) {
        kv.set(APP_ACCESS_TOKEN, token)
        kv.set(APP_TOKEN_EXPIRES, (epochMillis() + expiresInSeconds * 1000).toString())
    }

    /** Returns a valid token, refreshing if expired or missing. */
    suspend fun getOrRefreshAppToken(client: io.ktor.client.HttpClient): String {
        val cached = appAccessToken()
        val expiresAt = appTokenExpiresAt()
        if (!cached.isNullOrBlank() && epochMillis() < expiresAt) return cached
        val (u, p) = sampleCredentials()
        val response = WatchlistApi(client).login(u, p)
        setAppAccessToken(response.accessToken, response.expiresIn.toLong())
        return response.accessToken
    }

    /** Cloudinary credentials for hosting generated PNGs (signed uploads). */
    suspend fun cloudinaryCloudName(): String = BuildSecrets.CLOUDINARY_CLOUD_NAME
    suspend fun cloudinaryApiKey(): String = BuildSecrets.CLOUDINARY_API_KEY
    suspend fun cloudinaryApiSecret(): String = BuildSecrets.CLOUDINARY_API_SECRET

    companion object {
        private const val NETWORK_PROXY = "network.dev_proxy"
        private const val NAMESPACE = "auth.namespace"
        private const val DEFAULT_NAMESPACE = "dev"
        private const val AUTH_USERNAME = "auth.sample.username"
        private const val AUTH_PASSWORD = "auth.sample.password"
        private const val BLUESKY_HANDLE = "bluesky.handle"
        private const val BLUESKY_APP_PASSWORD = "bluesky.app_password"
        private const val BLUESKY_ACCESS_JWT = "bluesky.access_jwt"
        private const val COMMUNITY_SEED = "community.seed"
        private const val SEED_HEALTH = "community.seed.health"
        private const val INGEST_LAST_RUN = "ingest.last_run"
        private const val LEMMY_COMMUNITY = "lemmy.community"
        private const val TASTEDIVE_API_KEY = "tastedive.api_key"
        private const val APP_ACCESS_TOKEN = "auth.app.access_token"
        private const val APP_TOKEN_EXPIRES = "auth.app.token_expires"

        private fun defaultSeed(): List<String> = listOf(
            "!movies@lemmy.world",
            "!film@lemmy.world",
            "!truemovies@lemmy.world"
        )

        private fun defaultLemmyCommunity(): String = "!movies@lemmy.world"
    }
}

@kotlinx.serialization.Serializable
data class CommunityHealth(
    val community: String,       // "!movies@lemmy.world"
    val reachable: Boolean,
    val posts: Int = 0,
    val topScore: Int = 0,
    val topPost: String? = null,
    val error: String? = null,
    val checkedAt: Long = 0
)
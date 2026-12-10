package com.bingewise.mkt.publish

import com.bingewise.mkt.local.config.CommunityHealth
import com.bingewise.mkt.local.config.StudioConfig
import com.bingewise.mkt.local.db.StudioDb
import com.bingewise.mkt.local.util.epochMillis
import com.bingewise.mkt.source.LemmyApi
import io.ktor.client.HttpClient

/**
 * Weekly-cadence community seed refresh: pings each seeded community through the
 * Lemmy client and records reachability + top-post signal in `community.seed.health`.
 * (Populating the seed itself from a lemmyverse dump is refused only because there's
 * no stable public dump endpoint; the hand-curated defaults stand until one lands.)
 */
class CommunitySeedService(
    private val client: HttpClient,
    private val db: StudioDb
) {
    suspend fun refresh(viaDevProxy: Boolean): List<CommunityHealth> {
        val config = StudioConfig(db)
        val lemmy = LemmyApi(client, viaDevProxy)
        val health = config.communitySeed().map { seed ->
            val (name, instance) = parse(seed)
            val check = runCatching { lemmy.listCommunityTop(instance, name, limit = 1) }
            check.fold(
                onSuccess = { list ->
                    CommunityHealth(
                        community = seed,
                        reachable = true,
                        posts = list.size,
                        topScore = list.firstOrNull()?.counts?.score ?: 0,
                        topPost = list.firstOrNull()?.post?.name,
                        checkedAt = epochMillis()
                    )
                },
                onFailure = { e ->
                    CommunityHealth(
                        community = seed,
                        reachable = false,
                        error = e.message ?: e::class.simpleName,
                        checkedAt = epochMillis()
                    )
                }
            )
        }
        config.setSeedHealth(health)
        return health
    }

    private fun parse(seed: String): Pair<String, String> {
        val normalized = seed.trim().removePrefix("!")
        val at = normalized.indexOf('@')
        return if (at > 0) normalized.substring(0, at).trim() to normalized.substring(at + 1).trim()
        else normalized to "lemmy.world"
    }
}
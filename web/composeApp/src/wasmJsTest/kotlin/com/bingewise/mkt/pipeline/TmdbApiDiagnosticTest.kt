package com.bingewise.mkt.pipeline

import com.bingewise.mkt.data.platformHttpClient
import com.bingewise.mkt.local.config.BuildSecrets
import com.bingewise.mkt.source.TmdbApi
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertTrue

/**
 * Diagnostic test that actually calls the TMDB API to understand why certain
 * titles get 0.0 match quality. Logs what TMDB returns for each query.
 *
 * Run: ./gradlew :composeApp:wasmJsBrowserTest --tests "*TmdbApiDiagnostic*"
 */
class TmdbApiDiagnosticTest {

    private val parser = LemmyListParser()

    // Titles from the pipeline logs that got 0.0 match quality
    private val failingTitles = listOf(
        "anime",
        "Silver Tier",
        "Gold Tier",
        "the origin (anime)",
        "SHIN-CHAN",
        "One Piece",
        "Pandora Hearts",
        "Chainsaw Man",
        "Code Geass",
        "Akiba Maid War",
        "work out",
        "Best Anime Movies from the 80s",
        "The Matrix",
        "t say it",
        "problematic",
        "Friday: Off",
        "Pronouns: He/him"
    )

    @Test
    fun diagnoseTmdbSearchForFailingTitles() = runTest {
        val client = platformHttpClient()
        val tmdb = TmdbApi(client, BuildSecrets.TMDB_API_KEY, viaDevProxy = false)
        val results = mutableListOf<String>()
        var searchSuccesses = 0
        var searchFailures = 0
        var matchSuccesses = 0
        var matchFailures = 0

        for (title in failingTitles) {
            results.add("\n--- Query: \"$title\" ---")

            try {
                // Search movies
                val movieHits = tmdb.searchMovie(title, null)
                results.add("  Movie results: ${movieHits.size}")
                movieHits.take(3).forEach { hit ->
                    val matchScore = parser.resolveMatch(title, hit.displayTitle())
                    results.add("    [movie] '${hit.displayTitle()}' (id=${hit.id}, year=${hit.year()}) → match=$matchScore")
                    if (matchScore > 0.0) matchSuccesses++ else matchFailures++
                }

                // Search TV
                val tvHits = tmdb.searchTv(title, null)
                results.add("  TV results: ${tvHits.size}")
                tvHits.take(3).forEach { hit ->
                    val matchScore = parser.resolveMatch(title, hit.displayTitle())
                    results.add("    [tv] '${hit.displayTitle()}' (id=${hit.id}, year=${hit.year()}) → match=$matchScore")
                    if (matchScore > 0.0) matchSuccesses++ else matchFailures++
                }

                if (movieHits.isEmpty() && tvHits.isEmpty()) {
                    results.add("  *** NO RESULTS FROM TMDB ***")
                    searchFailures++
                } else {
                    searchSuccesses++
                }
            } catch (e: Exception) {
                results.add("  *** EXCEPTION: ${e.message} ***")
                searchFailures++
            }
        }

        // Summary
        results.add("\n\n=== SUMMARY ===")
        results.add("Titles tested: ${failingTitles.size}")
        results.add("Search successes: $searchSuccesses, failures: $searchFailures")
        results.add("Match successes: $matchSuccesses, failures: $matchFailures")

        val report = results.joinToString("\n")
        println(report)

        assertTrue(searchFailures < failingTitles.size / 2, "Too many TMDB search failures ($searchFailures/${failingTitles.size}). API may be down.\n$report")
    }

    @Test
    fun diagnoseResolveMatchForKnownTitles() = runTest {
        // Test resolveMatch directly with known TMDB titles to verify scoring
        val testPairs = listOf(
            "One Piece" to "One Piece",
            "Chainsaw Man" to "Chainsaw Man",
            "Code Geass" to "Code Geass: Lelouch of the Rebellion",
            "Pandora Hearts" to "Pandora Hearts",
            "The Matrix" to "The Matrix",
            "SHIN-CHAN" to "Crayon Shin-chan",
            "Akiba Maid War" to "Akiba Maid War",
            "anime" to "Anime",
            "the origin (anime)" to "The Origin",
            "Best Anime Movies from the 80s" to "Best Anime Movies"
        )

        val results = mutableListOf<String>()
        var passCount = 0
        var failCount = 0

        for ((query, tmdbTitle) in testPairs) {
            val score = parser.resolveMatch(query, tmdbTitle)
            val status = if (score >= 0.5) "PASS" else "FAIL"
            if (score >= 0.5) passCount++ else failCount++
            results.add("  [$status] '$query' vs '$tmdbTitle' → score=$score")
        }

        results.add("\n  Pass: $passCount, Fail: $failCount")
        val report = results.joinToString("\n")
        println(report)
    }
}

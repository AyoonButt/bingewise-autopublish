package com.bingewise.mkt.pipeline

import kotlin.test.Test
import kotlin.test.assertTrue

/**
 * Diagnostic test that traces the full resolution pipeline for realistic
 * social media content. Feeds posts through the parser, runs dice coefficient
 * against expected TMDB titles, and reports exactly where/why items fail.
 *
 * Run: ./gradlew :composeApp:wasmJsBrowserTest --tests "*TmdbResolutionDiagnostic*"
 */
class TmdbResolutionDiagnosticTest {

    private val parser = LemmyListParser()
    private val blueskyParser = BlueskyListParser()

    // Realistic social media posts that the pipeline would actually encounter
    private val testCases = listOf(
        // === STRUCTURED LISTS (numbered/bulleted) ===
        TestCase(
            label = "Numbered list — exact titles",
            source = "Top 5 sci-fi:\n1. Blade Runner 2049\n2. Interstellar\n3. The Matrix\n4. Arrival\n5. Ex Machina",
            expectedTmdbTitles = listOf(
                "Blade Runner 2049", "Interstellar", "The Matrix", "Arrival", "Ex Machina"
            )
        ),
        TestCase(
            label = "Numbered list — titles with year",
            source = "Best films:\n1. The Matrix (1999)\n2. Inception (2010)\n3. Parasite (2019)",
            expectedTmdbTitles = listOf("The Matrix", "Inception", "Parasite")
        ),
        TestCase(
            label = "Bulleted list",
            source = "Must-watch horror:\n* Hereditary\n* Midsommar\n* The Witch\n* It Follows",
            expectedTmdbTitles = listOf("Hereditary", "Midsommar", "The Witch", "It Follows")
        ),

        // === BLUESKY CONVERSATIONAL POSTS ===
        TestCase(
            label = "Bluesky quoted titles",
            source = "Some of my favorites: \"The Grand Budapest Hotel\", \"Moonlight\", \"Lady Bird\"",
            expectedTmdbTitles = listOf("The Grand Budapest Hotel", "Moonlight", "Lady Bird"),
            parser = ParserType.BLUESKY
        ),
        TestCase(
            label = "Bluesky comma-separated",
            source = "My top 3: The Matrix, Inception, Interstellar",
            expectedTmdbTitles = listOf("The Matrix", "Inception", "Interstellar"),
            parser = ParserType.BLUESKY
        ),
        TestCase(
            label = "Bluesky year pattern",
            source = "Loved these recently: Dune (2021), Everything Everywhere All at Once (2022)",
            expectedTmdbTitles = listOf("Dune", "Everything Everywhere All at Once"),
            parser = ParserType.BLUESKY
        ),

        // === ANCHORED HARVEST (comment-based) ===
        TestCase(
            label = "Anchored comments — clean titles",
            source = "The Shawshank Redemption",
            expectedTmdbTitles = listOf("The Shawshank Redemption"),
            parser = ParserType.ANCHORED
        ),
        TestCase(
            label = "Anchored comments — possessive title",
            source = "Howl's Moving Castle",
            expectedTmdbTitles = listOf("Howl's Moving Castle"),
            parser = ParserType.ANCHORED
        ),
        TestCase(
            label = "Anchored comments — short title",
            source = "Alien",
            expectedTmdbTitles = listOf("Alien"),
            parser = ParserType.ANCHORED
        ),

        // === EDGE CASES — KNOWN PROBLEMATIC ===
        TestCase(
            label = "Single-word title 'It'",
            source = "1. It\n2. Hereditary\n3. The Conjuring",
            expectedTmdbTitles = listOf("It", "Hereditary", "The Conjuring")
        ),
        TestCase(
            label = "Title with abbreviation",
            source = "1. Dr. Strangelove\n2. Mr. Smith Goes to Washington",
            expectedTmdbTitles = listOf("Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb", "Mr. Smith Goes to Washington")
        ),
        TestCase(
            label = "Title with apostrophe",
            source = "1. Schindler's List\n2. It's a Wonderful Life",
            expectedTmdbTitles = listOf("Schindler's List", "It's a Wonderful Life")
        ),
        TestCase(
            label = "Non-English title",
            source = "1. Crouching Tiger, Hidden Dragon\n2. Amélie\n3. City of God",
            expectedTmdbTitles = listOf("Crouching Tiger, Hidden Dragon", "Amélie", "Cidade de Deus")
        ),
        TestCase(
            label = "Title with number prefix",
            source = "1. 2001: A Space Odyssey\n2. 12 Angry Men\n3. 42",
            expectedTmdbTitles = listOf("2001: A Space Odyssey", "12 Angry Men", "42")
        ),
        TestCase(
            label = "Descriptive fragment (should be rejected)",
            source = "Crime movie recommendations:\n1. Brutal horror-comedy shot in Australia\n2. Authorized musician biopic",
            expectedTmdbTitles = emptyList(),
            shouldParse = false
        ),
        TestCase(
            label = "Conversational post (should be rejected)",
            source = "Just watched The Matrix and it was amazing!",
            expectedTmdbTitles = emptyList(),
            shouldParse = false,
            parser = ParserType.BLUESKY
        ),
        TestCase(
            label = "Plural/singular mismatch",
            source = "1. Alien\n2. Terminator\n3. Rambo",
            expectedTmdbTitles = listOf("Alien", "Terminator 2: Judgment Day", "Rambo: First Blood Part II"),
            note = "TMDB may return different titles than expected"
        )
    )

    @Test
    fun diagnoseResolutionPipeline() {
        val results = mutableListOf<String>()
        var totalItems = 0
        var parsePass = 0
        var parseFail = 0
        var dicePass = 0
        var diceFail = 0
        var thresholdFail = 0

        for (tc in testCases) {
            results.add("\n=== ${tc.label} ===")
            results.add("Source: ${tc.source.take(80)}${if (tc.source.length > 80) "..." else ""}")

            // Step 1: Parse
            val picks = when (tc.parser) {
                ParserType.LEMMY -> parser.parseList(tc.source)
                ParserType.BLUESKY -> blueskyParser.parseList(tc.source)
                ParserType.ANCHORED -> listOf(
                    ParsedPick(1, tc.source, tc.source.trim(), null, 0.8)
                )
            }

            if (!tc.shouldParse) {
                if (picks.isEmpty()) {
                    results.add("  PARSE: Correctly rejected (0 items)")
                    parsePass++
                } else {
                    results.add("  PARSE: FAIL — expected rejection but got ${picks.size} items:")
                    picks.forEach { p -> results.add("    - '${p.titleCandidate}'") }
                    parseFail++
                }
            } else {
                results.add("  PARSE: ${picks.size} items extracted")
                if (picks.isEmpty()) {
                    results.add("  FAIL: Parser returned 0 items for a list that should have items")
                    parseFail++
                } else {
                    parsePass++
                }

                // Step 2: Dice coefficient against expected TMDB titles
                for ((i, pick) in picks.withIndex()) {
                    totalItems++
                    val expectedTitle = tc.expectedTmdbTitles.getOrNull(i)
                    if (expectedTitle == null) {
                        results.add("    '${pick.titleCandidate}' → no expected TMDB title to match against")
                        continue
                    }

                    val score = parser.resolveMatch(pick.titleCandidate, expectedTitle)
                    val tokensA = tokens(pick.titleCandidate)
                    val tokensB = tokens(expectedTitle)
                    val intersection = tokensA.intersect(tokensB)

                    val threshold = if (pick.parsedMediaType == "tv") LemmyListParser.TV_THRESHOLD else LemmyListParser.MOVIE_THRESHOLD
                    val autoApproved = score >= threshold

                    if (score > 0.0) {
                        dicePass++
                    } else {
                        diceFail++
                    }
                    if (!autoApproved && score > 0.0) {
                        thresholdFail++
                    }

                    val status = when {
                        autoApproved -> "AUTO"
                        score > 0.0 -> "PENDING"
                        else -> "UNRESOLVED"
                    }

                    val scoreStr = (kotlin.math.round(score * 100) / 100).toString()
                    results.add(
                        "    '${pick.titleCandidate}' → '$expectedTitle' " +
                            "dice=$scoreStr threshold=$threshold $status" +
                            " tokens(query)=$tokensA tokens(tmdb)=$tokensB common=$intersection"
                    )
                }
            }
        }

        // Summary
        results.add("\n=== SUMMARY ===")
        results.add("Test cases: ${testCases.size}")
        results.add("Parse: $parsePass passed, $parseFail failed")
        results.add("Dice: $dicePass non-zero, $diceFail zero-score")
        results.add("Threshold: $thresholdFail scored >0 but below auto-approval")
        results.add("Total items: $totalItems")

        // Print for visibility
        val report = results.joinToString("\n")
        println(report)

        // Assertions
        assertTrue(parseFail == 0, "Parse failures detected:\n${results.filter { it.contains("FAIL") }.joinToString("\n")}")
        assertTrue(
            diceFail < totalItems / 2,
            "Too many zero-score dice matches ($diceFail/$totalItems). Root cause: token mismatch.\n$report"
        )
    }

    @Test
    fun diagnoseTokenMismatchPatterns() {
        val results = mutableListOf<String>()
        results.add("\n=== TOKEN MISMATCH PATTERN ANALYSIS ===")

        // Test specific token failure patterns
        val patterns = listOf(
            // Singular vs plural
            Pair("Alien", "Aliens"),
            Pair("Terminator", "Terminator 2: Judgment Day"),
            Pair("Rambo", "First Blood"),

            // Articles/prepositions dropped
            Pair("The Matrix", "Matrix"),
            Pair("A Ghost Story", "Ghost Story"),

            // Possessive forms
            Pair("Schindler's List", "Schindlers List"),
            Pair("It's a Wonderful Life", "It Is a Wonderful Life"),

            // Abbreviations
            Pair("Dr. Strangelove", "Doctor Strangelove"),
            Pair("Mr. Smith Goes to Washington", "Mister Smith Goes to Washington"),

            // Subtitle mismatch
            Pair("Blade Runner 2049", "Blade Runner"),
            Pair("The Dark Knight", "Batman Begins"),

            // Single word vs multi-word
            Pair("It", "It"),
            Pair("Us", "Us"),

            // Non-ASCII
            Pair("Amélie", "Amelie"),
            Pair("Cidade de Deus", "City of God"),
        )

        var zeroCount = 0
        var lowCount = 0
        var goodCount = 0

        for ((query, tmdb) in patterns) {
            val score = parser.resolveMatch(query, tmdb)
            val tokensA = tokens(query)
            val tokensB = tokens(tmdb)
            val common = tokensA.intersect(tokensB)
            val verdict = when {
                score >= 0.85 -> "GOOD"
                score > 0.0 -> "LOW"
                else -> "ZERO"
            }
            when (verdict) {
                "ZERO" -> zeroCount++
                "LOW" -> lowCount++
                "GOOD" -> goodCount++
            }
            results.add("  '$query' vs '$tmdb' → dice=$score tokens_a=$tokensA tokens_b=$tokensB common=$common [$verdict]")
        }

        results.add("\n  Zero: $zeroCount, Low: $lowCount, Good: $goodCount")

        val report = results.joinToString("\n")
        println(report)

        assertTrue(zeroCount <= 3, "Too many zero-score token patterns ($zeroCount). Need fuzzy/stemming fallback.\n$report")
    }

    @Test
    fun diagnoseParserMisclassification() {
        val results = mutableListOf<String>()
        results.add("\n=== PARSER MISCLASSIFICATION ANALYSIS ===")

        // Lines that SHOULD be titles but might be rejected
        val shouldParse = listOf(
            "Z" to "single char title",
            "Us" to "short pronoun title",
            "It" to "demonstrative title",
            "42" to "numeric title",
            "8½" to "fraction title",
            "Se7en" to "stylized title",
            "Mr. Smith Goes to Washington" to "dotted abbreviation",
            "What We Do in the Shadows" to "long but valid",
            "Tucker and Dale vs Evil" to "contains 'and'",
            "a ghost story" to "lowercase article start",
            "the" to "single article"
        )

        // Lines that should NOT be titles
        val shouldReject = listOf(
            "Just watched The Matrix and it was amazing!" to "conversational",
            "I think this is a great movie" to "opinion",
            "Come early to make sure you catch the start" to "prose",
            "We are starting 7:30pm Eastern" to "scheduling",
            "Brutal horror-comedy shot in Australia" to "description fragment",
            "Authorized musician biopic" to "description fragment",
            "What are some good movies?" to "question/request",
        )

        for ((line, reason) in shouldParse) {
            val picks = parser.parseList(line)
            val parsed = picks.isNotEmpty()
            val status = if (parsed) "OK" else "MISSED"
            results.add("  [$status] SHOULD PARSE ($reason): '$line' → ${picks.size} items")
        }

        for ((line, reason) in shouldReject) {
            val picks = parser.parseList(line)
            val parsed = picks.isNotEmpty()
            val status = if (!parsed) "OK" else "FALSE POSITIVE"
            results.add("  [$status] SHOULD REJECT ($reason): '$line' → ${picks.size} items: ${picks.map { it.titleCandidate }}")
        }

        val report = results.joinToString("\n")
        println(report)
    }

    private fun tokens(s: String): Set<String> =
        s.lowercase().replace(Regex("[^a-z0-9 ]"), " ").trim().split(Regex("\\s+")).filter { it.length > 1 }.toSet()

    private enum class ParserType { LEMMY, BLUESKY, ANCHORED }

    private data class TestCase(
        val label: String,
        val source: String,
        val expectedTmdbTitles: List<String>,
        val parser: ParserType = ParserType.LEMMY,
        val shouldParse: Boolean = true,
        val note: String? = null
    )
}

package com.bingewise.mkt.pipeline

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class LemmyListParserTest {
    private val parser = LemmyListParser()
    private val blueskyParser = BlueskyListParser()

    @Test
    fun skipsEpisodeDiscussionResourcesAndProse() {
        val picks = parser.parseList(
            """
            Streams:
            * [HIDIVE](https://www.hidive.com/tv/oshi-no-ko)

            Show Information:
            * [MyAnimeList](https://myanimelist.net/anime/52034)
            We are starting 7:30pm Eastern
            Come early to make sure you catch the start of the movie
            """.trimIndent()
        )

        assertTrue(picks.isEmpty(), "resource links and prose should not become media titles: $picks")
    }

    @Test
    fun skipsBareSectionHeadingsAndCompoundResourceLinks() {
        val picks = parser.parseList(
            """
            Show Information
            * [HIDIVE](https://www.hidive.com/tv/oshi-no-ko) and [Crunchyroll](https://crunchyroll.com/series/oshi-no-ko)
            We are starting 7:30pm Eastern
            """.trimIndent()
        )

        assertTrue(picks.isEmpty(), "bare headings and compound resource lines should not become titles: $picks")
    }

    @Test
    fun keepsSeasonPrefixedTitlesAndNumberedMovieTitles() {
        val picks = parser.parseList(
            """
            Season 2: Severance
            1. The Matrix (1999)
            2. Alien
            Show Information
            """.trimIndent()
        )

        assertEquals(listOf("Severance", "The Matrix (1999)", "Alien"), picks.map { it.titleCandidate })
    }

    @Test
    fun rejectsNonTitleFragmentsLongerThanFiveWords() {
        val picks = parser.parseList(
            """
            Show Information and stream links
            We are starting 7:30pm Eastern
            Come early to make sure you catch the start of the show
            Original title for later
            """.trimIndent()
        )

        assertTrue(picks.isEmpty(), "junk metadata and prose should be rejected: $picks")
    }

    @Test
    fun blueskyRejectsConversationalRecommendationRequests() {
        val picks = blueskyParser.parseList("I need movie recommendations")

        assertTrue(picks.isEmpty(), "a conversational Bluesky request is not a source list: $picks")
    }

    @Test
    fun blueskyKeepsStructuredListsButDropsRecommendationMetadata() {
        val picks = blueskyParser.parseList(
            """
            Movie recommendations:
            1. The Matrix
            2. Alien
            3. Arrival
            """.trimIndent()
        )

        assertEquals(listOf("The Matrix", "Alien", "Arrival"), picks.map { it.titleCandidate })
    }

    @Test
    fun blueskyRejectsMultilineCaptionMetadataWithoutItemMarkers() {
        val picks = blueskyParser.parseList(
            """
            Anime Recommendations from each genre
            Follow for more
            Release in February 2026
            Animation Studio: SHAFT
            """.trimIndent()
        )

        assertTrue(picks.isEmpty(), "multiline captions are not reliable title lists: $picks")
    }

    @Test
    fun blueskyRejectsNumberedDescriptionFragments() {
        val picks = blueskyParser.parseList(
            """
            Crime movie recommendations:
            1. Brutal horror-comedy shot in Australia
            2. Authorized musician biopic
            3. Christopher Nolan (biennial)
            """.trimIndent()
        )

        assertTrue(picks.isEmpty(), "descriptive fragments should not become titles: $picks")
    }
}

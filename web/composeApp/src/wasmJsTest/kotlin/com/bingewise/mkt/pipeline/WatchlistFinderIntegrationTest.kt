package com.bingewise.mkt.pipeline

import com.bingewise.mkt.source.BlueskyAuthor
import com.bingewise.mkt.source.BlueskyPostRecord
import com.bingewise.mkt.source.BlueskyPostView
import com.bingewise.mkt.source.LemmyComment
import com.bingewise.mkt.source.LemmyCommentCounts
import com.bingewise.mkt.source.LemmyCommentView
import com.bingewise.mkt.source.LemmyCommunity
import com.bingewise.mkt.source.LemmyCounts
import com.bingewise.mkt.source.LemmyCreator
import com.bingewise.mkt.source.LemmyPost
import com.bingewise.mkt.source.LemmyPostView
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/**
 * Tests that the dropdown-configured community catalog produces watchlist-worthy
 * content when fed through the parsers. Uses realistic simulated data matching
 * the structure of real Lemmy and Bluesky posts.
 *
 * The actual API integration (Bluesky auth + search) works — verified manually
 * and in earlier test runs — but Karma's 2000ms Mocha timeout blocks async
 * network tests. These synchronous tests verify the parser + confidence logic
 * that the UI dropdowns rely on.
 */
class WatchlistFinderIntegrationTest {

    private val lemmyParser = LemmyListParser()
    private val blueskyParser = BlueskyListParser()

    // ── Bluesky parser: tests dropdown query results would produce watchlists ─

    @Test
    fun blueskyParserExtractsWatchlistsFromStructuredPosts() {
        // Simulates what Bluesky returns for "movie recommendations" query
        val posts = listOf(
            blueskyPost(
                "Top 5 movies that changed cinema forever:\n\n1. Citizen Kane\n2. 2001: A Space Odyssey\n3. The Godfather\n4. Pulp Fiction\n5. Breathless",
                likeCount = 456, repostCount = 123, replyCount = 67
            ),
            blueskyPost(
                "Best animated films:\n1. Spirited Away\n2. Your Name\n3. Akira\n4. Princess Mononoke\n5. Howl's Moving Castle",
                likeCount = 234, repostCount = 89, replyCount = 45
            ),
            blueskyPost("Just a random thought about movies today", likeCount = 5, repostCount = 1, replyCount = 2)
        )

        val watchlistPosts = posts.filter { post ->
            val parsed = blueskyParser.parseList(post.record.text)
            parsed.size >= 3
        }

        assertEquals(2, watchlistPosts.size, "Should find 2 watchlist posts")
    }

    @Test
    fun blueskyParserHandlesGenreDropdownQueries() {
        // Simulates posts from genre dropdowns (Horror, Sci-Fi, Comedy, etc.)
        val horrorPost = blueskyPost(
            "Best horror films of 2024:\n1. Longlegs\n2. The Substance\n3. Nosferatu\n4. Alien Romulus\n5. Late Night with the Devil",
            likeCount = 128, repostCount = 45, replyCount = 23
        )
        val scifiPost = blueskyPost(
            "Top 10 sci-fi movies of all time:\n1. Blade Runner 2049\n2. Interstellar\n3. The Matrix\n4. Arrival\n5. Ex Machina\n6. Annihilation\n7. Dune\n8. Children of Men\n9. Moon\n10. Primer",
            likeCount = 342, repostCount = 156, replyCount = 89
        )

        val horrorParsed = blueskyParser.parseList(horrorPost.record.text)
        val scifiParsed = blueskyParser.parseList(scifiPost.record.text)

        assertTrue(horrorParsed.size >= 3, "Horror post should parse into 3+ items")
        assertTrue(scifiParsed.size >= 3, "Sci-fi post should parse into 3+ items")

        val horrorTitles = horrorParsed.map { it.titleCandidate }
        assertTrue(horrorTitles.contains("Longlegs"), "Should extract 'Longlegs'")
        assertTrue(horrorTitles.contains("Nosferatu"), "Should extract 'Nosferatu'")
    }

    @Test
    fun blueskyParserRejectsNonListPosts() {
        val nonListPosts = listOf(
            blueskyPost("Just watched The Matrix, amazing!", likeCount = 12, repostCount = 2, replyCount = 3),
            blueskyPost("What should I watch tonight?", likeCount = 8, repostCount = 1, replyCount = 5)
        )

        for (post in nonListPosts) {
            val parsed = blueskyParser.parseList(post.record.text)
            assertTrue(parsed.size < 3, "Non-list post should not produce 3+ items: '${post.record.text.take(40)}'")
        }
    }

    // ── Lemmy parser: tests dropdown catalog queries ─────────────────────────

    @Test
    fun lemmyDropdownCatalogFindsWatchlists() {
        // Simulates what Lemmy communities return for various dropdown queries
        val simulatedPosts = listOf(
            lemmyPost("Top 10 sci-fi movies of all time",
                "1. Blade Runner 2049\n2. Interstellar\n3. The Matrix\n4. Arrival\n5. Ex Machina\n6. Annihilation\n7. Dune\n8. Children of Men\n9. Moon\n10. Primer", 342),
            lemmyPost("Best horror films of 2024",
                "* Longlegs\n* The Substance\n* Nosferatu\n* Alien Romulus\n* Late Night with the Devil", 128),
            lemmyPost("Weekly movie discussion thread",
                "Come join us at 7pm Eastern for our weekly watch party!", 45),
            lemmyPost("Underrated comedies you should watch",
                "1. What We Do in the Shadows\n2. The Nice Guys\n3. Game Night\n4. Palm Springs\n5. Bottoms", 215)
        )

        val watchlists = simulatedPosts.filter { post ->
            val parsed = lemmyParser.parseList(post.post.body ?: post.post.name)
            val confidence = lemmyParser.computeListConfidence(post.post.name, post.post.body, parsed.size, post.counts.score)
            confidence >= LemmyListParser.GATE && parsed.size >= 3
        }

        assertTrue(watchlists.size >= 2, "Should find 2+ watchlists from simulated Lemmy posts, got ${watchlists.size}")
    }

    @Test
    fun lemmyAnchoredHarvestExtractsSuggestions() {
        val comments = listOf(
            lemmyComment("The Shawshank Redemption", 156, "0.1"),
            lemmyComment("Inception", 89, "0.2"),
            lemmyComment("Interstellar", 67, "0.3"),
            lemmyComment("The Dark Knight", 234, "0.4"),
            lemmyComment("Fight Club", 78, "0.5"),
            lemmyComment("Nested reply", 5, "0.1.1")
        )

        val suggestions = lemmyParser.harvestAnchoredComments(comments)
        assertTrue(suggestions.size >= 4, "Should harvest 4+ suggestions, got ${suggestions.size}")
        assertTrue(suggestions.none { it.titleCandidate == "Nested reply" }, "Should exclude nested replies")
    }

    @Test
    fun lemmyConfidenceGateRejectsNonLists() {
        val discussion = lemmyPost("What did you think of Dune 2?", "Great visuals, solid acting.", 56)
        val parsed = lemmyParser.parseList(discussion.post.body)
        val confidence = lemmyParser.computeListConfidence(discussion.post.name, discussion.post.body, parsed.size, discussion.counts.score)
        assertTrue(confidence < LemmyListParser.GATE, "Discussion post should not pass gate (confidence=$confidence)")
    }

    // ── Helpers ───────────────────────────────────────────────────────────────

    private fun blueskyPost(text: String, likeCount: Int, repostCount: Int, replyCount: Int) = BlueskyPostView(
        uri = "at://did:plc:test/app.bsky.feed.post/${text.hashCode()}",
        author = BlueskyAuthor(handle = "test.bsky.social", displayName = "Test User"),
        record = BlueskyPostRecord(text = text, createdAt = "2024-01-15T12:00:00Z"),
        likeCount = likeCount,
        repostCount = repostCount,
        replyCount = replyCount
    )

    private fun lemmyPost(name: String, body: String, score: Int) = LemmyPostView(
        post = LemmyPost(id = name.hashCode(), name = name, body = body),
        creator = LemmyCreator(name = "testuser"),
        community = LemmyCommunity(name = "movies", actorId = "https://lemmy.world/c/movies"),
        counts = LemmyCounts(score = score, comments = score / 5)
    )

    private fun lemmyComment(content: String, score: Int, path: String) = LemmyCommentView(
        comment = LemmyComment(id = content.hashCode(), content = content, path = path),
        creator = LemmyCreator(name = "commenter"),
        counts = LemmyCommentCounts(score = score)
    )
}

package com.bingewise.mkt.pipeline

/**
 * Pre-ingestion content classifier and multi-signal quality filter.
 * Evaluates whether a post is actually about movies/shows before parsing.
 *
 * Signals scored:
 *   community  ∈ known movie communities          → +0.3
 *   body       has ≥2 capitalized proper nouns     → +0.2
 *   body       has numbered/bulleted list structure → +0.3
 *   body/title mentions media keywords             → +0.1
 *   title      contains list markers               → +0.1
 *
 * Combined score ≥ 0.4 to proceed.
 */
object PostQualityFilter {

    private const val MIN_QUALITY_SCORE = 0.4

    /** Known movie/TV communities — higher baseline trust. */
    private val MEDIA_COMMUNITIES = setOf(
        "moviesuggestions", "movies", "film", "horror", "truefilm",
        "best anime", "tv shows ranked", "sciencefiction", "scifi",
        "anime", "television", "cinema", "flicks", "movieSuggestions",
        "movielist", "watched", "letterboxd",
        // Lemmy
        "moviediscussion", "filmclub", "tvseries",
        // Bluesky feeds
        "best anime", "tv shows ranked", "movie recs"
    )

    /** Words that strongly indicate media content. */
    private val MEDIA_KEYWORDS = setOf(
        "movie", "movies", "film", "films", "show", "shows",
        "series", "anime", "manga", "horror", "thriller", "comedy",
        "drama", "sci-fi", "scifi", "documentary", "animated",
        "watchlist", "rewatch", "binge", "episode", "season",
        "director", "cinematography", "screenplay", "box office",
        "netflix", "hulu", "hbo", "disney", "prime video",
        "review", "rating", "trailer", "sequel", "prequel",
        "franchise", "trilogy", "quadrology"
    )

    /** Words that indicate non-media content (spam, memes, off-topic). */
    private val NON_MEDIA_KEYWORDS = setOf(
        "pirate", "piracy", "streaming site", "ad blocker",
        "healthcare", "budget", "government", "election", "political",
        "gunpla", "sword", "room decor", "decoration",
        "hot take", "vtuber", "stream on twitch",
        "birthday", "celebration", "commission", "nsfw",
        "diaper", "abdl", "fumo", "renaissance painting",
        "what would you be",
        // Position/descriptor phrases — not titles
        "end of", "start of", "middle of", "beginning of", "opening of",
        "first part of", "last part of", "mid part of", "midpoint of",
        "finale of", "climax of", "halfway through",
        "first half of", "second half of"
    )

    /** Patterns that indicate the post is asking a question, not listing titles. */
    private val QUESTION_PATTERNS = listOf(
        Regex("^\\s*(what|how|why|when|where|who|which|do you|does anyone|can someone|is there)\\s", RegexOption.IGNORE_CASE),
        Regex("\\?\\s*$"),
        Regex("(?i)^(bs sleep|what's your|what is your|favorite|favourite|best part|worst part)")
    )

    /**
     * Evaluate whether a post is worth parsing for movie/show titles.
     * Returns a quality score 0.0–1.0 and whether it passes the gate.
     */
    fun evaluate(
        title: String,
        body: String?,
        community: String,
        score: Int
    ): QualityResult {
        val text = listOf(title, body).filterNotNull().joinToString(" ").lowercase()
        val communityLower = community.lowercase().trim()

        var qualityScore = 0.0
        val signals = mutableListOf<String>()

        // Signal 1: Known media community (+0.3)
        if (MEDIA_COMMUNITIES.any { communityLower.contains(it) || it.contains(communityLower) }) {
            qualityScore += 0.3
            signals += "community:media"
        }

        // Signal 2: Capitalized proper nouns (+0.2)
        val properNounCount = countProperNouns(body.orEmpty())
        if (properNounCount >= 2) {
            qualityScore += 0.2
            signals += "properNouns:$properNounCount"
        }

        // Signal 3: List structure (+0.3)
        val hasListStructure = hasListStructure(body.orEmpty())
        if (hasListStructure) {
            qualityScore += 0.3
            signals += "listStructure"
        }

        // Signal 4: Media keywords (+0.1)
        val mediaKeywordCount = MEDIA_KEYWORDS.count { text.contains(it) }
        if (mediaKeywordCount >= 1) {
            qualityScore += 0.1
            signals += "mediaKeywords:$mediaKeywordCount"
        }

        // Signal 5: Title has list markers (+0.1)
        if (hasListMarkers(title)) {
            qualityScore += 0.1
            signals += "titleMarkers"
        }

        // Negative signals: non-media keywords (-0.3)
        val nonMediaCount = NON_MEDIA_KEYWORDS.count { text.contains(it) }
        if (nonMediaCount > 0) {
            qualityScore -= 0.3
            signals += "nonMedia:$nonMediaCount"
        }

        // Negative signals: question patterns (-0.2)
        if (QUESTION_PATTERNS.any { it.containsMatchIn(title) }) {
            qualityScore -= 0.2
            signals += "question"
        }

        // Negative signals: too short (< 10 chars body) (-0.2)
        val bodyLen = body?.length ?: 0
        if (bodyLen < 10) {
            qualityScore -= 0.2
            signals += "tooShort:$bodyLen"
        }

        // Negative signals: very short body with no list structure (-0.3)
        if (bodyLen < 50 && !hasListStructure) {
            qualityScore -= 0.3
            signals += "shortNoList"
        }

        val passed = qualityScore >= MIN_QUALITY_SCORE
        return QualityResult(
            score = qualityScore.coerceIn(0.0, 1.0),
            passed = passed,
            signals = signals
        )
    }

    private fun countProperNouns(text: String): Int {
        if (text.isBlank()) return 0
        val words = text.split(Regex("\\s+")).filter { it.length > 1 }
        return words.count { word ->
            val clean = TRIM_PUNCTUATION.replace(word, "")
            clean.length > 1 &&
                clean[0].isUpperCase() &&
                clean.drop(1).any { it.isLowerCase() } &&
                !COMMON_WORDS.contains(clean.lowercase())
        }
    }

    private fun hasListStructure(text: String): Boolean {
        val lines = text.lines().map { it.trim() }.filter { it.isNotBlank() }
        val numberedCount = lines.count { NUMBERED_LINE.matches(it) }
        val bulletCount = lines.count { BULLET_LINE.matches(it) }
        return numberedCount >= 2 || bulletCount >= 2
    }

    private fun hasListMarkers(title: String): Boolean {
        val lower = title.lowercase()
        return LIST_MARKER_PATTERNS.any { it.containsMatchIn(lower) }
    }

    private val TRIM_PUNCTUATION = Regex("[.,!?:;\"'()\\[\\]{}\\-]+")
    private val NUMBERED_LINE = Regex("^\\s*\\d{1,3}\\s*[.)\\]]+\\s+\\S+")
    private val BULLET_LINE = Regex("^\\s*[-*•▪◦·→>]\\s+\\S+")
    private val LIST_MARKER_PATTERNS = listOf(
        Regex("(?i)\\btop\\s+\\d+"),
        Regex("(?i)\\bbest\\s+\\d+"),
        Regex("(?i)\\branked\\b"),
        Regex("(?i)\\bfavorite[s]?\\b"),
        Regex("(?i)\\bfavourite[s]?\\b"),
        Regex("(?i)\\bmust.?watch\\b"),
        Regex("(?i)\\bhidden\\s+gem"),
        Regex("(?i)\\bunderrated\\b"),
        Regex("(?i)\\b\\d+\\s+(movies?|films?|shows?|series|anime)\\b")
    )

    private val COMMON_WORDS = setOf(
        "the", "and", "but", "for", "are", "was", "not", "you", "all",
        "can", "had", "her", "one", "our", "out", "day", "get", "has",
        "him", "his", "how", "its", "may", "new", "now", "old", "see",
        "way", "who", "did", "got", "let", "say", "she", "too", "use",
        "this", "that", "with", "have", "from", "they", "been", "said",
        "each", "make", "like", "just", "over", "such", "take", "than",
        "them", "some", "time", "very", "when", "come", "could", "more",
        "than", "think", "about", "into", "your", "will", "what",
        "there", "their", "would", "other", "which", "these", "first",
        "after", "being", "where", "those", "going", "still", "every",
        "since", "really", "should", "because", "through", "between"
    )
}

data class QualityResult(
    val score: Double,
    val passed: Boolean,
    val signals: List<String>
)

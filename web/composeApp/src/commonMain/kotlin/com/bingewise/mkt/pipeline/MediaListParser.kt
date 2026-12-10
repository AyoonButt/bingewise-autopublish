package com.bingewise.mkt.pipeline

import com.bingewise.mkt.source.BlueskyThreadView
import kotlin.math.min

/** Source-specific parsing contract shared by the pipeline. */
interface MediaListParser {
    fun parseList(body: String?, postTitle: String? = null): List<ParsedPick>
    fun computeListConfidence(title: String, body: String?, parsedCount: Int, score: Int): Double
}

/**
 * Bluesky has conversational posts rather than Lemmy-style community lists.
 * Accept posts that mention movies/films/shows even without explicit list markers,
 * and discard recommendation-request metadata.
 */
class BlueskyListParser(
    private val delegate: LemmyListParser = LemmyListParser()
) : MediaListParser {
    override fun parseList(body: String?, postTitle: String?): List<ParsedPick> {
        val text = body.orEmpty().trim()
        if (text.isBlank()) return emptyList()
        if (delegate.isBlacklisted(text)) return emptyList()
        if (isRecommendationRequest(text)) return emptyList()

        // Try structured list first (numbered / bullet)
        val structured = delegate.parseList(text, postTitle).filterNot { 
            isMetadataCandidate(it.titleCandidate) || delegate.isBlacklisted(it.titleCandidate)
        }

        // Always try conversational extraction (quoted, comma-separated, year patterns)
        val conversational = extractConversationalPicks(text)

        // Prefer structured when it found multiple real items (numbered/bulleted lists).
        // Use conversational when structured found 0-1 items (conversational may split
        // quoted/comma-separated titles into individual picks).
        if (structured.size >= 2) return structured
        if (conversational.isNotEmpty()) return conversational
        return structured
    }

    override fun computeListConfidence(title: String, body: String?, parsedCount: Int, score: Int): Double {
        if (parsedCount == 0) return 0.0
        val text = listOf(title, body).filterNotNull().joinToString(" ").lowercase()
        val mediaSignal = if (text.contains("movie") || text.contains("film") || text.contains("show") ||
            text.contains("anime") || text.contains("series") || text.contains("watch")
        ) 0.3 else 0.0
        val structure = when {
            hasListStructure(body.orEmpty()) -> 0.4
            mediaSignal > 0 && parsedCount >= 3 -> 0.45
            mediaSignal > 0 && parsedCount >= 2 -> 0.35
            parsedCount >= 2 -> 0.25
            parsedCount == 1 -> 0.15
            else -> 0.0
        }
        val upvote = min(0.2, kotlin.math.ln(2.0 + score.coerceAtLeast(0)) / kotlin.math.ln(1000.0))
        return min(1.0, mediaSignal + structure + upvote)
    }

    fun harvestThreadReplies(thread: BlueskyThreadView, postTitle: String? = null): List<AnchoredSuggestion> {
        val normalizedTitle = postTitle?.lowercase()?.trim()
        val out = mutableListOf<AnchoredSuggestion>()
        for (reply in thread.replies) {
            val text = reply.post.record.text.trim()

            val score = reply.post.likeCount + reply.post.repostCount + reply.post.replyCount
            val baseConfidence = min(1.0, 0.5 + (score.coerceAtLeast(0) / 100.0).coerceAtMost(0.45) + 0.05)
            val author = reply.post.author.displayName?.takeIf { it.isNotBlank() } ?: reply.post.author.handle
            val commentId = reply.post.uri.hashCode()

            // Try extracting titles from bullet/numbered lists first (even if reply is long/conversational)
            val listTitles = extractListTitles(text)
            if (listTitles.isNotEmpty()) {
                for (title in listTitles) {
                    if (isMetadataCandidate(title)) continue
                    if (normalizedTitle != null && title.lowercase().trim() == normalizedTitle) continue
                    out += AnchoredSuggestion(
                        rawText = text.lines().firstOrNull()?.trim().orEmpty(),
                        titleCandidate = title,
                        author = author,
                        commentId = commentId,
                        score = score,
                        confidence = baseConfidence
                    )
                }
                continue
            }

            // Fallback: single title via cleanComment
            if (isConversationalReply(text, text)) continue
            val title = delegate.cleanComment(text)
            if (title.isBlank() || isMetadataCandidate(title)) continue
            if (normalizedTitle != null && title.lowercase().trim() == normalizedTitle) continue
            out += AnchoredSuggestion(
                rawText = text.lines().firstOrNull()?.trim().orEmpty(),
                titleCandidate = title,
                author = author,
                commentId = commentId,
                score = score,
                confidence = baseConfidence
            )
        }
        return out.sortedByDescending { it.score + it.confidence }
    }

    /**
     * Extract individual titles from bullet-pointed or numbered lists in a reply.
     * Handles: "• 'Flow'\n• 'Look Back'\n• 'Piece by Piece'" or "1. Flow 2. Look Back"
     * Returns empty list if no structured list is found.
     */
    private fun extractListTitles(text: String): List<String> {
        val lines = text.lines().map { it.trim() }.filter { it.isNotBlank() }
        val titles = mutableListOf<String>()

        for (line in lines) {
            // Check for bullet markers: •, -, *, >, →
            val bulletMatch = BULLET_TITLE.find(line)
            if (bulletMatch != null) {
                val raw = bulletMatch.groupValues[1].trim()
                val cleaned = delegate.cleanTitle(raw)
                if (cleaned.length in 2..80 && !isMetadataCandidate(cleaned)) {
                    titles += cleaned
                }
                continue
            }

            // Check for numbered items: "1.", "1)", "1)"
            val numberedMatch = NUMBERED_TITLE.find(line)
            if (numberedMatch != null) {
                val raw = numberedMatch.groupValues[2].trim()
                val cleaned = delegate.cleanTitle(raw)
                if (cleaned.length in 2..80 && !isMetadataCandidate(cleaned)) {
                    titles += cleaned
                }
                continue
            }
        }

        return titles
    }

    /**
     * Reject replies that are clearly conversational rather than title suggestions.
     * A reply is conversational if it contains pronouns, verbs, or conversational
     * patterns that indicate discussion rather than a movie/TV title.
     */
    private fun isConversationalReply(raw: String, cleaned: String): Boolean {
        val lower = raw.lowercase().trim()

        // Too long for a title
        if (cleaned.length > 80) return true

        // Contains conversational patterns
        if (REPLY_CONVERSATIONAL.any { lower.startsWith(it) || lower.contains(it) }) return true

        // Contains pronouns + verbs (discussion, not a title)
        val hasPronoun = PRONOUNS.any { lower.contains(it) }
        val hasVerb = VERBS.any { lower.contains(it) }
        if (hasPronoun && hasVerb) return true

        // Ends with exclamation/question marks (emotional, not a title)
        // Strip trailing emojis/punctuation before checking
        val trimmedEnd = raw.trimEnd().replace(Regex("[\\p{So}\\p{Cn}\\u200D\\uFE0F\\u20E3]"), "").trimEnd()
        if (trimmedEnd.endsWith("!") || trimmedEnd.endsWith("?")) return true

        // Has too many lowercase words (titles are mostly capitalized)
        val words = raw.split(Regex("\\s+")).filter { it.isNotEmpty() }
        val lowercaseWords = words.count { it[0].isLowerCase() && it.length > 2 }
        if (words.size >= 4 && lowercaseWords > words.size * 0.6) return true

        return false
    }

    private fun extractConversationalPicks(text: String): List<ParsedPick> {
        val picks = mutableListOf<ParsedPick>()
        var rank = 0
        val quoted = QUOTED_TITLE.findAll(text)
        for (match in quoted) {
            val title = match.groupValues[1].trim()
            if (title.length in 2..80 && !isMetadataCandidate(title) && !delegate.isBlacklisted(title)) {
                picks += ParsedPick(rank = ++rank, rawText = match.value, titleCandidate = title,
                    parsedMediaType = delegate.cleanTitle(title).let { hintMedia(it) }, confidence = 0.7)
            }
        }
        val yearPattern = YEAR_TITLE.findAll(text)
        for (match in yearPattern) {
            val title = match.groupValues[1].trim()
            if (title.length in 2..80 && !isMetadataCandidate(title) && !delegate.isBlacklisted(title) && picks.none { it.titleCandidate.equals(title, ignoreCase = true) }) {
                picks += ParsedPick(rank = ++rank, rawText = match.value, titleCandidate = title,
                    parsedMediaType = hintMedia(title), confidence = 0.75)
            }
        }
        // Conversational extraction for question/answer patterns: "Best X movie? Title"
        val questions = QUESTION_ANSWER.findAll(text)
        for (match in questions) {
            val title = match.groupValues[2].trim().removePrefix("'").removePrefix("\"").removeSuffix("'").removeSuffix("\"")
            if (title.length in 2..60 && !delegate.isBlacklisted(title) && picks.none { it.titleCandidate.equals(title, ignoreCase = true) }) {
                 picks += ParsedPick(rank = ++rank, rawText = match.value, titleCandidate = title,
                    parsedMediaType = hintMedia(title), confidence = 0.7)
            }
        }
        // Comma-separated lists in a single line: "My favorites: The Matrix, Inception, Interstellar"
        val lines = text.lines().map { it.trim() }.filter { it.isNotBlank() }
        for (line in lines) {
            val commaItems = extractCommaSeparated(line)
            if (commaItems.size >= 2) {
                for (item in commaItems) {
                    if (picks.none { it.titleCandidate.equals(item, ignoreCase = true) }) {
                        picks += ParsedPick(rank = ++rank, rawText = line, titleCandidate = item,
                            parsedMediaType = hintMedia(item), confidence = 0.65)
                    }
                }
                break
            }
        }
        // Standalone title mentions (short, capitalized, near media words)
        if (picks.isEmpty()) {
            for (line in lines) {
                val stripped = STANDALONE_NUMBERED.replace(line, "").trim()
                if (stripped.length in 3..60 && !isMetadataCandidate(stripped) &&
                    looksLikeTitleMention(stripped) && picks.none { it.titleCandidate.equals(stripped, ignoreCase = true) }) {
                    picks += ParsedPick(rank = ++rank, rawText = line, titleCandidate = stripped,
                        parsedMediaType = hintMedia(stripped), confidence = 0.65)
                }
            }
        }
        return picks
    }

    /**
     * Extract comma-separated titles from a single line.
     * Handles: "My favorites: The Matrix, Inception, Interstellar"
     *          "The Matrix, Inception, and Interstellar"
     */
    private fun extractCommaSeparated(line: String): List<String> {
        val afterColon = if (line.contains(":")) line.substringAfter(":").trim() else line.trim()
        val rawItems = afterColon.split(",").map { it.trim() }.filter { it.isNotBlank() }
        val cleaned = rawItems.map { item ->
            item.removePrefix("and ").removePrefix("And ").removePrefix("AND ")
                .removePrefix("or ").removePrefix("Or ")
                .trimEnd('.', '!', '?', ';', ':')
                .trim()
        }.filter { it.isNotBlank() }
        return cleaned.filter { item ->
            item.length in 2..60 &&
                item[0].isUpperCase() &&
                !looksLikeConversational(item) &&
                !isMetadataCandidate(item)
        }
    }

    private fun looksLikeConversational(text: String): Boolean {
        val lower = text.lowercase()
        return CONVERSATIONAL.any { lower.startsWith(it) } ||
            lower.startsWith("the best") || lower.startsWith("the worst") ||
            lower.startsWith("the fact") || lower.startsWith("the thing") ||
            lower.startsWith("i think") || lower.startsWith("i feel") || lower.startsWith("i love")
    }

    private fun looksLikeTitleMention(line: String): Boolean {
        val lower = line.lowercase()
        if (lower.startsWith("http") || lower.startsWith("@") || lower.startsWith("#")) return false
        if (NON_TITLE.any { lower.contains(it) }) return false
        if (!line.any { it.isUpperCase() }) return false
        if (CONVERSATIONAL.any { lower.startsWith(it) }) return false
        return true
    }

    private fun hintMedia(title: String): String? {
        val t = " $title ".lowercase()
        if (listOf(" tv", " series", " season", " show", " anime").any { t.contains(it) }) return "tv"
        if (listOf(" movie", " film").any { t.contains(it) }) return "movie"
        return null
    }

    private fun hasListStructure(text: String): Boolean {
        val lines = text.lines().map { it.trim() }.filter { it.isNotBlank() }
        return lines.any { NUMBERED.matches(it) || BULLET.matches(it) }
    }

    private fun isRecommendationRequest(text: String): Boolean =
        REQUEST.containsMatchIn(text) && !text.lines().any { NUMBERED.matches(it.trim()) || BULLET.matches(it.trim()) }

    private fun isMetadataCandidate(title: String): Boolean =
        METADATA.containsMatchIn(title) || DESCRIPTION.containsMatchIn(title)

    private companion object {
        val REPLY_CONVERSATIONAL = listOf(
            "i think", "i feel", "i love", "i hate", "i just", "i was", "i am", "i have",
            "you should", "you need", "you have", "do you", "does anyone",
            "can someone", "has anyone", "is there", "are there",
            "the fact", "the thing", "the best", "the worst",
            "this is", "that is", "it is", "there is", "there are",
            "just watched", "just saw", "just finished", "finally watched",
            "i remember", "i re-watch", "still way", "weird considering",
            "loved this", "hated this", "great film", "great movie",
            "the author", "audiences just", "maybe time", "also really",
            "i miss", "i hate", "curious-", "congrats", "congratulations",
            "sorry,", "sorry ", "correction:", "reportedly,",
            "personally,", "personally ", "honestly,", "honestly ",
            "weirdly,", "weirdly ", "apparently,", "apparently ",
            "via @", "imo", "imho", "fwiw", "btw", "fyi",
            "still love", "still watch", "still enjoy", "still think",
            "he could", "she could", "they could", "we could",
            "i'm really", "i'm so", "i'm not", "i'm just",
            "you had me", "you must", "you don't",
            "not gonna", "not counting", "made a", "made my",
            "sound like", "sounds like", "looks like", "feels like",
            "ranked by", "ranked my", "ranked our"
        )
        val PRONOUNS = listOf(
            " i ", " my ", " me ", " we ", " our ", " you ", " your ",
            " he ", " she ", " it ", " they ", " them ", " him ", " her "
        )
        val VERBS = listOf(
            " think ", " feel ", " love ", " hate ", " watch ", " watched ",
            " remember ", " re-watch ", " considering ", " happened ",
            " released ", " better ", " worse ", " interesting "
        )
        val NUMBERED = Regex("^\\s*\\d{1,3}\\s*[.)]\\s+.*")
        val BULLET = Regex("^\\s*[-*•▪◦·→>]\\s+.*")
        val REQUEST = Regex("(?i)\\b(i need|need|looking for|give me|recommend(?:ation|ations)?|what should i watch)\\b")
        val METADATA = Regex("(?i)\\b(recommend(?:ation|ations)?|give me|looking for|what should i watch|movie recommendations?)\\b")
        val DESCRIPTION = Regex(
            "(?i)\\b(shot in|set in|based on|authorized|directed by|starring|from each|" +
                "release in|released in|animation studio|sequel to|prequel to|episode|season|" +
                "biennial|documentary about|true story|available on|on hulu|on netflix|on disney)\\b"
        )
        val QUOTED_TITLE = Regex("[\"\u201C'‘]([^\"\u201D'’]{2,80})[\"\u201D'’]")
        val YEAR_TITLE = Regex("([A-Z][^()]{2,60})\\s*\\((\\d{4})\\)")
        val QUESTION_ANSWER = Regex("(?i)(?:best|favorite|fav|worst)\\s+\\w+\\s+(?:movie|film|show|series)\\?\\s*['\"]?([^'\"\\n\\r?]{2,60})['\"]?")
        val NON_TITLE = listOf(
            "superhero movies", "marvel movies", "dc movies", "action movies",
            "horror movies", "comedy movies", "anime movies", "animated movies",
            "what to watch", "movie recommendations", "film recommendations",
            // Position/descriptor phrases — never titles
            "end of", "start of", "middle of", "beginning of", "opening of",
            "first part of", "last part of", "mid part of", "midpoint of",
            "finale of", "climax of", "halfway through",
            "top ", "bottom of", "first half of", "second half of",
            "part one", "part two", "part 1", "part 2",
            "act one", "act two", "act 1", "act 2"
        )
        val CONVERSATIONAL = listOf(
            "i think", "i feel", "i love", "i hate", "i just", "i was", "i am",
            "you should", "you need", "you have", "do you", "does anyone",
            "can someone", "has anyone", "is there", "are there",
            "the fact", "the thing", "the best", "the worst",
            "this is", "that is", "it is", "there is", "there are",
            "just watched", "just saw", "just finished", "finally watched"
        )
        /** Matches bullet-prefixed lines: "• Title", "- Title", "* Title", "> Title", "→ Title" */
        val BULLET_TITLE = Regex("^\\s*[-*•▪◦·→>]\\s+['\"]?([^'\"\\n]{2,80})['\"]?\\s*$")
        /** Matches numbered lines: "1. Title", "1) Title", "#1 Title", "#1. Title" */
        val NUMBERED_TITLE = Regex("^\\s*#?(\\d{1,3})\\s*[.)]?\\s+['\"]?([^'\"\\n]{2,80})['\"]?\\s*$")
        /** Strips leading numbered prefix from standalone lines */
        val STANDALONE_NUMBERED = Regex("^\\s*#?\\d{1,3}\\s*[.)]?\\s+")
    }
}
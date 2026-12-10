package com.bingewise.mkt.pipeline

import com.bingewise.mkt.source.LemmyCommentView
import kotlin.math.ln
import kotlin.math.min

/**
 * Converts a raw Lemmy post body into ranked picks and computes the availability-gate
 * confidence. Formula (lock, §9): confidence = min(1, list_marker + structure + upvote),
 * gate requires >= 0.7.
 *
 *   marker   : 0.4 strong list verbs / 0.15 faint | 0
 *   structure: 0.4 for >=3 parsed lines, 0.2 for 2, 0.05 for 1, 0 otherwise
 *   upvote   : ln(2 + score) / ln(1000), capped at 0.2
 */
class LemmyListParser : MediaListParser {

    override fun computeListConfidence(title: String, body: String?, parsedCount: Int, score: Int): Double {
        val text = listOf(title, body).filterNotNull().joinToString(" ").lowercase()
        val marker = when {
            STRONG_MARKERS.any { text.contains(it) } -> 0.4
            NUMERIC_LIST.containsMatchIn(text) -> 0.4
            text.contains("movie") || text.contains("film") || text.contains("show") -> 0.15
            else -> 0.0
        }
        val structure = when {
            parsedCount >= 3 -> 0.4
            parsedCount == 2 -> 0.2
            parsedCount == 1 -> 0.05
            else -> 0.0
        }
        val upvote = min(0.2, ln(2.0 + score.coerceAtLeast(0)) / ln(1000.0))
        return min(1.0, marker + structure + upvote)
    }

    /**
     * Splits a post body into list picks. Each pick keeps its original line, a cleaned
     * title candidate, an optional media-type hint, and a per-item confidence.
     * @param postTitle optional title to exclude from parsed items (avoids title-as-item false positives)
     */
    override fun parseList(body: String?, postTitle: String?): List<ParsedPick> {
        if (body.isNullOrBlank()) return emptyList()
        val normalizedTitle = postTitle?.lowercase()?.trim()

        var fallbackRank = 0
        val picks = mutableListOf<ParsedPick>()

        body.lines().forEach { rawLine ->
            val line = rawLine.trim()
            if (line.isEmpty() || line.length < 2 || line.length > 120) return@forEach
            if (line.startsWith("http") || line.startsWith("@") || line.startsWith("#")) return@forEach
            if (IMAGE_EMBED.matches(line)) return@forEach
            if (looksLikeResourceLine(line)) return@forEach

            fun isPostTitle(title: String): Boolean {
                if (normalizedTitle == null) return false
                return title.lowercase().trim() == normalizedTitle
            }

            val numbered = NUMBERED.find(line)
            if (numbered != null) {
                val title = cleanTitle(stripSeasonPrefix(line.substring(numbered.range.last + 1)))
                if (title.isNotEmpty() && !isSectionHeading(title) && !looksLikeResourceLine(title) && !isPostTitle(title)) {
                    picks += ParsedPick(
                        rank = numbered.groupValues[1].toIntOrNull() ?: ++fallbackRank,
                        rawText = line,
                        titleCandidate = title,
                        parsedMediaType = hintType(title),
                        confidence = 0.75
                    )
                }
                return@forEach
            }

            val bullet = BULLET.find(line)
            if (bullet != null) {
                val title = cleanTitle(stripSeasonPrefix(line.substring(bullet.range.last + 1)))
                if (title.isNotEmpty() && !isSectionHeading(title) && !looksLikeResourceLine(title) && !isPostTitle(title)) {
                    fallbackRank++
                    picks += ParsedPick(
                        rank = fallbackRank,
                        rawText = line,
                        titleCandidate = title,
                        parsedMediaType = hintType(title),
                        confidence = 0.7
                    )
                }
                return@forEach
            }

            // Category header ("Movies:", "Show Information") — skip.
            if (isSectionHeading(line)) return@forEach
            if (looksLikeResourceLine(line)) return@forEach
            if (isBlacklisted(line)) return@forEach

            val stripped = stripSeasonPrefix(line)
            if (stripped.isEmpty()) return@forEach

            // Otherwise treat as a bare title line.
            if (!looksLikeBareTitle(stripped) || isSectionHeading(stripped)) return@forEach
            val title = cleanTitle(stripped)
            if (title.isNotEmpty() && !isBlacklisted(title) && !isPostTitle(title)) {
                fallbackRank++
                picks += ParsedPick(
                    rank = fallbackRank,
                    rawText = line,
                    titleCandidate = title,
                    parsedMediaType = hintType(title),
                    confidence = 0.65
                )
            }
        }

        return picks
    }

    private fun looksLikeBareTitle(line: String): Boolean {
        val normalized = line.lowercase().trim()
        val words = normalized.split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.isEmpty() || words.size > 15) return false
        if (!normalized.any { it.isLetter() }) return false

        // Reject URL fragments
        if (normalized.startsWith("http") || normalized.startsWith("www.")) return false
        if (normalized.contains(".com") || normalized.contains(".org") || normalized.contains(".net")) return false
        if (normalized.contains("://") || normalized.contains("www")) return false

        // Reject single lowercase words (not titles) — check original casing, not normalized
        if (words.size == 1 && line.first().isLowerCase()) return false

        // Reject very short strings (< 3 chars)
        if (normalized.length < 3) return false

        // Reject conversational phrases and questions
        if (normalized.endsWith("?") || normalized.endsWith("!")) return false
        if (normalized.startsWith("what") || normalized.startsWith("how") || normalized.startsWith("why")) return false
        if (normalized.startsWith("does anyone") || normalized.startsWith("can someone")) return false
        if (normalized.startsWith("is this") || normalized.startsWith("what's yours")) return false

        // Reject common English words that aren't titles
        if (SINGLE_WORD_BLACKLIST.contains(normalized)) return false

        // Reject lines that are mostly lowercase (conversational, not titles)
        if (words.size >= 4) {
            val lowercaseWords = words.count { it[0].isLowerCase() && it.length > 2 }
            if (lowercaseWords > words.size * 0.6) return false
        }

        return PROSE_MARKERS.none { normalized.startsWith(it) || normalized.contains(it) } &&
            NON_TITLE_TOKENS.none { normalized == it || normalized.startsWith(it) || normalized.contains(it) }
    }

    /** Single words that should never be treated as movie/show titles. */
    private val SINGLE_WORD_BLACKLIST = setOf(
        "sword", "gunpla", "gunpla", "same", "this", "that", "what", "how",
        "why", "when", "where", "who", "which", "yes", "no", "maybe",
        "thanks", "thank", "sorry", "hello", "hey", "lol", "lmao",
        "true", "false", "right", "wrong", "good", "bad", "great",
        "nice", "cool", "wow", "oh", "ah", "ok", "okay", "sure",
        "fine", "well", "just", "also", "here", "there", "then",
        "now", "new", "old", "big", "small", "long", "short",
        "first", "last", "next", "back", "more", "less", "best",
        "worst", "better", "worse", "top", "bottom", "high", "low",
        "tier", "problematic", "pronouns"
    )

    private fun looksLikeResourceLine(line: String): Boolean {
        val t = line.trim()
        return t.contains("http://") || t.contains("https://") || LINK_RESOURCE.containsMatchIn(t)
    }

    private fun isSectionHeading(line: String): Boolean {
        val t = line.trim().removeSuffix(":")
        if (t.isEmpty()) return false
        val lower = t.lowercase()
        if (HEADING_KEYWORDS.any { lower.contains(it) }) return true
        if (BLACKLISTED_SOURCES.any { lower.contains(it) }) return true
        val words = t.split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.size > 6) return false
        return lower.endsWith("information") || lower.endsWith("details") || lower.endsWith("links") ||
            lower.endsWith("streaming") || lower.endsWith("sources") || lower.endsWith("watch") ||
            HEADER_PREFIX.matches(lower) || SUPERLATIVE_MEDIA.matches(lower)
    }

    /** Removes vote-count/emoji/link noise from a candidate title line. */
    fun cleanTitle(raw: String): String {
        var t = raw.trim()
        
        // Reject URL fragments early
        if (t.startsWith("http") || t.startsWith("www.")) return ""
        if (t.contains(".com") || t.contains(".org") || t.contains(".net") || t.contains(".io")) return ""
        if (t.contains("://")) return ""
        if (LINK_RESOURCE.containsMatchIn(t)) return ""

        // Strip emoji characters (Unicode ranges for common emoji)
        t = EMOJI_PATTERN.replace(t, "").trim()

        // Strip trailing hashtags (common on Bluesky)
        t = TRAILING_HASHTAG.replace(t, "").trim()

        // Strip common suffixes that pollute search
        t = SUFFIX_CLEANUP.replace(t, "").trim()

        if (t.endsWith(")") || t.endsWith("]")) {
            // Drop trailing parentheticals/brackets that look like noise (scores, counts).
            t = TRAILING_NOISE.replace(t, "")
        }
        // Strip trailing opinion/comment parentheticals like "(Anakin and Ahsoka scenes only)"
        t = OPINION_PARENTHETICAL.replace(t, "").trim()
        t = stripSeasonPrefix(t)
        t = t.replace(LEADING_NOISE, "").trimEnd('*', '-', '.', ':').trim()
        // If there's a period, take only the first sentence (title) and drop the rest (opinion)
        val periodIdx = t.indexOf('.')
        if (periodIdx > 2 && periodIdx < t.length - 1) {
            val firstSentence = t.substring(0, periodIdx).trim()
            // Only use first sentence if it looks like a title (not too short)
            if (firstSentence.length >= 3) t = firstSentence
        }
        // Pure markdown-image embeds are never titles.
        if (t.startsWith("![")) return ""
        // Description fragments ("shot in Australia", "directed by X") are never titles.
        if (DESCRIPTION_FRAGMENT.containsMatchIn(t.lowercase())) return ""
        // Reject question marks and conversational endings
        if (t.endsWith("?") || t.endsWith("!")) return ""
        if (!looksLikeBareTitle(t)) return ""
        return t
    }

    private fun stripSeasonPrefix(raw: String): String {
        val t = raw.trim()
        if (t.isEmpty()) return ""

        val seasonOnly = SEASON_ONLY.matches(t)
        if (seasonOnly) return ""

        val strippedPrefix = SEASON_PREFIX.replaceFirst(t, "").trim()
        val strippedSuffix = SEASON_SUFFIX.replace(t, "").trim()

        val candidate = when {
            strippedPrefix.isNotEmpty() && strippedPrefix != t -> strippedPrefix
            strippedSuffix.isNotEmpty() && strippedSuffix != t -> strippedSuffix
            else -> t
        }

        return candidate.removePrefix("-").removePrefix(":").trim()
    }

    fun isBlacklisted(title: String): Boolean {
        val lower = title.lowercase().trim()
        if (BLACKLISTED_SOURCES.any { lower.contains(it) }) return true
        if (lower.length < 2) return true
        if (lower.contains("http") && !lower.contains(" ")) return true

        // Conversational/Noise filter: reject if it matches common low-information replies
        if (CONVERSATIONAL_BLACKSET.any { lower == it || lower.startsWith("$it ") || lower.endsWith(" $it") }) return true

        return false
    }

    /**
     * True when a post reads like a request for recommendations ("suggest me movies like
     * X") — the answers live in the comment tree, not the body. Requires the title to
     * start with request language or contain it as the main clause, not just mention it
     * in passing (e.g., news articles that say "movies like X" as an example).
     */
    fun isAnchoredRequest(title: String, body: String?): Boolean {
        val t = title.lowercase().trim()

        // Title starts with request language — strong signal
        if (TITLE_REQ_MARKERS_START.any { t.startsWith(it) }) return true

        // Title is a question with recommendation language
        if (t.endsWith("?") && TITLE_REQ_MARKERS.any { t.contains(it) }) return true

        // Short title (< 80 chars) with strong request language as the main clause
        if (t.length < 80 && TITLE_REQ_MARKERS.any { t.contains(it) }) return true

        // Body has strong request language (title alone isn't enough for long titles)
        val b = body.orEmpty().lowercase()
        return t.length < 80 && BODY_REQ_MARKERS.any { b.contains(it) }
    }

    /** Flattens one comment into a single-line suggestion candidate. */
    fun cleanComment(raw: String): String {
        var t = raw.replace(Regex("\\s*!\\[[^\\]]*\\]\\([^)]*\\)\\s*"), " ")
            .replace(Regex("\\[(.*?)\\]\\([^)]*\\)"), "$1")   // links -> label
            .replace(Regex("@\\w+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim(' ', '*', '-', '•', '.', ':')
        t = cleanTitle(t)
        if (t.length < 3 || t.length > 100) return ""
        if (t.startsWith("http")) return ""
        return t
    }

    /**
     * Extracts the first plausible title from a comment that may contain
     * multiple titles or trailing opinions.
     */
    fun extractTitleFromComment(raw: String): String {
        var t = raw.replace(Regex("\\s*!\\[[^\\]]*\\]\\([^)]*\\)\\s*"), " ")
            .replace(Regex("\\[(.*?)\\]\\([^)]*\\)"), "$1")
            .replace(Regex("@\\w+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim(' ', '*', '-', '•', '.', ':')
        if (t.isEmpty()) return ""

        // If comma-separated, try each segment (pick the first that looks like a title)
        if (t.contains(',')) {
            val parts = t.split(',').map { it.trim() }.filter { it.isNotEmpty() }
            for (part in parts) {
                val cleaned = cleanTitle(part)
                if (cleaned.isNotEmpty()) return cleaned
            }
        }

        return cleanTitle(t)
    }

    /**
     * Harvests top-level comments on an anchored request post as suggestion picks,
     * ranked by comment score (community weighting backs the editorial rank).
     * If a comment contains comma-separated titles, each becomes a separate suggestion.
     */
    fun harvestAnchoredComments(comments: List<LemmyCommentView>): List<AnchoredSuggestion> {
        val out = mutableListOf<AnchoredSuggestion>()
        for (view in comments) {
            val c = view.comment
            if (c.deleted || c.removed) continue
            if (!isTopLevel(c.path)) continue
            if (isConversationalComment(c.content, cleanComment(c.content))) continue

            // Extract multiple titles from comma-separated comments
            val titles = extractTitlesFromComment(c.content)
            if (titles.isEmpty()) continue

            val base = 0.5
            val upvote = min(0.45, (ln(2.0 + view.counts.score.coerceAtLeast(0)) / ln(5000.0)).coerceAtLeast(0.0))
            for (title in titles) {
                if (META_COMMENT.containsMatchIn(title)) continue
                val concise = if (title.length <= 60) 0.05 else 0.0
                out += AnchoredSuggestion(
                    rawText = c.content.trim().lines().firstOrNull()?.trim().orEmpty(),
                    titleCandidate = title,
                    author = view.creator.name,
                    commentId = c.id,
                    score = view.counts.score,
                    confidence = min(1.0, base + upvote + concise)
                )
            }
        }
        return out.sortedByDescending { it.score + it.confidence }
    }

    /**
     * Extracts one or more title candidates from a comment.
     * Handles: single title, title + opinion (period-split), comma-separated titles.
     * Does NOT split on "and" — titles like "Tucker and Dale vs Evil" contain it.
     */
    private fun extractTitlesFromComment(raw: String): List<String> {
        var t = raw.replace(Regex("\\s*!\\[[^\\]]*\\]\\([^)]*\\)\\s*"), " ")
            .replace(Regex("\\[(.*?)\\]\\([^)]*\\)"), "$1")
            .replace(Regex("@\\w+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim(' ', '*', '-', '•', '.', ':')
        if (t.isEmpty()) return emptyList()

        // If comma-separated, try each segment
        if (t.contains(',')) {
            val parts = t.split(',').map { it.trim() }.filter { it.isNotEmpty() }
            if (parts.size >= 2) {
                val results = mutableListOf<String>()
                for (part in parts) {
                    val cleaned = cleanTitle(part)
                    if (cleaned.isNotEmpty() && cleaned.length >= 3) results += cleaned
                }
                if (results.isNotEmpty()) return results
            }
        }

        // Single title (cleanTitle handles period-splitting of opinions)
        val cleaned = cleanTitle(t)
        return if (cleaned.isNotEmpty() && cleaned.length >= 3) listOf(cleaned) else emptyList()
    }

    /**
     * Reject comments that are clearly conversational rather than title suggestions.
     * Same logic as BlueskyListParser.isConversationalReply but for Lemmy comments.
     */
    private fun isConversationalComment(raw: String, cleaned: String): Boolean {
        val lower = raw.lowercase().trim()

        // Too long for a title
        if (cleaned.length > 80) return true

        // Contains conversational patterns
        if (CONVERSATIONAL_COMMENT.any { lower.startsWith(it) || lower.contains(it) }) return true

        // Contains pronouns + verbs (discussion, not a title)
        val hasPronoun = COMMENT_PRONOUNS.any { lower.contains(it) }
        val hasVerb = COMMENT_VERBS.any { lower.contains(it) }
        if (hasPronoun && hasVerb) return true

        // Ends with exclamation/question marks (emotional, not a title)
        // Strip trailing emojis/punctuation before checking
        val trimmedEnd = raw.trimEnd().replace(Regex("[\\p{So}\\p{Cn}\\u200D\\uFE0F\\u20E3]"), "").trimEnd()
        if (trimmedEnd.endsWith("!") || trimmedEnd.endsWith("?")) return true

        // Has too many lowercase words (titles are mostly capitalized)
        val words = raw.split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.size >= 4) {
            val lowercaseWords = words.count { it[0].isLowerCase() && it.length > 2 }
            if (lowercaseWords > words.size * 0.6) return true
        }

        return false
    }

    /**
     * Rank similarity between the Lemmy candidate title and a TMDB search hit.
     * Exact title (case-insensitive) = 1.0; otherwise dice-coefficient over word
     * tokens with fuzzy fallback for plurals, articles, and abbreviations.
     * Callers apply the thresholds (0.75 movie / 0.70 tv).
     */
    fun resolveMatch(query: String, candidateTitle: String): Double {
        if (query.isBlank() || candidateTitle.isBlank()) return 0.0
        if (query.equals(candidateTitle, ignoreCase = true)) return 1.0

        val qLower = query.lowercase()
        val cLower = candidateTitle.lowercase()

        // Exact match after stripping year — very high confidence
        val qNoYear = YEAR_INLINE.replace(qLower, "").trim()
        val cNoYear = YEAR_INLINE.replace(cLower, "").trim()
        if (qNoYear == cNoYear) return 0.98

        // Contains-match: if one title is a substring of the other, high confidence
        if (qLower.contains(cLower) || cLower.contains(qLower)) {
            return maxOf(0.85, diceCoefficient(qLower, cLower))
        }

        // Stem-level match: if all stems of the shorter match the longer, strong signal
        val qStems = tokens(qLower)
        val cStems = tokens(cLower)
        if (qStems.isNotEmpty() && cStems.isNotEmpty()) {
            val shorter = if (qStems.size <= cStems.size) qStems else cStems
            val longer = if (qStems.size <= cStems.size) cStems else qStems
            if (shorter.all { it in longer }) {
                return maxOf(0.80, diceCoefficient(qLower, cLower))
            }
        }

        return diceCoefficient(qLower, cLower)
    }

    private fun diceCoefficient(aLower: String, bLower: String): Double {
        val a = tokens(aLower)
        val b = tokens(bLower)
        if (a.isEmpty() || b.isEmpty()) return 0.0
        val common = a.intersect(b).size
        val dice = (2.0 * common) / (a.size + b.size)
        if (dice >= 0.5) return dice

        // Fuzzy fallback: if the shorter set is a subset of the longer, boost score.
        val (shorter, longer) = if (a.size <= b.size) a to b else b to a
        if (shorter.isNotEmpty() && shorter.all { it in longer }) {
            return maxOf(dice, 0.75)
        }
        return dice
    }

    companion object {
        const val GATE: Double = 0.8
        const val MOVIE_THRESHOLD: Double = 0.85
        const val TV_THRESHOLD: Double = 0.80

        private val STRONG_MARKERS = listOf(
            "top 10", "top ten", "top 5", "best ", "greatest", "underrated",
            "hidden gem", "criminally", "must-watch", "must watch", "you should watch",
            "movies like", "films like", "shows like", "ranked", "recommendation",
            "recs for", "anyone who likes"
        )
        private val NUMERIC_LIST = Regex("\\b\\d{2,}\\s+(movies|films|shows|title)", RegexOption.IGNORE_CASE)
        private val TITLE_REQ_MARKERS = listOf(
            "recommend me", "anyone recommend", "does anyone recommend", "can anyone recommend",
            "recommendations? (for|of|like|similar)", "suggestions? (for|of|that)",
            "movies like", "films like", "shows like", "tv shows like", "movie like",
            "any movies like", "any shows like", "any movies that", "anything like",
            "someone recommend", "what are some", "what to watch", "looking for",
            "recs for", "similar to", "like x but", "like these", "that feel like",
            "movies that feel like", "shows that feel like", "films that feel like",
            "what else should i", "what else is like", "reminds me of", "in the same vein",
            "name your", "share your", "list your", "give me your",
            "what are your", "what's your", "drop your",
            "favorite ", "favourite ", "greatest ", "worst "
            // Removed "top ", "best ", "rank your", "ranked", "tier list" — these are list
            // indicators (body has the list), not request indicators (comments have answers).
        )
        /** Phrases that must appear at the START of the title to qualify as a request. */
        private val TITLE_REQ_MARKERS_START = listOf(
            "recommend me", "anyone recommend", "does anyone recommend", "can anyone recommend",
            "someone recommend", "what are some", "what to watch", "looking for",
            "recs for", "any movies like", "any shows like", "any movies that",
            "movies like", "films like", "shows like", "tv shows like", "movie like",
            "what else should i", "what else is like", "reminds me of",
            "name your", "share your", "list your", "give me your",
            "what are your", "what's your", "drop your"
        )
        private val BODY_REQ_MARKERS = listOf(
            "anyone recommend", "does anyone recommend", "can anyone recommend", "recommend me",
            "movies like", "films like", "shows like", "tv shows like", "anything like",
            "looking for", "what to watch", "recs for", "what are some", "similar to",
            "like x but", "in the same vein", "that feel like", "who likes"
        )
        private val META_COMMENT = Regex("(?i)^(why not|i also (love|like|recommend)|have you seen|have you watched|it depends|depends on|not a (movie|film|show)|not really|great list|thanks|same|agreed|this|that|^btw|^fyi|edit:|watchlist|subscribed|following)[a-z0-9 ,'!?.:/-]*$")
        private val NUMBERED = Regex("^\\s*#?(\\d{1,3})\\s*[.)\\]]+\\s+")
        private val BULLET = Regex("^\\s*[-*•▪◦·→>]{1}\\s*")
        private val MARKDOWN_LINK = Regex("^\\s*\\[[^]]+\\]\\([^)]*\\)\\s*$")
        private val LINK_RESOURCE = Regex("\\[[^\\]]+\\]\\((https?://|www\\.)[^)]+\\)")
        private val SEASON_ONLY = Regex("^(season|series)\\s*(?:[0-9]{1,2}|[a-z])\\s*$", RegexOption.IGNORE_CASE)
        private val SEASON_PREFIX = Regex(
            """^(season|series|s)\s*(?:[0-9]{1,2}|[0-9]{1,2}[a-z])\s*[:–—―\-|]?\s*""",
            RegexOption.IGNORE_CASE
        )
        private val SEASON_SUFFIX = Regex("\\s*\\(\\s*(season|series)\\s*(?:[0-9]{1,2}|[0-9]{1,2}[a-z])\\s*\\)\\s*$", RegexOption.IGNORE_CASE)
        private val HEADING_KEYWORDS = listOf(
            "streams", "streaming", "show information", "where to watch", "watch information",
            "movie info", "film info", "series info", "episode info", "honorable mentions",
            "watch now", "sources", "links", "details", "resources", "recommendations",
            "newsletter", "author", "source", "click here", "read more", "full list",
            "discussingfilm", "screenrant", "looper", "variety", "hollywood reporter",
            "the best ", "my top ", "my favorite ", "my must-watch", "my all-time"
        )
        private val BLACKLISTED_SOURCES = listOf(
            "screenrant", "looper", "discussingfilm", "variety", "hollywood reporter",
            "apple podcasts", "spotify", "youtube", "newsletter", "subscribe", "follow us",
            "click here", "read more", "full list", "letterboxd", "imdb", "tmdb",
            "login", "sign up", "free trial", "my interests", "promosky", "discord"
        )
        private val CONVERSATIONAL_BLACKSET = listOf(
            "thank you", "thanks", "agreed", "well said", "true", "this", "that", "same", "lol", "lmao",
            "i love it", "i hate it", "must watch", "good list", "great list", "my favorite", "my fav",
            "highly recommend", "been a fan", "national treasure", "this is amazing",
            "congrats", "congratulations", "sorry", "correction", "just my opinion",
            "apparently", "reportedly", "via @", "year:", "edit:", "update:",
            "honestly", "personally", "imo", "imho", "fwiw", "btw", "fyi",
            "still love", "still watch", "still enjoy", "still think",
            "he could", "she could", "they could", "we could",
            "i'm really", "i'm so", "i'm not", "i'm just",
            "you had me", "you must", "you don't",
            "not gonna", "not counting", "made a", "made my",
            "sound like", "sounds like", "looks like", "feels like",
            "ranked by", "ranked my", "ranked our",
            "weirdly,", "weirdly ", "curious-", "only occasionally",
            "shame they", "oh wow", "oh that's", "man i miss",
            "i really", "i'd be", "i'd love", "i'd watch",
            "best part", "worst part", "favorite part",
            // Position/descriptor phrases — never titles
            "end of", "start of", "middle of", "beginning of", "opening of",
            "first part of", "last part of", "mid part of", "midpoint of",
            "finale of", "climax of", "halfway through",
            "first half of", "second half of",
            "part one", "part two", "part 1", "part 2",
            "act one", "act two", "act 1", "act 2"
        )
        private val SUFFIX_CLEANUP = Regex(
            "(?i)\\s*\\((?:film|movie|tv series|series|miniseries|video game|" +
                "netflix|hulu|peacock|hbo|max|disney\\+?|disney plus|" +
                "prime|prime video|paramount\\+?|paramount plus|" +
                "apple tv\\+?|apple tv plus|crave|fx|ctv|nbc|abc|cbs|" +
                "syfy|amc|bbc|starz|britbox|shudder|mubi|crunchyroll|funimation|" +
                "the cw|cw|fox|tnt|tbs|usa network|bravo|e!|" +
                "youtube premium|amazon|fubuhulu|tubi|pluto|roku)\\s*\\)$"
        )
        private val HEADER_PREFIX = Regex(
            "^(top\\s+\\d|best\\s+\\d|my\\s+\\d|favorite\\s+\\d|must.?watch|hidden gem|criminally)" +
                "|^(top\\s+(ten|five|10|5)|best\\s+(ten|five|10|5))" +
                "|^(my\\s+)?(favorites?|picks?|recommendations?|suggestions?|watchlist)"
        )
        private val SUPERLATIVE_MEDIA = Regex(
            "^(best|greatest|top|worst|underrated|overrated|favorite|favourite|classic)" +
                "\\s+(\\w+\\s+)?(movies?|films?|shows?|series|anime|horror|sci.?fi|comedy|drama|thriller)" +
                "(\\s+of\\s+\\d{4})?$"
        )
        private val DESCRIPTION_FRAGMENT = Regex(
            "(shot\\s+in|set\\s+in|based\\s+on|directed\\s+by|starring|from\\s+each|" +
                "release[d]?\\s+in|animation\\s+studio|sequel\\s+to|prequel\\s+to|" +
                "documentary\\s+about|true\\s+story|biennial|authorized)"
        )
        private val PROSE_MARKERS = listOf(
            "we are ", "we're ", "after that", "come early", "make sure", "starting ",
            "able to ", "here: ", "vote in ", "channel", "edit: ", "https://", "http://",
            "just watched", "just saw", "i think", "i feel", "i love", "i hate",
            "this is a ", "that is a ", "it was ", "amazing!", "incredible!", "fantastic!"
        )
        private val NON_TITLE_TOKENS = listOf(
            "show information", "movie info", "film info", "series info", "episode info",
            "where to watch", "watch information", "watch now", "streaming", "streams",
            "details", "links", "sources", "resources", "watchlist", "we are", "we're",
            "spoilers", "upcoming", "episode", "season", "original title",
            // Position/descriptor phrases — never titles
            "end of", "start of", "middle of", "beginning of", "opening of",
            "first part of", "last part of", "mid part of", "midpoint of",
            "finale of", "climax of", "halfway through",
            "top ", "bottom of", "first half of", "second half of",
            "part one", "part two", "part 1", "part 2",
            "act one", "act two", "act 1", "act 2",
            // Tier labels — never titles
            "silver tier", "gold tier", "bronze tier", "platinum tier",
            "s tier", "a tier", "b tier", "c tier", "d tier", "f tier",
            // Category descriptions — never titles
            "best anime movies", "best anime shows", "best anime series",
            "anime movies", "anime shows", "anime series",
            // Schedule/bio fragments
            "pronouns:", "he/him", "she/her", "they/them", "friday: off", "monday: off"
        )
        private val IMAGE_EMBED = Regex("^\\s*!\\[[^\\]]*\\]\\([^)]*\\)\\s*$")
        /** Strips Unicode emoji characters from titles. */
        private val EMOJI_PATTERN = Regex(
            "[\\p{So}\\p{Cntrl}" +
                "\\u2600-\\u27BF" +
                "\\uFE00-\\uFE0F" +
                "\\u200D" +
                "\\u20E3" +
                "\\uD83C-\\uDBFF" +
                "\\uDC00-\\uDFFF" +
                "]"
        )
        /** Strips trailing hashtags like "#movierecommendation". */
        private val TRAILING_HASHTAG = Regex("\\s*#\\w+\\s*$")
        private val TRAILING_NOISE = Regex(
            """\s*(\(\d{1,3}(\.\d+)?\)|\[\(?\d{1,3}\)?\]|\([uo][pn]v?otes?\)|\(v\d+( (views|k|m))?\))""",
            RegexOption.IGNORE_CASE
        )
        // Opinion/comment parentheticals that should be stripped from titles
        private val OPINION_PARENTHETICAL = Regex(
            "\\s*\\([^)]*\\b(scenes? only|not ranked|depends on mood|rest of it|" +
                "the rest|parts? only|episodes? only|only the|just the|" +
                "anakin|ahsoka|lucas|favorite|favourite|best part|" +
                "imo|imho|fwiw|btw|fyi|laughing because|otherwise|" +
                "except|including|especially|particularly)\\b[^)]*\\)\\s*$",
            RegexOption.IGNORE_CASE
        )
        private val LEADING_NOISE = Regex("^\\s*[#*\\-•▪◦·→>\\d.)\\]]+\\s+")
        private val YEAR_INLINE = Regex("\\s*\\((19\\d{2}|20\\d{2})\\)")

        private val TYPE_HINTS = mapOf(
            "tv" to listOf(" tv", " series", " season", " miniseries", " limited series", " show"),
            "movie" to listOf(" movie", " film")
        )

        private fun hintType(title: String): String? {
            val t = " $title ".lowercase()
            for (hint in TYPE_HINTS["tv"]!!) if (t.contains(hint)) return "tv"
            for (hint in TYPE_HINTS["movie"]!!) if (t.contains(hint)) return "movie"
            return null
        }

        private fun tokens(s: String): Set<String> {
            var t = s.lowercase()
            // Normalize Unicode accents: é -> e, ö -> o, etc.
            t = normalizeAccents(t)
            // Expand common abbreviations before tokenizing
            for ((abbr, full) in ABBREVIATIONS) {
                t = t.replace(abbr, full)
            }
            return t.replace(Regex("[^a-z0-9 ]"), " ")
                .trim()
                .split(Regex("\\s+"))
                .filter { it.length > 1 }
                .map { stem(it) }
                .toSet()
        }

        /** Strip common Unicode accent marks for matching. */
        private fun normalizeAccents(s: String): String {
            var result = s
            for ((from, to) in ACCENT_REPLACEMENTS) {
                result = result.replace(from, to)
            }
            return result
        }

        private val ACCENT_REPLACEMENTS = listOf(
            "\u00E1" to "a", "\u00E0" to "a", "\u00E2" to "a", "\u00E4" to "a",
            "\u00E3" to "a", "\u00E5" to "a", "\u0101" to "a",
            "\u00E9" to "e", "\u00E8" to "e", "\u00EA" to "e", "\u00EB" to "e", "\u0113" to "e",
            "\u00ED" to "i", "\u00EC" to "i", "\u00EE" to "i", "\u00EF" to "i", "\u012B" to "i",
            "\u00F3" to "o", "\u00F2" to "o", "\u00F4" to "o", "\u00F6" to "o",
            "\u00F5" to "o", "\u014D" to "o",
            "\u00FA" to "u", "\u00F9" to "u", "\u00FB" to "u", "\u00FC" to "u", "\u016B" to "u",
            "\u00F1" to "n", "\u00E7" to "c", "\u00DF" to "ss", "\u00F8" to "o", "\u00E6" to "ae"
        )

        /** Minimal English stemmer: strip common plural/possessive suffixes. */
        private fun stem(word: String): String {
            if (word.length <= 3) return word
            // Possessive: 's
            var w = word.removeSuffix("'s")
            // Plural: ies -> y, ses -> s, es -> e, s -> ""
            w = when {
                w.endsWith("ies") && w.length > 4 -> w.dropLast(3) + "y"
                w.endsWith("ses") && w.length > 4 -> w.dropLast(2)
                w.endsWith("es") && w.length > 3 -> w.dropLast(2)
                w.endsWith("s") && !w.endsWith("ss") && w.length > 3 -> w.dropLast(1)
                else -> w
            }
            return w
        }

        /** Lemmy path "0.5" = top-level; nested chains have more separators. */
        private fun isTopLevel(path: String?): Boolean {
            if (path.isNullOrBlank()) return true
            return path.count { it == '.' } == 1
        }

        private val CONVERSATIONAL_COMMENT = listOf(
            "i think", "i feel", "i love", "i hate", "i just", "i was", "i am", "i have",
            "i've seen", "i've been", "i'd be", "i'd love", "i'd watch",
            "you should", "you need", "you have", "do you", "does anyone",
            "can someone", "has anyone", "is there", "are there",
            "the fact", "the thing", "the best", "the worst",
            "this is", "that is", "it is", "there is", "there are",
            "just don", "just learned", "just found", "just saw",
            "welp,", "damn,", "damn ", "lol", "lmao", "haha",
            "copyright should", "solve the problem", "tax write off",
            "i'd be fine", "i'd also", "also love", "also watch",
            "our flag means death", "will forte", "coyote vs",
            "sorry,", "sorry ", "correction:", "correction,",
            "reportedly,", "reportedly ", "apparently,", "apparently ",
            "honestly,", "honestly ", "personally,", "personally ",
            "congrats", "congratulations", "great list", "good list",
            "via @"
        )
        private val COMMENT_PRONOUNS = listOf(
            " i ", " my ", " me ", " we ", " our ", " you ", " your ",
            " he ", " she ", " it ", " they ", " them ", " him ", " her "
        )
        private val COMMENT_VERBS = listOf(
            " think ", " feel ", " love ", " hate ", " watch ", " watched ",
            " remember ", " re-watch ", " considering ", " happened ",
            " released ", " learned ", " found ", " cancelled ", " cancelled ",
            " let ", " take ", " solve ", " fixed "
        )
        private val ABBREVIATIONS = mapOf(
            "dr." to "doctor", "mr." to "mister", "mrs." to "mistress",
            "ms." to "miss", "st." to "saint", "jr." to "junior",
            "sr." to "senior", "vs." to "versus", "vs" to "versus",
            "inc." to "incorporated", "llc" to "llc", "etc." to "etc",
            "tng" to "the next generation", "ds9" to "deep space nine",
            "sg1" to "sg 1", "btas" to "the animated series",
            "tvs" to "the visual series", "og" to "original",
            "rotk" to "return of the king", "fotr" to "fellowship of the ring",
            "t2t" to "the two towers", "got" to "game of thrones",
            "bbt" to "big bang theory", "himym" to "how i met your mother",
            "twd" to "the walking dead", "gotg" to "guardians of the galaxy",
            "sw" to "star wars", "st" to "star trek", "swr" to "star wars rebels",
            "tfa" to "the force awakens", "tlj" to "the last jedi",
            "tros" to "the rise of skywalker", "tlc" to "the last of us",
            "bob" to "breaking bad", "got" to "game of thrones"
        )
    }
}

data class ParsedPick(
    val rank: Int,
    val rawText: String,
    val titleCandidate: String,
    val parsedMediaType: String?,
    val confidence: Double
)

/** One harvested top-level comment treated as a suggestion answer. */
data class AnchoredSuggestion(
    val rawText: String,
    val titleCandidate: String,
    val author: String,
    val commentId: Int,
    val score: Int,
    val confidence: Double
)
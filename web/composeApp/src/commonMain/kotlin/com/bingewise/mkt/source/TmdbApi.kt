package com.bingewise.mkt.source

import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.request.get
import io.ktor.client.request.parameter
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Minimal typed client for the TMDB v3 API. Requires `tmdb.api_key` in kv_meta. */
class TmdbApi(
    private val client: HttpClient,
    private val apiKey: String,
    private val viaDevProxy: Boolean = false
) {

    private val base = if (viaDevProxy) "/tmdb" else "https://api.themoviedb.org/3"

    suspend fun searchMovie(query: String, year: Int? = null): List<TmdbTitle> =
        client.get("$base/search/movie") {
            apiKey()
            parameter("query", query)
            parameter("language", "en-US")
            parameter("include_adult", "false")
            if (year != null) parameter("year", year)
        }.body<TmdbSearchResponse>().results

    suspend fun searchTv(query: String, year: Int? = null): List<TmdbTitle> =
        client.get("$base/search/tv") {
            apiKey()
            parameter("query", query)
            parameter("language", "en-US")
            parameter("include_adult", "false")
            if (year != null) parameter("first_air_date_year", year)
        }.body<TmdbSearchResponse>().results

    suspend fun movieSimilar(tmdbId: Int): List<TmdbTitle> =
        client.get("$base/movie/$tmdbId/similar") { apiKey() }.body<TmdbSearchResponse>().results

    suspend fun tvSimilar(tmdbId: Int): List<TmdbTitle> =
        client.get("$base/tv/$tmdbId/similar") { apiKey() }.body<TmdbSearchResponse>().results

    suspend fun movieRecommendations(tmdbId: Int): List<TmdbTitle> =
        client.get("$base/movie/$tmdbId/recommendations") { apiKey() }.body<TmdbSearchResponse>().results

    suspend fun tvRecommendations(tmdbId: Int): List<TmdbTitle> =
        client.get("$base/tv/$tmdbId/recommendations") { apiKey() }.body<TmdbSearchResponse>().results

    suspend fun discoverMovies(sortBy: String = "vote_average.desc", voteCountGte: Int = 500, limit: Int = 20): List<TmdbTitle> =
        client.get("$base/discover/movie") {
            apiKey()
            parameter("sort_by", sortBy)
            parameter("vote_count.gte", voteCountGte)
            parameter("page", "1")
        }.body<TmdbSearchResponse>().results.take(limit)

    /** Discover movies with full pagination support. */
    suspend fun discoverMoviesPaged(
        sortBy: String = "popularity.desc",
        voteCountGte: Int? = null,
        withGenres: Int? = null,
        page: Int = 1
    ): TmdbSearchResponse =
        client.get("$base/discover/movie") {
            apiKey()
            parameter("sort_by", sortBy)
            parameter("language", "en-US")
            parameter("include_adult", "false")
            if (voteCountGte != null) parameter("vote_count.gte", voteCountGte)
            if (withGenres != null) parameter("with_genres", withGenres)
            parameter("page", page)
        }.body()

    /** Discover TV shows with full pagination support. */
    suspend fun discoverTvPaged(
        sortBy: String = "popularity.desc",
        voteCountGte: Int? = null,
        withGenres: Int? = null,
        page: Int = 1
    ): TmdbSearchResponse =
        client.get("$base/discover/tv") {
            apiKey()
            parameter("sort_by", sortBy)
            parameter("language", "en-US")
            parameter("include_adult", "false")
            if (voteCountGte != null) parameter("vote_count.gte", voteCountGte)
            if (withGenres != null) parameter("with_genres", withGenres)
            parameter("page", page)
        }.body()

    /** Trending movies or TV for the given time window (day/week). */
    suspend fun trendingPaged(mediaType: String, timeWindow: String, page: Int = 1): TmdbSearchResponse =
        client.get("$base/trending/$mediaType/$timeWindow") {
            apiKey()
            parameter("page", page)
        }.body()

    /** Popular movies with pagination. */
    suspend fun moviePopularPaged(page: Int = 1): TmdbSearchResponse =
        client.get("$base/movie/popular") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Top rated movies with pagination. */
    suspend fun movieTopRatedPaged(page: Int = 1): TmdbSearchResponse =
        client.get("$base/movie/top_rated") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Now playing movies with pagination. */
    suspend fun movieNowPlayingPaged(page: Int = 1): TmdbSearchResponse =
        client.get("$base/movie/now_playing") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Upcoming movies with pagination. */
    suspend fun movieUpcomingPaged(page: Int = 1): TmdbSearchResponse =
        client.get("$base/movie/upcoming") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Popular TV shows with pagination. */
    suspend fun tvPopularPaged(page: Int = 1): TmdbSearchResponse =
        client.get("$base/tv/popular") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Top rated TV shows with pagination. */
    suspend fun tvTopRatedPaged(page: Int = 1): TmdbSearchResponse =
        client.get("$base/tv/top_rated") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Fetch a public TMDB list by ID. Returns list metadata + paginated items. */
    suspend fun getList(listId: Int, page: Int = 1): TmdbListDetailsResponse =
        client.get("$base/list/$listId") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    /** Fetch a TMDB collection by ID (e.g. Marvel Cinematic Universe). */
    suspend fun getCollection(collectionId: Int, page: Int = 1): TmdbCollectionResponse =
        client.get("$base/collection/$collectionId") {
            apiKey()
            parameter("language", "en-US")
        }.body()

    /** Get lists that a movie belongs to (useful for discovering list IDs). */
    suspend fun movieLists(movieId: Int, page: Int = 1): TmdbMovieListsResponse =
        client.get("$base/movie/$movieId/lists") {
            apiKey()
            parameter("language", "en-US")
            parameter("page", page)
        }.body()

    companion object {
        val BASE = "https://api.themoviedb.org/3"
    }

    private fun io.ktor.client.request.HttpRequestBuilder.apiKey() {
        parameter("api_key", apiKey)
    }
}

@Serializable
data class TmdbSearchResponse(
    @SerialName("page") val page: Int = 1,
    @SerialName("results") val results: List<TmdbTitle> = emptyList(),
    @SerialName("total_pages") val totalPages: Int = 1,
    @SerialName("total_results") val totalResults: Int = 0
)

/** Response from GET /3/list/{list_id}. */
@Serializable
data class TmdbListDetailsResponse(
    @SerialName("id") val id: Int = 0,
    @SerialName("name") val name: String = "",
    @SerialName("description") val description: String = "",
    @SerialName("item_count") val itemCount: Int = 0,
    @SerialName("page") val page: Int = 1,
    @SerialName("results") val results: List<TmdbTitle> = emptyList(),
    @SerialName("total_pages") val totalPages: Int = 1,
    @SerialName("total_results") val totalResults: Int = 0,
    @SerialName("created_by") val createdBy: String? = null,
    @SerialName("public") val public: Boolean = true
)

/** Response from GET /3/collection/{collection_id}. */
@Serializable
data class TmdbCollectionResponse(
    @SerialName("id") val id: Int = 0,
    @SerialName("name") val name: String = "",
    @SerialName("overview") val overview: String = "",
    @SerialName("poster_path") val posterPath: String? = null,
    @SerialName("backdrop_path") val backdropPath: String? = null,
    @SerialName("parts") val parts: List<TmdbTitle> = emptyList()
)

/** Response from GET /3/movie/{movie_id}/lists. */
@Serializable
data class TmdbMovieListsResponse(
    @SerialName("id") val id: Int = 0,
    @SerialName("page") val page: Int = 1,
    @SerialName("results") val results: List<TmdbListItem> = emptyList(),
    @SerialName("total_pages") val totalPages: Int = 1,
    @SerialName("total_results") val totalResults: Int = 0
)

@Serializable
data class TmdbListItem(
    @SerialName("id") val id: Int = 0,
    @SerialName("name") val name: String = "",
    @SerialName("description") val description: String = "",
    @SerialName("item_count") val itemCount: Int = 0,
    @SerialName("list_type") val listType: String = "",
    @SerialName("iso_639_1") val iso639: String = ""
)

@Serializable
data class TmdbTitle(
    @SerialName("id") val id: Int,
    @SerialName("media_type") val mediaType: String? = null,
    @SerialName("title") val title: String? = null,
    @SerialName("name") val name: String? = null,
    @SerialName("overview") val overview: String? = null,
    @SerialName("poster_path") val posterPath: String? = null,
    @SerialName("backdrop_path") val backdropPath: String? = null,
    @SerialName("release_date") val releaseDate: String? = null,
    @SerialName("first_air_date") val firstAirDate: String? = null,
    @SerialName("vote_average") val voteAverage: Double? = null,
    @SerialName("vote_count") val voteCount: Int? = null,
    @SerialName("popularity") val popularity: Double? = null,
    @SerialName("genre_ids") val genreIds: List<Int> = emptyList(),
    @SerialName("original_language") val originalLanguage: String? = null
) {
    /** 'movie' | 'tv' | null — prefers explicit media_type, falls back to which field is set. */
    fun inferredType(): String =
        mediaType ?: when {
            title != null && name == null -> "movie"
            name != null && title == null -> "tv"
            else -> "movie"
        }

    fun displayTitle(): String = name ?: title ?: ""
    fun airDate(): String? = releaseDate ?: firstAirDate
    fun year(): Int? = airDate()?.takeIf { it.length >= 4 }?.take(4)?.toIntOrNull()
}
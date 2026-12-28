from video.choreography.base import Choreography


class AnimeFeedChoreography(Choreography):

    name             = "anime_feed"
    genre_prompt     = "Anime"
    TARGET_GENRE_IDS = {16, 28, 12}   # TMDB: Animation, Action, Adventure
    MOODS = ["asia"]                  # Welcome: Anime & Asian drama (virtual genres)

    # Exact chip labels from GenrePreferencesScreen FlowRow
    GENRES_TO_ENABLE  = ["Animation", "Action", "Adventure"]
    GENRES_TO_DISABLE = ["Family", "Romance"]

    # Non-popular services to add via the "Add Other Services" search field
    ADDITIONAL_SUBSCRIPTIONS = ["Crunchyroll"]

    # BasicPreferences — anime is TV (22-24 min episodes); movies left at Any length
    MIN_TV_DURATION = "Any length"
    MAX_TV_DURATION = "Up to 30 min"
    OLDEST_DATE     = "Any Date"
    RECENT_DATE     = "Any Date"

    # ContentRating — TV-14
    CONTENT_RATING = "Teen"

    SEARCH_TERMS = [
        {"query": "Demon Slayer",    "view": "post"},
        {"query": "Attack on Titan", "view": "trailer"},
    ]

from video.choreography.web_base import WebChoreography


class WebAnimeFeedChoreography(WebChoreography):
    name = "anime_feed"
    genre_prompt = "Anime"

    LANGUAGE = "en"
    REGION = "US"
    CONTENT_LANGUAGE_PREFERENCE = "ANY"
    CONTENT_RATING = "Teen"
    STREAMING_SERVICES = ["Netflix", "Hulu"]
    ADDITIONAL_SUBSCRIPTIONS = ["Crunchyroll"]
    STAY_CONNECTED = False

    # Deterministic vibe picks (keywords matched against visible titles)
    VIBE_LIKE_KEYWORDS = [
        "Demon Slayer", "Attack on Titan", "Jujutsu Kaisen", "One Piece",
        "Naruto", "My Hero Academia", "Chainsaw Man", "Tokyo Ghoul",
        "Fullmetal", "Hunter", "Dragon Ball", "Bleach", "Spy x Family",
    ]
    VIBE_AVOID_KEYWORDS = [
        "Peppa", "Barney", "Teletubbies", "Cocomelon", "Kids", "Toddler",
    ]
    PREFERRED_GENRE_IDS = [16, 28, 12]  # Animation, Action, Adventure

    SEARCH_TERMS = [
        {"query": "Demon Slayer", "action": "like"},
        {"query": "Attack on Titan", "action": "like"},
    ]

    INCLUDE_ONBOARDING_PAYOFF = True
    FEED_SCROLLS = 8
    EXPLORE_SCROLLS = 8

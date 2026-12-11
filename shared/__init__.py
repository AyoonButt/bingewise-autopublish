"""
shared — code used by both video generation and the marketing engine:
domain models (watchlists, Lemmy/Bluesky views, TMDB titles), API clients
(Lemmy, TMDB, Bluesky, TasteDive), and the PostFormat/PlatformPreset enums
shared with the studio's run contract.
"""

from shared.clients import AgentReachRedditApi, LemmyApi, RedditSourceError, TasteDiveApi, TmdbApi, poster_url
from shared.models import (
    AnchoredSuggestion,
    BluThreadView,
    BlueskyPost,
    LemmyCommentView,
    LemmyPostView,
    ParsedPick,
    RedditCommentView,
    RedditPostView,
    TmdbTitle,
    Watchlist,
    WatchlistItem,
)
from shared.post_format import (
    DISPLAY_RULES,
    PlatformPreset,
    PostFormat,
    StoryCardVariant,
    default_cover_frames,
)

__all__ = [
    "LemmyApi", "TmdbApi", "TasteDiveApi", "poster_url",
    "AgentReachRedditApi", "RedditSourceError",
    "AnchoredSuggestion", "BluThreadView", "BlueskyPost", "LemmyCommentView",
    "LemmyPostView", "ParsedPick", "RedditCommentView", "RedditPostView",
    "TmdbTitle", "Watchlist", "WatchlistItem",
    "DISPLAY_RULES", "PlatformPreset", "PostFormat", "StoryCardVariant", "default_cover_frames",
]

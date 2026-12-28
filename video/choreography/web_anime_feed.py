"""Legacy anime alias.

The anime niche is configured in ``video/lookbook.web.yaml`` (single source of
truth). This class is kept only because ``web_auto_capture``'s fallback imports
it by name; it inherits the lookbook-generated class so its settings can never
drift from the YAML again (they previously disagreed on SEED_SEARCH_LIKES).

Prefer ``get_web_choreography("anime_feed")`` or
``web_auto_capture.py --choreography anime_feed_web``.
"""

from video.choreography.web_lookbook_loader import get_web_choreography_class


class WebAnimeFeedChoreography(get_web_choreography_class("anime_feed")):
    """Thin alias for the lookbook's anime_feed niche."""

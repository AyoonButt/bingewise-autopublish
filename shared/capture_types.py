"""
shared/capture_types.py — canonical capture-type names + legacy aliases.

Canonical names describe what the video IS:
  reaction_reveal  — reaction → Recommended reveal → feed (old type1)
  story_card       — output-first story-card artifact slideshow (old type2)
  silent_reveal    — silent visual-only reveal (old type3)
  shared_watchlist — collaborative shared watchlist / Format B dual (old type4)
  search_save      — search → detail → save/track payoff (old type5)

Legacy `type1`..`type5` values remain accepted in CLI flags, markers, lookbooks
and evaluation reports, and are normalized to the canonical name everywhere.
"""

from __future__ import annotations

from typing import Optional

CAPTURE_TYPES: tuple[str, ...] = (
    "reaction_reveal",
    "story_card",
    "silent_reveal",
    "shared_watchlist",
    "search_save",
)

LEGACY_CAPTURE_TYPE_ALIASES: dict[str, str] = {
    "type1": "reaction_reveal",
    "type2": "story_card",
    "type3": "silent_reveal",
    "type4": "shared_watchlist",
    "type5": "search_save",
}

# Convenience aliases for human/CLI use.
EXTRA_CAPTURE_TYPE_ALIASES: dict[str, str] = {
    "reaction": "reaction_reveal",
    "reveal": "reaction_reveal",
    "artifact": "story_card",
    "storycard": "story_card",
    "silent": "silent_reveal",
    "watchlist": "shared_watchlist",
    "shared_list": "shared_watchlist",
    "search": "search_save",
    "search_track": "search_save",
}

_ALL_ALIASES = {**LEGACY_CAPTURE_TYPE_ALIASES, **EXTRA_CAPTURE_TYPE_ALIASES}

CAPTURE_TYPE_LABELS: dict[str, str] = {
    "reaction_reveal": "Reaction → Recommended reveal → feed",
    "story_card": "Output-first story-card slideshow artifact",
    "silent_reveal": "Silent visual-only reveal",
    "shared_watchlist": "Collaborative shared watchlist (Format B)",
    "search_save": "Search → detail → save/track payoff",
}

CAPTURE_TYPE_LEGACY_NAMES: dict[str, str] = {
    canonical: legacy for legacy, canonical in LEGACY_CAPTURE_TYPE_ALIASES.items()
}


def normalize_capture_type(value: Optional[str], default: Optional[str] = None) -> Optional[str]:
    """Return canonical capture type for a canonical/legacy/alias value.

    Unknown values are returned lowered when `default` is None (so callers can
    surface a validation error); otherwise `default` is returned.
    """
    if value is None:
        return default
    text = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if text in CAPTURE_TYPES:
        return text
    if text in _ALL_ALIASES:
        return _ALL_ALIASES[text]
    return text if default is None else default


def capture_type_choices(*, include_legacy: bool = True) -> list[str]:
    choices = list(CAPTURE_TYPES)
    if include_legacy:
        choices.extend(LEGACY_CAPTURE_TYPE_ALIASES.keys())
    return choices


def legacy_name(capture_type: Optional[str]) -> Optional[str]:
    canonical = normalize_capture_type(capture_type)
    return CAPTURE_TYPE_LEGACY_NAMES.get(canonical, canonical)

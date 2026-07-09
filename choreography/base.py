from __future__ import annotations
from abc import ABC, abstractmethod


class Choreography(ABC):
    name: str              # output filename prefix
    genre_prompt: str      # passed to Gemini caption generator
    TARGET_GENRE_IDS: set  # TMDB genre IDs for this slate

    @abstractmethod
    def execute(self, adb, logcat) -> None:
        """Run the full recording sequence on the device."""
        raise NotImplementedError

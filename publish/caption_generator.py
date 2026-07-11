"""
caption_generator.py — generate a TikTok/Reels caption via Gemini 1.5 Flash.

Usage:
    caption_generator.generate("Anime")  → "Your next binge obsession is here..."
    python publish/caption_generator.py "Anime"
"""

import os
import sys
import logging

import google.generativeai as genai

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import GEMINI_API_KEY

log = logging.getLogger(__name__)

_MODEL = "gemini-1.5-flash"

_PROMPT_TEMPLATE = (
    "Write a punchy TikTok/Reels caption under 150 characters for a short demo video "
    "of an app called BingeWise showing the {genre} recommendation feed. "
    "The caption should make viewers want to download the app. "
    "End with 5 relevant hashtags on a new line. "
    "Return only the caption text — no quotes, no explanation."
)


def generate(genre_prompt: str) -> str:
    """Return a caption string for the given genre prompt."""
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel(_MODEL)

    prompt = _PROMPT_TEMPLATE.format(genre=genre_prompt)
    log.info(f"Generating caption for genre: {genre_prompt}")

    response = model.generate_content(prompt)
    caption = response.text.strip()
    log.info(f"Caption: {caption}")
    return caption


# ---------------------------------------------------------------------------
# CLI: python publish/caption_generator.py "Anime"
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("genre", help='Genre prompt, e.g. "Anime"')
    args = parser.parse_args()
    print(generate(args.genre))

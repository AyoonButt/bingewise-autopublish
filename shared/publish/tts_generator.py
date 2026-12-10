"""
tts_generator.py — generate a spoken voiceover line via Gemini's native TTS.

Reuses GEMINI_API_KEY (same key caption_generator.py already uses) via the
google-genai SDK, which is the one that exposes Gemini's audio-out models —
the older google-generativeai SDK used elsewhere in this repo doesn't.

Usage:
    tts_generator.synthesize("Tired of scrolling past stuff you'd never watch?", "/tmp/hook.wav")
"""

from __future__ import annotations

import os
import sys
import asyncio
import logging
import subprocess
import wave

import edge_tts
from google import genai
from google.genai import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import GEMINI_API_KEY

log = logging.getLogger(__name__)

_MODEL = "gemini-2.5-flash-preview-tts"
# "Algenib" is Google's gravelly-toned prebuilt voice - closer to an epic
# movie-trailer narrator than "Charon" (merely informative), which suits the
# epic-fantasy aesthetic here better than a neutral/bright voice would.
DEFAULT_VOICE = "Algenib"

_SAMPLE_RATE = 24000  # fixed by the model - PCM16 mono at this rate, undocumented elsewhere


def synthesize(text: str, out_path: str, voice_name: str = DEFAULT_VOICE) -> str:
    """Generate a spoken WAV file for `text` at `out_path`, return out_path."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    resp = client.models.generate_content(
        model=_MODEL,
        contents=text,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                )
            ),
        ),
    )
    pcm = resp.candidates[0].content.parts[0].inline_data.data

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(_SAMPLE_RATE)
        wf.writeframes(pcm)

    log.info("tts_generator: wrote %s (%.2fs, voice=%s)", out_path, len(pcm) / 2 / _SAMPLE_RATE, voice_name)
    return out_path


# "Daniel" (British) reads as the closest thing to a serious documentary/
# trailer narrator among macOS's stock `say` voices.
LOCAL_DEFAULT_VOICE = "Daniel"


def synthesize_local(text: str, out_path: str, voice: str = LOCAL_DEFAULT_VOICE, rate: int = 170) -> str:
    """Fallback voiceover via macOS's built-in `say` command - free, instant,
    no API quota, but noticeably more robotic than the Gemini TTS path above.
    Use when the Gemini free-tier daily quota (10 requests/day) is exhausted."""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    aiff_path = out_path.rsplit(".", 1)[0] + "_tmp.aiff"
    subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", aiff_path, text], check=True)
    subprocess.run(["ffmpeg", "-y", "-i", aiff_path, out_path], check=True, capture_output=True)
    os.remove(aiff_path)
    log.info("tts_generator: wrote %s via macOS say (voice=%s)", out_path, voice)
    return out_path


# "en-US-AndrewNeural" is tagged "Warm, Confident, Authentic, Honest"
# (Conversation/Copilot style) - GuyNeural's "Passion" news-narrator delivery
# read as too theatrical; this is calmer and more natural while still having
# some gravitas, free with no daily quota (unofficial use of Edge's public
# Read Aloud service).
EDGE_DEFAULT_VOICE = "en-US-AndrewNeural"


def synthesize_edge(text: str, out_path: str, voice: str = EDGE_DEFAULT_VOICE) -> str:
    """Fallback voiceover via Microsoft Edge's TTS service (the `edge-tts`
    package) - free, no API key, no daily quota, and noticeably more natural
    than macOS `say`. Use when the Gemini free-tier daily quota is exhausted
    and macOS `say` isn't natural-sounding enough."""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    mp3_path = out_path.rsplit(".", 1)[0] + "_tmp.mp3"

    async def _run():
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(mp3_path)

    asyncio.run(_run())
    subprocess.run(["ffmpeg", "-y", "-i", mp3_path, out_path], check=True, capture_output=True)
    os.remove(mp3_path)
    log.info("tts_generator: wrote %s via edge-tts (voice=%s)", out_path, voice)
    return out_path


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Generate a TTS voiceover line")
    parser.add_argument("text")
    parser.add_argument("out_path")
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    args = parser.parse_args()
    synthesize(args.text, args.out_path, args.voice)

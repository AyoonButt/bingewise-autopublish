import os, sys, tempfile, logging, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video.edit.edit_spec import Segment, TextOverlay, AudioCue, EditSpec
from video.edit.ffmpeg_processor import produce
from video.edit.niche_styler import _build_end_card, _wav_duration
from shared.publish import tts_generator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("build_23778")

RAW  = os.path.join(os.path.dirname(__file__), "..", "incoming_videos", "23778.mp4")
MUSIC = os.path.join(os.path.dirname(__file__), "..", "music", "upbeat.mp3")

TAP_CLICK = os.path.join(os.path.dirname(__file__), "..", "assets", "sfx", "tap_click.mp3")
BEAT_DROP = os.path.join(os.path.dirname(__file__), "..", "assets", "sfx", "beat_drop.mp3")
CHIME     = os.path.join(os.path.dirname(__file__), "..", "assets", "sfx", "chime.mp3")

HOOK_LINE   = "Tired of getting movie recommendations from people with terrible taste?"
BRIDGE_LINE = "Follow someone you trust and improve your feed."
CTA_LINE    = "Download BingeWise for free."

HOOK_TEXT   = HOOK_LINE
BRIDGE_TEXT = BRIDGE_LINE

# Contiguous source timeline — no jump cuts. Every segment's start == the previous
# segment's end, so the output is one continuous pass through the recording where
# the less important parts (typing, scrolling, re-scrolls) are just played fast.
SEGS = [
    # (src_start, src_end, speed, label)
    ( 9.5, 15.9, 1.9, "henry_bad_posts"),   # hook: Henry Sanders "Top Liked Posts" (Madame Web, Emoji Movie)
    (15.9, 20.9, 7.0, "typing_noah"),       # sped-up search
    (20.9, 22.4, 1.5, "noah_profile"),      # Noah White profile, orange Follow button
    (22.4, 22.9, 1.0, "follow_tap"),        # cursor taps Follow
    (22.9, 25.7, 6.0, "scroll_posts"),      # sped-up scroll to posts
    (25.7, 29.1, 1.8, "noah_good_posts"),   # Severance / Sopranos / Game of Thrones
    (29.1, 34.4, 7.0, "scroll_back"),       # sped-up re-scroll
    (34.4, 39.3, 1.9, "feed_sopranos"),     # payoff: home feed, The Sopranos card
    (39.3, 40.9, 5.0, "scroll_boys"),       # sped-up scroll
    (40.9, 45.05, 1.5, "feed_boys"),        # The Boys card
    (45.05, 45.28, 0.4, "castle_hold"),     # slow-mo hold on the final Castle poster
]

TAP_SRC_TIME = 22.7        # cursor lands on Follow (OCR: Follow@22.5-22.7 -> Following@22.9)
END_CARD_DURATION = 1.6    # end card over the tail so the Castle poster reads through
END_CARD_DARKEN = 0.35

GEMINI_VOICE = "Charon"                  # deeper, confident male narrator (was "Puck" — read too feminine)
EDGE_VOICE   = "en-US-ChristopherNeural" # male, deep — Edge fallback
LOCAL_VOICE  = "Daniel"


def _segments():
    segs = []
    for start, end, speed, _label in SEGS:
        segs.append(Segment(start, end, speed, source=0))
    return segs


def _cumulative(segs):
    """Return list of (output_start, output_end) per segment."""
    out = []
    t = 0.0
    for s in segs:
        dur = (s.end - s.start) / s.speed
        out.append((t, t + dur))
        t += dur
    return out


def _synthesize(text, out_path):
    """Tier chain: Gemini (Puck) -> edge-tts (AnaNeural) -> macOS say (Daniel)."""
    for fn, kwargs in (
        (tts_generator.synthesize, {"voice_name": GEMINI_VOICE}),
        (tts_generator.synthesize_edge, {"voice": EDGE_VOICE}),
        (tts_generator.synthesize_local, {"voice": LOCAL_VOICE}),
    ):
        try:
            log.info("TTS %s: %r", fn.__name__, text)
            return fn(text, out_path, **kwargs)
        except Exception as exc:
            log.warning("TTS %s failed (%s) — trying next tier", fn.__name__, exc)
    raise RuntimeError(f"All TTS tiers failed for {text!r}")


def main():
    segments = _segments()
    spans = _cumulative(segments)
    total = spans[-1][1]
    by_label = {lbl: spans[i] for i, (_, _, _, lbl) in enumerate(SEGS)}

    hook_span  = by_label["henry_bad_posts"]
    tap_span   = by_label["follow_tap"]
    posts_span = by_label["noah_good_posts"]
    feed_span  = by_label["feed_sopranos"]

    click_out  = tap_span[0] + (TAP_SRC_TIME - SEGS[3][0])
    payoff_out = feed_span[0]
    end_start  = total - END_CARD_DURATION

    log.info("total=%.2f  click=%.2f  payoff=%.2f  end_card=%.2f",
             total, click_out, payoff_out, end_start)

    tmpdir = tempfile.mkdtemp(prefix="bw23778_")
    try:
        hook_wav   = _synthesize(HOOK_LINE,   os.path.join(tmpdir, "hook.wav"))
        bridge_wav = _synthesize(BRIDGE_LINE, os.path.join(tmpdir, "bridge.wav"))
        cta_wav    = _synthesize(CTA_LINE,    os.path.join(tmpdir, "cta.wav"))

        hook_dur   = _wav_duration(hook_wav)
        bridge_dur = _wav_duration(bridge_wav)
        cta_dur    = _wav_duration(cta_wav)
        log.info("wav durations: hook=%.2f bridge=%.2f cta=%.2f", hook_dur, bridge_dur, cta_dur)

        bridge_start = max(hook_span[1] - 0.2, hook_dur + 0.1, 3.9)
        bridge_start = min(bridge_start, tap_span[0] - 0.1)

        overlays = [
            TextOverlay(text=HOOK_TEXT, x="(w-text_w)/2", y="h*0.10",
                        start=0.15, duration=max(hook_span[1] - 0.3, 1.2),
                        fontsize=44, fontcolor="white", box=True, boxcolor="black@0.55"),
            TextOverlay(text=BRIDGE_TEXT, x="(w-text_w)/2", y="h*0.82",
                        start=bridge_start, duration=max(posts_span[1] - bridge_start, 2.5),
                        fontsize=44, fontcolor="white", box=True, boxcolor="black@0.55"),
        ]

        audio_cues = [
            AudioCue(path=hook_wav,   start=0.15, volume=1.0,
                     duck_music=True, duck_amount=0.5, duration=hook_dur),
            AudioCue(path=bridge_wav, start=bridge_start, volume=1.0,
                     duck_music=True, duck_amount=0.5, duration=bridge_dur),
            AudioCue(path=TAP_CLICK,  start=click_out, volume=0.9),
            AudioCue(path=BEAT_DROP,  start=payoff_out, volume=0.9),
            AudioCue(path=CHIME,      start=end_start, volume=0.9),
        ]

        cta_start = min(end_start + 0.3, end_start + END_CARD_DURATION - cta_dur - 0.1)
        audio_cues.append(AudioCue(path=cta_wav, start=cta_start, volume=1.0,
                                   duck_music=True, duck_amount=0.5, duration=cta_dur))

        edit = EditSpec(
            segments=segments,
            overlays=overlays,
            music_path=MUSIC,
            music_volume=0.14,
            color_preset="neutral",
            audio_cues=audio_cues,
            transition_start=None,          # no dip-to-black jump-cut blink
            loop_fade_duration=0.0,         # no fade-in (no black frame at start)
            end_card=_build_end_card(end_start, END_CARD_DURATION),
        )
        edit.end_card.darken = END_CARD_DARKEN

        out = produce(RAW, edit)
        print("OUT:", out)
        return out
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()

import re
import subprocess
import logging

from video.edit.edit_spec import Segment

log = logging.getLogger(__name__)

FREEZE_NOISE        = "-50dB"   # threshold: higher catches near-frozen frames (spinners, etc.)
FREEZE_MIN_DURATION = 0.5       # seconds; blips shorter than this are left at normal speed
FROZEN_SPEED        = 8.0       # frozen/loading segments play at 8× speed
ACTIVE_SPEED        = 1.5       # all other segments play at 1.5× speed

# Onboarding capture taps through a list one item at a time (streaming
# services, genre chips, etc.), producing several near-identical freeze/tap
# cycles in a row. Speeding those up like everything else still reads as "the
# same screen freezing over and over" — so within the onboarding window, runs
# of repeated cycles get hard-cut down to a handful of representative ones
# instead of just played faster. See thin_onboarding_repeats().
ONBOARDING_REPEAT_MIN_RUN    = 3      # cycles needed before any get dropped
ONBOARDING_REPEAT_KEEP       = 2      # cycles kept from the start of a run
ONBOARDING_REPEAT_SIMILARITY = 0.35   # max relative duration difference to count as "the same cycle"


def get_duration(path: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet",
         "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1",
         path],
        capture_output=True, text=True, check=True
    )
    return float(result.stdout.strip())


def detect_frozen_intervals(path: str) -> list[tuple[float, float]]:
    """Run freezedetect and return list of (start, end) frozen intervals."""
    result = subprocess.run(
        ["ffmpeg", "-i", path,
         "-vf", f"freezedetect=n={FREEZE_NOISE}:d={FREEZE_MIN_DURATION}",
         "-f", "null", "-"],
        capture_output=True, text=True
    )
    stderr = result.stderr
    starts = [float(m) for m in re.findall(r"freeze_start: ([\d.]+)", stderr)]
    ends   = [float(m) for m in re.findall(r"freeze_end: ([\d.]+)",   stderr)]

    intervals = list(zip(starts, ends))
    log.info("detect_frozen_intervals: found %d frozen interval(s) in %s", len(intervals), path)
    for s, e in intervals:
        log.info("  frozen: %.2fs – %.2fs (%.1fs)", s, e, e - s)
    return intervals


def build_timeline(path: str) -> list[Segment]:
    """
    Build a Segment list from freeze detection.
    Frozen intervals → FROZEN_SPEED, everything else → ACTIVE_SPEED.
    Falls back to a single full-duration active segment if no freezes found.
    """
    duration = get_duration(path)
    frozen   = detect_frozen_intervals(path)

    if not frozen:
        log.info("build_timeline: no frozen intervals — single active segment")
        return [Segment(start=0.0, end=duration, speed=ACTIVE_SPEED)]

    segments: list[Segment] = []
    cursor = 0.0

    for (fs, fe) in frozen:
        fe = min(fe, duration)
        if fs > cursor + 0.05:
            segments.append(Segment(start=cursor, end=fs, speed=ACTIVE_SPEED))
        if fe > fs:
            segments.append(Segment(start=fs, end=fe, speed=FROZEN_SPEED))
        cursor = fe

    if cursor < duration - 0.05:
        segments.append(Segment(start=cursor, end=duration, speed=ACTIVE_SPEED))

    total_out = sum((s.end - s.start) / s.speed for s in segments)
    log.info(
        "build_timeline: %d segment(s), source=%.1fs → output≈%.1fs",
        len(segments), duration, total_out
    )
    return segments


def thin_onboarding_repeats(segments: list, onboarding_start: float, onboarding_end: float) -> list:
    """Within [onboarding_start, onboarding_end), collapse runs of
    >= ONBOARDING_REPEAT_MIN_RUN near-identical-duration frozen segments down
    to the first ONBOARDING_REPEAT_KEEP, dropping the rest (and whatever short
    active segment sits between them) as a hard jump cut."""
    out: list = []
    i = 0
    n = len(segments)
    while i < n:
        seg = segments[i]
        if seg.speed == FROZEN_SPEED and onboarding_start <= seg.start < onboarding_end:
            dur = seg.end - seg.start
            run = [i]
            j = i
            while True:
                k = j + 1
                if (k < n and segments[k].speed != FROZEN_SPEED
                        and segments[k].end < onboarding_end
                        and (segments[k].end - segments[k].start) < 1.5):
                    k += 1
                if (k < n and segments[k].speed == FROZEN_SPEED
                        and segments[k].start < onboarding_end
                        and abs((segments[k].end - segments[k].start) - dur) <= ONBOARDING_REPEAT_SIMILARITY * dur):
                    run.append(k)
                    j = k
                else:
                    break
            if len(run) >= ONBOARDING_REPEAT_MIN_RUN:
                keep_upto = run[ONBOARDING_REPEAT_KEEP - 1]
                drop_upto = run[-1]
                out.extend(segments[i:keep_upto + 1])
                log.info(
                    "thin_onboarding_repeats: dropped %d repeated cycle(s) between %.2fs-%.2fs (source time)",
                    len(run) - ONBOARDING_REPEAT_KEEP, segments[keep_upto].end, segments[drop_upto].end,
                )
                i = drop_upto + 1
                continue
        out.append(seg)
        i += 1
    return out


def source_to_output_time(segments: list, source_t: float) -> float:
    """Convert a source-time timestamp (as recorded on-device, pre speed-ramp) to
    its corresponding output-time timestamp (post speed-ramp, what drawtext/overlay
    'enable' windows and audio-cue starts are expressed in). Segments must be
    contiguous, in order, and cover [0, duration) — exactly what build_timeline
    returns."""
    output_t = 0.0
    for seg in segments:
        if source_t <= seg.start:
            break
        seg_source_end = min(source_t, seg.end)
        output_t += (seg_source_end - seg.start) / seg.speed
        if source_t <= seg.end:
            break
    return output_t

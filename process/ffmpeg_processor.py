"""
ffmpeg_processor.py — formats raw device recordings for TikTok/Reels.

Two modes per choreography:
  - center_crop : cuts the middle 9:16 slice from the recording
  - pan         : animates a smooth left→right or top→bottom pan
"""

import os
import sys
import ffmpeg
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import PROCESSED_DIR

log = logging.getLogger(__name__)

# Target output dimensions for TikTok / Instagram Reels
OUTPUT_WIDTH  = 1080
OUTPUT_HEIGHT = 1920


def _output_path(input_path: str) -> str:
    os.makedirs(PROCESSED_DIR, exist_ok=True)
    basename = os.path.splitext(os.path.basename(input_path))[0]
    return os.path.join(os.path.abspath(PROCESSED_DIR), f"{basename}_reels.mp4")


def center_crop(input_path: str) -> str:
    """
    Crop the centre 9:16 region from the input video.
    Works best when the device is recorded in portrait at 1080x1920
    (which is what adb screenrecord --size 1080x1920 produces).
    If the source is already 1080x1920, this is a no-op crop that just
    re-encodes to a clean output file.
    """
    out = _output_path(input_path)
    log.info(f"center_crop: {input_path} → {out}")

    probe  = ffmpeg.probe(input_path)
    vstream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    src_w  = int(vstream["width"])
    src_h  = int(vstream["height"])

    # Calculate crop box centred in the source frame
    crop_h = src_h
    crop_w = int(crop_h * OUTPUT_WIDTH / OUTPUT_HEIGHT)

    if crop_w > src_w:
        crop_w = src_w
        crop_h = int(crop_w * OUTPUT_HEIGHT / OUTPUT_WIDTH)

    x_offset = (src_w - crop_w) // 2
    y_offset = (src_h - crop_h) // 2

    (
        ffmpeg
        .input(input_path)
        .video
        .filter("crop", crop_w, crop_h, x_offset, y_offset)
        .filter("scale", OUTPUT_WIDTH, OUTPUT_HEIGHT)
        .output(
            out,
            vcodec="libx264",
            acodec="aac",
            crf=18,
            preset="fast",
            movflags="+faststart"
        )
        .overwrite_output()
        .run(quiet=True)
    )

    log.info(f"center_crop complete: {out}")
    return out


def pan(input_path: str, direction: str = "left_to_right") -> str:
    """
    Animate a slow pan across the video using the zoompan filter.

    direction options:
      "left_to_right" — pans from left edge to right edge
      "top_to_bottom" — pans from top edge to bottom edge

    Best used when the recording is wider than 9:16 (e.g. landscape capture).
    """
    out = _output_path(input_path)
    log.info(f"pan ({direction}): {input_path} → {out}")

    probe   = ffmpeg.probe(input_path)
    vstream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    src_w   = int(vstream["width"])
    src_h   = int(vstream["height"])
    fps_raw = vstream.get("r_frame_rate", "30/1")
    num, den = map(int, fps_raw.split("/"))
    fps     = num / den

    duration_s = float(probe["format"]["duration"])
    total_frames = int(duration_s * fps)

    # zoompan operates on individual frames; output size is OUTPUT_WIDTH x OUTPUT_HEIGHT
    if direction == "left_to_right":
        # x moves from 0 to (src_w - OUTPUT_WIDTH) over the video duration
        x_expr = f"on*{max(src_w - OUTPUT_WIDTH, 0)}/{total_frames}"
        y_expr = f"{(src_h - OUTPUT_HEIGHT) // 2}"
    elif direction == "top_to_bottom":
        x_expr = f"{(src_w - OUTPUT_WIDTH) // 2}"
        y_expr = f"on*{max(src_h - OUTPUT_HEIGHT, 0)}/{total_frames}"
    else:
        raise ValueError(f"Unknown pan direction: {direction}")

    (
        ffmpeg
        .input(input_path)
        .video
        .filter(
            "zoompan",
            z="1",
            x=x_expr,
            y=y_expr,
            d=1,
            s=f"{OUTPUT_WIDTH}x{OUTPUT_HEIGHT}",
            fps=fps
        )
        .output(
            out,
            vcodec="libx264",
            acodec="aac",
            crf=18,
            preset="fast",
            movflags="+faststart"
        )
        .overwrite_output()
        .run(quiet=True)
    )

    log.info(f"pan complete: {out}")
    return out


def process(input_path: str, mode: str = "center_crop", **kwargs) -> str:
    """
    Main entry point called by the watcher.

    mode: "center_crop" | "pan"
    kwargs: passed through to the chosen mode (e.g. direction="top_to_bottom")
    """
    if mode == "center_crop":
        return center_crop(input_path)
    elif mode == "pan":
        return pan(input_path, **kwargs)
    else:
        raise ValueError(f"Unknown processing mode: {mode}")


# ---------------------------------------------------------------------------
# CLI usage: python process/ffmpeg_processor.py <input.mp4> [center_crop|pan]
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    parser = argparse.ArgumentParser(description="Format a recording for TikTok/Reels")
    parser.add_argument("input", help="Path to raw .mp4 from device")
    parser.add_argument("--mode", default="center_crop", choices=["center_crop", "pan"])
    parser.add_argument("--direction", default="left_to_right",
                        help="Pan direction (only used with --mode pan)")
    args = parser.parse_args()

    out = process(args.input, mode=args.mode, direction=args.direction)
    print(f"Output: {out}")

import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video.edit.edit_spec import Segment
from video.edit.niche_styler import build_edit_spec, PAIN_POINT_LEAD, PAIN_POINT_TAIL
from video.edit.ffmpeg_processor import produce

RAW = os.path.join(os.path.dirname(__file__), "..", "incoming_videos", "saturday_cartoon_20260729_043231.mp4")
HOOK = os.path.join(os.path.dirname(__file__), "..", "assets", "hooks", "saturday_cartoon_hook.mp4")
SPLICE = "/tmp/bw15/splice"
EXTRA = [
    HOOK,                                   # 1: hook clip
    f"{SPLICE}/alpha_and_omega.mp4",        # 2
    f"{SPLICE}/yogi_bear.mp4",              # 3
    f"{SPLICE}/open_season_3.mp4",          # 4
    f"{SPLICE}/the_smurfs.mp4",             # 5
    f"{SPLICE}/rio.mp4",                    # 6
    f"{SPLICE}/frozen_rio.mp4",             # 7: frozen under end card
]

def seg(src, start, end, speed):
    return Segment(start, end, speed, source=src)

# Home: 5 posts from Ice Age onward, proper active(1.5x)/frozen(16x) card scroll.
FROZEN = 16.0
segments = [
    seg(1, 0.0, 3.99, 2.40),            # hook clip
    seg(0, 15.8, 17.0, 1.50),           # Ice Age active
    seg(0, 17.0, 26.3, FROZEN),         # Ice Age static
    seg(0, 26.3, 27.5, 1.50),           # Shrek active
    seg(0, 27.5, 36.8, FROZEN),         # Shrek static
    seg(0, 36.8, 38.0, 1.50),           # Mr Fox active
    seg(0, 38.0, 47.2, FROZEN),         # Mr Fox static
    seg(0, 47.2, 48.4, 1.50),           # post 4 active
    seg(0, 48.4, 57.8, FROZEN),         # post 4 static
    seg(0, 57.8, 58.9, 1.50),           # post 5 active
    seg(0, 58.9, 68.2, FROZEN),         # post 5 static
    seg(2, 0.0, 12.0, 17.15),           # Alpha and Omega
    seg(3, 0.0, 11.0, 15.70),           # Yogi Bear
    seg(4, 0.0, 10.0, 14.30),           # Open Season 3
    seg(5, 0.0, 11.0, 15.70),           # The Smurfs
    seg(6, 0.0, 13.0, 18.60),           # Rio
    seg(7, 0.0, 3.0, 1.0),              # frozen Rio under end card
]

hook_out = 3.99 / 2.40
edit = build_edit_spec("saturday_cartoon", segments)
edit.overlays[0].duration = hook_out - PAIN_POINT_LEAD - PAIN_POINT_TAIL
edit.transition_start = hook_out

total = sum((s.end - s.start) / s.speed for s in segments)
print(f"hook_out={hook_out:.2f}s  total={total:.2f}s")
out = produce(RAW, edit, extra_inputs=EXTRA)
print("OUT:", out)

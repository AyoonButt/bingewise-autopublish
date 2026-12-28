# Video Evaluation & Improvement Loop

Every video rendered by `video/edit/watcher.py` is evaluated after processing
and before upload/publish. Reports are written to `logs/evaluations/`
(`EVALUATIONS_DIR`) and aggregated into capture/processing/config feedback.

## What is evaluated (per capture type)

Common to every type:
- output exists / decodes (`ffprobe`), portrait 9:16 (accepts equivalent
  aspect ratios), fps 24–60, audio stream present, duration inside the type
  window, markers sidecar present, capture_type matches markers, account
  cleanup confirmed, welcome mood selection recorded.

Type-specific expectations:

| Type | Expectations checked |
|---|---|
| `type1` Problem → instant output | Recommended-For-You payoff marker present, non-empty Vibe Check deck, feed capture markers/audit present, first feed niche match >= `EVAL_FEED_MATCH_THRESHOLD` (default 0.40), hook beat present, edit spec has reveal transition, end card/CTA, overlays, music, TTS voiceover cues, duration 7–20s |
| `type2` Output-first artifact | Story-card exports >= 1 (warning if < 3 cards), processed output is the exported-card slideshow (not raw sheet fallback), no TTS, duration >= 6s (all watchlist items included, 2s/card) |
| `type3` Silent reveal | Same onboarding/feed/niche checks as type1, **no** ducked TTS voiceover cues, no rendered voiceovers, music bed retained, duration 7–20s |
| `type4` Collaborative Format B | Dual capture paired (`.updater.mp4` sidecar), recipient markers (`watchlist_start`, `list_refresh_start`, `list_refresh_shown`, `detail_open`, `watchlist_end`), updater markers (`search_start`, `detail_open`, `saved_end`), seeded watchlist id + hero title, edit is Format B with phone mockups throughout (two-phone hook opener → two-phone recipient+updater split-screen → single-phone refreshed-list/hero payoff), web capture keeps app header/bottom nav, no TTS, duration 10–20s |
| `type5` Search → detail → save/track | Markers `search_start`, `detail_open`, `saved_end`; no `like_failed`; edit is clipped to the search→saved window; standard processing checks; duration 5–15s |

Each check has `id`, `category` (`technical` / `capture` / `processing` /
`content`), `severity` (`error` fails the run, `warning` lowers score only),
`expected`, `actual`, `detail`, and a `recommendation` when it fails.

`passed` = no failed `error` checks. `score` = weighted percentage of passed
checks (errors weight 2, warnings weight 1).

## Feedback for improving capture and processing

Failed checks map to canonical recommendations (`REC_CATALOG` in
`video/evaluate.py`) grouped by area:

- `capture`: missing markers, onboarding payoff/vibe/moods, feed missing,
  Type 4 pairing/markers, Type 5 search/like confirmation, cleanup.
- `processing`: duration outside window, reveal transition/end card missing,
  TTS present on Type 3, Type 2 sheet fallback, Type 5 not clipped, music/audio.
- `config`: low feed niche match (`moods`, `vibe_like_keywords`,
  `preferred_genre_ids`, `streaming_services`, `additional_subscriptions`,
  `seed_search_likes`).

## Reports and aggregation

- Per-run report: `logs/evaluations/<slug>_<type>_<stem>_<timestamp>.json`
- Plain log output: printed in `watcher.log`
- Engine queue-only mode includes an `evaluation` summary
  (`passed`, `score`, `failed_checks`, `failed_warnings`, `recommendations`)
  on the queued video run.
- Aggregate report:

```bash
python3 video/evaluate.py --report
python3 video/evaluate.py --report --json
python3 video/evaluate.py --report --eval-dir ./logs/evaluations
```

Aggregation (`logs/evaluations/summary.json`) provides:
- pass rate / failed counts / average score overall
- breakdowns `by_type`, `by_slug`, `by_backend`
- `failed_checks` frequency + severity
- `recommendations` rollup with affected types/slugs/examples
- `suggested_actions` with fields to tune and next-step guidance (e.g. reduce
  `feed_scrolls` when duration is too long; tune niche config when feed match
  is low; re-QA selectors when onboarding markers are missing).

## Manual single-video evaluation

```bash
python3 video/evaluate.py --video processed_videos/<file>.mp4 \
  --markers incoming_videos/<file>.markers.json \
  --slug anime_feed --capture-type type1 --save
```

## Environment

- `EVALUATIONS_DIR` — report directory (default `./logs/evaluations`)
- `EVAL_FEED_MATCH_THRESHOLD` — niche match threshold (default `0.4`)
- `EVAL_STRICT=1` — block upload/publish when error checks fail (default off;
  evaluation is recorded either way)
- `TYPE1_EDIT_VARIANT` — `react_to_reveal` (default: hook → 2 Vibe like taps →
  Recommended reveal → feed) or `full` (hook → mood pick → Vibe → reveal →
  feed → explore control).

Type 1/3 also get a `payoff_reveal_timing` warning when the Recommended reveal
lands after 4.5s (research target: app payoff within ~3s); Type 4 checks
captions + hook beat; Type 5 checks hook beat. Edit variant is recorded in the
report's `metrics.edit_spec.edit_variant`.

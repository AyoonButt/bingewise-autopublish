# Capture Types — Naming Convention

Canonical capture types describe what the video **is**. Legacy numeric names
(`type1`–`type5`) are still accepted everywhere (CLI flags, markers, old
sidecars/reports) and are normalized to the canonical names automatically.

| Canonical name | Legacy | What it is | Edit / processing |
|---|---|---|---|
| `reaction_reveal` | `type1` | Reaction → Recommended reveal → feed | Default variant `react_to_reveal`: hook ≤1.5s → up to 2 Vibe taps → reveal (~3s) → feed (~5s); captions/music/TTS; ~11.5s |
| `story_card` | `type2` | Output-first story-card Reels (Marketing Studio slideshow format) | One cover PNG + seeded watchlist items in markers → watcher renders one body card per item + CTA (no card cap) → slideshow (no raw sheet fallback), no TTS, 2s/card, min 6s |
| `silent_reveal` | `type3` | Silent visual-only reveal | Same marker timeline as reaction_reveal, no TTS cues, music + captions retained |
| `shared_watchlist` | `type4` | Collaborative shared watchlist (dual capture → Format B) | Recipient + `.updater.mp4` pair → **two-phone hook opener** + synced **two-phone split-screen** (list + partner add simultaneously) + **single-phone payoff** (refreshed list/hero detail) — phone mockup frames + blurred story-card backdrop persist throughout, no CTA over payoff, no TTS, 10–20s. Web recordings keep the full frame (app header + bottom nav visible; Android-only OS-chrome crop skipped). |
| `search_save` | `type5` | Search → detail → save/track payoff | Hook slot `[0, hook_end]` preserved before the clipped search→saved window; after the detail opens, capture scrolls the TMDB/JustWatch **streaming availability card** (`stream_providers` / `providers_shown` markers) into view when provided, then tracks/saves; `Found it. Saved it.` caption, 5–15s |

## Where names appear

- **CLI**: `--capture-type reaction_reveal|story_card|silent_reveal|shared_watchlist|search_save`
  (legacy `type1`..`type5` still accepted).
- **Markers sidecar / lookbook / task configs**: written as canonical names.
  Old markers containing `type1`..`type5` are normalized when read.
- **Evaluation reports**: `capture_type` is canonical; historical reports with
  legacy names are normalized on load/aggregation. Check IDs and recommendation
  codes use canonical prefixes (`story_card_*`, `shared_watchlist_*`,
  `search_save_*`, `silent_*`).
- **Engine queue runs**: `capture_type` is canonical.
- **Edit variant**: `REACTION_REVEAL_EDIT_VARIANT` (legacy env alias
  `TYPE1_EDIT_VARIANT` accepted): `react_to_reveal` (default) or `full` control.

## Story-card Reels music (per-list selection)

`story_card` no longer uses one hard-coded track per niche slug. Before rendering,
`video/edit/music_selector.py` profiles the actual list (watchlist name/description,
each item's title + overview, lookbook niche context, picked welcome moods and
vibe-liked genre ids) and scores every track in `assets/music/track_manifest.json` on:

- theme/tag affinity (anime/action, horror/dark, romance, comedy, kids, sci-fi, cozy...)
- energy + valence fit for this list
- a small prior for the legacy niche default track

The winning track's metadata also drives the audio edit:

- cards are cut on a beat grid from the track BPM (whole beats per card, ~1.75–2.45s)
- dead intros are skipped via each track's `start_offset`
- audio is loudness-normalized (`loudnorm`, target ~-15 LUFS) with 0.35s fade-in and 1.1s fade-out

Inspect a pick without rendering:

```bash
python3 -m video.edit.music_selector --slug anime_feed --watchlist-id 47
python3 -m video.edit.music_selector --slug horror_feed --watchlist-json watchlist.json --json
```

## Run the Reels pipeline on existing watchlists (no recapture)

`video/edit/watchlist_reel.py` renders the full `story_card` Reels pipeline
directly from an existing backend watchlist payload — no screen recording or
device/browser session needed:

1. load the watchlist (`--watchlist-id` / `--watchlist-json` / `--markers`)
2. render cover + one body card per item + CTA in `marketing_out/story_cards/<slug>/`
3. select the list-appropriate music and beat-sync card timing
4. encode the Reel and evaluate it
5. (unless `--render-only`) upload to R2, caption, and enqueue a draft video run

```bash
# local render + evaluation only
python3 -m video.edit.watchlist_reel --watchlist-id 47 --slug anime_feed --render-only

# full pipeline → R2 upload + caption + draft queue run (publish later from the queue)
python3 -m video.edit.watchlist_reel --watchlist-id 48 --slug mcu

# custom/saved watchlist JSON, e.g. an MCU list
python3 -m video.edit.watchlist_reel --watchlist-json mcu_watchlist.json --slug mcu

# private existing watchlist (Bearer token or BINGEWISE_ACCESS_TOKEN)
python3 -m video.edit.watchlist_reel --watchlist-id 123 --slug horror_feed --token "$TOKEN"
```

Notes:
- Public watchlists work by id with no auth; private ones need `--token`/
  `BINGEWISE_ACCESS_TOKEN`.
- Rendered cards overwrite `marketing_out/story_cards/<slug>/`; use a unique
  `--slug` per list you want to keep side by side.
- Full runs queue a **draft** `story_card` video run; publish/approve via the
  Studio queue or `python3 -m engine --publish-queue --media-type video`.
- `--json` prints a machine-readable summary (cards, music pick, evaluation,
  R2 URL, run id).

## Compatibility helpers

`shared/capture_types.py`:

- `normalize_capture_type(value)` — canonicalizes canonical/legacy/alias
  values (e.g. `type1` → `reaction_reveal`).
- `capture_type_choices()` — CLI choices (canonical + legacy).
- `CAPTURE_TYPE_LABELS` / `CAPTURE_TYPE_LEGACY_NAMES`.

## Per-post trailer hooks (`search_save` / any capture)

`video/hooks/trailer_hook.py` generates a per-post 2s hook from the title's real
TMDB trailer (embedded YouTube player — no AI generation) on the title's blurred
TMDB backdrop:

```bash
# tv_trailer | phone_trailer | trailer_card
python3 -m video.hooks.trailer_hook --slug anime_feed --tmdb-id 1311031 \
  --media-type movie --style phone_trailer
# -> assets/hooks/anime_feed/1311031/phone_trailer.mp4 (+ .json sidecar)
```

- `--list-trailers` prints TMDB's YouTube videos. By default the generator asks
  the embedded player for the trailer's duration and starts around the middle
  (auto-adjusted for playback warm-up); `--start <sec>` overrides with an exact
  embed offset; `--force` regenerates a cached hook. If a trailer embed renders
  blank it falls back to the next-ranked official trailer. Default output:
  `assets/hooks/<slug>/<tmdb_id>/<style>.mp4`.
- Pass it to web capture (the `.json` sidecar supplies the search title/query):
  ```bash
  python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web \
    --capture-type search_save --hook assets/hooks/anime_feed/1311031/phone_trailer.mp4
  ```
  `--query "<title>"` overrides the sidecar query. Markers record `search_query`,
  `hook_asset`, `hook_style`, `hook_title`, `hook_tmdb_id`, `hook_youtube_key`.
- When `hook_asset` is present the edit keeps the real hook visible (skips the
  generated story-card cover intro + generic pain-point line) and overlays a
  title-aware hook caption (`Saw the trailer for {title}.`) before the
  search/detail/save payoff and end card.

For `search_save`, the capture closes the tracking sheet and shows the provider card from the title's detail page (`Stream:` / `Rent:` / `Buy:` chips + JustWatch attribution) before the save action. Provider names are stored in `stream_providers`, and the closing CTA is shortened for custom-hook runs so the availability card stays readable.

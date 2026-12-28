# BingeWise Autopublish

Headless pipeline that captures BingeWise app sessions, edits them into
Reels/TikTok videos, and publishes them — plus the Marketing Studio engine
that decides slideshow-vs-video posts and schedules them via Buffer.

## Layout

| Path | What |
|---|---|
**Video generation** — capture → edit → mp4:

| `video/` | Video generation: `capture/mobile/` Android runners (ADB) + `capture/web/` Playwright runners, `choreography/` niche scripts + lookbooks (`lookbook.yaml`, `lookbook.web.yaml`), `edit/` watcher + ffmpeg pipeline (`watcher.py`, `ffmpeg_processor.py`, `niche_styler.py`, `edit_spec.py`; story-card PNGs burn in as intro/CTA `ImageOverlay`s), `evaluate.py` per-type post-processing evaluation + feedback reports, `mockup/` hook captures, `teardowns/` reference videos, `tests/` manual on-device ADB scripts, `record_feed.py` |
| `slideshow/` | Slideshow generation: Lemmy/Bluesky/TasteDive sourcing + parsers + quality filter, TMDB resolution pipeline, PostFormat run planning (`runs.py`), ffmpeg slideshow renderer (`slideshow.py`) |
| `engine/` | Engine (control plane): shared run queue + contract (`bridge.py`), queue publisher direct/Buffer (`publisher.py`), due-run scheduler, hosted API (`server.py`), niche campaigns, CLI entry (`python3 -m engine …`) |
| `shared/` | Shared by video/slideshow/engine: domain models (watchlists, Lemmy/Bluesky views, TMDB titles), welcome mood catalog (`moods.py`), API clients (Lemmy/TMDB/Bluesky/TasteDive), PostFormat/PlatformPreset enums, and `publish/` adapters (R2 upload, Meta Instagram, TikTok, Gemini captions/TTS, Buffer client) |
| `web/` | Web interface: vendored Marketing Studio app (Kotlin/Wasm UI + Rust/Tauri shell) — see its `VENDORED.md` |
| `assets/` | Media assets: branding/badges/hooks, `music/` beds, `garden-gpt-image-2/` generated art |
| `docs/` | Plans & design docs (content plan, production plan, web-capture README, engine plan) |
| `tests/` | Offline unit tests (engine/slideshow/shared) — **not** device scripts (those are in `video/tests/`) |
| `scripts/` | Setup helpers (`setup_web_capture.sh`) |

Root files: `config.py` (single env-driven config), `cron_setup.sh` (capture + watcher cron wiring), `run_test.sh` (device test runner), `requirements.txt`, `.env.example`.

Runtime state (never committed): `incoming_videos/`, `processed_videos/`,
`marketing_out/` (engine queue + story-card exports), `logs/`.

## Quick start

```bash
cp .env.example .env   # fill keys: R2, TMDB, Buffer, Meta/TikTok, Gemini
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium   # web capture only

# Web capture backend (see docs/README_WEB_CAPTURE.md)
WEB_BASE_URL=https://your-web-app python3 video/capture/web/web_auto_capture.py --all --concurrency 2

# Always-on watcher: video/edit/ -> shared/publish/ (+ engine queue with ENGINE_QUEUE_ONLY=1)
python3 video/edit/watcher.py

# Marketing engine: sourcing, queue, scheduler, hosted API
python3 -m engine --mode community --community movies
python3 -m engine --list-queue
python3 -m engine --serve            # http://127.0.0.1:8790
python3 -m engine --schedule-worker  # publishes due approved runs
```

## Tests

```bash
python3 -m unittest discover -s tests -v   # offline unit tests (fakes/mocks, no device/network)
```

`video/tests/test_*.py` are manual hardware scripts, not part of the unit suite.

## Docs

- `docs/MARKETING_ENGINE_PLAN.md` — engine architecture, phases, run contract
- `docs/REDDIT_SOURCING_PLAN.md` — Reddit list sourcing via agent-reach (`--mode reddit|reddit-anchored`)
- `docs/README_WEB_CAPTURE.md` — web capture backend setup/ops
- `docs/VIDEO_TYPE_PRODUCTION_PLAN.md`, `docs/bingewise-video-content-plan.md` — video content formats
- `docs/VIDEO_EVALUATION.md` — per-type evaluation checks, reports, and improvement feedback loop
- `docs/CAPTURE_TYPES.md` — canonical capture-type naming (`reaction_reveal`, `story_card`, `silent_reveal`, `shared_watchlist`, `search_save`; legacy `type1`–`type5` aliases)
- `docs/MIGRATION_WEB_ONBOARDING_PLAN.md` — web onboarding migration plan

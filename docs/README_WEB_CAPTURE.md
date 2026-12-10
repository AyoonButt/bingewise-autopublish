# Web Mobile-UI Capture (New Onboarding)

This repo now supports a **web capture backend** that drives the `bingewise-web` mobile UI (new onboarding v2) with Playwright, records the session, and emits the same raw-video contract used by the existing processing/publishing pipeline.

## What it does

- Runs the new onboarding: **Welcome -> Region/Language -> Ratings -> Streaming -> Stay Connected -> Vibe Check -> Taste Calibration -> Recommended For You**.
- Seeds taste (vibe picks + search-like), then records **Feed + Explore** (and can include the Recommended-For-You payoff as the reveal beat).
- Writes one mp4 to `incoming_videos/` plus a `.markers.json` sidecar.
- `video/edit/watcher.py` can process the output unchanged.

## Setup

```bash
./scripts/setup_web_capture.sh
```

Or manually:

```bash
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium
```

## Configure

Set env vars (or `.env`):

- `WEB_BASE_URL` (required for real runs) — e.g. `https://staging.bingewise...` or `http://localhost:3000`
- `WEB_HEADLESS=1` (set `0` to watch)
- `WEB_MAX_CONCURRENCY=2`
- `WEB_VIEWPORT_WIDTH=390` / `WEB_VIEWPORT_HEIGHT=844` / `WEB_DEVICE_SCALE_FACTOR=3`
- `ACCOUNT_EMAIL_DOMAIN` / `ACCOUNT_PASSWORD`

## Run

Single run:

```bash
WEB_BASE_URL=https://your-web-app python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web
```

Parallel runs (isolated browser contexts):

```bash
WEB_BASE_URL=https://your-web-app python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --count 4 --concurrency 2
```

All web niches from `lookbook.web.yaml`:

```bash
WEB_BASE_URL=https://your-web-app python3 video/capture/web/web_auto_capture.py --all --concurrency 2
```

Android backend still works:

```bash
python3 video/capture/mobile/auto_capture.py --backend android --choreography anime_feed
```

## Niche config

- Web niches: `lookbook.web.yaml` (new-onboarding schema).
- Example hand-authored niche: `video/choreography/web_anime_feed.py`.
- Loader: `video/choreography/web_lookbook_loader.py`.

Web schema fields: `language, region, content_language_preference, content_rating, streaming_services, additional_subscriptions, stay_connected, vibe_like_keywords, vibe_avoid_keywords, search_terms, include_onboarding_payoff, feed_scrolls, explore_scrolls`.

## Notes / limitations

- The web flow depends on live selectors/text in `bingewise-web`; if UI copy changes, adjust `video/choreography/web_base.py`.
- Account creation uses throwaway `bw<ts>@ACCOUNT_EMAIL_DOMAIN` and attempts deletion at the end (best-effort). Confirm your environment allows this.
- Vibe Check is dynamic; the choreography picks by keyword heuristics for determinism but may need per-niche tuning.
- Playwright records webm/mp4 depending on platform; `web_auto_capture.py` normalizes/concats via ffmpeg before dropping into `incoming_videos/`.
- For download-converting content, keep `include_onboarding_payoff: true` so the Recommended-For-You reveal becomes the transition/payoff beat (markers remap `feed_start` to the reveal).

# Web Mobile-UI Capture (New Onboarding)

This repo now supports a **web capture backend** that drives the `bingewise-web` mobile UI (new onboarding v2) with Playwright, records the session, and emits the same raw-video contract used by the existing processing/publishing pipeline.

## What it does

- Runs the new onboarding: **Welcome (mood tiles) -> Region/Language -> Ratings -> Streaming -> Vibe Check -> Taste Calibration -> Recommended For You -> Stay Connected**. Ratings clicks are verified against the selected-rating summary card and retried until React hydrates, so a dropped click cannot silently leave the store on the default `All` setting.
- On Welcome it taps the niche's `moods` tiles (`What sounds good tonight?`, up to 3), then Continue; mood genre ids merge into `preferredGenres` (same channel the app writes), so they also steer Vibe Check decisions and the feed.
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

## Local niche audit (no accounts, no video, no R2)

The 99-niche catalog can be audited cheaply with the guest **Recommended For You** preview flow — it never creates an account, never records video, and never uploads to R2:

```bash
# Audit all web niches (guest onboarding -> Recommended For You only)
WEB_BASE_URL=http://localhost:3000 python3 scripts/audit_web_niches.py --all --concurrency 2

# Or audit selected slugs
WEB_BASE_URL=http://localhost:3000 python3 scripts/audit_web_niches.py \
  --slugs shonen_action,anime_romance_feed --concurrency 2
```

Reports land in `logs/niche_audit/<timestamp>/`: `summary.md` (PASS / NEEDS_TUNING / FAIL with grouped flags), `summary.json`, and one compact JSON per niche. Flags cover missing moods/providers/additional subscriptions, rating mismatches, empty/no-like Vibe decks, empty previews, preview target-genre match below `EVAL_FEED_MATCH_THRESHOLD` (40%), and **semantic specificity** checks split by movie vs TV preview (`preview_movie_specific_low` / `preview_tv_specific_low`: target overlap excluding broad genres like Drama/Comedy/Action/Mystery/Thriller). No `incoming_videos/`, `processed_videos/`, or `web_recordings/` media is created.

Before Recommended For You, capture aligns the onboarding store's preview preferences with the niche lookbook: `preferredGenres` = the niche's `preferred_genre_ids` + relevant niche virtual genres (Anime/K-Drama/C-Drama/J-Drama/Bollywood/Telenovela), and `vibeSoftAvoidedGenres` = the lookbook `avoid_genre_ids`. This mirrors the legacy mobile genre-preference step (web onboarding v2 only has mood tiles) and prevents a single broad mood/liked title from polluting the preview with generic popular titles. Vibe Check decisions remain recorded in markers/video. The web client also maps movie genre IDs to TV genre taxonomy per media type before calling the TV preview endpoint. Backend-side (`REST-API` `GenreTaxonomy` + preview/vibe ranking weights) translates movie-only genre IDs (Horror 27, Romance 10749, Sci-Fi 878, Thriller 53, etc.) into TV equivalents per media type and weights genre fit strongly enough to beat raw popularity; deploy the backend change for the TV endpoint to fully honor niche targeting. Virtual genres are only the backend-defined 9001-9011/9013 ids: real TMDB ids above 9000 (Romance 10749, Music 10402, War 10752, and TV genres 10759-10768) still need taxonomy mapping, so client/backend/audit helpers check the explicit virtual-id set rather than `id >= 9000`. Backend `PostDto` responses use camelCase keys (`posterPath`, `postId`, `genreIds`, `contentRating`, ...) expected by web and mobile, while still accepting legacy snake_case on input; snake_case output leaves the Vibe deck empty and drops posters/ratings. Preview responses also attach backend-computed `virtualGenreIds` (Anime, K/C/J-Drama, ...) just like the vibe slate, and TV requests drop media-incompatible ids (Music 10402, TV Movie 10770, movie-only virtuals 9005-9007/9010). The capture script verifies the lookbook preview preferences survived the calibration reload (retrying if a pending page update reverted them) and forces Recommended For You if calibration does not auto-advance. For broad/theme niches that TMDB genres cannot express, lookbook entries can add curated `anchor_tmdb_keys` (`"tmdbId:movie|tv"`): capture seeds them into the onboarding store before Vibe Check, sends them as `anchorTmdbKeys` on vibe/preview requests, the backend resolves each anchor's TMDB recommendation neighborhood (in-memory + shared persistent cache, warmed at startup) with a local-vector fallback, and boosts matching catalog titles. Audit verifies preview overlap against the same neighborhood. Explicit anchors are persisted per user on onboarding finalize; the main recommendation path also uses feedback liked titles as dynamic seeds and tops up anchor-neighbor candidates when the ML page has none.

Provider configurations use the backend's canonical names (`Rakuten Viki`, `Paramount Plus`, `HBO Max`, `BritBox`, `Bet+`, `MUBI`); the capture clicks provider tiles by exact `aria-label` so channels/free variants (e.g. `HBO Max Free`) are not selected by accident.

For a selective full render check of a flagged niche, run the normal capture + watcher with `VALIDATE_ONLY=1`:

```bash
VALIDATE_ONLY=1 CAPTION_PROVIDER=template ENGINE_QUEUE_ONLY=0 \
python3 video/edit/watcher.py
```

`VALIDATE_ONLY=1` renders and evaluates locally, skips R2 upload, captions, queueing, and publishing, saves a tiny markers snapshot under `logs/validation_markers/`, and deletes the raw + processed MP4s.

## Niche config

- Web niches: `lookbook.web.yaml` (new-onboarding schema) is the **single source of truth**.
- The catalog now has **99 web niches**: 5 original web-native (`anime_feed`, `horror_feed`, `romcom_feed`, `scifi_feed`, `thriller_feed`), 50 adapted from the legacy mobile `lookbook.yaml`, and 44 new curated niches (including `shonen_action`, `anime_romance_feed`, `ghibli_slice_of_life`, `portal_fantasy_feed`, `kdrama_romance_feed`, and more).
- `video/choreography/web_anime_feed.py` is a thin legacy alias that inherits the lookbook's `anime_feed` class (kept only for the capture fallback import).
- Loader: `video/choreography/web_lookbook_loader.py` (`get_web_choreography`, `get_web_choreography_class`).
- Capture examples: `--choreography anime_romance_feed_web`, `--choreography shonen_action_web`, or `--all --concurrency 2` for every web niche.

Web schema fields: `language, region, content_language_preference, content_rating, moods, streaming_services, additional_subscriptions, stay_connected, vibe_like_keywords, vibe_avoid_keywords, preferred_genre_ids, avoid_genre_ids, search_terms, seed_search_likes (opt-in), vibe_strict_mixed, vibe_reject_to_expand, vibe_reject_offniche, include_onboarding_payoff, feed_scrolls, explore_scrolls`.

`moods` takes up to 3 ids from the welcome picker: `laugh` (Make me laugh / Comedy 35), `thrill` (Edge of my seat / Thriller 53 + Mystery 9648), `cozy` (Something cozy / Romance 10749 + Drama 18), `mind` (Mind-bending / Sci-Fi 878 + Mystery 9648), `family` (Family night / Family 10751 + Animation 16), `asia` (Anime & Asian drama / virtual 9001-9004 + 9015 Asian Cinema). They are tapped on `/onboarding` and recorded in the markers sidecar as `welcome_moods`, `welcome_mood_labels`, `welcome_mood_genres`; `video/verify_feed.py` and the engine queue echo them.

Mobile capture supports the same welcome picker: `video/lookbook.yaml` niches can set `moods` (otherwise derived from `genres_enable`/`target_genre_ids`), and `video/choreography/base.py` drives the new mobile wizard (`Welcome moods -> Region/Language -> Content Rating -> Streaming -> Stay Connected -> Vibe Check -> Taste Calibration -> Recommended For You` + account overlay), with the legacy wizard kept as a fallback.

## Notes / limitations

- The web flow depends on live selectors/text in `bingewise-web`; if UI copy changes, adjust `video/choreography/web_base.py`.
- Account creation uses throwaway `bw<ts>@ACCOUNT_EMAIL_DOMAIN` and attempts deletion at the end (best-effort). Confirm your environment allows this.
- Vibe Check is dynamic; the choreography picks by keyword heuristics for determinism but may need per-niche tuning.
- Playwright records webm/mp4 depending on platform; `web_auto_capture.py` normalizes/concats via ffmpeg before dropping into `incoming_videos/`.
- For download-converting content, keep `include_onboarding_payoff: true` so the Recommended-For-You reveal becomes the transition/payoff beat (markers remap `feed_start` to the reveal).

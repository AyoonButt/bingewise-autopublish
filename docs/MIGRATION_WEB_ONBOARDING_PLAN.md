# Migration Plan: Mobile-App (ADB) Capture -> BingeWise Web Mobile-UI + New Onboarding

## 1. Goal

Move the auto-video/capture/content pipeline from the **old Android app onboarding/UI (ADB-driven)** to the **BingeWise web app's mobile UI** (`/Users/ayoon/Documents/bingewise-web`), using the **new onboarding flow**, while preserving the existing video processing/publishing pipeline and enabling **multiple simultaneous capture sessions**.

This plan assumes the web mobile UI is a near-replica of the mobile app (confirmed), so capture output is visually acceptable for mobile-style content.

---

## 2. Current State (what exists today)

### 2.1 End-to-end flow
1. `video/capture/mobile/auto_capture.py` (CLI entry) loads a choreography, drives a connected Android device via ADB, pulls a screen recording, prepends a prebuilt hook clip, writes a `.markers.json` sidecar, and drops one raw mp4 into `incoming_videos/`.
2. `video/edit/watcher.py` watches `incoming_videos/`, waits for file stability, analyzes video, builds an edit spec, renders (ffmpeg/styler), generates TTS/caption, uploads to R2, publishes to IG/TikTok, then cleans up.
3. `publish/*` and `process/*` are capture-source agnostic (they consume a local video file).

### 2.2 Mobile/old-onboarding coupling (must change)
- `config.py`: Android-specific (`APP_PACKAGE=com.bingewise.app`, `ADB_DEVICE_SERIAL`, device screenrecord paths, large `SHARED_COORDS` map, dropdown option coords).
- `video/capture/mobile/adb_controller.py`: ADB-only (app launch/clear, `screenrecord`, `uiautomator` dump, tap/type/swipe, pull). Single-device oriented.
- `video/capture/mobile/logcat_reader.py`: Android logcat parsing used for feed/trailer training signals.
- `video/choreography/base.py`: hardcoded **old mobile wizard** and app semantics:
  - Account: mobile register screen fields + "Create Account".
  - Onboarding (`_setup_onboarding`): `Welcome -> BasicPreferences (language/region + movie/TV duration + date range) -> StreamingServices -> GenrePreferences (prefer/avoid + reorder) -> ContentRating -> NotificationsSetup -> AccountPrivacy -> ReviewFinish`.
  - Training: logcat-driven `TARGET_GENRE_IDS` gating, like/not-interested on Home, like trailers on Explore, refresh feeds.
  - Recording (`_run_recording`): records **only** home feed + explore feed (onboarding is explicitly *not recorded*).
  - Deletion: Settings -> Account Settings -> Delete Account dialogs.
- `video/choreography/lookbook_loader.py` + `lookbook.yaml`: schema maps to old wizard fields (`GENRES_TO_ENABLE/DISABLE`, `MIN/MAX_*_DURATION`, `OLDEST/RECENT_DATE`, `CONTENT_RATING`, streaming, search terms).
- `video/choreography/anime_feed.py` (and lookbook niches): examples of old-schema niche config.

### 2.3 New web onboarding (target reference, in bingewise-web)
Source of truth: `bingewise-web/src/lib/onboarding-progress.ts`
- V2 step order: `welcome (mood tiles) -> region-language -> content-rating (ratings) -> streaming -> vibe-check -> taste-calibration -> recommended-for-you -> stay-connected` (web; the mobile wizard currently runs Stay Connected before Vibe Check).
- Welcome mood tiles: `laugh`, `thrill`, `cozy`, `mind`, `family`, `asia` (up to 3); picks write genre ids into `preferredGenres` only, never `vibe*` fields (see `bingewise-web/docs/onboarding-v2-mood-picker-plan.md`).
- Legacy routes exist for fallback only (`/onboarding/basics|genres|notifications|privacy|review`), not the primary v2 path.
- Key web pages/components:
  - `/onboarding` welcome: mood picker tiles ("What sounds good tonight?", up to 3) + Continue / Resume Setup (`src/app/onboarding/page.tsx`, `src/components/onboarding/MoodTiles.tsx`)
  - `/onboarding/region-language` language/region + content-language preference
  - `/onboarding/ratings` content rating
  - `/onboarding/streaming` provider selection/reorder
  - `/onboarding/stay-connected` browser-alert opt-in
  - `/onboarding/vibe-check` swipe/like/avoid title deck (poster cards)
  - `/onboarding/taste-calibration` short calibration animation
  - `/onboarding/recommended-for-you` personalized reveal + finalize/save
  - Auth: `/auth/register`, `/auth/login`; account deletion: `/ (main)/settings/account`
  - Main surfaces: `/(main)/feed`, `/(main)/explore`, `/(main)/search`

---

## 3. Target Architecture

### 3.1 Design principle
Keep the **"produce one raw mp4 (+ markers) into incoming_videos/"** contract. Replace only the **capture source** (ADB device -> browser mobile-emulated session). Leave `process/` and `publish/` untouched.

### 3.2 New/changed components
- `video/capture/web/web_controller.py` (NEW): Playwright-based controller.
- `video/choreography/web_base.py` (NEW): web + new-onboarding choreography.
- `video/choreography/web_lookbook_loader.py` (NEW) or extend loader with a web schema mode.
- `video/capture/web/web_auto_capture.py` (NEW) or refactor `auto_capture.py` to support `--backend web|android`.
- `config_web.py` / web section in `config.py` (NEW): base URL, viewport/device profile, concurrency, creds, timeouts, recording settings, selectors/timeouts.
- `lookbook.web.yaml` (NEW, recommended) or add `web:` blocks to existing `lookbook.yaml` (see §6).

### 3.3 Keep (unchanged)
- `video/edit/watcher.py`, `video/edit/ffmpeg_processor.py`, `video/edit/video_analyzer.py`, `video/edit/niche_styler.py`, `video/edit/edit_spec.py`
- `publish/*` (R2 upload, caption/TTS, IG/TikTok)
- Hook-clip concat + `.markers.json` sidecar contract consumed by the stylers
- `incoming_videos/` -> `processed_videos/` handoff

### 3.4 Keep for backward compatibility (optional but low-cost)
- Existing ADB path (`video/capture/mobile/adb_controller.py`, `video/choreography/base.py`, `video/capture/mobile/auto_capture.py`) behind `--backend android` so real-device capture remains possible.

---

## 4. Web Capture Backend (Playwright)

### 4.1 Why Playwright
- `bingewise-web` already uses Playwright.
- Supports isolated browser contexts (parallel sessions), mobile emulation, deterministic selectors, and built-in video recording.
- Runs headless in CI/servers; easy horizontal scaling.

### 4.2 `video/capture/web/web_controller.py` responsibilities
Provide an ADB-controller-like interface adapted to web:
- `start_session()` / `close_session()`: create a Chromium browser context with mobile emulation (e.g. iPhone/Pixel profile or explicit viewport like 390x844, deviceScaleFactor, isMobile, hasTouch, userAgent). Fresh context = clean session (no cookies/localStorage).
- `recording` lifecycle: configure context `record_video_dir/size` (fixed size matching pipeline, e.g. 1080x1920 equivalent or consistent aspect; confirm ffmpeg/styler expectations). Finalize/save video on close to a staging path.
- Navigation/helpers: `goto(path)`, `click_text`, `click_role`, `fill`, `press`, `scroll`, `wait_for_text`, `wait_for_route`, `screenshot` (debug), robust locator helpers with timeouts.
- Session isolation: each run gets its own context (and optionally its own browser process for hard isolation).
- Optional: basic tracing/screenshots-on-failure to `logs/web_capture/`.

### 4.3 Auth/account strategy (important for parallelism)
Current mobile flow creates a throwaway account per run (`bw{ts}@mailinator`), completes onboarding, then deletes the account. Mirror this on web:
- Register at `/auth/register` with unique throwaway creds (or use a deterministic test-email domain you control). 
- Complete onboarding; record; then delete via `/(main)/settings/account` (confirm web delete flow matches: password confirm + delete). 
- Guardrails:
  - Rate-limit/backoff + jittered run starts to avoid anti-abuse triggers.
  - Configurable `MAX_CONCURRENCY` (start 2-3, tune).
  - If email verification is ever enforced on web register, switch to a controllable inbox domain/API (Mailinator/plus-addressing/test-mailbox) or pre-provisioned test accounts; keep this behind a config seam.
  - Ensure cleanup runs on failure (finally block) to avoid orphan accounts.

### 4.4 Recording details
- Playwright records per context; final video becomes available after context close. Plan the flow so "recording window" == the context/window segment you keep.
- Because web recording is context-scoped (not start/stop like `screenrecord`), structure capture as:
  - **Option A (simplest, recommended):** run the full session in one context, record everything, then trim/compose with ffmpeg to the desired captured segments (or keep feed segment only) using the same marker approach. Easiest to parallelize.
  - **Option B:** use separate contexts/pages per segment and concat (more complex, but clean boundaries).
- Normalize output to the pipeline's expected encoding/size/fps (re-encode once during concat if needed). Current pipeline already ffmpeg-concats; keep that step.
- Capture a stable mobile viewport (portrait). Prefer a consistent device profile so downstream styling/crops behave predictably.

---

## 5. New Onboarding Choreography (web)

### 5.1 File
`video/choreography/web_base.py` (new), parallel to `base.py` but web-native. Niche classes (or lookbook-built classes) supply niche config.

### 5.2 Execution flow (proposed)
1. **Launch / clean session**: new browser context (mobile emulated), go to site.
2. **Create account**: `/auth/register` (name/username/email/password) -> logged in. Handle "guest/onboarding gate" redirects as `register/page.tsx` does.
3. **Onboarding (new v2)** — drive the actual product value path:
   - `/onboarding` (welcome) -> pick configured mood tiles (up to 3) -> Continue.
   - `/onboarding/region-language`: set language, region, content-language preference.
   - `/onboarding/ratings`: set content rating.
   - `/onboarding/streaming`: select niche-relevant providers (and reorder where the UI supports it) -> Next.
   - `/onboarding/vibe-check`: perform deterministic niche picks (see §7) -> complete deck.
   - `/onboarding/taste-calibration`: let animation play (short beat) -> auto-advances.
   - `/onboarding/recommended-for-you`: wait for preview/load; (for authenticated user) finalize/save; **this is a key on-camera payoff** (see §7).
   - `/onboarding/stay-connected`: browser-alert opt-in (default OFF for capture reliability) -> Next -> feed.
4. **Niche search/seed actions (on web)**: use web search/detail flows to like/save a known on-niche title (replacement for old `_search_and_like`). This reinforces taste and gives recognizable footage.
5. **Training pass (off-camera or minimal)**: interact with feed/explore to reinforce niche (likes/saves on on-niche items; skip/not-interested on off-niche where available). Because there is no logcat, base decisions on visible card metadata/heuristics (title match list, genre labels if surfaced) or on deterministic navigation patterns; keep this best-effort and non-fatal.
6. **Recording pass (on-camera)**: record the segments selected for the ad (see §7.3) — at minimum Home feed scroll + Explore/trailers; optionally include the onboarding payoff.
7. **Cleanup**: delete account via settings/account (best-effort), close context.

### 5.3 Selector strategy
- Prefer accessible roles/names/text (`getByRole`, `getByText`, `getByLabel`, `getByPlaceholder`) over coordinates.
- Add `data-testid` attributes in `bingewise-web` only where necessary (stable anchors for: onboarding next/skip/finish, provider tiles, vibe like/skip buttons, feed card actions, nav). Keep tests/automation resilient but don't overfit.
- Centralize selectors in the web controller/choreography (not scattered).

### 5.4 Mapping old onboarding concepts -> new web flow

| Old mobile (current) | New web v2 | Migration note |
|---|---|---|
| BasicPreferences: language/region | `region-language` | Direct map. |
| BasicPreferences: min/max movie/TV duration, oldest/recent date | *(none in v2)* | Drop from v2 choreography; remove from web niche schema (or ignore). If still needed for reco quality, move to a post-onboarding settings/profile step only if product supports it (out of scope for onboarding capture). |
| GenrePreferences prefer/avoid | `vibe-check` (+ taste-calibration) | Replace explicit genre chips with taste decisions on titles. Derive niche intent via curated vibe picks / search-seed. |
| StreamingServices | `streaming` | Direct map (providers + optional reorder). |
| ContentRating | `ratings` | Direct map. |
| NotificationsSetup | `stay-connected` | Map to browser-alert toggle; default OFF during capture for stability. |
| AccountPrivacy / ReviewFinish | *(none in v2)*; finalize happens at `recommended-for-you` | Drop privacy/review steps; treat recommended-for-you as completion/finalize. |
| Search & like seed | web search/detail | Keep concept; re-implement against web UI. |
| Home/Explore training via logcat genreIds | web feed/explore interactions | No logcat; use heuristic/deterministic interactions (see §8). |

---

## 6. Lookbook / Niche Config Changes

### 6.1 Recommended approach
Create a **web-specific niche schema** (new file `lookbook.web.yaml` or `web` blocks) rather than overloading the mobile-only fields. This avoids breaking the old ADB path.

### 6.2 Proposed web niche schema (per niche)
```yaml
- id: 1
  slug: anime_feed
  genre_prompt: "Anime"
  # onboarding
  region: "US"
  language: "en"
  content_language_preference: "ANY" # ANY | PREFER_SELECTED | ONLY_SELECTED
  content_rating: "Teen"              # Kids|Family|Teen|Mature|All (matches UI)
  streaming_services: ["Netflix", "Hulu"]
  additional_subscriptions: ["Crunchyroll"]  # via search/add flow if needed
  stay_connected: false
  # taste seeding (replaces GENRES_TO_ENABLE/DISABLE)
  vibe_profile:
    like_title_keywords: ["Demon Slayer", "Jujutsu Kaisen", "Attack on Titan"]
    avoid_title_keywords: ["Barney", "Peppa"]   # optional soft-avoid guidance
    preferred_genre_ids: [16, 28, 12]            # for feed-heuristic training only
  search_terms:
    - { query: "Demon Slayer", action: "like" } # web action: like/save/open
  # capture
  capture:
    include_onboarding_payoff: true   # record vibe/recommended-for-you beat
    feed_scrolls: 10
    explore_scrolls: 10
```

Notes:
- `preferred_genre_ids` can be retained for heuristic on-niche detection/training and for caption context, but it is no longer driven by a genre-picker UI.
- Duration/date prefs are intentionally omitted (not in v2 onboarding). If later needed, add as optional post-onboarding settings.
- Keep `slug` stable so hook-clip naming (`assets/hooks/<slug>_hook.mp4`) and watcher slug inference still work.

### 6.3 Loader
- `get_web_choreography(slug_or_id)` builds a `WebChoreography` subclass/instance from the web schema.
- Validate enum values against the web UI's accepted labels/options.

---

## 7. Leveraging the New Onboarding for Better Download-Converting Content

This is the main creative upside of the migration.

### 7.1 What the new onboarding gives you (that old did not)
- **Vibe Check** (`vibe-check`): poster-card, Tinder-like like/skip decisions — highly visual, human, relatable.
- **Taste Calibration** (`taste-calibration`): quick "it's personalizing" beat (anticipation).
- **Recommended For You** (`recommended-for-you`): concrete personalized poster reveal — the payoff/proof.
- Region/streaming/rating: still useful as quick "it fits me" context, but lower visual energy than vibe+reveal.

The old onboarding (dropdowns/duration matrices/genre chips/privacy/review) was mostly form-filling; less thumb-stopping and not a strong download argument.

### 7.2 Content strategy (recommended)
Use a **3-beat capture structure** per niche:

1. **Hook (existing prebuilt hook clip)** — pain point/problem. (unchanged; `assets/hooks/<slug>_hook.mp4` still prepended.)
2. **Personalization payoff (NEW, from onboarding)** — 4-8s total, fast cuts:
   - 1-2 Vibe Check decisions (like a clearly on-niche poster) — shows "it gets my taste".
   - (optional) 0.5-1s calibration beat — "tuning your feed".
   - Recommended-for-you reveal showing on-niche titles — shows the outcome.
   This is the **download driver**: proof of value, not setup.
3. **Proof-in-product (existing feed/explore capture)** — home feed + explore trailers showing the niche result in action.

Recommended default for performance ads: `hook -> vibe/reveal payoff -> feed/explore`, with onboarding form screens (region/rating/streaming/stay-connected) either skipped on-camera or shown as a 0.5s sped glimpse only if needed.

### 7.3 What to record vs not record
- **Record (high value):** Vibe Check interactions, Recommended-For-You reveal, Home feed scroll, Explore trailers.
- **Do NOT linger on (low value / friction):** Stay Connected/notification permission, long streaming lists, region/language form typing, account register form. Perform these off-camera or speed through.
- **Never show:** passwords, raw throwaway emails/credentials, delete-account confirmation (unless intentionally framed; default off-camera).

### 7.4 How to implement capture composition
- Keep `auto_capture.py`'s "concat clips + write markers sidecar" model.
- Record into named segments (e.g. `onboarding_payoff`, `feed`, `explore`) as separate short recordings or as one recording with timestamp markers.
- Emit markers (source-time seconds) for: `hook_end`, `onboarding_start` (if used), `payoff_reveal`, `feed_start`, `explore_start`. Extend `_write_markers_sidecar` to include these optional keys.
- Update `video/edit/niche_styler.py` / edit spec to support an optional "onboarding payoff" segment (trim/speed-ramp/crop) when markers are present; fall back to current hook+feed+explore behavior when absent. This keeps backward compatibility.

### 7.5 Creative guardrails (to actually convert)
- **On-niche reveal is mandatory.** Ensure the account is seeded (vibe picks + search-like) so Recommended-For-You shows recognizable titles for the niche; verify before recording the payoff.
- **Determinism over randomness.** For each niche, define a preferred "hero" title to like in Vibe Check and a target reveal set; retry/reseed if the reveal is off-niche.
- **Short & legible.** Mobile viewport, large text/posters, no dead waits. Speed-ramp form-y moments; hold the reveal long enough to read (1-2s).
- **End card/CTA** remains in post-processing (`niche_styler`/overlay) — "Download BingeWise / get your picks" — aligned with the reveal payoff.
- **A/B friendly.** Because sessions are parallel and cheap, produce variants: (a) feed-only (current style), (b) vibe+reveal+feed, (c) reveal+feed. Measure CTR/install lift.

---

## 8. Training / Personalization Without Logcat

Current mobile training uses logcat (`get_feed_posts()`, `TARGET_GENRE_IDS`) to decide like vs not-interested. Web has no logcat.

### 8.1 Replacement strategies (combine)
1. **Deterministic onboarding seeding (primary):** Vibe Check likes on known on-niche titles + search-and-like known titles. This is controllable and requires no feed introspection.
2. **Heuristic feed interaction (secondary):** on feed/explore cards, read visible text (title/labels) via DOM and like when it matches `vibe_profile.like_title_keywords` / known titles; otherwise skip/scroll. Best-effort.
3. **Backend-assisted (optional, most robust):** if an internal/test endpoint can return feed items with genre IDs for the session/user, use it to decide actions (server-side truth, no logcat). Only if available and safe for test accounts.
4. **Accept mild nondeterminism:** record a few extra scrolls and rely on the fact onboarding seeding + niche search already bias the feed; post-processing already selects good segments.

Recommended: implement (1) + (2) first; add (3) only if feed quality is inconsistent.

---

## 9. Concurrency / Orchestration

### 9.1 Runner
- `video/capture/web/web_auto_capture.py` (or `auto_capture.py --backend web --concurrency N`).
- Use a worker pool (`asyncio` with Playwright async API, or multiprocessing/process pool). **Start with process-level isolation** (one browser per worker) to avoid shared-state/video-file collisions.
- Bounded concurrency (`MAX_CONCURRENCY`, default 2-3), jittered start, per-run timeout.

### 9.2 Isolation requirements
- Unique throwaway account per run.
- Unique temp dirs / output filenames per run (already timestamped; add worker/run id).
- Separate browser context (and preferably browser) per run.
- No shared mutable `config` state; pass run config explicitly.

### 9.3 Output contract (unchanged)
- Final artifact: one raw mp4 in `incoming_videos/` named `<slug>_<timestamp>.mp4` (+ optional `<slug>_<timestamp>.markers.json`).
- `watcher.py` continues to consume it unchanged.

### 9.4 Operational modes
- `--niche <slug> --count 1` (single run, debug).
- `--niche <slug> --count N --concurrency K` (batch).
- `--all --concurrency K` (all niches, scheduled/campaign).

---

## 10. Config / Env Changes

Add (env or config file), keeping existing Android vars for backward compat:
- `WEB_BASE_URL` (e.g. https://bingewise-web... or localhost for dev)
- `WEB_HEADLESS=true|false`
- `WEB_VIEWPORT_WIDTH=390` / `WEB_VIEWPORT_HEIGHT=844` (or device preset)
- `WEB_DEVICE_PROFILE` (e.g. "Pixel 7", "iPhone 14")
- `WEB_RECORD_VIDEO=true`
- `WEB_MAX_CONCURRENCY=2`
- `WEB_ACTION_TIMEOUT_MS=10000`
- `WEB_NAV_TIMEOUT_MS=30000`
- `ACCOUNT_EMAIL_DOMAIN`, `ACCOUNT_PASSWORD` (reuse)
- `WEB_TEST_EMAIL_INBOX_PROVIDER` / creds (only if verification needed)

Remove/stop relying on for web path: `APP_PACKAGE`, `ADB_DEVICE_SERIAL`, `SHARED_COORDS`, `REMOTE_RECORDING_PATH`.

---

## 11. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Web register/login flow differs (verification, captcha, rate limit) | blocks parallel runs | control test domain/inbox; throttle+jitter; pre-provision accounts fallback; monitor failures |
| Vibe Check deck is dynamic -> off-niche reveal | weak/false ad | deterministic keyword-based picks; verify reveal titles; retry once before recording |
| Playwright video format/size differs from pipeline expectations | ffmpeg/styler issues | normalize via ffmpeg concat/re-encode to standard size/fps/codec; keep contract tests |
| No logcat -> weaker feed-training signal | feed less on-niche | strong onboarding+search seeding; DOM heuristics; optional backend feed endpoint |
| Browser notification prompt / popups interrupt flow | flaky capture | default stay-connected OFF; auto-dismiss dialogs; deterministic permission settings in context |
| UI selector drift in bingewise-web | flaky automation | role/text selectors + a few `data-testid`s; smoke test against staging |
| Parallel runs trigger anti-abuse | account creation blocked | cap concurrency, random delays, IP/session hygiene, cleanup, alerting |
| Account deletion fails | orphan accounts/data | best-effort cleanup in `finally`; periodic janitor script; use disposable domain |
| Onboarding recorded segments bloat runtime | worse pacing | capture only payoff moments; trim/speed-ramp in edit spec; cap segment duration |

---

## 12. Phased Rollout

### Phase 0 — Discovery/validation (no pipeline change)
- Confirm web register -> v2 onboarding -> feed/explore -> delete works end-to-end manually on mobile viewport.
- Confirm `Recommended For You` yields on-niche results when seeded via vibe-check + search-like for 2-3 representative niches.
- Confirm Playwright mobile video output can be concatenated/processed by existing `ffmpeg_processor`/`niche_styler`.

### Phase 1 — Web controller + single-run happy path
- Implement `video/capture/web/web_controller.py` (mobile emulation, recording, basic actions).
- Implement `video/choreography/web_base.py` for one niche (e.g. `anime_feed`) hardcoded.
- Produce one mp4 into `incoming_videos/`; verify `watcher.py` processes it unchanged.

### Phase 2 — New onboarding mapping + payoff capture
- Implement full v2 onboarding steps (region/language, rating, streaming, stay-connected, vibe-check, calibration, recommended-for-you).
- Add deterministic vibe selection + reveal verification.
- Add onboarding-payoff markers/segment and (minimal) styler support. Compare content quality vs current feed-only output.

### Phase 3 — Lookbook-driven web niches + parity
- Add web niche schema/loader; port priority niches from `lookbook.yaml`.
- Implement web search/like seed + feed/explore training heuristics.
- Add account cleanup hardening.

### Phase 4 — Parallelization & ops
- Add concurrency pool, run IDs, jitter, timeouts, retries, structured logs/artifacts.
- Add batch commands (`--count`, `--all-niches`).
- Add monitoring (success rate, avg runtime, failure reasons).

### Phase 5 — Cutover / optimization
- Make web backend the default for content runs; keep Android backend as fallback.
- A/B test creative variants (feed-only vs payoff+feed) and tune markers/styler.
- (Optional) add small `data-testid`s in `bingewise-web` for the few flaky selectors.

---

## 13. Acceptance Criteria

- A single command runs a web mobile-UI session end-to-end (register -> new onboarding -> seed -> record -> cleanup) and drops a valid raw mp4 (+ markers) into `incoming_videos/`.
- `video/edit/watcher.py` processes the output with no code changes.
- New onboarding v2 steps are driven (not the old basics/genres/privacy/review flow).
- At least 2 runs can execute in parallel without session/file collisions.
- Captured video clearly shows the mobile UI and (when enabled) the Vibe Check / Recommended-For-You payoff with on-niche titles.
- No credentials/PII leaked in artifacts; failed runs still attempt account/context cleanup.

---

## 14. Concrete Next Implementation Tasks (first PR-sized slice)

1. Add `video/capture/web/web_controller.py` with Playwright context (mobile emulation) + video recording + goto/click/fill/wait helpers.
2. Add `video/choreography/web_base.py` with: register -> onboarding v2 happy path -> open feed -> scroll record -> (skip delete initially behind flag).
3. Add `video/capture/web/web_auto_capture.py` that outputs the existing filename/marker contract into `incoming_videos/`.
4. Port `anime_feed` as the first web niche config and validate end-to-end through `watcher.py`.
5. Then iterate: payoff markers, parallel runner, lookbook web schema, cleanup/delete, heuristics.

---

## 15. Open Decisions (confirm before/during implementation)

- **Which environment to capture?** staging vs prod (`WEB_BASE_URL`) and which test email domain is acceptable.
- **Account lifecycle:** always delete after run vs reuse a pool (delete is safer/cleaner; pool is faster but riskier).
- **On-camera scope:** feed-only (current) vs include onboarding payoff (recommended for download ads) vs mixed variants.
- **Recording method:** single context + ffmpeg trim (simpler) vs segmented contexts (crisper boundaries).
- **Where to host parallel runs:** local machine vs CI/worker VM; determines concurrency and browser deps packaging.
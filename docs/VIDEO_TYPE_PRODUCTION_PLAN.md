# Video Type Production Plan (BingeWise)

This document defines the **repeatable process to produce each viral video type** using the BingeWise app surfaces (web mobile UI + mobile app) and this repo’s video generation + shared publish pipeline.

It is grounded in:
- **This repo (autopublish):** `video/capture/web/web_auto_capture.py` (web/Playwright, new onboarding), `video/capture/mobile/auto_capture.py` (Android/ADB), `video/edit/watcher.py` -> `ffmpeg_processor`/`niche_styler` -> `shared/publish/` (+ engine queue).
- **Web app:** `/Users/ayoon/Documents/bingewise-web` (new onboarding v2 + feed/explore/search/watchlists). Mobile-UI replica.
- **Mobile app:** `/Users/ayoon/Documents/AdvancedRecommedationApp` (KMP; has watchlist **Story Card** share UI / Instagram-story export).

---

> **Mapping to content formats:** `docs/bingewise-video-content-plan.md` Formats A/B/C are the hook strategies built on these types — A ≈ Type 1 (+ Type 3 silent elements), B ≈ Type 4, C ≈ Type 2. Types 3/5 are cross-cutting variants (pacing/audio, opener) usable inside any format. Variant axes + the 15-hook matrix live in the content plan (Step 3).

---

## 0. Global production rules (apply to every type)

> **Capture-type names:** canonical names are `reaction_reveal` (old type1),
> `story_card` (old type2), `silent_reveal` (old type3), `shared_watchlist`
> (old type4), `search_save` (old type5). Legacy `type1`–`type5` values are
> still accepted everywhere and normalized automatically. See
> `docs/CAPTURE_TYPES.md`.

- **One use case per clip.** Never combine onboarding + search + watchlist + story card in the same video. Make separate 12–30s clips.
- **One niche per ad (for conversion).** Show “variety” across many videos, not as a montage inside one ad. Each clip should make a specific viewer feel “this is for me”.
- **Hook fast (0–2s).** Real-world/problem moment or output-first visual. No logo-first cold open.
- **Sound-off readable.** Large centered captions, high contrast, safe of bottom/right platform UI. Assume muted autoplay.
- **Length/shape.** 9:16 portrait, 1080x1920 target. Keep most clips 7–20s (max ~30s).
- **Personalization angle (core message):** “your vibe -> your picks” (new onboarding payoff) > “here are filters/features”.
- **Volume > one-off polish.** Produce 5–7 variations/week per winning format; iterate hooks/captions.
- **Do not show secrets/PII.** No real passwords, no real personal emails, no delete-account screens. Use throwaway accounts (`bw<ts>@...`).
- **Claim safety.** Only demo claims the UI actually supports. Web search currently shows query + trending results (no visible runtime/release-year/content-rating/streaming-service filter controls). Safe to claim: reaction-based taste matching, personalized feed, see where to watch across subscriptions (when the detail screen shows providers). Avoid claiming filter controls unless that screen is captured.

### Pipeline contract (all types)
1. Capture produces **one raw mp4** in `incoming_videos/` named `<slug>_<timestamp>.mp4` (+ optional `<slug>_<timestamp>.markers.json`).
2. `video/edit/watcher.py` detects it -> analyzes -> builds edit spec (`video/edit/niche_styler.py`) -> renders (`video/edit/ffmpeg_processor.py`) -> TTS/caption -> uploads/publishes.
3. Optional hook: `assets/hooks/<slug>_hook.mp4` is auto-prepended by the capture runners when present.

### Capture backends (choose per type)
- **Web (recommended for scale/new onboarding):** `video/capture/web/web_auto_capture.py` (Playwright, mobile-emulated, parallel). Drives `bingewise-web` new onboarding v2 (`/onboarding` mood tiles -> region/language -> ratings -> streaming -> vibe-check -> taste-calibration -> recommended-for-you -> stay-connected) then feed/explore.
- **Android (for mobile-only features):** `video/capture/mobile/auto_capture.py` + `video/choreography/*` (ADB). Use for the **mobile share-card/story** UI (exists in AdvancedRecommedationApp) until web has a card generator.

### Manual recording — where it's needed and why

Not everything is capturable in-app. Per type:

| Type | Automated today | Manual recording needed | Why |
|---|---|---|---|
| 1 — Problem → Instant Output | Web onboarding/feed capture incl. payoff | Hook clip only (optional, 2s per niche; or mockup-generated via `video/mockup/capture_hooks.py`) | The couch-scrolling/frustration moment happens outside the app; capture runners prepend the hook asset |
| 2 — Output-First Artifact | Slideshow-video assembly from PNGs (ffmpeg/engine) | Card export: tap Story -> Save in mobile app (today), or screen-record the Story flow once the mobile choreography is built | Card generation UI is mobile-only; the ADB choreography for the Story sheet isn't built yet |
| 3 — Silent Visual Reveal | Full web capture | None | Everything on screen is app UI; the remaining gap is edit-side (silent/no-TTS toggle), not recording |
| 4 — Word-of-Mouth Friend | Web watchlist *screens* exist | Live-action framing (you film) **and** the screen segment (manual recording today) | Casual over-shoulder/two-phone framing is live-action by definition; the `web_watchlist_flow` choreography (open list -> scroll/add/share) isn't built yet, and manual recording fits the UGC feel |
| 5 — Live-Action Context | Single-action UI capture (search -> detail/save) | 1–2s live-action opener (you film) | Real-world context (TV/trailer moment, phone in hand) cannot be captured inside the app by definition |

### Key web capture settings
- Env: `WEB_BASE_URL`, `WEB_HEADLESS=0|1`, `WEB_MAX_CONCURRENCY`, `WEB_VIEWPORT_*`, `ACCOUNT_EMAIL_DOMAIN`, `ACCOUNT_PASSWORD`, `TYPE1_EDIT_VARIANT` (`react_to_reveal` default / `full` control).
- Niche config: `lookbook.web.yaml` (or `video/choreography/web_*.py`). Fields: `language, region, content_language_preference, content_rating, moods, streaming_services, additional_subscriptions, stay_connected, vibe_like_keywords, vibe_avoid_keywords, preferred_genre_ids, avoid_genre_ids, search_terms, include_onboarding_payoff, feed_scrolls, explore_scrolls`.
- Hook assets: `assets/hooks/<slug>_hook.mp4` exist for all five web niches, so `hook_end > 0` and the first-frame pain-point caption renders over the hook.
- Welcome moods: `moods` lists up to 3 welcome tile ids (`laugh | thrill | cozy | mind | family | asia`). Capture taps them on `/onboarding` and records `welcome_moods` / `welcome_mood_genres` in the markers sidecar; downstream `verify_feed.py` and the engine queue echo them, and the vibe policy treats mood genre ids as preferred genres (the same merge the app does). Mobile capture uses the same field in `lookbook.yaml` / `Choreography.MOODS` and the same welcome picker on the new mobile wizard.
- Onboarding payoff: when `include_onboarding_payoff: true`, markers remap `feed_start` to the **Recommended-For-You reveal** (the stylers use this as the reveal/transition beat) and keep `actual_feed_start`/`explore_start`.

---

## 1. Type 1 — “Problem Moment → Instant Output” Hook
*Examples: Knowunity, Retro, Cluely. 10–15s.*

### Goal
Show a relatable frustration, then the BingeWise payoff: react to a few titles -> instant personalized picks/feed.

### Feasibility
- **Instant-output/payoff:** FEASIBLE NOW (web capture).
- **Real-world problem moment (couch/Netflix scrolling):** NOT automatable in-app; use a hook asset (you handle hooks). A screen/mockup hook is fully supported.

### Assets needed
- Hook clip (2s) per niche: `assets/hooks/<slug>_hook.mp4` (portrait 1080x1920, same fps/codec family preferred). Example pain-point: “POV: 40 minutes scrolling and still watching The Office.”
- Niche configured in `lookbook.web.yaml` with on-niche `vibe_like_keywords` and `search_terms`.

### Capture path
**Web backend** (`video/capture/web/web_auto_capture.py`), `include_onboarding_payoff: true`.

### Step-by-step process
1. **Define the niche & hook** (one problem, one audience). Write the 1-line pain-point overlay (niche_styler can overlay pain-point text; hook clip is prepended).
2. **Prepare hook asset.** Export 1080x1920 mp4 (2–3s) to `assets/hooks/<slug>_hook.mp4`. (If no hook, pipeline still works but loses the problem-moment beat.)
3. **Configure niche** in `lookbook.web.yaml`:
   - set `content_rating/streaming_services/region/language` for the persona.
   - set `moods` to up to 3 welcome tiles matching the niche (e.g. `["asia"]` for anime, `["thrill"]` for horror, `["cozy", "laugh"]` for rom-com).
   - set `vibe_like_keywords` to recognizable on-niche titles (drives deterministic Vibe Check likes).
   - set `search_terms` to 1–2 on-niche titles to like/save.
   - `include_onboarding_payoff: true`, `feed_scrolls` 6–10, `explore_scrolls` 6–10.
4. **Run capture (headful first for QA):**
   ```bash
   WEB_BASE_URL=https://<env> WEB_HEADLESS=0 \
   python3 video/capture/web/web_auto_capture.py --choreography <slug>
   ```
   For volume (parallel, isolated contexts):
   ```bash
   WEB_BASE_URL=https://<env> WEB_HEADLESS=1 \
   python3 video/capture/web/web_auto_capture.py --choreography <slug> --count 5 --concurrency 2
   ```
5. **What the choreography records:** register -> onboarding welcome (mood tiles selected) -> region/language -> ratings -> streaming -> Vibe Check (likes on-niche by keyword) -> Taste Calibration -> Recommended-For-You reveal (payoff) -> Stay Connected -> search/seed like (opt-in) -> Feed scroll -> Explore scroll -> (best-effort delete). Markers written (including chosen moods); reveal mapped as transition beat.
6. **Process/publish:** run `video/edit/watcher.py` (or let it watch). It trims/grades/overlays, mixes assets/music/SFX, generates caption/TTS, uploads/publishes.
7. **QA gate:** confirm the reveal shows on-niche titles; hook reads in <2s; total <20s; captions safe area; no PII. If reveal is off-niche, tighten `vibe_like_keywords`/`search_terms` and rerun.

### Variations to batch
- Same niche, different hook line / opening frame.
- Same format, different niche (anime, horror, romcom, etc.).
- 7s cut (hook + reveal only) vs 15s (hook + reveal + feed).

---

## 2. Type 2 — “Output-First” Shareable Artifact
*Examples: Spotify Wrapped, Airbuds, Locket. 7–15s / photo slideshow.*

### Goal
Lead with the artifact users would share (aesthetic watchlist/story card) so viewers ask “what app is this?”.

### Feasibility
- **Mobile app artifact:** FEASIBLE (exists now). `WatchlistStoryCard.kt` (1080x1920, multiple variants) + `WatchlistDetailScreen.kt` Story/Share flow + IG story save/share (`Ios/AndroidWatchlistShareLauncher`).
- **Web artifact:** Marketing Studio (`web/` in this repo) renders/exports story cards for the slideshow pipeline; the `bingewise-web` product app still has no card generator. Don't claim product-web parity on camera.
- **Pipeline form:** video output; a photo slideshow is doable as a rendered video.

### Assets needed
- A populated watchlist with strong posters (on-niche, 4–12 items) in the **mobile app or Marketing Studio**.
- Either: screen recording of the card, or exported card images (PNG) per variant.
- Optional hook/caption: “my [niche] watchlist” / “which one are you watching?”

### Capture path
- **Mobile (Android), automated:** `video/choreography/watchlist_story.py` (`--choreography watchlist_story`). Seeds a populated watchlist via API, deep-links `bingewise://watchlist/<id>`, records the Story sheet while saving ONE cover design, then pulls the saved PNG from `/sdcard/Pictures/BingeWise/` into the story-card folder and carries the watchlist items in markers for the watcher's body-card render.
- **Web, automated:** `--capture-type story_card` on the web capture. Opens the seeded watchlist, taps “Share story card”, downloads ONE cover PNG (Polaroid by default), then fetches the seeded watchlist items into markers. The watcher renders a Marketing Studio-style Reels slideshow: cover → one body card per watchlist item (rank, backdrop, title, hook, year/type) → CTA card. If the watchlist payload can't be fetched, it falls back to downloading all five cover variants.
- **Manual/asset export:** export/save story card images from either app, then assemble.

### Step-by-step process
#### Option A — Manual export -> slideshow video (fastest, no new code)
1. In the mobile app, open a curated watchlist (niche-specific). Tap **Story** (WatchlistDetailScreen).
2. Regenerate to cycle variants (Collage/Hero/Marquee/Polaroid/etc.) and **Save image** for 3–5 variants (1080x1920 PNGs).
3. Build a 7–12s slideshow video (9:16, 0.8–1.5s per card) with ffmpeg, add trending assets/music/caption:
   ```bash
   # example: 1.2s per image, crossfade-style hard cuts, 1080x1920
   ffmpeg -y -framerate 1/1.2 -i card_%02d.png \
     -i music.mp3 -vf "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p" \
     -t 10 -c:v libx264 -crf 20 -preset fast -c:a aac -shortest out_reels.mp4
   ```
4. Drop into `incoming_videos/` (watcher → `shared/publish/`) or enqueue via the engine queue (`--mode storycards`) with a niche slug name.
5. QA: card text readable, no cluttered UI chrome, first frame is the artifact (no app logo intro).

#### Option B — Automated mobile capture (repeatable)
```bash
python3 video/capture/mobile/auto_capture.py --backend android --choreography watchlist_story
```
The choreography (`video/choreography/watchlist_story.py`) creates a fresh account, onboards, API-seeds a watchlist, opens it via deep link, records the Story sheet while saving one cover card, and exports the PNG to `marketing_out/story_cards/watchlist_story/`. The watcher renders the Marketing Studio-style slideshow (cover → one body card per item → CTA) from the watchlist payload in markers. Markers: `story_open`, `story_card_1`, `story_end`, `story_watchlist`.

#### Option C — Web sheet capture (repeatable)
```bash
WEB_BASE_URL=https://www.bingewise.net python3 video/capture/web/web_auto_capture.py \
  --choreography anime_feed_web --capture-type type2
```
Records the story-card sheet and downloads the single cover card, captures the
seeded watchlist items, and (in the watcher) renders one body card per item +
a CTA into `marketing_out/story_cards/<slug>/`. The recorded segment is clipped by the
`story_start`/`story_end` markers.

#### Processing
- The watcher reads the exported cards and renders the artifact-first slideshow
  (2s per card + niche music) as the Type 2 output; the recorded sheet clip is
  the fallback when no cards were exported.
- The same card folder also works with the engine queue:
  `python3 -m engine --mode storycards --story-cards-dir ./marketing_out/story_cards/<slug>`.

### Variations
- “My Top 5 [genre]” card, “what we’re watching” shared list card, seasonal/holiday list.
- Slideshow of 4 cards vs single-card 7s reveal.

---

## 3. Type 3 — Silent, Visual-Only UI Reveal
*Examples: Duolingo silent promo, Microsoft Copilot. <30s, no voiceover.*

### Goal
Sound-off, rhythmic UI motion showing reaction -> personalized feed locking in. Zero talking head.

### Feasibility
**FEASIBLE NOW** with a small “silent/no-TTS” rendering option (or by disabling voiceover generation for the run).

### Assets needed
- On-niche config in `lookbook.web.yaml` (good `vibe_like_keywords` so taps look intentional).
- Music track (existing niche music) + bold caption copy (short).
- No hook clip required (can start on UI), but a 1s text hook is optional.

### Capture path
**Web backend** (best for the new onboarding reaction flow).

### Step-by-step process
1. **Pick one use case** (e.g., “anime fan gets a perfect feed”). Configure niche keywords to guarantee on-niche likes/reveal.
2. **Capture** (mobile-viewport web):
   ```bash
   WEB_BASE_URL=https://<env> WEB_HEADLESS=1 \
   python3 video/capture/web/web_auto_capture.py --choreography <slug> --count 3 --concurrency 2
   ```
   Keep `include_onboarding_payoff: true`. Limit scrolls for pace (`feed_scrolls` 4–6).
3. **Render silent:** generate edit spec without TTS voiceover cues (skip `_synthesize_voiceover` / pass no voiceovers) and keep music. (Implementation toggle: add a `VOICEOVER_ENABLED`/`silent` flag in `video/edit/watcher.py` + `niche_styler.build_edit_spec` call, or a per-niche style flag.) Ensure captions are centered, large, and not blocked by bottom/right platform controls.
4. **Edit for rhythm:** speed-ramp slow moments, hard cuts on taps/reveal (ffmpeg_processor/niche_styler already support speed ramps/overlays/transition at reveal marker).
5. **QA:** understandable on mute; first 1–2s show the action; reveal is clearly on-niche; <20s.

### Variations
- “3 taps -> your feed” (onboarding only, shortest).
- “reaction -> reveal -> 3 feed swipes”.
- Different trending instrumental per niche.

---

## 4. Type 4 — “Word-of-Mouth Friend” Framing
*Examples: Slack “Brianna”, BeReal, Lapse. Casual, non-ad feel.*

### Goal
One friend “puts another on” to BingeWise (e.g., shared watchlist stops the “what do we watch” argument).

### Feasibility
- **In-app screen (watchlist/share/add):** FEASIBLE. Web has watchlists (`/watchlists`, `/watchlist/[id]`) with share/send/clone/collaborators; mobile has story/share.
- **Casual over-the-shoulder framing:** NOT automatable (live-action UGC). You/creator films the framing; pipeline supplies the clean screen segment if needed.

### Assets needed
- A curated shared watchlist (niche) with 6+ recognizable titles.
- Live-action hook/overlay context (you handle): phone-in-hand / couch / “my roommate and I…” 
- Optional second test account for a real “shared/collab” moment.

### Capture path
- **Web backend** for the screen segment (watchlist detail + browse/add). May require a small choreography extension for “open watchlist -> scroll items -> add to list / share” flow (current web choreography covers onboarding/feed/explore/search-seed).
- **Manual screen recording** on a real device is also acceptable (and fits the UGC feel).
- **Simultaneous dual-context capture (implemented):** `web_auto_capture.py --capture-type type4` records two accounts at once — updater seeds a public list *without* the hero title, recipient views it, updater adds the hero title on camera (search -> Track title, synced into the list via `POST /api/watchlists/{id}/items` at position 1), recipient reloads and the hero is revealed first, then taps into detail. Outputs: recipient recording as the primary incoming mp4 + updater recording as `<stem>.updater.mp4` — feed both into `video/edit/format_b.py` as the `--screen-b` (updater/add) and `--screen-a` (recipient/list+payoff) slots, with the live-action hook as `--hook`.

### Step-by-step process
1. **Prep the list (off-camera):** create a niche watchlist on a real/seed account, add 8–12 on-niche titles, make it public/shared as needed.
2. **Script one action:** e.g., “add this to our Friday list” or “clone this list”. One action, one payoff.
3. **Capture the screen segment:**
   - Manual: record the web mobile UI on a phone (or screen-record) performing the single action.
   - Automated (extension): add a `web_watchlist_share` choreography that logs in -> opens `/watchlist/<id>` -> scrolls -> taps add/share -> records. Run via `web_auto_capture.py`.
4. **Capture/assemble the hook:** film the real-world friend moment (your asset). Keep it 1–2s, native/vertical.
5. **Composite:** prepend the live-action hook to the screen segment (ffmpeg concat, same as hook prep). Add casual caption (“how we stopped arguing about what to watch”).
6. **QA:** feels native (not polished-ad), one clear action, list titles readable, no PII.

### Variations
- “sent you my watchlist” (share/send).
- “we built a shared horror list” (collab).
- “cloned this list and it nailed my taste” (clone -> feed).

---

## 5. Type 5 — Live-Action Context Before Screen
*Examples: IKEA Place, Google Translate. Real world -> one digital action.*

### Goal
Ground the app in a real moment, then show one useful action/payoff in the UI.

### Feasibility
- **Live-action context:** NOT automatable (you handle).
- **Phone/UI payoff:** FEASIBLE. Capture a single action like “search a title -> see where to watch/details -> save to watchlist” on web/mobile UI.

### Assets needed
- Live-action opener (1–2s): TV/trailer moment, phone in hand (you handle).
- A specific title to search and a clear action (save/add/see where to watch).

### Capture path
**Web backend** for the UI segment (search/detail/watchlist action). Small choreography extension for “search -> open -> save” if not using the existing search-seed.

### Step-by-step process
1. **Pick the single payoff** (one only): e.g., “find where to watch” OR “add to watchlist”. Do not combine.
2. **Film the context hook** (you): 1–2s real-world shot leading to the phone.
3. **Capture the UI action:**
   - Manual phone screen recording on web mobile UI, or
   - Automated: extend web choreography to `goto /search -> type title -> open result -> tap Save/Add to watchlist` and record that segment (can reuse `WebController` actions; existing `_search_and_like_one` is close).
4. **Composite:** concat [live-action hook] + [UI action clip] -> normalize to 1080x1920. Add one-line caption.
5. **QA:** the action is completed on-screen (visible confirmation), total <12s, context matches payoff.

### Variations
- “saw a trailer -> saved to my list”.
- “which service has it?” (only if provider info is visible on the captured screen).
- “heard about a show -> added in 2 taps”.

---

## 6. Implementation status & small gaps (to make all types turnkey)

| Item | Status | Action |
|---|---|---|
| Web capture + new onboarding v2 (welcome mood picker) + payoff markers + parallel runs | **DONE** (`video/capture/web/web_*`, `video/choreography/web_*`, `lookbook.web.yaml`, `shared/moods.py`) | Use as-is; QA selectors against live env. |
| Mobile capture welcome mood picker + mobile v2 wizard | **DONE** (`video/choreography/base.py`, `video/choreography/lookbook_loader.py`, `video/lookbook.yaml`, `shared/moods.py`) | New mobile wizard driven with legacy-flow fallback; QA against a connected device. |
| Hook-clip prepend (`assets/hooks/<slug>_hook.mp4`) | **DONE** | Supply per-niche hook mp4s. |
| Silent/no-TTS render mode (Type 3) | **DONE** (automatic) | `--capture-type type3` writes `capture_type` into the markers sidecar; watcher skips TTS and `niche_styler._strip_voiceovers` drops ducked VO cues while keeping music/SFX/captions. No flag needed. |
| Watchlist/share screen choreography (Type 4/5 UI segment) | **DONE for Type 4 dual** (`execute_dual`: two accounts, seeded shared list, add -> refresh reveal); single-context `web_watchlist_flow` still gap for generic flows | Use `--capture-type type4` (dual output: recipient primary + updater side file). **Processing is automatic:** watcher detects the `.updater.mp4` sidecar and renders one Format B video via `format_b.build_format_b_spec_from_markers` (list/payoff from recipient, add slot from updater). `video/edit/format_b.py` CLI still supports manual hook/trim overrides. |
| Type 4 dual -> Format B processing | **DONE** (`video/edit/watcher.py` + `video/edit/format_b.py`, tests `test_type4_wiring.py`) | Drop both files into `incoming_videos/` (or run the capture); watcher pairs them, skips standalone updater processing, and cleans both after publish. Degraded captures without a sidecar fall back to a solo edit. |
| Story-card capture (Type 2 automated) | **DONE** — mobile `watchlist_story` choreography + web `--capture-type type2` sheet capture | Both paths export PNGs to `marketing_out/story_cards/<slug>/`; watcher renders the artifact slideshow, engine `storycards` mode queues it (see `tests/test_story_card_capture.py`). |
| Story-card burn-in into app videos | **DONE** (`niche_styler._apply_story_cards`, applied to standard reels and Type 4 Format B) | Drop cover/CTA PNGs in the slug folder; they become intro/CTA overlays. |
| Search filters (genre/runtime/year/rating/streaming) UI | **PRODUCT/CLAIM GAP** | Don’t demo as a filter UI unless built; current web search is query+trending. |
| Live-action / UGC framing (Types 1/4/5 hooks) | **EXTERNAL (you)** | Provide hook clips; pipeline concatenates. |
| Per-type video evaluation + feedback | **DONE** (`video/evaluate.py`, watcher integration, `docs/VIDEO_EVALUATION.md`) | Every processed video is scored against its type's capture/processing expectations and queued runs carry the evaluation summary; `python3 video/evaluate.py --report` aggregates failing checks into capture/processing/config actions. |

## 7. Suggested production cadence (benchmarks)
- Post 5–7 short variations/week per winning format; 1 use case per clip.
- Batch by niche: generate N web captures in parallel (`--count N --concurrency 2`), then process.
- Track winners, then boost as Spark/Partnership ads ($10–$20) only after organic signal.
- A/B within a niche: (a) hook+reveal+feed, (b) silent reveal-only, (c) feed-only baseline.

## 8. Quick commands reference
```bash
# Setup
./scripts/setup_web_capture.sh

# Type 1: web onboarding payoff + feed (new onboarding)
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web

# Type 2: story-card sheet capture (downloads variant PNGs for the slideshow)
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --capture-type type2

# Type 3: same capture, silent processing (VO stripped automatically downstream)
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --capture-type type3

# Type 4: dual two-account watchlist capture -> automatic Format B video
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --capture-type type4

# Type 5: search -> detail -> save capture (trimmed in processing)
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --capture-type type5

# Batch / parallel
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --count 5 --concurrency 2

# All web niches
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --all --concurrency 2

# Android/mobile-only (e.g. story-card capture)
python3 video/capture/mobile/auto_capture.py --backend android --choreography watchlist_story

# Mobile/web wrapper can also select a processing type (type4 is web-only: needs two contexts)
python3 video/capture/mobile/auto_capture.py --backend web --choreography anime_feed_web --capture-type type3

# Audit a capture: niche match rate of the first feed refresh + vibe/training
# markers + account-deletion state (exit 1 below --threshold; CI-friendly)
python3 video/verify_feed.py incoming_videos/<recording>.markers.json --slug anime_feed

# Process/publish
python3 video/edit/watcher.py

# Evaluation (automatic per processed video) + aggregate improvement feedback
python3 video/evaluate.py --report

# Slideshow route (Type 2 / Format C via engine queue)
python3 -m engine --mode storycards --story-cards-dir ./marketing_out/story_cards/<slug>
python3 -m engine --publish-queue   # or approve/publish from the studio Queue tab
```

# Video Type Production Plan (BingeWise)

This document defines the **repeatable process to produce each viral video type** using the BingeWise app surfaces (web mobile UI + mobile app) and this repo’s video generation + shared publish pipeline.

It is grounded in:
- **This repo (autopublish):** `video/capture/web/web_auto_capture.py` (web/Playwright, new onboarding), `video/capture/mobile/auto_capture.py` (Android/ADB), `video/edit/watcher.py` -> `ffmpeg_processor`/`niche_styler` -> `publish/*`.
- **Web app:** `/Users/ayoon/Documents/bingewise-web` (new onboarding v2 + feed/explore/search/watchlists). Mobile-UI replica.
- **Mobile app:** `/Users/ayoon/Documents/AdvancedRecommedationApp` (KMP; has watchlist **Story Card** share UI / Instagram-story export).

---

## 0. Global production rules (apply to every type)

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
- **Web (recommended for scale/new onboarding):** `video/capture/web/web_auto_capture.py` (Playwright, mobile-emulated, parallel). Drives `bingewise-web` new onboarding v2 (`/onboarding` -> region/language -> ratings -> streaming -> stay-connected -> vibe-check -> taste-calibration -> recommended-for-you) then feed/explore.
- **Android (for mobile-only features):** `video/capture/mobile/auto_capture.py` + `video/choreography/*` (ADB). Use for the **mobile share-card/story** UI (exists in AdvancedRecommedationApp) until web has a card generator.

### Key web capture settings
- Env: `WEB_BASE_URL`, `WEB_HEADLESS=0|1`, `WEB_MAX_CONCURRENCY`, `WEB_VIEWPORT_*`, `ACCOUNT_EMAIL_DOMAIN`, `ACCOUNT_PASSWORD`.
- Niche config: `lookbook.web.yaml` (or `video/choreography/web_*.py`). Fields: `language, region, content_language_preference, content_rating, streaming_services, additional_subscriptions, stay_connected, vibe_like_keywords, vibe_avoid_keywords, search_terms, include_onboarding_payoff, feed_scrolls, explore_scrolls`.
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
5. **What the choreography records:** register -> new onboarding v2 -> Vibe Check (likes on-niche by keyword) -> Taste Calibration -> Recommended-For-You reveal (payoff) -> search/seed like -> Feed scroll -> Explore scroll -> (best-effort delete). Markers written; reveal mapped as transition beat.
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
- **Web artifact:** NOT YET (web watchlists exist, but no story-card render/export). 
- **Pipeline form:** video output; a photo slideshow is doable as a rendered video.

### Assets needed
- A populated watchlist with strong posters (on-niche, 4–12 items) in the **mobile app**.
- Either: screen recording of the card, or exported card images (PNG) per variant.
- Optional hook/caption: “my [niche] watchlist” / “which one are you watching?”

### Capture path
- **Mobile (Android) for automation/capture:** extend/add a choreography to open watchlist -> tap Story -> regenerate variants -> hold/share/save; record via ADB. (Small choreography work; UI is confirmed.)
- **Manual/asset export (fastest today):** export/save story card images from the mobile app, then assemble.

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
4. Drop into `incoming_videos/` (or bypass watcher and publish directly via `publish/*`) with a niche slug name.
5. QA: card text readable, no cluttered UI chrome, first frame is the artifact (no app logo intro).

#### Option B — Automated mobile capture (repeatable)
1. Add an Android choreography (new) that: login/seed -> open Lists -> open target watchlist -> tap **Story** -> regenerate N times (capture each) / record the interaction.
2. Run via `python3 video/capture/mobile/auto_capture.py --backend android --choreography <watchlist_story_card>`.
3. Post-process as normal. (Requires mapping the mobile Story sheet controls; the share-card UI is in AdvancedRecommedationApp.)

#### Option C — Web parity (product work, then automate)
1. Build a web story-card renderer/export (parity with `WatchlistStoryCard.kt`) in `bingewise-web`.
2. Capture via web backend like Type 3.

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
| Web capture + new onboarding v2 + payoff markers + parallel runs | **DONE** (`video/capture/web/web_*`, `video/choreography/web_*`, `lookbook.web.yaml`) | Use as-is; QA selectors against live env. |
| Hook-clip prepend (`assets/hooks/<slug>_hook.mp4`) | **DONE** | Supply per-niche hook mp4s. |
| Silent/no-TTS render mode (Type 3) | **SMALL GAP** | Add `VOICEOVER_ENABLED=0` (or `--silent`) in watcher/styler to skip TTS and keep assets/music/captions. |
| Watchlist/share screen choreography (Type 4/5 UI segment) | **SMALL GAP** | Add `web_watchlist_flow` choreography (login -> open list -> scroll/share/add). |
| Mobile story-card capture choreography (Type 2 automated) | **SMALL GAP** (mobile-only) | Add Android choreography for Watchlist -> Story -> regenerate/save; or export manually. |
| Web story-card generator (Type 2 web parity) | **PRODUCT GAP** (bingewise-web) | Build card renderer/export; then capture like Type 3. |
| Search filters (genre/runtime/year/rating/streaming) UI | **PRODUCT/CLAIM GAP** | Don’t demo as a filter UI unless built; current web search is query+trending. |
| Live-action / UGC framing (Types 1/4/5 hooks) | **EXTERNAL (you)** | Provide hook clips; pipeline concatenates. |

## 7. Suggested production cadence (benchmarks)
- Post 5–7 short variations/week per winning format; 1 use case per clip.
- Batch by niche: generate N web captures in parallel (`--count N --concurrency 2`), then process.
- Track winners, then boost as Spark/Partnership ads ($10–$20) only after organic signal.
- A/B within a niche: (a) hook+reveal+feed, (b) silent reveal-only, (c) feed-only baseline.

## 8. Quick commands reference
```bash
# Setup
./scripts/setup_web_capture.sh

# Type 1 / 3: web onboarding payoff + feed (new onboarding)
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web

# Batch / parallel
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web --count 5 --concurrency 2

# All web niches
WEB_BASE_URL=https://<env> python3 video/capture/web/web_auto_capture.py --all --concurrency 2

# Android/mobile-only (e.g. story-card capture when added)
python3 video/capture/mobile/auto_capture.py --backend android --choreography <name>

# Process/publish
python3 video/edit/watcher.py
```

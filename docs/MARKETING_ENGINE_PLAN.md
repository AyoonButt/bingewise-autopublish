# Marketing Engine — Full Plan (all phases)

**Vision:** Marketing Studio is the control plane. Through its web interface the
operator decides, per post, whether to publish a **slideshow** (story-card frames)
or a **video** (captured/processed mp4), and schedules it via **Buffer**. The
autopublish video flow (`video/capture/` → `process/` → `publish/`) feeds finished
videos into the engine instead of posting them directly. Story-card renders are
the same assets the BingeWise app generates for users, so they double as
slideshow frames and as cards inside video content.

```
                 ┌──────────────────────────────┐
  operator ────▶ │ Marketing Studio (web/Tauri) │  control plane: pick media_type,
                 │  slideshow | video, schedule │  format, platform, approve
                 └──────────────┬───────────────┘
                                │ shared run queue (marketing/bridge.py)
                 ┌──────────────▼───────────────┐
                 │  Run queue: marketing_out/    │  one JSON per run:
                 │  queue/<run_id>.json          │  slideshow | video, status,
                 └──────┬───────────────┬───────┘  scheduled_at, caption, media
        slideshow runs  │               │  video runs
                 ┌──────▼───────┐  ┌────▼──────────────────┐
                 │ Story-card   │  │ Video flow (watcher)  │
                 │ PNG export   │  │ capture→process→mp4   │
                 └──────┬───────┘  └────┬──────────────────┘
                        └───────┬───────┘
                 ┌──────────────▼───────────────┐
                 │ Scheduler/publisher           │  Phase 2+: Buffer (single
                 │ Buffer (target) / direct      │  publish path); today: R2+IG
                 └──────────────────────────────┘
```

## Where things live today

| Piece | Location | Status |
|---|---|---|
| Python pipeline port (Lemmy/TMDB → watchlists → plans) | `marketing/` | ✅ Phase 0 |
| Vendored Kotlin/Wasm studio + Rust/Tauri engine (as-is) | `web/` | ✅ Phase 0 |
| Shared run contract + on-disk queue | `marketing/bridge.py` | ✅ Phase 1 |
| Watcher registers draft video runs (`ENGINE_QUEUE_ONLY=1`) | `video/edit/watcher.py` | ✅ Phase 1 |
| Story-card PNG folder → slideshow runs | `marketing --mode storycards` | ✅ Phase 1 |
| Queue publisher (direct R2/IG/TikTok; Buffer via `--provider buffer`) | `marketing/publisher.py` | ✅ Phases 1–2 |
| Studio ↔ shared queue contract | `web/.../runs/EngineQueueJson.kt` + `marketing --import-run` | ✅ Phase 2 (serializer + import; UI button deferred) |
| Buffer scheduler for both media types | `publish/buffer_publisher.py` | ✅ Phase 2 (video asset shape unverified live) |
| Story-cards burned into captured video (intro/CTA) | `video/edit/edit_spec.py`, `ffmpeg_processor.py`, `niche_styler.py` | ✅ Phase 3 |
| Hosted web control plane + scheduler worker | `marketing/server.py`, `marketing/scheduler.py` | ✅ Phase 4 |
| PostQualityFilter / Bluesky / TasteDive / campaigns | `marketing/{quality,bluesky_parser,campaigns}.py`, `clients.py` | ✅ Phase 5 |
| Approval gate, retries, queue stats | `marketing/bridge.py`, `scheduler.py` | ✅ Phase 6 |
| Reddit list sourcing via agent-reach | `slideshow/reddit_parser.py`, `shared/clients.AgentReachRedditApi` | ✅ Phases 1–2 (see `docs/REDDIT_SOURCING_PLAN.md`) |

**Source-of-truth decision (made in Phase 2):** `web/` (vendored)
is canonical; the sibling `../web` is frozen/archive. All studio
edits land in the vendored copy only — no more rsync-back.

---

## Phase 0 — Foundations ✅ done

- Ported the studio’s headless pipeline to Python (`marketing/`): Lemmy parser/
  anchored harvest, TMDB resolve (auto ≥0.85 movie / 0.80 TV, reject <0.50),
  vote-aggregate, `PostFormat` rules + `RunService` copy/frame logic.
- Vendored the entire Kotlin + Rust app into `web/` (build
  artifacts and `local.properties` secrets excluded, gitignored).

## Phase 1 — Bridge contract ✅ done

- **Run contract** (`marketing/bridge.py`): every slideshow plan and video run
  is the same record — `run_id`, `media_type`, `status`
  (draft→queued→published|failed, matching studio run states), `platform`,
  `scheduled_at`, `caption`, media fields. One JSON file per run, atomic writes.
- **Video flow feeds the engine:** `ENGINE_QUEUE_ONLY=1` makes the watcher
  enqueue a draft video run (`video_url` on R2 + local `video_path`) and skip
  immediate publish/cleanup. Default `0` = legacy immediate publish.
- **Story-card intake:** `--mode storycards --story-cards-dir DIR` turns an
  export folder (cover first, body frames, optional `cta*`) into a queued
  slideshow run; the ffmpeg slideshow renderer consumes local PNGs directly.
- **Queue publisher:** `publish_queued_run` dispatches by `media_type`
  (slideshow → render→R2→IG; video → R2→IG[/TikTok]), records
  published/failed+error on the run. CLI: `--list-queue`, `--publish-queue`.

## Phase 2 — Buffer becomes the single publish/scheduling path ✅ done (2026-12-10)

Goal: the operator’s slideshow-vs-video choice and schedule are honored by one
scheduler (Buffer), replacing “publish immediately” direct posting.

1. **Python Buffer adapter** (`publish/buffer_publisher.py`): port the studio’s
   GraphQL client (`web/.../data/BufferApi.kt` — `createPost` with
   public media URLs, `scheduledAtIso=null` = queue now), channel routing
   (`BufferRouting.kt`: multi-image everywhere, Pinterest = cover only + board),
   and per-platform post meta (TikTok/Instagram/Pinterest as in
   `PipelineSection.queueViaBuffer`). Media hosting: reuse public R2 URLs
   (`R2_PUBLIC_BASE`) for mp4s and story-card PNGs; keep Cloudinary only if R2
   URLs prove unacceptable to Buffer.
2. **Studio adopts the shared queue:** Kotlin UI writes/reads the same
   `marketing_out/queue/*.json` (via the Tauri bridge — `save_download` /
   file commands in `src-tauri/src/main.rs` — or the Phase 4 API). Run editor
   gains `media_type` toggle + schedule field; slideshow runs from the studio
   and video runs from the watcher appear in one list.
3. **Scheduler consumption:** queue publisher switches `provider=buffer` —
   due runs (`scheduled_at` reached) are created as Buffer posts; status →
   `queued` with Buffer post id stored on the run.
4. **Double-post guard:** exactly one path may publish a given `run_id`
   (status transitions are the lock). Direct IG/TikTok publishers remain as
   manual fallback only (`--provider direct`), never automatic.
5. **Secrets:** Buffer token moves to `.env` (server-side); studio stops baking
   secrets via `local.properties` build-time generation for anything the
   server executes.

*Gate:* one slideshow + one video run scheduled through Buffer end-to-end on a
test channel; no direct publish fires. Rollback: `ENGINE_QUEUE_ONLY=0`.

## Phase 3 — Story-card assets inside video content ✅ done (2026-12-10)

1. **Studio export (batch):** render a run’s frames at each platform size and
   export PNGs + a sidecar JSON (title/hook/rank per frame from `copy_lines`)
   into `MARKETING_STORY_CARDS_DIR/<watchlist>/…`. Snapshot rule stands:
   only `draft` runs re-render; published runs keep their PNGs.
2. **Slideshow priority:** renderer prefers studio story-card PNGs over TMDB
   posters when present (identical look to in-app cards); TMDB posters remain
   the fallback for pipeline-only runs.
3. **Captured-video cards:** `niche_styler.build_edit_spec` gains optional
   intro card (cover PNG, ~2–3 s) and end/CTA card (CTA PNG) around the
   capture, per-niche flag in the lookbook. Same assets, three surfaces:
   app, slideshow, video.

*Gate:* one niche renders capture+cards; slideshow and video visibly share
cover/CTA art.

## Phase 4 — Hosted control plane + scheduler worker ✅ done (2026-12-10)

1. **Serve the studio web build** (existing Wasm distribution) behind a small
   backend (Python, this repo) exposing queue CRUD: list/create/update/schedule
   runs, upload story-card PNGs, approve drafts. Server-side queue JSON/SQLite
   becomes the source of truth; browser storage becomes cache only. Auth via a
   single operator token (`.env`).
2. **Rust engine’s role shrinks** to desktop convenience: `proxy_http` (CORS
   bypass) and `save_download` stay for the Tauri build; the hosted path uses
   the backend instead. No Rust changes required for the web path.
3. **Scheduler worker:** a loop (systemd/cron — see `cron_setup.sh`) polls due
   runs, publishes via Phase 2’s Buffer adapter, retries transient failures
   (bounded, recorded on the run), and never touches future-scheduled runs.
4. **Observability:** UI shows per-run history (Buffer post id, platform
   result, error); autopublish logs stay in `logs/`.

*Gate:* operator schedules tomorrow’s slideshow+video from the web UI; worker
publishes both unattended; failures surface in UI with retry.

## Phase 5 — Content sourcing & campaigns ✅ done (2026-12-10)

1. **Adopt remaining studio logic in the engine:** Bluesky/TasteDive sources,
   `PostQualityFilter`, franchise/genre resolver fallbacks — port to Python or
   keep studio-side, decided per source by who consumes it.
2. **Niche campaigns:** map the 50 autopublish lookbook niches to engine
   templates (format, platform, cadence, caption style from
   `publish/caption_generator.py`): e.g. anime niches → COUNTDOWN slideshows
   Tue/Fri + capture videos Mon/Wed. Runs generate on schedule, operator
   approves drafts in bulk.
3. **Asset library:** TMDB posters/backdrops cached to R2; story-card PNGs
   archived per watchlist version; dedupe by `tmdb_id` already enforced at
   resolve time.

*Gate:* one niche runs a full week unattended from templates (drafts →
approved → scheduled), zero manual file handling.

## Phase 6 — Media factory upgrades ✅ done (2026-12-10; renderer parity = studio PNGs primary, approval gate + retries + stats)

1. **Slideshow renderer parity (if needed):** today’s ffmpeg renderer is
   scale/crop/drawtext; the 11 Skia `StoryCardVariant` layouts live in the
   studio. Prefer studio-rendered PNGs (Phase 3) over reimplementing layouts
   in Python; only port a variant if a format needs it headlessly.
2. **Video variants:** hook A/B (first-3-seconds text), 15 s cuts
   (`video/edit/build_15s.py` exists), TTS voiceover already in the watcher.
3. **Human-in-the-loop:** optional per-niche/platform approval gate before
   `draft→queued`; bulk actions in UI.

## Phase 7 — Optional scale-out

Multi-account/multi-brand queues, calendar view across niches, performance
feedback (which format/media_type/platform combo retains viewers) feeding
template defaults. Only with real posting volume to justify it.

---

## Cross-cutting

- **Config:** `.env` is the single secrets home (`META_*`, `TIKTOK_*`, `R2_*`,
  `TMDB_API_KEY`, `BUFFER_*`, engine queue/story-card dirs). `local.properties`
  remains only for standalone studio desktop builds.
- **Safety rails:** `ENGINE_QUEUE_ONLY` is the master rollback; nothing
  publishes without a run record; `published` is terminal (new run = new
  `run_id`); Phase 2+ verifies Buffer acceptance on test channels before any
  real channel is connected.
- **Known Buffer constraints to verify in Phase 2:** video post media limits,
  TikTok photo-vs-video mode via Buffer, Pinterest single-image + board
  requirement, per-channel scheduling windows.
- **Testing pattern (unchanged):** stdlib `unittest` with fake clients /
  mocked publishers (`tests/test_marketing_studio.py`, `tests/test_marketing_bridge.py`, …);
  live smokes are opt-in (Lemmy keyless; TMDB/Buffer need `.env`).
- **Effort sizing:** Phase 2 = M (adapter) + M (studio queue adoption);
  Phase 3 = S–M; Phase 4 = L; Phases 5–6 = M each, incremental; Phase 7 = XL,
  defer.

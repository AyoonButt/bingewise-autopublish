# Build Progress — Marketing Studio pipeline

Tracked build log for turning the design docs (`watchlist_pipeline_plan.md`,
`project_schema_plan.md`, `post_formats_design.md`) into working code.

## Status

**In progress — Phase 1: Domain B local store + pipeline core.**

Stage numbers follow `watchlist_pipeline_plan.md` "Pipeline Stages"; offtrack decisions
are flagged.

## Decisions in force (locked)

- Source model: **Lemmy (editorial) + TMDB (vote-aggregate)** two-signal. Bluesky /
  TasteDive deliberately out of scope.
- Publish identity: demo **`sample` account** (`sample` / stored in `kv_meta` `auth.sample.*`).
- **No production deployment** — dev/demo against `BINGEWISE_API_BASE = ""`.
- Storage driver: **wa-sqlite/sqlite-wasm over OPFS** (IndexedDB fallback). Until that
  lands, the store is a localStorage-backed JSON repo seam (swappable under
  `LocalStore`, never contacted from UI directly).
- `list_confidence` = `min(1, list_marker + structure + upvote)`; gate ≥ 0.7.
- TMDB resolution: exact `title+year` or top `/search` hit ≥ 0.85 (movie) / 0.80 (tv) →
  `review_state='auto'`, else `pending` review panel.
- Assets are publish-time snapshots; only still-`draft` runs re-render.

## Completed

### 2026-09-14 — scaffolding
- [x] `BUILD_PROGRESS.md` created (this file).
- [x] Baseline wasmJs compile verified before adding code.

### 2026-09-14 — Domain B local store + pipeline core (compiles clean)
- [x] Entities mirroring §4.2 DDL: `lemmy_posts`, `lemmy_list_items`, `media`,
  `watchlists`, `watchlist_items` (+ `social_posts`, `generated_assets` stubs) —
  `local/model/LocalModels.kt`.
- [x] Persistence seam: `Persistence`/`platformPersistence()` `expect`/`actual`;
  wasmJs driver = localStorage JSON blob (`mkt.studio.db.v1`) under `local/db/StudioDb.kt`
  + `PlatformPersistence.wasmJs.kt`. Single `DbSnapshot`, write-through transactions.
  wa-sqlite/OPFS swap point is behind `Persistence` only.
- [x] Repos (`KvMetaRepo`, `SourceRepo`, `MediaRepo`, `WatchlistRepo`) + generic `nextId`.
- [x] `StudioConfig` — `kv_meta` accessors: `tmdb.api_key`, `auth.sample.*`,
  `community.seed.*` (defaults `!movies@lemmy.world`, `!film@lemmy.world`,
  `!truemovies@lemmy.world`), `ingest.last_run`.
- [x] `LemmyApi` (`/api/v3 post/list?type_=All&sort=Top&limit=50`), `TmdbApi`
  (`search/movie`, `search/tv`, `discover/movie`, `movie/{id}/similar`, `tv/{id}/similar`).
- [x] `LemmyListParser` — post-level `list_confidence` (`min(1, marker+structure+upvote)`),
  gate ≥ 0.7; numbered/bullet/bare line parsing; trailing vote-count noise stripping;
  dice-coefficient `resolveMatch`.
- [x] `PipelineService.runCommunityPipeline` — fetch → gate by confidence → persist
  source post + items → resolve against TMDB (auto ≥ 0.85 movie / 0.80 tv, else pending)
  → build `LocalWatchlist` (`source_kind=lemmy`, `source_params`, `ordering_by=editorial`).
- [x] wasmJs `compileKotlinWasmJs` green (only pre-existing graphics warnings).

### 2026-09-14 — Pipeline Lab UI + review panel
- [x] `PipelineSection` wired into `AppState` (ui/PipelineSection.kt): community/instance
  picker, TMDB key persisted to `kv_meta`, run + report (fetched/passed/resolved/pending),
  gate-posting list with confidence, produced watchlist items, live `StoryCardComposeHost`
  preview gated on poster-bearing items.
- [x] TMDB resolution review panel: `MediaRepo.setReview` + pending-queue UI (approve/reject).
- [x] Compile still green.

### 2026-09-14 — Local publish path (generated watchlist → existing editor)
- [x] `PipelineSection` gained `onUseInEditor` → packs the generated local watchlist into
  `WatchlistDetailDto` (poster-bearing, resolved items only) and hands it to `AppState`,
  which drops into the existing render/download/app-publish/Buffer flow unchanged.
- [x] Vote-aggregate note: `TmdbTitle.voteAverage`/`voteCount` already stored on every
  `media` row — to be reused for `ordering_by=vote-aggregate` when that stage lands.

### 2026-09-14 — Runs/assets, publish services, vote-aggregate, proxy
- [x] `PostFormat` code enum (§3: COUNTDOWN/TRY_THESE/SPOTLIGHT/VERSUS/THEME/BUNDLE) +
  `defaultCoverFrames` catalog (§4) — `runs/PostFormat.kt`.
- [x] `RunService` — draft `social_posts` rows per format (frame_count per §2 length rule,
  `copy_lines` JSON w/ CopyLines), cover snapshot into `generated_assets` (`bytesKey`
  blob), queued/published/failed state transitions.
- [x] `SocialPostRepo` + `AssetRepo` (asset blobs base64 under `DbSnapshot.assetBlobs`).
- [x] `WatchlistCreationService.publishGenerated` — publishes a generated local watchlist
  to the app via the backed endpoint (sample account), writes backend id + deep link
  back onto the local row (`markPublished`).
- [x] `VoteAggregateService.buildTopMovies` — TMDB discover → `source_kind=tmdb`,
  `ordering_by=vote-aggregate`, ranked by stored `vote_average`/`vote_count`.
- [x] `CommunitySeedService.refresh` — pings each seed community (Lemmy) and records
  reachability/top-signal into `community.seed.health` (`StudioConfig.get/setSeedHealth`).
- [x] Network: `viaDevProxy` flag on `LemmyApi`/`TmdbApi` (route `/lemmy`, `/tmdb`),
  `kv_meta network.dev_proxy`, dev-server Proxy entries added for `/lemmy` and `/tmdb`
  in `composeApp/build.gradle.kts`.
- [x] UI: proxy toggle, vote-aggregate + seed-refresh buttons, format picker + create
  runs, run rows (snapshot cover / queue via Buffer), publish-to-app (sample creds),
  Buffer token field — all wired with status reporting.
- [x] `compileKotlinWasmJs` green.

### 2026-09-15 — Anchored-comment harvest (live-verified against lemmy.world)
- [x] Live probe of the Lemmy API surfaced three real defects, all fixed:
  - `post/list` rejects `sort=Top` (400) → uses `TopAll`.
  - Lemmy caps `post/list` and `comment/list` at `limit=50` → API clamps `1..50`.
  - `comment/list` responses carry **no `parent_id`**; depth is in `path`
    (`"0.5"` top-level vs `"0.5.12"` reply) → `LemmyComment.path` + top-level check.
- [x] Parser: markdown-image lines (`![](url)`) no longer parse as list titles.
- [x] Anchored-comment harvest (Domain 3 stage): `isAnchoredRequest(title, body)` picks
  the highest-scored "movies like X" request post in a fed community; `LemmyApi.listComments`
  fetches its tree; `LemmyListParser.harvestAnchoredComments` keeps top-level answers,
  flattens them (`cleanComment`), ranks by comment score, and feeds them through TMDB
  resolution → `source_kind=lemmy`, `ordering_by=editorial`, `sourceParams type=lemmy_anchor`.
- [x] Pipeline Lab: new "Harvest anchored answers" button (`runAnchoredCommunityPipeline`).
- [x] Live evidence: `!moviesuggestions@lemmy.world` top feed → request post "What are
  some movies that are best experienced going in completely blind?" → **25 usable
  suggestions** (Fight Club, The Matrix, Oldboy '03, Moon, Coherence, Memento,
  Ex Machina, …) — a buildable watchlist straight from the comment tree.
- [x] Residual risk (accepted): news/opinion posts containing "movies like" can still
  match; the operator review queue downstream is the safety net.

## In progress

- **Deferred — storage swap to wa-sqlite/OPFS.** Everything above is written through the
  `Persistence` seam (`local/db/StudioDb.kt`), so swapping the driver does not touch any
  repo/service. The swap itself needs a sqlite-wasm/wa-sqlite artifact + a real browser
  runtime to validate the OPFS/IndexedDB driver — neither can be verified from this
  sandbox, so it stays a one-file change behind `platformPersistence()` rather than a
  blind, untested rewrite. Asset blobs already snapshot to blob keys (base64 now, OPFS
  later) per the §4.2 `bytes_key` design.

## Next up

- Real-browser verification: dev-server proxy run against `!movies@lemmy.world`,
  vote-aggregate build, runs → Buffer queue.
- Storage driver swap (blocked as above).
- Optional: seed the `community.seed` list from a stable lemmyverse dump endpoint when
  one exists.

## Log

- **2026-09-14** — Session start. Verified existing app surface: search public
  watchlists → pick platform/variant → render story cards → publish (sample account) →
  Buffer schedule. No storage layer yet; everything in Compose `remember` state.
- **2026-09-14 (cont.)** — Domain B store + pipeline core, Pipeline Lab UI, review
  panel, in-editor path for generated watchlists, runs/assets board, publish services,
  vote-aggregate, community-seed health, and dev-proxy routing all landed; wasmJs
  compiles clean. Sole remaining item is the browser-only storage driver swap.
- **2026-09-15** — Live Lemmy probe (no key) found and fixed `sort=Top` 400, the
  `limit` cap, missing `parent_id` (depth via `path`), and image-line noise. Added
  anchored-comment harvest; live-verified a 25-entry watchlist from a
  `!moviesuggestions@lemmy.world` request post's comment tree. `compileKotlinWasmJs` green.
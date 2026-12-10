# Marketing Studio — Planned Project Schema

## 1. Purpose

This is the canonical schema plan for the `marketing-studio` project. It covers the
three data domains the studio touches, plus the rendering/config model:

| Domain | Kind | Owner | Persisted? |
|--------|------|-------|------------|
| A. BingeWise REST contract | Wire DTOs | live `REST-API` backend | No (network) |
| B. Local lab store | Lemmy + TMDB + assets pipeline | this repo | Planned (OPFS) |
| C. Buffer scheduling | Wire DTO | Buffer v1 API | No (network) |
| Config | Presets / variants / card stand-ins | this repo | In-memory |

Current state: **Domain A and C are implemented** (`WatchlistApi`, `BufferApi`, and
`mkt/model/WatchlistModels.kt`). **Domain B does not exist yet** — the studio is
wasmJs-only and keeps everything in Compose `remember` state. This document is the
target schema for Domain B and the contract notes for A/C so every layer stays in sync.

## 2. Architecture

```
 Lemmy API ─▶ LemmyIngestService ─▶ lemmy_posts ─┬─▶ lemmy_list_items (editorial picks)
 TMDB API  ─▶ TmdbContentSourceService ──────────┘ (vote-aggregate fills: Discover/similar)
 TMDB API  ─▶ TmdbMediaResolverService ─────────▶ media (tmdb_id, media_type)
                                                    │
                    watchlists (local) ◀────────────┤
                    watchlist_items (local) ◀───────┘
                          │  publishWatchlist()  (Atomic: create + ranked items + deep link)
                          ▼
             BingeWise REST-API  ── POST /api/watchlists/publish
                          │  (backend ensures canonical post via PostSyncService.getOrSyncPost)
                          ▼
             deep link → Buffer schedule (link_url)
```

Local (Domain B) tuples are the source of truth for curation; the backend (Domain A)
owns the live, deep-linkable watchlist; Buffer (Domain C) owns the social schedule.

## 3. Domain A — BingeWise REST contract (implemented)

Studio mirror location: `composeApp/src/commonMain/kotlin/com/bingewise/mkt/model/WatchlistModels.kt`
Client: `composeApp/src/commonMain/kotlin/com/bingewise/mkt/data/WatchlistApi.kt`

Every field below mirrors the live backend entity / DTO 1:1 (unknown keys are ignored
on read, defaults fill absent fields on write).

### 3.1 Read models (`Get /api/watchlists/public`, `GET /api/watchlists/{id}`)

**`WatchlistDto`**
| field | type | notes |
|-------|------|-------|
| id | Long | backend `watchlists.watchlist_id` |
| name | String | |
| description | String? | |
| coverColor | String? | `watchlists.cover_color` |
| isPublic | Boolean | `watchlists.is_public` |
| isOwner | Boolean | computed by backend for requester |
| userId / ownerId | Int | |
| ownerUsername / ownerName / ownerAvatarUrl | String? | |
| itemCount | Int | |
| collaboratorCount | Int | |
| createdAt / updatedAt | Long | epoch millis |

**`WatchlistDetailDto`** = `watchlist: WatchlistDto` + `items: List<WatchlistMediaItemDto>` + `collaborators: List<WatchlistCollaboratorDto>`

**`WatchlistMediaItemDto`**
| field | type | notes |
|-------|------|-------|
| id | Long | `watchlist_items.item_id` |
| watchlistId | Long | |
| tmdbId | Int | |
| mediaType | String | `movie` \| `tv` |
| title | String | denormalized snapshot |
| posterPath / backdropPath / overview | String? | |
| releaseYear | Int? | |
| addedAt | Long | |
| addedBy | Int? | acting user id |
| position | Int? | 1-based rank; NULL ⇒ `added_at` ordering |

**`WatchlistCollaboratorDto`** = userId, username?, name?, avatarUrl?, role, addedBy?, addedAt.

### 3.2 Write models

| type | endpoint | purpose |
|------|----------|---------|
| `LoginRequest` / `LoginResponse` | `POST /api/auth/login` | returns `accessToken` (Bearer) + `expiresIn` + `user` |
| `PublishWatchlistRequest` | `POST /api/watchlists/publish` | atomic create + items + deep link |
| `AddWatchlistItemRequest` | embedded in publish payload | tmdbId, mediaType, title, posterPath?, backdropPath?, overview?, releaseYear?, position? |
| `PublishWatchlistResultDto` | response | watchlist, addedItems, skippedItems, deepLink |

`PublishWatchlistRequest` maps to backend `watchlists` + `watchlist_items`; the backend
guarantees the canonical `posts`/`post_languages` row via `PostSyncService.getOrSyncPost`
per item (`WatchlistService.ensurePostExists`) — the studio never writes `posts`.

## 4. Domain B — Local lab store (planned)

### 4.1 Driver decision — **DECIDED**

wasmJs (browser) only. Decided: **wa-sqlite / sqlite-wasm over OPFS** (with an IndexedDB
fallback keyed in `kv_meta`), surfacing the DDL below — keeps the SQLite SQL as-is and
survives reload. **No production deployment is planned** (dev/demo run against
`BINGEWISE_API_BASE = ""`), so nothing here needs server-side hosting; OPFS-only persistence
is acceptable. Rejected: a JVM/desktop target (scope), and a pure OPFS/JSON store (nice to
have, but loses indexed/filtered queries and joins the query planner needs). Persist to OPFS
on every write transaction; derive a monotonic `schema_version` in `kv_meta` for migrations.

### 4.2 DDL

```sql
-- (1) Lemmy source posts — editorially-ranked human list posts, raw payload for replay/audit
CREATE TABLE IF NOT EXISTS lemmy_posts (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    instance         TEXT NOT NULL,                -- hosting instance (lemmy.world, ...)
    lemmy_post_id    INTEGER NOT NULL,             -- instance-local numeric post id
    author           TEXT NOT NULL,                -- attribution: username on the instance
    community        TEXT NOT NULL,                -- "!movies@lemmy.world" style community
    permalink        TEXT NOT NULL,                -- canonical URL for attribution links
    title            TEXT NOT NULL,
    body             TEXT,
    url              TEXT,
    score            INTEGER NOT NULL DEFAULT 0,   -- upvotes (community ranking signal)
    num_comments     INTEGER NOT NULL DEFAULT 0,
    created_utc      INTEGER NOT NULL,             -- epoch seconds
    list_confidence  REAL NOT NULL DEFAULT 0,
    fetched_at       INTEGER NOT NULL,             -- epoch millis
    raw_json         TEXT,                         -- full lemmy payload (retention-controlled)
    UNIQUE (instance, lemmy_post_id)
);

-- (2) Parsed ranked candidates from a Lemmy list post
CREATE TABLE IF NOT EXISTS lemmy_list_items (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    lemmy_post_id     INTEGER NOT NULL REFERENCES lemmy_posts(id) ON DELETE CASCADE,
    rank              INTEGER NOT NULL,           -- 1-based, from parse
    raw_text          TEXT NOT NULL,              -- original line
    title_candidate   TEXT NOT NULL,              -- cleaned, pre-resolution
    parsed_media_type TEXT,                       -- 'movie' | 'tv' | NULL(unknown)
    confidence        REAL NOT NULL DEFAULT 0,    -- parse confidence 0..1
    review_state      TEXT NOT NULL DEFAULT 'pending',  -- pending|approved|rejected|auto
    UNIQUE (lemmy_post_id, rank)
);
CREATE INDEX IF NOT EXISTS idx_rli_post ON lemmy_list_items(lemmy_post_id);

-- (3) TMDB-normalized media master (local). Unique per title identity.
CREATE TABLE IF NOT EXISTS media (
    tmdb_id               INTEGER NOT NULL,
    media_type            TEXT NOT NULL,          -- 'movie' | 'tv'
    title                 TEXT NOT NULL,
    overview              TEXT,
    poster_path           TEXT,
    backdrop_path         TEXT,                   -- exists HERE; not on backend posts
    release_year          INTEGER,
    release_date          TEXT,                   -- raw TMDB string (String locally too)
    genre_ids             TEXT,                   -- CSV
    vote_average          REAL,
    vote_count            INTEGER,
    popularity            REAL,
    runtime               INTEGER,
    original_language     TEXT,
    resolution_confidence REAL NOT NULL DEFAULT 0,
    review_state          TEXT NOT NULL DEFAULT 'pending',
    source_item_id        INTEGER REFERENCES lemmy_list_items(id),  -- first-resolution lineage (lemmy-sourced)
    resolved_at           INTEGER NOT NULL,
    PRIMARY KEY (tmdb_id, media_type)
);
CREATE INDEX IF NOT EXISTS idx_media_source ON media(source_item_id);

-- (4) Local watchlists (curation) + publish state
CREATE TABLE IF NOT EXISTS watchlists (
    watchlist_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name                  TEXT NOT NULL,
    description           TEXT,
    cover_color           TEXT,
    is_public             INTEGER NOT NULL DEFAULT 0,
    -- provenance + source model
    source_kind           TEXT NOT NULL DEFAULT 'lemmy',  -- lemmy|tmdb|manual
    source_post_id        INTEGER REFERENCES lemmy_posts(id),  -- when source_kind='lemmy'
    source_params         TEXT,          -- JSON: {type:"lemmy",author,community,permalink} | {type:"tmdb",endpoint,seed:{title,tmdb_id,media_type,seed_origin},query,filters} | {type:"manual"}
    ordering_by           TEXT NOT NULL DEFAULT 'editorial' CHECK(ordering_by IN ('editorial','vote-aggregate')),
    -- publish state (Domain A link)
    published_backend_id  INTEGER,                -- backend watchlists.watchlist_id
    share_deep_link       TEXT,
    published_at          INTEGER,
    created_at            INTEGER NOT NULL,
    updated_at            INTEGER NOT NULL
);

-- (5) Local watchlist items (ranked snapshots with full lineage)
CREATE TABLE IF NOT EXISTS watchlist_items (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    watchlist_id   INTEGER NOT NULL REFERENCES watchlists(watchlist_id) ON DELETE CASCADE,
    rank           INTEGER NOT NULL,               -- published as `position`
    tmdb_id        INTEGER NOT NULL,
    media_type     TEXT NOT NULL,
    title          TEXT NOT NULL,
    poster_path    TEXT,
    backdrop_path  TEXT,
    overview       TEXT,
    release_year   INTEGER,
    source_item_id INTEGER REFERENCES lemmy_list_items(id),  -- lineage → media (lemmy-sourced)
    added_at       INTEGER NOT NULL,
    UNIQUE (watchlist_id, tmdb_id, media_type)
);
CREATE INDEX IF NOT EXISTS idx_wl_items_list ON watchlist_items(watchlist_id, rank);

-- (6) Scheduled social posts — one row per post run (type + cover + resolved length)
CREATE TABLE IF NOT EXISTS social_posts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    watchlist_id        INTEGER NOT NULL REFERENCES watchlists(watchlist_id) ON DELETE CASCADE,
    platform            TEXT NOT NULL,                 -- Pinterest | Instagram | TikTok
    post_format         TEXT NOT NULL,                 -- countdown|try_these|spotlight|versus|theme|bundle
    cover_variant       TEXT NOT NULL,                 -- StoryCardVariant used as frame 0
    cover_title         TEXT,                          -- anchor/seed title (try_these, spotlight) or headline; try_these = seed title from source_params
    badge_mode          TEXT NOT NULL DEFAULT 'none',  -- rank|small|labels|none
    frame_count         INTEGER NOT NULL,              -- body frames; = clamp(min(cover.defaultFrameCount, items), format.minFrames, format.maxFrames)
    needs_cta           INTEGER NOT NULL DEFAULT 1,
    copy_lines          TEXT,                          -- JSON { eyebrow, headline, subhead, hooks[], cta }
    status              TEXT NOT NULL DEFAULT 'draft', -- draft|rendered|queued|published|failed|retry
    attempt_count       INTEGER NOT NULL DEFAULT 0,    -- publish/render attempts
    last_error          TEXT,                          -- last failure message
    last_error_at       INTEGER,                       -- epoch millis of last failure
    scheduling_provider TEXT,                          -- 'buffer'
    scheduled_at        TEXT,                          -- ISO-8601
    published_at        INTEGER,
    created_at          INTEGER NOT NULL,
    updated_at          INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sp_list ON social_posts(watchlist_id, status);

-- (7) Generated frame assets — one row per rendered frame of a post
CREATE TABLE IF NOT EXISTS generated_assets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id       INTEGER NOT NULL REFERENCES social_posts(id) ON DELETE CASCADE,
    watchlist_id  INTEGER NOT NULL REFERENCES watchlists(watchlist_id) ON DELETE CASCADE,
    frame_index   INTEGER NOT NULL,                    -- 0=cover, 1..N=body, N+1=CTA
    card_role     TEXT NOT NULL,                       -- cover|body|cta
    template_id   TEXT NOT NULL,                       -- StoryCardVariant name
    platform      TEXT NOT NULL,                       -- mirror of social_posts.platform
    width         INTEGER NOT NULL,
    height        INTEGER NOT NULL,
    bytes_key     TEXT NOT NULL,                       -- OPFS/IDB blob key (no file_path in browser)
    mime_type     TEXT NOT NULL DEFAULT 'image/png',
    status        TEXT NOT NULL DEFAULT 'draft',       -- draft|staged|queued|published|failed|retry
    attempt_count INTEGER NOT NULL DEFAULT 0,          -- render attempts
    last_error    TEXT,                                -- last failure message
    scheduled_at  TEXT,                                -- mirror of social_posts.scheduled_at
    created_at    INTEGER NOT NULL,
    UNIQUE (post_id, frame_index)
);
CREATE INDEX IF NOT EXISTS idx_assets_post ON generated_assets(post_id, card_role);

-- (8) Key/value metadata (migrations, counters, config, resolved-at bookkeeping)
--     config keys: tmdb.api_key, ingest.last_run, community.seed.<instance>, buffer.profile
CREATE TABLE IF NOT EXISTS kv_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
```

### 4.3 Semantics worth pinning

- **Upsert / re-ingest:** re-pulling the same `(instance, lemmy_post_id)` updates the
  row in place (score, `list_confidence`, `raw_json`). Parsed items upsert on
  `(lemmy_post_id, rank)`.
- **Re-running the pipeline on one post:** create a **new local watchlist** each run;
  do not update in place (versioning is the marketing value). Dedup media across lists
  by `(tmdb_id, media_type)`.
- **Language:** single-language (`en`) denormalized snapshot. No local `posts`/
  `post_languages` replica; `media` holds what the card and the publish payload need.
- **Asset bytes & frames:** browser has no filesystem → `bytes_key` points at an OPFS
  file or IndexedDB blob; `template_id` is the `StoryCardVariant` name; `status` is the
  only state machine (draft → staged → queued → published, plus `failed` / `retry`
  with `attempt_count` / `last_error` / `last_error_at` diagnostics). Assets are **frame rows
  under a `social_posts` run** (§7); invalidating a changed list deletes its
  `social_posts` row (cascade wipes stale frames) and re-renders.
- **Attribution & retention (Lemmy):** `lemmy_posts` carries `author`, `community`,
  `instance`, `permalink` — captions/posts reuse it as `source: {author} on {community}`
  + a link. Honor source deletions: if a Lemmy post is deleted, drop or re-source the
  derived post. `raw_json` is retention-controlled (trim after publish, or reconcile
  against the source before reuse).

## 5. Domain C — Buffer scheduling contract (implemented)

`BufferApi` → `POST https://api.bufferapp.com/1/profiles/{profileId}/updates/create.json`

| param | value |
|-------|-------|
| access_token | Buffer token (entered in studio UI) |
| text | caption |
| media[0] | `data:image/png;base64,...` or public https URL |
| link_url | publish `deepLink` from Domain A |
| scheduled_at | ISO-8601 (omitted ⇒ queue now) |
| now | true/false per `scheduled_at` |
| top | true |

Response: `BufferCreateResult(success, code?, message?, id?)`.

## 6. Rendering / config model

Implemented (design details in `post_formats_design.md` §1):
- `PlatformPreset`: Pinterest 1000×1500, Instagram 1080×1350, TikTok 1080×1920.
- `StoryCardVariant`: 11 Skia layouts mirrored from the app's `WatchlistStoryCard`.
- `mkt/graphics/*`: Skia layout specs — rendering internals, not data schema.

`PlatformPreset` / `StoryCardVariant` / `post_formats` are deliberate **code enums**,
never DB tables; the DB stores only the resolved result (`social_posts.post_format`,
`cover_variant`, `frame_count`, `copy_lines`), never the rules themselves.

## 7. Post formats & variants — schema tracking

All display / variant design (swiper skeleton, six `PostFormat`s, per-variant frame
defaults, the `TRY_THESE` reference spec, data-display rules, capability matrix,
per-type improvements) lives in **`post_formats_design.md`**. The schema only tracks
the resolved choice:

- `social_posts` stores the post **type** (`post_format`), the chosen **cover**
  (`cover_variant`), the resolved **length** (`frame_count`), and the copy
  (`copy_lines`). DDL §4.2.
- `generated_assets` collapses to **one row per rendered frame**
  (`frame_index`, `card_role`, `template_id`). DDL §4.2.
- Ordering authority is explicit via `watchlists.ordering_by`
  (`editorial`|`vote-aggregate`); the rendering rule that maps it to a presentable
  order lives in `post_formats_design.md` §6.

## 8. Cross-domain mapping — local → published backend

Local `watchlist_items` row → `AddWatchlistItemRequest`:

| local column | publish field | kept on backend |
|--------------|---------------|-----------------|
| tmdb_id | tmdbId | yes |
| media_type | mediaType | yes |
| title | title | yes |
| poster_path | posterPath | yes (on `watchlist_items`) |
| backdrop_path | backdropPath | yes (only on `watchlist_items`) |
| overview | overview | yes |
| release_year | releaseYear | yes |
| rank | position | yes |
| source_item_id / resolution_confidence / review_state | — | **dropped** (provenance deliberately local-only) |

`watchlists` → `PublishWatchlistRequest(name, description, coverColor, isPublic, items)`.
Response `deepLink` is stashed on the local row and becomes Buffer's `link_url`.

## 9. Open decisions

All previously-open items are **resolved**; nothing here blocks a build:

1. ~~sql.js vs wa-sqlite vs OPFS/JSON storage~~ → **DECIDED** wa-sqlite/sqlite-wasm over
   OPFS with IndexedDB fallback (§4.1). **No production deployment is planned** — dev/demo
   run against `BINGEWISE_API_BASE = ""`; no hosted-service/CORS/credential concerns apply.
2. ~~Service identity~~ → **DECIDED** publishing runs as the demo **`sample` account**
   (`sample` / `B@rca2131fcb`). The studio logs in with those credentials and creates +
   publishes watchlists under that user; `service-login` tokens stay unused. Config:
   `kv_meta` `auth.sample.username` / `auth.sample.password`.
3. ~~Asset refresh / invalidation~~ → **DECIDED** generated assets are **snapshots** taken
   at publish time; a changed source list does **not** invalidate an already-scheduled/published
   post (versioning is the marketing value). A changed list only re-renders if the `social_posts`
   run is still `draft` — then its `generated_assets` rows are deleted and re-rendered.
4. ~~Community seed list~~ → **DECIDED** starter set hand-curated:
   `!movies@lemmy.world`, `!film@lemmy.world`, `!truemovies@lemmy.world`, refreshed from
   the weekly lemmyverse dump; community list cached in `kv_meta.community.seed.*`.
5. ~~`list_confidence` computation~~ → **DECIDED** post-level = `min(1, list_marker_score +
   structure_score + upvote_score)` — list markers in title/body (numbers,
   "top/best/underrated/movies like X") → 0.4 (strong) / 0.15 (faint); parse structure
   (≥ 3 numbered/bulleted title lines → 0.4; 2 → 0.2; 1 → 0.05); upvote weight
   `ln(2 + score)/ln(1000)` capped at 0.2. **Gate at ≥ 0.7** (see pipeline plan
   "Lemmy availability gate").
6. ~~TMDB resolution thresholds + review flow~~ → **DECIDED** per-item: exact
   `title + year` match or top-`/search` hit with normalized match ≥ 0.85
   (movie) / 0.80 (tv) auto-approves → `review_state = 'auto'`; everything else lands in the
   operator review panel (`pending`) as candidate lists and must be approved/rejected before
   a watchlist can be generated. Themed/SPOTLIGHT picks require operator confirm regardless.

> Resolved: provenance is **local-only** — `source_*` columns were deliberately not
> added to the backend. Published items are re-identified through local
> `watchlists.published_backend_id` → backend `(watchlist_id, tmdb_id, media_type,
> position)`.
>
> Resolved: `TRY_THESE` fallback seed — ordered precedence brief → previous campaign
> anchor → proven-popular, with a single-`tmdb_id` validation gate
> (`seed_origin` recorded in `watchlists.source_params`;
> see pipeline plan "`TRY_THESE` seed resolution").
>
> Resolved (pipeline plan "Content Sourcing Model"): remaining sourcing rules —
> - `VERSUS` seed **pair**: same precedence as `TRY_THESE` (brief → prev-anchor +
>   its top `similar` → proven same-genre pair), per-seed gate + degenerate-pair rejection.
> - `SPOTLIGHT` pick: operator-confirmed from a brief-named Lemmy source or a Discover
>   shortlist of 3 (weighted-rating sort + `vote_count` gate).
> - `THEME` underrated proxy: `vote_average ≥ 7.5`, `vote_count ≤ 500`, popularity in the
>   Discover bottom quartile, weighted-rating sort, operator gate mandatory.
> - Lemmy availability gate: `list_confidence ≥ 0.7`, review passed, format-specific
>   nucleus, `score ≥ 1` — one rule closes every "when available" in the format table.
> - Ordering authority is explicit via `watchlists.ordering_by`
>   (`editorial`|`vote-aggregate`); reorder above editorial picks only when no editorial
>   nucleus exists.
> - BUNDLE filters are brief-owned; collections qualify via brief naming or ≥ 50% Discover
>   membership.
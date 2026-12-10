# Reddit-to-Watchlist Content Pipeline Plan

## Boundary between the two projects

There are two distinct implementations in this architecture:

1. The local workspace project at `/home/ayoon-butt/projects/marketing-studio`
   - This is the creative / marketing / story-card rendering project.
   - It can own an isolated local SQLite database for Reddit ingestion, title parsing, list creation, asset generation, and preview workflows.
   - It produces watchlists and social creative assets for campaign and content generation.
   - It should not need to depend on the live production backend during the marketing pipeline.

2. The separate live REST API backend at `/home/ayoon-butt/projects/REST-API`
   - This is the canonical backend service serving the live application.
   - It already contains the `PostEntity`, `PostLanguage`, `WatchlistEntity`, and `WatchlistItemEntity` entities and the `/api/watchlists` and `/api/posts` controller structure.
   - It is the data authority for persistent media and production watchlist records.

For this plan, the local marketing project should operate as an isolated content-lab: it owns its own SQLite database, stores Reddit source posts, parsed ideas, generated watchlists, and generated creative assets, and then optionally sends a publish-ready watchlist to the live REST API for a real app watchlist record and a deep-linkable public list.

This approach decouples the marketing content creation pipeline from production data changes while still preserving the option to make the resulting watchlist visible inside the real app.

## Core design decision

Do not force the Reddit pipeline or local asset generation into the live REST API backend. Instead:

- Build the Reddit ingestion, parsing, title normalization, list construction, and asset rendering entirely inside this isolated project.
- Store everything in the local SQLite database.
- Provide an optional `export/publish` step that pushes a fully curated watchlist into the live REST API if the team wants the watchlist to exist in the real app.
- When syncing to the live API, use the existing watchlist endpoints and the `WatchlistEntity` / `WatchlistItemEntity` structure.

This gives the project the freedom to experiment with themes, curation, image generation, and niche list creation without touching production data or the production backend.

## Goal

Build an isolated content intelligence pipeline inside the local marketing project that ingests public Reddit movie and TV list posts, turns the list entries into normalized TMDB-backed media records, creates local watchlists in SQLite, generates social creative assets for Instagram, TikTok, and Pinterest, and optionally publishes a selected list into the live REST API application as a public or private watchlist with a deep-linkable watchlist URL.

## System Model

The live application backend should align with the data model already visible in the REST API repo and the frontend model examples:

- `PostEntity` / `PostLanguage`
  - tmdb_id
  - type
  - release_date
  - poster_path
  - genre_ids
  - vote_average
  - vote_count
  - popularity
  - runtime
  - language-specific `title`, `overview`, `poster_path`, `original_title`, `original_language`

- `WatchlistEntity`
  - watchlist_id
  - user_id
  - name
  - description
  - cover_color
  - is_public
  - share_token
  - share_enabled
  - created_at
  - updated_at

- `WatchlistItemEntity`
  - watchlist_id
  - tmdb_id
  - media_type
  - title
  - poster_path
  - backdrop_path
  - overview
  - release_year
  - added_at
  - added_by
  - position (nullable, 1-based display rank; `NULL` falls back to `added_at` ordering so older clients are unaffected)

- `PostEntity` can serve as the media master record for TMDB-normalized movie or TV content.
- The watchlist item structure is already consistent with the frontend model in the Compose demo: `tmdbId`, `mediaType`, `title`, `posterPath`, `backdropPath`, and `releaseYear`.

## Pipeline Stages

### 1. Reddit ingestion

Create a `RedditIngestService` service.

Responsibilities:

- Pull public Reddit posts from movie or TV subreddits using the Reddit API.
- Store raw post JSON and metadata in a `reddit_posts` source table.
- Filter for list-style posts.
- Keep a subreddit, title, body, score, comment count, URL, post id, and created timestamp.

Suggested source tables:

- `reddit_posts`
  - reddit_post_id
  - subreddit
  - title
  - body
  - url
  - score
  - num_comments
  - created_at
  - list_confidence

### 2. Reddit list parsing

Create a `RedditListParserService`.

Responsibilities:

- Identify list posts.
- Parse the post body/title/comment body into ordered title candidates.
- Strip filler context and noise.
- Return ordered list entries with `rank`, `raw_text`, and `title_candidate`.

Rules:

- Ignore non-entity lines.
- Detect numbered items and bullet items.
- Keep only movie/TV title lines.
- Track confidence for each parse.

Suggested source table:

- `reddit_list_items`
  - reddit_post_id
  - rank
  - raw_text
  - title_candidate
  - parsed_media_type
  - confidence

### 3. TMDB title normalization

Create a `TmdbMediaResolverService`.

Responsibilities:

- Resolve each parsed title candidate through TMDB search endpoints:
  - `search/movie`
  - `search/tv`
  - optional `search/multi` for ambiguous cases
- Return a normalized `tmdb_id`, `media_type`, `title`, `poster_path`, `backdrop_path`, `overview`, `release_year`, and confidence.
- Upsert the result into the media database.

Important note:

TMDB has no real multi-title batch search endpoint. The correct pattern is an internal backend resolver that receives a list of titles and loops through the TMDB search endpoints in sequence, then stores normalized media records.

Suggested service contract:

- `POST /api/media/resolve`
  - body: list of title strings and optional year context
  - response: resolved TMDB metadata and confidence

### 4. Media persistence

Create or extend a `MediaSyncService`.

Responsibilities:

- Insert/update the `PostEntity` row.
- Insert/update `PostLanguage` rows.
- Normalize duplicate title entries into one canonical record.
- Store metadata in a language-independent base table and language-specific metadata table.

Suggested table mapping:

- `posts` → base, language-independent media metadata
- `post_languages` → language-specific title, overview, and poster metadata

### 5. Watchlist generation

Create a `WatchlistCreationService`.

Responsibilities:

- Create a `WatchlistEntity` from the finalized Reddit list.
- Add `WatchlistItemEntity` entries in the list order.
- Attach metadata fields such as `tmdb_id`, `media_type`, `title`, `poster_path`, `backdrop_path`, `overview`, and `release_year`.

Suggested watchlist creation flow:

1. Create watchlist metadata row.
2. Resolve the watchlist items from the TMDB media table.
3. Insert watchlist items in rank order.
4. Publish if desired by setting `is_public`.

### 6. Asset generation

Create an `AssetGenerationService`.

Responsibilities:

- Generate social-ready image assets from the watchlist data.
- Use the existing card/story-generation design patterns from the marketing UI and the image generator.
- Prepare multi-image campaign assets for Instagram and TikTok.
- Prepare a single-image layout for Pinterest.

Platform-specific packaging:

- Instagram carousel/story: 1080×1080 or 1080×1350
- TikTok: 1080×1920 image-set / slideshow / generated video assets
- Pinterest: 1000×1500 or 2:3 image asset

Shareable post payload shape:

- `platform`
- `asset_type`
- `watchlist_id`
- `status`
- `file_path` or `file_url`
- `scheduled_at`

### 7. Scheduling and publishing

Create a `SocialPublishingService`.

Responsibilities:

- Push generated assets to a scheduler or social network routing layer.
- Reuse the Buffer-style route shape already visible in the client example:
  - `text`
  - `media[0]`
  - `link_url`
  - `scheduled_at`
  - `top`

Suggested asset status table:

- `generated_assets`
  - id
  - watchlist_id
  - platform
  - asset_type
  - template_id
  - file_path
  - is_published
  - scheduled_at
  - created_at

## End-to-End Execution Flow

1. Fetch Reddit post candidates.
2. Persist raw Reddit payload.
3. Parse list lines into ranked title candidates.
4. Resolve titles through TMDB search endpoints.
5. Upsert normalized media objects into the media tables.
6. Create a new `WatchlistEntity`.
7. Insert resolved media items into `WatchlistItemEntity` rows.
8. Generate social-ready image assets.
9. Save image metadata in the generated assets table.
10. Schedule and publish using Buffer-like social scheduling.

## REST API Surface

Recommended controller layout:

- `POST /api/reddit/import`
- `POST /api/reddit/list/analyze`
- `POST /api/media/resolve`
- `POST /api/media/resolve/batch`
- `POST /api/watchlists`
- `POST /api/watchlists/{watchlistId}/items/bulk`
- `POST /api/assets/generate`
- `POST /api/assets/schedule`

## Recommended Service Breakdown

- `RedditIngestService`
- `RedditListParserService`
- `TmdbMediaResolverService`
- `MediaSyncService`
- `WatchlistCreationService`
- `AssetGenerationService`
- `BufferSchedulerService`

## Production Constraints

- Use Reddit API first. Avoid scraping if possible.
- Add duplicate filtering and confidence scoring.
- Add review state for low-confidence TMDB matches.
- Enforce authentication and rate limiting, matching the existing REST API conventions.
- Keep a source chain from Reddit post → parsed title → TMDB id → watchlist item → asset.

## Implementation Priority

1. Ingest Reddit posts and save raw JSON.
2. Parse list posts into ranked item candidates.
3. Resolve candidate titles with TMDB search.
4. Add watchlist creation endpoints and `WatchlistItem Entity` writes.
5. Generate creative assets from the watchlist model.
6. Add social scheduling and publishing via the Buffer API route shape.

## Gaps & Required Specification

The plan above is structurally sound, but three assumptions do not hold against the
current code in this repo and the live REST API backend:

1. **There is no storage layer in this project.** The studio is wasmJs-only (browser);
   `App.kt` keeps search results, loaded details, and generated PNG bytes entirely in
   Compose `remember` state. "Local SQLite" has no runtime target, driver, or migration
   story defined.
2. **The backend `watchlist_items` table has no rank/order column.** A Reddit "top N"
   list is ordered, but the live API returns items ordered by `added_at DESC`
   (`WatchlistService` → `findByWatchlistIdOrderByAddedAtDesc`). Publishing a ranked
   list silently destroys its order.
3. **The "media master" flow does not exist in the backend.** The plan assumes tipping
   TMDB-normalized media into `PostEntity`, but the backend `posts` table is written
   only by its own TMDB sync pipeline and is unique on `(tmdb_id, type)`. There is no
   `/api/media/resolve` endpoint anywhere in the backend. Watchlist publishing already
   works without post rows because items are denormalized snapshots; the pipeline should
   not need to touch `posts` to publish.

### List storage quality — local lab store

- **Runtime / driver decision:** wasmJs SQLite (sql.js / sqlite-wasm with OPFS +
  IndexedDB persistence) vs. adding a JVM/desktop target vs. dropping SQLite for an
  OPFS/JSON document store. Persistence across browser sessions (survive reload) must be
  defined.
- **Schema specifics (the suggested tables are skeletal):**
  - Unique keys + upsert semantics per table: `reddit_posts` (reddit_post_id), parsed
    items, media records. Define what happens on re-ingesting the same Reddit post.
  - The promised "review state for low-confidence TMDB matches" has no column. Add
    `review_state` and `resolution_confidence` to the parse/media tables.
  - Missing FK relationships and indexes across
    `reddit_posts` → `reddit_list_items` → media → watchlist → assets.
- **Provenance / source chain:** the plan promises "Reddit post → parsed title → TMDB
  id → watchlist item → asset" but no table links a generated watchlist item back to its
  Reddit source. Carry `source_reddit_post_id` / `source_item_id` and `rank` through.
- **List identity & versioning:** re-running the pipeline on the same post — new
  watchlist or update-in-place? Same for duplicate titles across lists and dedup across
  `tmdb_id` + `media_type`.
- **Language choice:** local `posts` / `post_languages` replica vs. a single-language
  (en) denormalized snapshot; define whether vote/popularity refresh policy matters for
  the local copy.
- **`generated_assets`:** where bytes live (browser has no filesystem), `template_id` is
  undefined, and there is no status state machine or invalidation when a source list
  changes.

### Integration into the app backend

- **Ordering — DONE:** nullable `position` column (`docs/add_watchlist_item_position.sql`),
  optional `position` in `AddWatchlistItemRequest` / `WatchlistMediaItemDto`, items sort
  by position first then `added_at DESC` for legacy rows. Explicit positions shift
  existing rows to make room; absent positions append past the current max. Clients that
  never send `position` are unaffected.
- **Provenance on published items:** add optional `source_type` / `source_url` /
  `source_rank` / resolution-confidence columns to keep the source chain on published
  lists (or a separate mapping table).
- **Media resolution:** specify whether `/api/media/resolve` reads from the existing
  `posts` tables (reusing the backend's `getPostsByTmdbKeys`) or calls TMDB live — plus
  auth, throttling, and batch size.
- **Atomic bulk publish:** `POST /api/watchlists/{id}/items/bulk` merges N items as N
  "interactions" rate hits and aborts the whole call on the first duplicate. Either add
  skip-on-duplicate semantics or a new atomic `POST /api/watchlists` create-with-items
  (`CreateWatchlistRequest` today has no items → two round-trips to publish).
- **Service identity:** every watchlist endpoint requires a JWT user via
  `SecureBaseController`. Define a machine/service account (long-lived token), which
  `userId` owns published lists, and its rate-limit budget.
- **Publish sequencing:** the current studio has no publish flow — only read/search.
  Define create → add items → `isPublic=true` → `/share` deep link → Buffer
  `link_url`. (Buffer scheduling itself is already implemented.)
- **Model drift in this document:** the "System Model" lists `backdrop_path` on
  `PostEntity`, but the live `posts` table has none (backdrop lives only on
  `watchlist_items`); `release_date` is a String and `genre_ids` a CSV string. Correct
  the model or state explicitly that those fields exist only in the local store.

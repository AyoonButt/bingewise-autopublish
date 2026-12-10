# Watchlist Content Pipeline Plan

## Boundary between the two projects

There are two distinct implementations in this architecture:

1. The local workspace project at `/home/ayoon-butt/projects/marketing-studio`
   - This is the creative / marketing / story-card rendering project.
   - It can own an isolated local SQLite database for content sourcing (Lemmy + TMDB), title parsing, list creation, asset generation, and preview workflows.
   - It produces watchlists and social creative assets for campaign and content generation.
   - It should not need to depend on the live production backend during the marketing pipeline.

2. The separate live REST API backend at `/home/ayoon-butt/projects/REST-API`
   - This is the canonical backend service serving the live application.
   - It already contains the `PostEntity`, `PostLanguage`, `WatchlistEntity`, and `WatchlistItemEntity` entities and the `/api/watchlists` and `/api/posts` controller structure.
   - It is the data authority for persistent media and production watchlist records.

For this plan, the local marketing project should operate as an isolated content-lab: it owns its own SQLite database, stores source content, parsed ideas, generated watchlists, and generated creative assets, and then optionally sends a publish-ready watchlist to the live REST API for a real app watchlist record and a deep-linkable public list.

This approach decouples the marketing content creation pipeline from production data changes while still preserving the option to make the resulting watchlist visible inside the real app.

## Core design decision

Do not force the content pipeline or local asset generation into the live REST API backend. Instead:

- Build the sourcing (Lemmy + TMDB), parsing, title normalization, list construction, and asset rendering entirely inside this isolated project.
- Store everything in the local SQLite database.
- Provide an optional `export/publish` step that pushes a fully curated watchlist into the live REST API if the team wants the watchlist to exist in the real app.
- When syncing to the live API, use the existing watchlist endpoints and the `WatchlistEntity` / `WatchlistItemEntity` structure.

This gives the project the freedom to experiment with themes, curation, image generation, and niche list creation without touching production data or the production backend.

## Goal

Build an isolated content intelligence pipeline inside the local marketing project that sources movie and TV list content from **Lemmy (human-curated list posts)** and **TMDB (vote-aggregate lists)**, turns the entries into normalized TMDB-backed media records, creates local watchlists in SQLite, generates social creative assets for Instagram, TikTok, and Pinterest, and optionally publishes a selected list into the live REST API application as a public or private watchlist with a deep-linkable watchlist URL.

## Content Sourcing Model

The studio uses a **two-signal source model** — two distinct textures of human signal, never a black-box model:

| Signal | Source | What it provides |
|--------|--------|------------------|
| **Editorial** | **Lemmy** list posts | A person wrote the list; upvotes rank it; comments carry the "why". Supports community-style curation, hidden-gems angles, "if you like X" phrasing. |
| **Vote-aggregate** | **TMDB** (Discover, collections, `similar`, `recommendations`, top/popular) | Thousands of real user votes → filter/sort-driven lists; always-available supply; fills any list to N frames. |

**Attribution is mandatory:**
- Lemmy content: post composition carries `source: {author} on {community}` + a permalink link. `lemmy_posts` stores `author`, `community`, `instance`, `permalink` for this (`project_schema_plan.md` §4.2).
- TMDB content: posts render "Powered by TMDB".
- Honor source deletions: if a Lemmy post is deleted, re-source or drop the derived attribution.

### Lemmy availability gate

A Lemmy post is **available** as a format's primary only when it clears all four checks —
any failure routes to the TMDB path:

1. **List heuristic:** `lemmy_posts.list_confidence ≥ 0.7` (the ingest classifier scored it
   as a list-style post). Start value; tunable per community.
2. **Review passed:** not `pending` / `rejected` — an operator, or the `auto` rule for
   high-confidence parses, approved it.
3. **Usable nucleus:** the parsed items yield what the format actually needs — list formats
   (`COUNTDOWN`, `THEME`) need ≥ 1 usable pick; anchor formats (`TRY_THESE`, `VERSUS`,
   `SPOTLIGHT`) need the post to carry the required anchor (a single `X`, an `X vs Y` pair,
   or a discussion naming the target title).
4. **Community sanity:** `score ≥ 1` and the post is not deleted.

The gate is **format-specific**: a 12-title countdown post is available for `COUNTDOWN`
but not for `TRY_THESE` unless it also states an anchor.

### Per-format sourcing

| post_format | primary source | secondary / fill | notes |
|---|---|---|---|
| `COUNTDOWN` | Lemmy top-N post passing the availability gate; else TMDB vote-sorted list | TMDB fills to `frame_count` | frame order = editorial or "most-voted" per `ordering_by`, never mixed silently |
| `TRY_THESE` | Lemmy "if you like X try Y" post (gate); else TMDB `similar`/`recommendations` | TMDB `similar` fills remaining frames | similarity framing, not a quality claim; seed = §"TRY_THESE seed resolution" |
| `SPOTLIGHT` | operator-confirmed pick — brief-named Lemmy post/discussion or Discover shortlist | TMDB metadata for the single pick | the "why" is qualitative → human confirmation required (§"SPOTLIGHT pick resolution") |
| `VERSUS` | Lemmy "X vs Y" debate post (gate); else two-seed TMDB comparison | none (the pair is the list) | comparison framing, not a verdict; seeds = §"VERSUS seed-pair resolution" |
| `THEME` | **Lemmy human list** (gate; has the underrated angle) | TMDB underrated *proxy* with numeric thresholds (§"THEME underrated-proxy spec") | can't be fully automated → operator confirms angle + list |
| `BUNDLE` | **TMDB Discover** (brief-owned genre/year/vote-floor filters) | TMDB collections (brief-named or ≥ 50% Discover membership); editorial flavor when gate passes | filter-native format; filters = fill rule #6 |

### `TRY_THESE` seed resolution

`TRY_THESE` has two sourcing cases — the distinction decides where the picks come from:

1. **List-carrying Lemmy post** (`"if you like X, try Y1…YN"`): `X` is the anchor; `Y1..YN`
   are parsed into `lemmy_list_items` and are the **nucleus**. TMDB `similar` only tops up
   the remaining frames to `frame_count`.
2. **Anchor-only post, or no suitable post:** the list comes from TMDB `similar`, seeded
   from an anchor title. The seed is chosen by **ordered precedence**:
   1. **Campaign brief** — operator pins the anchor (title or keyword) per post.
      Resolved once via TMDB `search/movie` / `search/tv`.
   2. **Previous campaign anchor** — reuse the last published post's `cover_title` for
      serial cohesion (e.g. a running "director's cut" series).
   3. **Proven-popular seed** — an anchor surfaced from TMDB top_rated/popular (high
      `vote_count`) as the floor; never a random title.

   **Validation gate:** the seed must resolve to a **single** `tmdb_id` at
   `review_state`-approved confidence. An ambiguous search (multi-match) is sent to
   review (`pending`/`rejected`) for operator confirmation rather than guessed. The seed
   (`title`, `tmdb_id`, `media_type`, `seed_origin` ∈ `brief | prev_campaign | proven`)
   is recorded in `watchlists.source_params` JSON and mirrored to
   `social_posts.cover_title` so the cover HERO renders the anchor truthfully.

### `VERSUS` seed-pair resolution

Same two cases as `TRY_THESE`, but a **pair** (cover = X vs Y side-by-side, 3 body frames):

1. **Debate-carrying Lemmy post** (`"X vs Y"`, `"X or Y"`): both titles are parsed from the
   post; they are the seeds. No TMDB fill is needed for the pair itself (extra frames only
   for the CTA/commentary frame).
2. **No debate post:** the pair resolves by the same ordered precedence as `TRY_THESE`,
   producing **two** seeds:
   1. **Campaign brief** — operator pins both anchors; each resolved via TMDB search.
   2. **Previous-anchor vs neighbor** — reuse the last published cover title paired with its
      top `similar` result ("versus its closest sibling" framing).
   3. **Proven pair** — two top_rated/popular titles within the same genre.

**Validation gate (same as `TRY_THESE`, per seed):** each seed resolves to a single
`tmdb_id` at approved confidence, or the pair goes to review. A degenerate pair (both seeds
→ the same `tmdb_id`) is rejected and rotates to the next candidate.

### `SPOTLIGHT` pick resolution

The single pick is **operator-confirmed by design** (the "why" is qualitative), but the
candidate is generated deterministically:

1. A Lemmy post/discussion the brief names, or
2. `TmdbContentSourceService` surfaces a **shortlist of 3** from Discover filtered by the
   brief's genre/mood, sorted by weighted rating with the `vote_count` gate; the operator
   confirms one (→ `review_state='approved'`).

The confirmed pick becomes `cover_title` + the single body frame + full metadata.

### `THEME` underrated-proxy spec

When no Lemmy list carries the angle, the TMDB proxy is **explicitly framed as a proxy** —
never as "best" or as "hidden gems" backed by authority:

- `vote_average ≥ 7.5` **and** `vote_count ≤ 500` **and** `popularity` in the **bottom
  quartile** of the current Discover page.
- Sort: **weighted rating desc** — `w = v/(v+m)·R + m/(v+m)·C` with `m ≈ 50` and
  `C` = global average vote (prevents a 12-vote 9.2 masquerading as consensus).
- **Human gate:** the operator must confirm the angle and the final list — `THEME` posts
  are never generated unattended.

### Fill rules

1. **Editorial-first:** use the Lemmy post's picks as the nucleus whenever a post passes the
   availability gate for the format/seed.
2. **Vote-aggregate fill:** top up to `frame_count` with TMDB-driven picks in the same theme.
   Reordering above editorial picks is **only allowed when no editorial nucleus exists** —
   a pure vote-aggregate list, where the label is automatically "most-voted" and
   `watchlists.ordering_by = 'vote-aggregate'`. Once any editorial nucleus is present, the
   order is editorial and never overridden (no "most-voted" escape hatch).
3. **Label the flavor honestly:** editorial nucleus → "curated by the community"
   (`ordering_by = 'editorial'`); pure TMDB list → "most-voted"
   (`ordering_by = 'vote-aggregate'`). The two are never presented as the same ordering
   authority.
4. **Guardrails:** rating chips require a minimum `vote_count` (weighted rating, no 12-vote
   9.2 masquerading as consensus); order from any algorithmic source is framed as a
   suggestion, never "best".
5. **TasteDive is out of scope:** the Lemmy+TMDB pair covers every format with no external
   similarity dependency; TMDB `similar`/`recommendations` is the sole similarity source.
6. **BUNDLE filters are brief-owned:** genre / year-range / vote-floor come from the campaign
   brief's theme; a collection qualifies as fill only via brief naming or **≥ 50% membership**
   of the Discover result set.

## Progress Status

Current state of the studio (`marketing-studio`) and the live backend (`REST-API`).

**Done**
- Backend ranked ordering: nullable `position` column (`docs/add_watchlist_item_position.sql`), ordered reads, explicit-position shifts, append-past-max for legacy rows.
- Media resolution path: no `/api/media/resolve` endpoint; the pipeline resolves TMDB internally and `WatchlistService` guarantees the canonical `posts`/`post_languages` row via `PostSyncService.getOrSyncPost` (en-US) before each item insert.
- Atomic publish surface: `POST /api/watchlists/publish` (create + ranked items + share deep link in one transaction) and `skipOnDuplicate` on `POST /api/watchlists/{id}/items/bulk` so a ranked batch never dies on the first duplicate.
- Studio publish flow: `WatchlistApi` gains `login()` + `publishWatchlist()`; `App.kt` auto-logins with the sample account, publishes the loaded watchlist with ranked `position`s (client-side dedupe by `(tmdbId, mediaType)`), and feeds the returned deep link into the Buffer `link_url`.
- Model alignment: studio `WatchlistModels.kt` mirrors the live backend `WatchlistDto` / `WatchlistMediaItemDto` / `WatchlistDetailDto` / `WatchlistCollaboratorDto`; this plan's System Model matches `PostEntity` / `PostLanguage` as deployed (`project_schema_plan.md` §3).
- Buffer scheduling implemented (profiles + `updates/create.json` with `media[0]`, `link_url`, `scheduled_at`).
- Post-format model (design): six editorial formats (`countdown|try_these|spotlight|versus|theme|bundle`) × swiper skeleton (cover → HERO body → CTA) × per-variant frame defaults, plus per-format data-display rules (ordering-signal rule, density table) and a variant capability matrix — `post_formats_design.md`; schema tracks type via `social_posts.post_format` and lengths via `frame_count` / per-frame `generated_assets` rows (§4.2).
- Content sourcing model (design): Lemmy (editorial) + TMDB (vote-aggregate) two-signal sourcing with per-format source mapping, a Lemmy availability gate, and fill rules (this section); schema tracks source via `lemmy_posts` / `lemmy_list_items` and `watchlists.source_kind` / `source_params` (§4.2).

**Open / still planned**
- **Local persistence (the main gap):** no storage layer yet in the wasmJs studio. Driver **DECIDED** — wa-sqlite/sqlite-wasm over OPFS with IndexedDB fallback (schema, DDL in `project_schema_plan.md` §4). Build work remains, no spec gap.
- Provenance on published items — **DECIDED local-only:** the `source_*` chain
  (`source_post_id`, `source_item_id`, `rank`, `resolution_confidence`) lives
  only in the local lab store; backend rows keep `(watchlist_id, tmdb_id, media_type,
  position)` for re-identification, reached through local `watchlists.published_backend_id`
  (`project_schema_plan.md` §8). Caveat: mapping is only recoverable while browser
  storage survives.
- Service identity — **DECIDED:** publishing runs as the demo **`sample` account**
  (`sample` / `B@rca2131fcb`); `service-login` tokens remain unused. **No production
  deployment is planned** — dev/demo only (`BINGEWISE_API_BASE = ""`).

**Working path today:** `POST /api/auth/login` (sample account) → `POST /api/watchlists/publish` → Buffer `updates/create.json` with `link_url` = publish `deepLink`.

## System Model

The live application backend should align with the data model already visible in the REST API repo and the frontend model examples:

- `PostEntity` / `PostLanguage`
  - Base, language-independent (`posts`, unique on `(tmdb_id, type)`):
    - tmdb_id, type
    - release_date — stored as a String (no date type)
    - poster_path — deprecated on `posts`; use `post_languages.poster_path`
    - genre_ids — CSV string
    - vote_average, vote_count, popularity
    - runtime — nullable
    - video_key — language-independent (mirrored per-language too)
    - post_like_count, trailer_like_count
    - no `backdrop_path` — that field lives only on `watchlist_items`
  - Language-specific (`post_languages`, keyed on `(post_id, language_code)`):
    - title (NOT NULL), overview (NOT NULL)
    - original_title, original_language
    - poster_path, content_rating, video_key, trailer_language
    - created_at, updated_at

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

### 1. Content sourcing (Lemmy + TMDB)

Create a `LemmyIngestService` and a `TmdbContentSourceService`.

`LemmyIngestService` responsibilities:

- Pull public list posts from movie/TV communities across instances (e.g. `!movies@lemmy.world`, `!film@lemmy.world`, `!truemovies@lemmy.world`) using the public Lemmy API (no approval gate, open API).
- Store raw post JSON and metadata in a `lemmy_posts` source table.
- Keep instance, community, author, permalink, title, body, score (upvotes), comment count, URL, post id, and created timestamp — **author + permalink are required for attribution**.
- Filter for list-style posts (post-level `list_confidence ≥ 0.7`).

`TmdbContentSourceService` responsibilities:

- Generate vote-aggregate lists from TMDB: `Discover` (genre/year/vote-count filters), collections, `similar` / `recommendations`, `top_rated`, `popular`.
- These are the always-available supply and the fill source for short Lemmy lists (see Content Sourcing Model).
- Record the query as `source_params` JSON on the created watchlist.
- Similarity suggestions for `TRY_THESE` / `VERSUS` come from this service (`similar` / `recommendations`) — the sole similarity source.

Suggested source tables:

- `lemmy_posts`
  - id, instance, lemmy_post_id, author, community, permalink
  - title, body, url, score, num_comments, created_utc, list_confidence, fetched_at, raw_json
- `lemmy_list_items`
  - lemmy_post_id, rank, raw_text, title_candidate, parsed_media_type, confidence

### 2. List parsing

Create a `LemmyListParserService`.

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

- `lemmy_list_items`
  - lemmy_post_id
  - rank
  - raw_text
  - title_candidate
  - parsed_media_type
  - confidence
  - review_state

### 3. TMDB title normalization

Create a `TmdbMediaResolverService`.

Responsibilities:

- Resolve each parsed title candidate through TMDB `search/movie` / `search/tv` (optional
  `search/multi` for ambiguous cases). This is an **internal lookup in the marketing
  pipeline** — TMDB is called directly from this project; a backend `/api/media/resolve`
  endpoint is intentionally **not** added.
- Return a normalized `tmdb_id`, `media_type`, `title`, `poster_path`, `backdrop_path`, `overview`, `release_year`, and confidence.
- Pass the resolved metadata through as the `AddWatchlistItemRequest` payload; the backend
  ensures the canonical `post` row exists from TMDB (see stage 4).

Important note:

TMDB has no real multi-title batch search endpoint. The correct pattern is an internal
resolver that receives a list of titles and loops through the TMDB search endpoints in
sequence, then stores normalized media records locally. No backend endpoint is needed for
this — batch resolution happens inside the marketing project.

### 4. Media persistence

The marketing project does not upsert `PostEntity` rows itself. Instead, the live backend
guarantees the canonical post when a watchlist item is added:

- `WatchlistService.addItemToEntity` calls the existing `PostSyncService.getOrSyncPost(tmdbId, mediaType, "en-US")`
  — the same ensure-or-sync path the notification services already use.
- `getOrSyncPost` looks up by `(tmdb_id, type)`; if missing it fetches TMDB full details,
  builds a complete `PostDto`, inserts via the batch processor (persisting `runtime`,
  `content_rating`, `poster_path`, `video_key`), and backfills the `en-US`
  `post_languages` row when it is absent.
- The marketing pipeline "only adds watchlist items" (`POST /api/watchlists/{id}/items` or
  `/items/bulk`); it never calls `/api/posts`. Post existence is ensured server-side,
  cheap for titles that already exist (DB lookup only), with a TMDB detail call only for
  missing posts — best-effort so transient TMDB failures never block adding an item.

Suggested table mapping (backend, unchanged):

- `posts` → base, language-independent media metadata
- `post_languages` → language-specific title, overview, and poster metadata

### 5. Watchlist generation

Create a `WatchlistCreationService`.

Responsibilities:

- Create a `WatchlistEntity` from the finalized source list (Lemmy post or TMDB-generated).
- Add `WatchlistItemEntity` entries in the list order.
- Attach metadata fields such as `tmdb_id`, `media_type`, `title`, `poster_path`, `backdrop_path`, `overview`, and `release_year`.
- Stamp provenance on the local watchlist: `source_kind` (`lemmy | tmdb | manual`) and `source_params` (permalink/author/community for Lemmy; endpoint+query/filters for TMDB).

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

- `platform`, `post_format`, `frame_index`, `card_role`
- `watchlist_id` + `social_posts.post_id`
- `status`, `file_url` / OPFS `bytes_key`
- `scheduled_at`

Six post formats (`countdown | try_these | spotlight | versus | theme | bundle`) and
the cover→length rules are defined in `post_formats_design.md`; the `social_posts`
/ `generated_assets` DDL in `project_schema_plan.md` §4.2.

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

Asset table is superseded by `project_schema_plan.md` §4.2: `generated_assets` is now
frame-level (`post_id`, `frame_index`, `card_role`, `template_id`) under a
`social_posts` run that carries `post_format`, `cover_variant`, and `frame_count`.

## Open-source tool inventory

What exists to build off, and exactly how each piece plugs into the stages above.
Nothing off-the-shelf does "Lemmy list post → ranked watchlist → TMDB" end-to-end, so
these are building blocks — a provider layer, a community seed list, and two reference
algorithms. Licensing note: AGPL/GPL licenses are fine to build off internally. **No
production deployment is planned for this pipeline** (dev/demo run against
`BINGEWISE_API_BASE = ""`), so hosted-service license exposure is explicitly out of scope.

### Stage 1 (sourcing) — Lemmy client layer

| tool | license | use in pipeline |
|---|---|---|
| `db0/pythorhead` (Python) | AGPL | **Primary ingest path.** Statically-typed `/api/v3` client; `post.list(community, sort, page)` feeds `LemmyIngestService`. Polls movie/TV communities with `sort=Top` over a rolling window, drops raw `post_view` JSON into `lemmy_posts.raw_json`. Lives in a **Python sidecar** (container/JVM host), not the wasmJs browser — public instances rate-limit and the browser would lose the crawl. |
| `bqv/lemmy_crawler` (Rust) + `LemmyNet/lemmy-stats-crawler` | AGPL | **Optional multi-instance crawler skeleton.** Only if single-instance polling is too shallow; `lemmy_crawler` already walks instance federation. Overkill for v1 — pythorhead on a fixed community set is enough. |
| `lemmy-js-client` (official, auto-generated from Lemmy source) / `MV-GH/LemmyBackwardsCompatibleAPI` (Kotlin MPP) | GPL / AGPL | **In-app / browser path.** If a future stage must read Lemmy from the client (wasmJs), call `/api/v3` directly with Ktor and copy `lemmy-js-client`'s type map; or use the KMP client, which softens Lemmy's API **version drift** (universal types + feature-check helpers). |

`pythorhead`'s response types map 1:1 onto the `lemmy_posts` DDL
(`post.id / name / body / url`, `creator`, `community`, `counts.score`,
`counts.comments`, `published` → `created_utc`, `instance`) — no schema reshaping
needed at ingest.

### Stage 1 (sourcing) — community discovery

| tool | license | use in pipeline |
|---|---|---|
| `tgxn/lemmy-explorer` → **lemmyverse.net data dumps** (`data.lemmyverse.net`) | MIT (data free) | **Seeds the community list.** Nightly JSON of all fediverse communities (users/post counts). Used offline in a `kv_meta`-cached table to pick movie/TV communities per instance (e.g. `!movies@lemmy.world`, `!film@lemmy.world`, `!truemovies@…`) instead of hand-curating or crawling every instance. Refreshed weekly, not a runtime dependency. |

### Stage 2 (parsing) — title mining & ranking reference

| tool | license | use in pipeline |
|---|---|---|
| `lolek27/reddit-movie-buff-recsys` | example (verify license before reuse) | **Algorithm reference for `LemmyListParserService`.** It crawls request+answer threads, extracts titles, then ranks each pick by **comment upvote score + repetition count** before fuzzy-matching against a title index. Port the weighting to Lemmy: title from post `body` + top-level comments, weight = `counts.score` combined with repeat frequency across comments → `lemmy_list_items.confidence`. This is Reddit-side but the signal logic transfers; never vendor the Reddit crawler itself. |

### Stage 3 (TMDB normalization) — underrated-proxy scoring reference

| tool | license | use in pipeline |
|---|---|---|
| `steffenbb/WatchBuddy` | GPL | **THEME proxy formula reference for `TmdbContentSourceService`.** Implements the exact "hidden gems" pattern we specced: `obscurity_score` = high rating + low popularity with **`vote_count` log-scaling** — validated precedent for `project_schema_plan.md` §9's `vote_average ≥ 7.5 / vote_count ≤ 500 / bottom-quartile popularity` proxy. |

### Pilot / validation only

| tool | use |
|---|---|
| Apify "Lemmy Scraper" actors (`opendata-labs/lemmy-scraper`, etc.) | Hosted `/api/v3` scrapers (community/search/comment modes, no login, JSON/CSV). Use **once** to sanity-check community coverage and expected per-community post volume before committing the pythorhead sidecar. Pay-per-result; not part of the pipeline. |

### Provider-agnostic note

`LemmyIngestService` exposes one interface (`listCommunityPosts`, `getPost`,
`listComments`) so the Python/pythorhead sidecar and a future in-app Ktor path are
swappable without touching parsing, media resolution, or watchlist generation.

## End-to-End Execution Flow

1. Source content: fetch Lemmy list-post candidates and/or generate TMDB vote-aggregate lists.
2. Persist raw Lemmy payload (with attribution fields) / TMDB source params.
3. Parse Lemmy list lines into ranked title candidates (skip for TMDB-generated lists).
4. Resolve titles through TMDB search endpoints (internal to the marketing project).
5. `POST /api/watchlists` — create the watchlist.
6. `POST /api/watchlists/{watchlistId}/items/bulk` — add resolved items in rank (position)
   order; the backend runs `PostSyncService.getOrSyncPost` per item to guarantee the
   canonical post row exists.
7. Mark the list public and grab the share deep link (`/api/watchlists/{id}/share`).
8. Generate social-ready image assets.
9. Save image metadata in the generated assets table.
10. Schedule and publish using Buffer-like social scheduling.

## REST API Surface

Recommended controller layout (only the watchlist publish surface is backend REST;
Lemmy/TMDB ingest, parse, resolve, and assets run inside the marketing project):

- `POST /api/watchlists`
- `POST /api/watchlists/{watchlistId}/items`
- `POST /api/watchlists/{watchlistId}/items/bulk`
- `POST /api/watchlists/{watchlistId}/share` (deep link for the public list)

Not part of the backend surface — internal to the marketing project:
- Lemmy ingestion (`/api/lemmy/import`, `/api/lemmy/list/analyze`)
- TMDB content sourcing (`/api/tmdb/source/discover`, `/api/tmdb/source/similar`)
- TMDB resolution (`/api/media/resolve`, `/api/media/resolve/batch`)
- Asset generation / scheduling (`/api/assets/generate`, `/api/assets/schedule`)

## Recommended Service Breakdown

Marketing project (local):
- `LemmyIngestService` (human-editorial sourcing + attribution)
- `TmdbContentSourceService` (vote-aggregate sourcing + fill)
- `LemmyListParserService`
- `TmdbMediaResolverService` (internal TMDB lookup — no backend endpoint)
- `WatchlistCreationService` (builds + POSTs the watchlist and items)
- `AssetGenerationService`
- `BufferSchedulerService`

Backend (existing, reused):
- `PostSyncService` (`getOrSyncPost`) — ensures the canonical post exists during item add
- `WatchlistService` — creates the watchlist and adds items (with `position`)

## Production Constraints

- Use the Lemmy API (open, no approval gate). Use TMDB's official API. No scraping.
- Enforce attribution: Lemmy posts render `source: {author} on {community}` + permalink link; TMDB content renders "Powered by TMDB". Honor source deletions.
- Add duplicate filtering and confidence scoring.
- Add review state for low-confidence TMDB matches.
- Enforce authentication and rate limiting (TMDB 50 req/s, Lemmy instance limits), matching the existing REST API conventions.
- Keep a source chain from source post → parsed title → TMDB id → watchlist item → asset.
- Never mix ordering authorities: editorial (Lemmy) and vote-aggregate (TMDB) lists are labeled distinctly.

## Implementation Priority

Status: `done` items shipped; `open` items are the remaining work (schema in `project_schema_plan.md`).

1. Ingest content: Lemmy posts (with attribution) + TMDB vote-aggregate sourcing. — **open** (needs Domain B store)
2. Parse Lemmy list posts into ranked item candidates. — **open** (needs Domain B store)
3. Resolve candidate titles with TMDB search. — **open** (needs Domain B store)
4. Add watchlist creation endpoints and `WatchlistItemEntity` writes. — **done** (`POST /api/watchlists/publish`, `items/bulk` + `skipOnDuplicate`)
5. Generate creative assets from the watchlist model. — **done** (Skia story-card renderer; asset *persistence* open)
6. Add social scheduling and publishing via the Buffer API route shape. — **done** (`BufferApi`; publish deep link wired as `link_url`)

## Gaps & Required Specification

The plan below was written against the earlier code. Current status per gap:

1. **No storage layer in this project — OPEN (main gap, spec complete).** The studio is
   wasmJs-only (browser); `App.kt` keeps search results, loaded details, and generated PNG
   bytes entirely in Compose `remember` state. Target schema and DDL live in
   `project_schema_plan.md` §4; driver **DECIDED** (wa-sqlite/sqlite-wasm over OPFS with
   IndexedDB fallback). Remaining work is implementation, not spec.
2. **Backend `watchlist_items` rank/order — DONE.** The nullable `position` column
   ships; reads order by `COALESCE(position, max)` then `added_at DESC`; explicit
   inserts shift slots (`docs/add_watchlist_item_position.sql`).
3. **"Media master" flow — DONE.** No `/api/media/resolve` endpoint. The pipeline
   resolves TMDB internally (per title, via `search/movie` / `search/tv`) and sends the
   resolved metadata inside `AddWatchlistItemRequest`; `WatchlistService` guarantees the
   canonical post via `PostSyncService.getOrSyncPost` (en-US) before adding each item,
   so detail pages / notifications always resolve.

### List storage quality — local lab store

The target schema (DDL, keys, provenance, versioning) is specified in
`project_schema_plan.md` §4. Open items that remain decisions rather than drift:

- **Runtime / driver decision — DECIDED:** wa-sqlite / sqlite-wasm over OPFS (IndexedDB
  fallback keyed in `kv_meta`), no JVM/desktop target. Persistence across browser sessions
  survives reload. **No production deployment is planned** — dev/demo only.
- **Asset refresh / invalidation — DECIDED:** assets are snapshots taken at publish time;
  a changed source list only re-renders a `social_posts` run that is still `draft`
  (delete its `generated_assets` rows and re-render); scheduled/published posts are never
  touched.
- **Resolver + review thresholds — DECIDED:** exact `title + year` match or top-`/search`
  hit with normalized match ≥ 0.85 (movie) / 0.80 (tv) → `review_state = 'auto'`; everything
  else lands in the operator review panel (`pending`) and must be approved/rejected before a
  watchlist is generated. SPOTLIGHT/THEME require operator confirm regardless.
- **`list_confidence` — DECIDED:** `min(1, list_marker + structure + upvote)` with gate
  ≥ 0.7 (see §"Lemmy availability gate" and `project_schema_plan.md` §9).
- **Community seed — DECIDED:** hand-curated starter set
  (`!movies@lemmy.world`, `!film@lemmy.world`, `!truemovies@lemmy.world`), refreshed from
  the weekly lemmyverse dump into `kv_meta.community.seed.*`.
- **Schema specifics (the suggested tables are skeletal):**
  - Unique keys + upsert semantics per table: `lemmy_posts` (instance + lemmy_post_id),
    parsed items, media records. Define what happens on re-ingesting the same Lemmy post.
  - **DECIDED:** `review_state` / `resolution_confidence` live on `lemmy_list_items` and
    `media` (§4.2). What remains missing is the operator review **UI/flow** (confirm /
    reject screens), not the schema.
  - Missing FK relationships and indexes across
    `lemmy_posts` → `lemmy_list_items` → media → watchlist → assets.
- **Provenance / source chain — DECIDED:** the chain is wired in §4.2 —
  `watchlists.source_kind` / `source_post_id` / `source_params`, `watchlist_items.source_item_id`,
  `media.source_item_id`. Remaining work is the review UX and surfacing the
  `ordering_by` label on the published post.
- **List identity & versioning:** re-running the pipeline on the same post — new
  watchlist or update-in-place? Same for duplicate titles across lists and dedup across
  `tmdb_id` + `media_type`.
- **Language choice:** local `posts` / `post_languages` replica vs. a single-language
  (en) denormalized snapshot; define whether vote/popularity refresh policy matters for
  the local copy.
- **`generated_assets`:** where bytes live (browser has no filesystem), `template_id` is
  defined, and there is no status state machine or invalidation when a source list
  changes.

### Integration into the app backend

- **Ordering — DONE:** nullable `position` column (`docs/add_watchlist_item_position.sql`),
  optional `position` in `AddWatchlistItemRequest` / `WatchlistMediaItemDto`, items sort
  by position first then `added_at DESC` for legacy rows. Explicit positions shift
  existing rows to make room; absent positions append past the current max. Clients that
  never send `position` are unaffected.
- **Provenance on published items — DECIDED local-only:** the source chain stays in
  the local lab store; no `source_*` columns on the backend. Backend items are
  re-identified via `(watchlist_id, tmdb_id, media_type, position)` mapped through
  local `watchlists.published_backend_id` (`project_schema_plan.md` §8).
- **Media resolution — DONE:** no backend `/api/media/resolve` endpoint. The pipeline
  calls TMDB `search/movie` / `search/tv` directly for each parsed title and sends the
  resolved metadata inside `AddWatchlistItemRequest`; the backend guarantees the
  canonical `posts`/`post_languages` row through `PostSyncService.getOrSyncPost` when
  items are added.
- **Atomic bulk publish — DONE:** `POST /api/watchlists/publish` creates the
  watchlist, adds ranked items (positions auto-assigned in payload order) and mints the
  share deep link in one transaction, returning
  `{ watchlist, addedItems, skippedItems, deepLink }`. `POST /api/watchlists/{id}/items/bulk`
  gained `skipOnDuplicate` for editing existing lists without abort-on-first-duplicate.
- **Service identity — DECIDED:** publishing runs as the demo **`sample` account**
  (username/password stored in `kv_meta` `auth.sample.*`); `service-login` tokens stay
  unused. **No production deployment is planned** for this pipeline.
- **Publish sequencing — DONE:** the studio now has the full flow: `App.kt`
  auto-logins via `/api/auth/login`, publishes the loaded watchlist through
  `/api/watchlists/publish` (ranked `position`s, client-side dedupe), and auto-fills
  the Buffer `link_url`/caption with the returned deep link.
- **Model drift — DONE:** the "System Model" above now matches the live schema.
  `posts` has no `backdrop_path` (backdrops live only on `watchlist_items`),
  `release_date` is a String, `genre_ids` is a CSV string, and `poster_path` on
  `posts` is deprecated in favor of `post_languages.poster_path`. Richer
  normalized fields (typed dates/genres, backdrops, and source provenance) exist
  only in the local lab store, never on the published backend rows.
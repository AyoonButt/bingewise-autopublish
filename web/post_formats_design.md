# Post Formats & Variant Design

Display and variant design for the social post formats — the swiper skeleton, the six
`PostFormat`s, per-`StoryCardVariant` frame defaults, reference specs, data-display
rules, the renderer capability matrix, and per-post-type improvements.

Scope: **display and rendering decisions only.** Schema tracking (resolved values on
`social_posts.post_format / cover_variant / frame_count / copy_lines`, per-frame
`generated_assets`) lives in `project_schema_plan.md` §7 and the DDL in §4.2. Sourcing /
seed / fill decisions live in `watchlist_pipeline_plan.md`.

## 1. Rendering / config model (implemented)

- `PlatformPreset`: Pinterest 1000×1500, Instagram 1080×1350, TikTok 1080×1920.
- `StoryCardVariant`: 11 Skia layouts mirrored from the app's `WatchlistStoryCard`.
- `shared/domain/model/WatchlistModels.kt`: deliberately minimal stand-ins for the
  vendored card composable (kept byte-identical to the owning app).
- `mkt/graphics/*`: Skia layout specs (`PolaroidSpec`, `PxBox`, `FanPose`,
  `FilmStripMetrics`, ...) — rendering internals, not data schema.

## 2. The swiper skeleton

Every post follows the same skeleton: **cover (frame 0) → HERO × N body frames → optional CTA frame**.

- **Cover (frame 0):** a composition card. Default: any `StoryCardVariant` **except**
  `HERO`. **Exception:** `HERO` is allowed as the cover when the post is anchor- or
  spotlight-led (formats `TRY_THESE` and `SPOTLIGHT`).
- **Body (frames 1..N):** one `HERO` frame per pick — full-bleed poster, gradient
  scrim, title + one-line hook, swipe counter; rank badge per `badge_mode`.
- **CTA (frame N+1, optional):** splash, watchlist name, deep-link button.

**Length rule:** `frame_count = clamp(min(coverVariant.defaultFrameCount, itemCount),
format.minFrames, format.maxFrames)`. The cover implies the length; it never exceeds
the list. Frames are stored row-per-frame in `generated_assets`
(`project_schema_plan.md` §7).

## 3. `PostFormat` — six editorial types (code enum)

`post_format` is a deliberate **code enum**, never a DB table — like `PlatformPreset`;
`social_posts.post_format` stores only the resolved type string.

| post_format | intent | best cover family | badge_mode | needs_cta | frames |
|---|---|---|---|---|---|
| `COUNTDOWN` | "Top-N" — rank is the message | FILM_STRIP (~5–7), COLLAGE (~4–6), STREAMING_UI (~5–8) | rank | yes | 4–9 |
| `TRY_THESE` | "If you like X, try Y" — anchor-led | HERO (anchor) — cover exception; else STREAMING_UI / MARQUEE_LIGHTBOX | none | yes | 4–7 |
| `SPOTLIGHT` | one pick per post, deeper why | HERO (single) — cover exception; else VHS_RETRO / MARQUEE_LIGHTBOX-1 | none | yes | 1–2 |
| `VERSUS` | two picks compared | EDITORIAL_SPREAD (2-page), MARQUEE_LIGHTBOX-2 | labels | yes | 3 |
| `THEME` | hidden-gems batch, no order value | POLAROID_SCATTER, FAN, RED_CARPET_GALLERY | none | no | 4–6 |
| `BUNDLE` | genre / decade / franchise / awards | EDITORIAL_SPREAD (masthead), PODIUM_3D (awards), RED_CARPET_GALLERY | small | no | 4–6 |

`badge_mode`: `rank` (loud #1→#N) for countdown; `small` for bundles; `labels` for
versus side A/B labels; `none` hides order value on theme/try-these.

## 4. Cover variant → default frame counts

These catalogs are deliberate **code enums**, not DB tables — like `PlatformPreset`.
The DB stores only the resolved result (`social_posts.frame_count`, `cover_variant`,
`post_format`), never the rules themselves.

| variant | default body frames (as cover) | cover-capable |
|---|---|---|
| COLLAGE | 4–6 | yes |
| HERO | 1 | anchor/spotlight only |
| FAN | 5 | yes |
| MARQUEE_LIGHTBOX | 6–8 | yes |
| RED_CARPET_GALLERY | 6 | yes |
| EDITORIAL_SPREAD | 2–4 | yes |
| POLAROID_SCATTER | 4–6 | yes |
| PODIUM_3D | 3 | yes |
| VHS_RETRO | 4–6 | yes |
| FILM_STRIP | 5–7 | yes |
| STREAMING_UI | 5–8 | yes |

## 5. Reference spec — `TRY_THESE` ("Loved Inception? Try these 7.")

Concrete frame-by-frame contract for the anchor-led format.

**Frame 0 — cover (`HERO`, anchor):**
- `eyebrow`: `WATCHLIST · {genre_tag}`
- `headline`: `Loved {anchor}? Try these {N}.`
- `subhead`: `{mood tagline}`
- art: full-bleed anchor poster + gradient scrim

**Frames 1..N — body (`HERO` × N, one pick each):**
- content: `watchlist_items[frame-1]` → title, poster, backdrop, overview
- `hooks[frame]`: one-line "why you'll like it" (hand-written, `copy_lines`)
- counter `{frame}/{N}` top-left
- title bottom-left; optional rank badge per `badge_mode`

**Frame N+1 — CTA (when `needs_cta`):**
- line: `{N} picks · {ranked|curated} · no spoilers`
- button: `Open the full watchlist` → `link_url` = publish `deepLink`

**`copy_lines` JSON stored on `social_posts`:**
```json
{
  "eyebrow": "WATCHLIST · SCI-FI HEISTS",
  "headline": "Loved Inception? Try these 7.",
  "subhead": "Dream architecture, one twist too many.",
  "hooks": ["Puzzle-box cousin of the dream-heist.", "...", "x7"],
  "cta": "Open the full watchlist"
}
```

**Buffer mapping:** `text` = caption (subhead + hooks), `media[0..N]` = frames in
order, `link_url` = deepLink. Pinterest publishes only `media[0]` (the cover) as a
single 2:3 pin.

## 6. Per-format data display specs

**The ordering-signal rule:** never render two competing ordering signals on the same
card. Rank shown ⇒ no per-item rating. No rank ⇒ rating is an allowed social-proof
anchor. Aggregate list-level stats (e.g. `8 picks · avg ★8.2`) never contradict a
single rank, so they may appear on cover or CTA.

`watchlists.ordering_by` is the source of truth for whether an order is presentable at
all: `editorial` lists may carry rank/order; `vote-aggregate` lists carry "most-voted"
order. A list never shows both authorities (`watchlist_pipeline_plan.md` fill rule #3).

| post_format | rank badge | per-item rating | year | runtime | extra allowed |
|---|---|---|---|---|---|
| `COUNTDOWN` | yes (rank) | no | yes | no | list-level avg on cover/CTA |
| `TRY_THESE` | none | cover (anchor) only | no | no | cover mood subline |
| `SPOTLIGHT` | none | yes | yes | yes | tagline |
| `VERSUS` | labels (A/B) | yes, side-by-side | yes | no | — |
| `THEME` | none | no | yes | no | — |
| `BUNDLE` | small | no | yes | yes | — |

Shared density limits:
- Body `HERO` frame: at most **two text elements + one chip** (hook line, title, and a
  single year/rating chip). Year is quiet metadata near the title, not a second chip.
- Data shown on cards is drawn from the existing `media` table
  (`vote_average`, `year`, `runtime`, `genre_ids`, …) — **no schema change**; TMDB
  watch providers stay off-card (regional + the deep-linked page already renders them).

## 7. Variant capability matrix (renderer capabilities per variant)

| variant | max text/cell | rating chip | year fit | best for | renderer improvements |
|---|---|---|---|---|---|
| HERO | 3 lines (hook, title, +1) | yes | yes | body frames, anchor/spotlight covers | lock template: rank badge + chip + hook positions |
| COLLAGE | 1 title | no | yes | COUNTDOWN / BUNDLE cover | cell title wrap; no chips |
| FAN | 1 title | no | yes | THEME cover | year slot; fan-of-N when N ≠ 5 |
| MARQUEE_LIGHTBOX | 2 lines | no | yes | TRY_THESE / COUNTDOWN cover | cell title wrap |
| RED_CARPET_GALLERY | 1 title + year | no | yes | BUNDLE / THEME cover | year slot per placard |
| EDITORIAL_SPREAD | 2 rich columns | yes (per column) | yes | VERSUS / BUNDLE cover | two-column scoring layout for VERSUS |
| POLAROID_SCATTER | 2 lines | small | yes | THEME cover | rating slot on caption line only |
| PODIUM_3D | 1 title + medal | no | yes | COUNTDOWN (#1–#3), BUNDLE awards | place medallions #1/#2/#3 |
| VHS_RETRO | 1 title (minimal) | no | no | SPOTLIGHT / THEME cover | keep minimal — data must not bury the gimmick |
| FILM_STRIP | 1 title | no | yes | COUNTDOWN cover | fixed 5/7 frames; extend strip for long lists |
| STREAMING_UI | 1 title + year | no | yes | TRY_THESE / COUNTDOWN cover | year fit in UI row |

`badge_mode` (from §3) decides what the "chip" slot carries per format: `rank`,
`labels`, or `none`; the rating chip is only allowed where the density table above
permits it.

## 8. Variant improvements by post type

What the renderer must change per format, grouped by the variants each format can use:

| post_format | cover improvements | body / CTA improvements |
|---|---|---|
| `COUNTDOWN` | FILM_STRIP: fixed 5/7 frames, per-frame rank numeral, extend strip for long lists; COLLAGE: cell count = N, rank-numeral overlay per cell, cell title wrap; STREAMING_UI: "N picks" edge badge + year fit | HERO: loud `#N` badge, rating slot suppressed; optional PODIUM_3D #1–#3 medallions on a top-3 callback; CTA shows list-level avg |
| `TRY_THESE` | HERO "cover mode": eyebrow + `Loved {anchor}? Try these {N}.` + subhead over seed poster + scrim; MARQUEE_LIGHTBOX: first-cell anchor emphasis | HERO: no rank; rating chip on anchor only; one-line hook slot per frame; CTA deep-link button |
| `SPOTLIGHT` | HERO single-frame portrait with an extra data zone (tagline, rating, runtime); VHS_RETRO: remain title-only, fit a year | single body frame + "add to watchlist" CTA; rating chip allowed |
| `VERSUS` | EDITORIAL_SPREAD: two-column scoring layout (rating + year side-by-side) + verdict zone; MARQUEE_LIGHTBOX 2-cell symmetric with A/B labels | HERO × 2 (one per contender) with VS divider, or a single comparison frame; CTA deep link |
| `THEME` | POLAROID_SCATTER: 2-line caption wrap, no rating on cover; FAN: fan-of-N when N ≠ 5, year slot, rank hidden; RED_CARPET_GALLERY: year-only placards | HERO: no rank, no rating; CTA optional |
| `BUNDLE` | EDITORIAL_SPREAD masthead header (genre/decade/awards title); PODIUM_3D gold/silver/bronze medals for award bundles; RED_CARPET_GALLERY small award/rank badge + year per placard | HERO: small award/rank badge, year + runtime; CTA optional |

**Cross-cutting implementation rule:** all `HERO` bodies share one parametrized slot
model — `{rankBadge, ratingChip, year, hook, title}` — rendered or suppressed per
format's `badge_mode` + §6 rules. That keeps it a single renderer with slot flags,
not six special cases. Overflow/truncation per variant follows the §7 capability
matrix (max text lines per cell).
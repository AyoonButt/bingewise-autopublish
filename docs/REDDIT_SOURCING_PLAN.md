# Reddit Sourcing — Implementation Plan

**Status (2026-12-10):** Phases 0–2 implemented. `shared/clients.AgentReachRedditApi`,
`slideshow/reddit_parser`, `MarketingPipeline.run_reddit_community/run_reddit_anchored`,
CLI `--mode reddit|reddit-anchored`, tests in `tests/test_reddit_sourcing.py`
(98-test suite green). Live Phase 1 smoke: 9/9 TMDB-resolved. Live anchored
smoke produced clean items after fixes; a repeat hit `UPSTREAM_BROKEN` and
degraded to a report warning (fail-soft verified) — Phase 3 reliability gate
stands. Notes: fixed a shared `lemmy_parser` case bug (≥4-word Title Case
titles were rejected); link-post top-comment lists ≥5 get a bounded confidence
floor (0.85); anchored candidate chosen by harvest yield, not just score.

**Decision:** integrate Reddit as an *additional, optional* list-sourcing mode in
the slideshow pipeline, in phases. Phase 1 covers self-post lists (OP body is
the list); Phase 2 covers anchored "movies like X" comment harvest. Reddit is
**not** wired into the scheduler/campaign unattended loop until CLI reliability
is proven — it stays operator/agent-triggered like `bluesky`/`tastedive` modes.

```
  agent-reach CLI ──▶ shared/clients.AgentReachRedditApi (subprocess, injectable)
  (reddit search/     │ normalized views
   read/subreddit)    ▼
                shared/models.RedditPostView / RedditCommentView
                                │
                                ▼
                slideshow/reddit_parser (thin shim over lemmy_parser)
                  split selftext | top-comments · points/subreddit parse
                                │ ParsedPick / AnchoredSuggestion
                                ▼
                slideshow/pipeline.MarketingPipeline
                  run_reddit_community()   (Phase 1, mirrors run_community)
                  run_reddit_anchored()    (Phase 2, mirrors run_anchored)
                                │ _resolve_and_build (unchanged)
                                ▼
                Watchlist(source_kind="reddit") → runs → engine queue
```

## Evidence base (verified 2026-12-10)

Live probe via agent-reach skill (reddit channel), public-web backend, no login:

```bash
agent-reach reddit search "best horror movies top 10 underrated" --limit 5
```

Returned `ok:true`, items `{title, url, author, published_at, text}`, and
contained all three archetypes this plan addresses:

| # | Archetype | What the text looks like | Handled by |
|---|---|---|---|
| 1 | Self-post list | Clean bullet list of 10 titles in OP body | Phase 1 |
| 2 | Link post | Body is only an external URL; ranked list is the top comment | Phase 2 decision point (below) |
| 3 | Anchored request | Question title; suggestions scattered in comments | Phase 2 |

Caveats baked into the design:

- `text` mashes post body + `## Top comments` into one blob — must be split
  before parsing or OP and commenter lists merge into one bogus ranking.
- No structured `score`/`subreddit` fields: points (`· 195 points ·`) and
  subreddit (`: r/horror` / URL path) are regex-parsed from text.
- `completeness_verified: false`; comments truncated ("49 shown of 119").
  Acceptable for title sourcing, documented as a bias toward top comments.
- Browser backend constraints (≥10s between same-platform searches, login /
  rate-limit states) → on-demand CLI use only, fail-soft on any error.

## Cross-cutting rules (all phases)

- **No new pip dependencies.** `agent-reach` is invoked as a subprocess via
  stdlib `subprocess` + JSON stdout, like the shell-out patterns elsewhere.
- **Injectable client, offline tests.** Mirror the `MarketingPipeline(lemmy=,
  tmdb=, bluesky_api=, tastedive_api=)` pattern: new `reddit_api=` constructor
  param, default `None` → lazy real client. Tests use a fake returning recorded
  JSON; no browser/network in CI.
- **Fail soft.** Any `agent-reach` failure (`ok:false`, non-zero exit, timeout,
  `RATE_LIMITED` / `NEED_LOGIN` / `PLATFORM_BLOCKED`) becomes a
  `PipelineReport.warnings` entry and an empty report — never an exception out
  of the pipeline (mirrors the Lemmy fetch-failure path in `run_community`).
  Never loop-retry, never switch backends to dodge a block.
- **Attribution.** `source_params` keeps `permalink`, author, subreddit on
  every watchlist; slideshow output uses titles + TMDB posters only (no
  comment text is republished). Drafts still require operator approval
  (`draft → queued`) before the scheduler/publisher touches them.
- **Reuse, don't fork.** Title hygiene, confidence, and anchored harvest stay
  single-sourced in `slideshow/lemmy_parser.py` (the Kotlin-delegate rule the
  Bluesky parser already follows).
- **Rollback is trivial:** everything is additive (new mode, new param with
  `None` default, new dataclasses). Removing the modes restores prior behavior;
  `ENGINE_QUEUE_ONLY`, queue contract, and existing sources are untouched.

---

## Phase 0 — Fixtures & spike (S, ~0.5 day)

No production code. Capture sanitized `agent-reach reddit search/read` JSON for
the three archetypes (one list post, one link post, one anchored request) plus
one `ok:false` sample per error class we care about, into
`tests/fixtures/reddit/`. Strip nothing structural (headers/points lines are
the parser's input). These fixtures drive every test below.

**Gate:** fixtures committed; parser-shim functions (below) prototyped in a
scratch script against fixture #1 produce ≥8 clean picks.

## Phase 1 — Self-post list mode (S–M)

Deliverable: `python3 -m engine --mode reddit --community HorrorMovies --query "top 10 underrated"`
writes a plan with `source_kind="reddit"` watchlists, plan-only by default
(same as other modes; `--publish` still opt-in).

| File | Change |
|---|---|
| `shared/models.py` | `RedditPostView{title, url, author, published_at, text, score, subreddit, num_comments}`, `RedditCommentView{author, score, body}`; `from_agentreach_json()` maps one item (score/subreddit via the parse helpers, tolerant of absence → `0`/`""`) |
| `shared/clients.py` | `AgentReachRedditApi(binary="agent-reach", runner=None)`: `search(query, limit)`, `read(target)`, `subreddit(name, limit)` shell out (`agent-reach reddit <action> …`), parse JSON, raise `RedditSourceError(error.code)` on `ok:false`. `runner` injectable `(argv, timeout) -> str` for tests |
| `shared/__init__.py` | Export `RedditPostView`, `RedditCommentView`, `AgentReachRedditApi` |
| `slideshow/reddit_parser.py` | **New, thin shim.** `split_post_text(text) -> (selftext, comments)` splits on the `## Top comments` header; `parse_points(text)`, `parse_subreddit(title, url)`; `parse_list(post)` = strip `> ` prefixes (no-op for OP text) then delegate to `lemmy_parser.parse_list`; `compute_list_confidence` delegates to `lemmy_parser.compute_list_confidence(title, selftext, len(picks), score)` |
| `slideshow/pipeline.py` | `MarketingPipeline.__init__(…, reddit_api=None)`; `run_reddit_community(subreddit, query, limit=25)`: fetch → per post: quality gate (`slideshow/quality.evaluate(title, selftext, subreddit, score)`) → `parse_list` → confidence ≥ `lemmy_parser.GATE` (0.8) → `_resolve_and_build` → `Watchlist(source_kind="reddit", source_params={type:"reddit", author, subreddit, permalink, ordering})`, exactly mirroring `run_community` |
| `engine/__main__.py` | `--mode reddit`: add to `choices`; reuse `--community` as subreddit (update help text) and `--query` as search query; `--count` doubles as fetch limit. Plan JSON → `marketing_out/reddit_plan.json` via existing path |
| `config.py` / `.env.example` | `AGENT_REACH_BIN` (default `agent-reach`), `REDDIT_TIMEOUT_SECONDS` (default `120`, browser calls are slow). No secrets |
| `README.md` | Add this plan to the Docs list |
| `docs/MARKETING_ENGINE_PLAN.md` | Add a "Reddit sourcing" row to the Phase 5 table once live |

Notes:

- `quality.evaluate` needs no change expected: its community check is substring
  based, so `horror` matches `horrormovies`, and `moviesuggestions` matches
  `MovieSuggestions`. Verify with a test; only touch `MEDIA_COMMUNITIES` if a
  fixture fails.
- Link posts (archetype #2) will naturally fail the gate in Phase 1 (body is a
  URL, zero picks). Accepted — see Phase 2.
- No `web/` (Kotlin studio) changes in any phase unless Phase 3 says otherwise.

**Gate:** `tests/test_reddit_sourcing.py` green offline (parser split/points/
subreddit, fake-client pipeline run mirroring
`test_marketing_phases.QualityTest.test_pipeline_filters_before_gate`, client
error mapping with a fake runner); live smoke on two subreddits (e.g.
`horror`, `MovieSuggestions`) yields ≥1 gate-passing watchlist each with
≥8 TMDB-resolved items, and a forced `ok:false` run degrades to warnings only.

## Phase 2 — Anchored comment harvest (M)

Deliverable: `python3 -m engine --mode reddit-anchored --community MovieSuggestions --query "movies like X"`
produces an `Answers · …` watchlist from top comments, mirroring
`run_anchored` (Lemmy) and `run_bluesky_anchored`.

| File | Change |
|---|---|
| `slideshow/reddit_parser.py` | `parse_comment_blocks(text) -> list[RedditCommentView]`: split the comments section on `**u/<author>** · <N> points` headers; strip leading `> `. `harvest_top_comments(comments, post_title) -> list[AnchoredSuggestion]`: reuse `lemmy_parser.clean_comment` / `extract_titles_from_comment` plus a `> `-stripped variant of the Bluesky `_extract_list_titles` for numbered/bullet comment lists; skip conversational comments via `lemmy_parser._is_conversational_comment`; exclude the OP title; confidence = Lemmy formula `0.5 + upvote + concise`, sorted by `score + confidence` (same as `harvest_anchored_comments`) |
| `slideshow/pipeline.py` | `run_reddit_anchored(subreddit, query, limit=25)`: search → candidates filtered by `lemmy_parser.is_anchored_request` → pick highest points (mirrors `max(..., key=score)` in `run_anchored`) → `read(url)` for fuller comments if search text truncated → harvest → `_resolve_and_build` → watchlist `source_params.type="reddit_anchor"`, description notes top-comment truncation |
| `engine/__main__.py` | `--mode reddit-anchored` alongside Phase 1 |

**Decision point (link-post lists):** if the OP body yields <2 picks but the
top comment is itself a numbered/bullet list (archetype #2), treat *that
comment only* as a list source (`source_params.type="reddit_comment_list"`,
ordering ranked) rather than harvesting all comments unordered. Ship only if
it falls out of `harvest_top_comments` cheaply; otherwise defer — link-post
lists are usually reposts of editorial articles.

**Gate:** fixture test: anchored fixture yields ≥6 resolved suggestions with
OP-title and conversational comments excluded; live smoke on
`r/MovieSuggestions` produces a watchlist whose items are ≥70% TMDB-auto
(not merely pending).

## Phase 3 — Hardening & optional scale-out (deferred, gated on Phase 1–2 data)

Only with real usage data justifying it:

1. **Backend choice:** `--backend opencli` flag / `REDDIT_BACKEND` env for
   fuller comment trees when public-web truncation materially hurts recall.
   Default stays public-web (no login).
2. **Per-niche quality comparison:** log gate-pass / resolved / unresolved
   rates for Reddit vs Lemmy per niche (`horror`, `anime`, …) over a few
   weeks of CLI runs. If Reddit's ≥ Lemmy's on a niche, consider campaign
   templates (`engine/campaigns.py`) sourcing drafts from Reddit — still
   operator-approved, never direct-to-scheduler.
3. **Studio parity:** only if the operator wants Reddit search inside the
   `web/` UI; otherwise the Python CLI mode is sufficient (same decision
   pattern as other headless sources).

**Gate to enter Phase 3:** Phase 1+2 gates met *and* ≥2 weeks of CLI runs
without a manual intervention for login/rate-limit breakage.

---

## Verification commands

```bash
# Offline (CI-safe, no browser/network/agent-reach binary needed)
python3 -m unittest discover -s tests -v

# Live smokes (opt-in; plan-only, writes marketing_out/reddit_plan.json)
python3 -m engine --mode reddit --community HorrorMovies --query "top 10 underrated"
python3 -m engine --mode reddit --community MovieSuggestions --query "best thriller movies"
python3 -m engine --mode reddit-anchored --community MovieSuggestions --query "movies like Arrival"
# Inspect resolved/pending counts + source_kind/permalink, then enqueue if good:
python3 -m engine --publish-queue   # or approve via engine server UI later
```

Respect agent-reach spacing during smokes (≥10s between reddit searches; the
client does not parallelize).

## Risks & open questions

- **Reliability:** browser-backed scraping is flakier than the Lemmy API —
  mitigated by fail-soft + on-demand-only scope; revisit at Phase 3 gate.
- **Reddit terms / etiquette:** read-only public content, low volume, titles
  only in output, attribution kept. Operator confirms this posture is
  acceptable before Phase 2+ (no credential sharing, no login automation).
- **Ranking fidelity:** comment lists in public-web text may be truncated or
  reformatted (`10)` vs `10.`); parser must preserve commenter order for
  ranked lists and never merge OP + comment picks.
- **Open:** default subreddit allowlist vs free-form `--community` (recommend
  free-form + documented examples). Query templates per niche can reuse
  campaign slug vocabulary (`best {genre} movies`, `underrated {genre}`).
- **Effort:** Phase 0 = S, Phase 1 = S–M, Phase 2 = M, Phase 3 = defer.
  No changes to `engine/bridge.py` contract, `runs.py`, or publishers.

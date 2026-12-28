# BingeWise Video Content Plan — Workflow 1

**Product:** BingeWise (`bingewise.net`) — personalized movie & TV discovery guide and streaming finder across Netflix, Max, Disney+, Prime Video, Hulu, Apple TV+, etc.
**Target platforms:** TikTok, Instagram Reels, YouTube Shorts. **Length:** 10–20 seconds, 9:16 (1080×1920).
**Date compiled:** 2026-12-10. **Working directory evidence:** this repo (`VIDEO_TYPE_PRODUCTION_PLAN.md`, `lookbook.web.yaml`, `assets/hooks/`).

> **Evidence note (read first) — includes 2026-12-10 rerun with Agent Reach installed.** Agent Reach 1.6.1 is now installed via `uv` (`~/.local/bin/agent-reach`), and Step 1 was rerun through it. Rerun results: YouTube `read` metadata (title, channel, views, duration, description) retrieved for all 10 videos in §1.1 via yt-dlp; full subtitles retrieved for 2 videos (Stream Squad demo, Gatsby/WKRN segment); PinpoinTV Short returned `NOT_FOUND` (no captions); one subtitle fetch and later YouTube search returned `RATE_LIMITED` (platform hint: wait 3,571 seconds) and were stopped, not retried in a loop. Reach's YouTube channel has **no comments action**, so viewer comments still come from Reddit — now read directly via `agent-reach reddit` (public-web backend): the lead r/movies thread returned post text plus top 50 of 385 comments, and a second thread on shared Letterboxd watchlists was read in full. Cut structure was measured on one downloaded demo (Stream Squad, 67s) with ffmpeg scene detection cross-checked by the `motion-showreel` inspector. Findings remain labelled **Observed / Inferred / Not retrieved**. Verbatim quotes below distinguish viewer comments (Reddit), creator/news transcript lines (YouTube subtitles), and creator copy (descriptions/titles). Stats are secondary reporting. Do not publish a stat or competitor claim without re-checking the source.

---

## Executive summary — film these 3 today

One niche per video, one use case per clip (repo rule, `VIDEO_TYPE_PRODUCTION_PLAN.md` §0). All three can be shot faceless with screen capture plus a 1–2s phone-in-hand or couch hook.

| # | Film today | On-screen hook (text, first frame) | Niche + capture path in this repo | Length |
|---|---|---|---|---|
| **1** | **Format A — Reaction to Recommendation.** 30 minutes of scrolling, then welcome mood picks, 3 reactions, then the Recommended-For-You reveal. | `Scrolled 30 minutes. Still nothing.` | Anime. Web capture already configured: `moods: ["asia"]` + `include_onboarding_payoff: true` in `lookbook.web.yaml` (`anime_feed`). Run: `WEB_BASE_URL=https://<your-env> WEB_HEADLESS=0 python3 video/capture/web/web_auto_capture.py --choreography anime_feed_web` (slug verified in `video/capture/web/web_auto_capture.py`, default choreography). | 15s |
| **2** | **Format B — Shared watchlist.** Two people stop arguing because one shared list ends the search. | `We picked Friday's movie in 10 seconds.` | Horror or romcom — pick one. Manual phone screen recording is fastest today (the repo flags a `web_watchlist_flow` choreography as a small gap). Prep a shared list with 6+ recognisable titles off-camera first. | 12–15s |
| **3** | **Format C — Output-first Story card.** The finished Instagram Story card fills the first frame. No logo intro. | `My top 5 horror picks, in one tap.` | Story-card PNGs from the mobile app (`WatchlistStoryCard.kt`) or the Marketing Studio (`web/` in this repo) → assembled into a 7–12s video (engine slideshow renderer or ffmpeg, §2, Option A). The separate `bingewise-web` product app still has no card generator — don't imply it does. | 7–12s |

**Why this order.** Video 1 uses capture that already exists and proves the core differentiator (react, don't fill in dropdowns). Video 2 targets the highest-intensity verbatim pain in the research (partner/group picking). Video 3 copies the Airbuds/Locket/Spotify Wrapped mechanic: lead with the artefact people screenshot and share.

**Rerun delta (Agent Reach, same day).** The three picks stand, with two corrections. First, the niche picker demos found in search are *not* high-performers (Stream Squad 67s demo: 3 views; PinpoinTV 15s Short: 15 views; Gatsby TV segment: 91 views), while broad rant/list formats in the same problem space draw 24k–399k views ("I QUIT Paying for Streaming…", "Why I Stopped Using Letterboxd"). Borrow their framing energy (quit/stopped/argument) in hooks, keep your demo mechanics. Second, Format B now has two observed competitor mechanics to differentiate from: Stream Squad's one-off no-account swipe-match link, and Kuvacult's live shared list with veto-elimination rounds. Your edge in the storyboard stays persistent shared watchlist + reaction profiles + where-to-watch + seen history. Details in §1.1R, §1.2R and §2.1R.

**After today:** batch 5–7 variations of whichever format earns saves/shares per 1,000 impressions. Change one variable at a time (hook line, niche, or payoff timing). Do not combine onboarding + watchlist + story card in one clip.

### How this plan maps to `VIDEO_TYPE_PRODUCTION_PLAN.md`

The production plan defines capture/edit *types*; this plan defines hook *formats* built on them. Canonical mapping:

| Content format | Production type(s) | Capture backend | Status (2026-12-11) |
|---|---|---|---|
| A — Reaction to Recommendation | Type 1 (+ Type 3 silent elements) | Web Playwright, onboarding payoff | Ready |
| B — Collaborative Group Watchlist | Type 4 | Dual-context simultaneous capture (updater + recipient) | Manual/stock framing + dual capture + `format_b.py` template (updater=add slot, recipient=list/payoff slots) |
| C — Output-First Story Card | Type 2 | Mobile/studio PNG export → card slideshow *video* | Ready via Option A assembly; automated mobile capture choreography still a gap |
| (pacing/audio variant) | Type 3 — Silent Visual-Only Reveal | Web capture | Capture ready; silent/no-TTS toggle still a gap |
| (opener variant) | Type 5 — Live-Action Context | You film opener + capture payoff | External (you film) |

**Variant axes (change exactly one per test):** hook line (15-hook matrix, Step 3) · niche · relationship (B) · decision mechanic — standard / veto round / 5→2→1 (B) · card variant + list type (C) · length/structure — 7s hook+reveal vs 15s +feed (A), single-card loop vs 4-card cycle (C) · audio — silent+trending default, VO only after a silent version clears its view floor.

**Slideshow reels ≠ Format C.** The engine slideshow pipeline (Reddit/Lemmy lists → story-card frames → timed Reel) sells the *list content*; Format C / Type 2 sells the *card artefact* — finished card as the first frame, generation replayed on screen, then variant cycle (storyboard C1). Same assembly tech (PNG frames → timed video), different video. Don't label list reels as Format C outputs in plans or reports.

**Manual recording, by format.** A: none for core capture (web automated); the optional 2s hook clip is manual or mockup-generated because couch scrolling happens outside the app. B: live-action framing is always manual (people/phones on a couch); screen segments are manual today because the `web_watchlist_flow` choreography isn't built — manual recording is also the fastest path. C: card export (mobile Story → Save) or a screen recording of the Story flow until the mobile capture choreography is built; assembly itself is automated. List-slideshow reels need no manual recording beyond automated sourcing/capture.

**Claim safety for every clip.** Only demo what the captured screen actually shows. Safe to claim: reaction-based taste matching, personalised feed, where-to-watch across your subscriptions when the detail screen shows providers, shared watchlists, one-tap Story cards from the mobile app, mark-as-seen history. The repo notes web search filters (runtime/year/genre controls) are **not** a demoable UI today, so do not claim filter controls on camera. Content rating filters exist per product brief; film them only if that screen is in the capture.

---

## Step 1 — Pain-point mining (`agent-reach` + `customer-research`)

### 1.1 Queries run and what was actually retrieved

Queries (2026-12-10): "best app to find what to watch" / scrolling frustration on YouTube; "how to pick a movie" with partner; "Letterboxd alternative for TV" / Serializd; "JustWatch alternative" / shared watchlist; streaming fatigue / choice paralysis studies; Letterboxd, Airbuds and Locket virality.

**8–10-video source table.** Title/description lines below are **Observed** via search index. Transcripts and top comments are **Not retrieved** (YouTube returned a shell page; TikTok pages were not fetchable). Treat the "pattern to verify" column as a viewing checklist, not as findings.

| # | Source (title as indexed) | URL | Status | Verify when you open it |
|---|---|---|---|---|
| 1 | Mobile app finds you the best binge-watchable shows across streaming… (Gatsby) | youtube.com/watch?v=X9uqyjDPoIY | Title/desc observed; transcript/comments not retrieved | First 2s frame, when UI appears, CTA |
| 2 | Stop scrolling Netflix: this free Google TV app picks your movie in 10 seconds (PinpoinTV) | youtube.com/watch?v=tXd5fdWHmLA | Title/desc observed; transcript/comments not retrieved | Is the "10 seconds" claim shown on screen or just in the title? |
| 3 | How to pick a movie with a friend in 60 seconds (no account needed) — Stream Squad | youtube.com/watch?v=IhRORyXPtmc | Title observed; transcript/comments not retrieved | Group-pick mechanic shown; account friction mentioned? |
| 4 | I Cancelled Netflix. I Use These 2 FREE Apps Instead | youtube.com/watch?v=A7i8IYvNoZA | Title observed only | Which 2 apps, what job each does |
| 5 | 10X Better Than Netflix?! This FREE App Has UNLIMITED Movies & TV… | youtube.com/watch?v=YTN0Po4mZ_I | Title observed only | Claim vs. reality check (pirate-adjacent framing is a trust risk to avoid copying) |
| 6 | I QUIT Paying for Streaming and Use These 5 Alternatives Instead | youtube.com/watch?v=EFe9Nj5wIPc | Title observed only | Frustration language in first 30s |
| 7 | The Entrepreneur Solving Your Biggest Netflix Problem w/ Chris… | youtube.com/watch?v=M1fmQ7G3uwM | Description line observed (see quote 6 below) | How the "rewatch The Office" line is staged |
| 8 | HOW TO USE NETFLIX HIDDEN FEATURE LIST 2026 | youtube.com/watch?v=fwOkgWnZypw | Title observed only | Workaround demand signal (people searching codes instead of a picker) |
| 9 | How to Choose What to Watch: 3 Tips to Stop Doomscrolling — @nosmadafilms | tiktok.com/@nosmadafilms/video/7681659889495657760 | Title observed only | Tip structure, text-on-screen style |
| 10 | What Is Letterboxd? Movie Diary & Social App Explained — @danielfilmtherapy | tiktok.com/@danielfilmtherapy/video/7535859526730337549 | Title observed only | Diary screenshot as hook? |

### 1.1R Rerun update (Agent Reach 1.6.1, 2026-12-10) — supersedes the status column above

Initial pass above was search-index only. Rerun with `agent-reach youtube read/subtitle` and `agent-reach reddit` (public-web) retrieved:

| Video | Views / duration (Observed, read via yt-dlp) | Transcript status |
|---|---|---|
| Stream Squad — How to pick a movie with a friend in 60 seconds (`IhRORyXPtmc`) | 3 views, 67s, 2 likes | **Full subtitle retrieved.** VO explainer: pick services, optional genre, tap loved titles, send link (no account/app), both swipe, mutual right-swipe pops up as the match. |
| PinpoinTV — Stop scrolling Netflix… picks your movie in 10 seconds (`tXd5fdWHmLA`) | 15 views, 15s | `NOT_FOUND` — no subtitles. Title/description only. Do not claim its internal edit structure. |
| Gatsby segment — Mobile app finds you the best binge-watchable shows (`X9uqyjDPoIY`) | 91 views, 151s | **Subtitle retrieved.** News-style pitch built on couch scrolling, "binge watch blindness", people recommending better than Netflix's algorithm, where-to-watch (free/subscription/buy) plus ratings. |
| Entrepreneur / Chris Pearcey (`M1fmQ7G3uwM`) | 1,151 views, 1,866s | Subtitle fetch `RATE_LIMITED` (HTTP 429). Description line in §1.2 only. |
| I QUIT Paying for Streaming and Use These 5 Alternatives (`EFe9Nj5wIPc`) | **398,530 views**, 909s, 14,468 likes | Metadata only (subtitle not attempted after rate limit). |
| Why I Quit Letterboxd (`7cB_4h4E29c`) | **56,194 views**, 1,053s, 2,622 likes | Metadata only. |
| Why I Stopped Using Letterboxd (`rSyUnNNY-FY`) | 23,759 views, 723s, 1,246 likes | Metadata only. |
| I Cancelled Netflix. I Use These 2 FREE Apps Instead (`A7i8IYvNoZA`) | 40,029 views, 711s | Metadata only. Description names Kanopy/Hoopla (library apps), a different job than picking. |
| 10X Better Than Netflix?! (`YTN0Po4mZ_I`) | 22,877 views, 1,478s | Metadata only. VPN/unlimited framing; do not copy its claims. |
| HOW TO USE NETFLIX HIDDEN FEATURE LIST 2026 (`fwOkgWnZypw`) | 151 views, 72s | Metadata only. |

**Correction to the original brief assumption:** "high-performing picker-app videos" barely exist in this sample. Niche demos sit at 3–91 views; entertainment/rant/list videos about streaming and Letterboxd sit at 24k–399k. The demand is proven; the demo format is not yet proven by these examples. That is an opportunity (early format) and a warning (do not copy their pacing on faith — see measured cuts in §2.1R).

YouTube search was also rerun. Long natural-language queries returned broad Netflix how-to/free-streaming results, and a later search hit `RATE_LIMITED` with a 3,571-second wait hint. YouTube channel stopped there per skill rules. Reach YouTube has no comments action, so "top viewer comments" for YouTube remain **Not retrieved**; Reddit read is the comment source in §1.2R.

### 1.2 Top 10 verbatim frustrations (customer-research, Mode 2)

Ranked by frequency × intensity across retrieved sources. Confidence per the `customer-research` guardrails: **High** = 3+ independent sources, unprompted, emotional language.

| Rank | Verbatim (exact words retrieved) | Source | Theme | Confidence |
|---|---|---|---|---|
| 1 | "We spend 30 minutes every night trying to pick something to watch… anyone else?" | r/movies, thread `1sbriry` | Nightly time loss; wants validation it is normal | High |
| 2 | "Me and my girlfriend have the same problem every single night" + "We open Netflix (or HBO, Disney, whatever)" + "scroll for like 20–30 minutes" + "reject everything" | Same thread cross-posted to r/tvshow (`1sh37j2`) and r/MovieRecommendations (`1sbrlur`) | Partner picking; hopping between services | High |
| 3 | "Forty five minutes later I'd browsed three apps, watched half a dozen trailers, added five…" (post: "Does anyone else spend more time deciding what to watch than actually watching") | r/CasualConversation `1uebafu` | Deciding takes longer than watching; multi-app browsing | High |
| 4 | "I spend 30 minutes suggesting movies to my wife, then we just get…" | r/AskReddit `191n0za` "How do you guys choose what movie to watch?" | Suggestion labour falls on one partner | Medium |
| 5 | "Tired of endlessly scrolling through streaming services only to give up and rewatch The Office for the tenth time? You're not alone." | YouTube description, `M1fmQ7G3uwM` (creator copy echoing the pain, not a viewer comment) | Rerun fallback after failed search | Medium |
| 6 | "Movie Watchlist for Two People to Share and Edit?" — seeking a system "we can both edit and add to as we want" | r/movies `10lddds` | Shared list request; no good incumbent found | High |
| 7 | "I would love to be able to share my profile with friends and see theirs. Am I missing this option or is it just not there?" (about Reelgood) | r/cordcutters `viv692` | Sharing gap in existing trackers | Medium |
| 8 | "I find it annoying to log something because it takes multiple clicks" | r/Serializd `1t8cuy8` (UI/UX thread) | Manual logging friction in TV trackers | Medium |
| 9 | "sometimes logging my movies started to feel like work" | Letterboxd logging thread (rpgpub forum) | Diary/logging becomes homework | Medium |
| 10 | "It says films are on a certain streaming service and it is nearly always wrong, about 85% of the time!" and "This website is nearly wrong 90% of the time as to where to watch certain seasons of shows." | Trustpilot reviews of justwatch.com | Where-to-watch accuracy distrust | Medium (1–2 star reviewers skew negative; treat prevalence as unproven) |

### 1.2R Rerun verbatims (Agent Reach Reddit read + YouTube subtitles)

Full thread read: r/movies `1sbriry` (483 points, 385 comments reported, top 50 returned, 2026-04-03) and r/Letterboxd `1xbe1dq` on shared watchlists (2026-10-21). New/strengthened quotes, ranked within this rerun:

| # | Verbatim | Source | Why it matters |
|---|---|---|---|
| R1 | "reject everything" / "and end up rewatching something we've already seen" / "It's honestly getting annoying at this point" (OP body lines) | r/movies OP, u/Langaas93 | Exact Format A hook language. Use "still nothing" / "rewatching the same thing" framing. |
| R2 | "Make a list ahead of time and pick from the list." (943 points, top comment) | r/movies, u/roto_disc | The crowd's top answer is a pre-built list. That is Formats B/C selling one shared list, picked before the TV turns on. |
| R3 | "Decision fatigue from too many options." … "Keep a watchlist on Letterbox, Plex, Trakt, or JustWatch. Before going through that ask each other what you are in the mood for. Take turns picking." | r/movies, u/jtho78 | Names the mechanism (decision fatigue) and the ritual. Good caption vocabulary. |
| R4 | "Use the 5-2-1 system. One person picks 5 movies they would like to watch. The other person then picks 2 of those 5… And the first person then choses the final movie from those two choices.… both people feel like they have a say." | r/movies, u/spooksmagee | DIY shortlist ritual invented by viewers. BingeWise version: shared list narrows 5 → 2 → 1 without the argument labour. |
| R5 | "Pick what you're going to watch before you even turn your tv on, using an app like Reelgood or Justwatch." | r/movies, u/Chewie83 | Moment-of-use insight: the pick happens before couch time. Film Format B pre-deciding, not mid-scroll. |
| R6 | "every movie night was us texting titles back and forth until one of us gave up and said 'I don't care, you pick.'" + "Letterboxd has never let you collab on a watchlist." | r/Letterboxd Kuvacult post, u/Electronic-Owl-9045 | Direct competitor origin story. Confirms B2 hook ("I don't mind, you pick") is real couple language, and shared lists are an unmet Letterboxd need. |
| R7 | "I figured someone would build it eventually, nobody did, so I made it myself." / "handles the part Letterboxd doesn't, which is actually deciding on something together" | Same Kuvacult post | Positioning line to beat: deciding together, not just tracking. BingeWise must show the decision resolving on screen. |
| R8 | "sitting on the couch scrolling through every platform looking to find something to watch" / "I've spent countless hours doing that at home myself" / "forget about binge watch blindness" | YouTube subtitle, Gatsby/WKRN segment `X9uqyjDPoIY` (creator/news speech, not a viewer comment) | "Binge watch blindness" is steal-able vocabulary for hook A variants. Label it creator language. |
| R9 | "Can't agree on what to watch? Here's how to settle it with no account needed." … "When you both swipe right on the same title, it's a match." | YouTube subtitle, Stream Squad `IhRORyXPtmc` (competitor copy) | Competitor structure and friction claim. Do not claim "no account" for BingeWise unless your flow actually allows it. |
| R10 | "It let's you quickly surf new additions to your streaming service, and manages watch lists and notifies you when something you want to watch lands on a service you pay for." (praising JustWatch) | r/movies, u/DrHark | What satisfied users value in JustWatch: new-additions surfacing + watchlist + lands-on-your-service alerts. BingeWise answer must be personal shortlist first, provider second. |

Confidence: R1–R7 **High** (full thread read, high-point comments, cross-thread repetition). R8–R9 **Medium** (single-video creator speech). R10 **Medium** (one satisfied-user comment; contrast with Trustpilot negatives in §1.2).

**Supporting signals, not viewer verbatim.** A relationships guide (lovon.app) summarises the partner loop: add a second person and a polite "I don't mind, you pick," and "the scrolling can outlast the film" (Observed on that page). The 30-minute thread also drew a working group method in comments ("pick three movies… she'd pick one of the three"), which is useful plain-language proof that people invent shortlist rituals when no tool does it.

**Market-size context (secondary reporting, re-check before citing publicly).**

- UserTesting/Talker Research survey of 2,000 US subscribers: average **110 hours per year** scrolling to find something to watch, about five full days (via Fortune, Dec 2024). 75% value accurate recommendations; 51% also feel overwhelmed by recommendation volume.
- QuestionPro research page (accessed 2026-12-10): **61.3%** say there are too many options; **54.9%** occasionally/frequently give up entirely due to decision paralysis; **33.1%** spend over 10 minutes deciding; **15.6%** over 20 minutes.
- Gracenote 2025 study via HuffPost (updated Oct 2026): **19%** would abandon a viewing session when they cannot find something; **49%** would consider cancelling a service over unsuccessful searches.

### 1.3 Synthesis — jobs, triggers, language to steal

- **Functional job:** "Get to a title we both accept, on a service we already pay for, in under a minute."
- **Emotional job:** Stop feeling stupid for wasting the evening. The 30-minute posts are half confession, half "tell me I'm not alone."
- **Social job:** Be the person who always has the list ready (partner picker, horror-list friend).
- **Trigger moment:** Friday/weeknight couch time, second person present, three apps open.
- **Language bank:** "scroll for like 20–30 minutes," "reject everything," "end up rewatching something we've already seen," "more time deciding than watching," "give up and rewatch," "I don't mind, you pick," "decision fatigue from too many options," "make a list ahead of time and pick from the list" (viewer language, §1.2R), plus creator vocabulary "binge watch blindness" (Gatsby segment, §1.2R R8). Use these phrases on screen. They pass the picture test and the swap test because incumbents do not say them.
- **What people already tried:** native rows, JustWatch/Reelgood lists, friend-made suggestion rituals, swipe-and-match experiments (praised in the 30-minute thread for showing only mutual agreement).

---

## Step 2 — Competitor virality breakdown (`competitor-profiling` + `reverse-engineer-marketing`, Content mode)

Snapshot date 2026-12-10. **Observed** = retrieved page/report text. **Inferred** = reasoned pattern; confidence stated. Cut frequency was **not measured** in this run (no frame-by-frame viewing), so ranges below are labelled hypotheses borrowed from the formats' own descriptions plus this repo's production spec, to be validated by timing 5 top posts per account before you lock the edit template.

### 2.1 Profiles (quick scan)

| Competitor | Observed positioning | Strength to copy | Weakness / opening for BingeWise |
|---|---|---|---|
| **Letterboxd** | "Track films you've watched. Save those you want to see. Tell your friends what's good." Social film diary (letterboxd.com tagline via search index; direct fetch returned 403). | The diary/list screenshot is a ready-made shareable artefact. Films-only focus keeps identity tight. | Films only. Reddit-sourced complaint quoted by ScreenRant: "No TV shows is a huge minus, it makes the app feel…" Logging feels like work (quote 9). BingeWise opening: TV + films, reactions instead of manual logging. |
| **Serializd** | "For fans of TV… all of it." Track shows, reviews, lists, community; free; TV only; imports TV Time/Trakt (serializd.com homepage, fetched 2026-12-10). | TV diary + reviews + lists, exactly the "Letterboxd for TV" demand. Episode-level tracking. | Ads and multi-click logging complaints on r/Serializd ("annoying to log… multiple clicks"; buggy/slow reports). No streaming-finder payoff in the pitch. BingeWise opening: where-to-watch + reactions. |
| **JustWatch** | Streaming guide/search across services and countries; 50M+ users claim in press coverage (EDP24). | Solves "which service has it" at search time. | Trustpilot accuracy complaints (quote 10) and rent/link confusion ("paying for a search agent NOT to watch something"). BingeWise opening: personalised shortlist first, provider shown on the pick. |
| **Airbuds** | Social music widget: friends' listening on home screen; Compatibility Scores, roasts, Sunday Weekly Recap (Business Insider, Deconstructor of Fun). | Widget/artefact first frame; recap people screenshot every Sunday; mass lo-fi TikTok (see §2.2). | Music only. BingeWise opening: same artefact-first logic for watchlists/Story cards. |
| **Locket** | Photo widget pushing snaps to friends' home screens; pick up to 10–20 "best friends" (Entrepreneur). Founder built it for his girlfriend, posted a TikTok, reported ~2M signups in two weeks and 1.5M App Store downloads in week one (AppFigures estimate). Vendor claim: 100M+ TikTok views via creators (1stCollab) — treat as reported, not audited. | Relationship-first hook ("Tag the person you would do this with…") made the widget demo social by design. | Photos only, no discovery job. BingeWise opening: partner/roommate framing for shared lists. |

### 2.1R Rerun competitor mechanics (Observed, measured where stated)

| Competitor | Observed mechanic (source) | Opening 2s | Audio | UI reveal | Lesson for BingeWise |
|---|---|---|---|---|---|
| **Stream Squad** (67s demo, 3 views) | Subtitle + downloaded file measured. Steps: pick services → optional genre → "Tap a few titles you've loved. They steer the picks" → send link, no account/app → friend swipes same set → mutual right-swipe "pops up" as match. | Frame 1 is the problem line in VO: "Can't agree on what to watch?" (subtitle line 1). | Voiceover with music bed (`[music]` markers throughout subtitle). Not silent. | Match reveal is the payoff near the end; CTA "Try it free at streamsquad.com" closes. | Format B mechanic validated, but this is a one-off link with no persistent list/profile. Differentiate on persistent shared watchlist + seen history. |
| **Kuvacult** (Reddit post, 2026-10-21) | Live collaborative watchlist, Letterboxd import, "veto sacrifice" turns cutting titles until one remains, blackjack tiebreak if stuck. Windows open beta, free. | Post opens on the couple horror-night story, not features. | n/a (text post; video linked `v.redd.it` not measured) | Decision mechanics are the reveal. | Elimination rituals are content. Add a B variation: "veto round" culling a shared list to one pick. Their silly tiebreak proves couples accept playful deciding games. |
| **Gatsby** (TV news segment, 91 views) | Send/receive recommendations to family/friends; where to watch free/subscription/buy; ratings shown; watchlist so recs "never gets lost". Pitch: people know you better than computers/Netflix algorithm. | Couch-scrolling confession in first lines. | Spoken segment voice (subtitle). | App shown as people-powered recommendations, not algorithm rows. | Social recommendation framing resonates with the "Netflix only recommends what it produced" distrust in the transcript. BingeWise reactions answer a different distrust (algorithm doesn't know *you*); keep both angles separate in hooks. |
| **PinpoinTV** (15s Short, 15 views) | Title/description only: picks ONE title for your mood, only from apps you already pay for. No subtitles exist. | Unknown (no captions, frames not measured). | Unknown. | Unknown. | Treat as existence proof for the 10-second promise, nothing more. Do not cite its pacing. |
| **Rant/list creators** (399k / 56k / 40k views) | Titles observed via `read`: "I QUIT Paying…", "Why I Quit Letterboxd…", "I Cancelled Netflix…". |Title is the hook (quit/stopped/cancelled). | Not measured (rate limit stopped subtitle fetches). | n/a | Borrow quit/stop framing for hook tests (e.g. A-variant: "I stopped scrolling Netflix every night"), while keeping claims to what your screens show. |

**Measured cut structure — Stream Squad demo (n=1, 3 views, not a breakout).** File: 67.38s, 1280×720 landscape, 30fps (downloaded via yt-dlp, analysed locally; structure only, no assets reused). `motion-showreel` inspector found 10 cut/transition starts at 5.20, 8.03, 23.67, 24.50, 33.73, 42.97, 46.47, 50.83, 53.43, 63.00s. Grid step 13.15 frames (0.4383s); 8/10 starts on-grid, consistent with a ~137 BPM beat if the step is one beat (inspector caveat: confirm against the music track). Segment lengths in steps: 6.5, 35.7, 1.9, 21.1, 21.1, 8, 10, 5.9, 21.8 — i.e. long holds of roughly 9–16s while explaining swiping, tightening to ~2.6–4.4s segments near the match/CTA. ffmpeg scene detection at threshold 0.05 agreed on the major transitions; nothing above 0.35, consistent with screen-record transitions rather than hard location cuts.

**Correction to §2.2/original hypothesis:** a VOiced explainer demo does *not* cut every 0.8–1.5s. That pace fits only the card-slideshow tail of Format C. For Format B, expect 2–5s holds per action in a 14s cut-down (compressed from their 67s), with the longest hold on the mutual pick. For silent Formats A/C, keep taps/cards brisk but hold payoffs ≥1.5s. One demo at 3 views is a structure sample, not a virality recipe.

### 2.2 Structural patterns behind breakout clips

| Pattern | Evidence | BingeWise copy |
|---|---|---|
| **0–2s visual hook: artefact or problem, never logo.** Locket's first frame is the widget living on a home screen; Airbuds reports people screenshot the Sunday recap and share it elsewhere (Business Insider quoting the founder). PinpoinTV's title promises the outcome ("picks your movie in 10 seconds") before any UI. Label: **Observed** (reported mechanics + title). | Lead Format C with the card full-frame. Lead Formats A/B with the nightly-scroll problem frame (black TV rows, thumb scrolling), then hard-cut to UI. |
| **UI reveal timing.** Artefact apps reveal at 0s because the artefact *is* the ad. Discovery apps delay the payoff: problem (0–6s), one action, payoff near the end. This repo already encodes that: the Recommended-For-You reveal is mapped as the transition/payoff marker (`include_onboarding_payoff`). Label: **Inferred**, Medium confidence; it matches both the competitor reports and this repo's capture design. | A/B: payoff at roughly 60–75% of runtime (see storyboards). C: payoff at 0s, then variants. |
| **Cut frequency.** Airbuds grew with "300 videos a day on over 50 accounts" of "mass lo-fi (low production value) content" (Shortimize), and its best accounts had a minority of posts beating median views by 10× — volume and hooks, not polish, did the work. Frame-level measurement now exists for exactly one competitor demo (Stream Squad, §2.1R): 10 transitions in 67s, long 9–16s explanatory holds tightening near the CTA, grid step 0.44s. Label: **Observed** (Airbuds volume; Stream Squad cuts, n=1). Working rule for your edits: silent tap/card sequences 0.8–1.5s per beat (repo slideshow spec), VO/explainer actions 2–5s holds, payoff ≥1.5s. Validate on your first winners, not on a 3-view demo. | Adopt the volume lesson before the polish lesson: 5–7 hook variants/week beats one perfect edit. Borrow quit/stop title energy from the 24k–399k-view rant/list videos; keep demo pacing honest. |
| **Audio style.** Locket's launch caption ran over an original sound (TikTok embed in Entrepreneur). Airbuds mass content is lo-fi screen/widget demos. This repo's Type 3 is explicitly "silent, visual-only… no voiceover" with trending instrumental. Label: **Observed** for Locket/Airbuds direction; BingeWise default is a production choice, not a competitor measurement. | Default: silent text-on-screen + trending instrumental, captions timed to taps. Optional voiceover variant only after the silent version clears a view floor (test one variable). |
| **Distribution mechanic.** Locket scaled via hundreds of creators posting short demos (1stCollab reported outcomes). Spotify Wrapped's one-tap share cards, screenshotted without being asked, are the mature version of the same loop (multiple 2025–26 reports; treat share counts as reported). | Your loop is Format C: every card exported should invite a repost. End card asks one question ("Which one are you watching first?"). |

**What will not transfer.** Airbuds' and Locket's widget-on-home-screen loop needs a widget product you do not have in this brief; do not promise one on camera. Their funding and creator budgets do not transfer either. What transfers is artefact-first framing, relationship hooks, and lo-fi volume.

---

## Step 3 — Three repeatable skeletons + hook matrix (`content-strategy` + `marketing-psychology` + `copywriting`)

Design rules applied: one niche per clip; searchable/shareable logic (shorts are shareable-first, titles carry the search terms people type, e.g. "what to watch"); hooks use loss aversion (wasted evening), paradox of choice (fewer, better picks), goal-gradient/Zeigarnik (open loop closed by the reveal), IKEA effect (your reactions built this feed), and unity/social proof (couples/friend groups). Copy rules applied: every hook must be pictureable in one frame, falsifiable on screen, and fail the swap test for Netflix/JustWatch. No contrast-reveal formulas, no negation lists, no em dashes in hook copy.

### Format A — Reaction to Recommendation (12–18s, use 15s)

**Promise:** Stop scrolling 30 minutes. React to 3 shows. Get an instant match.
**Skeleton:** Hook problem (0–2s) → "you pick" ritual refused (2–5s) → 3 reaction taps, one per beat (5–10s) → Recommended-For-You reveal held (10–14s) → where-to-watch/CTA end frame (14–15s). The welcome screen's mood tiles (up to 3 picks; captured via `moods` in the niche config) can open the personalization beat before/alongside the reactions.
**Capture:** Web onboarding v2 via `video/capture/web/web_auto_capture.py` with `moods` configured and `include_onboarding_payoff: true`; niche keywords must guarantee an on-niche reveal. Optional 2s hook clip prepended from `assets/hooks/<slug>_hook.mp4`. Mobile capture (`video/capture/mobile/auto_capture.py`) selects the same welcome moods on the native wizard.
**Sound:** Silent text-on-screen + trending instrumental. Cuts land on taps and on the reveal beat.
**Variations axis:** niche (anime today; horror, romcom, K-drama next) and hook line. Never premise + niche change in the same test.

### Format B — Collaborative Group Watchlist (12–18s, use 14s)

**Promise:** How me and my partner/roommate pick a movie in 10 seconds.
**Skeleton:** Argument frame (0–2s) → shared list opened, already built (2–6s) → both react/add, one title rises as the mutual pick (6–11s) → "watching Friday" confirmation (11–14s).
**Capture:** Manual screen recording (real device or mobile web UI) is fastest; repo flags an automated watchlist choreography as a small gap. Seed the list with 6+ recognisable titles off-camera. Two phones sell the collaboration better than one, but one phone plus chat-bubble overlays works faceless.
**Capture (simultaneous option):** two accounts recorded at the same time — updater seeds a shared list without the hero title, recipient views it, updater adds the hero title on camera, recipient reloads and the hero appears at the top (refresh reveal → detail payoff). Implemented as `--capture-type type4` dual capture in `web_auto_capture.py`; feed both recordings into `video/edit/format_b.py` (updater = add slot, recipient = list/payoff slots, live-action/stock clip = hook slot).

**Sound:** Text-on-screen is primary; optional natural room audio under the first 2s only if it does not bury the instrumental.
**Variations axis:** relationship (partner, roommate, siblings, horror-night friends) and genre of the list. Rerun addition: film one "veto round" variant (Kuvacult-style elimination: take turns cutting titles from the shared list until one survives) and one "5→2→1" variant (the viewer-invented ritual in §1.2R R4). Both show deciding, which is the job (R7), instead of only arriving at a list.

### Format C — Output-First Instagram Story Card (10–18s, use 12s)

**Promise:** Post my top picks card in one tap.
**Skeleton:** Finished card full-frame (0–3s, held long enough to read) → one-tap generation replayed fast (3–7s) → variant cycle, 3 cards at 0.8–1.5s each (7–12s) → question end frame (12s).
**Capture:** Story-card PNGs from the mobile app Story flow (`WatchlistStoryCard.kt` variants: Collage/Hero/Marquee/Polaroid family) or the vendored Marketing Studio web app (`web/`), assembled into a slideshow *video* via the engine renderer or ffmpeg (§2, Option A). The separate `bingewise-web` product app has no card generator — do not imply a web card generator exists there.
**Sound:** Trending audio, hard cuts on card changes. First frame must work muted.
**Variations axis:** niche list ("top 5 horror"), shared-list card ("our Friday list"), seasonal list.

### Hook matrix — 5 per format (15 total)

On-screen text is the first-frame overlay. Voiceover/caption is the spoken or burned-in line that follows. Lever = psychology driver.

**Format A — Reaction to Recommendation**

| # | On-screen text (0–2s) | Voiceover / caption | Lever |
|---|---|---|---|
| A1 | Scrolled 30 minutes. Still nothing. | React to 3 shows you already love. BingeWise builds your feed from that. | Loss aversion (wasted evening) |
| A2 | Your Netflix row does not know you. | Tap like or skip on 3 titles. Watch your picks change. | Curiosity gap + IKEA effect |
| A3 | Stop rewatching The Office again. | Tell BingeWise what hits for you. Get matches you can actually start tonight. | Familiar-rerun loss; echoes quote 5 |
| A4 | 3 reactions. One feed that fits. | Anime taps real fast. Demon Slayer in, your shelf out. (Swap titles per niche; only use titles tapped on camera.) | Goal gradient; specificity |
| A5 | You are 30 seconds from a real shortlist. | No genre dropdowns. React, reveal, press play. | Open loop closed by reveal |

**Format B — Collaborative Group Watchlist**

| # | On-screen text (0–2s) | Voiceover / caption | Lever |
|---|---|---|---|
| B1 | We picked Friday's movie in 10 seconds. | One shared list. We both add. The overlap is the pick. | Time-loss reversed; social proof by demo |
| B2 | "I don't mind, you pick." 30 minutes later… | We stopped doing that. This list decides with us. | Relatable quote; open loop |
| B3 | Partner pick locked. No veto needed. | She added it Tuesday. I tapped it Friday. Done. | Commitment/consistency; low friction |
| B4 | Our horror list ended the Friday argument. | Shared watchlist, mutual picks on top. (Name the genre actually in the list.) | Unity ("our list"); niche identity |
| B5 | Send this to the person who picks every time. | Build the list together. Argue about the movie instead. | Share prompt; mild humour |

**Format C — Output-First Story Card**

| # | On-screen text (0–2s) | Voiceover / caption | Lever |
|---|---|---|---|
| C1 | My top 5 horror picks, in one tap. | Watchlist to Story card before the kettle boils. (Only if shown at replay speed.) | Artefact curiosity |
| C2 | Which one are you watching first? | Five picks, one card. Steal this list for your night. | Question hook; share/save intent |
| C3 | Made this from our shared list. | Friday picks, posted in seconds. Yours takes one tap. | Unity + reciprocity (steal the list) |
| C4 | Post your shelf. Skip the screenshot mess. | BingeWise turns your top picks into a Story card. | Contrast with DIY screenshots (stated positively) |
| C5 | Card first. App second. | This is the whole pitch: your list, ready to post. | Output-first pattern from Airbuds/Locket |

CTA guidance: end frames carry **one** action. Formats A/B: "Try BingeWise free at bingewise.net" only if the link is in bio/link-in-bio on that post. Format C: the question ("Which one first?") is the CTA; brand stays small on the card.

---

## Step 4 — Shot-by-shot storyboards (`video-prompting` + `motion-showreel`) and `gpt-image-2` prompts

Editing grammar for all three (from `motion-showreel` craft rules, adapted to phone capture): picture changes on every tap (hard cut or punch-in, never a slow crossfade over UI); hold the payoff still and readable for at least 1.5 seconds; end on a held frame, not a fade to black; all meaning must survive muted playback. Timeline below follows the repo convention of a beat grid: pick a trending instrumental, mark the reveal on a downbeat, and cut taps on beats where the track allows. Replace the example BPM with your track's measured beats before editing.

**Safe-zone caption spec (all formats).** Canvas 1080×1920. Keep burned-in captions in the central band (roughly the middle 40% of frame height), maximum 2 lines, 3–5 words per line, bold sans with dark outline or solid pill behind text. Keep the bottom ~30% clear for TikTok/Shorts UI (title, buttons) and the right rail clear for action icons. Never cover poster faces, tap targets, or the provider badges during the payoff hold. Captions appear with the action they describe, not before it.

### Storyboard A1 — Format A, hook A1 (15s, anime, silent)

| Time | Framing / camera | UI action on screen | On-screen caption | Cut / sound rule |
|---|---|---|---|---|
| 0:00–0:02 | Full-frame problem shot: dark living room, TV glow, thumb scrolling rows (your hook clip or §4.4 image 1 used as a still with slow push-in). No faces needed. | None. Rows blur past. | Scrolled 30 minutes. Still nothing. | Start mid-scroll, motion in frame 1. Cut on the word "nothing." |
| 0:02–0:05 | Hard cut to phone screen, larger than life (screen recording fills frame edge to edge). | BingeWise reaction sample: first title fills screen. | You pick in seconds. | Cut on beat. Caption sits center-top third, clear of the reaction buttons. |
| 0:05–0:08 | Same framing, punch-in 105% on each tap. | Tap 1: like. Tap 2: skip. Tap 3: like. Titles must be ones the viewer recognises. | Like. Skip. Like. (one word per tap) | One tap per cut. No dead time between taps. |
| 0:08–0:11 | Hold framing; slight zoom toward the button. | Final reactions complete; progress/finish state. | 3 down. Feed incoming. | Keep the open loop verbal. Music dips slightly under the last tap. |
| 0:11–0:14 | PAYOFF HOLD. Full frame, no overlay text over posters. | Recommended-For-You reveal: on-niche titles lock in. | (none for first 1s, then small) That is your shelf. | Land the reveal on a downbeat. Hold ≥1.5s clean. |
| 0:14–0:15 | End frame: best single poster + provider row if visible in capture. | Tap the top pick's detail only if providers show on that screen. | Try it free. Link in bio. | Hold to end. Loop point: last frame near first frame composition. |

QA gates for A1: reveal is visibly anime (if off-niche, tighten `vibe_like_keywords` and re-capture); total ≤15s; readable muted; no real email/password visible.

### Storyboard B1 — Format B, hook B1 (14s, shared horror list, silent-preferred)

| Time | Framing / camera | UI action on screen | On-screen caption | Cut / sound rule |
|---|---|---|---|---|
| 0:00–0:02 | Over-shoulder or two-phones-on-couch framing (faceless OK: hands, blanket, TV glow). Second phone lights up with the shared list notification if your UI shows one. | None yet. | We picked Friday's movie in 10 seconds. | Claim first, proof after. Hard cut at 0:02. |
| 0:02–0:05 | Screen A fills frame (phone 1). | Shared watchlist opens, 6+ horror titles already saved. Scroll one screen only. | One list. Both of us. | Pre-seed off-camera. One scroll beat max. |
| 0:05–0:09 | Split feel without split screen: cut between phone 1 add and phone 2 add (same framing, hard cuts). | Partner adds a title (phone 2). You tap it. Mutual pick badge/highlight appears if UI provides one; otherwise caption names it. | She added it. I tapped it. | One action per cut. Do not show account creation. |
| 0:09–0:12 | PAYOFF HOLD on the single winning title, detail screen. | Open the pick. Show where it streams only if the captured screen shows providers. | That's the movie. | Hold ≥1.5s. No caption over the poster face. |
| 0:12–0:14 | Back to couch framing, both phones down, TV on (or card end frame). | None. | Argue about the movie instead. | End held. CTA lives in post caption/link, not burned over the payoff. |

Pacing note (measured, §2.1R): Stream Squad's 67s VO demo holds each step 9–16s and tightens only at the end. Your 14s cut compresses that to 2–5s per action, but keep the same shape: longest hold on the mutual pick (0:09–0:12 above), faster cuts everywhere else. If a step needs VO to explain it, the step is too complex for a 14s silent cut — simplify the action instead.

QA gates for B1: the list reads as shared (both names/avatars or edit activity visible, or caption carries it honestly); exactly one decision shown; no PII, no passwords.

### Storyboard C1 — Format C, hook C1/C2 (12s, output-first card)

| Time | Framing / camera | UI action on screen | On-screen caption | Cut / sound rule |
|---|---|---|---|---|
| 0:00–0:03 | Finished Story card fills the entire frame, edge to edge. Slight slow push-in (102–105%) so it feels alive, not static. | None. Card is the hook. | My top 5 horror picks, in one tap. | First frame must stop the scroll muted. Hold long enough to name 2 titles. |
| 0:03–0:06 | Cut to the one-tap generation in the app, sped up 1.5–2×. | Watchlist → Story → card renders. | Watchlist in. Card out. | Speed-ramp the render; cut when the card appears. |
| 0:06–0:10 | Three hard cuts, full-frame cards only. | Variant cycle: Collage → Hero → Marquee (use variants that exist in your build). | Same list. Four looks. (~1s each) | 0.8–1.5s per card. No UI chrome in frame. |
| 0:10–0:12 | Hold the strongest variant. | None. | Which one are you watching first? | Question is the CTA and the comment prompt. Hold to end for loop. |

QA gates for C1: card text readable at phone size; first frame is the artefact; total ≤12s; brand lockup small and legible; exported PNGs are 1080×1920.

### 4.4 `gpt-image-2` prompts (Mode C — prompt advisor)

Mode check (run 2026-12-10): `MODE B / C · 未启用 Garden` — no Garden API key in this environment, so per the `gpt-image-2` skill these are saved as reusable prompts for your own GPT Image 2 / host image tool. Prompt copies are saved under `assets/garden-gpt-image-2/prompt/` in this repo. Generate at 9:16 portrait. All three briefs forbid readable text and logos on purpose: real UI comes from your screen capture, and fake interface text ages badly and reads as an ad. **Update:** the 3 prompts were submitted to the host image tool in the gap-closure pass and all failed on billing (empty OpenCode API balance for that model); no images were saved. See "Gap-closure rerun" for the unlock steps.

**Image 1 — Faceless scrolling problem shot (Format A/B hook background). Use as a still with push-in under hook A1/B2.**

```
Vertical 9:16 cinematic photograph, faceless movie-night scene: hands holding a smartphone in the lower third of frame, thumb mid-scroll, out-of-focus television glow filling the dark living room background with soft rows of colorful blurred poster art (no readable titles, no logos, no text anywhere), warm lamp light from the left, popcorn bowl on a couch blanket edge, shallow depth of field, moody blue and amber color grade, large calm negative space in the upper center third reserved for adding caption text later, photorealistic, no faces visible, no brand logos, no readable text, no watermark
```

**Image 2 — Two people, two phones, shared-list moment (Format B hook background).**

```
Vertical 9:16 cinematic photograph shot from behind a couch, two pairs of hands only visible, each person holding a smartphone showing a blurred grid of movie posters (abstract colors only, no readable titles, no text, no logos), dark cozy living room, television glow in the blurred background, blanket and popcorn between them, warm practical light, sense of a couple deciding together without showing faces, shallow depth of field, photorealistic, no faces, no readable text, no brand logos, generous negative space in the upper center for caption text
```

**Image 3 — Aesthetic card backdrop (Format C background plate). Composite your real exported card over the phone screen in your editor.**

```
Vertical 9:16 moody lifestyle photograph: a smartphone standing upright in the lower center of frame on a dark wooden media shelf, its screen showing an abstract colorful collage of blurred movie-poster art with no text and no logos, film posters as soft blurred color shapes on the wall behind, fairy-light bokeh, deep shadows, premium cinematic color grade with teal and warm amber accents, clean empty negative space across the top half of the frame for overlaying a real app card and caption later, photorealistic product photography, no people, no readable text, no logos, no watermark
```

Usage: generate → drop into CapCut/Premiere under your burned-in caption → add slow push-in (Format A image 1, Format C image 3) or a 2s hold then hard cut to real UI (all three). Never present a generated backdrop as a real BingeWise screen.

### 4.5 Image-to-video variants (optional, `video-prompting` rules)

If you animate Image 1 or 3 with a video model, prompt motion only and keep the image as anchor: "slow 5% push-in over the full clip; thumb scrolls once near the start then stops; television glow flickers subtly; camera locked otherwise; no new objects, no text appears." Keep parameters (duration, size) outside the prompt text unless your model's schema requires timing. Generate faceless plates only; do not animate a fake UI.

---

## Gap-closure rerun (2026-12-10, second pass)

User approved closing the gaps listed in the previous audit. Results by gap:

**Reddit channel added properly.** `agent-reach add reddit` succeeded: OpenCLI 1.8.7 installed (prefix `~/.agent-reach/tools/npm-global`), channel status unverified, no login performed (login only if a task later requires it). One test of the site backend (`--backend opencli`) returned `UPSTREAM_BROKEN` (HTML returned where JSON was expected). Per skill rules this was not retried in a loop. The public-web backend remains the working Reddit path and is what §1.2R quotes came from. In plain terms: Reddit's site-search path is temporarily not working; public page reads still work.

**YouTube rate limit: one retry attempted, still limited.** The `RATE_LIMITED` hint on 2026-12-10 05:41 asked for 3,571 seconds (until about 06:41 CST). At 07:12 CST the entrepreneur-video subtitle (`M1fmQ7G3uwM`) was retried exactly once via `agent-reach youtube subtitle` and returned `RATE_LIMITED` again (HTTP 429 from YouTube). Per skill rules: stopped, no loop retries, no backend switch. That subtitle remains **Not retrieved**; the description line in §1.2 is the only text used from this video. Further attempts should wait for a fresh session/IP situation, not repeated polling.

**Performing Airbuds/Locket TikTok clips measured (4 clips, downloaded locally for structure analysis only, frames viewed).** Inspector "transition starts" below are detected transitions, not necessarily hard cuts.

| Clip (official accounts) | Length / format | Transitions (measured) | First frame (viewed) |
|---|---|---|---|
| Airbuds @airbudswidget `7530314570137734430` | 6.41s, 1080×1920, 30fps | **0 cuts** — single shot | Creator full-frame dancing/posing, centered text: "This is ur sign to comment your Airbuds username and get fun mutuals" |
| Locket @locketcamera `7717438346976398606` | 4.62s, 1080×1920, 60fps | **0 cuts** — single shot | Creator in yellow chair holding phone, top text: "POV: sending best friends on their dream trips is a full time job" |
| Airbuds @airbudswidget `7681082369725451551` | 21.71s, 1080×1920, 30fps | **22 transition starts** (~1.0s avg segment), no regular beat grid | Airbuds Inbox UI with "Versus" feature card, creator face overlay, caption: "There's a new feature on airbuds out called versus" |
| Locket @locketcamera `7386770229654768939` (tutorial) | 14.53s, 1080×1920, 30fps | **12 transition starts** (~1.2s avg segment), no regular beat grid | Hands holding phone with pink screen text: "Cool widget you need to try with your besties" |

**Updated pattern (replaces any single-pace claim in §2.2):** these four performing-official clips use only two shapes. (a) *Single-shot loop* (Airbuds 6.4s, Locket 4.6s): zero cuts, artefact or creator in frame 1, text hook does all the work, built to loop. Map to Format C. (b) *Jump-cut feature/tutorial* (Airbuds Versus, Locket tutorial): irregular transitions averaging roughly 1s, cut to phrases/UI changes, no measurable beat grid. Map to Format A reaction taps. The long-hold VO pacing of the Stream Squad demo (§2.1R) is a third shape for explained steps. Still unmeasured: audio type per TikTok clip (no transcript pulled), and view counts for these specific TikTok posts (not retrieved; "performing" here means official-account posts surfaced by search as popular/representative, not audited view numbers).

**Teardown collectors run (`teardown.mjs`, copied locally because the symlinked skill path broke its entry check).** Raw outputs saved in `video/teardowns/<domain>/` (`detect.json`, `site.json`, `ads.json`, `dns.json`, plus Serializd `urls.csv`), pulled 2026-12-10.

- **Serializd:** sitemap returned 20,000 URLs — 19,996 under `/show` plus 4 `/blog`. Observed: templated show pages at scale (consistent with TMDB-sourced programme pages). Detect heuristic top pack: mobile-apps-games.
- **Letterboxd / JustWatch:** `site` command returned 0 URLs (sitemap not retrieved by the script; this is *not* proof they lack sitemaps). Detect heuristics were weak/misleading (JustWatch scored real-estate/manufacturing false positives) and should be ignored without human confirmation — the heuristic is a lead, not a classification.
- **Ads:** `ads` command returned ad-library search links only (Meta, Google Ads Transparency, LinkedIn, TikTok). No active-ad observations; that requires the paid `sc-ads` path (ScrapeCreators key), which was not used ($0 spend this run).
- **DNS (Observed TXT records):** all three use Google Workspace mail. Serializd also Mailgun, DMARC `p=none`. Letterboxd: Zendesk mail, verifications including Apple, Meta Business, Anthropic. JustWatch: Amazon SES mail, verifications including Anthropic, Pinterest, Microsoft 365, RevenueCat. A domain verification record is an observed DNS fact only; do not infer partnerships or product usage from it.
- **Not run:** `stack`/`hero`/`history` (Wayback timelines), `reviews` (App Store), `jobs`, and any traffic estimation (no paid SEO tool connected). No `traffic.csv`/`moves.csv` curve was built, so no growth-inflection claims are made.

**Backdrop images: attempted, failed, not generated.** All 3 `gpt-image-2` prompts (§4.4) were submitted to the host image tool (Mode B). All 3 jobs failed with the same billing error: the model used (`opencode/gemini-nano-banana-3`) bills against OpenCode API balance, which is empty, rather than a Go subscription. No image files were saved to `assets/garden-gpt-image-2/image/`. Unlock paths: add balance at the billing link in the error, or switch the image model to an OpenCode Go model (look it up with a models search filtered to image type and your own provider), then re-submit the saved prompts. Until then the three prompt files in `assets/garden-gpt-image-2/prompt/` remain the deliverable, exactly as §4.4 states, and no generated backdrop should be treated as available footage.

## Production & measurement checklist

1. **Film first (status 2026-12-11):** A1 (anime web capture — ready), B1 (manual shared-list recording — manual only, choreography gap), C1 (exported cards slideshow via engine pipeline — ready). One niche each. Muted-first QA on each.
2. **This week:** cut 5 hook variants per winning format from the matrix above. Change one variable per variant. Keep the repo cadence: volume first, polish second.
3. **Measure:** 2-second hold/swipe-away rate, completion rate, saves and shares per 1,000 impressions (compute as saves ÷ impressions × 1,000; label your computation, platform counts stay raw), profile taps to `bingewise.net`, and comment quality (count comments naming a title or a partner situation — those are demand signals, not vanity volume). Decide the winner on saves/shares + profile taps, not views alone.
4. **Remaining research gaps after the gap-closure pass (see that section):** (a) YouTube *comments* remain unavailable — Reach's YouTube channel exposes read/search/subtitle/transcribe only, no comments action; Reddit public-web reads (§1.2R) are the comment source. (b) Entrepreneur-video subtitle (`M1fmQ7G3uwM`) still missing after one post-window retry at 07:12 CST on 2026-12-10 returned HTTP 429 again — do not keep retrying; PinpoinTV has no captions to retrieve. (c) TikTok cut structure now measured for 4 official Airbuds/Locket clips plus the Stream Squad demo — still missing per-clip view counts and audio transcripts for those TikToks. (d) Backdrop images not generated (host image model billing error; user instructed to skip images on 2026-12-10, so no further attempt — prompts remain saved in `assets/garden-gpt-image-2/prompt/` if wanted later). (e) Re-check every stat in §1.2 against its primary source before any public or paid use.
5. **Automation backlog (status 2026-12-11):** silent/no-TTS render toggle — still open (watcher always TTSes); automated watchlist/share choreography — still open (blocks Format B batching only); automated mobile Story-card choreography — partly superseded by studio card export + slideshow pipeline for Format C, mobile capture choreography still open. None of these block A1/C1 today.

## Sources (accessed 2026-12-10)

- YouTube titles/descriptions via search index: `X9uqyjDPoIY`, `tXd5fdWHmLA`, `IhRORyXPtmc`, `A7i8IYvNoZA`, `YTN0Po4mZ_I`, `EFe9Nj5wIPc`, `M1fmQ7G3uwM`, `fwOkgWnZypw`; TikTok `@nosmadafilms` 7681659889495657760, `@danielfilmtherapy` 7535859526730337549.
- Reddit: r/movies `1sbriry`, `10lddds`, `1695f9z`; r/tvshow `1sh37j2`; r/CasualConversation `1uebafu`; r/AskReddit `191n0za`; r/cordcutters `viv692`; r/Serializd `1t8cuy8`; r/netflix `lx03tm`.
- Reviews: Trustpilot, justwatch.com.
- Studies/reporting: Fortune (UserTesting/Talker, Dec 2024); QuestionPro "Golden Age of TV" research page; HuffPost streaming-fatigue explainer citing Gracenote 2025 (updated Oct 2026); Deadline/Nielsen Total Audience Report summary (2019, context only).
- Competitors: serializd.com (fetched homepage/FAQ); Letterboxd tagline via search index (direct fetch 403); Business Insider on Airbuds (widget, Sunday recap, TikTok virality); Shortimize Airbuds 300/day analysis (secondary); Entrepreneur + AppFigures on Locket launch/downloads; 1stCollab Locket case study (vendor-reported); ScreenRant Letterboxd opinions roundup quoting Reddit.
- Repo ground truth: `/Users/ayoon/Documents/bingewise-autopublish/VIDEO_TYPE_PRODUCTION_PLAN.md`, `README_WEB_CAPTURE.md`, `lookbook.web.yaml`, `assets/hooks/` listing.
- Rerun (2026-12-10, Agent Reach 1.6.1): `agent-reach youtube read/subtitle/search` for the 10 videos in §1.1R (yt-dlp backend; views/durations as retrieved that day); `agent-reach reddit search/read` (public-web backend) for r/movies `1sbriry` and r/Letterboxd `1xbe1dq`; Stream Squad demo downloaded locally (structure analysis only) and measured with ffmpeg + `motion-showreel` `inspect.mjs grid`. Rate-limit responses stopped further YouTube calls that day.

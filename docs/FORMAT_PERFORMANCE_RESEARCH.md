# Format & Structure Performance Research (2026-12-22)

Question: do the planned video types (Type 1–5) and their structures have external
evidence of performing well on short-form platforms?

## Method & limits

- **Agent Reach 1.6.1** (read-only):
  - `youtube search` via yt-dlp worked (competitor/app searches).
  - `web search` / `web read` via Exa worked for the first calls, then returned
    `RATE_LIMITED` (wait ~1h); stopped there.
  - `reddit search` failed with `UPSTREAM_BROKEN` and was not retried.
  - TikTok/Instagram channels are not installed; direct TikTok/IG post metrics
    could not be pulled through Agent Reach.
- **Built-in web search/fetch** used to read public benchmark pages after
  Agent Reach web rate-limited.
- **Skills used:** `agent-reach`, `reverse-engineer-marketing` (evidence
  labelling / no unsupported claims), `ab-testing` (test design).
- **Evidence labels:** Observed = directly stated in a linked public source.
  Inferred = reasoned from observed data. Not found = looked, not available.
- **Caveat:** most benchmark pages are marketing/content sites or vendor
  datasets, not audited platform data. Treat numbers as directional targets,
  not guarantees. No direct performance data exists for BingeWise videos yet.

## Useful public benchmarks (Observed)

### Hookonomy — app videos (updated 2026-11-09, n=50 viral app videos)
Sources:
- https://hookonomy.com/guides/tiktok-engagement-benchmarks
- https://hookonomy.com/guides/how-to-market-an-app-on-tiktok
- https://hookonomy.com/guides/screen-recording-app-ads

- Organic medians: like rate 7.5%, share rate 0.81% (top quarter >1.3%),
  save rate 1.5% (top quarter >2.7%), comment rate 0.03%.
- Paid ads reached more (median 12.4M views vs 1.6M organic) but earned less
  per view (share 0.21%, save 0.74%, like 5.2%).
- Median length: 23s organic, 24s all; 20/50 videos were ≤20s.
- 44/50 hooks never named the app; they opened on a regret, question, number
  or feeling, with the product as the payoff.
- 25 of 35 organic videos came from accounts with <10k followers; 15 passed 1M
  views.
- Filming the device (19 videos, median 2.5M views, 26s) vs direct screen
  recording (11 videos, median 1.3M views, 23s).
- Direct recordings should stick to one interaction/flow, 15–25s; avoid
  multi-screen tours; cut loading/waiting; captions outside the demo UI.

### Gummble Ads — 25,395 mobile app short-form ads, 642 apps (data 2026-12-09)
Source: https://gummbleads.com/benchmarks

- 75% use face-to-camera creator presence; 90% feel organic with soft/no hard
  CTA; median ad length 10.2s; median first app UI reveal 3.2s.
- Median views by format (observed from catalog sample):
  - Text + cooking/chores: 425,724
  - Lock-screen reveal: 275,000
  - Text story → screen proof: 273,642
  - Acted sketch: 265,990
  - Reacts to the app: 248,364
  - Problem → app answer: 227,700
  - Screen demo: 192,659
  - Explainer + screen: 184,053

### JustViral — 19,243 viral TikToks from 4,748 small-account apps (updated 2026-11-28)
Source: https://getjustviral.com/en/research/tiktok-viral-video-study

- Median viral video: 256K views; under-15s 309K, 15–30s 311K.
- Formats: person reacts to app 345K; lock-screen reveal 324K; text story →
  screen proof 301K; acted sketch 285K; screen demo 281K; problem → app answer
  248K; explainer over screen recording 218K.
- Showing the app barely changes median views (257K with vs 256K without) but
  lowers engagement (5.5% vs 6.9%); 63.5% of viral app videos still show the
  app. Lead with a person, reaction or story, not a feature tour.
- Hook types: POV 295K, shock 286K, story 275K, relatable problem 256K.

### Motion Creative Benchmarks 2026 (via summary at afrikcru.com, 578,750 Meta ads)
Source: https://afrikcru.com/video-ads-that-sell-2026/

- Format hit rate (share of ads that became winners): unboxing 9.8%, offer
  first 8.6%, demo 8.1%, testimonial 6.5%, celebrity 5.9%.

### Genyad — app install ad creative (updated 2026-10-17)
Source: https://www.genyad.com/post/app-install-ad-creative

- First two seconds should show the app's payoff in motion, not a login,
  onboarding carousel, empty state or logo.
- Hook-rate medians: TikTok 33%, Meta Reels 31%, Meta feed 26%, YouTube
  in-stream 22%. Meta Reels median CTR 1.78%; TikTok 0.84%.
- Crop/scale UI for feed legibility; show the tap; keep captions out of the
  demonstrated UI.

### Artifact/share-card evidence (Observed)
- Spotify Wrapped: 438M listening receipts shared in 2024; 200M+ users in
  first 24 hours in 2025; 2020 launch coincided with +21% app downloads in
  first week (multiple sources: ourcasestudy.byspotify.com, Billboard,
  The Conversation). Mechanism: personal identity/status artifact users share.
- Letterboxd Wrapped 2025: #LetterboxdWrapped spread across X, Instagram,
  TikTok; millions of shares reported in first 48 hours (secondary reports;
  treat absolute share count cautiously).
- Category activity: multiple new movie-picker/shared-watchlist apps exist
  and market on Instagram/TikTok (Wecide, Pickovie, PopSesh, Spool It,
  ReelOnes). Polished official promos can have tiny reach (observed: Wecide
  official promo 2 views on YouTube; PinpoinTV 23 views / 16s).

### Sound-off / silent evidence
- Verizon Media + Publicis survey (n=5,616 US consumers, 2019, cited by 2026
  source): 69% watch sound-off in public; 80% more likely to watch an entire
  video when captions are available.
- FrameNotion (2026-10-09): no reliable industry-wide muted benchmark; build
  own sound-on vs sound-off baseline.
- Agniverse Media (vendor planning ranges, updated 2026-12-03): organic
  view-to-install by format — slideshow 0.2–0.4%, long-text/silent UGC
  0.3–0.6%, reaction 0.4–0.8%, talking head 1–2%. Project power law: 8 of 34
  hooks produced >85% of views; 1–3% of posts break out.
  Source: https://agniverse.co/ugc-content-benchmarks

## Per-type verdict

| Type | Planned structure | Evidence fit | Verdict |
|---|---|---|---|
| **Type 1** Problem → onboarding payoff → feed | hook → mood picks → Vibe reactions → Recommended reveal → feed/explore → end card | Fits "problem → app answer" (227.7K median) and "screen demo" (192.7K). But onboarding/entry screens in the first 2s are called out as weak (Genyad); app UI norm reveal is 3.2s (Gummble); our Recommended payoff lands ~6.1s into a 16s cut. | **Promising, but current ordering likely underperforms.** Test reveal-first / compressed-onboarding cut. |
| **Type 2** Output-first story card | card full-frame first → variant cycle → question end frame | Strongest evidence: Spotify Wrapped / Letterboxd Wrapped proved identity artifacts drive shares; lock-screen reveal 275K and text-story→screen-proof 274K medians; offer-first/artifact-first beats demo hit rate (Motion). | **Strongest planned bet.** Keep artifact in frame 1; no logo intro; make card look like a personal flex. |
| **Type 3** Silent visual reveal | same onboarding payoff, no TTS, music + captions | Sound-off viewing is real, but silent/long-text UGC converts lower (0.3–0.6% vendor range vs talking-head 1–2%), and pure screen demo/explainer medians trail human/artifact formats. | **Useful variant, not primary bet.** Keep captions/hook text and test voiced vs silent. |
| **Type 4** Collaborative watchlist (Format B) | live-action/stock hook → two-account shared list → partner add → payoff | Pain is validated (many competing couples/shared-list apps). Human/hands/acted framing is what travels: filmed device median 2.5M vs direct screen 1.3M; acted sketch 266K; 75% of scaling ads face-to-camera. Polished UI-only promos (Wecide) had near-zero reach. | **Good angle, execution risk.** Needs real couple/hands/UGC framing, not just two clean screen recordings. |
| **Type 5** Live-action context → one UI action | real-world opener → search → detail → save/track | Matches one-flow rule, "context then app payoff", and filmed-device preference; text-story→screen-proof is 274K. No direct movie-app data for this exact type found. | **Directionally sound, least directly proven.** Strong when opener feels real, weak if stock/generic. |

## Overall read

1. **The portfolio is directionally sensible, but Type 2 and human-context
   Type 4/5 are better supported than pure onboarding Type 1/3.**
2. **The biggest structural risk is in Type 1:** the hook promises a payoff,
   then the viewer gets mood tiles and Vibe Check onboarding before the
   Recommended-For-You payoff. Benchmarks say show the payoff/app outcome
   within ~2–3s (Gummble app reveal median 3.2s; Genyad first-2s rule). Test a
   reveal-first cut: hook → actual picks/reveal → feed → end card, then compare
   against the current mood/Vibe story.
3. **Mood picker + Vibe Check specifically are not externally validated as
   ad-worthy footage.** They may be a nice product story, but treat them as
   an experiment, not the default. Compress them to ≤1.5–2s or move after the
   payoff.
4. **Format-first works** (Type 2): put the artifact/share card in frame 1;
   Spotify/Letterboxd plus Gummble lock-screen-reveal data support it.
5. **Human presence lifts the odds** (Type 4/5): filmed device > direct
   screen recording; creator/hands/real context outperforms clean UI promos.
6. **One flow per clip:** Hookonomy's 11 direct recordings each stick to one
   flow/interaction; our current Type 1 combines mood pick + Vibe + reveal +
   feed + explore. Split or cut.
7. **Volume matters:** organic UGC outliers are 1–3% of posts (vendor data);
   winners are found by testing many variants. Do not judge the format from 1–3
   videos.
8. **Post organically first, then boost winners** (Hookonomy: organic earns
   higher engagement per view; paid adds reach but lower per-view rates).

## Suggested next test (before scaling)

Pre-commit to a small matrix, one variable at a time, same niche/anime + hook:

- **A (control):** current type1 (hook → mood → Vibe → reveal → feed → end card)
- **B (reveal-first):** hook → Recommended reveal → feed → end card
- **C (compressed onboarding):** hook → mood pick + reveal (≤2s onboarding) → feed → end card
- **D (artifact-first, Type 2):** watchlist story card full-frame → variant cycle → question end frame
- **E (human-context, Type 4/5):** creator/couple/hands opener → one action → payoff

Metrics to track per variant (24h and 7d):
- Primary: saves + shares per 1,000 impressions (or cost per install/link click if paid)
- Leading: 2s/3s retention / hook rate (TikTok median target 33%, top quartile ~44–45%), average watch %, completion
- Guardrails: negative feedback, comment quality, CTA clicks
- Benchmarks for context: Hookonomy organic medians save 1.5% + share 0.81% of views; top quarter share >1.3%, save >2.7%.

Minimum sample before decisions: 3–5 videos per variant; organic 1–2K views
per variant for directional engagement; paid split $10–20/day/variant for
5–7 days if organic volume is too small. Pre-register stop/win rules.

## Implemented changes (2026-12-22)

Based on the evidence above, the pipeline now defaults to the research-backed
improvements:

- **Type 1 / Type 3 default edit variant = `react_to_reveal`**
  (`TYPE1_EDIT_VARIANT`, config.py): hook (≤1.5s) → up to 2 Vibe “Love it” taps
  (~0.9s each) → Recommended-For-You reveal (~3s) → feed excerpt (~5s), no
  onboarding forms/explore. Payoff lands ~3.5s (target ≤4.5s). Set
  `TYPE1_EDIT_VARIANT=full` to render the previous mood+Vibe+explore control.
- **Visible tap indicator** injected by `WebController` (pointer ripple) so
  taps show cause and effect.
- **Muted-first captions** for Type 1/3: hook pain-point overlay at 0.1s
  (first frame), `Your picks, in two taps.` at reveal, `Your feed, built from
  your picks.` at feed start.
- **Web lookbook slug style aliases + pain-point overrides** for anime / horror
  / romcom / sci-fi / thriller, so music/caption/pain text resolve instead of
  falling back to neutral defaults.
- **Hook assets for all five web niches** under `assets/hooks/*_feed_hook.mp4`
  (2s, 1080x1920, 30fps, no overlay so styler text stays legible).
- **Evaluation additions:** `payoff_reveal_timing` warning (`payoff_late`),
  Type 4 `type4_captions` + `hook_beat`, Type 5 `hook_beat`; edit variant is
  recorded in the report metrics.
- **Smoke render:** re-rendered the latest anime capture with the new variant →
  11.5s, 1080x1920, 30fps, PASS (97 with no TTS in smoke run; 100 with TTS).

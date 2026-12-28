# Stock footage library (organized by video type)

Free stock clips for slots you can't or don't want to film — hook openers,
framing shots, and green-screen phone clips to embed real pipeline recordings
into. Replaces manual filming for Type 4/5 framing and AI plates (real filmed
stock: no AI labeling, no uncanny hands). Downloaded 2026-12-11 at 720p
(1280×720 h264 unless noted) — crop center to 9:16 for portrait slots;
the edit pipeline (`produce()`) assumes all sources share resolution, so
normalize mixed sets with `ffmpeg_processor.center_crop` first if needed.

**License:** Mixkit Free License as listed on each source page (free for
commercial use incl. social/monetized video; verify current terms at the
source links, keep this file with the assets, do not redistribute clips
standalone). Total: 10 clips, ~36 MB.

## type1-hooks/ — problem-moment openers (Type 1 hook slots, Format A)
| File | Duration | Source | Use |
|---|---|---|---|
| `mixkit_bored_woman_tv_remote.mp4` | 6.5s | https://mixkit.co/free-stock-video/bored-woman-flips-tv-channels-on-sofa-with-remote-12942/ | Bored channel-flipping = the 30-minutes-scrolling pain, straight trim to 2s hook |
| `mixkit_upset_couple_tv.mp4` | 12.5s | https://mixkit.co/free-stock-video/an-upset-couple-while-watching-television-42971/ | Argument-frustration variant; also usable as Type 4 alt framing |

## type2-artifact/ — story-card artifact shots (Format C / Type 2)
| File | Duration | Source | Use |
|---|---|---|---|
| `mixkit_smartphone_on_table.mp4` | 7.7s | https://mixkit.co/free-stock-video/smartphone-on-a-table-214/ | Phone-on-table artefact shot; perspective-warp exported card into screen |
| `mixkit_smartphone_greenscreen_desk.mp4` | 10.4s | https://mixkit.co/free-stock-video/smartphone-with-a-green-screen-on-a-desk-setup-100069/ | Desk setup with green screen — chroma-key the real card/recording in |

## type4-framing/ — word-of-mouth framing slots (Format B / Type 4)
| File | Duration | Source | Use |
|---|---|---|---|
| `mixkit_couple_sofa_movie.mp4` | 17.2s | https://mixkit.co/free-stock-video/cute-couple-watching-a-movie-on-a-sofa-4858/ | Couch framing plate: hook slot in `video/edit/format_b.py`, cut to fullscreen recording at 2s |
| `mixkit_hands_phone_greenscreen_swiping.mp4` | 12.0s | https://mixkit.co/free-stock-video/holding-a-phone-with-a-green-screen-and-swiping-45345/ | "Partner adds" slot: key the real add-action recording onto the green screen |
| `mixkit_hands_cellphone_tracking_green.mp4` | 13.1s | https://mixkit.co/free-stock-video/hands-using-a-cellphone-with-tracking-point-on-a-green-28300/ | Same, with printed tracking points for handheld replacement |

## type5-openers/ — live-action context openers (1–2s trims)
| File | Duration | Source | Use |
|---|---|---|---|
| `mixkit_man_scrolling_phone_tv.mp4` | 11.4s | https://mixkit.co/free-stock-video/man-scrolling-a-phone-in-front-of-a-television-32454/ | "Scrolling instead of watching" opener → cut to real search→save payoff |
| `mixkit_couple_horror_cinema_popcorn.mp4` | 7.6s | https://mixkit.co/free-stock-video/couple-watching-a-horror-movie-in-a-cinema-with-popcorn-100281/ | Cinema-popcorn mood opener (horror niche) |

## backgrounds/ — atmosphere plates & stills source
| File | Duration | Source | Use |
|---|---|---|---|
| `mixkit_audience_theater_popcorn.mp4` | 13.2s | https://mixkit.co/free-stock-video/audience-engrossed-in-movie-at-theater-with-popcorn-and-drinks-100280/ | Theater-audience atmosphere; frame-grab stills for backdrops/end cards |

Stills: no suitable commercial-license ≥1200px images came back from
Openverse under movie-night queries (2026-12-11 attempt) — frame-grab from
the clips above when a still plate is needed (e.g. `ffmpeg -ss <t> -frames:v 1`).

**Not downloaded (bot-blocked direct fetch — grab manually in a browser if
wanted):** Pexels "Hand Holding Cellphone with Green Screen" (1080×1920
portrait, 8s) — https://www.pexels.com/video/hand-holding-cellphone-with-green-screen-12039562/
Pexels/Pixabay return 403 to scripted clients; Mixkit CDN does not.

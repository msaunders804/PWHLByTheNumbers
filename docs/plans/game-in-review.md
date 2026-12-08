# Undertow Sports — Game in Review: Automated Per-Game Pages

Dec 7, 2026 · Megan · Extends [undertow-site-roadmap.md](undertow-site-roadmap.md) (the `/games/<date>` page, Phase "Games")

## Summary

Every PWHL game gets its own page on undertowsports.com within an hour of the final horn, built with no human work. It answers three questions in order: **what happened, why, and what it means.** It is the per-game version of "What We Learned": What We Learned is one take per team per week, and Game in Review is the full breakdown of each game that those takes come from.

What makes it worth reading over the league's box score is the same edge the roadmap names: **the model layer.** That means the pregame win probability, the playoff-odds swing, the goalie's performance against expectation, a shot map, and a set of automatically detected storylines ranked by how interesting they are. The box score is in there too, at the bottom.

Top recommendations:

1. **Start saving pregame predictions now.** A game review's best hook ("Vancouver had a 31% chance and won") is only honest if the prediction was saved *before* the game. Nothing in the pipeline stores one today, and every game played before we start is lost for this purpose.
2. **Ingest play-by-play.** The `pxpverbose` feed has every shot with x/y coordinates, shot quality, shooter and goalie, plus hits, faceoffs and blocks, all timestamped. It's the raw material for the shot map, momentum chart and per-player detail. We currently keep only box-score totals.
3. **Build storyline detectors, not prose.** Rules like "goalie steal" or "comeback from 2 down" are scored and ranked, and the page leads with the top three. This is what makes the page feel written without anyone writing it, and it feeds the weekly What We Learned directly.
4. **Make one game-review JSON the single source of truth.** The web page, the share card, the TikTok slide, the What We Learned digest and the newsletter all read it. Nothing recomputes its own numbers.
5. **Keep the human layer optional.** An optional one-line take per game, with a Claude draft available. Pages publish without it, following the roadmap's 24-hour rule.

## What the page looks like

The page is built for a phone and scanned top-down. The first screen answers "who won and why should I care" in about five seconds; the rest is depth for the fans who want it.

| # | Section | What it shows | Source | Why fans care |
|---|---|---|---|---|
| 1 | **Header** | Final score, OT/SO, date, venue, attendance, three stars, team logos | Game summary | The answer, instantly |
| 2 | **The story** | Auto headline + top 3 storylines (see detectors below), optional human line | Detectors | The "why", in plain words |
| 3 | **Win probability** | Pregame win % for each team; an "upset meter" when the underdog wins | Stored pregame prediction | The model hook nobody else has for the PWHL |
| 4 | **What it means** | Playoff % before → after for both teams, standings move, the clinch/elimination math when it matters | Odds snapshots | Turns one game into the season story |
| 5 | **Game flow** | Cumulative shot attempts over 60 min for both teams, goals marked, power plays shaded | Play-by-play | Shows momentum at a glance; settles "who actually played better" |
| 6 | **Shot map** | Every shot by location, goals highlighted, split by team | Play-by-play x/y | Shareable, visual, and rare in women's hockey coverage |
| 7 | **Scoring summary** | Each goal: period, time, scorer, assists, PP/SH/EN/GWG tags, plus a highlight timestamp when we have one | Game summary + clip log | Ties the page to the video content |
| 8 | **Goalies** | Saves, SV%, goals saved vs. a league-average goalie on the same shots, career comparison | Goalie stats + GSAA module | Goaltending decides most PWHL games; this quantifies it |
| 9 | **Special teams & the grind** | PP/PK, faceoff %, hits, blocks; period-by-period shots and goals | Game summary | The "how" for fans who like the details |
| 10 | **Player standouts** | Top 3 per team by a simple game score (points, shots, blocks, faceoffs, TOI) | Player lines + TOI | Gives every player page a game log entry, which helps search |
| 11 | **Milestones & firsts** | First PWHL goal, franchise firsts, career milestones, streaks | Records job | Celebratory and positive; the series' tone |
| 12 | **Season series** | Head-to-head so far this season, next meeting | Games table | Gives a reason to come back for the rematch |
| 13 | **Box score** | Full skater and goalie lines, collapsed by default | Game summary | Completeness, without leading with it |

Each section hides itself when its data is missing. Early-season pages simply omit "What it means" until the odds history exists, rather than showing an empty box.

**Tone:** positive first, like What We Learned. Detectors lead with what went *right* for each team (the bright spot from a loss), and concerns are shown as numbers, not judgments.

## Storyline detectors

The detectors are the core of the automation. Each one is a rule with a threshold, returns a short templated sentence plus the numbers behind it, and carries a priority score. The page shows the top three, and **at least one per team**, so the losing side always gets its bright spot.

| Detector | Fires when | Example output (Opening Weekend where real, otherwise illustrative) | Priority |
|---|---|---|---|
| Upset | The winner's pregame win % was under 35% | "Vancouver had a 31% chance. They won anyway." | High |
| Goalie steal | Winning goalie SV% ≥ .940 while outshot by 8+ | "Kristen Campbell stopped 32 of 34 to steal it." | High |
| Comeback | The winner trailed by 2+ | "Toronto erased a 2-0 hole on the road." | High |
| Late heroics | The game-winner came in the last 2:00 of regulation or in OT | "Claire Dalton ended it 49 seconds into OT." | High |
| Franchise first | First goal, win, shutout or point for a team (expansion year especially) | "Maggie Connors scored the first goal in Sea Lions history." | High |
| Debut | A player's first PWHL goal or point | "Sara Swiderski: two goals in her first PWHL game." | Medium-high |
| Multi-point night | 3+ points, or a hat trick | "Sarah Fillier: two goals, including the winner." | Medium |
| Shot domination | One team took 60%+ of the shots (bright spot when they lost) | "San Jose outshot Minnesota 32-23." | Medium |
| Special teams decided it | The game-winner was a PP goal, or a team scored 2+ more PP goals than its opponent | "Montreal's lone goal came on the power play." | Medium |
| Odds swing | A team's playoff % moved 8+ points | "Their playoff odds jumped from 52% to 63%." | Medium (High late season) |
| Big crowd | Season-high or venue-record attendance | "17,435 at SAP Center, the biggest crowd of the weekend." | Low-medium |
| Streak | A win or point streak reaches 3+, or a streak is snapped | "That's 4 straight wins." | Medium |
| Milestone | A round career number (25/50/100 points, 10/25/50 goals, first shutout) | "Her 50th career PWHL point." | Medium-high |
| Period surge | One team outshot the other by 10+ in a single period | "San Jose threw 16 shots at Rooney in the 3rd." | Low |

Rules for detectors:
- **Thresholds live in one config file** so they can be tuned without touching code. Revisit after about 30 games, once there's a sense of how often each fires.
- **Every sentence is template + numbers, never free-written.** This means the page can't state something the data doesn't support.
- **The "debut" detector** says "first PWHL regular-season goal" only when the DB shows no prior regular-season games. This is the same caution as in What We Learned.

## Content beyond the page

The same game-review JSON feeds every channel, so one game produces several pieces of content at no extra cost.

| Output | What it is | Built | Human time |
|---|---|---|---|
| **Game page** | The full page above | Automatically, within an hour of the final | 0 (optional 1-line take) |
| **Share card** | One 1200x630 image: score, headline storyline, win-% bar, Undertow URL | Automatically, with the page | 0 |
| **"Game in 3 numbers"** | A 1080x1920 TikTok/IG slide with the three top storyline numbers | Automatically, saved to Google Drive like the other renders | Pick which games to post |
| **What We Learned digest** | The weekly digest reads the week's reviews and lists every detector that fired per team | Automatically | The existing skill workflow |
| **Clip shot list** | Scoring summary with game-clock times, ready for `/what-we-learned-clips` | Automatically | Find video timestamps |
| **Newsletter block** | "Game of the week" summary: top-priority review of the week | Automatically | Read once |
| **Night summary on /games/<date>** | One card per game with score + top storyline, linking to each page | Automatically | 0 |

**What's good to consume, and why:**
- **Short and visual first.** The headline, win-% bar and shot map work on a phone in seconds and as images on social. Tables come last.
- **Model numbers, not box scores.** Win probability, odds swings and goalie performance vs. expected are what no other PWHL outlet publishes (see the roadmap's competitor table). Box scores are commodity.
- **Stories about people.** Debuts, franchise firsts and milestones get shared by players' families, college programs and hometown accounts. That's free distribution, especially in an expansion year with four new fan bases.
- **A reason to come back.** "What it means" and the season series link each game to the next one.

## Automated pipeline

The pipeline extends the nightly GitHub Action described in the roadmap. On game days it also runs once in the morning to snapshot predictions, and every 30 minutes in the evening so pages appear soon after games end instead of at 10 PM.

```
Game day, morning
  └─ snapshot_predictions   pregame win % for today's games → pregame_predictions table

Game day, every 30 min, 6 PM – midnight ET (and the nightly 10 PM CST run)
  └─ ingest/update          new finals → games, player/goalie stats       (exists)
  └─ ingest_pbp             pxpverbose → shot_events, game_events          (new)
  └─ sync_toi                                                              (exists)
  └─ run_sim (if new finals) Monte Carlo → odds_snapshots(date, team, …)   (exists; add dated writes)
  └─ build_game_review      per new final: facts + detectors → data/reviews/<game_id>.json
  └─ validate_review        scores match DB, PBP shot totals match summary, etc. → fail loudly (SMS)
  └─ render_site            Jinja → /games/<date>/<away>-at-<home>/, /games/<date>, share card
  └─ render_social          "Game in 3 numbers" PNG → Google Drive
  └─ deploy                 static files → Cloudflare Pages
```

Design choices:
- **The prediction must be saved before the game.** `snapshot_predictions` stores the game id, both win %, the model version and a timestamp. The review only shows a win % that was stored before puck drop; otherwise the section hides. This keeps the "upset" detector honest.
- **Store the raw feed JSON** (`gamesummary` and `pxpverbose`) per game. Reviews can be rebuilt when a detector or template changes, without calling the API again, and the HockeyTech feed sometimes corrects stats after the fact.
- **Re-review late corrections.** If a game's summary changes after the page is built (a goal credited to someone else, for example), the nightly run rebuilds that page and notes "updated" on it.
- **Charts render as server-side SVG.** The pages stay static, load fast, and the same SVG becomes the PNG for social through the Playwright render the slides already use.
- **Human take is a file:** `reviews/takes/<game_id>.md`. If it exists at build time it appears under the headline; if not, the page publishes without it. A Claude-drafted take can be generated into that file for approval. `ANTHROPIC_API_KEY` is already in the spotlight workflow, so this pattern exists.
- **Validation is part of the pipeline, not an afterthought.** For example, the sum of PBP shots must equal the summary's shot totals, goals in PBP must match the scoring summary, and the review's score must match the DB. On any mismatch, skip publishing that page and send an SMS through `scripts/notify.py`.

### New data

| Table | Columns (main) | Why |
|---|---|---|
| `pregame_predictions` | game_id, home_win_p, away_win_p, model_version, created_at | Honest win %, upset detector, model accuracy tracking |
| `shot_events` | game_id, period, game_seconds, team_id, shooter_id, goalie_id, x, y, quality, is_goal, is_blocked | Shot map, game flow, future shot-quality work |
| `game_events` | game_id, period, game_seconds, type (hit/faceoff/penalty/goalie change), team_id, player ids | Game flow shading, per-player hits/faceoffs |
| `odds_snapshots` | as_of_date, team_id, playoff_pct, proj_pts, seed_probs | "What it means" deltas and the roadmap's odds-over-time chart |
| `data/reviews/<game_id>.json` | file, not a table | The single source every output reads |

`odds_snapshots` is shared with the roadmap's Odds page, so it's built once for both.

## How it connects to What We Learned

What We Learned stays a weekly, hand-picked set of 12 TikTok takes. Game in Review becomes its research layer:

- The `what_we_learned` digest switches from calling the API live to reading the week's review JSONs. That makes it faster and uses the same numbers as the site.
- The digest lists the detectors that fired for each team, so the weekly takes start from the strongest storylines instead of a raw stat dump.
- Each What We Learned take links to its game page. TikTok captions can point to undertowsports.com/games/… for "the full breakdown".
- The clip log's video timestamps can appear on the game page's scoring summary as "watch the goal" links to the league's YouTube highlight at that time.

## Phases

Each phase ships something usable on its own; later ones only start when the earlier one runs without hand-holding. Hours are rough estimates for evenings and weekends.

| Phase | What ships | Main work | Est. hours |
|---|---|---|---|
| **0. Start the clock (this week)** | Nothing visible, but data starts accumulating | `snapshot_predictions` job + table; `odds_snapshots` dated writes from the sim; save raw feed JSON per game | 4–6 |
| **1. Data + JSON** | `data/reviews/<id>.json` for every game, plus validation | `ingest_pbp` + tables; backfill season 11 PBP; `build_game_review` with header, scoring, goalies, special teams, standouts; `validate_review`; check that shot coordinates are sane (plot a few games against known goals) | 8–10 |
| **2. Detectors** | Top storylines per game, What We Learned digest reads them | First 8 detectors (upset, steal, comeback, late heroics, franchise first, debut, multi-point, shot domination); thresholds config; digest integration | 6–8 |
| **3. Page** | Public game pages + `/games/<date>` cards | Jinja templates, game-flow and shot-map SVG, share card, deploy step, "Updated" stamps | 10–12 |
| **4. Social + extras** | "Game in 3 numbers" slide, remaining detectors, optional takes, newsletter block | Render template, Drive upload, takes file + Claude draft, remaining detectors | 6–8 |

About 34–44 hours in total. Phase 0 matters most because it can't be done later: predictions and odds that weren't saved at the time can't be reconstructed honestly.

## Risks and open questions

| Risk | Mitigation |
|---|---|
| Shot coordinates are unreliable or use an unknown rink orientation | Phase 1 check against known goals; if they're bad, the shot map is dropped and the game-flow chart stays (it only needs timestamps) |
| Early-season predictions look silly (the projection model is deliberately narrow, and wrong in high-churn years) | Show win % as a range or with a note ("early season — blends preseason projection") until about mid-season; the upset detector uses a stricter threshold early |
| Detectors fire too often and every game sounds the same | Priority scores plus a per-week cap on repeated detectors per team; review the firing rates after ~30 games |
| Templated sentences feel robotic | A small set of phrasings per detector, chosen at random but deterministically per game; the optional human/Claude take adds voice |
| HockeyTech changes the PBP feed | Raw JSON is stored; validation fails loudly; pages fall back to summary-only sections |
| Late stat corrections make a page wrong | Nightly rebuild of the last 7 days' reviews; "updated" note |

**Open questions**

- [ ] Should pages go live during the evening (every 30 minutes on game days) or only after the nightly run? Faster is better for social, but it needs the extra scheduled runs.
- [ ] Which prediction powers the pregame win %? Options are the Poisson game model inside `player_projection.py`, or the Bayesian/Monte Carlo blend. Pick one and version it, so accuracy can be tracked over the season.
- [ ] Should Claude-drafted takes appear on the page automatically, or only after approval? The roadmap's rule says human lines are optional; a machine-written line needs a decision.
- [ ] Can we link to league YouTube highlights at a timestamp from the page? That's the clips workflow reused; it needs a check of PWHL media terms, along with the logo question in the roadmap.
- [ ] The roadmap's open questions mention Postgres; the pipeline DB is MySQL (`pymysql` in the workflows). Confirm which DB the site build reads from.

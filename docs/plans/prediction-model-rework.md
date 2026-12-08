# Prediction Model Rework: Playoff Odds and Game-by-Game Predictions

Dec 7, 2026 · Megan · Prerequisite for the Odds page ([undertow-site-roadmap.md](undertow-site-roadmap.md)) and the win-probability sections of [game-in-review.md](game-in-review.md)

## Summary

The current Monte Carlo model isn't ready to publish. After one game per team, it moved some teams' projected points by 4–5 points (Vancouver 45.8 → 50.1, San Jose 43.0 → 38.2), even though one game is 1/30 of a season and San Jose outshot Minnesota 32-23. The cause is structural. Team strength is a weighted mix of standings stats (points %, a power-ranking score, home win %, last-5 goal differential). PWHL history shows those stats carry almost no signal in small samples. They are min-max scaled, so the best team becomes 1.0 and the worst 0.0 after a single game, and the weights were fit by regression on a 6-team season.

**Recommendation:** replace the composite with **one game model** used everywhere: regular-season simulation, playoff series and single-game predictions. It's a Bayesian Poisson goal model (the Dixon-Coles family, which `poisson_model.py` already implements):

1. **It starts from the preseason player projection as a prior** and updates as games are played. The update weights each stat by how reliable it has been in the PWHL: shot share is trusted after a handful of games, goals and save percentage much more slowly, and standings points not at all.
2. **It splits scoring into shots × finishing.** Shot rates are repeatable; shooting % and save % mostly aren't. This is also the most explainable model for content ("they outshot them but ran into a hot goalie").
3. **It models overtime explicitly.** 27% of PWHL games reach OT/SO, but independent Poisson scoring predicts about 19%. That gap misallocates the 1-point and 2-point results.
4. **It carries uncertainty forward.** Each simulation draws team strengths from the posterior instead of treating them as known, so odds aren't overconfident.
5. **It's judged by proper scoring rules** (log loss, Brier, calibration) against simple baselines in a rolling backtest, before anything is published. After that, the running record goes on the site.

Realistic expectations: hockey is among the most random major sports. Good NHL game models land around 0.65 log loss and about 60% accuracy, against 0.693 for a coin flip. The PWHL has more parity, so a model that only modestly beats the baselines is *normal*. The goal is calibrated, honest probabilities, not bold picks.

## What's wrong with the current model

| Issue | Where | Effect |
|---|---|---|
| Strength is built from standings stats (pts %, power-ranking score, home win %, last-5 GD) | `monte_carlo.build_strength_map` | These have near-zero reliability in the PWHL (see below), so the model chases noise |
| Min-max normalization across teams | `_normalize` | After 1 game, every winner is 1.0 and every loser 0.0 on pts %, which creates huge artificial gaps |
| Weights regressed on season 5 (6 teams) | `weights.json` | 7 weights fit on 6 data points; `sv_pct` and `last5_gd` came out exactly 0 |
| Preseason prior fades on a fixed 10-game schedule | `blend_with_preseason_prior` | The same fade applies to every stat, whatever its reliability |
| Home advantage counted twice | `home_win_pct` in strength **and** `HOME_BOOST = 1.08` | Home teams overrated |
| Two different game models | Season: Poisson on strength ratio; playoffs: `s_h/(s_h+s_a)` | Season and series odds are inconsistent with each other |
| Independent Poisson with 50/50 OT | `simulate_once` | Predicts ~19% OT games vs 27% observed |
| Strengths treated as known exactly | Every simulation uses the same strengths | Odds too confident, especially early in the season |
| Validation uses the old 8-team, top-4-overall format | `run_validation` | No current-format backtest |

## What PWHL history says about signal vs. noise

Computed from all 282 regular-season games in seasons 1, 5 and 8 (20 team-seasons). The sample is small, so treat these as order-of-magnitude guides, re-estimated each season, not precise constants.

**League constants**

| | Season 1 (2024) | Season 5 (2024-25) | Season 8 (2025-26) | Pooled |
|---|---|---|---|---|
| Games | 72 | 90 | 120 | 282 |
| Reach OT/SO | 27.8% | 30.0% | 25.0% | **27.3%** |
| Home team wins | 52.8% | 53.3% | 56.7% | **54.6%** |
| Goals per team per game | 2.42 | 2.51 | 2.33 | ~2.4 |
| Shots per team per game | 28.9 | 27.3 | 28.0 | ~28 |

Independent Poisson at 2.4 goals/team gives a 19% chance of a regulation tie, well short of the 27% observed. The tie model needs its own parameter.

**How repeatable is each stat?** This is split-half reliability: each stat measured on a team's odd-numbered games vs. its even-numbered games.

| Stat | Split-half r | Rough "prior weight" (games of evidence before data counts as much as the prior) |
|---|---|---|
| **Shot share** | **0.72** | **~6 games** |
| Save % | 0.32 | ~30 games |
| Goal share | 0.22 | ~50 games |
| Shooting % | 0.07 | ~200 games (treat as luck) |
| Points % | −0.02 | No usable signal in-season |

(The prior weight is k = n(1−r)/r with n ≈ 15 games per half. This is the standard regression-to-the-mean setup.)

**What predicts the rest of a season?** This is the correlation between a stat over a team's first N games and its points % over its remaining games:

| First N games | Points % | Goal share | Shot share | Save % | Shooting % |
|---|---|---|---|---|---|
| 3 | 0.07 | 0.13 | 0.03 | 0.29 | −0.32 |
| 5 | −0.02 | 0.02 | 0.07 | 0.06 | −0.28 |
| 10 | 0.16 | 0.19 | **0.45** | −0.06 | −0.17 |
| 15 | 0.18 | 0.28 | **0.42** | 0.11 | −0.05 |

Takeaways:
- **For the first ~5 games, nothing in-season beats the preseason projection.** The model should barely move.
- **Shot share is the best in-season signal by 10 games.** This matches NHL research, which finds shot-attempt metrics stabilize faster than goals.
- **Standings points are close to useless as an input in-season**, though they're still the output we simulate.
- **Talent spread differs a lot by season.** Season 5's standings were consistent with pure luck. Season 8 had real separation (talent and luck contributed equally after ~18 games). The model should estimate the spread, not assume it.
- **High shooting % early predicts *worse* results later**, which is regression to the mean. Hot-shooting teams should be pulled back hard.

## Recommended model

### The game model (used everywhere)

For a game between home team *h* and away team *a*:

```
expected shots     S_h = league_shots × home_shot_edge × shot_for_h × shot_against_a
expected finishing F_h = league_sh% × finish_h × (1 / goalie_a)
goal rate          λ_h = S_h × F_h          (same for the away side, without home edge)
regulation score   ~ bivariate Poisson(λ_h, λ_a) with a tie-inflation term ρ
if tied            → OT/SO: P(home wins) = 0.5 + τ × (strength gap)
```

- **Each team parameter** (shot_for, shot_against, finish, goalie) is a Bayesian estimate: the **prior** comes from `player_projection.py`'s ratings (attack, goals-against index, team SV%), and the **data** updates it with the prior weights in the table above (shots ~6 games, finishing and save % ~30+). In practice this is a penalized (MAP) fit of the existing Dixon-Coles likelihood, with a Gaussian prior on each log parameter. The fit is the same as in `poisson_model.py`, plus a prior penalty and an extra shots likelihood.
- **Recency:** a time-decay weight on older games (Dixon-Coles ξ) lets strength drift during a season. This is the Glickman-Stern state-space idea in a simpler form. The decay is tuned by backtest, with a long half-life, because PWHL seasons are short.
- **Home edge** is one parameter, estimated from data (prior centered on the 54.6% home win rate). Remove `home_win_pct` and `HOME_BOOST`.
- **Ties:** ρ is calibrated so the model reproduces the ~27% OT rate. The existing `_dc_tau` correction may not be enough on its own; a diagonal-inflated bivariate Poisson is the fallback.
- **OT/SO winner:** start from a coin flip with a small tilt τ toward the stronger team, fit from the ~77 historical OT games and kept small (the 3-on-3 and shootout format is close to random). **Playoff OT is sudden-death 5-on-5 with no shootout**, so use λ_h / (λ_h + λ_a) there.
- **Goalies:** teams reliably start the same goalie as their last game, or announce a change beforehand (confirmed 2026-12-07). So each game prediction uses **the team's most recent starter** by default, with her save-% posterior (`K_GOALIE` = 500 pseudo-shots of prior already exists in `player_projection.py`). An announced change triggers a re-snapshot with the new goalie. Season simulations still use a start-share blend, because future starters aren't known.

**What this does to the Opening Weekend example:** San Jose outshot Minnesota 32-23, so their shot rating rises a little. Their finishing takes a small hit, heavily shrunk. Their projection barely moves, which is the right behavior after one game, unlike the −4.8 points today.

### Season and playoff simulation

- **Draw team parameters from the posterior for each simulation run** (a Gaussian approximation around the MAP fit), then simulate the remaining schedule with the game model above. This is the biggest fix for overconfident early-season odds.
- **Use the same game model for playoff series**, with no shootout. The 2026-27 format is confirmed (2026-12-07): top 4 per conference; round one is 4 best-of-three series (2 per conference); conference finals are best-of-five; the Walter Cup Final is best-of-five. This matches `monte_carlo.py`. The 1-seed still picks its round-one opponent from the 3/4 seeds, as `monte_carlo.py` assumes. The model's version of the pick (the weaker of the two by strength) is a guess at what a team would choose.
- **Tiebreakers:** apply the league's official order ([PWHL tiebreaker procedure](https://thepwhl.com/en/playoff-tiebreaker-procedure)) instead of the current random draw, since ties in points are common in a 30-game season:
  1. points % (only matters mid-season)
  2. regulation wins
  3. regulation + OT wins
  4. total wins
  5. head-to-head points among the tied teams. The first game in the city with an extra game (the "odd game") is excluded. With 3+ teams tied, use the % of available points earned in games among themselves.
  6. goal differential, including OT goals and the shootout winner
  7. goals for

  The simulation therefore has to track each simulated game's result type (regulation, OT or shootout), its score, and both teams. The page names no season; re-check it each year.
- **Write each run's output to `odds_snapshots`** (date, team, playoff %, seed probabilities, projected points with a 10–90% range). That gives the odds-over-time chart and the "what it means" deltas on game pages.

### Game-by-game predictions

The same model produces each game's prediction directly. For every scheduled game, store before puck drop:

| Field | Example |
|---|---|
| P(home regulation win) / P(OT/SO) / P(away regulation win) | 41% / 27% / 32% |
| P(home win overall) | 55% |
| Expected goals each | 2.6 – 2.2 |
| Most likely scores (top 3) | 2-2, 3-2, 2-1 |
| Model version, timestamp, goalie assumption | v2.0, 2026-12-12 09:00, "team blend" |

- **Snapshot job:** runs every game-day morning using each team's most recent starter, and re-runs if a team announces a goalie change. It writes to `pregame_predictions`, which [game-in-review.md](game-in-review.md) Phase 0 already calls for. A prediction is only ever shown if it was saved before the game.
- **What fans see:** a win % for each team, the chance of OT, and an early-season note ("mostly preseason projection").
- **No extra features yet:** no rest days, travel, back-to-backs or streaks. With 282 historical games, every extra parameter is more likely to fit noise than signal. Add a feature only if it improves the rolling backtest.

## Testing it before publishing

Use a **rolling-origin backtest**: for every historical game (seasons 1, 5 and 8), predict it using only data available before that day, including a preseason prior built only from earlier seasons. This is the same idea as `player_projection.py --backtest`, done game by game.

| Metric | What it checks |
|---|---|
| Log loss (win/loss) and 3-way log loss / RPS (home reg / OT / away reg) | Overall probability quality; the main metric |
| Brier score | A second proper score, easier to explain |
| Calibration table (predicted 40–50% → won how often?) | Whether a "60%" means 60% |
| OT rate predicted vs actual | The tie model |
| Season checkpoints (0%, 25%, 50%, 75% of games): projected-points MAE, Spearman, playoff-odds Brier | The simulation layer |

**Baselines to beat:**
- coin flip (0.693 log loss)
- home team only (54.6%)
- preseason projection only (never updated)
- the existing Elo baseline (`elo_baseline.py`)
- the current Monte Carlo composite

**Ship rule:** the new model must beat every baseline on log loss over the pooled backtest, and be reasonably calibrated. Tune the prior strengths, decay and ρ on seasons 1 and 5 and check on season 8 only once, so we don't fit the same 282 games over and over. Don't tune beyond the few parameters listed. Re-run the backtest whenever the model changes, like the existing `--backtest` rule in project memory.

**After launch:** publish a running scorecard on `/methods`: season log loss vs. the coin-flip and home-team baselines, plus a calibration chart. FiveThirtyEight-style transparency builds trust, and it keeps us honest when the model has a bad week.

## Plan

"ASAP" here means a credible first version with honest uncertainty, not the full model on day one.

| Step | What | Est. hours | Unblocks |
|---|---|---|---|
| **1. Stop the bleeding (this week)** | Start `pregame_predictions` + `odds_snapshots`. Replace the composite strength with preseason prior + shot share (k≈6) + goals (k≈50), multiplicative on goal rates. Drop `weights.json`, min-max scaling and the double home edge. Use one game model for season and playoffs. Calibrate the OT rate to 27%. | 6–8 | Defensible odds to publish, with an "early season" label |
| **2. Backtest harness** | Rolling-origin game-by-game backtest over seasons 1/5/8 with all baselines and metrics; season checkpoints in the current 12-team format | 6–8 | Evidence that step 1 beats the baselines, and a yardstick for step 3 |
| **3. Full Bayesian model** | Penalized Dixon-Coles with shots × finishing split, time decay, posterior sampling in the simulation, OT tilt τ, league tiebreakers | 10–14 | The long-term model |
| **4. Game-level polish** | Starting-goalie swap, three-way probabilities and scorelines in the snapshot job, `/methods` scorecard page | 4–6 | Game in Review win-% section, public track record |

About 26–36 hours in total. Steps 1 and 2 are the minimum before the Odds page goes live. Step 1 alone is only publishable with the early-season label and ranges shown.

## Decisions and open questions

Decided 2026-12-07:
- **Playoff format:** 4 best-of-three round-one series (2 per conference), best-of-five conference finals, best-of-five Walter Cup Final. The 1-seed still chooses its round-one opponent. This matches the code.
- **Tiebreakers:** the league's official order, found on its site and listed under *Season and playoff simulation*.
- **Starting goalies:** teams start the same goalie as their last game, or announce a change before the game. This is reliable enough to use the most recent starter by default.
- **Ranges early:** the Odds page shows ranges (10–90%) with an early-season note until about 10 games in.
- **No preseason predictions were published,** so there's nothing to retract. The new model simply launches as the first public version.

Still open:
- [ ] **Shot locations:** play-by-play has shot x/y and a quality flag ([game-in-review.md](game-in-review.md)). An xG model could later replace raw shot counts. The NHL evidence says xG beats shot counts after ~20–30 games, but only if it's validated, so this is a phase-2 idea, not a launch requirement.

## Research notes

What the public research says about predicting with small samples, and how each point shapes the plan:

- **Shrink toward a prior; don't fit raw rates.** Empirical-Bayes Poisson-Gamma work on hockey scoring found that even the plain league-average rate predicts surprisingly well over short windows. Hierarchical models can over-shrink outliers, which is why the prior strength gets tuned by backtest. → Bayesian parameters with priors from the player projection.
- **Strength drifts over a season.** Glickman and Stern's state-space model, and later work extending it across leagues, treats team strength as evolving, with regression toward the league mean between seasons. Dixon-Coles uses time-decay weighting for the same purpose. → time decay; a preseason prior that regresses.
- **Hockey is among the most random sports.** Lopez, Matthews and Baumer found the NHL (with MLB) stands out for randomness in game outcomes. Reported NHL single-game models sit around 59–64% accuracy and 0.65–0.67 log loss, and one thesis argues for a ceiling near 62%. In the post-ties NHL, it takes about 73 games for talent to matter as much as luck in the standings. → modest expectations, ranges, a public scorecard.
- **Shot-based stats stabilize faster than goals.** Corsi becomes predictive around 20 games and xG around 30, and both beat raw goals for predicting future goals. Shooting % and on-ice save % have little repeatability. → the shots × finishing split, with shrinkage weights from our own data.
- **Model OT as its own outcome.** Whelan and Klein's multi-outcome Bradley-Terry model (from college hockey) separates regulation wins from OT/SO results, because point-weighting can't give the probability of a game reaching OT. → explicit ρ and τ, and three-way probabilities.
- **Elo is the standard simple benchmark.** FiveThirtyEight's NHL Elo (Neil Paine) uses a margin-of-victory multiplier and preseason reversion; Paine also ran PWHL Elo in season 1. → keep `elo_baseline.py` as the benchmark to beat.
- **Score probabilities with proper rules.** Use log loss and Brier score with calibration plots, and don't rely on accuracy. There's an active debate about the ranked probability score for ordered outcomes, so report 3-way log loss alongside RPS. → the backtest metrics above.
- **Prior PWHL modeling work exists.** The Ice Garden ran Monte Carlo playoff odds from prior-season points %. A public PWHL xG model (AUC 0.944) and a "PWHLe" player-translation tool also exist. Most of it predates the current season, and none of it publishes game-by-game probabilities with a track record. That's the gap.

### Sources

- Dixon & Coles-style models and Bayesian extensions: [Baio & Blangiardo-type hierarchical football models (UCL)](https://discovery-pp.ucl.ac.uk/16040/1/16040.pdf), [Egidi et al., Bayesian weighted models](https://leoegidi.github.io/paper/bayesian_weighted.pdf), [Bradley-Terry-Élő models (arXiv 1701.08055)](https://arxiv.org/pdf/1701.08055)
- Empirical Bayes in hockey: [U. Alberta thesis on Poisson-Gamma / Kiefer-Wolfowitz](https://era.library.ualberta.ca/items/4d74c03b-29ce-4c9a-a798-298e1cde972e/download/42f730ad-1c4a-4559-8f14-f7b798365da3), [NHL hazard-model player ratings (arXiv 1208.0799)](https://ar5iv.arxiv.org/html/1208.0799)
- Dynamic strength: [Lopez, Matthews & Baumer, "How often does the best team win?" (arXiv)](https://arxiv.org/abs/1701.05976v3), [Annals of Applied Statistics version](https://projecteuclid.org/euclid.aoas/1542078053), [Big Ideas in Sports Analytics (arXiv 2301.04001)](https://arxiv.org/pdf/2301.04001), [Glicko as state-space approximation (arXiv 2506.11354)](https://arxiv.org/html/2506.11354v2)
- Predictability ceiling: [U. Ottawa thesis](https://ruor.uottawa.ca/bitstreams/a4896e24-46e9-43a9-a76d-d31ae8eea92b/download), [NHL Game Prediction Model (GitHub)](https://github.com/JNoel71/NHL-Game-Prediction-Model), [Modeling NHL Win Probabilities](https://medium.com/@jamiebenasuli/modeling-nhl-win-probabilities-a790ac66b0ab), [Globe and Mail methodology](https://arc-dev.theglobeandmail.com/sports/hockey/nhl-predictions-hockey-methodology/article37603494)
- Luck vs talent: [Maclean's on NHL randomness](https://macleans.ca/uncategorized/randumbness-the-new-nhl-is-less-predictable-than-you-think), [TSN: games to know true talent](https://www.tsn.ca/how-many-games-does-it-take-to-know-a-team-s-true-talent-1.887420?tsn-amp), [TSN: randomness in standings](https://www.tsn.ca/the-impact-of-randomness-on-the-nhl-standings-1.856610?tsn-amp), [PBS: luck in hockey](https://www.pbs.org/newshour/science/why-does-luck-play-such-a-big-role-in-hockey-games)
- Shots vs goals: [Hockey-Graphs: xG vs Corsi](https://hockey-graphs.com/2015/10/01/expected-goals-are-a-better-predictor-of-future-scoring-than-corsi-goals/), [TSN: which stats predict scoring](https://www.tsn.ca/which-historical-statistics-best-predict-future-scoring-rates-1.557816), [Macdonald et al. weighted shots (arXiv 1205.1746)](https://arxiv.org/pdf/1205.1746.pdf)
- Overtime: [Whelan & Klein, Bradley-Terry with multiple outcomes, college hockey (arXiv 2112.01267)](https://arxiv.org/pdf/2112.01267)
- Elo: [FiveThirtyEight NHL methodology](https://fivethirtyeight.com/methodology/how-our-nhl-predictions-work), [Neil Paine's NHL Elo reprint](https://neilpaine.substack.com/p/how-my-nhl-elo-ratings-and-forecast), [Neil Paine 2024 PWHL ratings](https://neilpaine.substack.com/p/2024-pwhl-power-rankings-and-game)
- Scoring rules: [Wheatcroft, case against RPS (arXiv 1908.08980)](https://arxiv.org/pdf/1908.08980), [Evaluating real-time NBA forecasts (arXiv 2010.00781)](https://arxiv.org/pdf/2010.00781)
- PWHL work: [The Ice Garden playoff simulations](https://theicegarden.com/probabilities-predictions-and-playoff-odds-simulating-the-rest-of-the-pwhl-season), [The Ice Garden 2024-25 probabilities](https://theicegarden.com/pwhl-playoff-probabilities-2024-25-womens-hockey), [Corsi Chronicles PWHL analytics](https://corsichronicles.substack.com/p/pwhl-analytics)

---

## Implementation spec: steps 1 and 2 (start Dec 8, 2026)

Everything needed to build steps 1 and 2 without re-deriving anything. Work on a new branch off `season-2026-27-setup`, e.g. `prediction-model-v1`.

### 0. First thing tomorrow: save a prediction before Tuesday's game

Game 371 starts **Tue Dec 8 at 7:00 PM ET** (`date_time_played` = `2026-12-08T19:00:00Z` in the schedule feed is labeled Z but is really local time; use `GameDateISO8601` = `2026-12-08T19:00:00-05:00`). It's the first game we can store a pregame prediction for. Build the `pregame_predictions` table and the game model (items 1–2 below) first. If they aren't ready by about 5 PM ET, save a prediction from the preseason projection alone under `model_version = "v0-prior"` rather than miss it. Every game without a stored prediction is lost for the scorecard.

### 1. New database tables (Railway MySQL)

Real game results are already stored (`games.home_score/away_score/result_type` with REG/OT/SO), so the tiebreakers need no new storage. Add only these two tables, as SQLAlchemy models in `db/models.py`, created with `Base.metadata.create_all(engine, tables=[...])` so existing tables are untouched:

```sql
CREATE TABLE pregame_predictions (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  game_id          INT NOT NULL,
  season_id        INT NOT NULL,
  game_start_utc   DATETIME NOT NULL,      -- from GameDateISO8601, converted to UTC
  created_at_utc   DATETIME NOT NULL,      -- when the prediction was made
  model_version    VARCHAR(20) NOT NULL,   -- 'v0-prior', 'v1.0', ...
  home_team_id     INT NOT NULL,
  away_team_id     INT NOT NULL,
  home_goalie_id   INT NULL,               -- assumed starter (most recent starter)
  away_goalie_id   INT NULL,
  lam_home         FLOAT NOT NULL,         -- expected regulation goals
  lam_away         FLOAT NOT NULL,
  p_home_reg       FLOAT NOT NULL,         -- home wins in regulation
  p_ot             FLOAT NOT NULL,         -- goes to OT/SO
  p_away_reg       FLOAT NOT NULL,
  p_home_win       FLOAT NOT NULL,         -- overall, incl. OT/SO
  top_scores       JSON NULL,              -- e.g. [["2-2",0.11],["3-2",0.08],["2-1",0.08]]
  note             VARCHAR(200) NULL,      -- e.g. 'goalie change: X announced'
  INDEX (game_id), INDEX (season_id, game_start_utc)
);

CREATE TABLE odds_snapshots (
  as_of_date       DATE NOT NULL,          -- standings date the sim was run on
  team_id          INT NOT NULL,
  model_version    VARCHAR(20) NOT NULL,
  season_id        INT NOT NULL,
  created_at_utc   DATETIME NOT NULL,
  gp               INT NOT NULL,
  pts              INT NOT NULL,
  playoff_pct      FLOAT NOT NULL,
  seed1_pct FLOAT, seed2_pct FLOAT, seed3_pct FLOAT, seed4_pct FLOAT,
  conf_final_pct   FLOAT,                  -- won round one
  cup_final_pct    FLOAT,                  -- won conference
  walter_cup_pct   FLOAT NOT NULL,
  proj_pts_mean    FLOAT NOT NULL,
  proj_pts_p10     INT NOT NULL,
  proj_pts_p90     INT NOT NULL,
  att_rating       FLOAT, def_rating FLOAT,  -- the model's team ratings that day
  PRIMARY KEY (as_of_date, team_id, model_version)
);
```

Rules:
- **A prediction counts only if `created_at_utc < game_start_utc`.** The scorecard and game pages use the latest such row per game and model version. A row written after puck drop is never shown as a prediction.
- **Snapshots are insert-only.** Never update a row; a goalie change adds a new row with a note.

### 2. Game model: new `analytics/game_model.py`

One module that every consumer imports (season sim, playoff series, game snapshots, backtest).

**League constants** (re-estimated from data each run, these are the starting values): goals per team-game ≈ 2.4, shots ≈ 28, OT/SO rate 27.3%, home win 54.6%, shootout share of OT/SO games 23% (18 of 77).

**Team ratings, step 1 version** (log scale, 0 = league average). For team *i* with *gp* games played this season:

```
w_shots  = gp / (gp + 6)       # shot share is reliable fast
w_finish = gp / (gp + 50)      # shooting % mostly luck
w_save   = gp / (gp + 30)      # save % somewhat reliable

attack_i  = (1 - w_shots) * log(proj.attack_i)
          + w_shots  * log(SF_per_gp_i / league_SF_per_gp)
          + w_finish * log(Sh%_i / league_Sh%)

defense_i = (1 - w_shots) * log(proj.goals_against_idx_i)
          + w_shots  * log(SA_per_gp_i / league_SA_per_gp)
          + w_save   * log((1 - Sv%_i) / (1 - league_Sv%))   # higher = worse
```

- `proj.*` comes from `output/season_projection.json` (`attack`, `goals_against_idx`; written by `player_projection.py --export`). Its attack already blends shots and finishing; treating it as the shot-rate prior is the step-1 simplification.
- SF/SA come from summed `player_game_stats.shots` per team per game, as in the diagnostics.
- In-season stats for this season only (season 11). Last season is already inside the projection.
- Step 3 replaces this closed-form blend with a penalized Dixon-Coles fit; the interface stays the same.

**Expected goals for a game:**
```
λ_home = league_gpg × sqrt(H) × exp(attack_home + defense_away)
λ_away = league_gpg / sqrt(H) × exp(attack_away + defense_home)
H = 1.129   (home goal ratio; reproduces the 54.6% home win rate)
```

**Score probabilities:** independent Poisson score matrix (0–12 goals each) with the diagonal multiplied by **d = 1.626**, then renormalized. At equal teams this gives P(tie) = 27.3%, P(home reg win) = 41.1% and overall home win 54.6%. Both numbers were calibrated on Dec 7. Recompute d and H from league data each season rather than hard-coding.

**Who wins a tied game:**
- Regular season (3-on-3 OT, then shootout): P(home) = 0.5 + 0.5 × (λ_home / (λ_home + λ_away) − 0.5). This is half the strength tilt; tune it in step 2. Split OT vs SO 77% / 23%.
- Playoffs (sudden-death 5-on-5, no shootout): P(home) = λ_home / (λ_home + λ_away).

**Functions:**
- `team_ratings(season_id, as_of_date=None) -> dict[team_id, Rating]` (attack, defense, gp, and the uncertainty sd below)
- `game_probs(home, away, ratings, playoff=False) -> dict` (λs, p_home_reg, p_ot, p_away_reg, p_home_win, top 3 scores)
- `sample_game(home, away, ratings, rng, playoff=False) -> GameResult(home_goals, away_goals, result_type)`. In a shootout, the winner gets +1 goal, matching the league's goal-differential rule.

**Uncertainty:** each simulation run draws ratings once: `attack ~ N(attack_i, σ_i²)`, same for defense, with `σ_i = 0.10 × sqrt(6 / (6 + gp))` on the log scale. 0.10 is a starting guess to tune in step 2.

### 3. Season and playoff simulation: rewrite `monte_carlo.run_simulation`

- **Use `game_model` for everything.** Stop calling `build_strength_map`, `blend_with_preseason_prior` and `weights.json` from `run_simulation`. Keep `run_validation`, `build_strength_map` and `weights.json` untouched for now: the four `visualizations/plot_*.py` charts import `run_validation` for the 2024-25 vs 2025-26 comparison. Mark them "legacy" in their docstrings.
- **Simulated standings record a full line per team,** not just points: GP, pts, regulation W, OT W, SO W, OT/SO L, GF, GA, plus per-opponent points and games for head-to-head. Each run starts from the real season-11 lines and adds the sampled games. Total points per game must always equal 3.
- **New `rank_conference(lines, games)`** implementing the official order:
  1. points
  2. points % (only differs mid-season)
  3. regulation W
  4. regulation + OT W
  5. total W
  6. head-to-head points among the tied teams. Drop the "odd game" (the first game in the city with the extra game). With 3+ tied teams, use the % of available points among themselves.
  7. goal differential
  8. goals for
  9. random (as a last resort)
- **Bracket:** top 4 per conference. The 1-seed picks its round-one opponent from the 3/4 seeds; keep the current assumption that it picks the weaker by rating. Round one is best-of-three, the conference final and Walter Cup Final best-of-five. Higher seed hosts games 1, 2, 5 in a best-of-five and games 1 and 3 in a best-of-three; confirm the home-ice pattern if the league publishes one. Use `sample_game(playoff=True)`.
- **Output:** keep the current keys (`playoff_pct`, `walter_cup_pct`, `proj_pts_mean/std/low/high`, `conf_first_pct`) so `render/monte_carlo_slides.py` keeps working. Add `seed1..4_pct`, `conf_final_pct`, `cup_final_pct` and the ratings.
- **New CLI flag `--snapshot`** writes one `odds_snapshots` row per team for the current standings date. Default 20,000 runs.

### 4. Jobs and scheduling

| Job | What | When |
|---|---|---|
| `jobs/snapshot_predictions.py` (new) | For each scheduled game on `--date` (default today, ET), compute `game_probs` and insert into `pregame_predictions`. Assumed starter = the goalie with the most minutes in the team's most recent game (`goalie_game_stats`). `--goalie TEAM=player_id` overrides for announced changes and adds a note. Refuses to insert after `game_start_utc`. Exits quietly when there are no games. | New workflow `predictions.yml`: daily at 14:00 UTC (9 AM ET), plus `workflow_dispatch` with a goalie-override input |
| `monte_carlo --snapshot` | Odds snapshot after the night's games | Add as a step after `ingest.update` in `daily_records.yml` (10 PM CST), or a new nightly workflow |
| Alerts | Any failure → SMS through `scripts/notify.py` | Both workflows |

Workflow env: `PWHL_DATABASE_URL` only (plus the notify secrets). The new workflow must install `sqlalchemy pymysql requests` (scipy/numpy only once step 3 lands).

### 5. Checks before calling step 1 done

Model sanity (simulate a season with all teams equal):
- [ ] League OT/SO rate 27% ± 1 point; home win 54.6% ± 1 point; goals per team-game ≈ 2.4
- [ ] Every simulated game hands out exactly 3 points in total

Behavior:
- [ ] **The Opening Weekend test:** run the sim as of Dec 7. Each team's projected points should differ from its preseason projection by about (actual points − expected points from that one game) ± ~1 point. No more ±4–5 swings. San Jose's rating should *rise* slightly on its 32-23 shot edge.
- [ ] Tiebreakers: unit tests with hand-built standings for a two-team tie broken by regulation wins, a tie that reaches head-to-head with an odd game, and a three-team tie
- [ ] `game_probs` for game 371 gives sensible numbers (both sides within ~35–65%)

Plumbing:
- [ ] `snapshot_predictions --date 2026-12-08` inserts rows and refuses to run after puck drop
- [ ] `monte_carlo --snapshot` writes 12 rows
- [ ] `render/monte_carlo_slides.py --skip-drive` still runs against the new output
- [ ] `visualizations/plot_*.py` still run (legacy path untouched)

### 6. Step 2: backtest harness (new `analytics/backtest_games.py`)

**Seasons:** 1 (2024, 6 teams, 72 games), 5 (2024-25, 6 teams, 90 games) and 8 (2025-26, 8 teams, 120 games).

**Prior for each season, using only earlier data:**
- Season 1: equal teams (no history).
- Seasons 5 and 8: `player_projection` in backtest mode. `BACKTESTS` already has history configs for target seasons 5 and 8. Add a way to return ratings in memory instead of reading `season_projection.json`.

**Loop:** for each game day in order, compute ratings from games *before* that day, then `game_probs` for each game. Record predicted vs. actual outcome (home reg / OT / away reg) and home win yes/no.

**Metrics per season and pooled:**
- 2-way log loss and Brier on home win
- 3-way log loss and RPS
- calibration table in 10-point bins
- predicted vs. actual OT rate
- season checkpoints at 0/25/50/75% of games: projected-points MAE, Spearman, playoff-odds Brier, using the new sim with that season's real format (top 4 of 6, or of 8)

**Baselines, all scored the same way:**
- coin flip (0.5 / 0.693)
- home rate (54.6%, fixed)
- prior only (never updated)
- `elo_baseline.py` (wrap it to give per-game probabilities)
- the legacy composite (`build_strength_map` → `win_prob`)

**Tuning, done once and recorded:**
- **What to tune:** the k values (6/50/30), σ0, the OT tilt factor, d and H.
- **Tuning data:** seasons 1 and 5 only. Use a small grid, not an optimizer.
- **Check data:** season 8, run once. Write the chosen values and the final scores into this doc.

**Output:** a printed table, plus `output/backtest_games.json` for a future `/methods` page.

**Ship rule (repeated):** beat every baseline on pooled log loss, and have no calibration bin off by more than ~10 points where it holds 20+ games.

### Files touched

| File | Change |
|---|---|
| `src/pwhl_btn/db/models.py` | + `PregamePrediction`, `OddsSnapshot` models |
| `src/pwhl_btn/analytics/game_model.py` | **new**: ratings, game probabilities, sampling |
| `src/pwhl_btn/analytics/monte_carlo.py` | `run_simulation` rewritten on `game_model`; tiebreakers; bracket via `sample_game`; `--snapshot`; legacy functions kept and labeled |
| `src/pwhl_btn/analytics/player_projection.py` | Expose backtest-mode team ratings in memory (step 2) |
| `src/pwhl_btn/jobs/snapshot_predictions.py` | **new** |
| `src/pwhl_btn/analytics/backtest_games.py` | **new** (step 2) |
| `tests/test_game_model.py`, `tests/test_tiebreakers.py` | **new**: the sanity checks and tiebreak cases above |
| `.github/workflows/predictions.yml` | **new**: morning game snapshots |
| `.github/workflows/daily_records.yml` | + nightly `monte_carlo --snapshot` step |

### Not in steps 1–2 (don't scope-creep tomorrow)

- The penalized Dixon-Coles fit, time decay, real posterior sampling (step 3)
- Swapping in a specific goalie's save % for the game. Step 1 records the assumed starter, but ratings stay team-level (step 4).
- Any public page, the `/methods` scorecard, the Odds page UI
- xG from shot locations

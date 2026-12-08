# Undertow Sports — Site Roadmap: Analytics & Updates Hub

Dec 7, 2026 · Megan · Live version: https://claude.ai/artifact/8hJBY3Xq2P22jkgapb9d9c

## Summary

Undertow should become the place PWHL fans check every game day, by publishing pages the pipeline already computes (playoff odds, projections, power rankings, records) and adding a thin human layer once a week. The rule for every feature: if a cron job can't regenerate it, it has to earn its place in a fixed weekly writing budget of about 3 hours.

Top recommendations:

1. **Fix the basics first (week 1).** The homepage still reads as pre-season (signup closes Nov 15, drafts Nov 30 to Dec 4), and the stats page has no "last updated" stamp and mislabels the season. Stale pages cost trust faster than missing features.
2. **Ship a Playoff Odds page.** It is the biggest repeat-visit driver on Basketball-Reference, FanGraphs, MoneyPuck and HockeyViz, nobody covers it publicly for the PWHL, and the Monte Carlo sim already exists.
3. **Add a daily Games page and Team pages,** built from the HockeyTech data already ingested nightly, each with the model's numbers (win probability, projected points) rather than a copy of the league's box score.
4. **Publish the weekly renders as posts.** The recap, preview, power rankings and player spotlight already run on cron; each becomes a dated page with a 150-word written take.
5. **Start one newsletter,** auto-assembled from those same pages, so a fan who isn't on TikTok still hears from Undertow every week.

The edge is not stats tables (the league site has those) but the model layer on top: odds, projections and context nobody else publishes for women's hockey.

## Where we are today

The pipeline computes far more than the site shows: about a dozen models and five scheduled jobs feed TikTok and Instagram, while undertowsports.com shows only fantasy signup and a fantasy-points table.

**The site (checked 2026-12-07)**

| Page | What it has | Issue |
| --- | --- | --- |
| Home | Fantasy league signup, how-it-works, screenshots, FAQ | Copy is still pre-season; no link to socials |
| Stats | Fantasy points for 225 skaters and 12 goalies, filters, season selector, player pages | No update stamp; intro says "last season"; only 6 games in; no teams or standings |
| Who we are | Founder note, TikTok and Instagram links | Fine |
| Fantasy 101 | Rules, roster, waivers, playoff format | Fine; static |
| Missing | No news, recaps, schedule, standings, odds, or general newsletter | |

**The pipeline (this repo)**

| Already built | Where | Runs |
| --- | --- | --- |
| Nightly game ingest from HockeyTech + daily records check | ingest/update.py, run_daily_records.py | Daily, GitHub Actions |
| Weekly recap, weekly preview, power rankings, player spotlight (PNG slides) | render/ | Weekly, GitHub Actions |
| Monte Carlo playoff sim, Poisson game model, Elo baseline, Bayesian update | analytics/ | Manual |
| 12-team player-based season projection | analytics/player_projection.py | Manual |
| Clinch / elimination math, records, clutch, GSAA, "underrated" finder | analytics/ | Manual |
| Natural-language stats query (FastAPI) | web/app.py on Railway | Always on |

The gap is plumbing, not analysis: most of the work is getting existing outputs onto web pages on a schedule.

## What other sports sites do well

The sites people revisit daily are almost entirely generated from data, with a small, predictable layer of writing on top; the all-editorial sites have no stats at all.

| Site | What brings people back | Automated | Hand-written | Worth copying |
| --- | --- | --- | --- | --- |
| [Basketball-Reference](https://www.basketball-reference.com) | Daily scores, top performers, playoff odds widget, MVP tracker, milestone watch | Nearly all | Short blog, site news | Homepage widgets: odds, top performers, milestone watch; a daily auto-built newsletter |
| [FanGraphs](https://www.fangraphs.com) | Projections, playoff odds + odds graphs, live leaderboards, glossary | Data pages, odds, depth charts | Daily articles, weekly mailbag, chats | Odds-over-time chart; glossary; a fixed recurring column |
| [MoneyPuck](https://moneypuck.com) | Playoff odds, power rankings, game predictions by date, model pages | Odds, predictions | Season and playoff previews | Date-swipe games page with a win % per game; dated model pages |
| [HockeyViz](https://hockeyviz.com) | Team pages per season, daily games with recaps, playoff implications | Team, game and sim pages | Model write-ups, previews | One page per team per season; "playoff implications" of tonight's games |
| [The Ice Garden](https://www.theixsports.com/the-ice-garden) | PWHL team previews, takeaways, podcast | None | All | Shows the gap: the main women's hockey outlet has no odds, projections or stats pages |
| [Silver Bulletin](https://www.natesilver.net) | Essays + forecasts via Substack | Forecasts | Essays | A newsletter as the owned channel, not just social |

Patterns that transfer to a one-person PWHL site:

- **A probability page is the anchor.** Every analytics site leads with playoff odds; it changes after every game, so it earns a return visit.
- **Games by date, with a prediction on each.** Cheap to generate, and it gives a reason to visit on game days.
- **Templated team and player pages.** Built once, regenerated nightly, and they bring search traffic for every player name.
- **Fun, shareable leaderboards** (milestone watch, records, streaks) are pure database queries and double as social posts.
- **Writing on a fixed cadence** (one weekly column) beats ad-hoc articles for a solo creator.
- **A glossary and a "how the model works" page** build trust and are written once.

Not read: Natural Stat Trick and Pro-Football-Reference refused automated fetches; MoneyPuck and Silver Bulletin showed only their shells, so their rows come from nav and titles.

## Scoring framework

Each candidate feature was judged on two things: how much a PWHL fan would use it, and how many minutes a week it costs once built. Automatable pages land on the left; anything that needs fresh writing lands on the right.

![Feature scoring: value to fans vs weekly upkeep](img/undertow-roadmap-scoring.png)

Build order follows the quadrants: everything in "Build first" before anything else, then the "Build once" items as filler between phases. The right-hand column is capped by the weekly time budget, not by ambition.

## Recommended site structure

Five top-level sections: Odds, Games, Teams, Stats, Reads, with Fantasy kept as its own app. Every data page shows an "Updated &lt;date, time&gt;" stamp written by the job that built it.

| Nav item | URL | What it shows | Refresh |
| --- | --- | --- | --- |
| Home | / | This week at a glance: odds movers, tonight's games with win %, latest post, newsletter signup; fantasy promo moves to a banner | Nightly |
| Odds | /odds | Playoff %, projected points and seed for all 12 teams by conference; odds-over-time chart; clinch / elimination flags | Nightly after games |
| Games | /games, /games/&lt;date&gt; | Schedule by date, final scores, model win % before each game, "what changed" after it | Nightly |
| Teams | /teams/&lt;code&gt; | Record, form, power ranking, odds trend, top players, remaining schedule strength | Nightly |
| Stats | /stats (existing) | Add tabs: standard stats, goalies (GSAA), leaders, records and milestone watch | Nightly |
| Players | /stats/player/&lt;id&gt; (existing) | Add game log, season projection vs actual, share card | Nightly |
| Reads | /reads, /reads/&lt;slug&gt; | Weekly recap, preview, power rankings, spotlight: slides + a short written take | Weekly |
| Ask | /ask | The existing natural-language stats query, rate-limited | Live |
| Methods | /methods, /glossary | How the sim and projections work, backtest results, stat definitions | When the model changes |
| Fantasy | /fantasy-101, leagues | As today | As today |

Keep the season selector pattern from the stats page on Odds and Teams so the archive builds itself each year.

## Automation architecture

Extend the nightly GitHub Action that already ingests games: after ingest it reruns the models, then a new build step renders static pages from Jinja templates (the same approach the slide renders use) and deploys them.

![Data flow: feed to site, newsletter and social](img/undertow-roadmap-architecture.png)

Design choices:

- **Static pages, not a new server.** The data changes once a night, so pre-built HTML on Cloudflare is free, fast and can't go down at 2 AM. Only Fantasy and Ask stay dynamic.
- **Store model outputs by date.** Writing each night's odds to a dated table gives the odds-over-time chart for free and makes "what changed since yesterday" a simple diff.
- **Writing lives in the repo** as one short markdown file per post; if the file is missing at build time, the page publishes without it.
- **One alert path.** The existing SMS notifier fires on any failed step, and every page prints its build time.

## Phased roadmap

The odds page ships first because it reuses the most existing code and gives the clearest reason to visit; each later phase starts only when the one before runs without hand-holding.

![Roadmap: 5 phases, Dec 2026 to season end](img/undertow-roadmap-phases.png)

Effort figures are rough estimates for one person on evenings and weekends, about 66 hours in total. If time gets short, Phase 2's stats tabs and Phase 4's extras are the first to drop; the odds page and update stamps are not.

## Weekly operating rhythm

Once the plumbing is in, the site should need about 3 hours a week of human time, all of it writing or checking; every number is produced by a job.

| Day (CST) | Automatic | Human task | Time |
| --- | --- | --- | --- |
| Every night, 10 PM | Ingest games, rerun sim, rebuild Odds, Games, Teams, Stats; records check; alert on failure | Glance at the failure alert only if one arrives | 0–5 min |
| Sunday | Weekly preview page drafted with matchups and win % | Write 2–3 sentences on the game to watch | 20 min |
| Monday | Weekly recap page drafted: results, odds movers, top performers | Write the 150-word "what we learned" take; approve | 45 min |
| Tuesday | Newsletter assembled from recap + odds + preview | Read it once, send | 15 min |
| Wednesday | Player spotlight drafted | Pick the player if the auto-pick is dull; 2 sentences | 20 min |
| Thursday | Power rankings drafted | Write one line per team (12 lines) | 45 min |
| Any day | Record or clinch triggers a draft post | Approve or skip | 10 min |

Two rules keep this sustainable:

- **Drafts publish without the human line if it isn't written within 24 hours.** A late take is worse than none.
- **Off-season mode:** from the end of playoffs to preseason, jobs pause except a monthly "projection update" post, so the site doesn't go stale while looking abandoned.

## Growth and distribution

Social is where people find Undertow; the site and newsletter are where they stay. Every social post should point at a page that will still be useful tomorrow.

- **Link every slide post to its page.** Each TikTok or Instagram render gets a short URL (undertowsports.com/odds, /reads/week-3) in the caption and on the last slide's outro.
- **One newsletter, weekly.** Use a free tier (Buttondown or Beehiiv) fed by the recap page; add the signup box to Home, Odds and every Reads post. Separate it from the fantasy league list.
- **SEO comes free from templated pages.** Give every team and player page a unique title and description ("Sarah Fillier stats, fantasy points and projection 2026-27"), plus a sitemap generated by the build. Player names are the search terms with the least competition.
- **Share cards.** Every Odds, Team and Player page gets an auto-generated Open Graph image, so links look good when fans share them.
- **Embeds for other creators.** A small embeddable odds table with an Undertow link back; podcasters and team blogs (The Ice Garden has no odds) can cite it.

| Metric | Where to read it | Target by end of 2026-27 regular season |
| --- | --- | --- |
| Weekly returning visitors | Cloudflare Web Analytics | Set after 4 weeks of baseline |
| Newsletter subscribers | Newsletter tool | Set after first month |
| Visits to /odds on game days | Cloudflare Web Analytics | Growing week over week |
| Social posts linking to a page | Own tracking | 100% |

Targets are left open until there is a baseline; guessing them now would just be a number to miss.

## Risks, open questions, and what not to build

The biggest risk is silent staleness: one broken nightly job leaves wrong odds on the page with no one noticing.

| Risk | Mitigation |
| --- | --- |
| HockeyTech feed changes or is late | Jobs fail loudly (SMS via scripts/notify.py); pages show their "Updated" stamp so a stale page is visible |
| Early-season odds look silly (model signal is weak before ~67% of games) | Show uncertainty ranges and a "blends preseason projection" note until mid-season |
| Writing slips during busy weeks | Drafts auto-publish without the take after 24 hours |
| Data errors on public pages | Keep the existing "public data feed, may contain errors" note; add a contact link per page |
| Use of league logos and photos | Confirm PWHL brand-use terms before putting team logos and player photos on every page |

**Deliberately not building**

- Live in-game scores or play-by-play: the league app does it better and it needs real-time infrastructure.
- News aggregation or transaction wires: constant upkeep, no model edge.
- Comments or forums: moderation load for one person.
- Daily written articles: the weekly cadence is the budget.
- xG or shot-location models until the feed carries reliable shot coordinates.

**Open questions**

- [ ] What stack serves the fantasy app today, and can static data pages be added to it or should they live on a subpath?
- [ ] Does the fantasy app share the same Postgres database as the pipeline?
- [ ] Is the newsletter free only, or is a paid tier ever on the table?
- [ ] Should Ask (the query engine) be public, given its API cost per question?

"""
what_we_learned.py — Data digest for the "What We Learned" video series.

Pulls fresh data (unless --no-update), then prints a markdown digest of every
final game in a date window plus, per team: window line, season-to-date, last
season's baseline, preseason projection, notable players, and every take
already logged for that team in docs/what_we_learned/LOG.md.

The digest is raw material; the takes themselves are written by hand / Claude
(see .claude/skills/what-we-learned/SKILL.md) and appended to the log.

Usage:
    python -m pwhl_btn.jobs.what_we_learned                    # since last logged window
    python -m pwhl_btn.jobs.what_we_learned --since 2026-12-05 --until 2026-12-07
    python -m pwhl_btn.jobs.what_we_learned --no-update        # skip the data pull
"""

import argparse
import json
import re
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from pwhl_btn.db.db_config import get_engine
from pwhl_btn.jobs.backfill import SEASON_ID, RATE_LIMIT, fetch_game

PREV_SEASON_ID = 8          # 2025-26 regular season (baseline)
REPO_ROOT      = Path(__file__).resolve().parents[3]
LOG_PATH       = REPO_ROOT / "docs" / "what_we_learned" / "LOG.md"
PROJ_PATH      = REPO_ROOT / "src" / "pwhl_btn" / "output" / "season_projection.json"

engine = get_engine(pool_pre_ping=True)


# ── Log helpers ────────────────────────────────────────────────────────────────
def read_log() -> str:
    return LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else ""


def last_logged_until(log: str):
    """Latest window end date in the log (entries headed '## ... (YYYY-MM-DD → YYYY-MM-DD)')."""
    ends = re.findall(r"→\s*(\d{4}-\d{2}-\d{2})\)", log)
    return max(date.fromisoformat(d) for d in ends) if ends else None


def prior_takes(log: str) -> dict[str, list[str]]:
    """team_code -> ['<entry title>: <take line>', ...] from previous entries."""
    out, entry = defaultdict(list), None
    for line in log.splitlines():
        if line.startswith("## "):
            entry = line[3:].strip()
        m = re.match(r"-\s*\*\*([A-Z]{2,3})\*\*\s*(?:\[[^\]]*\])?\s*[—-]\s*(.+)", line)
        if m and entry:
            out[m.group(1)].append(f"{entry}: {m.group(2).strip()}")
    return out


# ── DB helpers ─────────────────────────────────────────────────────────────────
def q(sql, **params):
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(sql), params)]


def team_codes():
    return {r["team_id"]: r["team_code"] for r in q("SELECT team_id, team_code FROM teams")}


def team_lines(season_id, since=None, until=None):
    """Per-team GP, W, OTW/OTL, L, GF, GA, SF, SA from DB for a season (optionally a date window)."""
    where = "g.season_id = :sid AND g.game_status = 'final'"
    params = {"sid": season_id}
    if since:
        where += " AND g.date >= :since"; params["since"] = since
    if until:
        where += " AND g.date <= :until"; params["until"] = until
    games = q(f"SELECT g.* FROM games g WHERE {where}", **params)
    shots = q(f"""
        SELECT s.game_id, s.team_id, SUM(s.shots) AS sf
        FROM player_game_stats s JOIN games g ON g.game_id = s.game_id
        WHERE {where} GROUP BY s.game_id, s.team_id""", **params)
    sf = {(r["game_id"], r["team_id"]): int(r["sf"] or 0) for r in shots}

    t = defaultdict(lambda: dict(gp=0, w=0, l=0, otl=0, gf=0, ga=0, sf=0, sa=0, pts=0))
    for g in games:
        for tid, opp, gf, ga in [(g["home_team_id"], g["away_team_id"], g["home_score"], g["away_score"]),
                                 (g["away_team_id"], g["home_team_id"], g["away_score"], g["home_score"])]:
            r = t[tid]
            r["gp"] += 1; r["gf"] += gf or 0; r["ga"] += ga or 0
            r["sf"] += sf.get((g["game_id"], tid), 0); r["sa"] += sf.get((g["game_id"], opp), 0)
            won = (gf or 0) > (ga or 0)
            reg = (g["result_type"] or "REG") == "REG"
            if won:
                r["w"] += 1; r["pts"] += 3 if reg else 2
            elif reg:
                r["l"] += 1
            else:
                r["otl"] += 1; r["pts"] += 1
    return t


def fmt_line(r):
    if not r or not r["gp"]:
        return "—"
    gp = r["gp"]
    return (f"{r['w']}-{r['l']}-{r['otl']} ({r['pts']} pts, {r['pts']/(3*gp):.0%} of max) · "
            f"GF/GP {r['gf']/gp:.2f} · GA/GP {r['ga']/gp:.2f} · "
            f"SF/GP {r['sf']/gp:.1f} · SA/GP {r['sa']/gp:.1f}")


def prev_team_of_players(player_ids):
    """player_id -> team_code they played most games for in the previous season (None = new to PWHL that season)."""
    if not player_ids:
        return {}
    rows = q(f"""
        SELECT x.player_id, t.team_code, COUNT(*) n FROM (
            SELECT player_id, team_id, game_id FROM player_game_stats
            UNION ALL SELECT player_id, team_id, game_id FROM goalie_game_stats) x
        JOIN games g ON g.game_id = x.game_id AND g.season_id = :sid
        JOIN teams t ON t.team_id = x.team_id
        WHERE x.player_id IN ({",".join(str(int(p)) for p in player_ids)})
        GROUP BY x.player_id, t.team_code ORDER BY n DESC""", sid=PREV_SEASON_ID)
    out = {}
    for r in rows:
        out.setdefault(r["player_id"], r["team_code"])
    return out


def goalie_careers(player_ids):
    """player_id -> (prior regular-season GP, career SV%) for goalies, seasons 1/5/8."""
    if not player_ids:
        return {}
    rows = q(f"""
        SELECT gs.player_id, COUNT(*) gp, SUM(gs.saves) / NULLIF(SUM(gs.shots_against), 0) sv
        FROM goalie_game_stats gs JOIN games g ON g.game_id = gs.game_id AND g.season_id IN (1,5,8)
        WHERE gs.player_id IN ({",".join(str(int(p)) for p in player_ids)})
        GROUP BY gs.player_id""")
    car = {r["player_id"]: (int(r["gp"]), float(r["sv"]) if r["sv"] is not None else None) for r in rows}
    return {p: car.get(p, (0, None)) for p in player_ids}


def pwhl_regular_season_gp(player_ids):
    """player_id -> career regular-season GP before this season (0 = PWHL debut)."""
    if not player_ids:
        return {}
    rows = q(f"""
        SELECT x.player_id, COUNT(DISTINCT x.game_id) gp FROM (
            SELECT player_id, game_id FROM player_game_stats
            UNION ALL SELECT player_id, game_id FROM goalie_game_stats) x
        JOIN games g ON g.game_id = x.game_id AND g.season_id IN (1,5,8)
        WHERE x.player_id IN ({",".join(str(int(p)) for p in player_ids)})
        GROUP BY x.player_id""")
    gp = {r["player_id"]: int(r["gp"]) for r in rows}
    return {p: gp.get(p, 0) for p in player_ids}


# ── Game summary parsing ───────────────────────────────────────────────────────
def name(p):
    return f"{p.get('first_name','')} {p.get('last_name','')}".strip()


def parse_game(gs):
    meta = gs["meta"]
    h, v = gs["home"]["code"], gs["visitor"]["code"]
    side_code = {"home": h, "visitor": v}
    hs, vs = int(gs["totalGoals"]["home"]), int(gs["totalGoals"]["visitor"])
    ot = "SO" if str(meta.get("shootout")) == "1" else ("OT" if int(meta.get("period", 3)) > 3 else "")

    goalies = {}
    for side in ("home", "visitor"):
        agg = {}
        for s in gs["goalies"].get(side, []):
            a = agg.setdefault(s["player_id"], dict(pid=int(s["player_id"]), name=name(s), sa=0, sv=0, ga=0, secs=0))
            a["sa"] += int(s.get("shots_against") or 0); a["sv"] += int(s.get("saves") or 0)
            a["ga"] += int(s.get("goals_against") or 0); a["secs"] += int(s.get("seconds") or 0)
        goalies[side_code[side]] = list(agg.values())

    goals = []
    for g in gs.get("goals", []):
        tags = [t for t, k in [("PP", "power_play"), ("SH", "short_handed"), ("EN", "empty_net"),
                               ("GWG", "game_winning"), ("PS", "penalty_shot")] if str(g.get(k)) == "1"]
        assists = [name(g[k]) for k in ("assist1_player", "assist2_player") if g.get(k) and g[k].get("last_name")]
        goals.append(dict(team=g["goal_scorer"]["team_code"], period=g["period_id"], time=g["time"],
                          scorer=name(g["goal_scorer"]), scorer_id=int(g["goal_scorer"]["player_id"]),
                          assists=assists, tags=tags))

    return dict(
        game_id=int(meta["id"]), date=meta["date_played"], home=h, visitor=v,
        hs=hs, vs=vs, ot=ot, venue=gs.get("venue", ""), attendance=meta.get("attendance"),
        shots={h: int(gs["totalShots"]["home"]), v: int(gs["totalShots"]["visitor"])},
        shots_by_period={h: gs["shotsByPeriod"]["home"], v: gs["shotsByPeriod"]["visitor"]},
        goals_by_period={h: gs["goalsByPeriod"]["home"], v: gs["goalsByPeriod"]["visitor"]},
        pp={h: (int(gs["powerPlayGoals"]["home"]), int(gs["powerPlayCount"]["home"])),
            v: (int(gs["powerPlayGoals"]["visitor"]), int(gs["powerPlayCount"]["visitor"]))},
        fo={h: gs["totalFaceoffs"]["home"], v: gs["totalFaceoffs"]["visitor"]},
        hits={h: gs.get("totalHits", {}).get("home"), v: gs.get("totalHits", {}).get("visitor")},
        goalies=goalies, goals=goals,
        stars=[f"{name(m)} ({h if m.get('home') else v})" for m in gs.get("mvps", [])],
    )


# ── Digest ─────────────────────────────────────────────────────────────────────
def build_digest(since: date, until: date) -> str:
    codes = team_codes()
    games_db = q("""SELECT game_id FROM games WHERE season_id = :sid AND game_status = 'final'
                    AND date BETWEEN :a AND :b ORDER BY date, game_id""", sid=SEASON_ID, a=since, b=until)
    if not games_db:
        return f"No final season-{SEASON_ID} games between {since} and {until}."

    games = []
    for r in games_db:
        games.append(parse_game(fetch_game(r["game_id"])))
        time.sleep(RATE_LIMIT)

    window = team_lines(SEASON_ID, since, until)
    season = team_lines(SEASON_ID, until=until)
    prev   = team_lines(PREV_SEASON_ID)
    proj   = json.loads(PROJ_PATH.read_text()) if PROJ_PATH.exists() else {}
    log    = read_log()
    takes  = prior_takes(log)

    scorer_ids = {g["scorer_id"] for gm in games for g in gm["goals"]}
    prev_team  = prev_team_of_players(scorer_ids)
    career_gp  = pwhl_regular_season_gp(scorer_ids)
    g_career   = goalie_careers({x["pid"] for gm in games for gl in gm["goalies"].values() for x in gl})

    def goalie_str(x):
        s = f"{x['name']} {x['sv']}/{x['sa']}" + (f" ({x['sv']/x['sa']:.3f})" if x["sa"] else "")
        gp, sv = g_career.get(x["pid"], (0, None))
        return s + (f" [career {gp} GP, {sv:.3f}]" if gp and sv is not None else " [first PWHL reg-season start]")

    out = [f"# What We Learned — data digest ({since} → {until})", ""]
    out.append(f"{len(games)} games. Baseline = season {PREV_SEASON_ID} (2025-26). "
               f"Projection = preseason player model (narrow by design — don't treat as confident).")
    out.append("")

    # Games
    out.append("## Games")
    for gm in games:
        h, v = gm["home"], gm["visitor"]
        out.append(f"### {gm['date']} — {v} {gm['vs']} @ {h} {gm['hs']}{' (' + gm['ot'] + ')' if gm['ot'] else ''}"
                   f"  [game {gm['game_id']}]")
        out.append(f"- Venue: {gm['venue']} · Attendance: {gm['attendance'] or '—'}")
        for t in (v, h):
            ppg, ppo = gm["pp"][t]
            fo = gm["fo"][t]
            fo_pct = f"{int(fo['won'])/int(fo['att']):.0%}" if int(fo.get("att") or 0) else "—"
            sbp = "/".join(str(gm["shots_by_period"][t].get(str(p), 0)) for p in sorted(gm["shots_by_period"][t], key=int))
            gl = "; ".join(goalie_str(x) for x in gm["goalies"].get(t, []))
            out.append(f"- **{t}**: shots {gm['shots'][t]} (by period {sbp}) · PP {ppg}/{ppo} · FO {fo_pct} · "
                       f"hits {gm['hits'][t]} · G: {gl}")
        for g in gm["goals"]:
            extra = []
            if career_gp.get(g["scorer_id"]) == 0:
                extra.append("no prior PWHL reg-season games in DB")
            pt = prev_team.get(g["scorer_id"])
            if pt and pt != g["team"]:
                extra.append(f"was {pt} last season")
            out.append(f"  - P{g['period']} {g['time']} **{g['team']}** {g['scorer']}"
                       f"{' (' + ', '.join(g['assists']) + ')' if g['assists'] else ' (unassisted)'}"
                       f"{' [' + ','.join(g['tags']) + ']' if g['tags'] else ''}"
                       f"{' — ' + '; '.join(extra) if extra else ''}")
        out.append(f"- Stars: {', '.join(gm['stars'])}")
        out.append("")

    # Teams
    out.append("## Teams")
    played = sorted({t for gm in games for t in (gm["home"], gm["visitor"])})
    code_to_id = {c: i for i, c in codes.items()}
    for t in played:
        tid = code_to_id.get(t)
        pg = sum(gm["pp"][t][0] for gm in games if t in gm["pp"])
        po = sum(gm["pp"][t][1] for gm in games if t in gm["pp"])
        opp_pg = sum(gm["pp"][o][0] for gm in games if t in gm["pp"] for o in gm["pp"] if o != t)
        opp_po = sum(gm["pp"][o][1] for gm in games if t in gm["pp"] for o in gm["pp"] if o != t)
        out.append(f"### {t}")
        out.append(f"- Window: {fmt_line(window.get(tid))} · PP {pg}/{po} · PK {opp_po-opp_pg}/{opp_po}")
        out.append(f"- Season to date: {fmt_line(season.get(tid))}")
        out.append(f"- Last season (2025-26): {fmt_line(prev.get(tid)) if prev.get(tid) else 'expansion team — no baseline'}")
        p = proj.get(t)
        if p:
            out.append(f"- Projection: {p['proj_pts']} pts ({p['pts_p10']}–{p['pts_p90']}), "
                       f"GF/GP {p['proj_gf_pg']}, GA/GP {p['proj_ga_pg']}, playoff {p['playoff_pct']}%, "
                       f"{p['new_in_lineup']} new in lineup")
        if takes.get(t):
            out.append("- Previous takes:")
            out += [f"  - {x}" for x in takes[t]]
        else:
            out.append("- Previous takes: none")
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", type=date.fromisoformat)
    ap.add_argument("--until", type=date.fromisoformat, default=date.today())
    ap.add_argument("--no-update", action="store_true", help="skip the data pull")
    ap.add_argument("--out", type=Path, help="also write the digest to this file")
    args = ap.parse_args()

    if not args.no_update:
        from pwhl_btn.ingest.update import run_update
        run_update()

    since = args.since
    if since is None:
        last = last_logged_until(read_log())
        if last:
            since = last + timedelta(days=1)
        else:
            first = q("SELECT MIN(date) d FROM games WHERE season_id = :sid", sid=SEASON_ID)[0]["d"]
            since = first or args.until
    digest = build_digest(since, args.until)
    print(digest)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(digest, encoding="utf-8")


if __name__ == "__main__":
    main()

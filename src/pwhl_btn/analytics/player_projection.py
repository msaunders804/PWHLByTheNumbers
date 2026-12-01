"""
player_projection.py — Player-based preseason projection for the 12-team PWHL.

Why player-based: 2026-27 adds four expansion teams with no history and moves a
large share of players between clubs, so last season's *team* results say little
about this season's teams. Instead we rate players, rebuild each team from its
current roster, and simulate the schedule.

Pipeline
  1. Player ratings from past regular seasons (recency-weighted, shrunk toward a
     prior so small samples don't dominate):
       - Skater offense  = per-game index of goals, assists and shots, each scaled
         by that season's league average (so seasons with different scoring are
         comparable). 1.0 = average veteran skater.
       - Skater defense  = shots against per game of the team(s) the player played
         for, relative to league average. TOI and plus/minus are not populated in
         the feed, so this is a team-context proxy, shrunk hard toward 1.0.
       - Goalies         = save % shrunk toward a prior with a pseudo-shot count.
     Players with no history get the average of past *first-season* players
     (position-specific), which is lower than the veteran average.
  2. Team ratings from the projected lineup (top 12 F, 6 D, 2 G by rating):
       attack   = mean skater offense index
       goals-against index = shots-against index × (1 − team SV%) / (1 − league SV%)
     Both normalised to a league mean of 1.0, then regressed toward 1.0
     (REGRESS_ATTACK / REGRESS_DEFENSE) for chemistry, coaching and roster churn
     the data can't see. Backtests: preseason signal is weak, mostly goaltending.
  3. Game model: independent Poisson goals,
       λ_home = L · attack_home · ga_away · H,   λ_away = L · attack_away · ga_home / H
     Regulation ties go to OT/SO, won in proportion to λ (Bradley-Terry).
  4. Season + playoff Monte Carlo: 3/2/1/0 points, top 4 per conference qualify,
     1st seed picks its round-one opponent (assumed: the weaker of 3rd/4th),
     round one best-of-3, conference final and Walter Cup Final best-of-5.

Usage:
    python -m pwhl_btn.analytics.player_projection                 # 2026-27 projection
    python -m pwhl_btn.analytics.player_projection --backtest      # project 2025-26 from 2023-25 data
    python -m pwhl_btn.analytics.player_projection --export        # also write output/season_projection.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean

import requests
from sqlalchemy import text

from pwhl_btn.db.db_config import get_engine
from pwhl_btn.ingest.hockeytech import API_BASE, with_auth

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"

# ── Seasons (HockeyTech season_id) ─────────────────────────────────────────────
# Regular seasons: 1 = 2024, 5 = 2024-25, 8 = 2025-26, 11 = 2026-27.
LIVE_TARGET      = 11
LIVE_HISTORY     = [(8, 1.0), (5, 0.5), (1, 0.25)]   # (season_id, recency weight)
LIVE_PRESEASON   = 10                                # 2026-27 preseason
PRESEASON_WEIGHT = 0.25                              # each preseason game counts 1/4

BACKTEST_TARGET  = 8
BACKTEST_HISTORY = [(5, 1.0), (1, 0.5)]

CONFERENCES = {
    "East": ["BOS", "HAM", "MTL", "NY", "OTT", "TOR"],
    "West": ["DET", "MIN", "SEA", "SJ", "VAN", "VGS"],
}

# ── Model knobs ────────────────────────────────────────────────────────────────
OFF_WEIGHTS   = {"goals": 0.4, "assists": 0.3, "shots": 0.3}
K_SKATER      = 15     # pseudo-games of prior for skater offense
K_DEFENSE     = 30     # pseudo-games of prior for the (noisy) defensive proxy
K_GOALIE      = 500    # pseudo-shots of prior for goalie SV%
LINEUP        = {"F": 12, "D": 6}
GOALIE_SHARE  = (0.65, 0.35)
# Share of each team's distance from league average that we keep. Backtests
# (2024→2024-25, 2024+2024-25→2025-26; game-level Brier/log loss) found skater
# scoring history adds no predictive value preseason, while goaltending/defense
# carries a little — so offense is regressed far harder than defense.
REGRESS_ATTACK  = 0.25
REGRESS_DEFENSE = 0.5
REG_WIN, OT_WIN, OT_LOSS = 3, 2, 1

FWD = {"C", "LW", "RW", "F"}
DEF = {"LD", "RD", "D"}


def _pos_group(pos: str | None) -> str | None:
    p = (pos or "").upper()
    if p in FWD:
        return "F"
    if p in DEF:
        return "D"
    if p == "G":
        return "G"
    return None


# ── Data access ────────────────────────────────────────────────────────────────

def _rows(conn, sql, **p):
    return conn.execute(text(sql), p).mappings().all()


def _league_context(conn, season_id: int) -> dict:
    """Per-season league averages used to put player stats on a common scale."""
    g = _rows(conn, """
        SELECT COUNT(*) AS n,
               SUM(home_score + away_score) AS goals,
               SUM(home_score) AS home_goals, SUM(away_score) AS away_goals
        FROM games WHERE season_id = :s AND game_status = 'final'
    """, s=season_id)[0]
    sk = _rows(conn, """
        SELECT COUNT(*) AS sg, SUM(s.goals) AS goals, SUM(s.assists) AS assists,
               SUM(s.shots) AS shots
        FROM player_game_stats s
        JOIN games g  ON g.game_id = s.game_id
        JOIN players p ON p.player_id = s.player_id
        WHERE g.season_id = :s AND g.game_status = 'final' AND p.position <> 'G'
    """, s=season_id)[0]
    gl = _rows(conn, """
        SELECT SUM(s.saves) AS sv, SUM(s.shots_against) AS sa
        FROM goalie_game_stats s JOIN games g ON g.game_id = s.game_id
        WHERE g.season_id = :s AND g.game_status = 'final'
    """, s=season_id)[0]
    team_games = 2 * int(g["n"])
    sg = float(sk["sg"])
    return {
        "games":       int(g["n"]),
        "gpg":         float(g["goals"]) / team_games,               # goals per team-game
        "home_ratio":  float(g["home_goals"]) / float(g["away_goals"]),
        "g_per_sg":    float(sk["goals"]) / sg,                     # per skater-game
        "a_per_sg":    float(sk["assists"]) / sg,
        "s_per_sg":    float(sk["shots"]) / sg,
        "sa_per_tg":   float(sk["shots"]) / team_games,             # shots per team-game
        "sv_pct":      float(gl["sv"]) / float(gl["sa"]),
    }


def _team_sa_index(conn, season_id: int, sa_per_tg: float) -> dict[int, float]:
    """Shots against per game for each team, relative to league average."""
    rows = _rows(conn, """
        SELECT x.tid, COUNT(DISTINCT x.game_id) AS gp, SUM(p.shots) AS sa
        FROM (SELECT game_id, home_team_id AS tid, away_team_id AS oid FROM games
                WHERE season_id = :s AND game_status = 'final'
              UNION ALL
              SELECT game_id, away_team_id, home_team_id FROM games
                WHERE season_id = :s AND game_status = 'final') x
        JOIN player_game_stats p ON p.game_id = x.game_id AND p.team_id = x.oid
        GROUP BY x.tid
    """, s=season_id)
    return {r["tid"]: (float(r["sa"]) / r["gp"]) / sa_per_tg for r in rows}


@dataclass
class PlayerRating:
    player_id: int
    name: str
    pos: str            # F / D / G
    hist_gp: float      # recency-weighted games of history
    off: float = 1.0    # skater offense index (1.0 = average veteran)
    dfn: float = 1.0    # skater shots-against index (lower is better)
    sv: float = 0.0     # goalie projected SV%
    rookie: bool = False


def build_player_ratings(conn, history: list[tuple[int, float]],
                         preseason: int | None = None) -> tuple[dict[int, PlayerRating], dict]:
    """
    Rate every player who appears in the history seasons (and optional preseason).
    Returns (ratings by player_id, priors) — priors are applied to unseen players.
    """
    ctx = {s: _league_context(conn, s) for s, _ in history}
    sa_idx = {s: _team_sa_index(conn, s, ctx[s]["sa_per_tg"]) for s, _ in history}
    hist_seasons = [s for s, _ in history]
    first_hist = min(hist_seasons)

    # Per player-season skater totals (with per-team GP for the defensive proxy)
    sk = defaultdict(lambda: {"gp": 0.0, "off": 0.0, "dfn": 0.0, "seasons": set()})
    meta: dict[int, dict] = {}
    first_season: dict[int, int] = {}
    per_season_off = defaultdict(dict)     # season → {pid: (gp, off_sum)}

    for s, w in history:
        c = ctx[s]
        for r in _rows(conn, """
            SELECT s.player_id, s.team_id, p.first_name, p.last_name, p.position,
                   COUNT(*) AS gp, SUM(s.goals) AS g, SUM(s.assists) AS a, SUM(s.shots) AS sh
            FROM player_game_stats s
            JOIN games g ON g.game_id = s.game_id
            JOIN players p ON p.player_id = s.player_id
            WHERE g.season_id = :s AND g.game_status = 'final' AND p.position <> 'G'
            GROUP BY s.player_id, s.team_id, p.first_name, p.last_name, p.position
        """, s=s):
            pid, gp = r["player_id"], int(r["gp"])
            off_sum = (OFF_WEIGHTS["goals"]   * float(r["g"])  / c["g_per_sg"]
                     + OFF_WEIGHTS["assists"] * float(r["a"])  / c["a_per_sg"]
                     + OFF_WEIGHTS["shots"]   * float(r["sh"]) / c["s_per_sg"])
            d = sk[pid]
            d["gp"]  += w * gp
            d["off"] += w * off_sum
            d["dfn"] += w * gp * sa_idx[s].get(r["team_id"], 1.0)
            d["seasons"].add(s)
            meta[pid] = {"name": f'{r["first_name"]} {r["last_name"]}',
                         "pos": _pos_group(r["position"])}
            first_season[pid] = min(first_season.get(pid, s), s)
            prev = per_season_off[s].get(pid, (0, 0.0))
            per_season_off[s][pid] = (prev[0] + gp, prev[1] + off_sum)

    # Priors: veteran mean vs first-season mean, by position. The earliest history
    # season can't identify first-timers (everyone is new), so it's excluded.
    def _pooled(pids_by_season, pos):
        gp = off = 0.0
        for s, pids in pids_by_season.items():
            for pid in pids:
                if meta.get(pid, {}).get("pos") != pos:
                    continue
                g_, o_ = per_season_off[s][pid]
                gp += g_; off += o_
        return off / gp if gp else 1.0

    rookies_by_season = {s: [p for p in per_season_off[s] if first_season[p] == s]
                         for s in hist_seasons if s != first_hist}
    vets_by_season    = {s: [p for p in per_season_off[s] if first_season[p] < s or s == first_hist]
                         for s in hist_seasons}
    priors = {"off": {}, "off_rookie": {}}
    for pos in ("F", "D"):
        priors["off"][pos]        = _pooled(vets_by_season, pos)
        priors["off_rookie"][pos] = _pooled(rookies_by_season, pos) if rookies_by_season else priors["off"][pos] * 0.8

    ratings: dict[int, PlayerRating] = {}
    for pid, d in sk.items():
        pos = meta[pid]["pos"]
        if pos not in ("F", "D"):
            continue
        prior = priors["off"][pos]
        ratings[pid] = PlayerRating(
            player_id=pid, name=meta[pid]["name"], pos=pos, hist_gp=d["gp"],
            off=(d["off"] + K_SKATER * prior) / (d["gp"] + K_SKATER),
            dfn=(d["dfn"] + K_DEFENSE * 1.0) / (d["gp"] + K_DEFENSE),
        )

    # Goalies
    gl = defaultdict(lambda: {"sv": 0.0, "sa": 0.0, "gp": 0.0})
    gl_first: dict[int, int] = {}
    gl_season = defaultdict(dict)
    for s, w in history:
        for r in _rows(conn, """
            SELECT s.player_id, p.first_name, p.last_name, COUNT(*) AS gp,
                   SUM(s.saves) AS sv, SUM(s.shots_against) AS sa
            FROM goalie_game_stats s JOIN games g ON g.game_id = s.game_id
            JOIN players p ON p.player_id = s.player_id
            WHERE g.season_id = :s AND g.game_status = 'final' AND s.minutes_played > 0
            GROUP BY s.player_id, p.first_name, p.last_name
        """, s=s):
            pid = r["player_id"]
            gl[pid]["sv"] += w * float(r["sv"]); gl[pid]["sa"] += w * float(r["sa"])
            gl[pid]["gp"] += w * int(r["gp"])
            meta[pid] = {"name": f'{r["first_name"]} {r["last_name"]}', "pos": "G"}
            gl_first[pid] = min(gl_first.get(pid, s), s)
            gl_season[s][pid] = (float(r["sv"]), float(r["sa"]))

    lg_sv = sum(ctx[s]["sv_pct"] * w for s, w in history) / sum(w for _, w in history)
    rk_sv = rk_sa = 0.0
    for s in hist_seasons:
        if s == first_hist:
            continue
        for pid, (sv, sa) in gl_season[s].items():
            if gl_first[pid] == s:
                rk_sv += sv; rk_sa += sa
    priors["sv"] = lg_sv
    priors["sv_rookie"] = rk_sv / rk_sa if rk_sa > 300 else lg_sv - 0.010
    for pid, d in gl.items():
        ratings[pid] = PlayerRating(
            player_id=pid, name=meta[pid]["name"], pos="G", hist_gp=d["gp"],
            sv=(d["sv"] + K_GOALIE * lg_sv) / (d["sa"] + K_GOALIE),
        )

    # Optional preseason nudge: light-weight extra games on top of history.
    if preseason is not None:
        pc = _league_context(conn, preseason)
        for r in _rows(conn, """
            SELECT s.player_id, p.first_name, p.last_name, p.position, COUNT(*) AS gp,
                   SUM(s.goals) AS g, SUM(s.assists) AS a, SUM(s.shots) AS sh
            FROM player_game_stats s JOIN games g ON g.game_id = s.game_id
            JOIN players p ON p.player_id = s.player_id
            WHERE g.season_id = :s AND p.position <> 'G'
            GROUP BY s.player_id, p.first_name, p.last_name, p.position
        """, s=preseason):
            pid, pos = r["player_id"], _pos_group(r["position"])
            if pos not in ("F", "D"):
                continue
            w = PRESEASON_WEIGHT
            off_sum = (OFF_WEIGHTS["goals"]   * float(r["g"])  / pc["g_per_sg"]
                     + OFF_WEIGHTS["assists"] * float(r["a"])  / pc["a_per_sg"]
                     + OFF_WEIGHTS["shots"]   * float(r["sh"]) / pc["s_per_sg"])
            base = ratings.get(pid)
            if base is None:   # new to the league → start from the rookie prior
                base = PlayerRating(pid, f'{r["first_name"]} {r["last_name"]}', pos, 0.0,
                                    off=priors["off_rookie"][pos], rookie=True)
                ratings[pid] = base
            eff = base.hist_gp + K_SKATER
            base.off = (base.off * eff + w * off_sum) / (eff + w * int(r["gp"]))

    ctx_all = {
        "gpg":        sum(ctx[s]["gpg"] * w for s, w in history) / sum(w for _, w in history),
        "home_ratio": sum(ctx[s]["home_ratio"] * w for s, w in history) / sum(w for _, w in history),
        "sv_pct":     lg_sv,
    }
    return ratings, {**priors, "ctx": ctx_all}


# ── Rosters & schedule ─────────────────────────────────────────────────────────

def _api(params: dict) -> dict:
    r = requests.get(API_BASE, params=with_auth(params), timeout=20)
    r.raise_for_status()
    return r.json()


def fetch_api_rosters(season_id: int, team_ids: dict[str, int]) -> dict[str, list[dict]]:
    """{team_code: [{player_id, name, pos}]} from the HockeyTech roster feed."""
    out = {}
    for code, tid in team_ids.items():
        data = _api({"feed": "modulekit", "view": "roster", "team_id": tid, "season_id": season_id})
        players = [p for p in data["SiteKit"]["Roster"] if isinstance(p, dict) and p.get("player_id")]
        out[code] = [{"player_id": int(p["player_id"]),
                      "name": f'{p["first_name"]} {p["last_name"]}',
                      "pos": _pos_group(p.get("position"))} for p in players]
    return out


def fetch_api_schedule(season_id: int) -> list[tuple[str, str]]:
    sched = _api({"feed": "modulekit", "view": "schedule", "season_id": season_id})["SiteKit"]["Schedule"]
    return [(g["home_team_code"], g["visiting_team_code"]) for g in sched]


def db_rosters_and_schedule(conn, season_id: int):
    """Hindsight rosters (everyone who dressed) and schedule for a past season."""
    rosters = defaultdict(list)
    for r in _rows(conn, """
        SELECT t.team_code, x.player_id, p.first_name, p.last_name, p.position
        FROM (SELECT s.team_id, s.player_id FROM player_game_stats s
                JOIN games g ON g.game_id = s.game_id WHERE g.season_id = :s
              UNION
              SELECT s.team_id, s.player_id FROM goalie_game_stats s
                JOIN games g ON g.game_id = s.game_id WHERE g.season_id = :s) x
        JOIN teams t ON t.team_id = x.team_id JOIN players p ON p.player_id = x.player_id
    """, s=season_id):
        rosters[r["team_code"]].append({"player_id": r["player_id"],
                                        "name": f'{r["first_name"]} {r["last_name"]}',
                                        "pos": _pos_group(r["position"])})
    sched = [(r["h"], r["a"]) for r in _rows(conn, """
        SELECT h.team_code AS h, a.team_code AS a FROM games g
        JOIN teams h ON h.team_id = g.home_team_id JOIN teams a ON a.team_id = g.away_team_id
        WHERE g.season_id = :s ORDER BY g.date, g.game_id
    """, s=season_id)]
    return dict(rosters), sched


# ── Team ratings ───────────────────────────────────────────────────────────────

@dataclass
class TeamRating:
    code: str
    attack: float
    ga: float                       # goals-against index (lower is better)
    sv: float
    sa_idx: float
    lineup: list[PlayerRating] = field(default_factory=list)
    goalies: list[PlayerRating] = field(default_factory=list)
    n_new: int = 0                  # lineup players with no PWHL history

    @property
    def strength(self) -> float:
        return self.attack / self.ga


def build_team_ratings(rosters: dict[str, list[dict]], ratings: dict[int, PlayerRating],
                       priors: dict, regress_attack: float = REGRESS_ATTACK,
                       regress_defense: float = REGRESS_DEFENSE) -> dict[str, TeamRating]:
    raw = {}
    for code, roster in rosters.items():
        by_pos = defaultdict(list)
        for p in roster:
            pos = p["pos"]
            r = ratings.get(p["player_id"])
            if r is None:
                if pos == "G":
                    r = PlayerRating(p["player_id"], p["name"], "G", 0.0,
                                     sv=priors["sv_rookie"], rookie=True)
                elif pos in ("F", "D"):
                    r = PlayerRating(p["player_id"], p["name"], pos, 0.0,
                                     off=priors["off_rookie"][pos], rookie=True)
                else:
                    continue
            by_pos[r.pos].append(r)

        lineup = []
        for pos, n in LINEUP.items():
            picks = sorted(by_pos[pos], key=lambda r: (r.off, r.hist_gp), reverse=True)[:n]
            while len(picks) < n:   # thin roster → fill with replacement-level rookies
                picks.append(PlayerRating(-1, "replacement", pos, 0.0, off=priors["off_rookie"][pos], rookie=True))
            lineup += picks
        # Starter = most proven goalie (history-weighted games), not just best SV%.
        gs = sorted(by_pos["G"], key=lambda r: (r.hist_gp, r.sv), reverse=True)[:2]
        while len(gs) < 2:
            gs.append(PlayerRating(-1, "replacement", "G", 0.0, sv=priors["sv_rookie"], rookie=True))
        if gs[1].sv > gs[0].sv + 0.010 and gs[1].hist_gp >= 10:   # clearly better backup starts
            gs = [gs[1], gs[0]]

        team_sv = GOALIE_SHARE[0] * gs[0].sv + GOALIE_SHARE[1] * gs[1].sv
        att = mean(r.off for r in lineup)
        sa = mean(r.dfn for r in lineup)
        raw[code] = (att, sa, team_sv, lineup, gs)

    lg_sv = priors["ctx"]["sv_pct"]
    att_mean = mean(v[0] for v in raw.values())
    ga_raw = {c: v[1] * (1 - v[2]) / (1 - lg_sv) for c, v in raw.items()}
    ga_mean = mean(ga_raw.values())

    teams = {}
    for c, (att, sa, sv, lineup, gs) in raw.items():
        a = 1 + regress_attack  * (att / att_mean - 1)
        g = 1 + regress_defense * (ga_raw[c] / ga_mean - 1)
        teams[c] = TeamRating(c, a, g, sv, sa, lineup, gs,
                              n_new=sum(1 for r in lineup if r.rookie or r.hist_gp == 0))
    return teams


# ── Game & season simulation ───────────────────────────────────────────────────

def _pois(k: int, lam: float) -> float:
    return math.exp(-lam + k * math.log(lam) - math.lgamma(k + 1))


def game_probs(home: TeamRating, away: TeamRating, ctx: dict) -> dict:
    h = math.sqrt(ctx["home_ratio"])
    lh = ctx["gpg"] * home.attack * away.ga * h
    la = ctx["gpg"] * away.attack * home.ga / h
    ph = pd = pa = 0.0
    for x in range(11):
        px = _pois(x, lh)
        for y in range(11):
            p = px * _pois(y, la)
            if x > y: ph += p
            elif x < y: pa += p
            else: pd += p
    tot = ph + pd + pa
    ph, pd, pa = ph / tot, pd / tot, pa / tot
    ot_h = lh / (lh + la)
    return {"lh": lh, "la": la, "reg_h": ph, "draw": pd, "reg_a": pa, "ot_h": ot_h,
            "win_h": ph + pd * ot_h}


def _series(a: str, b: str, schedule: str, P: dict, rng: random.Random) -> str:
    need = len(schedule) // 2 + 1
    wa = wb = 0
    for loc in schedule:
        p = P[(a, b)]["win_h"] if loc == "A" else 1 - P[(b, a)]["win_h"]
        if rng.random() < p: wa += 1
        else: wb += 1
        if wa == need: return a
        if wb == need: return b
    return a if wa > wb else b


def simulate_season(teams: dict[str, TeamRating], schedule: list[tuple[str, str]],
                    ctx: dict, n: int = 20_000, seed: int | None = None,
                    conferences: dict[str, list[str]] | None = CONFERENCES,
                    playoff_spots: int = 4) -> dict:
    rng = random.Random(seed)
    P = {(h, a): game_probs(teams[h], teams[a], ctx) for h in teams for a in teams if h != a}
    sched = [(h, a, P[(h, a)]) for h, a in schedule if h in teams and a in teams]
    confs = conferences or {"League": list(teams)}
    conf_of = {t: c for c, ts in confs.items() for t in ts}

    pts_hist = defaultdict(list)
    made = defaultdict(int); conf_first = defaultdict(int)
    conf_champ = defaultdict(int); cup = defaultdict(int)

    for _ in range(n):
        pts = dict.fromkeys(teams, 0)
        for h, a, p in sched:
            r = rng.random()
            if r < p["reg_h"]:
                pts[h] += REG_WIN
            elif r < p["reg_h"] + p["reg_a"]:
                pts[a] += REG_WIN
            elif rng.random() < p["ot_h"]:
                pts[h] += OT_WIN; pts[a] += OT_LOSS
            else:
                pts[a] += OT_WIN; pts[h] += OT_LOSS
        for t, v in pts.items():
            pts_hist[t].append(v)

        finalists = []
        for c, ts in confs.items():
            order = sorted(ts, key=lambda t: (pts[t], rng.random()), reverse=True)
            seeds = order[:playoff_spots]
            for t in seeds:
                made[t] += 1
            conf_first[seeds[0]] += 1
            if playoff_spots == 4 and conferences:
                s1, s2, s3, s4 = seeds
                # 1st seed picks the weaker of 3rd/4th (by rating).
                pick = min((s3, s4), key=lambda t: teams[t].strength)
                other = s4 if pick == s3 else s3
                w1 = _series(s1, pick, "ABA", P, rng)
                w2 = _series(s2, other, "ABA", P, rng)
                hi, lo = sorted((w1, w2), key=lambda t: (pts[t], rng.random()), reverse=True)
                champ = _series(hi, lo, "AABBA", P, rng)
                conf_champ[champ] += 1
                finalists.append(champ)
        if len(finalists) == 2:
            hi, lo = sorted(finalists, key=lambda t: (pts[t], rng.random()), reverse=True)
            cup[_series(hi, lo, "AABBA", P, rng)] += 1

    out = {}
    for t, tr in teams.items():
        v = sorted(pts_hist[t])
        gp = sum(1 for h, a, _ in sched if t in (h, a))
        out[t] = {
            "team": t, "conference": conf_of.get(t),
            "attack": round(tr.attack, 3), "goals_against_idx": round(tr.ga, 3),
            "proj_gf_pg": round(ctx["gpg"] * tr.attack * mean(teams[o].ga for o in teams if o != t), 2),
            "proj_ga_pg": round(ctx["gpg"] * tr.ga * mean(teams[o].attack for o in teams if o != t), 2),
            "team_sv": round(tr.sv, 3), "new_in_lineup": tr.n_new, "gp": gp,
            "proj_pts": round(mean(v), 1), "pts_p10": v[int(n * .10)], "pts_p90": v[int(n * .90)],
            "playoff_pct": round(100 * made[t] / n, 1),
            "conf_first_pct": round(100 * conf_first[t] / n, 1),
            "conf_title_pct": round(100 * conf_champ[t] / n, 1),
            "cup_pct": round(100 * cup[t] / n, 1),
            "top_players": [r.name for r in sorted(tr.lineup, key=lambda r: r.off, reverse=True)[:3]],
            "starter": tr.goalies[0].name,
        }
    return out


# ── Entry points ───────────────────────────────────────────────────────────────

LIVE_TEAM_IDS = {"BOS": 1, "MIN": 2, "MTL": 3, "NY": 4, "OTT": 5, "TOR": 6,
                 "SEA": 8, "VAN": 9, "DET": 10, "HAM": 11, "VGS": 12, "SJ": 13}


def project_live(n: int = 20_000, seed: int | None = 7,
                 regress_attack: float = REGRESS_ATTACK,
                 regress_defense: float = REGRESS_DEFENSE) -> dict:
    engine = get_engine(pool_pre_ping=True)
    with engine.connect() as conn:
        ratings, priors = build_player_ratings(conn, LIVE_HISTORY, preseason=LIVE_PRESEASON)
    rosters  = fetch_api_rosters(LIVE_PRESEASON, LIVE_TEAM_IDS)
    schedule = fetch_api_schedule(LIVE_TARGET)
    teams = build_team_ratings(rosters, ratings, priors, regress_attack, regress_defense)
    return simulate_season(teams, schedule, priors["ctx"], n=n, seed=seed)


def actual_points(conn, season_id: int) -> dict[str, int]:
    pts = defaultdict(int)
    for g in _rows(conn, """
        SELECT h.team_code AS h, a.team_code AS a, g.home_score AS hs, g.away_score AS as_,
               g.result_type AS rt
        FROM games g JOIN teams h ON h.team_id = g.home_team_id
        JOIN teams a ON a.team_id = g.away_team_id
        WHERE g.season_id = :s AND g.game_status = 'final'
    """, s=season_id):
        extra = g["rt"] in ("OT", "SO")
        win, lose = (g["h"], g["a"]) if g["hs"] > g["as_"] else (g["a"], g["h"])
        pts[win] += OT_WIN if extra else REG_WIN
        if extra:
            pts[lose] += OT_LOSS
    return dict(pts)


BACKTESTS = [  # (target season, history) — each projects a season from prior seasons only
    (8, [(5, 1.0), (1, 0.5)]),    # 2025-26 from 2024 + 2024-25
    (5, [(1, 1.0)]),              # 2024-25 from 2024
]
BACKTEST_CONFIGS = {             # label → (regress_attack, regress_defense)
    "no regression":   (1.0, 1.0),
    "chosen":          (REGRESS_ATTACK, REGRESS_DEFENSE),
    "defense only":    (0.0, REGRESS_DEFENSE),
}


def _final_games(conn, season_id: int) -> list[dict]:
    return [dict(r) for r in _rows(conn, """
        SELECT h.team_code AS h, a.team_code AS a, g.home_score > g.away_score AS hw
        FROM games g JOIN teams h ON h.team_id = g.home_team_id
        JOIN teams a ON a.team_id = g.away_team_id
        WHERE g.season_id = :s AND g.game_status = 'final'
    """, s=season_id)]


def backtest(n: int = 10_000, seed: int = 7) -> list[dict]:
    """
    Project past seasons using only earlier data and hindsight rosters, then score:
      - game level: Brier score and log loss of home-win probabilities, against a
        baseline that only knows the historical home win rate;
      - season level: MAE and Spearman of projected vs actual points.
    """
    from scipy.stats import spearmanr

    engine = get_engine(pool_pre_ping=True)
    out = []
    for target, history in BACKTESTS:
        with engine.connect() as conn:
            ratings, priors = build_player_ratings(conn, history)
            rosters, schedule = db_rosters_and_schedule(conn, target)
            actual = actual_points(conn, target)
            games = _final_games(conn, target)
            home_rate = mean(float(g["hw"]) for s, _ in history for g in _final_games(conn, s))
        ys = [float(g["hw"]) for g in games]

        def _score(ps):
            brier = mean((p - y) ** 2 for p, y in zip(ps, ys))
            ll = -mean(y * math.log(p) + (1 - y) * math.log(1 - p) for p, y in zip(ps, ys))
            return round(brier, 4), round(ll, 4)

        codes = sorted(actual)
        avg = mean(actual.values())
        res = {"target": target, "history": history, "n_games": len(games),
               "baseline": _score([home_rate] * len(games)),
               "baseline_equal_mae": round(mean(abs(actual[c] - avg) for c in codes), 2),
               "actual": actual, "configs": {}}
        for label, (ra, rd) in BACKTEST_CONFIGS.items():
            teams = build_team_ratings(rosters, ratings, priors, ra, rd)
            ps = [game_probs(teams[g["h"]], teams[g["a"]], priors["ctx"])["win_h"] for g in games]
            sim = simulate_season(teams, schedule, priors["ctx"], n=n, seed=seed, conferences=None)
            proj = {c: sim[c]["proj_pts"] for c in codes}
            res["configs"][label] = {
                "game": _score(ps),
                "mae": round(mean(abs(actual[c] - proj[c]) for c in codes), 2),
                "spearman": round(spearmanr([proj[c] for c in codes], [actual[c] for c in codes])[0], 3),
                "proj": proj,
            }
        out.append(res)
    return out


def _print_projection(res: dict):
    for conf in CONFERENCES:
        rows = sorted((r for r in res.values() if r["conference"] == conf),
                      key=lambda r: r["proj_pts"], reverse=True)
        print(f"\n  {conf.upper()} CONFERENCE")
        print(f"  {'Team':<5}{'Pts':>6}{'10-90%':>10}{'Playoff':>9}{'1st':>7}{'Conf':>7}{'Cup':>7}"
              f"{'GF/g':>6}{'GA/g':>6}{'SV%':>7}{'New':>5}  Starter / top skaters")
        for r in rows:
            print(f"  {r['team']:<5}{r['proj_pts']:>6.1f}{r['pts_p10']:>5}-{r['pts_p90']:<4}"
                  f"{r['playoff_pct']:>8.1f}%{r['conf_first_pct']:>6.1f}%{r['conf_title_pct']:>6.1f}%"
                  f"{r['cup_pct']:>6.1f}%{r['proj_gf_pg']:>6.2f}{r['proj_ga_pg']:>6.2f}"
                  f"{r['team_sv']:>7.3f}{r['new_in_lineup']:>5}  {r['starter']} / {', '.join(r['top_players'])}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20_000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--regress-attack", type=float, default=REGRESS_ATTACK)
    ap.add_argument("--regress-defense", type=float, default=REGRESS_DEFENSE)
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args()

    if args.backtest:
        for bt in backtest(n=min(args.n, 10_000), seed=args.seed):
            hist = " + ".join(str(h) for h, _ in bt["history"])
            print(f"\n  Backtest: season {bt['target']} from season(s) {hist}  ({bt['n_games']} games)")
            b = bt["baseline"]
            print(f"  {'home-rate baseline':<18} Brier {b[0]:.4f}  LogLoss {b[1]:.4f}"
                  f"   points MAE {bt['baseline_equal_mae']:.2f} (all teams equal)")
            for label, r in bt["configs"].items():
                print(f"  {label:<18} Brier {r['game'][0]:.4f}  LogLoss {r['game'][1]:.4f}"
                      f"   points MAE {r['mae']:.2f}  Spearman {r['spearman']:+.3f}")
    else:
        res = project_live(n=args.n, seed=args.seed, regress_attack=args.regress_attack,
                           regress_defense=args.regress_defense)
        _print_projection(res)
        if args.export:
            OUTPUT_DIR.mkdir(exist_ok=True)
            path = OUTPUT_DIR / "season_projection.json"
            path.write_text(json.dumps(res, indent=2), encoding="utf-8")
            print(f"\n  Exported → {path}")

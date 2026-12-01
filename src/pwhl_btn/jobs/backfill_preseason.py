"""
backfill_preseason.py — Load PWHL preseason games into the DB.

Preseason games live under their own HockeyTech season_id (2026-27 Pre-Season
= 10), so they're stored alongside regular-season games but never mixed into
regular-season queries, which all filter on season_id.

Usage:
    python -m pwhl_btn.jobs.backfill_preseason              # season 10
    python -m pwhl_btn.jobs.backfill_preseason --season 7   # 2025-26 preseason
"""

import argparse
import time

from pwhl_btn.db.models import Team
from pwhl_btn.jobs.backfill import Session, fetch_schedule, load_game, RATE_LIMIT

PRESEASON_ID = 10  # "2026-27 Pre-Season" in the HockeyTech seasons feed


def add_missing_teams(schedule, season_id, session):
    """Insert teams we've never seen (e.g. expansion clubs).

    Existing team rows are left untouched — rewriting their season_id would
    drop them out of analytics that join on teams.season_id.
    """
    added = []
    for g in schedule:
        for tid, name, code in (
            (g["home_team"], g["home_team_name"], g["home_team_code"]),
            (g["visiting_team"], g["visiting_team_name"], g["visiting_team_code"]),
        ):
            tid = int(tid)
            if session.get(Team, tid) is None:
                session.add(Team(team_id=tid, team_name=name, team_code=code,
                                 season_id=season_id))
                session.flush()
                added.append(code)
    session.commit()
    print(f"  New teams added: {', '.join(added) if added else 'none'}")


def backfill_preseason(season_id=PRESEASON_ID, resume=False):
    print(f"\nPWHL Preseason Backfill — season_id {season_id}")
    schedule = fetch_schedule(season_id)
    session = Session()
    try:
        add_missing_teams(schedule, season_id, session)
    finally:
        session.close()

    final = [g for g in schedule if str(g.get("final", "0")) == "1"]
    print(f"  {len(final)} final games out of {len(schedule)} scheduled")

    ok = fail = 0
    for i, g in enumerate(final, 1):
        gid = int(g["id"])
        print(f"  [{i:2d}/{len(final)}] Game {gid}...", end=" ", flush=True)
        if load_game(gid, resume=resume):
            ok += 1
            print("OK")
        else:
            fail += 1
            print("FAILED")
        time.sleep(RATE_LIMIT)
    print(f"\nDone: {ok} loaded, {fail} failed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, default=PRESEASON_ID)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    backfill_preseason(args.season, resume=args.resume)

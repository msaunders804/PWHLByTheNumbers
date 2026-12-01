"""
season_predictions_render.py — "Way Too Early Playoff Odds" 1080x1920 slide.

Reads the player-based preseason projection exported by
    python -m pwhl_btn.analytics.player_projection --export
and renders playoff and Walter Cup odds for all 12 teams, split by conference.

The callout is computed from the data (the tightest race among each conference's
top three projected teams) so the headline stat always matches the numbers.

Usage:
    python -m pwhl_btn.render.season_predictions_render
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

from pwhl_btn.analytics.player_projection import CONFERENCES
from pwhl_btn.db.db_queries import _logo_uri

TEMPLATE_DIR    = Path(__file__).parent / "templates"
OUTPUT_DIR      = Path(__file__).parent / "output"
PROJECTION_FILE = Path(__file__).resolve().parent.parent / "output" / "season_projection.json"

TEAM_CITY = {"BOS": "Boston", "HAM": "Hamilton", "MTL": "Montréal", "NY": "New York",
             "OTT": "Ottawa", "TOR": "Toronto", "DET": "Detroit", "MIN": "Minnesota",
             "SEA": "Seattle", "SJ": "San Jose", "VAN": "Vancouver", "VGS": "Vegas"}


def _tightest_race(proj: dict) -> tuple[str, list[dict], float]:
    """Conference whose top 3 projected teams are closest in projected points."""
    best = None
    for conf, codes in CONFERENCES.items():
        top3 = sorted((proj[c] for c in codes), key=lambda r: r["proj_pts"], reverse=True)[:3]
        spread = top3[0]["proj_pts"] - top3[-1]["proj_pts"]
        if best is None or spread < best[2]:
            best = (conf, top3, spread)
    return best


def build_context(proj: dict, n_sims: int = 20_000) -> dict:
    conferences = []
    for conf, codes in CONFERENCES.items():
        teams = sorted((proj[c] for c in codes), key=lambda r: r["playoff_pct"], reverse=True)
        conferences.append({"name": f"{conf}ern Conference",
                            "teams": [{**t, "logo": _logo_uri(t["team"])} for t in teams]})

    conf, top3, spread = _tightest_race(proj)
    names = [TEAM_CITY[t["team"]] for t in top3]
    callout_html = (f"The {conf} is a coin flip: <b>{names[0]}, {names[1]} &amp; {names[2]}</b> "
                    f"are separated by just <b>{spread:.1f} projected points</b>.")
    return {
        "badge": "Predictions",
        "n_sims": f"{n_sims:,}",
        "conferences": conferences,
        "callout_big": f"{spread:.1f} PTS",
        "callout_html": callout_html,
        "note": "Player-based model · preseason rosters · % of sims finishing top 4",
        "as_of": date.today().strftime("%b %-d, %Y") if not _windows() else date.today().strftime("%b %#d, %Y"),
    }


def _windows() -> bool:
    import os
    return os.name == "nt"


def render_season_predictions(out_dir: Path | None = None) -> Path:
    if not PROJECTION_FILE.exists():
        raise SystemExit(f"Missing {PROJECTION_FILE} — run: python -m pwhl_btn.analytics.player_projection --export")
    proj = json.loads(PROJECTION_FILE.read_text(encoding="utf-8"))

    out_dir = Path(out_dir) if out_dir else OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    env  = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    html = env.get_template("season_predictions.html").render(**build_context(proj))

    html_path = out_dir / "_render_season_predictions.html"
    html_path.write_text(html, encoding="utf-8")
    out_path = out_dir / "season_predictions.png"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(f"file://{html_path.resolve()}")
        try:
            page.evaluate("document.fonts.ready")
        except Exception:
            pass
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out_path), full_page=False)
        browser.close()
    html_path.unlink(missing_ok=True)
    print(f"[OK] rendered {out_path}")
    return out_path


if __name__ == "__main__":
    render_season_predictions()

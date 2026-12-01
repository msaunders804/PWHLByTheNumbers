"""
undertow_takeover_tour_render.py — Render the 2026-27 Takeover Tour map as a TikTok slide.

A 1080x1920 vertical card in Undertow's brand tokens (deep navy + coral + gold + blue):
a U.S./Canada map with all 19 tour cities, then the 24-game schedule.

Schedule source: PWHL release, Nov. 19, 2026
https://www.thepwhl.com/en/news/2026/november/19/pwhl-announces-largest-takeover-tour-to-date-with-24-games-across-19-cities

Boundaries: Natural Earth 1:50m admin-1 (US states + Canadian provinces), trimmed to
data/geo/na_regions.json.

Usage:
    python -m pwhl_btn.render.undertow_takeover_tour_render
"""
from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTPUT_DIR   = Path(__file__).parent / "output"
REGIONS_FILE = Path(__file__).resolve().parents[3] / "data" / "geo" / "na_regions.json"

# (date, away, home, time ET). Codes follow db_queries.TEAM_CODE_MAP.
# dx/dy/anchor place each city label relative to its dot (map viewBox units);
# leader=True draws a thin line from the dot to a label pushed out of a crowded area.
CITIES = [
    dict(name="Washington, D.C.", venue="Capital One Arena", lat=38.898, lon=-77.021, new=False, dx=60, dy=27, anchor="start", leader=True,
         games=[("Jan 2", "OTT", "BOS", "12 p.m."), ("Mar 10", "VGS", "DET", "7 p.m.")]),
    dict(name="Chicago", venue="United Center", lat=41.881, lon=-87.674, new=False, dx=0, dy=-20, anchor="middle",
         games=[("Jan 9", "DET", "MIN", "7 p.m.")]),
    dict(name="Nashville", venue="Bridgestone Arena", lat=36.159, lon=-86.778, new=True, dx=-16, dy=7, anchor="end",
         games=[("Jan 16", "SEA", "VGS", "3 p.m.")]),
    dict(name="Québec City", venue="Videotron Centre", lat=46.830, lon=-71.247, new=False, dx=-16, dy=7, anchor="end", ca=True,
         games=[("Jan 23", "BOS", "MTL", "2 p.m.")]),
    dict(name="Edmonton", venue="Rogers Place", lat=53.547, lon=-113.497, new=False, dx=0, dy=-19, anchor="middle", ca=True,
         games=[("Jan 23", "MIN", "VAN", "7 p.m.")]),
    dict(name="Pittsburgh", venue="PPG Paints Arena", lat=40.439, lon=-79.989, new=True, dx=-18, dy=52, anchor="middle", leader=True,
         games=[("Jan 24", "SEA", "SJ", "2 p.m.")]),
    dict(name="Saskatoon", venue="SaskTel Centre", lat=52.170, lon=-106.684, new=True, dx=16, dy=7, anchor="start", ca=True,
         games=[("Jan 30", "TOR", "HAM", "2 p.m.")]),
    dict(name="Tampa", venue="Benchmark International Arena", lat=27.943, lon=-82.452, new=True, dx=-16, dy=7, anchor="end",
         games=[("Jan 31", "MTL", "NY", "1 p.m.")]),
    dict(name="Halifax", venue="Scotiabank Centre", lat=44.648, lon=-63.574, new=False, dx=0, dy=-23, anchor="middle", ca=True,
         games=[("Feb 2", "BOS", "TOR", "6:30 p.m."), ("Feb 3", "HAM", "OTT", "6:30 p.m."), ("Mar 21", "VGS", "VAN", "4:30 p.m.")]),
    dict(name="Raleigh", venue="Lenovo Center", lat=35.803, lon=-78.722, new=False, dx=16, dy=7, anchor="start",
         games=[("Feb 6", "SJ", "MIN", "12:30 p.m.")]),
    dict(name="Denver", venue="Ball Arena", lat=39.749, lon=-105.008, new=False, dx=0, dy=-24, anchor="middle",
         games=[("Feb 7", "VAN", "VGS", "6 p.m."), ("Apr 9", "MIN", "SEA", "9 p.m.")]),
    dict(name="Philadelphia", venue="Xfinity Mobile Arena", lat=39.901, lon=-75.172, new=True, dx=19, dy=7, anchor="start",
         games=[("Feb 13", "VAN", "SJ", "1 p.m."), ("Apr 10", "NY", "TOR", "7:30 p.m.")]),
    dict(name="Calgary", venue="Scotiabank Saddledome", lat=51.037, lon=-114.052, new=False, dx=-16, dy=7, anchor="end", ca=True,
         games=[("Feb 15", "OTT", "HAM", "5 p.m.")]),
    dict(name="Los Angeles", venue="Crypto.com Arena", lat=34.043, lon=-118.267, new=True, dx=-16, dy=7, anchor="end",
         games=[("Feb 20", "MTL", "BOS", "3 p.m.")]),
    dict(name="Columbus", venue="Nationwide Arena", lat=39.969, lon=-83.006, new=True, dx=-16, dy=7, anchor="end",
         games=[("Feb 28", "SJ", "DET", "2 p.m.")]),
    dict(name="Hartford", venue="PeoplesBank Arena", lat=41.768, lon=-72.677, new=True, dx=14, dy=-10, anchor="start",
         games=[("Mar 12", "NY", "OTT", "7 p.m.")]),
    dict(name="Sunrise", venue="Amerant Bank Arena", lat=26.158, lon=-80.326, new=True, dx=16, dy=7, anchor="start",
         games=[("Mar 13", "DET", "SEA", "3 p.m.")]),
    dict(name="Buffalo", venue="KeyBank Center", lat=42.875, lon=-78.876, new=False, dx=-14, dy=-12, anchor="end",
         games=[("Mar 14", "HAM", "NY", "1 p.m.")]),
    dict(name="Winnipeg", venue="Canada Life Centre", lat=49.893, lon=-97.144, new=False, dx=16, dy=7, anchor="start", ca=True,
         games=[("Mar 27", "TOR", "MTL", "2 p.m.")]),
]

_MONTH = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4}


def _date_key(d: str) -> int:
    m, n = d.split()
    return _MONTH[m] * 100 + int(n)


def _schedule() -> list[dict]:
    rows = [
        dict(date=g[0], away=g[1], home=g[2], time=g[3], city=c["name"], new=c["new"])
        for c in CITIES for g in c["games"]
    ]
    return sorted(rows, key=lambda r: _date_key(r["date"]))


CONTEXT = {
    "kicker":   "Undertow · PWHL 2026–27",
    "title":    "Takeover Tour",
    "footnote": "undertowsports.com",
}


def render_undertow_takeover_tour(out_dir: Path | None = None, context: dict | None = None) -> Path:
    out_dir = Path(out_dir) if out_dir else OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    schedule = _schedule()
    assert len(schedule) == 24 and len(CITIES) == 19, "tour should be 24 games / 19 cities"
    n_games = len(schedule)
    stats = {
        "games": n_games,
        "cities": len(CITIES),
        "first_time": sum(c["new"] for c in CITIES),
        "us_games": sum(len(c["games"]) for c in CITIES if not c.get("ca")),
        "ca_games": sum(len(c["games"]) for c in CITIES if c.get("ca")),
    }
    half = (n_games + 1) // 2

    env  = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    html = env.get_template("undertow_takeover_tour.html").render(
        **{**CONTEXT, **(context or {})},
        stats=stats,
        cols=[schedule[:half], schedule[half:]],
        cities_json=json.dumps(CITIES, ensure_ascii=False),
        regions_json=REGIONS_FILE.read_text(encoding="utf-8"),
    )

    html_path = out_dir / "_render_undertow_takeover_tour.html"
    html_path.write_text(html, encoding="utf-8")

    out_path = out_dir / "undertow_takeover_tour.png"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page    = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(f"file://{html_path.resolve()}")
        page.wait_for_function("window.__mapReady === true", timeout=20000)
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
    render_undertow_takeover_tour()

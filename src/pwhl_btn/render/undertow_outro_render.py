"""
undertow_outro_render.py — Render the "Go to Undertow Sports" TikTok end card.

A 1080x1920 vertical closing slide that drives viewers to undertowsports.com,
styled with Undertow's brand tokens (deep navy + coral + gold) and a sunset motif.

Usage:
    python -m pwhl_btn.render.undertow_outro_render
"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTPUT_DIR   = Path(__file__).parent / "output"

# Copy tweaks live here so the card can be re-themed without touching the HTML.
CONTEXT = {
    "kicker":       "PWHL Fantasy",
    "wordmark":     "UNDERTOW",
    "tagline_html": "Built <em>by women</em>, for women's sports.",
    "cta_lead":     "Play free at",
    "url":          "undertowsports.com",
    "footnote":     "PWHL Fantasy Leagues · 2026–27 Season",
}


def render_undertow_outro(out_dir: Path | None = None, context: dict | None = None) -> Path:
    out_dir = Path(out_dir) if out_dir else OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    env  = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    html = env.get_template("undertow_outro.html").render(**{**CONTEXT, **(context or {})})

    html_path = out_dir / "_render_undertow_outro.html"
    html_path.write_text(html, encoding="utf-8")

    out_path = out_dir / "undertow_outro.png"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page    = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(f"file://{html_path.resolve()}")
        # Wait for the webfonts (Sora/Inter) to finish loading before the shot.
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
    render_undertow_outro()

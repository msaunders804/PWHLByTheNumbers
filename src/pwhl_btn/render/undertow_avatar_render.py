"""
undertow_avatar_render.py — Render the Undertow Sports social profile picture.

A 1080x1080 square avatar in the same sunset/wave style as the TikTok end card
(undertow_outro_render.py). Key content sits inside the centre circle so it
survives the circular crop used by Instagram, TikTok and X.

Usage:
    python -m pwhl_btn.render.undertow_avatar_render
"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTPUT_DIR   = Path(__file__).parent / "output"

CONTEXT = {
    "wordmark_lines": ["UNDER", "TOW"],  # stacked so it stays big inside a circle crop
    "subline":  "SPORTS",
}


def render_undertow_avatar(out_dir: Path | None = None, context: dict | None = None) -> Path:
    out_dir = Path(out_dir) if out_dir else OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    env  = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    html = env.get_template("undertow_avatar.html").render(**{**CONTEXT, **(context or {})})

    html_path = out_dir / "_render_undertow_avatar.html"
    html_path.write_text(html, encoding="utf-8")

    out_path = out_dir / "undertow_avatar.png"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page    = browser.new_page(viewport={"width": 1080, "height": 1080})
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
    render_undertow_avatar()

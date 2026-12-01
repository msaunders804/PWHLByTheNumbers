"""
undertow_promo_render.py — Render the Undertow Sports brand promo card.

A 1080x1920 vertical brand card built from the Undertow outro, with the PWHL
Fantasy copy removed and the content centred in the frame. Use it as a general
"go to Undertow" promo, independent of any specific product.

Usage:
    python -m pwhl_btn.render.undertow_promo_render
"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTPUT_DIR   = Path(__file__).parent / "output"

# kicker/footnote are optional in the template; leave them empty to hide them.
CONTEXT = {
    "kicker":       "",
    "wordmark":     "UNDERTOW",
    "tagline_html": "Built <em>by women</em>, for women's sports.",
    "cta_lead":     "Find us at",
    "url":          "undertowsports.com",
    "footnote":     "",
}


def render_undertow_promo(out_dir: Path | None = None, context: dict | None = None) -> Path:
    out_dir = Path(out_dir) if out_dir else OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    env  = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    html = env.get_template("undertow_promo.html").render(**{**CONTEXT, **(context or {})})

    html_path = out_dir / "_render_undertow_promo.html"
    html_path.write_text(html, encoding="utf-8")

    out_path = out_dir / "undertow_promo.png"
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
    render_undertow_promo()

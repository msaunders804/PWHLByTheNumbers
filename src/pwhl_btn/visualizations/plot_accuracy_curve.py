"""
plot_accuracy_curve.py — Spearman rank correlation vs season progress chart.

Both seasons are computed live from the DB (both complete) via run_validation at
each snapshot. Significance (p < 0.05) is derived per-point, so no single global
threshold line is drawn — the critical rho differs between the 6-team (S7) and
8-team (S8) seasons. Requires PWHL_DATABASE_URL to be set.

Outputs:
    output/accuracy_curve.png
    output/accuracy_curve.svg

Run from repo root:
    PYTHONPATH=src python src/pwhl_btn/visualizations/plot_accuracy_curve.py
"""

from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.lines as mlines

from pwhl_btn.analytics.monte_carlo import run_validation

PWHL_BTN_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR   = PWHL_BTN_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

S7_SEASON_ID = 5
S8_SEASON_ID = 8
SNAPSHOT_PCTS = [33, 50, 67, 80, 90]


def compute_season(season_id: int, label: str) -> list:
    """Run validation at each snapshot; return [(pct, rho, significant), ...]."""
    print(f"  Running {label} validation at each snapshot...")
    data = []
    for pct in SNAPSHOT_PCTS:
        result = run_validation(season_id=season_id, game_pct=pct / 100, verbose=False)
        if not result:
            print(f"    {pct}% — skipped (no data)")
            continue
        rho = result["spearman"]
        sig = result["p_value"] < 0.05
        data.append((pct, rho, sig))
        print(f"    {pct}% — rho={rho:.3f}  p={result['p_value']:.3f}  {'*' if sig else ''}")
    return data


# ── Both seasons — computed live from the DB ──────────────────────────────────

S7_DATA = compute_season(S7_SEASON_ID, "24-25 (6 teams)")
S8_DATA = compute_season(S8_SEASON_ID, "25-26 (8 teams)")

if not S7_DATA:
    raise SystemExit("  No Season 7 data returned — is season_id=5 populated in the DB?")
if not S8_DATA:
    raise SystemExit("  No Season 8 data returned — is season_id=8 populated in the DB?")

# ── BTN brand colors ──────────────────────────────────────────────────────────

BG       = "#ffffff"
FG       = "#000000"
GRID     = "#dddddd"
S7_COLOR = "#8c52ff"   # purple — Season 7
S8_COLOR = "#ff8c42"   # orange — Season 8 (colorblind-safe pair with purple)

# ── Figure setup ──────────────────────────────────────────────────────────────

fig, ax = plt.subplots(figsize=(9, 5.5))
fig.patch.set_facecolor(BG)
ax.set_facecolor(BG)

ax.set_xlim(25, 95)
ax.set_ylim(0.0, 1.05)
ax.set_xticks([33, 50, 67, 80, 90])
ax.set_xticklabels(["33%", "50%", "67%", "80%", "90%"], color=FG, fontsize=13)
ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
ax.set_yticklabels(["0.0", "0.2", "0.4", "0.6", "0.8", "1.0"], color=FG, fontsize=13)
ax.tick_params(colors=FG, which="both", length=0)
for spine in ax.spines.values():
    spine.set_edgecolor(GRID)
ax.yaxis.grid(True, color=GRID, linewidth=0.6, linestyle="--", zorder=0)
ax.xaxis.grid(True, color=GRID, linewidth=0.4, linestyle=":", zorder=0)
ax.set_axisbelow(True)

# ── Plot helper ───────────────────────────────────────────────────────────────

def plot_season(data, color, label, label_dy, offsets=None):
    """
    Plot one season's curve. Filled marker = significant (p < 0.05),
    hollow = not. label_dy sets whether rho labels sit above (+) or below (-)
    the line, to keep the two series' labels from colliding.
    """
    offsets = offsets or {}
    pts = sorted(data, key=lambda p: p[0])
    ax.plot([x for x, _, _ in pts], [y for _, y, _ in pts],
            color=color, linewidth=2.2, linestyle="-",
            zorder=4, label=label)
    for x, y, sig in pts:
        ax.plot(x, y, "o", color=color, markersize=8 if sig else 7,
                markerfacecolor=color if sig else BG,
                markeredgewidth=1.5, zorder=5)
        # Per-point override (dx, dy, ha) for the crowded back-half labels;
        # otherwise fall back to the season default (5, label_dy, "left").
        dx, dy, ha = offsets.get(x, (5, label_dy, "left"))
        ax.annotate(f"rho={y:.3f}", xy=(x, y), xytext=(dx, dy),
                    textcoords="offset points", color=color, ha=ha,
                    fontsize=12.5 if sig else 12,
                    alpha=1.0 if sig else 0.65)


# S7 labels above the line, S8 labels below — reduces overlap where the two
# curves converge in the back half of the season. At 80% the two points nearly
# coincide, so the labels flank them (S7 up-left, S8 up-right); at 90% both sit
# to the left of their points to avoid the right frame edge.
plot_season(S7_DATA, S7_COLOR, "24-25 - validation", label_dy=8,
            offsets={80: (8, 1, "left"), 90: (8, 2, "left")})
plot_season(S8_DATA, S8_COLOR, "25-26 - validation", label_dy=-16,
            offsets={80: (8, 15, "left"), 90: (8, 2, "left")})

# ── Legend ────────────────────────────────────────────────────────────────────

handles = [
    mlines.Line2D([], [], color=S7_COLOR, linewidth=2.2, linestyle="-",
                  marker="o", markersize=7, markerfacecolor=S7_COLOR,
                  label="24-25 (6 teams)"),
    mlines.Line2D([], [], color=S8_COLOR, linewidth=2.2, linestyle="-",
                  marker="o", markersize=7, markerfacecolor=S8_COLOR,
                  label="25-26 (8 teams)"),
    mlines.Line2D([], [], color=FG, linewidth=0, marker="o", markersize=7,
                  markerfacecolor=BG, markeredgecolor=FG, markeredgewidth=1.5,
                  label="hollow = not significant (p ≥ 0.05)"),
]
ax.legend(handles=handles, loc="lower right", fontsize=9,
          facecolor="#f5f5f5", edgecolor=GRID,
          labelcolor=FG, framealpha=0.9)

# ── Labels & title ────────────────────────────────────────────────────────────

ax.set_xlabel("Season progress (% of games played)",
              color=FG, fontsize=14, labelpad=8)
ax.set_ylabel("Spearman rank correlation (rho)",
              color=FG, fontsize=14, labelpad=8)

ax.set_title(
    "Predictive Accuracy Rises Through the Season",
    color=FG, fontsize=15, fontweight="600", pad=24, loc="center",
)
ax.text(0.5, 1.03,
        "Spearman rank correlation · 24-25 (6 teams) vs 25-26 (8 teams)",
        transform=ax.transAxes, ha="center", va="bottom",
        color="#888888", fontsize=9.5)

fig.text(0.99, 0.01, "ByTheNumbers · PWHL Analytics",
         ha="right", va="bottom", color="#444444", fontsize=7.5)

# ── Save ──────────────────────────────────────────────────────────────────────

plt.tight_layout(pad=1.4)
png_path = OUTPUT_DIR / "accuracy_curve.png"
svg_path = OUTPUT_DIR / "accuracy_curve.svg"
fig.savefig(png_path, dpi=200, bbox_inches="tight", facecolor=BG)
fig.savefig(svg_path, format="svg", bbox_inches="tight", facecolor=BG)
plt.close()

print(f"\n  Saved -> {png_path}")
print(f"  Saved -> {svg_path}")

"""Make the README demo chart from a real query result.

Run from the project root:  python scripts/make_demo.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from ask_warehouse.agent import ask
from ask_warehouse.paths import DEFAULT_DB, ROOT


def main():
    answer = ask("Revenue by category", DEFAULT_DB)
    labels = [row[0] for row in answer.rows]
    values = [row[1] for row in answer.rows]

    fig, ax = plt.subplots(figsize=(9, 4.8))
    bars = ax.bar(labels, values, color="#2563eb")
    ax.set_title("Ask-Your-Warehouse: \"Revenue by category\"")
    ax.set_ylabel("Net revenue ($)")
    ax.yaxis.set_major_formatter(lambda value, _pos: f"${value:,.0f}")
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2, value,
            f"${value:,.0f}", ha="center", va="bottom", fontsize=9,
        )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()

    out = ROOT / "docs" / "demo-revenue-by-category.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=160)
    print(f"Wrote {out}")
    print(answer.summary)


if __name__ == "__main__":
    main()

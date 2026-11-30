"""Write aggregate CSVs and charts. Only aggregates are published, never raw seat maps."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import analysis as A  # noqa: E402

COLORS = {A.DOOMSDAY: "#7a3db8", A.DUNE: "#c8892b"}
LABELS = {A.DOOMSDAY: "Avengers: Doomsday", A.DUNE: "Dune: Part Three"}


def build(df: pd.DataFrame, out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    cur = A.latest(df)
    matched = A.matched_theaters(cur)
    tables = {
        "overall_matched.csv": A.head_to_head(matched),
        "by_country.csv": A.head_to_head(matched, by=["country"]),
        "by_chain.csv": A.head_to_head(matched, by=["chain"]),
        "by_city.csv": A.head_to_head(matched, by=["country", "city"]),
        "by_format.csv": A.sell_through(cur, by=["fmt_group"]),
        "by_show_date.csv": A.head_to_head(matched, by=["show_date"]),
        "daily_gap.csv": A.daily_gap(df),
    }
    for name, t in tables.items():
        p = out / name
        t.to_csv(p, index=False)
        written.append(p)

    p = out / "summary.json"
    p.write_text(json.dumps(A.summary(df), indent=2))
    written.append(p)

    written += _charts(df, out)
    return written


def _charts(df: pd.DataFrame, out: Path) -> list[Path]:
    paths = []
    per_day = A.sell_through(A.matched_theaters(A.latest_per_day(df)), by=["capture_date"])

    fig, ax = plt.subplots(figsize=(9, 4.5))
    for film, g in per_day.groupby("film"):
        ax.plot(g["capture_date"], g["sell_through_pct"], marker="o",
                color=COLORS.get(film), label=LABELS.get(film, film))
    ax.set_title("Opening-weekend sell-through by capture date (matched theaters)")
    ax.set_ylabel("% of seats sold")
    ax.grid(alpha=0.3)
    ax.legend(frameon=False)
    fig.autofmt_xdate()
    fig.tight_layout()
    p = out / "sell_through_by_day.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    paths.append(p)

    fmt = A.sell_through(A.latest(df), by=["fmt_group"])
    if not fmt.empty:
        piv = fmt.pivot(index="fmt_group", columns="film", values="sell_through_pct").fillna(0)
        fig, ax = plt.subplots(figsize=(7, 4))
        width = 0.38
        xs = range(len(piv.index))
        for i, film in enumerate(piv.columns):
            ax.bar([x + (i - 0.5) * width for x in xs], piv[film], width,
                   color=COLORS.get(film), label=LABELS.get(film, film))
        ax.set_xticks(list(xs), piv.index)
        ax.set_ylabel("% of seats sold")
        ax.set_title("Sell-through by format (latest snapshot)")
        ax.legend(frameon=False)
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        p = out / "sell_through_by_format.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        paths.append(p)
    return paths

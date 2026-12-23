"""Hình cho mục "Từ score đến position" của báo cáo cuối (chỉ Development).

Trái: chênh lệch Sharpe so với P1 kèm CI 95%. Phải: PnL cộng dồn của P1, P2, P3. C01, chưa làm mượt, gross.
Input:  docs/reports/v2/position/tables/c01.csv, outputs/reports/position_dev/daily.parquet (script 50)
Output: docs/reports/v2/final_report/figures/position_methods_dev.png
Chạy:   python scripts/01_pipeline/51_plot_position_dev.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "reports" / "v2" / "final_report" / "figures" / "position_methods_dev.png"
LABELS = {
    "raw_demean": "P2 raw, trừ trung bình", "raw_split": "P3 raw, sign-split",
    "winsor_demean": "P4 chặn cực trị, trừ trung bình", "winsor_split": "P5 chặn cực trị, sign-split",
    "tail20": "P6 hai đầu 20%", "tail10": "P7 hai đầu 10%",
    "rank_invvol": "P8 rank chia biến động", "split_invvol": "P9 sign-split chia biến động",
}
LINES = [("rank_demean", "P1 rank", "#191919"), ("raw_demean", "P2 trừ trung bình", "#257de0"),
         ("raw_split", "P3 sign-split", "#f47230")]
INK2, GRID, AXIS = "#666666", "#e7e7e7", "#c2c2c2"


def comma(digits: int):
    return FuncFormatter(lambda v, _: f"{v:.{digits}f}".replace(".", ",").replace("-", "−"))


def main() -> None:
    t = pd.read_csv(ROOT / "docs" / "reports" / "v2" / "position" / "tables" / "c01.csv")
    t = t[~t["smoothed"]].set_index("method")
    pnl = pd.read_parquet(ROOT / "outputs" / "reports" / "position_dev" / "daily.parquet")
    if pnl.index.max() > pd.Timestamp("2023-12-29"):
        raise RuntimeError("Có PnL sau 29/12/2023: không được vẽ OOS.")

    plt.rcParams.update({"font.size": 9, "axes.edgecolor": AXIS, "xtick.color": INK2, "ytick.color": INK2})
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.9), gridspec_kw={"width_ratios": [1, 1.15]}, layout="constrained")

    d = t.loc[list(LABELS)]
    d = d.assign(diff=d["sharpe"] - t.loc["rank_demean", "sharpe"]).sort_values("diff")
    y = range(len(d))
    a.hlines(y, d["diff_ci95_lo"], d["diff_ci95_hi"], color="#257de0", linewidth=2)
    a.plot(d["diff"], y, "o", color="#257de0", markersize=6)
    a.axvline(0, color="#191919", linewidth=1)
    a.set_yticks(list(y), [LABELS[m] for m in d.index])
    a.tick_params(axis="y", length=0, labelcolor="#191919")
    a.set_xlabel("Chênh lệch Sharpe so với P1 (CI 95%)", color=INK2)
    a.xaxis.set_major_formatter(comma(1))
    a.grid(axis="x", color=GRID, linewidth=0.8)

    ends = []
    for m, name, color in LINES:
        c = 100 * pnl[f"pnl|{m}|base"].fillna(0).cumsum()
        b.plot(c.index, c, color=color, linewidth=1.5, label=name)
        ends.append((c.iloc[-1], name, color, c.index[-1]))
    for v, name, color, x in ends:
        b.annotate(name, (x, v), xytext=(5, 0), textcoords="offset points", color=color, va="center")
    b.set_xlim(pnl.index[0], pnl.index[-1] + pd.Timedelta(days=1500))
    b.set_xticks([pd.Timestamp(f"{y}-01-01") for y in (2005, 2009, 2013, 2017, 2021)], [2005, 2009, 2013, 2017, 2021])
    b.set_ylabel("PnL cộng dồn (% vốn gross)", color=INK2)
    b.yaxis.set_major_formatter(comma(0))
    b.grid(axis="y", color=GRID, linewidth=0.8)
    for ax in (a, b):
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    a.spines["left"].set_visible(False)
    fig.savefig(OUT, dpi=200)
    print(OUT)


if __name__ == "__main__":
    main()

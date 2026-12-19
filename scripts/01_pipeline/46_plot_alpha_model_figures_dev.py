"""Hình cho phần Alpha/Model của báo cáo cuối (chỉ Development).

Mục đích: vẽ PnL cộng dồn 2005–2023 của danh mục gộp C01 (rank) và 4 alpha thành phần.
Input:  outputs/reports/long_short_dev/daily_pnl.parquet           (script 40)
        outputs/reports/long_short_dev/combined/daily_pnl.parquet  (script 44)
Output: docs/reports/v2/final_report/figures/cumulative_pnl_rank_2005_2023.png
Chạy:   python scripts/01_pipeline/46_plot_alpha_model_figures_dev.py
Báo lỗi nếu có ngày sau 29/12/2023.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "outputs" / "reports" / "long_short_dev"
OUT = ROOT / "docs" / "reports" / "v2" / "final_report" / "figures"
DEV_END = pd.Timestamp("2023-12-29")
START = pd.Timestamp("2005-01-01")

# Thành phần đọc từ run_stamp của script 44 (transform rank), nên hình tự khớp khi kết quả chọn thay đổi.
# Màu: bảng màu phân loại theo thứ tự cố định; danh mục gộp dùng mực chính.
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
LABELS = {
    "A01_reversal_5d_teacher": "A01 reversal 5 ngày",
    "H10_clv_pressure_delta9": "H10 CLV pressure",
    "M04_gbdt7_wf_ext": "M04 GBDT 7 lá",
    "H04_intraday_range_rev": "H04 intraday range",
}


def components() -> list:
    stamp = json.loads((REPORT / "combined" / "run_stamp.json").read_text(encoding="utf-8"))
    names = stamp["selected"]["rank"]
    if len(names) > len(PALETTE):
        raise RuntimeError("Quá 8 thành phần: cần gộp nhóm trước khi vẽ.")
    return [(f"{n}|rank", LABELS.get(n, n.split("_")[0]), PALETTE[i]) for i, n in enumerate(names)]


SERIES = components()
COMBINED = ("C01_equal_weight|rank", "C01 gộp (rank)", "#191919")
INK2, GRID, AXIS = "#666666", "#e7e7e7", "#c2c2c2"


def load() -> pd.DataFrame:
    comp = pd.read_parquet(REPORT / "daily_pnl.parquet")
    comb = pd.read_parquet(REPORT / "combined" / "daily_pnl.parquet")
    df = comp[[c for c, _, _ in SERIES]].join(comb[[COMBINED[0]]], how="outer")
    if df.dropna(how="all").index.max() > DEV_END:
        raise RuntimeError("Có PnL sau 29/12/2023: không được vẽ OOS.")
    return df.loc[START:DEV_END]


def main() -> None:
    df = load()
    cum = df.fillna(0.0).cumsum() * 100  # lợi suất cộng dồn (không gộp lãi), %
    OUT.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=200)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(AXIS)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(colors=INK2, labelsize=8)

    ends = []
    for col, label, color in SERIES:
        ax.plot(cum.index, cum[col], color=color, linewidth=1.3, label=label)
        ends.append([cum[col].iloc[-1], label])
    col, label, color = COMBINED
    ax.plot(cum.index, cum[col], color=color, linewidth=2.2, label=label)
    ends.append([cum[col].iloc[-1], label])

    # Nhãn trực tiếp ở cuối đường, giãn cách tối thiểu để không chồng nhau.
    ends.sort()
    gap = (cum.max().max() - cum.min().min()) * 0.045
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + gap)
    x_end = cum.index[-1] + pd.Timedelta(days=60)
    for y, label in ends:
        ax.text(x_end, y, label, fontsize=7.5, color="#191919", va="center")

    ax.set_xlim(cum.index[0], cum.index[-1] + pd.Timedelta(days=1500))
    ax.set_ylabel("Lợi suất cộng dồn (%)", color=INK2, fontsize=8)
    ax.set_title(f"PnL cộng dồn của danh mục gộp C01 và {len(SERIES)} alpha thành phần, 2005–2023",
                 loc="left", fontsize=10, color="#191919")
    fig.text(0.01, 0.01, "Walk-forward Development, gross, chưa tính phí; cộng dồn lợi suất ngày "
             "(không gộp lãi). Transform rank, mỗi danh mục có gross = 1.",
             fontsize=7, color=INK2)
    # Không cần chú giải: mọi đường đã có tên ở cuối. Trục x dừng ở 29/12/2023 (không có vùng OOS).
    ax.set_xticks([pd.Timestamp(f"{y}-01-01") for y in (2005, 2009, 2013, 2017, 2021)])
    ax.set_xticklabels(["2005", "2009", "2013", "2017", "2021"])
    ax.spines["bottom"].set_bounds(mdates.date2num(cum.index[0]), mdates.date2num(cum.index[-1]))
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path = OUT / "cumulative_pnl_rank_2005_2023.png"
    fig.savefig(path)
    print(f"Đã ghi {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

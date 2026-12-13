"""
Script 48: Độ nhạy phí giao dịch, phí hòa vốn, turnover theo năm (chỉ Development) — việc T4
===========================================================================================
Mục đích
    Từ PnL gross và turnover ngày đã có, tính PnL ròng ở các mức phí 0 / 2 / 5 / 10 bps, phí hòa vốn và
    turnover theo năm cho từng danh mục (từng alpha × transform × biến thể làm mượt của script 45, và danh mục
    gộp C01 của script 44, qua script 45 --only-combined).

Mô hình phí (quy ước giống `breakeven_cost_bps` trong script 44)
    net[t+1] = gross[t+1] - c * 1e-4 * turnover[t]       turnover[t] = sum_i |w[i,t] - w[i,t-1]|  (2,0 = thay cả sổ)
    c là bps trên mỗi đơn vị giá trị giao dịch (tính trên tổng Δ|w|, hai chiều). Chỉ phí giao dịch tỷ lệ với turnover:
    không có tác động thị trường, phí vay cổ phiếu bên short, giới hạn thanh khoản. gross, close-to-close.
    Phí hòa vốn = 1e4 * mean(gross) / mean(turnover): mức c mà lợi suất ròng trung bình bằng 0.
    Mọi con số của một danh mục được tính trên cùng tập ngày có cả PnL lẫn turnover, nên net ở 0 bps = gross.
    Đây là đánh giá tín hiệu lý thuyết: prediction chỉ có sau Close ngày t, không khớp lệnh được ở Close t.

Biến thể được chọn theo quy tắc khai báo trước: Sharpe ròng cao nhất ở mức phí --select-cost (mặc định 5 bps) trên
cửa sổ chính 2005–2023, cho từng (alpha, transform). Bảng đầy đủ luôn được ghi; không chỉ biến thể thắng.

Input   : các thư mục chứa daily_pnl.parquet và daily_turnover.parquet cùng nhãn cột, do script 45 ghi:
          outputs/reports/turnover_dev (A01, A02, M03, M04 × biến thể) và
          outputs/reports/turnover_dev_combined (danh mục gộp C01, chạy `45_... --only-combined --out-dir ...`).
          Thư mục thiếu một trong hai file bị bỏ qua kèm thông báo. Nhãn cột: "alpha|transform|variant".
Output  : outputs/reports/cost_dev/
    cost_sensitivity.csv   (nhãn, cửa sổ, mức phí) -> Sharpe/ann_return/max_drawdown ròng, phí hòa vốn, CI95 (cửa sổ chính)
    breakeven.csv          phí hòa vốn theo cửa sổ cho từng nhãn
    turnover_by_year.csv   theo năm: turnover, ann_return và Sharpe ròng ở từng mức phí
    selected_variants.csv  biến thể có Sharpe ròng cao nhất ở --select-cost cho từng (alpha, transform)
    run_stamp.json
Không đọc dữ liệu >= 2024: script báo lỗi nếu có ngày sau ngày cuối Development (29/12/2023).

Chạy    : python scripts/01_pipeline/48_cost_sensitivity_dev.py
          python scripts/01_pipeline/48_cost_sensitivity_dev.py --dirs outputs/reports/turnover_dev outputs/reports/turnover_dev_combined
          python scripts/01_pipeline/48_cost_sensitivity_dev.py --selftest      (dữ liệu giả, không cần data)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

from src.evaluation import block_bootstrap_ci, summarize_pnl

OUT_DIR = PROJECT_ROOT / "outputs" / "reports" / "cost_dev"
DEFAULT_DIRS = ["outputs/reports/turnover_dev", "outputs/reports/turnover_dev_combined"]
COSTS_BPS = (0.0, 2.0, 5.0, 10.0)
WINDOWS = {
    "wf_2005_2023": ("2005-01-01", "2023-12-29"),
    "wf_2005_2012": ("2005-01-01", "2012-12-31"),
    "wf_2013_2018": ("2013-01-01", "2018-12-31"),
    "wf_2019_2023": ("2019-01-01", "2023-12-29"),
}
PRIMARY_WINDOW = "wf_2005_2023"
DEV_END = "2023-12-29"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_label(label: str) -> tuple:
    """'A01|rank|ema_a0.3' -> (alpha, transform, variant); 'C01_equal_weight|rank' -> (alpha, transform, 'combined')."""
    parts = label.split("|")
    if len(parts) >= 3:
        return parts[0], parts[1], "|".join(parts[2:])
    if len(parts) == 2:
        return parts[0], parts[1], "combined"
    return label, "", ""


def net_pnl(gross: pd.Series, turnover: pd.Series, cost_bps: float) -> pd.Series:
    """net[t+1] = gross[t+1] - cost_bps * 1e-4 * turnover[t]  (turnover đã căn theo ngày thực hiện, cùng chỉ số với gross)."""
    return gross - cost_bps * 1e-4 * turnover


def common_sample(gross: pd.Series, turnover: pd.Series) -> tuple:
    idx = gross.dropna().index.intersection(turnover.dropna().index)
    return gross.loc[idx].astype(float), turnover.loc[idx].astype(float)


def breakeven_bps(gross: pd.Series, turnover: pd.Series) -> float:
    g, t = common_sample(gross, turnover)
    mt = t.mean() if len(t) else np.nan
    return float(1e4 * g.mean() / mt) if len(g) and mt and mt > 0 else np.nan


def evaluate_label(label: str, gross: pd.Series, turnover: pd.Series, costs=COSTS_BPS, windows=WINDOWS,
                   primary: str = PRIMARY_WINDOW, n_boot: int = 500) -> tuple:
    """Trả về (các dòng cost_sensitivity, các dòng breakeven, các dòng theo năm) cho một nhãn."""
    alpha, transform, variant = parse_label(label)
    base = {"label": label, "alpha": alpha, "transform": transform, "variant": variant}
    rows, be_rows, year_rows = [], [], []
    g_all, t_all = common_sample(gross, turnover)
    for win, (start, end) in windows.items():
        sel = (g_all.index >= pd.Timestamp(start)) & (g_all.index <= pd.Timestamp(end))
        g, t = g_all[sel], t_all[sel]
        if len(g) < 50:
            continue
        be_rows.append({**base, "window": win, "n_days": len(g), "mean_turnover": float(t.mean()),
                        "gross_ann_return": 252.0 * float(g.mean()), "breakeven_bps": breakeven_bps(g, t)})
        for c in costs:
            p = net_pnl(g, t, c)
            row = {**base, "window": win, "cost_bps": c}
            row.update(summarize_pnl(p, turnover=t))
            row["breakeven_bps"] = be_rows[-1]["breakeven_bps"]
            if win == primary and n_boot > 0:
                lo, hi = block_bootstrap_ci(p.to_numpy(), stat="sharpe", n_boot=n_boot)
                row.update({"sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi})
            rows.append(row)
    sel = (g_all.index >= pd.Timestamp(windows[primary][0])) & (g_all.index <= pd.Timestamp(windows[primary][1]))
    g, t = g_all[sel], t_all[sel]
    for year, gy in g.groupby(g.index.year):
        ty = t.loc[gy.index]
        if len(gy) < 20:
            continue
        for c in costs:
            s = summarize_pnl(net_pnl(gy, ty, c))
            year_rows.append({**base, "year": int(year), "cost_bps": c, "n_days": s["n_days"],
                              "mean_turnover": float(ty.mean()), "ann_return": s["ann_return"], "sharpe": s["sharpe"]})
    return rows, be_rows, year_rows


def select_variants(cost_table: pd.DataFrame, select_cost: float, primary: str = PRIMARY_WINDOW) -> pd.DataFrame:
    """Với mỗi (alpha, transform): biến thể có Sharpe ròng cao nhất ở `select_cost` trên cửa sổ chính (kèm dòng base)."""
    t = cost_table[(cost_table["window"] == primary) & (cost_table["cost_bps"] == select_cost)]
    out = []
    for (alpha, transform), grp in t.groupby(["alpha", "transform"]):
        best = grp.loc[grp["sharpe"].idxmax()]
        ref = grp[grp["variant"] == "base"]
        out.append({
            "alpha": alpha, "transform": transform, "select_cost_bps": select_cost, "best_variant": best["variant"],
            "best_net_sharpe": best["sharpe"], "best_mean_turnover": best["mean_turnover"],
            "best_ann_return": best["ann_return"], "best_breakeven_bps": best["breakeven_bps"],
            "base_net_sharpe": float(ref["sharpe"].iloc[0]) if len(ref) else np.nan,
            "base_mean_turnover": float(ref["mean_turnover"].iloc[0]) if len(ref) else np.nan,
        })
    return pd.DataFrame(out)


def run(pnl: pd.DataFrame, to: pd.DataFrame, costs=COSTS_BPS, windows=WINDOWS, primary=PRIMARY_WINDOW,
        n_boot: int = 500, dev_end: str = DEV_END):
    if pnl.index.max() > pd.Timestamp(dev_end) or to.index.max() > pd.Timestamp(dev_end):
        raise RuntimeError(f"Có ngày sau ngày cuối Development {dev_end}: không được đánh giá (OOS đóng băng).")
    labels = [c for c in pnl.columns if c in to.columns]
    skipped = sorted(set(pnl.columns) ^ set(to.columns))
    if skipped:
        log(f"CẢNH BÁO: {len(skipped)} nhãn chỉ có ở một trong hai file, bỏ qua (ví dụ {skipped[:3]}).")
    rows, be_rows, year_rows = [], [], []
    for label in labels:
        r, b, y = evaluate_label(label, pnl[label], to[label], costs, windows, primary, n_boot)
        rows += r
        be_rows += b
        year_rows += y
    return pd.DataFrame(rows), pd.DataFrame(be_rows), pd.DataFrame(year_rows)


def synthetic_inputs(seed: int = 0, n_days: int = 1500):
    """PnL và turnover giả: alpha A đảo chiều nhanh (turnover cao), alpha B chậm (turnover thấp)."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2012-01-02", periods=n_days)
    to = pd.DataFrame({"A|rank|base": rng.uniform(0.9, 1.1, n_days), "A|rank|ema_a0.3": rng.uniform(0.3, 0.4, n_days),
                       "C01_equal_weight|rank": rng.uniform(0.5, 0.6, n_days)}, index=idx)
    gross = pd.DataFrame({
        "A|rank|base": rng.normal(0.0006, 0.004, n_days), "A|rank|ema_a0.3": rng.normal(0.0005, 0.004, n_days),
        "C01_equal_weight|rank": rng.normal(0.0004, 0.003, n_days)}, index=idx)
    return gross, to


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dirs", nargs="*", default=DEFAULT_DIRS)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--costs", default=",".join(str(int(c)) for c in COSTS_BPS))
    ap.add_argument("--select-cost", type=float, default=5.0)
    ap.add_argument("--n-boot", type=int, default=500)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    pd.set_option("display.width", 220, "display.max_columns", 30)
    costs = tuple(float(c) for c in args.costs.split(","))

    if args.selftest:
        gross, to = synthetic_inputs()
        win = {"all": (str(gross.index[0].date()), str(gross.index[-1].date()))}
        cost_table, be, yr = run(gross, to, costs, win, "all", 100, dev_end="2100-01-01")
        chosen = select_variants(cost_table, 5.0, "all")
        print(cost_table[["label", "cost_bps", "sharpe", "ann_return", "mean_turnover", "breakeven_bps"]].round(3).to_string(index=False))
        print(chosen.round(3).to_string(index=False))
        g, t = common_sample(gross["A|rank|base"], to["A|rank|base"])
        assert abs(net_pnl(g, t, breakeven_bps(g, t)).mean()) < 1e-12, "phí hòa vốn phải cho lợi suất ròng trung bình = 0"
        log(f"Selftest xong ({time.time() - t0:.1f}s).")
        return

    pnl_parts, to_parts, used = [], [], []
    for d in args.dirs:
        d = (PROJECT_ROOT / d) if not Path(d).is_absolute() else Path(d)
        f_pnl, f_to = d / "daily_pnl.parquet", d / "daily_turnover.parquet"
        if not f_pnl.exists():
            log(f"Bỏ qua {d}: không có daily_pnl.parquet.")
            continue
        if not f_to.exists():
            log(f"Bỏ qua {d}: có daily_pnl.parquet nhưng chưa có daily_turnover.parquet (cần chuỗi turnover ngày để tính phí).")
            continue
        pnl_parts.append(pd.read_parquet(f_pnl))
        to_parts.append(pd.read_parquet(f_to))
        used.append(str(d))
    if not pnl_parts:
        raise SystemExit("Không có đầu vào nào dùng được (cần cả daily_pnl.parquet và daily_turnover.parquet).")
    pnl, to = pd.concat(pnl_parts, axis=1), pd.concat(to_parts, axis=1)
    pnl.index, to.index = pd.to_datetime(pnl.index), pd.to_datetime(to.index)

    cost_table, be, yr = run(pnl, to, costs, WINDOWS, PRIMARY_WINDOW, args.n_boot)
    chosen = select_variants(cost_table, args.select_cost)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cost_table.to_csv(out_dir / "cost_sensitivity.csv", index=False)
    be.to_csv(out_dir / "breakeven.csv", index=False)
    yr.to_csv(out_dir / "turnover_by_year.csv", index=False)
    chosen.to_csv(out_dir / "selected_variants.csv", index=False)
    (out_dir / "run_stamp.json").write_text(json.dumps({
        "script": Path(__file__).name, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "inputs": used,
        "costs_bps": list(costs), "select_cost_bps": args.select_cost, "windows": WINDOWS, "n_boot": args.n_boot,
        "cost_model": "net[t+1] = gross[t+1] - c*1e-4*turnover[t], turnover = sum|dw| (hai chiều), chỉ phí giao dịch",
        "labels": int(cost_table["label"].nunique()), "elapsed_sec": round(time.time() - t0, 1)}, indent=2, default=str),
        encoding="utf-8")
    show = cost_table[(cost_table["window"] == PRIMARY_WINDOW) & (cost_table["cost_bps"].isin([0.0, args.select_cost]))]
    print(show[["label", "cost_bps", "sharpe", "sharpe_ci95_lo", "sharpe_ci95_hi", "ann_return", "mean_turnover",
                "breakeven_bps"]].round(3).to_string(index=False))
    print("\nBiến thể chọn theo quy tắc khai báo trước:")
    print(chosen.round(3).to_string(index=False))
    log(f"Đã ghi kết quả vào {out_dir}")


if __name__ == "__main__":
    main()

"""
Script 50: So sánh các cách chuyển score thành position (chỉ Development)
=========================================================================
Các cách thử và quy tắc chọn: docs/reports/v2/position/ke_hoach_position.md (commit trước khi chạy script này).

Đầu vào : ma trận Development và val_predictions_wf_extended_2005_2023.parquet (script 41).
Đầu ra  : docs/reports/v2/position/tables/
              c01.csv       18 biến thể của C01 (9 cách x có/không làm mượt)
              alphas.csv    9 cách trên từng alpha đơn, không làm mượt (chỉ để giải thích)
              by_year.csv   C01 theo năm
              choice.json   kết quả áp quy tắc chọn
          outputs/reports/position_dev/daily.parquet (PnL và turnover ngày của C01)
Không đọc dữ liệu sau 2023-12-29.

Chạy    : python scripts/01_pipeline/50_position_methods_dev.py [--jobs 2]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from src.alpha import turnover
from src.data.matrix_loader import load_matrix
from src.evaluation import block_bootstrap_ci, daily_pnl, summarize_by_year, summarize_pnl
from src.portfolio import METHODS, buffer_weights, ema_weights, position_weights, trailing_vol
from src.utils.config import load_config

TABLES = PROJECT_ROOT / "docs" / "reports" / "v2" / "position" / "tables"
REFERENCE = PROJECT_ROOT / "docs" / "reports" / "v2" / "d4_tables" / "combined_summary.csv"
# Alpha -> mức score trung tính (nhãn của M04 là rank trong [0, 1]).
ALPHAS = {"A01_reversal_5d_teacher": 0.0, "H10_clv_pressure_delta9": 0.0,
          "M04_gbdt7_wf_ext": 0.5, "H04_intraday_range_rev": 0.0}
START, END = "2005-01-01", "2023-12-29"
SUBPERIODS = {"2005_2012": ("2005", "2012"), "2013_2018": ("2013", "2018"), "2019_2023": ("2019", "2023")}
COSTS = (2.0, 5.0, 10.0)
CHOICE_COST = 5.0
EMA_ALPHA, BAND = 0.3, 0.5
BASE = "rank_demean"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _load(name: str):
    path = next((PROJECT_ROOT / "scripts" / "01_pipeline").glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"s{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def combine_weights(weights: list) -> pd.DataFrame:
    """Trung bình đều các sổ rồi chuẩn hóa gross = 1 (cùng công thức script 44)."""
    total = sum(weights[1:], weights[0])
    gross = total.abs().sum(axis=1)
    return total.div(gross.where(gross > 0), axis=0).fillna(0.0)


def sharpe(x: np.ndarray, axis: int = -1) -> np.ndarray:
    return np.sqrt(252) * x.mean(axis=axis) / x.std(axis=axis, ddof=1)


def paired_sharpe_diff_ci(a: pd.Series, b: pd.Series, block: int = 20, n_boot: int = 2000, seed: int = 0):
    """CI 95% của Sharpe(a) - Sharpe(b), bootstrap khối tròn, hai chuỗi dùng cùng các ngày."""
    x = pd.concat([a, b], axis=1).dropna().to_numpy()
    n = len(x)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(n_boot, int(np.ceil(n / block))))
    idx = ((starts[:, :, None] + np.arange(block)) % n).reshape(n_boot, -1)[:, :n]
    diff = sharpe(x[idx, 0]) - sharpe(x[idx, 1])
    return float(np.quantile(diff, 0.025)), float(np.quantile(diff, 0.975))


def evaluate(w: pd.DataFrame, fwd: pd.DataFrame, dev_end: pd.Timestamp):
    """(PnL, turnover, thống kê) trên 2005–2023, chỉ số là ngày thực hiện t+1."""
    p = daily_pnl(w, fwd, dev_end=dev_end).loc[START:END]
    active = w.abs().sum(axis=1) > 0
    to = turnover(w).where(active & active.shift(1, fill_value=False)).reindex(p["signal_date"]).set_axis(p.index)
    pnl = p["pnl"]
    st = summarize_pnl(pnl, turnover=to)
    st["breakeven_cost_bps"] = 1e4 * pnl.mean() / to.mean()
    for c in COSTS:
        st[f"net_sharpe_{c:g}bps"] = float(sharpe((pnl - c * 1e-4 * to.fillna(0.0)).dropna().to_numpy()))
    for k, (a, b) in SUBPERIODS.items():
        st[f"sharpe_{k}"] = float(sharpe(pnl.loc[a:b].dropna().to_numpy()))
    top = w.abs().max(axis=1).reindex(p["signal_date"])
    st.update({"max_name_weight_median": float(top.median()), "max_name_weight_max": float(top.max()),
               "mean_missing_gross": float(p["missing_gross"].mean())})
    return pnl, to, st


def run_method(method: str, scores: dict, eligible: pd.DataFrame, fwd: pd.DataFrame, vol: pd.DataFrame,
               dev_end: pd.Timestamp):
    single, books = [], []
    for name, neutral in ALPHAS.items():
        w = position_weights(scores[name], method, eligible, neutral=neutral, vol=vol)
        single.append({"alpha": name, "method": method, **evaluate(w, fwd, dev_end)[2]})
        books.append(w)
    combined = combine_weights(books)
    smooth = buffer_weights(ema_weights(combined, eligible, alpha=EMA_ALPHA), eligible, band_mult=BAND)
    out = {s: evaluate(w, fwd, dev_end) for s, w in ((False, combined), (True, smooth))}
    return method, single, out


def choose(table: pd.DataFrame, net: dict, gross: dict) -> dict:
    """Áp quy tắc ở mục 4 của kế hoạch."""
    ok = (table[[f"sharpe_{k}" for k in SUBPERIODS]] > 0).all(axis=1)
    result = {}
    for goal, rows, col, base, series in (
        ("performance", ok & ~table["smoothed"], "sharpe", (BASE, False), gross),
        ("low_turnover", ok, f"net_sharpe_{CHOICE_COST:g}bps", (BASE, True), net),
    ):
        best = table[rows].sort_values(col, ascending=False).iloc[0]
        key = (best["method"], bool(best["smoothed"]))
        entry = {"criterion": col, "best": key, "best_value": float(best[col]), "baseline": base,
                 "baseline_value": float(table.set_index(["method", "smoothed"]).loc[base, col])}
        if key == base:
            entry["chosen"] = base
        else:
            lo, hi = paired_sharpe_diff_ci(series[key], series[base])
            entry.update({"diff_ci95": [lo, hi], "chosen": key if lo > 0 else base})
        result[goal] = entry
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=2)
    args = ap.parse_args()
    t0 = time.time()
    s40 = _load("40")
    dev_end = pd.Timestamp(load_config().dev_end_date)

    names = ("adj_close", "target_next_return", "strict_membership_mask", "valid_data_mask")
    adj_close, fwd, strict, valid = (load_matrix(n, dev_only=True, include_warmup=True) for n in names)
    assert max(adj_close.index.max(), fwd.index.max()) <= dev_end
    eligible = strict.fillna(False).astype(bool) & valid.fillna(False).astype(bool)
    bars = s40.CleanBars(adj_close)
    makers = s40.handcrafted_alphas(bars)
    models = s40.load_model_scores(adj_close.index, adj_close.columns, dev_end)
    vol = trailing_vol(bars["adj_close"])

    # Bỏ các mã chưa từng thuộc universe để tính nhanh hơn; không ảnh hưởng kết quả.
    cols = eligible.columns[eligible.any()]
    eligible, fwd, vol = (x.reindex(index=eligible.index, columns=cols) for x in (eligible, fwd, vol))
    scores = {a: (models[a] if a in models else makers[a]()).reindex(index=eligible.index, columns=cols)
              for a in ALPHAS}
    del adj_close, strict, valid, bars, makers, models
    log(f"Đã nạp {len(eligible)} phiên x {len(cols)} mã. Chạy {len(METHODS)} cách với {args.jobs} tiến trình.")

    runs = Parallel(n_jobs=args.jobs)(
        delayed(run_method)(m, scores, eligible, fwd, vol, dev_end) for m in METHODS)

    ref = pd.read_csv(REFERENCE).set_index("transform")["sharpe"]
    got = {m: out[False][2]["sharpe"] for m, _, out in runs}
    for method, tf in (("rank_demean", "rank"), ("raw_demean", "raw")):
        log(f"Đối chiếu C01 {tf}: script 50 = {got[method]:.6f}, script 44 = {ref[tf]:.6f}")
        if abs(got[method] - ref[tf]) > 1e-3:
            raise RuntimeError("Không tái lập được C01 của script 44: dừng, không ghi kết quả.")

    rows, years, daily, gross, net = [], [], {}, {}, {}
    for method, _, out in runs:
        for smoothed, (pnl, to, st) in out.items():
            key = (method, smoothed)
            gross[key], net[key] = pnl, pnl - CHOICE_COST * 1e-4 * to.fillna(0.0)
            lo, hi = block_bootstrap_ci(pnl.to_numpy(), stat="sharpe")
            rows.append({"method": method, "smoothed": smoothed, **st, "sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi})
            years.append(summarize_by_year(pnl).reset_index().assign(method=method, smoothed=smoothed))
            label = f"{method}|{'smoothed' if smoothed else 'base'}"
            daily[f"pnl|{label}"], daily[f"turnover|{label}"] = pnl, to
    table = pd.DataFrame(rows)
    # Chênh lệch Sharpe so với P1 cùng kiểu làm mượt, chỉ để đọc bảng; quy tắc chọn nằm trong choose().
    for i, r in table.iterrows():
        if r["method"] != BASE:
            lo, hi = paired_sharpe_diff_ci(gross[(r["method"], r["smoothed"])], gross[(BASE, r["smoothed"])])
            table.loc[i, ["diff_ci95_lo", "diff_ci95_hi"]] = lo, hi
    choice = choose(table, net, gross)

    TABLES.mkdir(parents=True, exist_ok=True)
    table.to_csv(TABLES / "c01.csv", index=False)
    pd.DataFrame([r for _, single, _ in runs for r in single]).to_csv(TABLES / "alphas.csv", index=False)
    pd.concat(years).to_csv(TABLES / "by_year.csv", index=False)
    stamp = {"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "commit": s40._git_commit(), "window": [START, END],
             "choice": choice}
    (TABLES / "choice.json").write_text(json.dumps(stamp, indent=2, ensure_ascii=False), encoding="utf-8")
    out_dir = PROJECT_ROOT / "outputs" / "reports" / "position_dev"
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(daily).to_parquet(out_dir / "daily.parquet")
    log(f"Xong ({time.time() - t0:.0f}s), kết quả ở {TABLES.relative_to(PROJECT_ROOT)}")
    print(json.dumps(choice, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

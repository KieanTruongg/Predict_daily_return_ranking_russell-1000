"""
Script 52: C01 khi trễ thực thi một phiên và chịu phí (chỉ Development)
=======================================================================
Tạo cột "Ròng 5 bps, trễ 1 phiên" của Bảng 6.1 trong báo cáo cuối. Script 45/48 không có kịch bản trễ.

C01 (A01, H10, M04, H04) rank và raw, có và không làm mượt EMA 0,3 + đệm 0,5, dựng bằng đúng các hàm của
script 50. Trễ một phiên: trọng số từ tín hiệu ngày t áp cho lợi suất t+2 (w[t] · r[t+2]); phí trừ theo
turnover của chính sổ đã trễ: net[t+2] = gross[t+2] − c·1e-4·turnover[t+1].

Đầu vào : ma trận Development và val_predictions_wf_extended_2005_2023.parquet (script 41).
Đầu ra  : docs/reports/v2/d4_tables/c01_lag_cost.csv và c01_lag_cost_run_stamp.json
Không đọc dữ liệu sau 2023-12-29.

Chạy    : python scripts/01_pipeline/52_c01_lag_cost_dev.py
"""

from __future__ import annotations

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

from src.data.matrix_loader import load_matrix
from src.evaluation import block_bootstrap_ci
from src.portfolio import buffer_weights, ema_weights, position_weights
from src.utils.config import load_config

OUT_DIR = PROJECT_ROOT / "docs" / "reports" / "v2" / "d4_tables"
COSTS = (0.0, 2.0, 5.0, 10.0)
CI_COST = 5.0


def _load(name: str):
    path = next((PROJECT_ROOT / "scripts" / "01_pipeline").glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"s{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    t0 = time.time()
    s40, s50 = _load("40"), _load("50")
    dev_end = pd.Timestamp(load_config().dev_end_date)

    names = ("adj_close", "target_next_return", "strict_membership_mask", "valid_data_mask")
    adj_close, fwd, strict, valid = (load_matrix(n, dev_only=True, include_warmup=True) for n in names)
    assert max(adj_close.index.max(), fwd.index.max()) <= dev_end
    eligible = strict.fillna(False).astype(bool) & valid.fillna(False).astype(bool)
    makers = s40.handcrafted_alphas(s40.CleanBars(adj_close))
    models = s40.load_model_scores(adj_close.index, adj_close.columns, dev_end)
    cols = eligible.columns[eligible.any()]
    eligible, fwd = (x.reindex(index=eligible.index, columns=cols) for x in (eligible, fwd))
    scores = {a: (models[a] if a in models else makers[a]()).reindex(index=eligible.index, columns=cols)
              for a in s50.ALPHAS}

    rows = []
    for method, transform in (("rank_demean", "rank"), ("raw_demean", "raw")):
        books = [position_weights(scores[a], method, eligible, neutral=n) for a, n in s50.ALPHAS.items()]
        base = s50.combine_weights(books)
        smooth = buffer_weights(ema_weights(base, eligible, alpha=s50.EMA_ALPHA), eligible, band_mult=s50.BAND)
        for variant, w in (("base", base), ("ema0.3_buf0.5", smooth)):
            for lag in (False, True):
                pnl, to, st = s50.evaluate(w.shift(1) if lag else w, fwd, dev_end)
                row = {"transform": transform, "variant": variant, "lag1": lag, "n_days": int(pnl.notna().sum()),
                       "sharpe_gross": st["sharpe"], "mean_turnover": float(to.mean()),
                       "breakeven_cost_bps": st["breakeven_cost_bps"]}
                for c in COSTS:
                    net = (pnl - c * 1e-4 * to.fillna(0.0)).dropna().to_numpy()
                    row[f"net_sharpe_{c:g}bps"] = float(s50.sharpe(net))
                    if c == CI_COST:
                        row[f"net_sharpe_{c:g}bps_ci95_lo"], row[f"net_sharpe_{c:g}bps_ci95_hi"] = \
                            block_bootstrap_ci(net, stat="sharpe")
                rows.append(row)

    table = pd.DataFrame(rows)
    ref = pd.read_csv(PROJECT_ROOT / "docs" / "reports" / "v2" / "d4_tables" / "combined_summary.csv")
    ref = ref.set_index("transform")["sharpe"]
    for tf in ("rank", "raw"):
        got = table.query("transform == @tf and variant == 'base' and not lag1")["sharpe_gross"].iloc[0]
        if abs(got - ref[tf]) > 1e-3:
            raise RuntimeError(f"Không tái lập được C01 {tf} của script 44 ({got:.6f} so với {ref[tf]:.6f}).")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT_DIR / "c01_lag_cost.csv", index=False)
    stamp = {"script": Path(__file__).name, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "commit": s40._git_commit(), "window": [s50.START, s50.END], "costs_bps": list(COSTS),
             "elapsed_sec": round(time.time() - t0, 1)}
    (OUT_DIR / "c01_lag_cost_run_stamp.json").write_text(json.dumps(stamp, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(table.round(3).to_string(index=False))


if __name__ == "__main__":
    main()

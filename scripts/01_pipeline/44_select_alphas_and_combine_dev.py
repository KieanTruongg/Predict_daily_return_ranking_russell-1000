"""
Script 44: Áp quy tắc chọn alpha + danh mục gộp trung bình đều (chỉ Development) — việc D2/D4
=============================================================================================
Quy tắc (02_huong_dan_va_quy_uoc mục 6, khai báo trong v2_methodology_lock_proposal.md trước khi chạy):
trên walk-forward 2005–2023, một alpha được chọn khi thỏa cả bốn điều kiện
    C1  cận dưới CI 95% của Sharpe > 0
    C2  Sharpe > 0 ở cả ba giai đoạn 2005–2012, 2013–2018, 2019–2023
    C3  t-stat của Rank IC > 3
    C4  không trùng lặp: xét theo Sharpe giảm dần, loại alpha có tương quan PnL ngày > 0,7 với alpha đã chọn
Áp riêng cho từng transform (rank là biến thể đề xuất chính, raw báo cáo kèm). Không sửa ngưỡng sau khi xem.

Danh mục gộp: w_C[i,t] = Σ_k w_k[i,t] / Σ_i |Σ_k w_k[i,t]|, k chạy qua alpha được chọn (cùng transform).
Không ước lượng trọng số. Vẫn cân bằng long–short (Σ w_C = 0) và gross = 1.

Đầu vào: outputs/reports/long_short_dev/{summary.csv, pnl_correlation_2005_2023.csv} của script 40
         (phải là lần chạy đầy đủ, không dùng --only).
Đầu ra: outputs/reports/long_short_dev/combined/
    selection_<transform>.csv    mọi ứng viên, kết quả từng điều kiện, lý do loại
    summary.csv                  chỉ số của danh mục gộp (cùng định dạng script 40)
    by_year.csv, daily_pnl.parquet, turnover_by_year.csv, component_correlation.csv, run_stamp.json

Chạy:  python scripts/01_pipeline/44_select_alphas_and_combine_dev.py
       python scripts/01_pipeline/44_select_alphas_and_combine_dev.py --selftest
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

IN_DIR = PROJECT_ROOT / "outputs" / "reports" / "long_short_dev"
OUT_DIR = IN_DIR / "combined"
WINDOW = "wf_2005_2023"
SUBPERIOD_COLS = ["sharpe_2005_2012", "sharpe_2013_2018", "sharpe_2019_2023"]
IC_T_MIN = 3.0
CORR_MAX = 0.7
TRANSFORMS = ("rank", "raw")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def apply_selection_rule(summary: pd.DataFrame, corr: pd.DataFrame, transform: str) -> pd.DataFrame:
    """Áp C1–C4 cho mọi alpha của `transform` trong cửa sổ WINDOW. Trả về bảng đã sắp theo Sharpe giảm dần."""
    s = summary[(summary["window"] == WINDOW) & (summary["transform"] == transform)].copy()
    s = s.sort_values("sharpe", ascending=False, kind="mergesort").reset_index(drop=True)
    s["label"] = s["alpha"] + "|" + transform
    s["C1_ci_lo_pos"] = s["sharpe_ci95_lo"] > 0
    s["C2_all_subperiods_pos"] = (s[SUBPERIOD_COLS] > 0).all(axis=1)
    s["C3_ic_t_gt_3"] = s["rank_ic_t"] > IC_T_MIN
    selected, reasons, max_corr_with = [], [], []
    for _, row in s.iterrows():
        fails = [c for c in ("C1_ci_lo_pos", "C2_all_subperiods_pos", "C3_ic_t_gt_3") if not row[c]]
        worst = ("", np.nan)
        for lab in selected:
            c = float(corr.loc[row["label"], lab])
            if np.isnan(worst[1]) or c > worst[1]:
                worst = (lab.split("|")[0], c)
        max_corr_with.append(f"{worst[0]} = {worst[1]:.2f}" if worst[0] else "")
        if not fails and not np.isnan(worst[1]) and worst[1] > CORR_MAX:
            fails.append(f"C4_corr>{CORR_MAX} với {worst[0]}")
        if not fails:
            selected.append(row["label"])
        reasons.append("; ".join(fails))
    s["max_corr_with_selected"] = max_corr_with
    s["fail_reasons"] = reasons
    s["selected"] = s["label"].isin(selected)
    keep = ["alpha", "transform", "sharpe", "sharpe_ci95_lo", "sharpe_ci95_hi", *SUBPERIOD_COLS, "rank_ic_t",
            "decile_spread_bps", "mean_turnover", "C1_ci_lo_pos", "C2_all_subperiods_pos", "C3_ic_t_gt_3",
            "max_corr_with_selected", "fail_reasons", "selected"]
    return s[[c for c in keep if c in s.columns]]


def combine_weights(weights: list) -> pd.DataFrame:
    """Trung bình đều rồi chuẩn hóa gross = 1 theo ngày; ngày không có vị thế -> 0."""
    total = weights[0].copy()
    for w in weights[1:]:
        total = total.add(w.reindex_like(total), fill_value=0.0)
    gross = total.abs().sum(axis=1)
    return total.div(gross.where(gross > 0), axis=0).fillna(0.0)


def selftest() -> None:
    summary = pd.DataFrame({
        "alpha": ["A", "B", "C", "D"], "transform": "rank", "window": WINDOW,
        "sharpe": [1.2, 1.0, 0.9, 0.5], "sharpe_ci95_lo": [0.5, 0.4, 0.3, -0.1], "sharpe_ci95_hi": 2.0,
        "sharpe_2005_2012": [1.0, 1.0, 1.0, 1.0], "sharpe_2013_2018": [1.0, 1.0, -0.1, 1.0],
        "sharpe_2019_2023": 0.5, "rank_ic_t": [5.0, 4.0, 6.0, 9.0], "decile_spread_bps": 1.0, "mean_turnover": 0.5,
    })
    labs = [f"{a}|rank" for a in "ABCD"]
    corr = pd.DataFrame(np.eye(4), index=labs, columns=labs)
    corr.loc["A|rank", "B|rank"] = corr.loc["B|rank", "A|rank"] = 0.8
    sel = apply_selection_rule(summary, corr, "rank").set_index("alpha")
    assert sel.loc["A", "selected"]
    assert not sel.loc["B", "selected"] and "C4" in sel.loc["B", "fail_reasons"]
    assert not sel.loc["C", "selected"] and "C2" in sel.loc["C", "fail_reasons"]
    assert not sel.loc["D", "selected"] and "C1" in sel.loc["D", "fail_reasons"]
    idx = pd.bdate_range("2010-01-04", periods=2)
    w1 = pd.DataFrame([[0.5, -0.5, 0.0], [0.0, 0.0, 0.0]], index=idx, columns=list("xyz"))
    w2 = pd.DataFrame([[0.25, 0.25, -0.5], [0.5, -0.5, 0.0]], index=idx, columns=list("xyz"))
    wc = combine_weights([w1, w2])
    np.testing.assert_allclose(wc.iloc[0].to_numpy(), np.array([0.75, -0.25, -0.5]) / 1.5)
    np.testing.assert_allclose(wc.iloc[1].to_numpy(), [0.5, -0.5, 0.0])
    assert abs(wc.sum(axis=1)).max() < 1e-12
    print("Selftest OK: quy tắc C1–C4 và công thức gộp đúng trên ví dụ tính tay.")


def _load_script40():
    path = PROJECT_ROOT / "scripts" / "01_pipeline" / "40_evaluate_long_short_alphas_dev.py"
    spec = importlib.util.spec_from_file_location("script40", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return

    from src.alpha import long_short_weights, turnover
    from src.data.matrix_loader import load_matrix
    from src.evaluation import (block_bootstrap_ci, daily_pnl, daily_rank_ic, decile_spread, summarize_by_year,
                                summarize_pnl)
    from src.utils.config import load_config

    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    s40 = _load_script40()
    summary = pd.read_csv(IN_DIR / "summary.csv")
    corr = pd.read_csv(IN_DIR / "pnl_correlation_2005_2023.csv", index_col=0)
    stamp40 = json.loads((IN_DIR / "run_stamp.json").read_text())
    declared = set(s40.handcrafted_alphas(None)) | {k for k, (f, _) in s40.MODEL_PRED_FILES.items() if f.exists()}
    missing = sorted(declared - set(summary["alpha"]))
    if missing:
        raise RuntimeError(f"summary.csv thiếu alpha {missing} (script 40 chạy với --only?). "
                           "Chạy lại script 40 đầy đủ trước khi áp quy tắc chọn.")

    selections = {}
    for tf in TRANSFORMS:
        sel = apply_selection_rule(summary, corr, tf)
        sel.to_csv(OUT_DIR / f"selection_{tf}.csv", index=False)
        selections[tf] = sel.loc[sel["selected"], "alpha"].tolist()
        log(f"Transform {tf}: chọn {selections[tf]}")
        with pd.option_context("display.width", 250, "display.max_columns", 30):
            print(sel.round(3).to_string(index=False))

    dev_end = pd.Timestamp(load_config().dev_end_date)
    adj_close = load_matrix("adj_close", dev_only=True, include_warmup=True)
    target = load_matrix("target_next_return", dev_only=True, include_warmup=True)
    strict = load_matrix("strict_membership_mask", dev_only=True, include_warmup=True)
    valid_data = load_matrix("valid_data_mask", dev_only=True, include_warmup=True)
    eligible = strict.fillna(False).astype(bool) & valid_data.fillna(False).astype(bool)

    makers = s40.handcrafted_alphas(s40.CleanBars(adj_close))
    for name, panel in s40.load_model_scores(adj_close.index, adj_close.columns, dev_end).items():
        makers[name] = (lambda p=panel: p)

    rows, years, daily, to_years, comp_corr = [], [], {}, [], {}
    for tf, names in selections.items():
        if not names:
            log(f"Transform {tf}: không có alpha nào qua quy tắc, bỏ qua danh mục gộp.")
            continue
        comps, comp_pnl = [], {}
        for name in names:
            score = makers[name]().reindex(index=adj_close.index, columns=adj_close.columns)
            w = long_short_weights(score, eligible=eligible, transform=tf)
            comps.append(w)
            comp_pnl[name] = daily_pnl(w, target, dev_end=dev_end)["pnl"]
        wc = combine_weights(comps)
        label = f"C01_equal_weight|{tf}"
        pnl_df = daily_pnl(wc, target, dev_end=dev_end)
        pnl = pnl_df["pnl"]
        active = wc.abs().sum(axis=1) > 0
        to = turnover(wc).where(active & active.shift(1, fill_value=False))
        score_c = wc.where(wc != 0)
        ic = daily_rank_ic(score_c, target)
        spread = decile_spread(score_c, target, q=0.1)["spread"]
        sel = (pnl.index >= "2005-01-01") & (pnl.index <= dev_end)
        p = pnl[sel]
        sig = pnl_df.loc[sel, "signal_date"]
        row = {"alpha": "C01_equal_weight", "transform": tf, "window": WINDOW, "components": "+".join(names)}
        row.update(summarize_pnl(p, turnover=to.reindex(sig)))
        lo, hi = block_bootstrap_ci(p.to_numpy(), stat="sharpe", n_boot=args.n_boot)
        ic_w, sp_w = ic.reindex(sig), spread.reindex(sig)
        row.update({
            "sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi,
            "mean_rank_ic": float(ic_w.mean()),
            "rank_ic_t": float(ic_w.mean() / (ic_w.std(ddof=1) / np.sqrt(ic_w.notna().sum()))),
            "decile_spread_bps": float(1e4 * sp_w.mean()),
            "breakeven_cost_bps": float(1e4 * p.mean() / to.reindex(sig).mean()),
        })
        row.update({k: s40._sharpe(p.loc[a:b]) for k, (a, b) in s40.SUBPERIODS.items()})
        rows.append(row)
        by = summarize_by_year(pnl.loc["2005-01-01":])
        by.insert(0, "transform", tf)
        years.append(by.reset_index())
        t_year = to.reindex(sig).groupby(sig.dt.year.to_numpy()).mean().rename("mean_turnover")
        to_years.append(t_year.to_frame().assign(transform=tf))
        daily[label] = pnl
        frame = pd.DataFrame(comp_pnl).loc["2005-01-01":dev_end]
        frame["COMBINED"] = p
        comp_corr[tf] = frame.corr()
        log(f"{label}: Sharpe {row['sharpe']:.2f} [{lo:.2f}; {hi:.2f}], lợi suất/năm {row['ann_return']:.1%}, "
            f"turnover {row['mean_turnover']:.2f}, phí hòa vốn {row['breakeven_cost_bps']:.1f} bps")

    out = pd.DataFrame(rows)
    out.to_csv(OUT_DIR / "summary.csv", index=False)
    if years:
        pd.concat(years, ignore_index=True).to_csv(OUT_DIR / "by_year.csv", index=False)
        pd.concat(to_years).rename_axis("year").to_csv(OUT_DIR / "turnover_by_year.csv")
        pd.DataFrame(daily).to_parquet(OUT_DIR / "daily_pnl.parquet")
        pd.concat(comp_corr, names=["transform"]).to_csv(OUT_DIR / "component_correlation.csv")
    (OUT_DIR / "run_stamp.json").write_text(json.dumps({
        "script": Path(__file__).name, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "commit": s40._git_commit(), "data_version": stamp40.get("data_version"),
        "input_run": stamp40.get("run_at"), "rule": {"window": WINDOW, "ic_t_min": IC_T_MIN, "corr_max": CORR_MAX},
        "selected": selections, "elapsed_sec": round(time.time() - t0, 1),
    }, indent=2, default=str), encoding="utf-8")
    if len(out):
        print(out.round(4).to_string(index=False))
    log(f"Đã ghi kết quả vào {OUT_DIR.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

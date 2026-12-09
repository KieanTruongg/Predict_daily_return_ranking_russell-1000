"""
36_open_aligned_walk_forward.py
===============================
Dev-only experiment: retrain the SAME Ridge(alpha=1.0) and GBDT baselines, with the SAME
13 features, SAME walk-forward folds and SAME hyper-parameters as scripts 21/23 (GBDT: 15 leaves; use --leaf-nodes 7 for the frozen OOS model), but on a
target that matches how the strategy actually trades:

    label_h(T) = adjOpen(T+1+h) / adjOpen(T+1) - 1        (enter at Open T+1, hold h days)

The baseline target is Close(T) -> Close(T+1). It contains the overnight gap
Close(T)->Open(T+1), which a strategy entering at Open(T+1) can never earn. Training and
scoring on it may therefore overstate the usable signal. This script tests that.

Part A  (diagnostic, no retraining): IC of the EXISTING baseline scores against
        (i) the close-to-close return they were trained for and (ii) the Open->Open
        1-day return you can actually capture.
Part B  retrain on the Open-aligned rank target for horizon h (1, 5, 10 ...) and report
        IC against the Open->Open 1-day return.
Output  data/processed/val_predictions_wf_open_to_open_h{h}.parquet
        (columns: date, canonical_sid, ridge_score, gbdt_score, target_return=Open->Open 1d)
        -> feed it to script 35 with --preds to run the carry-over backtest.

Purge: a training row is used only if its label's END date is strictly before the
validation start (a row whose horizon reaches into validation is dropped).
No 2024+ data is read.

Run from the repo root:
    python scripts/01_pipeline/36_open_aligned_walk_forward.py --horizon 1
    python scripts/01_pipeline/36_open_aligned_walk_forward.py --horizon 5
    python scripts/01_pipeline/36_open_aligned_walk_forward.py --horizon 10 --leaf-nodes 7   # frozen OOS config
    python scripts/01_pipeline/36_open_aligned_walk_forward.py --selftest
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

DATA_DIR = PROJECT_ROOT / "data" / "processed"
CONFIGS_DIR = PROJECT_ROOT / "configs"
DATASET_FILE = DATA_DIR / "baseline_dataset_v1.parquet"
SCHEDULE_FILE = CONFIGS_DIR / "walk_forward_schedule_v1.yaml"
BASELINE_PREDS = DATA_DIR / "val_predictions_walk_forward_gbdt.parquet"
DEV_END = pd.Timestamp("2023-12-29")

FEATURES = [
    "ret_1d", "ret_5d", "ret_20d", "ret_60d", "mom_12m_skip_1m", "vol_realized_20d",
    "vol_realized_60d", "downside_deviation_20d", "amihud_illiq_20d", "volume_ratio_5_20",
    "log_dollar_volume_20d", "rsi_14d", "bollinger_pct_b_20d",
]
GBDT_PARAMS = dict(loss="squared_error", max_iter=100, learning_rate=0.05, max_leaf_nodes=15,
                   min_samples_leaf=100, early_stopping=False, random_state=42)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ------------------------------------------------------------------------------ labels
def forward_open_return(date_pos, col_pos, open_vals, flag_vals, h):
    """adjOpen(T+1+h)/adjOpen(T+1) - 1 for rows at matrix positions (date_pos, col_pos)."""
    n = open_vals.shape[0]
    e = date_pos + 1
    x = date_pos + 1 + h
    ok = (date_pos >= 0) & (col_pos >= 0) & (x < n)
    out = np.full(len(date_pos), np.nan)
    idx = np.where(ok)[0]
    if len(idx) == 0:
        return out
    o1 = open_vals[e[idx], col_pos[idx]]
    o2 = open_vals[x[idx], col_pos[idx]]
    with np.errstate(divide="ignore", invalid="ignore"):
        r = o2 / o1 - 1.0
    bad = (flag_vals[e[idx], col_pos[idx]] != 0) | (flag_vals[x[idx], col_pos[idx]] != 0)
    r[bad | ~np.isfinite(r)] = np.nan
    out[idx] = r
    return out


def cross_sectional_rank01(df: pd.DataFrame, col: str) -> pd.Series:
    g = df.groupby("date")[col]
    cnt = g.transform("count")
    rk = g.rank(method="average")
    y = (rk - 1.0) / (cnt - 1.0)
    y = y.where(cnt > 1, 0.5)
    return y.where(df[col].notna())


# ---------------------------------------------------------------------------------- IC
def daily_ic(df: pd.DataFrame, score: str, ret: str, min_n: int = 20) -> pd.Series:
    sub = df[["date", score, ret]].dropna()
    out = {}
    for dt, g in sub.groupby("date", sort=True):
        if len(g) < min_n:
            continue
        a = g[score].rank().to_numpy(copy=True)
        b = g[ret].rank().to_numpy(copy=True)
        a = a - a.mean()
        b = b - b.mean()
        den = np.sqrt((a * a).sum() * (b * b).sum())
        if den > 0:
            out[dt] = float((a * b).sum() / den)
    return pd.Series(out, dtype=float)


def ic_line(s: pd.Series) -> str:
    if len(s) < 3:
        return "n/a"
    t = s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    return f"IC={s.mean():+.4f} (t={t:+.2f}, n={len(s)})"


def ic_by_year(series_dict: dict[str, pd.Series]) -> pd.DataFrame:
    rows = {}
    for name, s in series_dict.items():
        rows[name] = s.groupby(s.index.year).mean()
    out = pd.DataFrame(rows).T
    out["ALL"] = [s.mean() for s in series_dict.values()]
    return out


# --------------------------------------------------------------------------------- main
def run(df_all, open_adj, flagged, schedule, horizon, models, out_path, baseline_preds=None, gbdt_leaf=15):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    df_all = df_all.copy()
    df_all["date"] = pd.to_datetime(df_all["date"])
    mdates = open_adj.index
    open_vals = open_adj.to_numpy()
    flag_vals = flagged.reindex(index=mdates, columns=open_adj.columns).to_numpy()
    cols = open_adj.columns

    date_pos = mdates.get_indexer(df_all["date"])
    col_pos = cols.get_indexer(df_all["canonical_sid"])
    df_all["r1_oo"] = forward_open_return(date_pos, col_pos, open_vals, flag_vals, 1)
    df_all["lab_h"] = df_all["r1_oo"] if horizon == 1 else \
        forward_open_return(date_pos, col_pos, open_vals, flag_vals, horizon)
    end_pos = date_pos + 1 + horizon
    valid_end = (date_pos >= 0) & (end_pos < len(mdates))
    label_end = pd.Series(mdates[np.clip(end_pos, 0, len(mdates) - 1)], index=df_all.index)
    df_all["label_end"] = label_end.where(valid_end)
    df_all["y_oo"] = cross_sectional_rank01(df_all, "lab_h")
    log(f"Open-aligned labels (h={horizon}): finite for {df_all['y_oo'].notna().mean():.1%} of {len(df_all):,} rows")

    # ---------------- Part A: do the EXISTING baseline scores carry over to Open->Open? ----------------
    if baseline_preds is not None:
        bp = baseline_preds.copy()
        bp["date"] = pd.to_datetime(bp["date"])
        d_pos = mdates.get_indexer(bp["date"])
        c_pos = cols.get_indexer(bp["canonical_sid"])
        bp["r1_oo"] = forward_open_return(d_pos, c_pos, open_vals, flag_vals, 1)
        print("\n=== PART A: existing baseline scores, evaluated against two different returns ===")
        ics = {}
        for m in ("ridge", "gbdt"):
            col = f"{m}_score"
            if col not in bp.columns:
                continue
            ics[f"{m} vs Close->Close (trained for)"] = daily_ic(bp, col, "target_return")
            ics[f"{m} vs Open->Open 1d (tradable)"] = daily_ic(bp, col, "r1_oo")
        for k, s in ics.items():
            print(f"  {k:<40s} {ic_line(s)}")
        print("\nIC by year:")
        print(ic_by_year(ics).round(4).to_string())

    # ------------------------------------ Part B: retrain on the aligned target ------------------------------------
    print(f"\n=== PART B: retrain on Open->Open rank target, horizon h={horizon} ===")
    out_parts = []
    for fold in schedule["folds"]:
        fid = fold["fold_id"]
        tr, vl = fold["train"], fold["validation"]
        vstart = pd.Timestamp(vl["actual_start"])
        tr_mask = ((df_all["date"] >= pd.Timestamp(tr["actual_start"])) & (df_all["date"] <= pd.Timestamp(tr["actual_end"]))
                   & df_all["y_oo"].notna() & (df_all["label_end"] < vstart))
        vl_mask = (df_all["date"] >= vstart) & (df_all["date"] <= pd.Timestamp(vl["actual_end"]))
        d_tr, d_vl = df_all[tr_mask], df_all[vl_mask]
        log(f"fold {fid}: train {len(d_tr):,} rows ({tr['actual_start']}..{tr['actual_end']}), validate {len(d_vl):,} rows in {vl['period_label']}")
        X_tr = d_tr[FEATURES].to_numpy(dtype=np.float64)
        y_tr = d_tr["y_oo"].to_numpy(dtype=np.float64)
        X_vl = d_vl[FEATURES].to_numpy(dtype=np.float64)
        part = d_vl[["date", "canonical_sid"]].copy()
        part["fold_id"] = fid
        if "ridge" in models:
            pipe = Pipeline([("scaler", StandardScaler()), ("ridge", Ridge(alpha=1.0))]).fit(X_tr, y_tr)
            part["ridge_score"] = pipe.predict(X_vl)
        if "gbdt" in models:
            part["gbdt_score"] = HistGradientBoostingRegressor(**{**GBDT_PARAMS, "max_leaf_nodes": gbdt_leaf}).fit(X_tr, y_tr).predict(X_vl)
        part["target_return"] = d_vl["r1_oo"].to_numpy()
        out_parts.append(part)
    preds = pd.concat(out_parts, ignore_index=True)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        preds.to_parquet(out_path, index=False)
        log(f"Saved {len(preds):,} validation predictions -> {out_path}")

    ics = {}
    for m in ("ridge", "gbdt"):
        col = f"{m}_score"
        if col in preds.columns:
            ics[f"{m} (h={horizon}) vs Open->Open 1d"] = daily_ic(preds, col, "target_return")
    for k, s in ics.items():
        print(f"  {k:<40s} {ic_line(s)}")
    print("\nIC by year:")
    print(ic_by_year(ics).round(4).to_string())
    return preds


def selftest():
    import yaml  # noqa: F401  (only to mirror the real import path)
    rng = np.random.default_rng(3)
    D, S = 420, 100
    dates = pd.bdate_range("2019-01-02", periods=D)
    sids = [f"s{i}" for i in range(S)]
    opn = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.015, size=(D, S)), axis=0), index=dates, columns=sids)
    flagged = pd.DataFrame(0, index=dates, columns=sids)
    rows = []
    for d in dates[:D - 12]:
        f = rng.normal(size=(S, len(FEATURES)))
        rows.append(pd.DataFrame({"date": d, "canonical_sid": sids, **{c: f[:, i] for i, c in enumerate(FEATURES)}}))
    df = pd.concat(rows, ignore_index=True)
    sched = {"folds": [
        {"fold_id": 1, "train": {"actual_start": str(dates[0].date()), "actual_end": str(dates[199].date()), "period_label": "a"},
         "validation": {"actual_start": str(dates[200].date()), "actual_end": str(dates[300].date()), "period_label": "2019"}},
        {"fold_id": 2, "train": {"actual_start": str(dates[0].date()), "actual_end": str(dates[299].date()), "period_label": "b"},
         "validation": {"actual_start": str(dates[300].date()), "actual_end": str(dates[400].date()), "period_label": "2020"}},
    ]}
    base = df[["date", "canonical_sid"]].copy()
    base["ridge_score"] = rng.normal(size=len(base))
    base["gbdt_score"] = rng.normal(size=len(base))
    base["target_return"] = rng.normal(size=len(base)) * 0.01
    run(df, opn, flagged, sched, 5, ["ridge", "gbdt"], None, baseline_preds=base)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=int, default=1)
    ap.add_argument("--models", default="ridge,gbdt")
    ap.add_argument("--leaf-nodes", type=int, default=15,
                    help="GBDT max_leaf_nodes: 15 = script 23 baseline (default), 7 = frozen OOS production model")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return

    import yaml
    from src.data.matrix_loader import load_matrix

    schedule = yaml.safe_load(open(SCHEDULE_FILE, "r", encoding="utf-8"))
    df_all = pd.read_parquet(DATASET_FILE, columns=["date", "canonical_sid"] + FEATURES)
    if pd.to_datetime(df_all["date"]).max() > DEV_END:
        raise RuntimeError("Dataset contains dates after the dev window.")
    opn = load_matrix("open", dev_only=True, include_warmup=True)
    csf = load_matrix("cumulative_split_factor", dev_only=True, include_warmup=True)
    bad = load_matrix("is_bad_data_period", dev_only=True, include_warmup=True)
    spin = load_matrix("is_spinoff_discontinuity", dev_only=True, include_warmup=True)
    open_adj = (opn * csf).astype(float)
    flagged = ((bad.fillna(0) != 0) | (spin.fillna(0) != 0)).astype(int)
    base = None
    if BASELINE_PREDS.exists():
        base = pd.read_parquet(BASELINE_PREDS)
        if "ridge_score" not in base.columns:
            r = pd.read_parquet(DATA_DIR / "val_predictions_walk_forward_ridge_alpha1.0.parquet")
            base = base.merge(r[["date", "canonical_sid", "ridge_score"]], on=["date", "canonical_sid"], how="left")
    suffix = "" if args.leaf_nodes == 15 else f"_leaf{args.leaf_nodes}"
    out = DATA_DIR / f"val_predictions_wf_open_to_open_h{args.horizon}{suffix}.parquet"
    run(df_all, open_adj, flagged, schedule, args.horizon, args.models.split(","), out, baseline_preds=base,
        gbdt_leaf=args.leaf_nodes)
    print(f"\nNext: python scripts/01_pipeline/35_carry_over_backtest_dev.py --preds {out.relative_to(PROJECT_ROOT)} "
          f"--out-dir outputs/reports/carry_open_h{args.horizon}{suffix}")


if __name__ == "__main__":
    main()

"""
37_exposure_check_dev.py
========================
Dev-only diagnostic. The carry-over backtests beat the equal-weight universe, but a
concentrated Top-20 book can win simply by tilting toward volatile / illiquid / small
names that happened to rally (2020 carries most of the result). This script asks:

  (1) TILT      What do the held names look like? Average cross-sectional percentile of
                key features among held names, by year (0.50 = same as the universe).
  (2) MATCHED   How much of the excess return survives once the benchmark is matched on
                volatility? Each held name is compared with the average return of ALL
                scored names in the same vol_realized_60d quintile that day. If the excess
                vs this matched benchmark is ~0, the strategy is mostly a volatility bet.

Uses the same selection / carry-over logic as script 35 (imported from it), the same
Open->Open holding returns, and only dev data (2019-2023).

Run from the repo root (one run per prediction file):
    python scripts/01_pipeline/37_exposure_check_dev.py --preds data\\processed\\val_predictions_wf_open_to_open_h10.parquet
    python scripts/01_pipeline/37_exposure_check_dev.py --selftest
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
DATA_DIR = PROJECT_ROOT / "data" / "processed"
DATASET_FILE = DATA_DIR / "baseline_dataset_v1.parquet"
DEV_END = pd.Timestamp("2023-12-29")

TILT_FEATURES = ["vol_realized_60d", "amihud_illiq_20d", "log_dollar_volume_20d",
                 "ret_5d", "ret_20d", "mom_12m_skip_1m"]
VOL_FEATURE = "vol_realized_60d"
CONFIGS = [("gbdt", 1, 20, 20), ("gbdt", 1, 100, 100)]   # fixed in advance
COST_RT_BPS = 10


def load_m35():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("m35", Path(__file__).with_name("35_carry_over_backtest_dev.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def select_sets(rank: np.ndarray, n: int, buffer: int) -> np.ndarray:
    """Same selection rule as run_carry in script 35, returning the held-name matrix."""
    t_days, n_sid = rank.shape
    held = np.zeros(n_sid, dtype=bool)
    out = np.zeros((t_days, n_sid), dtype=bool)
    for t in range(t_days):
        rk = rank[t]
        finite = np.isfinite(rk)
        if finite.sum() < n:
            continue
        keep = held & finite & (rk <= n + buffer)
        need = n - int(keep.sum())
        new = np.zeros(n_sid, dtype=bool)
        if need > 0:
            cand = np.where(~keep & finite, rk, np.inf)
            new[np.argpartition(cand, need - 1)[:need]] = True
        held = keep | new
        out[t] = held
    return out


def analyze(m35, preds, feats, open_adj, flagged):
    panels, sig_dates = m35.build_panels(preds)
    sids = panels["gbdt"].columns
    sig_ok, r_hold = m35.holding_returns(sig_dates, sids, open_adj, flagged)
    for k in panels:
        panels[k] = panels[k].reindex(index=sig_ok)
    scored = np.isfinite(panels["gbdt"].to_numpy())

    fpct = {}
    for f in TILT_FEATURES:
        p = feats.pivot(index="date", columns="canonical_sid", values=f).reindex(index=sig_ok, columns=sids)
        fpct[f] = p.rank(axis=1, pct=True).to_numpy()
    pv = fpct[VOL_FEATURE]
    q = np.where(np.isfinite(pv), np.minimum(np.floor(pv * 5), 4), -1).astype(int)
    r_clean = np.where(np.isfinite(r_hold), r_hold, np.nan)
    ew = np.nanmean(np.where(scored & np.isfinite(r_hold), r_hold, np.nan), axis=1)

    for model, hl, n, buf in CONFIGS:
        sp = m35.smooth(panels[model], hl)
        rank = sp.rank(axis=1, ascending=False, method="first").to_numpy()
        held = select_sets(rank, n, buf)
        gross, traded = m35.run_carry(rank, r_hold, n, buf)

        matched = np.full(len(sig_ok), np.nan)
        for t in range(len(sig_ok)):
            h = held[t] & (q[t] >= 0)
            if h.sum() == 0:
                continue
            qm = np.full(5, np.nan)
            ok = scored[t] & np.isfinite(r_clean[t]) & (q[t] >= 0)
            for k in range(5):
                sel = ok & (q[t] == k)
                if sel.any():
                    qm[k] = r_clean[t][sel].mean()
            vals = qm[q[t][h]]
            matched[t] = np.nanmean(vals) if np.isfinite(vals).any() else np.nan

        g = pd.Series(gross, index=sig_ok)
        tr = pd.Series(traded, index=sig_ok)
        ok = g.notna() & tr.notna() & np.isfinite(matched)
        g, tr = g[ok], tr[ok]
        ew_s, mt_s = pd.Series(ew, index=sig_ok)[ok], pd.Series(matched, index=sig_ok)[ok]
        cost = (COST_RT_BPS / 2.0) / 1e4 * tr
        ex_ew = g - cost - ew_s
        ex_mt = g - cost - mt_s
        lo, hi = m35.block_bootstrap_ci(ex_mt.to_numpy(), m35.BLOCK_LEN, m35.N_BOOT)

        label = f"{model}|hl{hl}|N{n}|buf{buf}"
        print(f"\n===== {label}  (cost {COST_RT_BPS} bps round-trip, Open->Open, carry-over) =====")
        print(f"Net excess vs equal-weight universe : {ex_ew.mean() * 1e4:+.2f} bps/day")
        print(f"Net excess vs VOL-MATCHED benchmark : {ex_mt.mean() * 1e4:+.2f} bps/day   "
              f"95% CI [{lo * 1e4:+.2f}, {hi * 1e4:+.2f}]")
        by = pd.DataFrame({"vs EW": ex_ew * 1e4, "vs vol-matched": ex_mt * 1e4}).groupby(ex_ew.index.year).mean()
        print("\nNet excess by year (bps/day):")
        print(by.round(2).T.to_string())

        rows = {}
        for f in TILT_FEATURES:
            pct = fpct[f]
            avg = np.where(held.sum(axis=1) > 0, np.nansum(np.where(held, pct, 0.0), axis=1) /
                           np.maximum((held & np.isfinite(pct)).sum(axis=1), 1), np.nan)
            s = pd.Series(avg, index=sig_ok)
            rows[f] = s.groupby(s.index.year).mean()
        tilt = pd.DataFrame(rows).T
        tilt["ALL"] = [pd.Series(np.nanmean(np.where(held, fpct[f], np.nan), axis=1), index=sig_ok).mean()
                       for f in TILT_FEATURES]
        print("\nAverage percentile of HELD names (0.50 = universe average):")
        print(tilt.round(3).to_string())


def selftest():
    rng = np.random.default_rng(5)
    D, S = 320, 260
    dates = pd.bdate_range("2019-01-02", periods=D + 5)
    sids = [f"s{i}" for i in range(S)]
    vol = rng.uniform(0.1, 0.9, size=S)
    rets = rng.normal(0, 1, size=(D + 5, S)) * vol[None, :] * 0.02
    opn = pd.DataFrame(100 * np.cumprod(1 + rets, axis=0), index=dates, columns=sids)
    flagged = pd.DataFrame(0, index=dates, columns=sids)
    # scores deliberately favour high-vol names -> the tilt table should show it
    sc = vol[None, :] + rng.normal(0, 0.3, size=(D, S))
    preds = pd.DataFrame({"date": np.repeat(dates[:D], S), "canonical_sid": np.tile(sids, D),
                          "ridge_score": sc.ravel(), "gbdt_score": sc.ravel()})
    fe = {"date": np.repeat(dates[:D], S), "canonical_sid": np.tile(sids, D)}
    for f in TILT_FEATURES:
        fe[f] = (np.tile(vol, D) if f == VOL_FEATURE else rng.normal(size=D * S))
    analyze(load_m35(), preds, pd.DataFrame(fe), opn, flagged)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preds", default=str(DATA_DIR / "val_predictions_wf_open_to_open_h10.parquet"))
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return

    from src.data.matrix_loader import load_matrix
    m35 = load_m35()
    preds = pd.read_parquet(args.preds)
    preds["date"] = pd.to_datetime(preds["date"])
    if preds["date"].max() > DEV_END:
        raise RuntimeError("Found dates after the dev window: this check is dev-only.")
    feats = pd.read_parquet(DATASET_FILE, columns=["date", "canonical_sid"] + TILT_FEATURES)
    feats["date"] = pd.to_datetime(feats["date"])
    feats = feats[(feats["date"] >= preds["date"].min()) & (feats["date"] <= preds["date"].max())]
    opn = load_matrix("open", dev_only=True, include_warmup=True)
    csf = load_matrix("cumulative_split_factor", dev_only=True, include_warmup=True)
    bad = load_matrix("is_bad_data_period", dev_only=True, include_warmup=True)
    spin = load_matrix("is_spinoff_discontinuity", dev_only=True, include_warmup=True)
    open_adj = (opn * csf).astype(float)
    flagged = ((bad.fillna(0) != 0) | (spin.fillna(0) != 0)).astype(int)
    print(f"Predictions: {args.preds}")
    analyze(m35, preds, feats, open_adj, flagged)


if __name__ == "__main__":
    main()

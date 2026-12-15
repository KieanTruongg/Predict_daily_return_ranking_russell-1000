"""
35_carry_over_backtest_dev.py
=============================
Position-carrying (low-turnover) backtest of a SMALL, PRE-DECLARED set of candidate
configurations from script 34, on the Development walk-forward predictions only
(2019-2023). It never touches 2024+ data.

Execution model (matches the project's timing: signal at Close T, trade at Open T+1):
  * score at Close T  ->  target book decided with a smoothed score and a rank buffer
  * trade at Open(T+1), hold until Open(T+2) (when the next trade happens)
  * holding return = split-adjusted Open(T+2) / Open(T+1) - 1  (overnight gap INCLUDED)
  * equal-weight target 1/N; the book drifts between days and is re-set to 1/N at each
    trade, so drift-rebalancing is also charged.
  * cost = (cost_rt_bps / 2) * sum(|target weight - drifted weight|)   (per side)
  * benchmark = equal-weight of every name that has a score that day (Open->Open, no cost)

Simplifications (research-grade, NOT the audited OOS engine): no halts / liquidity /
volume checks; dividends ignored (split-adjusted price return); a name with a missing or
flagged (bad data / spin-off) price pair earns 0 for that day. Winners must later be
ported into src/backtest/simulator.py before any OOS claim.

Inputs : data/processed/val_predictions_walk_forward_gbdt.parquet  (scripts 21 + 23)
         matrices: open, cumulative_split_factor, is_bad_data_period, is_spinoff_discontinuity
Outputs: outputs/reports/carry_over_dev_summary.csv
         outputs/reports/carry_over_dev_by_year.csv

Run from the repo root:
    python scripts/01_pipeline/35_carry_over_backtest_dev.py
    python scripts/01_pipeline/35_carry_over_backtest_dev.py --selftest   # synthetic data
    python scripts/01_pipeline/35_carry_over_backtest_dev.py --round2 --preds <file> --out-dir <dir>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

DATA_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "outputs" / "reports"
DEV_END = pd.Timestamp("2023-12-29")

COSTS_RT_BPS = [0, 5, 10, 20]
BOOTSTRAP_COST_BPS = 10
BLOCK_LEN = 20
N_BOOT = 2000

# Pre-declared candidates (model, EMA half-life in days, top_n, rank buffer).
# Chosen from script 34's neighbourhood of good settings BEFORE this test, not tuned here.
CANDIDATES = [
    ("gbdt", 0, 20, 0),        # reference: no smoothing / no buffer
    ("ridge", 0, 20, 0),       # reference
    ("gbdt", 1, 20, 20),
    ("gbdt", 2, 20, 20),
    ("gbdt", 1, 50, 40),
    ("avg_rank", 1, 20, 20),
    ("ridge", 5, 20, 10),
    ("ridge", 10, 20, 0),
]

# ROUND 2 (declared AFTER seeing round-1 results; it is the LAST round, whatever it shows).
# Idea: a long-only Top-20 book has very high tracking error, so diversify. GBDT only,
# half-life 1, buffer = N. Run on the h=5 and h=10 predictions with --round2.
ROUND2 = [
    ("gbdt", 1, 20, 20),       # carried over from round 1 for reference
    ("gbdt", 1, 50, 50),
    ("gbdt", 1, 100, 100),
    ("gbdt", 1, 200, 200),
    ("avg_rank", 1, 100, 100),
]


# ----------------------------------------------------------------------------- scores
def build_panels(df: pd.DataFrame):
    ret_idx = df["date"].sort_values().unique()
    panels = {}
    for name, col in [("ridge", "ridge_score"), ("gbdt", "gbdt_score")]:
        p = df.pivot(index="date", columns="canonical_sid", values=col).sort_index()
        panels[name] = p.rank(axis=1, pct=True) - 0.5
    panels["avg_rank"] = (panels["ridge"] + panels["gbdt"]) / 2.0
    return panels, pd.DatetimeIndex(ret_idx)


def smooth(panel: pd.DataFrame, halflife: float) -> pd.DataFrame:
    if halflife <= 0:
        return panel
    valid = panel.notna()
    return panel.ewm(halflife=halflife, adjust=False).mean().where(valid)


# ----------------------------------------------------------------------- holding returns
def holding_returns(signal_dates, sids, open_adj: pd.DataFrame, flagged: pd.DataFrame):
    """r[t, i] = adjOpen(T+2)/adjOpen(T+1) - 1 for each signal date T. Drops dates lacking T+2."""
    mdates = open_adj.index
    pos = mdates.get_indexer(signal_dates)
    keep = (pos >= 0) & (pos + 2 < len(mdates))
    sig_ok = signal_dates[keep]
    p = pos[keep]
    o = open_adj.reindex(columns=sids).to_numpy()
    f = flagged.reindex(columns=sids).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        r = o[p + 2] / o[p + 1] - 1.0
    bad = (f[p + 1] != 0) | (f[p + 2] != 0)
    r = np.where(bad | ~np.isfinite(r), np.nan, r)
    return sig_ok, r


# -------------------------------------------------------------------------- simulation
def run_carry(rank: np.ndarray, r_hold: np.ndarray, n: int, buffer: int):
    """Top-N with rank buffer, positions carried and drifted. Returns gross return and
    traded weight (sum |dw|) per day; first day (initial build) is NaN."""
    t_days, n_sid = rank.shape
    held = np.zeros(n_sid, dtype=bool)
    w = np.zeros(n_sid)
    gross = np.full(t_days, np.nan)
    traded = np.full(t_days, np.nan)
    started = False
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
        cur = keep | new
        w_tgt = cur.astype(float) / n
        r = np.nan_to_num(r_hold[t], nan=0.0)
        if started:
            traded[t] = np.abs(w_tgt - w).sum()
        gross[t] = float((w_tgt * r).sum())
        grown = w_tgt * (1.0 + r)
        w = grown / grown.sum()
        held = cur
        started = True
    return gross, traded


def sharpe(x: pd.Series) -> float:
    x = x.dropna()
    sd = x.std(ddof=1)
    return float(x.mean() / sd * np.sqrt(252)) if len(x) > 2 and sd > 0 else np.nan


def block_bootstrap_ci(x: np.ndarray, block: int, n_boot: int, seed: int = 0):
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 2 * block:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    means = x[idx.reshape(n_boot, -1)[:, :n]].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


# ------------------------------------------------------------------------------ driver
def run_study(preds: pd.DataFrame, open_adj: pd.DataFrame, flagged: pd.DataFrame, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    panels, sig_dates = build_panels(preds)
    sids = panels["gbdt"].columns
    sig_ok, r_hold = holding_returns(sig_dates, sids, open_adj, flagged)
    for k in panels:
        panels[k] = panels[k].reindex(index=sig_ok)
    print(f"Dev signals used: {len(sig_ok)} sessions, {sig_ok.min().date()} -> {sig_ok.max().date()} "
          f"(last dates dropped when Open(T+2) is outside the dev window)")

    scored = np.isfinite(panels["gbdt"].to_numpy()) & np.isfinite(r_hold)
    bench = pd.Series(np.nanmean(np.where(scored, r_hold, np.nan), axis=1), index=sig_ok)
    nan_share = float(np.mean(~np.isfinite(r_hold[np.isfinite(panels["gbdt"].to_numpy())])))
    print(f"Held-name returns missing/flagged (treated as 0): {nan_share:.3%} of scored name-days")

    rows, year_rows = [], []
    series_cache = {}
    for model, hl, n, buf in CANDIDATES:
        sp = smooth(panels[model], hl)
        rank = sp.rank(axis=1, ascending=False, method="first").to_numpy()
        gross, traded = run_carry(rank, r_hold, n, buf)
        g = pd.Series(gross, index=sig_ok)
        tr = pd.Series(traded, index=sig_ok)
        ok = g.notna() & tr.notna()
        g, tr, b = g[ok], tr[ok], bench[ok]
        label = f"{model}|hl{hl}|N{n}|buf{buf}"
        row = dict(config=label, days=len(g), turnover_oneway=tr.mean() / 2.0,
                   gross_bps=g.mean() * 1e4, bench_bps=b.mean() * 1e4,
                   gross_excess_bps=(g - b).mean() * 1e4)
        for c in COSTS_RT_BPS:
            net = g - (c / 2.0) / 1e4 * tr
            ex = net - b
            row[f"net_excess{c}_bps"] = ex.mean() * 1e4
            row[f"IR{c}"] = sharpe(ex)
            if c == BOOTSTRAP_COST_BPS:
                lo, hi = block_bootstrap_ci(ex.to_numpy(), BLOCK_LEN, N_BOOT)
                row[f"net_excess{c}_ci_lo"], row[f"net_excess{c}_ci_hi"] = lo * 1e4, hi * 1e4
                series_cache[label] = ex
        rows.append(row)
        for c in (BOOTSTRAP_COST_BPS, 20):
            ex = g - (c / 2.0) / 1e4 * tr - b
            for yr, grp in ex.groupby(ex.index.year):
                year_rows.append(dict(config=label, cost_rt_bps=c, year=yr, net_excess_bps=grp.mean() * 1e4))

    summary = pd.DataFrame(rows)
    by_year = pd.DataFrame(year_rows)
    summary.to_csv(out_dir / "carry_over_dev_summary.csv", index=False)
    by_year.to_csv(out_dir / "carry_over_dev_by_year.csv", index=False)

    pd.set_option("display.width", 220, "display.max_columns", 40)
    show = ["config", "turnover_oneway", "gross_bps", "bench_bps", "net_excess0_bps", "net_excess5_bps",
            "net_excess10_bps", "net_excess10_ci_lo", "net_excess10_ci_hi", "net_excess20_bps", "IR10", "IR20"]
    print("\nCANDIDATES (net excess = strategy - equal-weight universe, bps/day, Open->Open, carry-over):")
    print(summary[show].round(3).to_string(index=False))
    for c in (BOOTSTRAP_COST_BPS, 20):
        pv = by_year[by_year.cost_rt_bps == c].pivot(index="config", columns="year", values="net_excess_bps")
        print(f"\nNET EXCESS BY YEAR @ {c} bps round-trip (bps/day):")
        print(pv.round(2).to_string())
    print(f"\n95% block-bootstrap CI (block={BLOCK_LEN}d, {N_BOOT} resamples) is for net excess @ "
          f"{BOOTSTRAP_COST_BPS} bps. A CI that includes 0 means the edge is not distinguishable "
          f"from noise on this sample.")
    return summary, by_year


def selftest():
    rng = np.random.default_rng(1)
    D, S = 320, 260
    dates = pd.bdate_range("2019-01-02", periods=D + 5)
    sids = [f"s{i}" for i in range(S)]
    base = rng.normal(size=(D, S)).cumsum(0) * 0.05
    alpha = rng.normal(size=(D, S)) * 0.5 + base * 0.2
    sig_dates = dates[:D]
    df = pd.DataFrame({
        "date": np.repeat(sig_dates, S), "canonical_sid": np.tile(sids, D),
        "ridge_score": (alpha + rng.normal(size=(D, S)) * 0.3).ravel(),
        "gbdt_score": (alpha + rng.normal(size=(D, S)) * 0.5).ravel(),
    })
    opn = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.015, size=(D + 5, S)), axis=0), index=dates, columns=sids)
    flagged = pd.DataFrame(0, index=dates, columns=sids)
    run_study(df, opn, flagged, Path("selftest_out"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preds", default=str(DATA_DIR / "val_predictions_walk_forward_gbdt.parquet"))
    ap.add_argument("--out-dir", default=str(REPORTS_DIR))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--round2", action="store_true", help="use the declared round-2 candidate list")
    args = ap.parse_args()
    if args.round2:
        CANDIDATES[:] = ROUND2
    if args.selftest:
        selftest()
        return

    from src.data.matrix_loader import load_matrix

    preds = pd.read_parquet(args.preds)
    preds["date"] = pd.to_datetime(preds["date"])
    if "ridge_score" not in preds.columns:
        r = pd.read_parquet(DATA_DIR / "val_predictions_walk_forward_ridge_alpha1.0.parquet")
        r["date"] = pd.to_datetime(r["date"])
        preds = preds.merge(r[["date", "canonical_sid", "ridge_score"]], on=["date", "canonical_sid"], how="left")
    if preds["date"].max() > DEV_END:
        raise RuntimeError("Found dates after the dev window: this study is dev-only.")

    opn = load_matrix("open", dev_only=True, include_warmup=True)
    csf = load_matrix("cumulative_split_factor", dev_only=True, include_warmup=True)
    bad = load_matrix("is_bad_data_period", dev_only=True, include_warmup=True)
    spin = load_matrix("is_spinoff_discontinuity", dev_only=True, include_warmup=True)
    open_adj = (opn * csf).astype(float)  # split-adjusted Open
    flagged = ((bad.fillna(0) != 0) | (spin.fillna(0) != 0)).astype(int)
    run_study(preds, open_adj, flagged, Path(args.out_dir))


if __name__ == "__main__":
    main()

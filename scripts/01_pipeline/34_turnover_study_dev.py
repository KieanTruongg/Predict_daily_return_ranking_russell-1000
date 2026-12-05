"""
34_turnover_study_dev.py
========================
Turnover / transaction-cost study for the Top-N long-only rule, run ONLY on the
Development walk-forward validation predictions (2019-2023). It never touches
2024+ data, so the OOS freeze stays intact.

Question answered: can smoothing the score over time and/or adding a no-trade
buffer cut turnover enough that the signal survives realistic costs?

Inputs  (already produced by scripts 21 and 23):
  data/processed/val_predictions_walk_forward_gbdt.parquet
  data/processed/val_predictions_walk_forward_ridge_alpha1.0.parquet  (only if the
      GBDT file has no ridge_score column)
  Expected columns: date, canonical_sid, ridge_score, gbdt_score, target_return

Outputs:
  outputs/reports/turnover_study_dev_summary.csv   one row per config
  outputs/reports/turnover_study_dev_by_year.csv   net return / Sharpe per year

Run from the repo root:
  python scripts/01_pipeline/34_turnover_study_dev.py

Conventions
-----------
* Position decided at T from the score at T earns target_return at T
  (the same close-to-close label the models are trained on).
* Equal weight 1/N over the N held names. "turnover" = fraction of the book that
  is replaced per day (new buys / N).
* cost_rt_bps is a ROUND-TRIP cost (buy + sell of one name). Daily cost =
  cost_rt_bps * turnover, so break-even round-trip cost = gross bps / turnover.
* Benchmark = equal-weight mean of target_return over all names scored that day.
"""
from __future__ import annotations

import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "outputs" / "reports"
DEV_END = pd.Timestamp("2023-12-29")

COSTS_RT_BPS = [0, 2, 5, 10, 20]
HALFLIVES = [0, 1, 2, 3, 5, 10]      # 0 = no smoothing (EMA half-life in trading days)
BUFFERS = [0, 10, 20, 40]            # keep a holding until its rank > N + buffer
TOP_NS = [20, 50]
MODELS = ["ridge", "gbdt", "avg_rank"]


def load_predictions(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    if "ridge_score" not in df.columns:
        ridge_path = DATA_DIR / "val_predictions_walk_forward_ridge_alpha1.0.parquet"
        r = pd.read_parquet(ridge_path)[["date", "canonical_sid", "ridge_score"]]
        r["date"] = pd.to_datetime(r["date"])
        df = df.merge(r, on=["date", "canonical_sid"], how="left")
    need = {"date", "canonical_sid", "ridge_score", "gbdt_score", "target_return"}
    missing = need - set(df.columns)
    if missing:
        raise KeyError(f"Missing columns {sorted(missing)}; found {list(df.columns)}")
    if df["date"].max() > DEV_END:
        raise RuntimeError("Found dates after 2023-12-29: this study is dev-only.")
    return df


def build_score_panels(df: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Per-day percentile-rank scores (date x sid) and the realised-return panel."""
    ret = df.pivot(index="date", columns="canonical_sid", values="target_return").sort_index()
    panels = {}
    for name, col in [("ridge", "ridge_score"), ("gbdt", "gbdt_score")]:
        s = df.pivot(index="date", columns="canonical_sid", values=col).reindex_like(ret)
        panels[name] = s.rank(axis=1, pct=True) - 0.5
    panels["avg_rank"] = (panels["ridge"] + panels["gbdt"]) / 2.0
    return panels, ret


def smooth(panel: pd.DataFrame, halflife: float) -> pd.DataFrame:
    if halflife <= 0:
        return panel
    valid = panel.notna()
    return panel.ewm(halflife=halflife, adjust=False).mean().where(valid)


def mean_rank_ic(score: pd.DataFrame, ret: pd.DataFrame) -> float:
    mask = score.notna() & ret.notna()
    rs = score.where(mask).rank(axis=1)
    rr = ret.where(mask).rank(axis=1)
    rs = rs.sub(rs.mean(axis=1), axis=0)
    rr = rr.sub(rr.mean(axis=1), axis=0)
    num = (rs * rr).sum(axis=1)
    den = np.sqrt((rs ** 2).sum(axis=1) * (rr ** 2).sum(axis=1))
    ic = (num / den.replace(0, np.nan)).dropna()
    return float(ic.mean())


def run_topn(rank: np.ndarray, ret: np.ndarray, n: int, buffer: int):
    """Return (gross daily returns, daily turnover) for a Top-N rule with a rank buffer."""
    t_days, _ = rank.shape
    held = np.zeros(rank.shape[1], dtype=bool)
    gross = np.full(t_days, np.nan)
    turn = np.full(t_days, np.nan)
    for t in range(t_days):
        rk = rank[t]
        finite = np.isfinite(rk)
        if finite.sum() < n:
            continue
        keep = held & finite & (rk <= n + buffer)
        need = n - int(keep.sum())
        new = np.zeros_like(held)
        if need > 0:
            cand = np.where(~keep & finite, rk, np.inf)
            idx = np.argpartition(cand, need - 1)[:need]
            new[idx] = True
        cur = keep | new
        r = ret[t][cur]
        r = r[np.isfinite(r)]
        if r.size == 0:
            held = cur
            continue
        gross[t] = r.mean()
        turn[t] = new.sum() / n if held.any() else np.nan  # skip initial build
        held = cur
    return gross, turn


def sharpe(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(252)) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preds", default=str(DATA_DIR / "val_predictions_walk_forward_gbdt.parquet"))
    ap.add_argument("--out-dir", default=str(REPORTS_DIR))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = load_predictions(Path(args.preds))
    panels, ret_df = build_score_panels(df)
    dates = ret_df.index
    ret = ret_df.to_numpy()
    bench = ret_df.mean(axis=1)
    print(f"Dev walk-forward: {len(dates)} sessions, {dates.min().date()} -> {dates.max().date()}")

    rows, year_rows = [], []
    for model, hl in itertools.product(MODELS, HALFLIVES):
        sp = smooth(panels[model], hl)
        ic = mean_rank_ic(sp, ret_df)
        rank = sp.rank(axis=1, ascending=False, method="first").to_numpy()
        for n, buf in itertools.product(TOP_NS, BUFFERS):
            gross, turn = run_topn(rank, ret, n, buf)
            g = pd.Series(gross, index=dates)
            tu = pd.Series(turn, index=dates)
            ok = g.notna() & tu.notna()
            g, tu, b = g[ok], tu[ok], bench[ok]
            row = dict(model=model, halflife=hl, top_n=n, buffer=buf, ic_smoothed=ic,
                       days=len(g), turnover=tu.mean(), gross_bps=g.mean() * 1e4,
                       excess_vs_ew_bps=(g - b).mean() * 1e4,
                       breakeven_rt_bps=(g.mean() * 1e4) / tu.mean() if tu.mean() > 0 else np.nan)
            for c in COSTS_RT_BPS:
                net = g - c / 1e4 * tu
                row[f"net{c}_bps"] = net.mean() * 1e4
                row[f"sharpe{c}"] = sharpe(net)
            rows.append(row)
            for c in (5, 10):
                net = g - c / 1e4 * tu
                for yr, grp in net.groupby(net.index.year):
                    year_rows.append(dict(model=model, halflife=hl, top_n=n, buffer=buf, cost_rt_bps=c,
                                          year=yr, net_bps_per_day=grp.mean() * 1e4, sharpe=sharpe(grp)))

    summary = pd.DataFrame(rows)
    summary.to_csv(out_dir / "turnover_study_dev_summary.csv", index=False)
    pd.DataFrame(year_rows).to_csv(out_dir / "turnover_study_dev_by_year.csv", index=False)

    pd.set_option("display.width", 200, "display.max_columns", 30)
    show = ["model", "halflife", "top_n", "buffer", "ic_smoothed", "turnover", "gross_bps",
            "excess_vs_ew_bps", "breakeven_rt_bps", "net5_bps", "net10_bps", "sharpe5", "sharpe10"]
    base = summary[(summary.halflife == 0) & (summary.buffer == 0)]
    print("\nBASELINE (no smoothing, no buffer):")
    print(base[show].round(4).to_string(index=False))
    print("\nTOP 15 BY NET SHARPE @ 5 bps round-trip:")
    print(summary.sort_values("sharpe5", ascending=False).head(15)[show].round(4).to_string(index=False))
    print("\nNote: ~%d configs tried. Prefer settings that win in most years "
          "(see by_year.csv) over the single best cell." % len(summary))


if __name__ == "__main__":
    main()

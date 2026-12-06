from __future__ import annotations

import numpy as np
import pandas as pd

from dath.config import TRADING_DAYS_PER_YEAR


def portfolio_returns(weights: pd.DataFrame, forward_ret: pd.DataFrame) -> pd.Series:
    """Daily PnL: sum_i w_{i,t} * r_{i,t+1} (forward_ret indexed at t)."""
    aligned_w, aligned_r = weights.align(forward_ret, join="inner")
    pnl = (aligned_w.fillna(0.0) * aligned_r.fillna(0.0)).sum(axis=1)
    # Drop days with no positions / all-nan forwards.
    valid = aligned_w.abs().sum(axis=1) > 0
    return pnl.where(valid)


def max_drawdown(equity: pd.Series) -> float:
    peak = equity.cummax()
    dd = equity / peak - 1.0
    return float(dd.min()) if len(dd) else float("nan")


def summarize_pnl(pnl: pd.Series) -> dict[str, float]:
    pnl = pnl.dropna()
    if pnl.empty:
        return {
            "n_days": 0,
            "ann_return": float("nan"),
            "ann_vol": float("nan"),
            "sharpe": float("nan"),
            "max_drawdown": float("nan"),
            "avg_daily_return": float("nan"),
        }
    mean = float(pnl.mean())
    std = float(pnl.std(ddof=0))
    ann_return = mean * TRADING_DAYS_PER_YEAR
    ann_vol = std * np.sqrt(TRADING_DAYS_PER_YEAR)
    sharpe = ann_return / ann_vol if ann_vol > 0 else float("nan")
    equity = (1.0 + pnl).cumprod()
    return {
        "n_days": int(len(pnl)),
        "ann_return": float(ann_return),
        "ann_vol": float(ann_vol),
        "sharpe": float(sharpe),
        "max_drawdown": max_drawdown(equity),
        "avg_daily_return": mean,
    }


def average_turnover(weights: pd.DataFrame) -> float:
    """Mean one-way turnover ≈ 0.5 * mean_t sum_i |w_t - w_{t-1}|."""
    dw = weights.diff().abs().sum(axis=1)
    return float(0.5 * dw.mean())


def daily_ic(scores: pd.DataFrame, forward_ret: pd.DataFrame, method: str = "spearman") -> pd.Series:
    """Cross-sectional IC each day between scores and forward returns."""
    s, r = scores.align(forward_ret, join="inner")

    def _one_day(row_s: pd.Series, row_r: pd.Series) -> float:
        df = pd.concat([row_s, row_r], axis=1).dropna()
        if len(df) < 30:
            return np.nan
        return float(df.iloc[:, 0].corr(df.iloc[:, 1], method=method))

    ics = []
    for dt in s.index:
        ics.append(_one_day(s.loc[dt], r.loc[dt]))
    return pd.Series(ics, index=s.index, name=f"ic_{method}")


def summarize_ic(ic: pd.Series) -> dict[str, float]:
    x = ic.dropna()
    if x.empty:
        return {"ic_mean": float("nan"), "ic_std": float("nan"), "ic_ir": float("nan")}
    mu, sd = float(x.mean()), float(x.std(ddof=0))
    return {
        "ic_mean": mu,
        "ic_std": sd,
        "ic_ir": mu / sd if sd > 0 else float("nan"),
    }

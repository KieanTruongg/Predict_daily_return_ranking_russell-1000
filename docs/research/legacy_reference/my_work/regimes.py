"""Causal market regime features M1–M4 (Response_2 Section C)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from dath.alphas import alpha_amihud_21d, yang_zhang_var
from dath.pit_mask import apply_pit_mask


def _causal_zscore(series: pd.Series, window: int = 252, clip: float = 3.0) -> pd.Series:
    mu = series.rolling(window, min_periods=max(window // 4, 21)).mean()
    sd = series.rolling(window, min_periods=max(window // 4, 21)).std()
    z = (series - mu) / sd.replace(0.0, np.nan)
    return z.clip(-clip, clip)


def build_regime_features(
    ohlcv: dict[str, pd.DataFrame],
    mask: pd.DataFrame,
    *,
    z_window: int = 252,
) -> pd.DataFrame:
    """Date-indexed regime states shared across stocks on each day.

    M1_mkt_vol_yz: CS median 21d Yang–Zhang vol, causal z-score
    M2_mkt_disp: CS std of 1d returns, 5d smooth, causal z-score
    M3_mkt_illiq: CS median 21d Amihud, causal z-score
    M4_mkt_trend: EW market 21d return / 21d market vol, causal z-score
    """
    open_ = ohlcv["open"]
    high = ohlcv["high"]
    low = ohlcv["low"]
    close = ohlcv["adj_close"]
    volume = ohlcv["volume"]
    m = mask.astype(bool)

    yz = np.sqrt(yang_zhang_var(open_, high, low, close, window=21).clip(lower=0))
    yz = apply_pit_mask(yz, m)
    m1_raw = yz.median(axis=1)

    ret = close / close.shift(1) - 1.0
    ret = apply_pit_mask(ret, m)
    m2_raw = ret.std(axis=1).rolling(5, min_periods=1).mean()

    illiq = apply_pit_mask(alpha_amihud_21d(close, volume), m)
    m3_raw = illiq.median(axis=1)

    mkt_ret = ret.mean(axis=1)
    mkt_cum_21 = mkt_ret.rolling(21, min_periods=10).sum()
    mkt_vol_21 = mkt_ret.rolling(21, min_periods=10).std()
    m4_raw = mkt_cum_21 / mkt_vol_21.replace(0.0, np.nan)

    regimes = pd.DataFrame(
        {
            "M1_mkt_vol_yz": _causal_zscore(m1_raw, z_window),
            "M2_mkt_disp": _causal_zscore(m2_raw, z_window),
            "M3_mkt_illiq": _causal_zscore(m3_raw, z_window),
            "M4_mkt_trend": _causal_zscore(m4_raw, z_window),
        },
        index=close.index,
    )
    return regimes.fillna(0.0)

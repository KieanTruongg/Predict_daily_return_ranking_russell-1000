from __future__ import annotations

import numpy as np
import pandas as pd

from dath.pit_mask import apply_pit_mask


def cross_sectional_demean(alpha: pd.DataFrame, mask: pd.DataFrame | None = None) -> pd.DataFrame:
    """Demean each day across PIT members so sum of finite weights ≈ 0 before scaling."""
    x = apply_pit_mask(alpha, mask) if mask is not None else alpha
    mean = x.mean(axis=1)
    return x.sub(mean, axis=0)


def cross_sectional_rank(alpha: pd.DataFrame, mask: pd.DataFrame | None = None) -> pd.DataFrame:
    x = apply_pit_mask(alpha, mask) if mask is not None else alpha
    return x.rank(axis=1, pct=True)


def decay_linear(panel: pd.DataFrame, window: int) -> pd.DataFrame:
    """WorldQuant-style linear decay: weights window..(1) on lags 0..(window-1)."""
    w = np.arange(window, 0, -1, dtype=float)
    w = w / w.sum()
    out = panel * 0.0
    for lag, weight in enumerate(w):
        out = out.add(panel.shift(lag) * weight, fill_value=0.0)
    # Restore NaNs where the newest observation is missing
    out = out.where(panel.notna())
    return out


def _safe_div(num: pd.DataFrame, den: pd.DataFrame) -> pd.DataFrame:
    den = den.replace(0, np.nan)
    return num / den


def yang_zhang_var(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    window: int,
) -> pd.DataFrame:
    """Simplified Yang–Zhang variance (daily bars), rolling mean components."""
    log_ho = np.log(_safe_div(high, open_))
    log_lo = np.log(_safe_div(low, open_))
    log_co = np.log(_safe_div(close, open_))
    log_oc = np.log(_safe_div(open_, close.shift(1)))
    log_cc = np.log(_safe_div(close, close.shift(1)))
    rs = log_ho * (log_ho - log_co) + log_lo * (log_lo - log_co)
    overnight = log_oc**2
    close_var = log_cc**2
    k = 0.34 / (1.34 + (window + 1) / max(window - 1, 1))
    minp = max(window // 2, 5)
    return (
        overnight.rolling(window, min_periods=minp).mean()
        + k * close_var.rolling(window, min_periods=minp).mean()
        + (1.0 - k) * rs.rolling(window, min_periods=minp).mean()
    )


# --- H01–H10 (Response_2 Section B) ---


def alpha_amihud_21d(close: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """H01: 21d mean |r| / dollar_volume (illiquidity premium)."""
    ret = (close / close.shift(1) - 1.0).abs()
    dollar_vol = (close * volume).replace(0, np.nan)
    return (ret / dollar_vol).rolling(21, min_periods=10).mean()


def alpha_5_day_reversal(close: pd.DataFrame) -> pd.DataFrame:
    """H02 instructor baseline: (price[t-5] - price[t-1]) / 5."""
    return (close.shift(5) - close.shift(1)) / 5.0


def alpha_rev_1d_decay3(close: pd.DataFrame) -> pd.DataFrame:
    """H03: vol-adjusted 1d reversal with 3-day linear decay."""
    ret = close / close.shift(1) - 1.0
    vol = ret.rolling(21, min_periods=10).std()
    raw = _safe_div(-ret, vol)
    return decay_linear(raw, 3)


def alpha_intraday_range_rev(
    open_: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame
) -> pd.DataFrame:
    """H04: flipped Kakushadze Alpha#101 — intraday range exhaustion / mean reversion."""
    # Alpha#101 ≈ (close-open)/(high-low); flip for R1000 next-day reversion.
    rng = (high - low).replace(0, np.nan)
    return -((close - open_) / rng)


def alpha_vol_confirmed_rev(close: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """H05: Kakushadze Alpha#12 style — sign(Δvolume) * (-Δclose)."""
    d_vol = volume.diff(1)
    d_close = close.diff(1)
    return np.sign(d_vol) * (-d_close)


def alpha_vol_compression_yz(
    open_: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame
) -> pd.DataFrame:
    """H06: short/long Yang–Zhang vol compression (high = compression / calm-down)."""
    var_s = yang_zhang_var(open_, high, low, close, window=5)
    var_l = yang_zhang_var(open_, high, low, close, window=21)
    # Compression when short vol << long vol → prefer low short/long ratio → negate for long calm
    ratio = _safe_div(np.sqrt(var_s.clip(lower=0)), np.sqrt(var_l.clip(lower=0)))
    return -ratio


def alpha_rev_21d_volnorm(close: pd.DataFrame) -> pd.DataFrame:
    """H07: flipped 21d momentum / 21d vol (1-month risk-adjusted reversal)."""
    mom = close / close.shift(21) - 1.0
    vol = (close / close.shift(1) - 1.0).rolling(21, min_periods=10).std()
    return _safe_div(-mom, vol)


def alpha_mom_252_skip21_volnorm(close: pd.DataFrame) -> pd.DataFrame:
    """H08: 12M–1M momentum scaled by 63d vol (Barroso & Santa-Clara style)."""
    # Return from t-252 to t-21 (skip most recent month)
    mom = close.shift(21) / close.shift(252) - 1.0
    vol = (close / close.shift(1) - 1.0).rolling(63, min_periods=30).std()
    return _safe_div(mom, vol)


def alpha_open_vol_corr10(open_: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """H09: Kakushadze Alpha#6 — -corr(open, volume, 10)."""
    return -open_.rolling(10, min_periods=5).corr(volume)


def alpha_clv_pressure_delta9(
    high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame, volume: pd.DataFrame
) -> pd.DataFrame:
    """H10: Kakushadze Alpha#53 — -Δ9 of CLV*volume pressure."""
    rng = (high - low).replace(0, np.nan)
    clv = ((close - low) - (high - close)) / rng
    pressure = clv * volume
    return -pressure.diff(9)


def build_alpha_library(ohlcv: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Response_2 hand-crafted library H01–H10."""
    close = ohlcv["adj_close"]
    open_ = ohlcv["open"]
    high = ohlcv["high"]
    low = ohlcv["low"]
    volume = ohlcv["volume"]
    return {
        "H01_amihud_21d": alpha_amihud_21d(close, volume),
        "H02_5_day_reversal": alpha_5_day_reversal(close),
        "H03_rev_1d_decay3": alpha_rev_1d_decay3(close),
        "H04_intraday_range_rev": alpha_intraday_range_rev(open_, high, low, close),
        "H05_vol_confirmed_rev": alpha_vol_confirmed_rev(close, volume),
        "H06_vol_compression_yz": alpha_vol_compression_yz(open_, high, low, close),
        "H07_rev_21d_volnorm": alpha_rev_21d_volnorm(close),
        "H08_mom_252_skip21": alpha_mom_252_skip21_volnorm(close),
        "H09_open_vol_corr10": alpha_open_vol_corr10(open_, volume),
        "H10_clv_pressure_delta9": alpha_clv_pressure_delta9(high, low, close, volume),
    }

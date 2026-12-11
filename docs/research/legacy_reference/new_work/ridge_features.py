"""Ridge-local leak-free feature matrix (cross-name graph + internal market).

No external sector map and no FM01 (Kronos honesty cutoff is after train end).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

from src.data.features import features_to_frame, subsample_train
from src.data.loader import CACHE_DIR
from src.data.returns import daily_returns
from src.methods.hand_alphas import _safe_div, build_hand_library

__all__ = [
    "RIDGE_FEATURE_NAMES",
    "RIDGE_CACHE_KEY",
    "build_ridge_feature_frame",
    "build_ridge_feature_panels",
    "cs_zscore_long",
    "load_ridge_feature_frame",
    "subsample_train",
]

RIDGE_CACHE_KEY = "graph_v2"

RIDGE_FEATURE_NAMES = [
    "ret_1d",
    "H03",
    "H04",
    "close_to_vwap_5d",
    "ret_60d",
    "H07",
    "H08",
    "resid_mom_12m",
    "garman_klass_vol_20d",
    "downside_deviation_20d",
    "H06",
    "realized_skew_20d",
    "amihud_illiq_20d",
    "log_dollar_volume_20d",
    "volume_ratio_5_20",
    "H05_norm",
    "mkt_rel_ret_20d",
    "graph_peer_spread_5d",
    "graph_leader_shock_1d",
    "pca_eigen_residual_5d",
]

GRAPH_WINDOW = 60
GRAPH_STEP = 5
GRAPH_N_PEERS = 10
GRAPH_N_PCS = 5
GRAPH_MIN_OBS = 40


def _price_ret(close: pd.DataFrame, window: int) -> pd.DataFrame:
    return close / close.shift(window) - 1.0


def _garman_klass_vol(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    window: int = 20,
) -> pd.DataFrame:
    log_hl = np.log(_safe_div(high, low))
    log_co = np.log(_safe_div(close, open_))
    gk = 0.5 * (log_hl**2) - (2.0 * np.log(2.0) - 1.0) * (log_co**2)
    minp = max(window // 2, 5)
    return np.sqrt(gk.clip(lower=0.0).rolling(window, min_periods=minp).mean())


def _loo_ew_relative(panel: pd.DataFrame) -> pd.DataFrame:
    """x_i − mean_{j≠i} x_j (leave-one-out equal-weight)."""
    vals = panel.to_numpy(dtype=float)
    mask = np.isfinite(vals)
    filled = np.where(mask, vals, 0.0)
    s = filled.sum(axis=1, keepdims=True)
    n = mask.sum(axis=1, keepdims=True).astype(float)
    denom = np.where(n >= 2, n - 1.0, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        peer_mean = (s - filled) / denom
    out = np.where(mask, vals - peer_mean, np.nan)
    return pd.DataFrame(out, index=panel.index, columns=panel.columns)


def _loo_lagged_dvw_relative(panel: pd.DataFrame, dollar: pd.DataFrame) -> pd.DataFrame:
    """x_i − leave-one-out market using t−1 dollar-volume weights."""
    w = dollar.shift(1)
    x = panel.to_numpy(dtype=float)
    wv = w.to_numpy(dtype=float)
    mask = np.isfinite(x) & np.isfinite(wv) & (wv > 0)
    x0 = np.where(mask, x, 0.0)
    w0 = np.where(mask, wv, 0.0)
    wsum = w0.sum(axis=1, keepdims=True)
    wxsum = (w0 * x0).sum(axis=1, keepdims=True)
    n = mask.sum(axis=1, keepdims=True)
    # loo weighted mean for i: (wxsum - w_i x_i) / (wsum - w_i)
    denom = wsum - w0
    numer = wxsum - w0 * x0
    with np.errstate(invalid="ignore", divide="ignore"):
        peer = np.where((denom > 0) & (n >= 2), numer / denom, np.nan)
    out = np.where(mask, x - peer, np.nan)
    return pd.DataFrame(out, index=panel.index, columns=panel.columns)


def _apply_graph_day(
    keep_idx: np.ndarray,
    peer_idx: np.ndarray,
    V: np.ndarray | None,
    r5: np.ndarray,
    r1: np.ndarray,
    ww: np.ndarray,
    n_names: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute graph features for one day given frozen peer/PCA structure."""
    n_keep = len(keep_idx)
    spread_local = np.full(n_keep, np.nan)
    shock_local = np.full(n_keep, np.nan)
    valid_r5 = np.isfinite(r5)
    valid_shock = np.isfinite(r1) & np.isfinite(ww) & (ww > 0)

    for j in range(n_keep):
        peers = peer_idx[j]
        if valid_r5[j]:
            peer_r5 = r5[peers]
            m = np.isfinite(peer_r5)
            if m.any():
                spread_local[j] = r5[j] - np.nanmean(peer_r5[m])
        peers_v = peers[valid_shock[peers]]
        if peers_v.size:
            wp = ww[peers_v]
            rp = r1[peers_v]
            sw = wp.sum()
            if sw > 0:
                shock_local[j] = float(np.dot(wp, rp) / sw)

    if V is not None and V.size:
        r5_fill = np.where(np.isfinite(r5), r5, 0.0)
        proj = V @ (V.T @ r5_fill)
        resid_local = np.where(np.isfinite(r5), r5_fill - proj, np.nan)
    else:
        resid_local = np.full(n_keep, np.nan)

    full_peer = np.full(n_names, np.nan)
    full_leader = np.full(n_names, np.nan)
    full_pca = np.full(n_names, np.nan)
    full_peer[keep_idx] = spread_local
    full_leader[keep_idx] = shock_local
    full_pca[keep_idx] = resid_local
    return full_peer, full_leader, full_pca


def build_graph_features(
    returns: pd.DataFrame,
    dollar: pd.DataFrame,
    *,
    window: int = GRAPH_WINDOW,
    step: int = GRAPH_STEP,
    n_peers: int = GRAPH_N_PEERS,
    n_pcs: int = GRAPH_N_PCS,
    min_obs: int = GRAPH_MIN_OBS,
) -> dict[str, pd.DataFrame]:
    """Causal graph features; Ledoit–Wolf peers/PCA refreshed every `step` days.

    Peer lists and eigenvectors are frozen between refreshes; spreads/shocks/residuals
    still use that day's returns (and lagged dollar volume).
    """
    dates = returns.index
    cols = returns.columns
    n_dates, n_names = len(dates), len(cols)
    peer_spread = np.full((n_dates, n_names), np.nan, dtype=float)
    leader_shock = np.full((n_dates, n_names), np.nan, dtype=float)
    pca_resid = np.full((n_dates, n_names), np.nan, dtype=float)

    ret_5d = returns.rolling(5, min_periods=3).sum()
    w_lag = dollar.shift(1)

    recompute_idxs = list(range(window - 1, n_dates, step))
    r_np = returns.to_numpy(dtype=float)
    r1_np = returns.to_numpy(dtype=float)
    r5_np = ret_5d.to_numpy(dtype=float)
    w_np = w_lag.to_numpy(dtype=float)

    state_keep: np.ndarray | None = None
    state_peers: np.ndarray | None = None
    state_V: np.ndarray | None = None

    for k, i in enumerate(recompute_idxs):
        if k % 50 == 0 or k == len(recompute_idxs) - 1:
            print(f"  graph features {k + 1}/{len(recompute_idxs)} date={dates[i].date()}", flush=True)

        sl = r_np[i - window + 1 : i + 1]
        obs = np.isfinite(sl).sum(axis=0)
        keep = obs >= min_obs
        if keep.sum() >= max(n_pcs + 2, n_peers + 2):
            keep_idx = np.where(keep)[0]
            X = sl[:, keep_idx].copy()
            col_mean = np.nanmean(X, axis=0)
            inds = np.where(~np.isfinite(X))
            X[inds] = np.take(col_mean, inds[1])
            X = np.nan_to_num(X, nan=0.0)

            try:
                cov = LedoitWolf().fit(X).covariance_
            except Exception:  # noqa: BLE001
                cov = np.cov(X, rowvar=False)
            d = np.sqrt(np.clip(np.diag(cov), 1e-12, None))
            corr = cov / np.outer(d, d)
            corr_peers = corr.copy()
            np.fill_diagonal(corr_peers, -np.inf)

            n_keep = len(keep_idx)
            k_peers = min(n_peers, n_keep - 1)
            peer_idx = np.argpartition(corr_peers, -k_peers, axis=1)[:, -k_peers:]

            corr_sym = cov / np.outer(d, d)
            np.fill_diagonal(corr_sym, 1.0)
            try:
                evals, evecs = np.linalg.eigh(corr_sym)
                order = np.argsort(evals)[::-1]
                V = evecs[:, order[: min(n_pcs, n_keep)]]
            except Exception:  # noqa: BLE001
                V = None

            state_keep, state_peers, state_V = keep_idx, peer_idx, V

        if state_keep is None or state_peers is None:
            continue

        end = recompute_idxs[k + 1] if k + 1 < len(recompute_idxs) else n_dates
        for t in range(i, end):
            fp, fl, fc = _apply_graph_day(
                state_keep,
                state_peers,
                state_V,
                r5_np[t, state_keep],
                r1_np[t, state_keep],
                w_np[t, state_keep],
                n_names,
            )
            peer_spread[t] = fp
            leader_shock[t] = fl
            pca_resid[t] = fc

    idx = returns.index
    return {
        "graph_peer_spread_5d": pd.DataFrame(peer_spread, index=idx, columns=cols),
        "graph_leader_shock_1d": pd.DataFrame(leader_shock, index=idx, columns=cols),
        "pca_eigen_residual_5d": pd.DataFrame(pca_resid, index=idx, columns=cols),
    }


def build_ridge_feature_panels(panels: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    close = panels["close"]
    open_ = panels["open"]
    high = panels["high"]
    low = panels["low"]
    volume = panels["volume"]
    r = daily_returns(close)
    dollar = close * volume
    vol_clean = volume.replace(0, np.nan)

    hand = build_hand_library(panels)

    ret_1d = _price_ret(close, 1)
    ret_20d = _price_ret(close, 20)
    ret_60d = _price_ret(close, 60)
    mom_12m_skip_1m = close.shift(21) / close.shift(252) - 1.0

    typical = (high + low + close) / 3.0
    pv = typical * vol_clean
    vwap_5 = pv.rolling(5, min_periods=3).sum() / vol_clean.rolling(5, min_periods=3).sum()
    close_to_vwap_5d = (close / vwap_5.replace(0, np.nan) - 1.0).clip(-0.5, 0.5)

    graph = build_graph_features(r, dollar)

    feat: dict[str, pd.DataFrame] = {
        "ret_1d": ret_1d,
        "H03": hand["H03"],
        "H04": hand["H04"],
        "close_to_vwap_5d": close_to_vwap_5d,
        "ret_60d": ret_60d,
        "H07": hand["H07"],
        "H08": hand["H08"],
        "resid_mom_12m": _loo_lagged_dvw_relative(mom_12m_skip_1m, dollar),
        "garman_klass_vol_20d": _garman_klass_vol(open_, high, low, close, 20),
        "downside_deviation_20d": (r.clip(upper=0.0) ** 2).rolling(20, min_periods=10).mean().pow(0.5),
        "H06": hand["H06"],
        "realized_skew_20d": r.rolling(20, min_periods=10).skew(),
        "amihud_illiq_20d": (1e6 * (r.abs() / dollar.replace(0, np.nan))).rolling(20, min_periods=10).mean(),
        "log_dollar_volume_20d": np.log1p(dollar.rolling(20, min_periods=10).mean()),
        "volume_ratio_5_20": volume.rolling(5, min_periods=3).mean()
        / volume.rolling(20, min_periods=10).mean().replace(0, np.nan),
        "H05_norm": np.sign(volume.diff(1)) * (-ret_1d),
        "mkt_rel_ret_20d": _loo_ew_relative(ret_20d),
        **graph,
    }
    return feat


def build_ridge_feature_frame(
    panels: dict[str, pd.DataFrame],
    *,
    use_cache: bool = True,
    force: bool = False,
    cache_key: str = RIDGE_CACHE_KEY,
) -> pd.DataFrame:
    """Long-form ridge feature matrix; optional parquet cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"features_ridge_{cache_key}.parquet"
    if use_cache and not force and path.exists():
        return pd.read_parquet(path)

    feat = build_ridge_feature_panels(panels)
    names = [n for n in RIDGE_FEATURE_NAMES if n in feat]
    long_df = features_to_frame(feat, names=names)
    if use_cache:
        long_df.to_parquet(path, index=False)
        print(f"  wrote features_ridge_{cache_key} cols={len(names)}", flush=True)
    return long_df


def cs_zscore_long(df: pd.DataFrame, feature_names: list[str], date_col: str = "date") -> pd.DataFrame:
    """Cross-sectional z-score of feature columns within each date."""
    out = df.copy()
    g = out.groupby(date_col, sort=False)
    for name in feature_names:
        mu = g[name].transform("mean")
        sd = g[name].transform("std")
        out[name] = (out[name] - mu) / sd.replace(0, np.nan)
    return out


def load_ridge_feature_frame(
    panels: dict[str, pd.DataFrame] | None = None,
    *,
    use_cache: bool = True,
    force: bool = False,
    cache_key: str = RIDGE_CACHE_KEY,
) -> pd.DataFrame:
    if panels is None:
        from src.data.loader import load_price_panels

        panels = load_price_panels(use_cache=True)
    if panels["close"].shape[1] <= 500:
        use_cache = False
        cache_key = f"{RIDGE_CACHE_KEY}_n{panels['close'].shape[1]}"
    return build_ridge_feature_frame(
        panels,
        use_cache=use_cache,
        force=force,
        cache_key=cache_key,
    )

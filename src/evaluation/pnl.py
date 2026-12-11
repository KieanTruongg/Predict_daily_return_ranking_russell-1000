"""
src.evaluation.pnl
==================
Đánh giá alpha theo đúng horizon dự báo close-to-close (feedback v1, mục 2.2).

    r[i,t+1]   = C[i,t+1] / C[i,t] - 1            (C = giá đóng cửa đã điều chỉnh)
    PnL[t+1]   = sum_i w[i,t] * r[i,t+1]
    ann_return = 252 * mean(PnL)
    sharpe     = sqrt(252) * mean(PnL) / std(PnL)

Đây là phép đánh giá tín hiệu close-to-close **lý thuyết, gross, chưa tính phí**. Prediction chỉ có sau
Close ngày t, nên đây không phải lợi nhuận của lệnh khớp tại Close ngày t.

Quy ước dữ liệu
---------------
- `fwd_ret` được đặt tại hàng t (giống `target_next_return.parquet`): fwd_ret[t] = r[t+1].
- Chuỗi PnL được gán nhãn theo ngày thực hiện t+1 (phiên kế tiếp trên lịch của `fwd_ret`).
- Vị thế có w != 0 nhưng r[t+1] thiếu (hủy niêm yết, ngừng giao dịch, dữ liệu lỗi) đóng góp 0 vào PnL.
  Tổng |w| của các vị thế này được báo cáo ở cột `missing_gross` để theo dõi.
- Chốt chặn development: mọi ngày thực hiện phải <= dev_end (mặc định lấy từ configs/base_config.yaml).
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

ANNUALIZATION = 252


class DevWindowViolation(RuntimeError):
    """Raised when an evaluation would use returns realised after the development window."""


def default_dev_end() -> pd.Timestamp:
    from src.utils.config import load_config

    return pd.Timestamp(load_config().dev_end_date)


def forward_returns_from_close(adj_close: pd.DataFrame) -> pd.DataFrame:
    """fwd[t] = C[t+1] / C[t] - 1, đặt tại hàng t. Hàng cuối = NaN.

    Chỉ dùng khi các hàng của `adj_close` là các phiên liên tiếp trên lịch giao dịch.
    """
    c = adj_close.astype(float)
    c = c.where(c > 0)
    return c.shift(-1) / c - 1.0


def daily_pnl(
    weights: pd.DataFrame,
    fwd_ret: pd.DataFrame,
    dev_end: Optional[pd.Timestamp] = None,
) -> pd.DataFrame:
    """Chuỗi PnL close-to-close theo ngày thực hiện t+1.

    Returns DataFrame index = ngày thực hiện t+1, columns:
        signal_date, pnl, long_pnl, short_pnl, gross, net, n_long, n_short, missing_gross
    Ngày không có position (gross == 0) có pnl = NaN và bị loại khỏi thống kê.
    """
    dev_end = default_dev_end() if dev_end is None else pd.Timestamp(dev_end)

    w = weights.reindex(index=fwd_ret.index, columns=fwd_ret.columns).fillna(0.0).astype(float)
    extra = weights.index.difference(fwd_ret.index)
    if len(extra) and (weights.loc[extra].abs().sum(axis=1) > 0).any():
        raise ValueError("weights has positions on dates missing from fwd_ret's calendar.")

    calendar = fwd_ret.index
    if len(calendar) < 2:
        raise ValueError("Need at least two sessions to compute next-day PnL.")
    signal_dates = calendar[:-1]
    realized_dates = calendar[1:]

    w = w.loc[signal_dates]
    r = fwd_ret.loc[signal_dates].astype(float)
    r_np = r.to_numpy()
    w_np = w.to_numpy()

    active = np.abs(w_np).sum(axis=1) > 0
    if active.any() and realized_dates[active].max() > dev_end:
        raise DevWindowViolation(
            f"Positions would be evaluated on returns realised after dev_end={dev_end.date()} "
            f"(last realised date {realized_dates[active].max().date()}). OOS is frozen."
        )

    has_r = np.isfinite(r_np)
    contrib = np.where(has_r, w_np * np.where(has_r, r_np, 0.0), 0.0)
    pos = w_np > 0
    neg = w_np < 0

    out = pd.DataFrame(
        {
            "signal_date": signal_dates,
            "pnl": contrib.sum(axis=1),
            "long_pnl": np.where(pos, contrib, 0.0).sum(axis=1),
            "short_pnl": np.where(neg, contrib, 0.0).sum(axis=1),
            "gross": np.abs(w_np).sum(axis=1),
            "net": w_np.sum(axis=1),
            "n_long": pos.sum(axis=1),
            "n_short": neg.sum(axis=1),
            "missing_gross": np.where((w_np != 0) & ~has_r, np.abs(w_np), 0.0).sum(axis=1),
        },
        index=pd.DatetimeIndex(realized_dates, name="date"),
    )
    for col in ("pnl", "long_pnl", "short_pnl"):
        out.loc[~active, col] = np.nan
    return out


def summarize_pnl(pnl: pd.Series, turnover: Optional[pd.Series] = None) -> Dict[str, float]:
    """Thống kê chuẩn của chuỗi PnL ngày (bỏ NaN)."""
    x = pnl.dropna().astype(float)
    n = len(x)
    mean = float(x.mean()) if n else np.nan
    std = float(x.std(ddof=1)) if n > 1 else np.nan
    cum = x.cumsum()
    dd = cum - cum.cummax()
    res = {
        "n_days": n,
        "mean_daily": mean,
        "std_daily": std,
        "ann_return": ANNUALIZATION * mean,
        "ann_vol": np.sqrt(ANNUALIZATION) * std,
        "sharpe": np.sqrt(ANNUALIZATION) * mean / std if n > 1 and std > 0 else np.nan,
        "t_stat": mean / (std / np.sqrt(n)) if n > 1 and std > 0 else np.nan,
        "hit_rate": float((x > 0).mean()) if n else np.nan,
        "max_drawdown": float(dd.min()) if n else np.nan,
    }
    if turnover is not None:
        res["mean_turnover"] = float(turnover.dropna().mean())
    return res


def summarize_by_year(pnl: pd.Series) -> pd.DataFrame:
    """summarize_pnl cho từng năm dương lịch của ngày thực hiện."""
    x = pnl.dropna()
    rows = {yr: summarize_pnl(grp) for yr, grp in x.groupby(x.index.year)}
    return pd.DataFrame(rows).T.rename_axis("year")


def block_bootstrap_ci(
    x: np.ndarray,
    stat: str = "mean",
    block: int = 20,
    n_boot: int = 2000,
    level: float = 0.95,
    seed: int = 0,
) -> Tuple[float, float]:
    """Khoảng tin cậy bootstrap theo khối tròn (circular block bootstrap).

    stat = "mean" (PnL trung bình ngày) hoặc "sharpe" (Sharpe năm hoá).
    Phỏng theo `block_bootstrap_ci` trong script 35 của nhánh exp/open-aligned-turnover-study.
    """
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 2 * block:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = ((starts[:, :, None] + np.arange(block)[None, None, :]) % n).reshape(n_boot, -1)[:, :n]
    samples = x[idx]
    if stat == "mean":
        vals = samples.mean(axis=1)
    elif stat == "sharpe":
        sd = samples.std(axis=1, ddof=1)
        vals = np.where(sd > 0, np.sqrt(ANNUALIZATION) * samples.mean(axis=1) / sd, np.nan)
    else:
        raise ValueError("stat must be 'mean' or 'sharpe'.")
    alpha = (1.0 - level) / 2.0
    return float(np.nanquantile(vals, alpha)), float(np.nanquantile(vals, 1.0 - alpha))


def daily_rank_ic(scores: pd.DataFrame, fwd_ret: pd.DataFrame, min_names: int = 20) -> pd.Series:
    """Spearman Rank IC theo ngày giữa score tại t và lợi suất t+1 (đặt tại hàng t).

    Chỉ tính trên các ô có cả score và lợi suất hữu hạn. Index = ngày tín hiệu t.
    """
    s = scores.reindex(index=fwd_ret.index, columns=fwd_ret.columns).astype(float)
    r = fwd_ret.astype(float)
    both = np.isfinite(s) & np.isfinite(r)
    rs = s.where(both).rank(axis=1)
    rr = r.where(both).rank(axis=1)
    rs = rs.sub(rs.mean(axis=1), axis=0)
    rr = rr.sub(rr.mean(axis=1), axis=0)
    num = (rs * rr).sum(axis=1)
    den = np.sqrt((rs**2).sum(axis=1) * (rr**2).sum(axis=1))
    ic = num / den.replace(0.0, np.nan)
    return ic.where(both.sum(axis=1) >= min_names)


def decile_spread(
    scores: pd.DataFrame,
    fwd_ret: pd.DataFrame,
    eligible: Optional[pd.DataFrame] = None,
    q: float = 0.1,
    min_names: int = 20,
) -> pd.DataFrame:
    """Top-minus-bottom spread theo ngày: lợi suất t+1 trung bình nhóm q cao nhất trừ nhóm q thấp nhất.

    Nhóm được chia theo score trên universe tại t (score hữu hạn và `eligible`), **không** theo việc
    mã có lợi suất t+1 hay không (quy tắc L3). Mã trong nhóm nhưng thiếu lợi suất t+1 bị bỏ khỏi trung
    bình của nhóm. Vì chỉ dùng thứ hạng, spread như nhau với transform raw và rank.

    Trả về DataFrame index = ngày tín hiệu t, cột: top, bottom, spread, n_bucket.
    """
    if not 0.0 < q <= 0.5:
        raise ValueError("q phải nằm trong (0, 0.5].")
    s = scores.reindex(index=fwd_ret.index, columns=fwd_ret.columns).astype(float)
    s = s.where(np.isfinite(s))
    if eligible is not None:
        ok = eligible.reindex(index=s.index, columns=s.columns).fillna(False).astype(bool)
        s = s.where(ok)
    n = s.notna().sum(axis=1)
    r = fwd_ret.astype(float)
    r = r.where(np.isfinite(r))
    k = np.floor(n * q)  # số mã mỗi nhóm
    rank_pos = s.rank(axis=1, method="first")
    top = rank_pos.gt(n - k, axis=0)
    bottom = rank_pos.le(k, axis=0)
    top_ret = r.where(top).mean(axis=1)
    bot_ret = r.where(bottom).mean(axis=1)
    valid = (n >= min_names) & (k >= 1)
    out = pd.DataFrame({
        "top": top_ret.where(valid),
        "bottom": bot_ret.where(valid),
        "n_bucket": k.where(valid),
    })
    out["spread"] = out["top"] - out["bottom"]
    return out[["top", "bottom", "spread", "n_bucket"]]

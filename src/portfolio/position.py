"""
src.portfolio.position
======================
Các cách chuyển score thành position long–short cân bằng (docs/reports/v2/position/ke_hoach_position.md).

Mọi hàm chỉ dùng hàng t của score và độ biến động biết được tại t. Kết quả mỗi ngày có sum(w) = 0 và
sum(|w|) = 1, hoặc toàn 0 nếu không dựng được sổ.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from src.alpha.long_short import _valid_scores, long_short_weights

METHODS = (
    "rank_demean", "raw_demean", "raw_split", "winsor_demean", "winsor_split",
    "tail20", "tail10", "rank_invvol", "split_invvol",
)
WINSOR_Q = 0.05


def split_leg_weights(x: pd.DataFrame, min_names: int = 2) -> pd.DataFrame:
    """Giữ dấu của x, chia riêng từng chân: chân long +0,5 và chân short -0,5. Thiếu một chân thì ngày đó bằng 0."""
    x = x.where(np.isfinite(x))
    long_leg, short_leg = x.clip(lower=0.0).fillna(0.0), x.clip(upper=0.0).fillna(0.0)
    long_sum, short_sum = long_leg.sum(axis=1), -short_leg.sum(axis=1)
    ok = (long_sum > 0) & (short_sum > 0) & (x.notna().sum(axis=1) >= min_names)
    w = long_leg.div(long_sum.where(ok), axis=0) + short_leg.div(short_sum.where(ok), axis=0)
    return w.fillna(0.0) * 0.5


def trailing_vol(adj_close: pd.DataFrame, window: int = 60, min_periods: int = 40) -> pd.DataFrame:
    """Độ lệch chuẩn lợi suất ngày của `window` phiên kết thúc tại t."""
    ret = adj_close.pct_change(fill_method=None)
    return ret.where(np.isfinite(ret)).rolling(window, min_periods=min_periods).std()


def _usable_vol(vol: pd.DataFrame, valid: pd.DataFrame) -> pd.DataFrame:
    """Trong từng ngày: nâng giá trị quá nhỏ lên phân vị 5%, thay giá trị thiếu bằng trung vị."""
    v = vol.reindex_like(valid).where(valid)
    v = v.where(v > 0)
    v = v.clip(lower=v.quantile(WINSOR_Q, axis=1), axis=0)
    return v.T.fillna(v.median(axis=1)).T


def position_weights(
    scores: pd.DataFrame,
    method: str,
    eligible: Optional[pd.DataFrame] = None,
    neutral: float = 0.0,
    vol: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Position theo `method` (xem METHODS). `neutral` là mức score không nghiêng về bên nào."""
    if method not in METHODS:
        raise ValueError(f"Unknown method '{method}'. Use one of {METHODS}.")
    if method == "rank_demean":
        return long_short_weights(scores, eligible, transform="rank")
    if method == "raw_demean":
        return long_short_weights(scores, eligible, transform="raw")

    s = _valid_scores(scores, eligible)
    if method == "winsor_demean":
        clipped = s.clip(lower=s.quantile(WINSOR_Q, axis=1), upper=s.quantile(1 - WINSOR_Q, axis=1), axis=0)
        return long_short_weights(clipped, transform="raw")
    if method in ("tail20", "tail10"):
        q = 0.2 if method == "tail20" else 0.1
        u = s.rank(axis=1).sub(0.5).div(s.notna().sum(axis=1), axis=0)
        side = (u > 1 - q).astype(float) - (u < q).astype(float)
        return split_leg_weights(side.where(s.notna()))

    x = s - neutral
    if method == "raw_split":
        return split_leg_weights(x)
    if method == "winsor_split":
        cap = x.abs().quantile(1 - WINSOR_Q, axis=1)
        return split_leg_weights(x.clip(lower=-cap, upper=cap, axis=0))
    if vol is None:
        raise ValueError(f"Method '{method}' needs vol.")
    if method == "rank_invvol":
        r = s.rank(axis=1, pct=True)
        x = r.sub(r.mean(axis=1), axis=0)
    return split_leg_weights(x / _usable_vol(vol, s.notna()))

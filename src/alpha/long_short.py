"""
src.alpha.long_short
====================
Chuyển prediction score thành alpha long–short cân bằng (feedback v1, mục 2.3).

Với score s[i,t] và tập U_t gồm N_t cổ phiếu hợp lệ tại ngày t:

    a[i,t] = s[i,t] - mean_{j in U_t} s[j,t]        =>  sum_i a[i,t] = 0
    w[i,t] = a[i,t] / sum_j |a[j,t]|                  =>  sum_i |w[i,t]| = 1

Position dương là long, âm là short. Nếu mẫu số bằng 0 (mọi score bằng nhau) hoặc N_t < min_names,
toàn bộ position của ngày đó bằng 0.

Quy tắc nhân quả
----------------
- Mọi phép tính là theo từng hàng (từng ngày t), không dùng hàng khác: không có thông tin tương lai.
- `eligible` phải là mask biết được tại t (membership tại t, nến hợp lệ tại t, ...).
  Không truyền `valid_label_mask` hay bất kỳ mask nào phụ thuộc giá ngày t+1.
"""

from __future__ import annotations

from typing import Literal, Optional

import numpy as np
import pandas as pd

ScoreTransform = Literal["raw", "rank", "zscore"]


def _valid_scores(scores: pd.DataFrame, eligible: Optional[pd.DataFrame]) -> pd.DataFrame:
    s = scores.astype(float)
    s = s.where(np.isfinite(s))
    if eligible is not None:
        elig = eligible.reindex(index=s.index, columns=s.columns)
        elig = elig.fillna(False).astype(bool)
        s = s.where(elig)
    return s


def transform_scores(scores: pd.DataFrame, transform: ScoreTransform = "raw") -> pd.DataFrame:
    """Biến đổi score theo từng ngày trước khi demean.

    - "raw":    giữ nguyên score (đúng công thức của thầy).
    - "rank":   rank phần trăm theo ngày (đồng hạng lấy trung bình); bền với ngoại lai.
    - "zscore": (s - mean) / std theo ngày.
    NaN được giữ nguyên là NaN.
    """
    if transform == "raw":
        return scores
    if transform == "rank":
        return scores.rank(axis=1, pct=True, method="average")
    if transform == "zscore":
        mu = scores.mean(axis=1)
        sd = scores.std(axis=1, ddof=0).replace(0.0, np.nan)
        return scores.sub(mu, axis=0).div(sd, axis=0)
    raise ValueError(f"Unknown transform '{transform}'. Use 'raw', 'rank' or 'zscore'.")


def long_short_weights(
    scores: pd.DataFrame,
    eligible: Optional[pd.DataFrame] = None,
    transform: ScoreTransform = "raw",
    min_names: int = 2,
) -> pd.DataFrame:
    """Position long–short cân bằng, chuẩn hoá gross exposure = 1.

    Parameters
    ----------
    scores : DataFrame (date x sid)
        Prediction score tại ngày t. NaN/Inf = không có prediction hợp lệ.
    eligible : DataFrame (date x sid) of bool, optional
        Mask biết được tại t. Ô False/NaN bị loại khỏi tập U_t.
    transform : "raw" | "rank" | "zscore"
        Biến đổi score theo ngày trước khi demean (mặc định "raw" = đúng công thức feedback).
    min_names : int
        Số cổ phiếu hợp lệ tối thiểu trong ngày; ít hơn thì position cả ngày = 0.

    Returns
    -------
    DataFrame cùng shape với `scores`: 0.0 cho cổ phiếu không có position.
    Mỗi ngày có position: sum(w) = 0 và sum(|w|) = 1.
    """
    if min_names < 2:
        raise ValueError("min_names must be >= 2 for a long–short book.")
    s = transform_scores(_valid_scores(scores, eligible), transform)
    n_valid = s.notna().sum(axis=1)

    a = s.sub(s.mean(axis=1), axis=0)
    denom = a.abs().sum(axis=1)
    ok = (n_valid >= min_names) & (denom > 0) & np.isfinite(denom)

    w = a.div(denom.where(ok), axis=0)
    w = w.where(ok.to_numpy()[:, None] & w.notna().to_numpy())
    return w.fillna(0.0)


def turnover(weights: pd.DataFrame) -> pd.Series:
    """Turnover hai chiều theo ngày: sum_i |w[i,t] - w[i,t-1]| (ngày đầu = NaN).

    Với gross exposure = 1, giá trị 2.0 nghĩa là thay toàn bộ danh mục.
    """
    w = weights.fillna(0.0)
    to = w.diff().abs().sum(axis=1)
    to.iloc[:1] = np.nan
    return to

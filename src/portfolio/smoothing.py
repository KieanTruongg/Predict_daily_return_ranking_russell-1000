"""
src.portfolio.smoothing
=======================
Giảm turnover trên danh mục long–short cân bằng (việc T3). Làm việc trên score/trọng số w, không phải Top-N.

Bốn công cụ, đều nhân quả (hàng t chỉ dùng hàng <= t) và đều trả về trọng số có sum(w) = 0, sum(|w|) = 1:

    ema_weights       EMA theo thời gian trên score từng mã (đã biến đổi theo ngày), rồi đổi sang w.
    buffer_weights    Dải đệm: chỉ giao dịch mã có |w_mục_tiêu - w_cũ| > band, còn lại giữ nguyên w_cũ.
    hold_every_k      Chỉ tái cân bằng mỗi k phiên, các phiên giữa giữ nguyên trọng số.
    overlap_weights   k tranche gối nhau: w_t = trung bình k trọng số mục tiêu gần nhất (mỗi ngày đổi 1/k danh mục).

Quy ước
-------
- `eligible` là mask biết được tại t (membership & valid_data), không phải valid_label_mask.
- Mã rời universe (eligible = False) bị đóng vị thế ngay trong ngày đó ở mọi phương pháp.
- Chuẩn hóa cuối luôn đi qua công thức của nhóm (a = x - mean(x), w = a / sum|a|) như `long_short_weights`.
- Turnover đo bằng `src.alpha.turnover` (hai chiều, 2.0 = thay toàn bộ sổ). Chưa tính phí; phí là việc T4.
- Làm mượt làm tín hiệu chậm đi nên Sharpe gross có thể giảm; luôn báo cả Sharpe và turnover trước/sau.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from src.alpha.long_short import ScoreTransform, long_short_weights, transform_scores


def _clean(scores: pd.DataFrame, eligible: Optional[pd.DataFrame]) -> pd.DataFrame:
    s = scores.astype(float)
    s = s.where(np.isfinite(s))
    if eligible is not None:
        elig = eligible.reindex(index=s.index, columns=s.columns).fillna(False).astype(bool)
        s = s.where(elig)
    return s


def _eligible_array(eligible: Optional[pd.DataFrame], like: pd.DataFrame) -> np.ndarray:
    if eligible is None:
        return np.ones(like.shape, dtype=bool)
    return eligible.reindex(index=like.index, columns=like.columns).fillna(False).astype(bool).to_numpy()


def alpha_from_halflife(halflife: float) -> float:
    """Hệ số EMA alpha tương ứng với nửa đời `halflife` phiên: alpha = 1 - 0.5 ** (1 / halflife)."""
    if halflife <= 0:
        raise ValueError("halflife must be > 0")
    return 1.0 - 0.5 ** (1.0 / halflife)


# ---------------------------------------------------------------------------
# 1. EMA score
# ---------------------------------------------------------------------------

def ema_scores(
    scores: pd.DataFrame,
    eligible: Optional[pd.DataFrame] = None,
    alpha: float = 0.3,
    transform: ScoreTransform = "raw",
) -> pd.DataFrame:
    """EMA theo thời gian của score từng mã: ema[t] = alpha * s[t] + (1 - alpha) * ema[t-1].

    Thứ tự: lọc eligible/finite -> biến đổi theo ngày (`transform`) -> EMA theo thời gian.
    Khi mã vắng một phiên (NaN, không eligible) trạng thái EMA bị đặt lại: ngày quay lại, ema = s.
    alpha = 1 là không làm mượt. Chỉ dùng hàng <= t.
    """
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1].")
    s = transform_scores(_clean(scores, eligible), transform)
    if alpha == 1.0:
        return s
    x = s.to_numpy(dtype=float)
    out = np.full_like(x, np.nan)
    prev = np.full(x.shape[1], np.nan)
    for t in range(x.shape[0]):
        cur = x[t]
        have, had = np.isfinite(cur), np.isfinite(prev)
        new = np.where(have & had, alpha * cur + (1.0 - alpha) * prev, np.where(have, cur, np.nan))
        out[t] = new
        prev = new
    return pd.DataFrame(out, index=s.index, columns=s.columns)


def ema_weights(
    scores: pd.DataFrame,
    eligible: Optional[pd.DataFrame] = None,
    alpha: float = 0.3,
    transform: ScoreTransform = "raw",
    min_names: int = 2,
) -> pd.DataFrame:
    """Score -> EMA -> trọng số long–short (đi qua `long_short_weights`)."""
    sm = ema_scores(scores, eligible=eligible, alpha=alpha, transform=transform)
    return long_short_weights(sm, eligible=eligible, transform="raw", min_names=min_names)


# ---------------------------------------------------------------------------
# 2. Dải đệm trên trọng số
# ---------------------------------------------------------------------------

def buffer_weights(
    target: pd.DataFrame,
    eligible: Optional[pd.DataFrame] = None,
    band_mult: float = 0.5,
    min_names: int = 2,
) -> pd.DataFrame:
    """Dải đệm (no-trade band) trên trọng số mục tiêu `target` (đã cân bằng, ví dụ từ `long_short_weights`).

    Mỗi ngày t, với n_t = số mã có trọng số mục tiêu khác 0 và band_t = band_mult / n_t (tức `band_mult` lần
    trọng số trung bình |w|, nên không phụ thuộc kích thước universe):
        mã giao dịch nếu |target[i,t] - w[i,t-1]| > band_t hoặc mã không còn eligible;
        mã khác giữ nguyên w[i,t-1].
    Sau đó chuẩn hóa lại cùng công thức nhóm (demean trên mã eligible, chia sum|a|) để sum(w) = 0, gross = 1.
    band_mult = 0 cho đúng `target`. Vì có truy hồi (w[t] phụ thuộc w[t-1]) nên chạy tuần tự theo ngày.

    Lưu ý khi chọn band_mult:
    - Ngày đầu có sổ (và sau mỗi ngày không có sổ) sổ được dựng đúng bằng `target`. Sau đó một mã chỉ đổi vị thế khi
      |target - w_cũ| > band; mã mới vào universe có |target| <= band thì giữ w = 0 cho đến khi vượt band.
    - Trọng số trung bình |w| = 1/n_t và thay đổi điển hình của một mã mỗi ngày cỡ turnover/n_t (~0,7/n_t với sổ gốc),
      nên band_mult >= 1 đã chặn phần lớn giao dịch; với biến đổi rank (|w| tối đa ~2/n_t), band_mult ~ 2 gần như
      đóng băng sổ. Band quá lớn còn khiến bước chuẩn hóa co giãn cả sổ, turnover có thể tăng lại.
      Dùng lưới nhỏ (0,25 / 0,5 / 1,0) và khai báo trước.
    """
    if band_mult < 0:
        raise ValueError("band_mult must be >= 0.")
    if min_names < 2:
        raise ValueError("min_names must be >= 2 for a long–short book.")
    tg = target.fillna(0.0).to_numpy(dtype=float)
    el = _eligible_array(eligible, target)
    out = np.zeros_like(tg)
    prev = np.zeros(tg.shape[1])
    for t in range(tg.shape[0]):
        tgt = tg[t]
        n_t = int(np.count_nonzero(tgt))
        if n_t < min_names:
            prev = np.zeros_like(prev)  # ngày không có sổ: đóng toàn bộ, giống đường cơ sở
            continue
        band = band_mult / n_t
        # Ngày đầu có sổ (hoặc sau ngày không có sổ): dựng sổ đúng bằng mục tiêu, không để sổ rỗng vì mọi mã dưới band.
        trade = np.ones_like(tgt, dtype=bool) if not prev.any() else (np.abs(tgt - prev) > band) | ~el[t]
        new = np.where(trade, tgt, prev)
        valid = el[t]
        if valid.sum() < min_names:
            prev = np.zeros_like(prev)
            continue
        a = np.where(valid, new - new[valid].mean(), 0.0)
        denom = np.abs(a).sum()
        if not np.isfinite(denom) or denom <= 0:
            prev = np.zeros_like(prev)
            continue
        w = a / denom
        out[t] = w
        prev = w
    return pd.DataFrame(out, index=target.index, columns=target.columns)


# ---------------------------------------------------------------------------
# 3. Giữ vị thế k ngày
# ---------------------------------------------------------------------------

def hold_every_k(
    weights: pd.DataFrame,
    k: int,
    eligible: Optional[pd.DataFrame] = None,
    offset: int = 0,
    min_names: int = 2,
) -> pd.DataFrame:
    """Tái cân bằng ở các hàng i có (i - offset) % k == 0 (i >= offset), giữ nguyên trọng số ở các hàng giữa.

    Hàng trước phiên tái cân bằng đầu tiên không có vị thế. Mã không còn eligible bị đóng, phần còn lại được
    chuẩn hóa lại (sum = 0, gross = 1). k = 1 cho đúng `weights`.
    """
    if k < 1:
        raise ValueError("k must be >= 1.")
    n = len(weights)
    i = np.arange(n)
    src = np.where(i >= offset, offset + ((i - offset) // k) * k, -1)
    w = weights.fillna(0.0).to_numpy(dtype=float)
    held = np.where((src >= 0)[:, None], w[np.maximum(src, 0)], 0.0)
    held_df = pd.DataFrame(held, index=weights.index, columns=weights.columns)
    return long_short_weights(held_df, eligible=eligible, transform="raw", min_names=min_names)


# ---------------------------------------------------------------------------
# 4. k tranche gối nhau
# ---------------------------------------------------------------------------

def overlap_weights(
    weights: pd.DataFrame,
    k: int,
    eligible: Optional[pd.DataFrame] = None,
    min_names: int = 2,
) -> pd.DataFrame:
    """Trung bình k trọng số mục tiêu gần nhất (mỗi ngày chỉ một tranche 1/k được tái cân bằng), rồi chuẩn hóa lại.

    k - 1 phiên đầu không có vị thế (chưa đủ k tranche). k = 1 cho đúng `weights`.
    """
    if k < 1:
        raise ValueError("k must be >= 1.")
    avg = weights.fillna(0.0).rolling(k, min_periods=k).mean()
    return long_short_weights(avg, eligible=eligible, transform="raw", min_names=min_names)

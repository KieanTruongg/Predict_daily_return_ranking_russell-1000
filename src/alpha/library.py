"""
src.alpha.library
=================
Alpha thủ công tính từ ma trận giá điều chỉnh (date x sid). Mọi alpha chỉ dùng dữ liệu tới hết ngày t.

Quy ước chỉ số: hàng t là phiên giao dịch t trên lịch NYSE của dự án; `shift(k)` lấy giá k phiên trước.

Quy tắc thang đo (L2, xem team_v2/02_huong_dan_va_quy_uoc.md)
-------------------------------------------------------------
Ma trận `adj_*` được điều chỉnh split **lùi**: mọi giá/khối lượng trước một split đều bị chia/nhân theo
hệ số của split đó, kể cả split xảy ra **sau** ngày t. Vì vậy:

- Tỷ số giữa hai mức giá (lợi suất, CLV, log-range, tương quan) không phụ thuộc split tương lai: an toàn.
- **Mức** giá hoặc khối lượng, hay chênh lệch theo đơn vị $ / cổ phiếu, phụ thuộc split tương lai: rò rỉ.
  Phải đổi về thang đo của ngày t bằng `pit_scale` trước khi so sánh giữa các mã.

Kiểm tra trên Development 2005–2023: chỉ xếp hạng theo mức `adj_close` đã cho Sharpe long–short 0,96,
còn theo mức giá thực tại t chỉ 0,19.

Cửa sổ trượt yêu cầu đủ quan sát (min_periods = window): thiếu một phiên sạch trong cửa sổ thì NaN,
khớp với nguyên tắc của `src.features.base.FeatureBase`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Thang đo point-in-time
# ---------------------------------------------------------------------------

def pit_price_scale(adj_close: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """Hệ số k[t] = close[t] / adj_close[t] đổi giá điều chỉnh về thang giá thực của ngày t.

    `adj[t-j] * k[t]` là giá của phiên t-j tính theo số cổ phiếu đang lưu hành tại t, tức là giá mà
    một người đứng ở ngày t nhìn thấy sau khi tự điều chỉnh các split đã xảy ra (không biết split tương lai).
    """
    a = adj_close.astype(float)
    c = close.reindex_like(a).astype(float)
    return (c / a).where((a > 0) & (c > 0))


def pit_volume_scale(adj_volume: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """Hệ số v[t] = volume[t] / adj_volume[t] đổi khối lượng điều chỉnh về thang cổ phiếu của ngày t."""
    a = adj_volume.astype(float)
    v = volume.reindex_like(a).astype(float)
    return (v / a).where((a > 0) & (v > 0))


def _safe_div(num: pd.DataFrame, den: pd.DataFrame) -> pd.DataFrame:
    return num / den.where(den != 0)


# ---------------------------------------------------------------------------
# A01–A02: reversal 5 ngày của giảng viên
# ---------------------------------------------------------------------------

def reversal_5d_teacher(adj_close: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """5_day_reversal theo ghi chú của giảng viên, tính trên giá **tại thang ngày t**.

        alpha_i = (price[i, -5] - price[i, -1]) / 5

    Trong cửa sổ 5 giá gần nhất kết thúc tại t: price[-1] = Close(t), price[-5] = Close(t-4).
    Đơn vị là USD (chênh lệch giá tuyệt đối), nên mức giá phải là giá biết được tại t:
        price[t-j] = adj_close[t-j] * close[t] / adj_close[t].
    Bản cũ dùng thẳng `adj_close` bị rò rỉ split tương lai (xem docstring module).
    """
    return (adj_close.shift(4) - adj_close) / 5.0 * pit_price_scale(adj_close, close)


def reversal_5d_return(adj_close: pd.DataFrame) -> pd.DataFrame:
    """Biến thể theo lợi suất của 5_day_reversal: -(Close(t) / Close(t-4) - 1).

    Cùng ý tưởng đảo chiều nhưng không phụ thuộc mức giá của cổ phiếu.
    """
    return -(adj_close / adj_close.shift(4) - 1.0)


# ---------------------------------------------------------------------------
# H06–H10: port từ docs/research/legacy_reference/my_work/alphas.py
# Thay đổi so với bản gốc: cửa sổ yêu cầu đủ quan sát; H10 đổi khối lượng về thang ngày t (L2).
# Đầu vào là ma trận điều chỉnh (adj_open/high/low/close/volume) đã làm sạch bằng bar quality.
# ---------------------------------------------------------------------------

def yang_zhang_var(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    window: int,
) -> pd.DataFrame:
    """Phương sai Yang–Zhang (bản giản lược theo nến ngày), trung bình trượt `window` phiên.

    var = mean(overnight^2) + k * mean(close-to-close^2) + (1 - k) * mean(Rogers–Satchell),
    k = 0.34 / (1.34 + (n + 1) / (n - 1)). Chỉ dùng log tỷ số giá nên không phụ thuộc thang đo.
    """
    log_ho = np.log(_safe_div(high, open_))
    log_lo = np.log(_safe_div(low, open_))
    log_co = np.log(_safe_div(close, open_))
    log_oc = np.log(_safe_div(open_, close.shift(1)))
    log_cc = np.log(_safe_div(close, close.shift(1)))
    rs = log_ho * (log_ho - log_co) + log_lo * (log_lo - log_co)
    k = 0.34 / (1.34 + (window + 1) / max(window - 1, 1))
    roll = dict(window=window, min_periods=window)
    return (
        (log_oc ** 2).rolling(**roll).mean()
        + k * (log_cc ** 2).rolling(**roll).mean()
        + (1.0 - k) * rs.rolling(**roll).mean()
    )


def alpha_vol_compression_yz(
    open_: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame
) -> pd.DataFrame:
    """H06: −σ_YZ(5) / σ_YZ(21). Điểm cao = biến động ngắn hạn nén lại so với 1 tháng."""
    var_s = yang_zhang_var(open_, high, low, close, window=5)
    var_l = yang_zhang_var(open_, high, low, close, window=21)
    return -_safe_div(np.sqrt(var_s.clip(lower=0)), np.sqrt(var_l.clip(lower=0)))


def alpha_rev_21d_volnorm(close: pd.DataFrame) -> pd.DataFrame:
    """H07: −(C[t]/C[t−21] − 1) / σ(r, 21). Đảo chiều 1 tháng đã chuẩn hóa theo biến động."""
    ret = close / close.shift(1) - 1.0
    mom = close / close.shift(21) - 1.0
    vol = ret.rolling(21, min_periods=21).std()
    return _safe_div(-mom, vol)


def alpha_mom_252_skip21_volnorm(close: pd.DataFrame) -> pd.DataFrame:
    """H08: (C[t−21]/C[t−252] − 1) / σ(r, 63). Momentum 12 tháng bỏ tháng gần nhất, chia biến động."""
    ret = close / close.shift(1) - 1.0
    mom = close.shift(21) / close.shift(252) - 1.0
    vol = ret.rolling(63, min_periods=63).std()
    return _safe_div(mom, vol)


def alpha_open_vol_corr10(open_: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """H09: −corr(Open, Volume, 10) (Kakushadze Alpha#6).

    Tương quan Pearson không đổi khi nhân cả chuỗi với một hằng số, nên dùng adj_open/adj_volume an toàn.
    """
    return -open_.rolling(10, min_periods=10).corr(volume)


def alpha_clv_pressure_delta9(
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    adj_volume: pd.DataFrame,
    volume: pd.DataFrame,
) -> pd.DataFrame:
    """H10: −Δ9(CLV × Volume) (Kakushadze Alpha#53), khối lượng tại thang cổ phiếu ngày t.

    CLV = ((C − L) − (H − C)) / (H − L) là tỷ số, an toàn. Khối lượng là **mức** nên phải đổi về thang
    của ngày t: V_pit[t−j] = adj_volume[t−j] × volume[t] / adj_volume[t] (bản gốc dùng thẳng mức volume).
    """
    clv = _safe_div((close - low) - (high - close), high - low)
    pressure = clv * adj_volume
    return -(pressure - pressure.shift(9)) * pit_volume_scale(adj_volume, volume)

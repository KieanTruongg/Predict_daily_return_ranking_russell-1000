"""
src.alpha.library
=================
Alpha thủ công tính từ ma trận giá điều chỉnh (date x sid). Mọi alpha chỉ dùng dữ liệu tới hết ngày t.

Quy ước chỉ số: hàng t là phiên giao dịch t trên lịch NYSE của dự án; `shift(k)` lấy giá k phiên trước.
"""

from __future__ import annotations

import pandas as pd


def reversal_5d_teacher(adj_close: pd.DataFrame) -> pd.DataFrame:
    """5_day_reversal theo ghi chú của giảng viên.

        alpha_i = (price[i, -5] - price[i, -1]) / 5

    Trong cửa sổ 5 giá gần nhất kết thúc tại t: price[-1] = Close(t), price[-5] = Close(t-4).
    Đây là chênh lệch giá tuyệt đối (đơn vị USD), nên cổ phiếu giá cao có |alpha| lớn hơn.
    """
    return (adj_close.shift(4) - adj_close) / 5.0


def reversal_5d_return(adj_close: pd.DataFrame) -> pd.DataFrame:
    """Biến thể theo lợi suất của 5_day_reversal: -(Close(t) / Close(t-4) - 1).

    Cùng ý tưởng đảo chiều nhưng không phụ thuộc mức giá của cổ phiếu.
    """
    return -(adj_close / adj_close.shift(4) - 1.0)

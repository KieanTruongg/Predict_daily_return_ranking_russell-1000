"""
src.models.walk_forward_v2
==========================
Panel và lịch walk-forward dùng chung cho các model v2 (script 41, 42, 43), chỉ trên Development.

Hai tập dòng khác nhau, theo quy tắc L3 (02_huong_dan_va_quy_uoc.md):

- **Dòng dự đoán (universe tại t):** strict_membership_mask[t] & valid_data_mask[t] & đủ 13 feature hữu
  hạn tại t. Không phụ thuộc phiên t+1, nên đây là tập mã được demean khi dựng alpha long–short.
- **Dòng huấn luyện:** các dòng dự đoán có nhãn t+1 hợp lệ, tức đúng các dòng của
  `baseline_dataset_v1.parquet` (script 17). Nhãn chỉ dùng để fit và chấm điểm, không để chọn mã.

Trước bản này, model v2 chỉ dự đoán trên dòng của `baseline_dataset_v1.parquet` nên universe của M03/M04 bị
lọc bằng thông tin t+1 (mục 3.4 của 01_phan_cong_v2).

Lịch walk-forward (giống script 41 bản đầu):
- Fold năm Y: train các phiên [01/07/2000, 31/12/(Y−1)] có phiên kế tiếp < 01/01/Y (purge nhãn rơi vào
  năm Y); dự đoán **mọi** phiên của năm Y. Dự đoán phiên cuối năm Y vẫn chỉ dùng model fit trên dữ liệu
  tới Y−1, nên không rò rỉ; nhãn của nó rơi vào năm Y+1 và đã bị purge khỏi train của fold Y+1.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.data.matrix_loader import load_dates_index, load_matrix
from src.utils.config import load_config

FEATURES_13: List[str] = [
    "ret_1d", "ret_5d", "ret_20d", "ret_60d", "mom_12m_skip_1m", "vol_realized_20d",
    "vol_realized_60d", "downside_deviation_20d", "amihud_illiq_20d", "volume_ratio_5_20",
    "log_dollar_volume_20d", "rsi_14d", "bollinger_pct_b_20d",
]
# 16 feature theo docs/specifications/features_v1.md: 13 feature trên + 3 feature dùng Open/High/Low (việc K3).
FEATURES_16: List[str] = [
    "ret_1d", "ret_5d", "ret_20d", "ret_60d", "mom_12m_skip_1m", "vol_realized_20d", "vol_realized_60d",
    "vol_parkinson_20d", "downside_deviation_20d", "amihud_illiq_20d", "volume_ratio_5_20",
    "log_dollar_volume_20d", "ret_intraday", "ret_overnight", "rsi_14d", "bollinger_pct_b_20d",
]
TRAIN_START = pd.Timestamp("2000-07-01")
FIRST_VAL_YEAR = 2005
LAST_VAL_YEAR = 2023


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def next_session_map() -> Dict[pd.Timestamp, pd.Timestamp]:
    """Phiên giao dịch kế tiếp của mỗi phiên trên lịch dự án."""
    cal = list(load_dates_index())
    return {cal[i]: cal[i + 1] for i in range(len(cal) - 1)}


def fold_sessions(
    sessions: pd.DatetimeIndex,
    next_of: Dict[pd.Timestamp, pd.Timestamp],
    year: int,
    train_start: pd.Timestamp = TRAIN_START,
) -> Tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    """(phiên train sau purge, mọi phiên dự đoán của năm `year`)."""
    val_start, val_end = pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31")
    train = sessions[(sessions >= train_start) & (sessions < val_start)]
    train = train[np.array([next_of.get(d, pd.Timestamp.max) < val_start for d in train], dtype=bool)]
    pred = sessions[(sessions >= val_start) & (sessions <= val_end)]
    return train, pred


def build_prediction_panel(
    features: Iterable[str] = FEATURES_13,
    baseline_file: Optional[Path] = None,
    dev_end: Optional[pd.Timestamp] = None,
    allow_unmatched_labels: bool = False,
) -> pd.DataFrame:
    """Bảng dài (date, canonical_sid, <features>, target_return, target_rank, has_label).

    Dòng = universe dự đoán tại t. target_* lấy từ baseline_dataset_v1 (NaN nếu không có nhãn).
    Báo lỗi nếu có dòng baseline nằm ngoài universe tại t (khi đó định nghĩa hai bên đã lệch nhau).
    `allow_unmatched_labels=True` dùng cho bộ feature rộng hơn bộ của baseline (ví dụ 16 feature): dòng
    baseline thiếu một trong các feature thêm vào nằm ngoài universe nên không được dùng để train; số dòng
    này được in ra thay vì báo lỗi.
    """
    features = list(features)
    root = _project_root()
    data_dir = root / "data" / "processed"
    baseline_file = baseline_file or data_dir / "baseline_dataset_v1.parquet"
    dev_end = dev_end or pd.Timestamp(load_config().dev_end_date)

    strict = load_matrix("strict_membership_mask", dev_only=True)
    valid = load_matrix("valid_data_mask", dev_only=True).reindex_like(strict)
    ok = (strict.to_numpy() == True) & (valid.to_numpy() == True)  # noqa: E712 (ô NaN -> False)
    dates, sids = strict.index, strict.columns
    arrays = {}
    for name in features:
        f = load_matrix(name, dev_only=True, matrices_dir=data_dir / "features")
        if not (f.index.equals(dates) and f.columns.equals(sids)):
            f = f.reindex(index=dates, columns=sids)
        arr = f.to_numpy(dtype=np.float64)
        ok &= np.isfinite(arr)
        arrays[name] = arr
    rows, cols = np.nonzero(ok)
    panel = pd.DataFrame({"date": dates[rows], "canonical_sid": sids[cols].to_numpy()})
    for name in features:
        panel[name] = arrays[name][rows, cols]
    del arrays
    if panel["date"].max() > dev_end:
        raise RuntimeError("Panel chứa ngày sau Development: dừng (OOS đóng băng).")

    labels = pd.read_parquet(baseline_file, columns=["date", "canonical_sid", "target_return", "target_rank"])
    labels["date"] = pd.to_datetime(labels["date"])
    panel = panel.merge(labels, on=["date", "canonical_sid"], how="left", validate="one_to_one")
    panel["has_label"] = panel["target_rank"].notna()
    n_matched = int(panel["has_label"].sum())
    if n_matched != len(labels) and allow_unmatched_labels:
        print(f"[walk_forward_v2] {len(labels) - n_matched:,} dòng baseline thiếu feature trong {len(features)} "
              "feature nên nằm ngoài universe dự đoán; không dùng để train.", flush=True)
    elif n_matched != len(labels):
        raise RuntimeError(
            f"{len(labels) - n_matched:,} dòng baseline nằm ngoài universe dự đoán tại t: kiểm tra lại mask/feature."
        )
    return panel.sort_values(["date", "canonical_sid"], kind="mergesort").reset_index(drop=True)


def daily_rank_features(panel: pd.DataFrame, features: Iterable[str]) -> pd.DataFrame:
    """rank_pct theo ngày − 0,5 trên universe tại t (quy tắc L6); NaN -> 0."""
    features = list(features)
    ranked = panel.groupby("date", sort=False)[features].rank(pct=True) - 0.5
    return ranked.fillna(0.0).astype(np.float64)

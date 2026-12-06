"""
Script 41: Walk-forward mở rộng theo năm (validation 2005–2023), chỉ Development
==============================================================================
Mục tiêu: có chuỗi prediction ngoài mẫu (out-of-fold) dài hơn 5 năm 2019–2023 để đánh giá PnL long–short
close-to-close đáng tin cậy hơn (feedback v1). Không đọc dữ liệu sau 2023-12-29.

Thiết kế (khai báo trước khi xem kết quả):
- Expanding window: fold Y train trên [2000-07-01, 31/12/(Y-1)], validate trên năm Y, với Y = 2005..2023.
- Purge giống script 20: bỏ phiên train có T+1 >= 01/01/Y; bỏ phiên validation có T+1 > 31/12/Y.
- Mô hình và siêu tham số giữ nguyên như nhóm đã chốt trên Development:
    Ridge(alpha=1.0) + StandardScaler fit trên train của từng fold (float64, như script 21)
    HistGradientBoostingRegressor(max_leaf_nodes=7, ...) (float32, như script 24)
  Lưu ý: hai siêu tham số này được chọn bằng validation 2019–2023, nên phần 2019–2023 không hoàn toàn
  "chưa từng thấy" đối với lựa chọn siêu tham số; phần 2005–2018 thì chưa từng được dùng để chọn.
- Kiểm tra tái lập: với 2019–2023, score phải trùng với val_predictions_walk_forward_ridge_alpha1.0.parquet
  (script 21) và cột score_leaf_7 của val_predictions_gbdt_leaf_grid.parquet (script 24).

Đầu ra: data/processed/val_predictions_wf_extended_2005_2023.parquet
    columns: date, canonical_sid, val_year, ridge_score, gbdt7_score, target_return, target_rank

Chạy:  python scripts/01_pipeline/41_walk_forward_extended_dev.py [--first-val-year 2005]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.data.matrix_loader import load_dates_index
from src.utils.config import load_config

DATA_DIR = PROJECT_ROOT / "data" / "processed"
DATASET_FILE = DATA_DIR / "baseline_dataset_v1.parquet"
OUTPUT_FILE = DATA_DIR / "val_predictions_wf_extended_2005_2023.parquet"
REF_RIDGE = DATA_DIR / "val_predictions_walk_forward_ridge_alpha1.0.parquet"
REF_GBDT = DATA_DIR / "val_predictions_gbdt_leaf_grid.parquet"

FEATURES = [
    "ret_1d", "ret_5d", "ret_20d", "ret_60d", "mom_12m_skip_1m", "vol_realized_20d",
    "vol_realized_60d", "downside_deviation_20d", "amihud_illiq_20d", "volume_ratio_5_20",
    "log_dollar_volume_20d", "rsi_14d", "bollinger_pct_b_20d",
]
TARGET_RANK = "target_rank"
TARGET_RETURN = "target_return"
TRAIN_START = pd.Timestamp("2000-07-01")
LAST_VAL_YEAR = 2023
GBDT_PARAMS = dict(loss="squared_error", max_iter=100, learning_rate=0.05, min_samples_leaf=100,
                   early_stopping=False, random_state=42, max_leaf_nodes=7)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fold_sessions(sessions: pd.DatetimeIndex, next_of: dict, year: int):
    """Phiên train/validation sau purge cho fold validate năm `year`."""
    val_start, val_end = pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31")
    train = sessions[(sessions >= TRAIN_START) & (sessions < val_start)]
    train = train[[next_of.get(d, pd.Timestamp.max) < val_start for d in train]]
    val = sessions[(sessions >= val_start) & (sessions <= val_end)]
    val = val[[next_of.get(d, pd.Timestamp.max) <= val_end for d in val]]
    return train, val


def check_parity(out: pd.DataFrame) -> None:
    """So với prediction 2019–2023 của script 21 (Ridge) và 24 (GBDT 7 lá)."""
    for path, ref_col, our_col in ((REF_RIDGE, "ridge_score", "ridge_score"), (REF_GBDT, "score_leaf_7", "gbdt7_score")):
        if not path.exists():
            log(f"  [Parity] Bỏ qua {path.name}: chưa có file tham chiếu.")
            continue
        ref = pd.read_parquet(path, columns=["date", "canonical_sid", ref_col]).rename(columns={ref_col: "ref"})
        ref["date"] = pd.to_datetime(ref["date"])
        m = ref.merge(out[["date", "canonical_sid", our_col]], on=["date", "canonical_sid"], how="left")
        missing = int(m[our_col].isna().sum())
        diff = float(np.abs(m["ref"] - m[our_col]).max())
        log(f"  [Parity] {our_col} vs {path.name}: {len(ref):,} dòng, thiếu {missing}, max |diff| = {diff:.3e}")
        if missing or diff > 1e-6:
            raise RuntimeError(f"Không tái lập được {path.name}: kiểm tra lại cấu hình fold/mô hình.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first-val-year", type=int, default=2005)
    args = ap.parse_args()
    dev_end = pd.Timestamp(load_config().dev_end_date)
    t0 = time.time()

    df = pd.read_parquet(DATASET_FILE, columns=["date", "canonical_sid", TARGET_RANK, TARGET_RETURN] + FEATURES)
    df["date"] = pd.to_datetime(df["date"])
    if df["date"].max() > dev_end:
        raise RuntimeError("Dataset chứa ngày sau Development: dừng (OOS đóng băng).")
    log(f"Dataset: {len(df):,} dòng, {df['date'].nunique()} phiên.")

    calendar = list(load_dates_index())
    next_of = {calendar[i]: calendar[i + 1] for i in range(len(calendar) - 1)}
    sessions = pd.DatetimeIndex(sorted(df["date"].unique()))

    parts = []
    for year in range(args.first_val_year, LAST_VAL_YEAR + 1):
        tr_days, vl_days = fold_sessions(sessions, next_of, year)
        tr = df[df["date"].isin(tr_days)]
        vl = df[df["date"].isin(vl_days)]
        tf = time.time()
        ridge = Pipeline([("scaler", StandardScaler(with_mean=True, with_std=True)),
                          ("ridge", Ridge(alpha=1.0, fit_intercept=True, copy_X=False))])
        ridge.fit(tr[FEATURES].to_numpy(dtype=np.float64), tr[TARGET_RANK].to_numpy(dtype=np.float64))
        gbdt = HistGradientBoostingRegressor(**GBDT_PARAMS)
        gbdt.fit(tr[FEATURES].to_numpy(dtype=np.float32), tr[TARGET_RANK].to_numpy(dtype=np.float32))
        part = vl[["date", "canonical_sid", TARGET_RETURN, TARGET_RANK]].copy()
        part["val_year"] = year
        part["ridge_score"] = ridge.predict(vl[FEATURES].to_numpy(dtype=np.float64))
        part["gbdt7_score"] = gbdt.predict(vl[FEATURES].to_numpy(dtype=np.float32))
        parts.append(part)
        log(f"  Fold {year}: train {len(tr):,} dòng ({tr_days.min().date()}..{tr_days.max().date()}), "
            f"val {len(vl):,} dòng / {len(vl_days)} phiên, {time.time() - tf:.1f}s")

    out = pd.concat(parts, ignore_index=True)
    assert out["date"].max() <= dev_end
    check_parity(out)
    out.to_parquet(OUTPUT_FILE, index=False)
    log(f"Đã lưu {len(out):,} dòng -> {OUTPUT_FILE.relative_to(PROJECT_ROOT)} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()

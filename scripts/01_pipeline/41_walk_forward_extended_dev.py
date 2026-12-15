"""
Script 41: Walk-forward mở rộng theo năm (validation 2005–2023), chỉ Development
==============================================================================
Mục tiêu: có chuỗi prediction ngoài mẫu (out-of-fold) dài hơn 5 năm 2019–2023 để đánh giá PnL long–short
close-to-close đáng tin cậy hơn (feedback v1). Không đọc dữ liệu sau 2023-12-29.

Thiết kế (khai báo trước khi xem kết quả):
- Expanding window: fold Y train trên [2000-07-01, 31/12/(Y-1)], dự đoán năm Y, với Y = 2005..2023.
- Purge: bỏ phiên train có T+1 >= 01/01/Y.
- Huấn luyện trên dòng có nhãn t+1 (đúng các dòng của baseline_dataset_v1.parquet); dự đoán trên **universe
  tại t** = strict_membership & valid_data & đủ 13 feature, kể cả mã không có nhãn t+1 và phiên cuối năm
  (sửa mục 3.4 của 01_phan_cong_v2; xem src/models/walk_forward_v2.py).
- Mô hình và siêu tham số giữ nguyên như nhóm đã chốt trên Development:
    Ridge(alpha=1.0) + StandardScaler fit trên train của từng fold (float64, như script 21)
    HistGradientBoostingRegressor(max_leaf_nodes=7, ...) (float32, như script 24)
  Lưu ý (L5): hai siêu tham số này được chọn bằng validation 2019–2023, nên phần 2019–2023 không hoàn toàn
  "chưa từng thấy" đối với lựa chọn siêu tham số; phần 2005–2018 thì chưa từng được dùng để chọn.
- Kiểm tra tái lập: với các dòng 2019–2023 có trong file của script 21/24, score phải trùng tuyệt đối với
  val_predictions_walk_forward_ridge_alpha1.0.parquet và cột score_leaf_7 của val_predictions_gbdt_leaf_grid.parquet.

Đầu ra: data/processed/val_predictions_wf_extended_2005_2023.parquet   (--feature-set 13, mặc định; M03/M04)
        data/processed/val_predictions_wf_extended16_2005_2023.parquet (--feature-set 16; M07/M08, việc K3)
    columns: date, canonical_sid, val_year, has_label, ridge_score, gbdt7_score, target_return, target_rank
Bản 16 feature dùng đúng lịch, mô hình và siêu tham số như bản 13 feature; universe dự đoán đòi đủ 16 feature,
nên dòng baseline thiếu feature OHLC không được dùng để train (số dòng được in ra). Chỉ chạy sau khi K3 nghiệm
thu 3 feature OHLC trên bản data đang dùng.

Chạy:  python scripts/01_pipeline/41_walk_forward_extended_dev.py [--first-val-year 2005] [--feature-set 16]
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

from src.models.walk_forward_v2 import (
    FEATURES_13,
    FEATURES_16,
    FIRST_VAL_YEAR,
    LAST_VAL_YEAR,
    build_prediction_panel,
    fold_sessions,
    next_session_map,
)
from src.utils.config import load_config

DATA_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUT_FILE = DATA_DIR / "val_predictions_wf_extended_2005_2023.parquet"
OUTPUT_FILE_16 = DATA_DIR / "val_predictions_wf_extended16_2005_2023.parquet"
REF_RIDGE = DATA_DIR / "val_predictions_walk_forward_ridge_alpha1.0.parquet"
REF_GBDT = DATA_DIR / "val_predictions_gbdt_leaf_grid.parquet"

TARGET_RANK = "target_rank"
GBDT_PARAMS = dict(loss="squared_error", max_iter=100, learning_rate=0.05, min_samples_leaf=100,
                   early_stopping=False, random_state=42, max_leaf_nodes=7)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def check_parity(out: pd.DataFrame) -> None:
    """So với prediction 2019–2023 của script 21 (Ridge) và 24 (GBDT 7 lá)."""
    for path, ref_col, our_col in ((REF_RIDGE, "ridge_score", "ridge_score"), (REF_GBDT, "score_leaf_7", "gbdt7_score")):
        if not path.exists():
            log(f"  [Parity] Bỏ qua {path.name}: chưa có file tham chiếu.")
            continue
        baseline = DATA_DIR / "baseline_dataset_v1.parquet"
        if path.stat().st_mtime < baseline.stat().st_mtime:
            log(f"  [Parity] Bỏ qua {path.name}: file tham chiếu cũ hơn baseline_dataset_v1 (data đã đổi phiên bản). "
                "Chạy lại script 21 và 23→24 trên data mới nếu muốn kiểm tra trùng khớp.")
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
    ap.add_argument("--first-val-year", type=int, default=FIRST_VAL_YEAR)
    ap.add_argument("--feature-set", type=int, choices=(13, 16), default=13)
    args = ap.parse_args()
    FEATURES = FEATURES_16 if args.feature_set == 16 else FEATURES_13
    output_file = OUTPUT_FILE_16 if args.feature_set == 16 else OUTPUT_FILE
    dev_end = pd.Timestamp(load_config().dev_end_date)
    t0 = time.time()

    df = build_prediction_panel(FEATURES, allow_unmatched_labels=args.feature_set == 16)
    log(f"Panel dự đoán: {len(df):,} dòng ({int(df['has_label'].sum()):,} có nhãn t+1), "
        f"{df['date'].nunique()} phiên ({time.time() - t0:.0f}s).")

    next_of = next_session_map()
    sessions = pd.DatetimeIndex(sorted(df["date"].unique()))

    parts = []
    for year in range(args.first_val_year, LAST_VAL_YEAR + 1):
        tr_days, pr_days = fold_sessions(sessions, next_of, year)
        tr = df[df["date"].isin(tr_days) & df["has_label"]]
        pr = df[df["date"].isin(pr_days)]
        tf = time.time()
        ridge = Pipeline([("scaler", StandardScaler(with_mean=True, with_std=True)),
                          ("ridge", Ridge(alpha=1.0, fit_intercept=True, copy_X=False))])
        ridge.fit(tr[FEATURES].to_numpy(dtype=np.float64), tr[TARGET_RANK].to_numpy(dtype=np.float64))
        gbdt = HistGradientBoostingRegressor(**GBDT_PARAMS)
        gbdt.fit(tr[FEATURES].to_numpy(dtype=np.float32), tr[TARGET_RANK].to_numpy(dtype=np.float32))
        part = pr[["date", "canonical_sid", "has_label", "target_return", TARGET_RANK]].copy()
        part["val_year"] = year
        part["ridge_score"] = ridge.predict(pr[FEATURES].to_numpy(dtype=np.float64))
        part["gbdt7_score"] = gbdt.predict(pr[FEATURES].to_numpy(dtype=np.float32))
        parts.append(part)
        log(f"  Fold {year}: train {len(tr):,} dòng ({tr_days.min().date()}..{tr_days.max().date()}), "
            f"dự đoán {len(pr):,} dòng / {len(pr_days)} phiên ({int((~pr['has_label']).sum())} dòng không nhãn), "
            f"{time.time() - tf:.1f}s")

    out = pd.concat(parts, ignore_index=True)
    assert out["date"].max() <= dev_end
    if args.feature_set == 13:
        check_parity(out)  # chỉ bản 13 feature có file tham chiếu của v1
    out.to_parquet(output_file, index=False)
    log(f"Đã lưu {len(out):,} dòng -> {output_file.relative_to(PROJECT_ROOT)} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()

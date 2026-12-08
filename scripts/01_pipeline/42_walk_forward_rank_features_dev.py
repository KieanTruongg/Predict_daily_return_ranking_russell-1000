"""
Script 42: Ridge trên feature rank theo ngày, walk-forward 2005–2023 (chỉ Development)
====================================================================================
Câu hỏi: Ridge của script 41 chuẩn hóa feature bằng StandardScaler fit trên toàn bộ train (mọi ngày gộp
lại), nên mức chung của thị trường theo thời gian (vd. biến động cả thị trường tăng) lọt vào feature,
trong khi target là rank cắt ngang theo ngày. Đổi feature sang rank cắt ngang theo ngày có cải thiện
PnL long–short không?

Thiết kế (khai báo trước khi xem kết quả):
- Cùng 13 feature, cùng target_rank, cùng fold expanding theo năm 2005..2023 và purge như script 41.
- Feature: x_rank[i,t] = rank_pct(x[:,t])[i] - 0.5 trên các mã có trong dataset ngày t; NaN -> 0 (trung vị).
  Rank chỉ dùng dữ liệu cùng ngày t nên không cần fit trên train.
- Mô hình: Ridge(alpha=1.0, fit_intercept=True), không scaler (feature đã cùng thang [-0.5, 0.5]).
- Không tinh chỉnh siêu tham số. So sánh với M03_ridge_wf_ext (script 41) qua script 40.

Đầu ra: data/processed/val_predictions_wf_rankfeat_2005_2023.parquet
    columns: date, canonical_sid, val_year, ridge_rank_score, target_return, target_rank

Chạy:  python scripts/01_pipeline/42_walk_forward_rank_features_dev.py [--first-val-year 2005]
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
from sklearn.linear_model import Ridge

from src.data.matrix_loader import load_dates_index
from src.utils.config import load_config

DATA_DIR = PROJECT_ROOT / "data" / "processed"
DATASET_FILE = DATA_DIR / "baseline_dataset_v1.parquet"
OUTPUT_FILE = DATA_DIR / "val_predictions_wf_rankfeat_2005_2023.parquet"

FEATURES = [
    "ret_1d", "ret_5d", "ret_20d", "ret_60d", "mom_12m_skip_1m", "vol_realized_20d",
    "vol_realized_60d", "downside_deviation_20d", "amihud_illiq_20d", "volume_ratio_5_20",
    "log_dollar_volume_20d", "rsi_14d", "bollinger_pct_b_20d",
]
TARGET_RANK = "target_rank"
TARGET_RETURN = "target_return"
TRAIN_START = pd.Timestamp("2000-07-01")
LAST_VAL_YEAR = 2023


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fold_sessions(sessions: pd.DatetimeIndex, next_of: dict, year: int):
    """Giống hệt script 41: phiên train/validation sau purge cho fold validate năm `year`."""
    val_start, val_end = pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31")
    train = sessions[(sessions >= TRAIN_START) & (sessions < val_start)]
    train = train[[next_of.get(d, pd.Timestamp.max) < val_start for d in train]]
    val = sessions[(sessions >= val_start) & (sessions <= val_end)]
    val = val[[next_of.get(d, pd.Timestamp.max) <= val_end for d in val]]
    return train, val


def daily_rank_features(df: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """rank_pct theo ngày - 0.5, NaN -> 0. Chỉ dùng các dòng cùng ngày."""
    ranked = df.groupby("date", sort=False)[features].rank(pct=True) - 0.5
    return ranked.fillna(0.0).astype(np.float64)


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

    df[FEATURES] = daily_rank_features(df, FEATURES)
    log(f"Đã rank feature theo ngày ({time.time() - t0:.0f}s).")

    calendar = list(load_dates_index())
    next_of = {calendar[i]: calendar[i + 1] for i in range(len(calendar) - 1)}
    sessions = pd.DatetimeIndex(sorted(df["date"].unique()))

    parts, coefs = [], []
    for year in range(args.first_val_year, LAST_VAL_YEAR + 1):
        tr_days, vl_days = fold_sessions(sessions, next_of, year)
        tr = df[df["date"].isin(tr_days)]
        vl = df[df["date"].isin(vl_days)]
        ridge = Ridge(alpha=1.0, fit_intercept=True)
        ridge.fit(tr[FEATURES].to_numpy(), tr[TARGET_RANK].to_numpy(dtype=np.float64))
        part = vl[["date", "canonical_sid", TARGET_RETURN, TARGET_RANK]].copy()
        part["val_year"] = year
        part["ridge_rank_score"] = ridge.predict(vl[FEATURES].to_numpy())
        parts.append(part)
        coefs.append(pd.Series(ridge.coef_, index=FEATURES, name=year))
        log(f"  Fold {year}: train {len(tr):,} dòng ({tr_days.min().date()}..{tr_days.max().date()}), "
            f"val {len(vl):,} dòng / {len(vl_days)} phiên")

    out = pd.concat(parts, ignore_index=True)
    assert out["date"].max() <= dev_end
    out.to_parquet(OUTPUT_FILE, index=False)
    coef = pd.DataFrame(coefs)
    coef_file = PROJECT_ROOT / "outputs" / "reports" / "long_short_dev" / "ridge_rankfeat_coefficients.csv"
    coef_file.parent.mkdir(parents=True, exist_ok=True)
    coef.to_csv(coef_file, index_label="val_year")
    log("Hệ số Ridge (fold cuối):\n" + coef.iloc[-1].round(4).to_string())
    log(f"Đã lưu {len(out):,} dòng -> {OUTPUT_FILE.relative_to(PROJECT_ROOT)} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()

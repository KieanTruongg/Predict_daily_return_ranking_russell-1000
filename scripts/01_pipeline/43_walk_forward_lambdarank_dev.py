"""
Script 43: LightGBM LambdaRank, walk-forward theo năm 2005–2023 (chỉ Development) — việc D3
==========================================================================================
Câu hỏi: Ridge/GBDT của v1 học hồi quy điểm (pointwise) trên target_rank. Một mô hình học xếp hạng theo
từng ngày (listwise, LambdaRank) có cho alpha long–short tốt hơn không?

Thiết kế (khai báo trước khi xem kết quả; không tinh chỉnh):
- Lịch: giống script 41 (src/models/walk_forward_v2.py). Fold Y train [01/07/2000, 31/12/(Y−1)] có purge,
  dự đoán mọi phiên năm Y trên universe tại t (strict & valid_data & đủ 13 feature).
- Feature: 13 feature của v1, rank theo ngày − 0,5 trên universe tại t (như M05 của script 42). LambdaRank
  học thứ tự trong từng ngày nên đưa feature về cùng thang cắt ngang.
- Nhãn: decile của target_return trong ngày, 0..9 (bậc 9 = lợi suất t+1 cao nhất), chỉ trên dòng có nhãn.
- Query = một ngày giao dịch.
- Tham số lấy nguyên từ docs/research/legacy_reference/new_work/lambdamart.py:
    objective=lambdarank, label_gain=0..9, n_estimators=300, learning_rate=0.05, num_leaves=15, max_depth=4,
    min_child_samples=200, subsample=0.8 (subsample_freq=1), colsample_bytree=0.8, reg_alpha=1, reg_lambda=10,
    random_state=42.
  Khác bản cũ: không early stopping (bỏ một bậc tự do), không lấy mẫu ngày, không thêm feature regime.
- Hạn chế đã biết: NDCG với lambdarank_truncation_level mặc định (30) tập trung vào đầu danh sách, nên chân
  short được học yếu hơn chân long. Ghi nhận, không chỉnh sau khi xem kết quả.

Đầu ra: data/processed/val_predictions_wf_lambdarank_2005_2023.parquet
    columns: date, canonical_sid, val_year, has_label, lambdarank_score, target_return, target_rank

Chạy:  python scripts/01_pipeline/43_walk_forward_lambdarank_dev.py [--first-val-year 2005] [--n-estimators 300]
       python scripts/01_pipeline/43_walk_forward_lambdarank_dev.py --selftest   (dữ liệu giả, ~5 giây)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

DATA_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUT_FILE = DATA_DIR / "val_predictions_wf_lambdarank_2005_2023.parquet"
LGBM_PARAMS = dict(
    objective="lambdarank",
    label_gain=list(range(10)),
    n_estimators=300,
    learning_rate=0.05,
    num_leaves=15,
    max_depth=4,
    min_child_samples=200,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.8,
    reg_alpha=1.0,
    reg_lambda=10.0,
    random_state=42,
    n_jobs=-1,
    verbosity=-1,
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def decile_grades(df: pd.DataFrame) -> pd.Series:
    """Decile 0..9 của target_return trong từng ngày (chỉ dòng có nhãn)."""
    pct = df.groupby("date", sort=False)["target_return"].rank(pct=True, method="average")
    return (pct * 10.0).clip(upper=9.999).floordiv(1).astype(np.int32)


def fit_predict_fold(train: pd.DataFrame, pred: pd.DataFrame, features: list, params: dict) -> np.ndarray:
    import lightgbm as lgb

    train = train.sort_values(["date", "canonical_sid"], kind="mergesort")
    groups = train.groupby("date", sort=False).size().to_numpy()
    model = lgb.LGBMRanker(**params)
    model.fit(train[features].to_numpy(np.float32), decile_grades(train).to_numpy(), group=groups)
    return model.predict(pred[features].to_numpy(np.float32))


def selftest() -> None:
    """Dữ liệu giả có tín hiệu: score dự đoán phải có Rank IC dương với lợi suất ngoài mẫu."""
    from src.models.walk_forward_v2 import daily_rank_features

    rng = np.random.default_rng(0)
    dates = pd.bdate_range("2010-01-04", periods=120)
    rows = []
    for d in dates:
        x = rng.normal(size=(200, 3))
        r = 0.02 * x[:, 0] - 0.01 * x[:, 1] + rng.normal(scale=0.02, size=200)
        rows.append(pd.DataFrame({"date": d, "canonical_sid": [f"s{i}" for i in range(200)],
                                  "f0": x[:, 0], "f1": x[:, 1], "f2": x[:, 2], "target_return": r}))
    df = pd.concat(rows, ignore_index=True)
    feats = ["f0", "f1", "f2"]
    df[feats] = daily_rank_features(df, feats)
    tr, te = df[df["date"] < dates[80]], df[df["date"] >= dates[80]].copy()
    te["score"] = fit_predict_fold(tr, te, feats, {**LGBM_PARAMS, "n_estimators": 50, "min_child_samples": 20})
    ic = te.groupby("date").apply(lambda g: g["score"].corr(g["target_return"], method="spearman"))
    assert ic.mean() > 0.2, f"Selftest thất bại: IC = {ic.mean():.3f}"
    print(f"Selftest OK: Rank IC ngoài mẫu trung bình = {ic.mean():.3f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--first-val-year", type=int, default=None)
    ap.add_argument("--n-estimators", type=int, default=LGBM_PARAMS["n_estimators"])
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return

    from src.models.walk_forward_v2 import (
        FEATURES_13, FIRST_VAL_YEAR, LAST_VAL_YEAR, build_prediction_panel, daily_rank_features, fold_sessions,
        next_session_map,
    )
    from src.utils.config import load_config

    params = {**LGBM_PARAMS, "n_estimators": args.n_estimators}
    first_year = args.first_val_year or FIRST_VAL_YEAR
    dev_end = pd.Timestamp(load_config().dev_end_date)
    t0 = time.time()

    df = build_prediction_panel(FEATURES_13)
    df[FEATURES_13] = daily_rank_features(df, FEATURES_13)
    log(f"Panel dự đoán: {len(df):,} dòng ({int(df['has_label'].sum()):,} có nhãn), feature đã rank theo ngày "
        f"({time.time() - t0:.0f}s).")

    next_of = next_session_map()
    sessions = pd.DatetimeIndex(sorted(df["date"].unique()))
    parts = []
    for year in range(first_year, LAST_VAL_YEAR + 1):
        tf = time.time()
        tr_days, pr_days = fold_sessions(sessions, next_of, year)
        tr = df[df["date"].isin(tr_days) & df["has_label"]]
        pr = df[df["date"].isin(pr_days)]
        part = pr[["date", "canonical_sid", "has_label", "target_return", "target_rank"]].copy()
        part["val_year"] = year
        part["lambdarank_score"] = fit_predict_fold(tr, pr, FEATURES_13, params)
        parts.append(part)
        log(f"  Fold {year}: train {len(tr):,} dòng / {len(tr_days)} ngày, dự đoán {len(pr):,} dòng, "
            f"{time.time() - tf:.0f}s")

    out = pd.concat(parts, ignore_index=True)
    if out["date"].max() > dev_end:
        raise RuntimeError("Có dự đoán sau Development: dừng (OOS đóng băng).")
    out.to_parquet(OUTPUT_FILE, index=False)
    stamp = PROJECT_ROOT / "outputs" / "reports" / "long_short_dev" / "lambdarank_run_stamp.json"
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(json.dumps({"params": params, "first_val_year": first_year, "rows": len(out),
                                 "elapsed_sec": round(time.time() - t0, 1)}, indent=2, default=str))
    log(f"Đã lưu {len(out):,} dòng -> {OUTPUT_FILE.relative_to(PROJECT_ROOT)} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()

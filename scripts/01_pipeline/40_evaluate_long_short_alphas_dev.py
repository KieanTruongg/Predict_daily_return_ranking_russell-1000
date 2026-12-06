"""
Script 40: Đánh giá alpha long–short cân bằng theo PnL close-to-close (chỉ Development)
=====================================================================================
Thực hiện feedback v1 của giảng viên:
  (1) Tạo long–short balanced alpha từ prediction/score: a = s - mean(s), w = a / sum|a|.
  (2) Tính gross PnL close-to-close: PnL[t+1] = sum_i w[i,t] * r[i,t+1], r = C[t+1]/C[t] - 1.
      ann_return = 252 * mean(PnL), Sharpe = sqrt(252) * mean / std. Chưa tính phí; không phải lệnh
      khớp tại Close t.
  (3) Không mở OOS: mọi ma trận nạp bằng dev_only=True; daily_pnl() chặn mọi lợi suất sau 2023-12-29.

Universe tại ngày t (chỉ dùng thông tin tới hết t):
    strict_membership_mask[t] & valid_data_mask[t] & score hữu hạn.
Không dùng valid_label_mask để chọn universe (mask này phụ thuộc phiên t+1).

Lợi suất r[t+1]: target_next_return.parquet (đã loại nến lỗi, spin-off, phiên không liên tiếp). Script
đối chiếu nó với adj_close[t+1]/adj_close[t]-1 trước khi dùng.

Alpha được khai báo trước (không chọn lại sau khi xem kết quả):
    A01_reversal_5d_teacher   (C[t-4] - C[t]) / 5           ghi chú gốc của giảng viên
    A02_reversal_5d_return    -(C[t]/C[t-4] - 1)             biến thể không phụ thuộc mức giá
    M01_ridge_wf              score Ridge(alpha=1) walk-forward 2019–2023 (script 21)
    M02_gbdt7_wf              score GBDT 7 lá walk-forward 2019–2023 (script 24, cấu hình đã chọn trên dev)
    M03_ridge_wf_ext / M04_gbdt7_wf_ext   cùng mô hình, walk-forward theo năm 2005–2023 (script 41)
Mỗi alpha chạy transform "raw" (chính, đúng công thức) và "rank" (độ nhạy, rank theo ngày trước khi demean).

Đầu ra: outputs/reports/long_short_dev/
    summary.csv           1 dòng / (alpha, transform, cửa sổ)
    by_year.csv           thống kê theo năm của ngày thực hiện
    daily_pnl.parquet     chuỗi PnL ngày của mọi alpha
    pnl_correlation.csv            tương quan PnL ngày giữa các alpha (cửa sổ 2019–2023)
    pnl_correlation_2005_2023.csv  như trên, cửa sổ 2005–2023 (dùng cho quy tắc chọn alpha)
    run_stamp.json        tham số chạy và kết quả đối chiếu dữ liệu

Chạy từ thư mục gốc repo:
    python scripts/01_pipeline/40_evaluate_long_short_alphas_dev.py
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

from src.alpha import long_short_weights, reversal_5d_return, reversal_5d_teacher, turnover
from src.data.matrix_loader import load_matrix
from src.evaluation import (
    block_bootstrap_ci,
    daily_pnl,
    daily_rank_ic,
    forward_returns_from_close,
    summarize_by_year,
    summarize_pnl,
)
from src.utils.config import load_config

DATA_DIR = PROJECT_ROOT / "data" / "processed"
OUT_DIR = PROJECT_ROOT / "outputs" / "reports" / "long_short_dev"
MODEL_PRED_FILES = {
    "M01_ridge_wf": (DATA_DIR / "val_predictions_walk_forward_ridge_alpha1.0.parquet", "ridge_score"),
    # GBDT 7 lá: cấu hình nhóm đã chọn trên Development (script 24) và đã refit cho OOS (script 25).
    "M02_gbdt7_wf": (DATA_DIR / "val_predictions_gbdt_leaf_grid.parquet", "score_leaf_7"),
    # Walk-forward mở rộng theo năm 2005–2023 (script 41); trùng tuyệt đối M01/M02 trên 2019–2023.
    "M03_ridge_wf_ext": (DATA_DIR / "val_predictions_wf_extended_2005_2023.parquet", "ridge_score"),
    "M04_gbdt7_wf_ext": (DATA_DIR / "val_predictions_wf_extended_2005_2023.parquet", "gbdt7_score"),
}
TRANSFORMS = ("raw", "rank")
WINDOWS = {
    "dev_2000_2023": ("2000-07-01", "2023-12-29"),
    "wf_2005_2023": ("2005-01-01", "2023-12-29"),
    "wf_2019_2023": ("2019-01-01", "2023-12-29"),
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def check_returns(target: pd.DataFrame, adj_close: pd.DataFrame) -> dict:
    """Đối chiếu target_next_return với adj_close[t+1]/adj_close[t]-1 trên các ô cùng hữu hạn."""
    ref = forward_returns_from_close(adj_close).reindex_like(target)
    both = np.isfinite(target.to_numpy()) & np.isfinite(ref.to_numpy())
    diff = np.abs(target.to_numpy()[both] - ref.to_numpy()[both])
    only_target = np.isfinite(target.to_numpy()) & ~np.isfinite(ref.to_numpy())
    return {
        "cells_compared": int(both.sum()),
        "max_abs_diff": float(diff.max()) if diff.size else float("nan"),
        "cells_diff_gt_1e-9": int((diff > 1e-9).sum()),
        "cells_target_without_close_ratio": int(only_target.sum()),
    }


def load_model_scores(index: pd.DatetimeIndex, columns: pd.Index, dev_end: pd.Timestamp) -> dict:
    scores = {}
    for name, (path, col) in MODEL_PRED_FILES.items():
        if not path.exists():
            log(f"  Bỏ qua {name}: chưa có {path.relative_to(PROJECT_ROOT)} (chạy script 21 và 23→24 để tạo).")
            continue
        df = pd.read_parquet(path, columns=["date", "canonical_sid", col])
        df["date"] = pd.to_datetime(df["date"])
        if df["date"].max() > dev_end:
            raise RuntimeError(f"{path.name} chứa ngày sau {dev_end.date()}: không được dùng (OOS đóng băng).")
        panel = df.pivot(index="date", columns="canonical_sid", values=col)
        scores[name] = panel.reindex(index=index, columns=columns)
        log(f"  Nạp {name}: {df['date'].nunique()} phiên, {len(df):,} dòng.")
    return scores


def evaluate(name, transform, score, eligible, fwd, dev_end):
    w = long_short_weights(score, eligible=eligible, transform=transform)
    pnl_df = daily_pnl(w, fwd, dev_end=dev_end)
    # Turnover chỉ tính khi có position ở cả t-1 và t (bỏ ngày dựng danh mục từ 0 và ngày không có position).
    active = w.abs().sum(axis=1) > 0
    to = turnover(w).where(active & active.shift(1, fill_value=False))  # indexed by signal date t
    ic = daily_rank_ic(score.where(eligible), fwd)
    return w, pnl_df, to, ic


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--n-boot", type=int, default=2000)
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = load_config()
    dev_end = pd.Timestamp(cfg.dev_end_date)
    t0 = time.time()

    log("Nạp ma trận Development (kèm warm-up, không đọc dữ liệu sau 2023-12-29)...")
    adj_close = load_matrix("adj_close", dev_only=True, include_warmup=True)
    target = load_matrix("target_next_return", dev_only=True, include_warmup=True)
    strict = load_matrix("strict_membership_mask", dev_only=True, include_warmup=True)
    valid_data = load_matrix("valid_data_mask", dev_only=True, include_warmup=True)
    assert adj_close.index.max() <= dev_end and target.index.max() <= dev_end
    eligible = strict.fillna(False).astype(bool) & valid_data.fillna(False).astype(bool)
    log(f"  {adj_close.shape[0]} phiên x {adj_close.shape[1]} SID; trung bình {eligible.sum(axis=1)[eligible.any(axis=1)].mean():.0f} mã hợp lệ/ngày.")

    ret_check = check_returns(target, adj_close)
    log(f"  Đối chiếu target_next_return vs adj_close: {ret_check}")
    if ret_check["cells_diff_gt_1e-9"] > 0:
        raise RuntimeError("target_next_return lệch với adj_close: kiểm tra lại dữ liệu trước khi đánh giá.")

    scores = {
        "A01_reversal_5d_teacher": reversal_5d_teacher(adj_close),
        "A02_reversal_5d_return": reversal_5d_return(adj_close),
    }
    scores.update(load_model_scores(adj_close.index, adj_close.columns, dev_end))

    summary_rows, year_frames, pnl_cols = [], [], {}
    for name, score in scores.items():
        for transform in TRANSFORMS:
            label = f"{name}|{transform}"
            w, pnl_df, to, ic = evaluate(name, transform, score, eligible, target, dev_end)
            pnl = pnl_df["pnl"]
            pnl_cols[label] = pnl
            for win, (start, end) in WINDOWS.items():
                sel = (pnl.index >= pd.Timestamp(start)) & (pnl.index <= pd.Timestamp(end))
                p = pnl[sel]
                if p.notna().sum() < 50:
                    continue
                # Bỏ cửa sổ mà alpha chỉ phủ một phần nhỏ ở cuối (vd. alpha mô hình chỉ có 2019–2023).
                if p.dropna().index.min() > pd.Timestamp(start) + pd.Timedelta(days=366):
                    continue
                sig_dates = pnl_df.loc[sel, "signal_date"]
                to_w = to.reindex(sig_dates)
                ic_w = ic.reindex(sig_dates)
                row = {"alpha": name, "transform": transform, "window": win,
                       "first_date": p.dropna().index.min().date(), "last_date": p.dropna().index.max().date()}
                row.update(summarize_pnl(p, turnover=to_w))
                lo, hi = block_bootstrap_ci(p.to_numpy(), stat="sharpe", n_boot=args.n_boot)
                row.update({
                    "sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi,
                    "ann_long_pnl": 252 * pnl_df.loc[sel, "long_pnl"].mean(),
                    "ann_short_pnl": 252 * pnl_df.loc[sel, "short_pnl"].mean(),
                    "mean_names": float((pnl_df.loc[sel, "n_long"] + pnl_df.loc[sel, "n_short"])[p.notna()].mean()),
                    "mean_missing_gross": float(pnl_df.loc[sel, "missing_gross"][p.notna()].mean()),
                    "mean_rank_ic": float(ic_w.mean()),
                    "rank_ic_t": float(ic_w.mean() / (ic_w.std(ddof=1) / np.sqrt(ic_w.notna().sum()))),
                })
                summary_rows.append(row)
            by = summarize_by_year(pnl)
            by.insert(0, "transform", transform)
            by.insert(0, "alpha", name)
            year_frames.append(by.reset_index())
            log(f"  {label:<36s} xong.")

    summary = pd.DataFrame(summary_rows)
    by_year = pd.concat(year_frames, ignore_index=True)
    daily = pd.DataFrame(pnl_cols)
    wf = daily[(daily.index >= "2019-01-01") & (daily.index <= dev_end)]
    corr = wf.corr()
    corr_long = daily[(daily.index >= "2005-01-01") & (daily.index <= dev_end)].corr()

    summary.to_csv(out_dir / "summary.csv", index=False)
    by_year.to_csv(out_dir / "by_year.csv", index=False)
    daily.to_parquet(out_dir / "daily_pnl.parquet")
    corr.to_csv(out_dir / "pnl_correlation.csv")
    corr_long.to_csv(out_dir / "pnl_correlation_2005_2023.csv")
    stamp = {
        "script": Path(__file__).name,
        "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dev_end": str(dev_end.date()),
        "universe": "strict_membership_mask & valid_data_mask at t & finite score",
        "returns": "target_next_return (close-to-close, split-adjusted, price return)",
        "weights": "a = s - mean(s); w = a / sum|a|; gross = 1",
        "alphas": list(scores), "transforms": list(TRANSFORMS), "windows": WINDOWS,
        "return_check": ret_check, "elapsed_sec": round(time.time() - t0, 1),
    }
    (out_dir / "run_stamp.json").write_text(json.dumps(stamp, indent=2, default=str), encoding="utf-8")

    pd.set_option("display.width", 220, "display.max_columns", 30)
    show = ["alpha", "transform", "window", "n_days", "ann_return", "ann_vol", "sharpe", "sharpe_ci95_lo",
            "sharpe_ci95_hi", "max_drawdown", "mean_turnover", "mean_rank_ic", "rank_ic_t", "mean_missing_gross"]
    print("\nTÓM TẮT (gross, chưa tính phí, close-to-close, Development):")
    print(summary[show].round(4).to_string(index=False))
    print("\nTương quan PnL ngày 2019–2023:")
    print(corr.round(2).to_string())
    log(f"Đã ghi kết quả vào {out_dir.relative_to(PROJECT_ROOT) if out_dir.is_relative_to(PROJECT_ROOT) else out_dir}")


if __name__ == "__main__":
    main()

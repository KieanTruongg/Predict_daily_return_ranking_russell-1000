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
    A01_reversal_5d_teacher   (C[t-4] - C[t]) / 5           ghi chú gốc của giảng viên, giá tại thang ngày t
                              (adj * close[t]/adj_close[t]); bản dùng thẳng adj_close rò rỉ split tương lai
    A02_reversal_5d_return    -(C[t]/C[t-4] - 1)             biến thể không phụ thuộc mức giá
    H01_amihud_21d            mean_21(|r| / dollar_volume), dollar volume = adj_close * adj_volume (bất biến split)
    H02_5_day_reversal        (P[t-5] - P[t-1]) / 5, giá tại thang ngày t (A01 trễ 1 phiên; L2)
    H03_rev_1d_decay3         decay_linear(-r / std(r, 21), 3)
    H04_intraday_range_rev    -(C - O) / (H - L)
    H05_vol_confirmed_rev     sign(dV) * -(C[t]/C[t-1] - 1), đổi từ chênh lệch $ sang lợi suất (L2)
    H06_vol_compression_yz    -sigma_YZ(5) / sigma_YZ(21)
    H07_rev_21d_volnorm       -(C[t]/C[t-21] - 1) / std(r, 21)
    H08_mom_252_skip21        (C[t-21]/C[t-252] - 1) / std(r, 63)
    H09_open_vol_corr10       -corr(Open, Volume, 10)
    H10_clv_pressure_delta9   -delta9(CLV * Volume), Volume tại thang cổ phiếu ngày t
    (H01–H10 port từ docs/research/legacy_reference/my_work/alphas.py; OHLCV đã lọc bar quality theo field.)
    M01_ridge_wf              score Ridge(alpha=1) walk-forward 2019–2023 (script 21)
    M02_gbdt7_wf              score GBDT 7 lá walk-forward 2019–2023 (script 24, cấu hình đã chọn trên dev)
    M03_ridge_wf_ext / M04_gbdt7_wf_ext   cùng mô hình, walk-forward theo năm 2005–2023 (script 41)
    M05_ridge_rankfeat_wf_ext Ridge trên feature rank theo ngày (script 42)
    M06_lambdarank_wf_ext     LightGBM LambdaRank, nhãn decile theo ngày (script 43)
    Model v2 (M03–M06) dự đoán trên universe tại t (strict & valid_data & đủ feature), kể cả mã không có nhãn t+1.
Mỗi alpha chạy transform "raw" (đúng công thức) và "rank" (rank theo ngày trước khi demean).

Chỉ số (02_huong_dan_va_quy_uoc mục 2.6): Sharpe + CI 95% block bootstrap, ann_return, max drawdown, hit rate,
turnover/ngày, Rank IC + t-stat, top-minus-bottom decile spread (lợi suất t+1 nhóm 10% score cao nhất trừ 10%
thấp nhất, chia nhóm trên universe tại t), Sharpe theo 3 giai đoạn con 2005–2012 / 2013–2018 / 2019–2023.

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

from src.alpha import (
    alpha_5_day_reversal,
    alpha_amihud_21d,
    alpha_intraday_range_rev,
    alpha_rev_1d_decay3,
    alpha_vol_confirmed_rev,
    alpha_clv_pressure_delta9,
    alpha_mom_252_skip21_volnorm,
    alpha_open_vol_corr10,
    alpha_rev_21d_volnorm,
    alpha_vol_compression_yz,
    long_short_weights,
    reversal_5d_return,
    reversal_5d_teacher,
    turnover,
)
from src.data.matrix_loader import load_field_quality_mask, load_matrix
from src.evaluation import (
    block_bootstrap_ci,
    daily_pnl,
    daily_rank_ic,
    decile_spread,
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
    # Ridge trên feature rank theo ngày (script 42), cùng lịch walk-forward 2005–2023 với M03.
    "M05_ridge_rankfeat_wf_ext": (DATA_DIR / "val_predictions_wf_rankfeat_2005_2023.parquet", "ridge_rank_score"),
    # LightGBM LambdaRank (script 43, việc D3), cùng lịch walk-forward 2005–2023.
    "M06_lambdarank_wf_ext": (DATA_DIR / "val_predictions_wf_lambdarank_2005_2023.parquet", "lambdarank_score"),
    # 16 feature (việc K3): script 41 --feature-set 16, cùng mô hình/lịch với M03/M04. Khai báo trước khi có kết
    # quả (13/12/2026); file chưa có thì script bỏ qua.
    "M07_ridge_16feat_wf_ext": (DATA_DIR / "val_predictions_wf_extended16_2005_2023.parquet", "ridge_score"),
    "M08_gbdt7_16feat_wf_ext": (DATA_DIR / "val_predictions_wf_extended16_2005_2023.parquet", "gbdt7_score"),
}
SUBPERIODS = {
    "sharpe_2005_2012": ("2005-01-01", "2012-12-31"),
    "sharpe_2013_2018": ("2013-01-01", "2018-12-31"),
    "sharpe_2019_2023": ("2019-01-01", "2023-12-29"),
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


class CleanBars:
    """Nạp ma trận OHLCV theo nhu cầu, bỏ ô không qua bar quality của đúng field đó (nạp một lần).

    `adj_close` truyền vào cũng được lọc theo quality mask của chính nó (trước 13/12/2026 bị bỏ sót: 52 ô).
    """

    def __init__(self, adj_close: pd.DataFrame):
        self._adj_close = adj_close
        self._cache = {}

    def __getitem__(self, field: str) -> pd.DataFrame:
        if field not in self._cache:
            if field == "adj_close" and self._adj_close is not None:
                raw = self._adj_close
            else:
                raw = load_matrix(field, dev_only=True, include_warmup=True)
            ok = load_field_quality_mask(field, dev_only=True, include_warmup=True)
            self._cache[field] = raw.where(ok.reindex_like(raw).fillna(False).astype(bool))
        return self._cache[field]


def handcrafted_alphas(bars: CleanBars) -> dict:
    """Alpha thủ công, tính lười từng cái một để giữ bộ nhớ thấp."""
    return {
        "A01_reversal_5d_teacher": lambda: reversal_5d_teacher(bars["adj_close"], bars["close"]),
        "A02_reversal_5d_return": lambda: reversal_5d_return(bars["adj_close"]),
        "H01_amihud_21d": lambda: alpha_amihud_21d(bars["adj_close"], bars["adj_volume"]),
        "H02_5_day_reversal": lambda: alpha_5_day_reversal(bars["adj_close"], bars["close"]),
        "H03_rev_1d_decay3": lambda: alpha_rev_1d_decay3(bars["adj_close"]),
        "H04_intraday_range_rev": lambda: alpha_intraday_range_rev(
            bars["adj_open"], bars["adj_high"], bars["adj_low"], bars["adj_close"]),
        "H05_vol_confirmed_rev": lambda: alpha_vol_confirmed_rev(bars["adj_close"], bars["adj_volume"]),
        "H06_vol_compression_yz": lambda: alpha_vol_compression_yz(
            bars["adj_open"], bars["adj_high"], bars["adj_low"], bars["adj_close"]),
        "H07_rev_21d_volnorm": lambda: alpha_rev_21d_volnorm(bars["adj_close"]),
        "H08_mom_252_skip21": lambda: alpha_mom_252_skip21_volnorm(bars["adj_close"]),
        "H09_open_vol_corr10": lambda: alpha_open_vol_corr10(bars["adj_open"], bars["adj_volume"]),
        "H10_clv_pressure_delta9": lambda: alpha_clv_pressure_delta9(
            bars["adj_high"], bars["adj_low"], bars["adj_close"], bars["adj_volume"], bars["volume"]),
    }


def _sharpe(x: pd.Series) -> float:
    x = x.dropna()
    return float(np.sqrt(252) * x.mean() / x.std(ddof=1)) if len(x) > 20 and x.std(ddof=1) > 0 else float("nan")


def _git_commit() -> str:
    import subprocess
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=PROJECT_ROOT,
                               capture_output=True, text=True).stdout.strip()
        return head + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


def _data_version() -> str:
    f = DATA_DIR / "matrices" / "target_next_return.parquet"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime)) if f.exists() else "unknown"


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
    ap.add_argument("--only", default="", help="Danh sách alpha cách nhau bởi dấu phẩy (mặc định: tất cả).")
    ap.add_argument("--data-version", default="", help="Phiên bản data KieanTruongg thông báo (mặc định: mtime ma trận nhãn).")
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

    only = set(args.only.split(",")) if args.only else None
    scores = handcrafted_alphas(CleanBars(adj_close))
    for name, panel in load_model_scores(adj_close.index, adj_close.columns, dev_end).items():
        scores[name] = (lambda p=panel: p)
    if only:
        scores = {k: v for k, v in scores.items() if k in only}

    summary_rows, year_frames, pnl_cols = [], [], {}
    for name, make_score in scores.items():
        score = make_score().reindex(index=adj_close.index, columns=adj_close.columns)
        # Decile spread chỉ phụ thuộc thứ hạng nên như nhau với raw và rank: tính một lần.
        spread = decile_spread(score, target, eligible=eligible, q=0.1)["spread"]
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
                sp_w = spread.reindex(sig_dates)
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
                    "decile_spread_bps": float(1e4 * sp_w.mean()),
                    "decile_spread_t": float(sp_w.mean() / (sp_w.std(ddof=1) / np.sqrt(sp_w.notna().sum()))),
                })
                row.update({k: _sharpe(p.loc[a:b]) for k, (a, b) in SUBPERIODS.items()})
                summary_rows.append(row)
            by = summarize_by_year(pnl)
            by.insert(0, "transform", transform)
            by.insert(0, "alpha", name)
            year_frames.append(by.reset_index())
            log(f"  {label:<36s} xong.")
        del score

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
        "commit": _git_commit(),
        "data_version": args.data_version or _data_version(),
        "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dev_end": str(dev_end.date()),
        "universe": "strict_membership_mask & valid_data_mask at t & finite score",
        "returns": "target_next_return (close-to-close, split-adjusted, price return)",
        "weights": "a = s - mean(s); w = a / sum|a|; gross = 1",
        "alphas": list(scores), "transforms": list(TRANSFORMS), "windows": WINDOWS, "subperiods": SUBPERIODS,
        "decile_spread": "q = 0.1, buckets on universe at t, mean r[t+1] top - bottom",
        "return_check": ret_check, "elapsed_sec": round(time.time() - t0, 1),
    }
    (out_dir / "run_stamp.json").write_text(json.dumps(stamp, indent=2, default=str), encoding="utf-8")

    pd.set_option("display.width", 220, "display.max_columns", 30)
    show = ["alpha", "transform", "window", "n_days", "ann_return", "ann_vol", "sharpe", "sharpe_ci95_lo",
            "sharpe_ci95_hi", "max_drawdown", "mean_turnover", "mean_rank_ic", "rank_ic_t", "decile_spread_bps",
            *SUBPERIODS]
    print("\nTÓM TẮT (gross, chưa tính phí, close-to-close, Development):")
    print(summary[show].round(4).to_string(index=False))
    print("\nTương quan PnL ngày 2019–2023:")
    print(corr.round(2).to_string())
    log(f"Đã ghi kết quả vào {out_dir.relative_to(PROJECT_ROOT) if out_dir.is_relative_to(PROJECT_ROOT) else out_dir}")


if __name__ == "__main__":
    main()

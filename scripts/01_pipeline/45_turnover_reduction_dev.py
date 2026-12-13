"""
Script 45: Giảm turnover trên danh mục long–short (chỉ Development) — việc T3
============================================================================
Mục đích
    So sánh danh mục long–short cân bằng gốc (w = demean(s) / sum|.|) với các biến thể giảm turnover làm việc trên
    score/trọng số (không phải Top-N): EMA score, dải đệm, giữ vị thế k ngày, k tranche gối nhau.
    Báo Sharpe, ann_return, max drawdown, turnover trung bình trước/sau (gross, close-to-close, chưa phí).
    Phí và phí hòa vốn là việc T4 (dùng daily_pnl.parquet và daily_turnover.parquet do script này ghi ra).

Lưới tham số (khai báo TRƯỚC khi xem kết quả, không đổi sau khi xem; muốn đổi thì đề xuất trong nhóm, ghi lý do):
    base                         không làm mượt
    ema_a0.5 / 0.3 / 0.2 / 0.1   EMA score với hệ số alpha tương ứng (span ~ 3 / 5,7 / 9 / 19 phiên)
    buf_b0.25 / 0.5 / 1.0        dải đệm band = b / n_t trên trọng số mục tiêu (n_t = số mã trong sổ ngày t)
    hold_k2 / k3 / k5            tái cân bằng mỗi k phiên
    ovl_k2 / k3 / k5             trung bình k trọng số mục tiêu gần nhất
    ema0.3+buf0.5                kết hợp EMA alpha 0.3 rồi dải đệm 0.5

Alpha mặc định: A01, A02, M03, M04 (theo phân công); đổi bằng --alphas. Transform: raw và rank.
Danh mục gộp: --combined thêm C01_equal_weight (trung bình đều trọng số của các alpha `selected` trong
selection_<transform>.csv của script 44, chuẩn hóa gross = 1); --only-combined chỉ chạy C01. Với C01, đường cơ sở là
đúng trọng số gộp của script 44; EMA áp lên chính trọng số gộp (coi trọng số như score, transform raw); dải đệm,
giữ k ngày, tranche gối nhau áp lên trọng số gộp. Nhãn cột: "C01_equal_weight|<transform>|<biến thể>".
Cửa sổ: wf_2005_2023 (chính, có CI95 block bootstrap) và 3 giai đoạn con 2005–2012, 2013–2018, 2019–2023.

Input   : data/processed (ma trận Development + val_predictions_* từ script 41), bằng đúng cách script 40 nạp.
Output  : outputs/reports/turnover_dev/
    summary.csv          1 dòng / (alpha, transform, variant, window)
    turnover_by_year.csv turnover trung bình theo năm cho từng (alpha, transform, variant)
    daily_pnl.parquet    PnL ngày (chỉ số = ngày thực hiện t+1)
    daily_turnover.parquet turnover ngày, căn theo cùng chỉ số ngày thực hiện (đầu vào của T4)
    run_stamp.json
Không đọc dữ liệu >= 2024 (ma trận nạp bằng dev_only=True; daily_pnl báo lỗi nếu quá 2023-12-29).

Chạy    : python scripts/01_pipeline/45_turnover_reduction_dev.py
          python scripts/01_pipeline/45_turnover_reduction_dev.py --only-combined --out-dir outputs/reports/turnover_dev_combined
          python scripts/01_pipeline/45_turnover_reduction_dev.py --selftest      (dữ liệu giả, không cần data)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

from src.alpha import long_short_weights, turnover
from src.evaluation import block_bootstrap_ci, daily_pnl, summarize_pnl
from src.portfolio import buffer_weights, ema_weights, hold_every_k, overlap_weights

OUT_DIR = PROJECT_ROOT / "outputs" / "reports" / "turnover_dev"
DEFAULT_ALPHAS = "A01_reversal_5d_teacher,A02_reversal_5d_return,M03_ridge_wf_ext,M04_gbdt7_wf_ext"
TRANSFORMS = ("raw", "rank")
WINDOWS = {
    "wf_2005_2023": ("2005-01-01", "2023-12-29"),
    "wf_2005_2012": ("2005-01-01", "2012-12-31"),
    "wf_2013_2018": ("2013-01-01", "2018-12-31"),
    "wf_2019_2023": ("2019-01-01", "2023-12-29"),
}
PRIMARY_WINDOW = "wf_2005_2023"

# (tên, loại, tham số) — thứ tự cố định, khai báo trước khi xem kết quả.
VARIANTS = [
    ("base", "base", {}),
    ("ema_a0.5", "ema", {"alpha": 0.5}),
    ("ema_a0.3", "ema", {"alpha": 0.3}),
    ("ema_a0.2", "ema", {"alpha": 0.2}),
    ("ema_a0.1", "ema", {"alpha": 0.1}),
    ("buf_b0.25", "buffer", {"band_mult": 0.25}),
    ("buf_b0.5", "buffer", {"band_mult": 0.5}),
    ("buf_b1.0", "buffer", {"band_mult": 1.0}),
    ("hold_k2", "hold", {"k": 2}),
    ("hold_k3", "hold", {"k": 3}),
    ("hold_k5", "hold", {"k": 5}),
    ("ovl_k2", "overlap", {"k": 2}),
    ("ovl_k3", "overlap", {"k": 3}),
    ("ovl_k5", "overlap", {"k": 5}),
    ("ema0.3+buf0.5", "ema_buffer", {"alpha": 0.3, "band_mult": 0.5}),
]


class CombinedSpec:
    """Danh mục gộp: builder(transform) -> trọng số gộp (gross = 1), hoặc None nếu không có alpha nào được chọn."""

    def __init__(self, builder):
        self.builder = builder


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def selected_alphas(selection_csv: Path) -> list:
    """Tên các alpha có selected = True trong selection_<transform>.csv của script 44."""
    sel = pd.read_csv(selection_csv)
    return sel.loc[sel["selected"].astype(str).str.strip().str.lower() == "true", "alpha"].tolist()


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_weights(kind: str, params: dict, score: pd.DataFrame, eligible: pd.DataFrame, transform: str,
                  base: pd.DataFrame) -> pd.DataFrame:
    """Trọng số của một biến thể. `base` = long_short_weights(score, eligible, transform), tính một lần."""
    if kind == "base":
        return base
    if kind == "ema":
        return ema_weights(score, eligible, alpha=params["alpha"], transform=transform)
    if kind == "buffer":
        return buffer_weights(base, eligible, band_mult=params["band_mult"])
    if kind == "hold":
        return hold_every_k(base, params["k"], eligible)
    if kind == "overlap":
        return overlap_weights(base, params["k"], eligible)
    if kind == "ema_buffer":
        ema_w = ema_weights(score, eligible, alpha=params["alpha"], transform=transform)
        return buffer_weights(ema_w, eligible, band_mult=params["band_mult"])
    raise ValueError(f"Unknown variant kind: {kind}")


def run_grid(scores: dict, eligible: pd.DataFrame, fwd: pd.DataFrame, dev_end: pd.Timestamp,
             windows: dict, primary: str, n_boot: int):
    rows, year_rows, pnl_cols, to_cols = [], [], {}, {}
    for name, make_score in scores.items():
        combined = isinstance(make_score, CombinedSpec)
        score = None if combined else make_score().reindex(index=eligible.index, columns=eligible.columns)
        for transform in TRANSFORMS:
            if combined:
                base = make_score.builder(transform)
                if base is None:
                    log(f"  {name}|{transform}: không có alpha nào được chọn, bỏ qua.")
                    continue
                base = base.reindex(index=eligible.index, columns=eligible.columns).fillna(0.0)
                var_score, var_transform = base, "raw"  # trọng số gộp đóng vai score cho EMA
            else:
                base = long_short_weights(score, eligible=eligible, transform=transform)
                var_score, var_transform = score, transform
            base_stats = {}
            for vname, kind, params in VARIANTS:
                w = build_weights(kind, params, var_score, eligible, var_transform, base)
                pnl_df = daily_pnl(w, fwd, dev_end=dev_end)
                active = w.abs().sum(axis=1) > 0
                if not active.any():
                    log(f"  CẢNH BÁO: {name}|{transform}|{vname} không có vị thế nào (sổ rỗng).")
                to = turnover(w).where(active & active.shift(1, fill_value=False))  # theo ngày tín hiệu t
                label = f"{name}|{transform}|{vname}"
                pnl_cols[label] = pnl_df["pnl"]
                to_cols[label] = to.reindex(pnl_df["signal_date"]).set_axis(pnl_df.index)
                for win, (start, end) in windows.items():
                    sel = (pnl_df.index >= pd.Timestamp(start)) & (pnl_df.index <= pd.Timestamp(end))
                    p = pnl_df.loc[sel, "pnl"]
                    if p.notna().sum() < 50:
                        log(f"  CẢNH BÁO: bỏ qua {label} / {win}: < 50 ngày có PnL.")
                        continue
                    if p.dropna().index.min() > pd.Timestamp(start) + pd.Timedelta(days=366):
                        log(f"  CẢNH BÁO: bỏ qua {label} / {win}: chỉ phủ phần cuối của cửa sổ.")
                        continue
                    row = {"alpha": name, "transform": transform, "variant": vname, "window": win}
                    row.update(summarize_pnl(p, turnover=to_cols[label][sel]))
                    if win == primary:
                        lo, hi = block_bootstrap_ci(p.to_numpy(), stat="sharpe", n_boot=n_boot)
                        row.update({"sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi})
                    rows.append(row)
                to_year = to_cols[label].groupby(to_cols[label].index.year).mean()
                for y, v in to_year.items():
                    year_rows.append({"alpha": name, "transform": transform, "variant": vname, "year": int(y),
                                      "mean_turnover": float(v)})
                del w, pnl_df
            log(f"  {name}|{transform}: xong {len(VARIANTS)} biến thể.")
        del score
    summary = pd.DataFrame(rows)
    # So với đường cơ sở cùng (alpha, transform, window).
    ref = summary[summary["variant"] == "base"].set_index(["alpha", "transform", "window"])
    key = list(zip(summary["alpha"], summary["transform"], summary["window"]))
    summary["turnover_vs_base_pct"] = 100.0 * (summary["mean_turnover"].to_numpy()
                                               / ref["mean_turnover"].reindex(key).to_numpy() - 1.0)
    summary["sharpe_minus_base"] = summary["sharpe"].to_numpy() - ref["sharpe"].reindex(key).to_numpy()
    return summary, pd.DataFrame(year_rows), pd.DataFrame(pnl_cols), pd.DataFrame(to_cols)


def combine_syn(weights: list) -> pd.DataFrame:
    """Trung bình đều rồi chuẩn hóa gross = 1 theo ngày (cùng công thức `combine_weights` của script 44)."""
    total = weights[0].copy()
    for w in weights[1:]:
        total = total.add(w.reindex_like(total), fill_value=0.0)
    gross = total.abs().sum(axis=1)
    return total.div(gross.where(gross > 0), axis=0).fillna(0.0)


def synthetic_inputs(seed: int = 0, n_days: int = 700, n_names: int = 60):
    """Dữ liệu giả: score AR(1) bền theo từng mã, lợi suất t+1 tương quan yếu với score, vài mã ra/vào universe."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2010-01-04", periods=n_days)
    cols = [f"s{i}" for i in range(n_names)]
    latent = np.zeros((n_days, n_names))
    for t in range(1, n_days):
        latent[t] = 0.9 * latent[t - 1] + rng.normal(0, 1, n_names)
    score = pd.DataFrame(latent + rng.normal(0, 1.0, latent.shape), index=idx, columns=cols)
    fwd = pd.DataFrame(0.0004 * latent + rng.normal(0, 0.015, latent.shape), index=idx, columns=cols)
    elig = pd.DataFrame(True, index=idx, columns=cols)
    elig.iloc[100:140, 0] = False
    elig.iloc[300:, 1] = False
    return score, elig, fwd


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--alphas", default=DEFAULT_ALPHAS, help="Danh sách alpha cách nhau bởi dấu phẩy.")
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--n-boot", type=int, default=1000)
    ap.add_argument("--combined", action="store_true", help="Thêm danh mục gộp C01 của script 44.")
    ap.add_argument("--only-combined", action="store_true", help="Chỉ chạy danh mục gộp C01 (bỏ các alpha đơn).")
    ap.add_argument("--selection-dir", default="outputs/reports/long_short_dev/combined",
                    help="Thư mục chứa selection_<transform>.csv do script 44 ghi.")
    ap.add_argument("--selftest", action="store_true", help="Chạy trên dữ liệu giả, không cần data thật.")
    args = ap.parse_args()
    t0 = time.time()
    pd.set_option("display.width", 220, "display.max_columns", 30)

    if args.selftest:
        score, elig, fwd = synthetic_inputs()
        windows = {"all": (str(score.index[0].date()), str(score.index[-1].date()))}
        score2 = 0.5 * score + 0.5 * score.shift(1).fillna(0.0)

        def build_syn(tf):
            return combine_syn([long_short_weights(score, eligible=elig, transform=tf),
                                long_short_weights(score2, eligible=elig, transform=tf)])

        summary, by_year, pnl, to = run_grid({"SYN": lambda: score, "C01_equal_weight": CombinedSpec(build_syn)},
                                             elig, fwd, score.index[-1], windows, "all", 200)
        # Kiểm tra bất biến: trọng số cân bằng, gross = 1 (đã kiểm trong test), turnover cơ sở > mọi biến thể làm mượt chính.
        base_to = summary[(summary.variant == "base")].groupby("transform")["mean_turnover"].mean()
        print(summary[["alpha", "transform", "variant", "sharpe", "ann_return", "mean_turnover", "turnover_vs_base_pct"]]
              .round(3).to_string(index=False))
        assert len(summary) == 2 * len(VARIANTS) * len(TRANSFORMS), "thiếu biến thể trong kết quả"
        assert (summary[summary.variant != "base"]["mean_turnover"] < summary[summary.variant == "base"]["mean_turnover"].max()).all()
        log(f"Selftest xong ({time.time() - t0:.1f}s). Turnover cơ sở: {base_to.round(3).to_dict()}")
        return

    s40 = _load_module("s40", PROJECT_ROOT / "scripts" / "01_pipeline" / "40_evaluate_long_short_alphas_dev.py")
    from src.data.matrix_loader import load_matrix
    from src.utils.config import load_config

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dev_end = pd.Timestamp(load_config().dev_end_date)
    log("Nạp ma trận Development (không đọc dữ liệu sau 2023-12-29)...")
    adj_close = load_matrix("adj_close", dev_only=True, include_warmup=True)
    target = load_matrix("target_next_return", dev_only=True, include_warmup=True)
    strict = load_matrix("strict_membership_mask", dev_only=True, include_warmup=True)
    valid_data = load_matrix("valid_data_mask", dev_only=True, include_warmup=True)
    assert adj_close.index.max() <= dev_end and target.index.max() <= dev_end
    eligible = strict.fillna(False).astype(bool) & valid_data.fillna(False).astype(bool)
    ret_check = s40.check_returns(target, adj_close)
    if ret_check["cells_diff_gt_1e-9"] > 0:
        raise RuntimeError("target_next_return lệch với adj_close: kiểm tra lại dữ liệu trước khi đánh giá.")

    wanted = [a for a in args.alphas.split(",") if a]
    pool = s40.handcrafted_alphas(s40.CleanBars(adj_close))
    for nm, panel in s40.load_model_scores(adj_close.index, adj_close.columns, dev_end).items():
        pool[nm] = (lambda p=panel: p)
    missing = [] if args.only_combined else [a for a in wanted if a not in pool]
    if missing:
        raise SystemExit(f"Không có alpha: {missing}. Có: {sorted(pool)}")
    scores = {} if args.only_combined else {a: pool[a] for a in wanted}
    if args.combined or args.only_combined:
        s44 = _load_module("s44", PROJECT_ROOT / "scripts" / "01_pipeline" / "44_select_alphas_and_combine_dev.py")
        sel_dir = Path(args.selection_dir) if Path(args.selection_dir).is_absolute() else PROJECT_ROOT / args.selection_dir

        def build_c01(tf: str):
            f = sel_dir / f"selection_{tf}.csv"
            if not f.exists():
                raise SystemExit(f"Thiếu {f}: chạy script 44 trước, hoặc chỉ định --selection-dir.")
            names = selected_alphas(f)
            if not names:
                return None
            log(f"  C01|{tf}: {len(names)} alpha được chọn: {', '.join(names)}")
            comps = []
            for nm in names:
                if nm not in pool:
                    raise SystemExit(f"Alpha {nm} (selection_{tf}.csv) không có trong danh sách của script 40.")
                sc = pool[nm]().reindex(index=eligible.index, columns=eligible.columns)
                comps.append(long_short_weights(sc, eligible=eligible, transform=tf))
            return s44.combine_weights(comps)

        scores["C01_equal_weight"] = CombinedSpec(build_c01)

    summary, by_year, pnl, to = run_grid(scores, eligible, target, dev_end, WINDOWS, PRIMARY_WINDOW, args.n_boot)
    summary.to_csv(out_dir / "summary.csv", index=False)
    by_year.to_csv(out_dir / "turnover_by_year.csv", index=False)
    pnl.to_parquet(out_dir / "daily_pnl.parquet")
    to.to_parquet(out_dir / "daily_turnover.parquet")
    stamp = {
        "script": Path(__file__).name, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "dev_end": str(dev_end.date()),
        "alphas": wanted, "transforms": list(TRANSFORMS), "windows": WINDOWS,
        "variants": [{"name": n, "kind": k, "params": p} for n, k, p in VARIANTS],
        "returns": "target_next_return (close-to-close, price return), gross, chưa phí",
        "return_check": ret_check, "elapsed_sec": round(time.time() - t0, 1),
    }
    (out_dir / "run_stamp.json").write_text(json.dumps(stamp, indent=2, default=str), encoding="utf-8")
    show = summary[summary["window"] == PRIMARY_WINDOW]
    print("\nCửa sổ chính 2005–2023 (gross, chưa phí):")
    print(show[["alpha", "transform", "variant", "sharpe", "sharpe_ci95_lo", "sharpe_ci95_hi", "ann_return",
                "max_drawdown", "mean_turnover", "turnover_vs_base_pct", "sharpe_minus_base"]].round(3).to_string(index=False))
    log(f"Đã ghi kết quả vào {out_dir}")


if __name__ == "__main__":
    main()

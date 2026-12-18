"""
Script 49: Chạy OOS một lần theo quy trình đã khóa (v2_methodology_lock_proposal.md, mục 6.5)
============================================================================================
Hai chế độ:

  --mode pseudo   (mặc định) Chạy thử toàn bộ đường đi trên Development, không đọc ngày nào sau 2023-12-29:
                  mô hình fit trên dữ liệu tới 31/12/2021 (có purge), "OOS giả" là 2022–2023.
                  Kiểm tra trùng khớp: (1) 13 feature tính lại == feature store; (2) score M03–M06 năm 2022
                  == fold 2022 của walk-forward (cùng train, cùng mô hình).
  --mode oos      Chạy thật: mô hình fit một lần trên toàn bộ Development (01/07/2000 → 29/12/2023, có purge),
                  đánh giá tín hiệu từ 02/01/2024 đến 29/10/2026 (lợi suất thực hiện tới 30/10/2026).
                  Bắt buộc --confirm-run-once, cây git sạch, đúng data_v2_20261209, và thư mục kết quả chưa có.

Những gì được khóa (không chọn lại sau khi xem OOS):
  - 16 alpha ứng viên của script 40 (A01, A02, H01–H10, M03–M06), cả raw và rank.
  - C01 = trung bình đều trọng số của A01, H10, M04, H04 (lấy từ docs/reports/v2/d4_tables/run_stamp_44.json).
  - Làm mượt C01: EMA 0,3 trên trọng số gộp rồi dải đệm 0,5 (biến thể ema0.3+buf0.5 của script 45).
  - Phí: net[t+1] = gross[t+1] − c·1e-4·turnover[t], c ∈ {0, 2, 5, 10} bps.
  - Trễ 1 phiên: w[t] áp cho r[t+2].

Đầu ra (outputs/reports/oos_v2/ hoặc outputs/reports/oos_v2_pseudo/):
  summary.csv            mọi alpha × transform: Sharpe [CI 95%], lợi suất/năm, vol, max DD, hit rate, turnover,
                         rank IC (t), decile spread, Sharpe trễ 1 phiên, nhãn "đã xem OOS"
  c01.csv                C01 rank/raw: gross, trễ 1 phiên, làm mượt ở 0/2/5/10 bps (và trễ), đoạn 07–10/2026
  by_year.csv            Sharpe theo năm cho mọi danh mục
  daily_pnl.parquet      chuỗi PnL ngày
  parity.json            kết quả kiểm tra trùng khớp
  run_stamp.json         commit, phiên bản dữ liệu, tham số

Chạy từ thư mục gốc repo:
    python scripts/01_pipeline/49_run_oos_once.py --mode pseudo
    python scripts/01_pipeline/49_run_oos_once.py --mode oos --confirm-run-once
"""

from __future__ import annotations

import argparse
import gc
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
from src.data.matrix_loader import (
    load_bar_quality_mask,
    load_field_quality_mask,
    load_layer1_mask,
    load_matrix,
)
from src.evaluation import (
    block_bootstrap_ci,
    daily_pnl,
    daily_rank_ic,
    decile_spread,
    summarize_by_year,
    summarize_pnl,
)
from src.portfolio import buffer_weights, ema_weights

PIPE = PROJECT_ROOT / "scripts" / "01_pipeline"
DATA_DIR = PROJECT_ROOT / "data" / "processed"
LOCKED_SELECTION = PROJECT_ROOT / "docs" / "reports" / "v2" / "d4_tables" / "run_stamp_44.json"
DATA_VERSION = "data_v2_20261209"
DATA_V2_BASELINE_ROWS = 5_510_546
DEV_END = pd.Timestamp("2023-12-29")

MODES = {
    # train_end: phiên cuối được dùng để train (có purge nhãn t+1 > train_end)
    # eval_start/eval_end: khoảng NGÀY TÍN HIỆU; lợi suất thực hiện tới phiên kế tiếp
    "pseudo": dict(train_end="2021-12-31", eval_start="2022-01-01", eval_end="2023-12-28",
                   out="oos_v2_pseudo", parity_year=2022),
    "oos": dict(train_end="2023-12-29", eval_start="2024-01-02", eval_end="2026-10-29",
                out="oos_v2", parity_year=None),
}
SEGMENT_LATE = ("2026-07-01", "2026-10-30")  # đoạn Report v1 chưa dùng (theo ngày thực hiện)
TRANSFORMS = ("raw", "rank")
COSTS_BPS = (0.0, 2.0, 5.0, 10.0)
SMOOTH = {"alpha": 0.3, "band_mult": 0.5}
MODEL_NAMES = ("M03_ridge_wf_ext", "M04_gbdt7_wf_ext", "M05_ridge_rankfeat_wf_ext", "M06_lambdarank_wf_ext")

# Mức độ đã xem OOS trước v2 (v2_methodology_lock_proposal.md, mục 1.1).
SEEN_OOS = {
    "M03_ridge_wf_ext": "đã xem (Report v1)",
    "M04_gbdt7_wf_ext": "đã xem (Report v1)",
    "M06_lambdarank_wf_ext": "một phần (New_work, bản khác)",
    "A01_reversal_5d_teacher": "chưa",
    "A02_reversal_5d_return": "chưa",
    "M05_ridge_rankfeat_wf_ext": "chưa",
    "C01_equal_weight": "chưa (3/4 thành phần đã xem)",
}
for _h in ("H01", "H02", "H03", "H04", "H05", "H06", "H07", "H08", "H09", "H10"):
    SEEN_OOS[_h] = "đã xem (My_work)"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def seen_label(alpha: str) -> str:
    return SEEN_OOS.get(alpha, SEEN_OOS.get(alpha[:3], "?"))


# --------------------------------------------------------------------------------------------------------------
# Nạp dữ liệu
# --------------------------------------------------------------------------------------------------------------
class Loader:
    """Nạp ma trận theo chế độ: pseudo chỉ đọc Development (+ warm-up); oos đọc tới eval_end + 1 phiên."""

    def __init__(self, mode: str, last_date: pd.Timestamp):
        self.oos = mode == "oos"
        self.last_date = last_date

    def _cut(self, df: pd.DataFrame) -> pd.DataFrame:
        return df.loc[:self.last_date]

    def matrix(self, name: str, **kw) -> pd.DataFrame:
        if self.oos:
            return self._cut(load_matrix(name, dev_only=False, allow_oos=True, **kw))
        return self._cut(load_matrix(name, dev_only=True, include_warmup=True, **kw))

    def field_quality(self, field: str) -> pd.DataFrame:
        if self.oos:
            return self._cut(load_field_quality_mask(field, dev_only=False, allow_oos=True))
        return self._cut(load_field_quality_mask(field, dev_only=True, include_warmup=True))

    def bar_quality(self) -> pd.DataFrame:
        if self.oos:
            return self._cut(load_bar_quality_mask(dev_only=False, allow_oos=True))
        return self._cut(load_bar_quality_mask(dev_only=True, include_warmup=True))

    def strict(self) -> pd.DataFrame:
        if self.oos:
            return self._cut(load_layer1_mask(strict=True, dev_only=False, allow_oos=True))
        return self._cut(load_layer1_mask(strict=True, dev_only=True, include_warmup=True))


class Bars:
    """Giống CleanBars của script 40 (lọc bar quality theo field), nhưng nạp qua Loader."""

    def __init__(self, loader: Loader):
        self.loader = loader
        self._cache = {}

    def __getitem__(self, field: str) -> pd.DataFrame:
        if field not in self._cache:
            raw = self.loader.matrix(field)
            ok = self.loader.field_quality(field)
            self._cache[field] = raw.where(ok.reindex_like(raw).fillna(False).astype(bool))
        return self._cache[field]

    def clear(self) -> None:
        self._cache.clear()
        gc.collect()


def check_data_version() -> dict:
    import pyarrow.parquet as pq
    rows = pq.ParquetFile(DATA_DIR / "baseline_dataset_v1.parquet").metadata.num_rows
    spin = load_matrix("is_spinoff_discontinuity", dev_only=True, include_warmup=True)
    n_spin = int((spin == True).sum().sum())  # noqa: E712
    bad = load_matrix("is_bad_data_period", dev_only=True, include_warmup=True)
    n_bad = int((bad == True).sum().sum())  # noqa: E712
    # data_v2_20261209: 25 ô spin-off (4 cũ + 16 sự kiện CORR_020–035, F phủ 5 phiên, UTX 2 phiên; tài liệu
    # data_v2 ghi 26 do cộng nhầm) và 27 ô is_bad_data_period.
    return {"baseline_rows": rows, "spinoff_cells_dev": n_spin, "bad_data_cells_dev": n_bad,
            "is_data_v2_20261209": bool(rows == DATA_V2_BASELINE_ROWS and n_spin == 25 and n_bad == 27)}


def check_dev_rows_unchanged(loader: Loader, names=("adj_close", "close", "volume", "target_next_return")) -> dict:
    """Chế độ oos: phần Development của ma trận đọc đầy đủ phải trùng tuyệt đối với bản đọc dev_only."""
    out = {}
    for name in names:
        full = loader.matrix(name).loc[:DEV_END]
        dev = load_matrix(name, dev_only=True, include_warmup=True)
        a, b = full.reindex_like(dev).to_numpy(dtype=float), dev.to_numpy(dtype=float)
        same = (a == b) | (np.isnan(a) & np.isnan(b))
        out[name] = int((~same).sum())
    return out


# --------------------------------------------------------------------------------------------------------------
# Feature và mô hình
# --------------------------------------------------------------------------------------------------------------
def compute_features(loader: Loader, features: list, keep_from: pd.Timestamp, parity_check: bool) -> tuple:
    """Tính 13 feature theo đúng FEATURE_SPECS của script 12 trên toàn bộ lịch sử đã nạp.

    Trả về (dict feature -> ma trận từ keep_from, parity) với parity = số ô lệch so với feature store
    trên các phiên Development có mặt trong cả hai.
    """
    s12 = _load_module("s12", PIPE / "12_generate_feature_store.py")
    specs = {s["name"]: s for s in s12.FEATURE_SPECS}
    bar_q = loader.bar_quality()
    strict = loader.strict()
    cache, fq_cache, out, parity = {}, {}, {}, {}
    for name in features:
        spec = specs[name]
        for inp in spec["inputs"]:
            if inp not in cache:
                cache[inp] = loader.matrix(inp)
                fq_cache[inp] = loader.field_quality(inp)
        feat = spec["class"](**spec["kwargs"])
        full = feat.compute(
            data={i: cache[i] for i in spec["inputs"]},
            bar_quality_mask=bar_q,
            membership_mask=strict,
            field_quality_masks={i: fq_cache[i] for i in spec["inputs"]},
        )
        if parity_check:
            store = load_matrix(name, dev_only=True, matrices_dir=DATA_DIR / "features")
            mine = full.reindex(index=store.index, columns=store.columns)
            a, b = mine.to_numpy(dtype=float), store.to_numpy(dtype=float)
            both_nan = np.isnan(a) & np.isnan(b)
            close = np.isclose(a, b, rtol=0, atol=1e-12) | both_nan
            parity[name] = int((~close).sum())
            del store, mine
        out[name] = full.loc[keep_from:]
        del full
        gc.collect()
    del cache, fq_cache, bar_q, strict
    gc.collect()
    return out, parity


def prediction_panel(feats: dict, eligible: pd.DataFrame, features: list) -> pd.DataFrame:
    """Dòng = universe tại t (strict & valid_data & đủ feature), giống build_prediction_panel."""
    dates, sids = feats[features[0]].index, feats[features[0]].columns
    ok = eligible.reindex(index=dates, columns=sids).fillna(False).to_numpy(dtype=bool).copy()
    arrays = {}
    for f in features:
        arr = feats[f].reindex(index=dates, columns=sids).to_numpy(dtype=np.float64)
        ok &= np.isfinite(arr)
        arrays[f] = arr
    r, c = np.nonzero(ok)
    panel = pd.DataFrame({"date": dates[r], "canonical_sid": sids[c].to_numpy()})
    for f in features:
        panel[f] = arrays[f][r, c]
    return panel.sort_values(["date", "canonical_sid"], kind="mergesort").reset_index(drop=True)


def train_rows(train_end: pd.Timestamp, features: list) -> pd.DataFrame:
    """Dòng huấn luyện: panel walk-forward v2 có nhãn, phiên ≤ train_end và phiên kế tiếp ≤ train_end (purge)."""
    from src.models.walk_forward_v2 import TRAIN_START, build_prediction_panel, next_session_map
    panel = build_prediction_panel(features)
    nxt = next_session_map()
    sessions = pd.DatetimeIndex(sorted(panel["date"].unique()))
    keep = sessions[(sessions >= TRAIN_START) & (sessions <= train_end)]
    keep = keep[np.array([nxt.get(d, pd.Timestamp.max) <= train_end for d in keep], dtype=bool)]
    return panel[panel["date"].isin(keep) & panel["has_label"]].reset_index(drop=True)


def fit_predict_models(train: pd.DataFrame, pred: pd.DataFrame, features: list) -> pd.DataFrame:
    """M03–M06 với đúng cấu hình của script 41, 42, 43."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from src.models.walk_forward_v2 import daily_rank_features

    s41 = _load_module("s41", PIPE / "41_walk_forward_extended_dev.py")
    s43 = _load_module("s43", PIPE / "43_walk_forward_lambdarank_dev.py")
    out = pred[["date", "canonical_sid"]].copy()
    y = train["target_rank"].to_numpy(dtype=np.float64)

    t = time.time()
    ridge = Pipeline([("scaler", StandardScaler(with_mean=True, with_std=True)),
                      ("ridge", Ridge(alpha=1.0, fit_intercept=True, copy_X=False))])
    ridge.fit(train[features].to_numpy(dtype=np.float64), y)
    out["M03_ridge_wf_ext"] = ridge.predict(pred[features].to_numpy(dtype=np.float64))
    log(f"  M03 Ridge: {time.time() - t:.0f}s")

    t = time.time()
    gbdt = HistGradientBoostingRegressor(**s41.GBDT_PARAMS)
    gbdt.fit(train[features].to_numpy(dtype=np.float32), train["target_rank"].to_numpy(dtype=np.float32))
    out["M04_gbdt7_wf_ext"] = gbdt.predict(pred[features].to_numpy(dtype=np.float32))
    log(f"  M04 GBDT: {time.time() - t:.0f}s")

    tr_rank = train[["date", "canonical_sid", "target_return", "target_rank"]].copy()
    tr_rank[features] = daily_rank_features(train, features)
    pr_rank = pred[["date", "canonical_sid"]].copy()
    pr_rank[features] = daily_rank_features(pred, features)

    t = time.time()
    r5 = Ridge(alpha=1.0, fit_intercept=True)
    r5.fit(tr_rank[features].to_numpy(), y)
    out["M05_ridge_rankfeat_wf_ext"] = r5.predict(pr_rank[features].to_numpy())
    log(f"  M05 Ridge rank-feature: {time.time() - t:.0f}s")

    t = time.time()
    out["M06_lambdarank_wf_ext"] = s43.fit_predict_fold(tr_rank, pr_rank, features, s43.LGBM_PARAMS)
    log(f"  M06 LambdaRank: {time.time() - t:.0f}s")
    return out


def model_parity(year: int, features: list, ours: pd.DataFrame) -> dict:
    """Chế độ pseudo: so score năm `year` với fold `year` dựng theo đúng đường walk-forward (feature store)."""
    from src.models.walk_forward_v2 import build_prediction_panel, fold_sessions, next_session_map
    panel = build_prediction_panel(features)
    sessions = pd.DatetimeIndex(sorted(panel["date"].unique()))
    tr_days, pr_days = fold_sessions(sessions, next_session_map(), year)
    tr = panel[panel["date"].isin(tr_days) & panel["has_label"]]
    pr = panel[panel["date"].isin(pr_days)]
    ref = fit_predict_models(tr, pr, features)
    mine = ours[ours["date"].dt.year == year]
    m = ref.merge(mine, on=["date", "canonical_sid"], how="outer", suffixes=("_ref", ""), indicator=True)
    res = {"rows_ref": len(ref), "rows_ours": len(mine), "rows_not_in_both": int((m["_merge"] != "both").sum())}
    both = m[m["_merge"] == "both"]
    for name in MODEL_NAMES:
        res[f"{name}_max_abs_diff"] = float(np.abs(both[name] - both[f"{name}_ref"]).max())
    return res


# --------------------------------------------------------------------------------------------------------------
# Đánh giá
# --------------------------------------------------------------------------------------------------------------
def pnl_and_turnover(w: pd.DataFrame, fwd: pd.DataFrame, last_realized: pd.Timestamp) -> tuple:
    pdf = daily_pnl(w, fwd, dev_end=last_realized)
    active = w.abs().sum(axis=1) > 0
    to = turnover(w).where(active & active.shift(1, fill_value=False))
    to_real = pd.Series(to.reindex(pdf["signal_date"]).to_numpy(), index=pdf.index)  # căn theo ngày thực hiện
    return pdf, to_real


def describe(p: pd.Series, n_boot: int, to: pd.Series = None) -> dict:
    p = p.dropna()
    row = summarize_pnl(p, turnover=None if to is None else to.reindex(p.index))
    lo, hi = block_bootstrap_ci(p.to_numpy(), stat="sharpe", n_boot=n_boot) if len(p) > 40 else (np.nan, np.nan)
    row.update({"sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi})
    return row


def window_mask(index: pd.DatetimeIndex, start, end) -> np.ndarray:
    return (index >= pd.Timestamp(start)) & (index <= pd.Timestamp(end))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=tuple(MODES), default="pseudo")
    ap.add_argument("--confirm-run-once", action="store_true", help="Bắt buộc với --mode oos.")
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--out-dir", default="")
    args = ap.parse_args()
    cfg = MODES[args.mode]
    out_dir = Path(args.out_dir) if args.out_dir else PROJECT_ROOT / "outputs" / "reports" / cfg["out"]
    t0 = time.time()

    s40 = _load_module("s40", PIPE / "40_evaluate_long_short_alphas_dev.py")
    commit = s40._git_commit()
    version = check_data_version()
    log(f"Chế độ {args.mode}; commit {commit}; dữ liệu {version}")

    if args.mode == "oos":
        problems = []
        if not args.confirm_run_once:
            problems.append("thiếu --confirm-run-once")
        if commit.endswith("-dirty") or commit == "unknown":
            problems.append(f"cây git chưa sạch ({commit}): commit trước để khóa code")
        if not version["is_data_v2_20261209"]:
            problems.append(f"dữ liệu không phải {DATA_VERSION}: {version}")
        if (out_dir / "summary.csv").exists():
            problems.append(f"{out_dir} đã có kết quả: OOS chỉ chạy một lần")
        if problems:
            raise SystemExit("Dừng, chưa đọc OOS: " + "; ".join(problems))

    locked = json.loads(LOCKED_SELECTION.read_text(encoding="utf-8"))["selected"]
    c01_members = {tf: list(locked[tf]) for tf in TRANSFORMS}
    log(f"C01 (khóa từ {LOCKED_SELECTION.name}): {c01_members}")

    train_end = pd.Timestamp(cfg["train_end"])
    eval_start, eval_end = pd.Timestamp(cfg["eval_start"]), pd.Timestamp(cfg["eval_end"])
    from src.data.matrix_loader import load_dates_index
    cal = load_dates_index()
    last_realized = cal[cal > eval_end][0]  # phiên thực hiện của tín hiệu cuối
    if args.mode == "pseudo" and last_realized > DEV_END:
        raise SystemExit("Cấu hình pseudo vượt quá Development.")
    loader = Loader(args.mode, last_realized)
    parity = {}

    if args.mode == "oos":
        parity["dev_rows_unchanged_cells_diff"] = check_dev_rows_unchanged(loader)
        log(f"Phần Development của ma trận đọc đầy đủ so với bản dev_only: {parity['dev_rows_unchanged_cells_diff']}")
        if any(parity["dev_rows_unchanged_cells_diff"].values()):
            raise SystemExit("Ma trận đọc đầy đủ lệch với bản Development: dừng.")

    # Universe và lợi suất
    strict = loader.matrix("strict_membership_mask")
    valid = loader.matrix("valid_data_mask")
    eligible_full = strict.fillna(False).astype(bool) & valid.reindex_like(strict).fillna(False).astype(bool)
    target = loader.matrix("target_next_return").reindex_like(strict)
    signal_ok = pd.Series(window_mask(strict.index, eval_start, eval_end), index=strict.index)
    eligible = eligible_full.where(signal_ok, False, axis=0)  # chỉ có vị thế ở ngày tín hiệu trong cửa sổ
    del strict, valid
    log(f"Universe: trung bình {eligible.sum(axis=1)[signal_ok].mean():.0f} mã/ngày trên "
        f"{int(signal_ok.sum())} phiên tín hiệu ({eval_start.date()} → {eval_end.date()}).")

    # Mô hình: fit một lần, dự đoán cửa sổ đánh giá
    from src.models.walk_forward_v2 import FEATURES_13
    log("Tính 13 feature trên toàn bộ lịch sử đã nạp...")
    feats, parity["features_cells_diff_vs_store"] = compute_features(
        loader, FEATURES_13, keep_from=eval_start, parity_check=True)
    log(f"  Lệch so với feature store (Development): {parity['features_cells_diff_vs_store']}")
    if any(parity["features_cells_diff_vs_store"].values()):
        raise SystemExit("Feature tính lại không khớp feature store: dừng trước khi dự đoán.")
    pred = prediction_panel(feats, eligible_full.loc[eval_start:eval_end], FEATURES_13)
    del feats
    gc.collect()
    train = train_rows(train_end, FEATURES_13)
    log(f"Train: {len(train):,} dòng, {train['date'].min().date()} → {train['date'].max().date()}; "
        f"dự đoán: {len(pred):,} dòng / {pred['date'].nunique()} phiên.")
    model_scores = fit_predict_models(train, pred, FEATURES_13)
    del train
    gc.collect()
    if cfg["parity_year"]:
        parity["models_vs_walk_forward"] = model_parity(cfg["parity_year"], FEATURES_13, model_scores)
        log(f"  Score mô hình so với walk-forward fold {cfg['parity_year']}: {parity['models_vs_walk_forward']}")

    # Score của mọi alpha
    bars = Bars(loader)
    scores = s40.handcrafted_alphas(bars)
    for name in MODEL_NAMES:
        panel = model_scores.pivot(index="date", columns="canonical_sid", values=name)
        scores[name] = (lambda p=panel: p)

    rows, years, daily, weights_c01 = [], [], {}, {tf: [] for tf in TRANSFORMS}
    late_sel = None
    for name, make in scores.items():
        score = make().reindex(index=eligible.index, columns=eligible.columns)
        score = score.where(signal_ok, axis=0)
        spread = decile_spread(score, target, eligible=eligible, q=0.1)["spread"]
        ic = daily_rank_ic(score.where(eligible), target)
        for tf in TRANSFORMS:
            w = long_short_weights(score, eligible=eligible, transform=tf)
            pdf, to = pnl_and_turnover(w, target, last_realized)
            p = pdf["pnl"]
            lag = daily_pnl(w.shift(1).fillna(0.0), target, dev_end=last_realized)["pnl"]
            sig = pdf["signal_date"][p.notna()]
            row = {"alpha": name, "transform": tf, "seen_oos_before_v2": seen_label(name),
                   "first_date": p.dropna().index.min().date(), "last_date": p.dropna().index.max().date()}
            row.update(describe(p, args.n_boot, to))
            ic_w, sp_w = ic.reindex(sig), spread.reindex(sig)
            row.update({
                "mean_rank_ic": float(ic_w.mean()),
                "rank_ic_t": float(ic_w.mean() / (ic_w.std(ddof=1) / np.sqrt(ic_w.notna().sum()))),
                "decile_spread_bps": float(1e4 * sp_w.mean()),
                "sharpe_lag1": summarize_pnl(lag.dropna())["sharpe"],
                "sharpe_late_2026_07_10": summarize_pnl(p[window_mask(p.index, *SEGMENT_LATE)].dropna())["sharpe"]
                if args.mode == "oos" else np.nan,
            })
            rows.append(row)
            by = summarize_by_year(p)
            by.insert(0, "transform", tf)
            by.insert(0, "alpha", name)
            years.append(by.reset_index())
            daily[f"{name}|{tf}"] = p
            if name in c01_members[tf]:
                weights_c01[tf].append(w)
            else:
                del w
        log(f"  {name}: xong.")
        del score
        gc.collect()
    bars.clear()

    # C01 và các biến thể đã khóa
    s44 = _load_module("s44", PIPE / "44_select_alphas_and_combine_dev.py")
    c01_rows = []
    for tf in TRANSFORMS:
        wc = s44.combine_weights(weights_c01[tf]).reindex(index=eligible.index, columns=eligible.columns).fillna(0.0)
        ema_w = ema_weights(wc, eligible, alpha=SMOOTH["alpha"], transform="raw")
        ws = buffer_weights(ema_w, eligible, band_mult=SMOOTH["band_mult"])
        variants = {"gross": wc, "smoothed_ema0.3_buf0.5": ws}
        for vname, w in variants.items():
            for lagged in (False, True):
                ww = w.shift(1).fillna(0.0) if lagged else w
                pdf, to = pnl_and_turnover(ww, target, last_realized)
                p = pdf["pnl"]
                tag = f"C01_equal_weight|{tf}|{vname}" + ("|lag1" if lagged else "")
                daily[tag] = p
                for c in COSTS_BPS:
                    net = (p - c * 1e-4 * to).where(p.notna() & to.notna())
                    row = {"portfolio": "C01_equal_weight", "transform": tf, "variant": vname, "lag1": lagged,
                           "cost_bps": c, "window": "full"}
                    row.update(describe(net, args.n_boot, to))
                    row["breakeven_bps"] = float(1e4 * p[to.notna()].mean() / to[p.notna()].mean())
                    c01_rows.append(row)
                    if args.mode == "oos":
                        seg = net[window_mask(net.index, *SEGMENT_LATE)]
                        r2 = {**row, "window": "2026-07-01..2026-10-30"}
                        r2.update(describe(seg, args.n_boot, to))
                        c01_rows.append(r2)
                by = summarize_by_year(p)
                by.insert(0, "transform", f"{tf}|{vname}" + ("|lag1" if lagged else ""))
                by.insert(0, "alpha", "C01_equal_weight")
                years.append(by.reset_index())
        log(f"  C01 {tf}: xong.")

    out_dir.mkdir(parents=True, exist_ok=True)
    summary = pd.DataFrame(rows)
    c01 = pd.DataFrame(c01_rows)
    summary.to_csv(out_dir / "summary.csv", index=False)
    c01.to_csv(out_dir / "c01.csv", index=False)
    pd.concat(years, ignore_index=True).to_csv(out_dir / "by_year.csv", index=False)
    pd.DataFrame(daily).to_parquet(out_dir / "daily_pnl.parquet")
    (out_dir / "parity.json").write_text(json.dumps(parity, indent=2, default=str), encoding="utf-8")
    stamp = {
        "script": Path(__file__).name, "mode": args.mode, "commit": commit, "data_version": DATA_VERSION,
        "data_check": version, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "train_end": str(train_end.date()), "signal_window": [str(eval_start.date()), str(eval_end.date())],
        "last_realized": str(last_realized.date()), "c01_members": c01_members, "smoothing": SMOOTH,
        "costs_bps": COSTS_BPS, "n_boot": args.n_boot, "elapsed_sec": round(time.time() - t0, 1),
    }
    (out_dir / "run_stamp.json").write_text(json.dumps(stamp, indent=2, default=str), encoding="utf-8")

    pd.set_option("display.width", 220, "display.max_columns", 30)
    show = ["alpha", "transform", "n_days", "sharpe", "sharpe_ci95_lo", "sharpe_ci95_hi", "ann_return",
            "max_drawdown", "mean_turnover", "mean_rank_ic", "rank_ic_t", "sharpe_lag1"]
    print(f"\nKẾT QUẢ {args.mode.upper()} (gross, signal {eval_start.date()} → {eval_end.date()}):")
    print(summary[summary["transform"] == "rank"][show].round(3).to_string(index=False))
    print("\nC01:")
    print(c01[c01["window"] == "full"][["transform", "variant", "lag1", "cost_bps", "sharpe", "sharpe_ci95_lo",
                                         "sharpe_ci95_hi", "ann_return", "mean_turnover"]].round(3).to_string(index=False))
    log(f"Đã ghi {out_dir} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()

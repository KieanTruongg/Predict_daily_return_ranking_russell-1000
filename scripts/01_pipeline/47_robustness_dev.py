"""
Script 47: kiểm tra độ bền của quy tắc chọn alpha và danh mục gộp C01 (chỉ Development)
======================================================================================
Bổ sung cho D4 sau khi tự rà soát (vai người chấm). Không đổi quy tắc chọn, không đổi danh sách alpha
của C01; mọi kết quả ở đây là kiểm tra độ nhạy, báo cáo kèm.

Năm kiểm tra (đều trên walk-forward 2005–2023, transform rank trừ khi ghi khác):
  1. t-stat Newey–West (độ trễ 20) của rank IC cho cả 16 ứng viên; áp lại quy tắc với C3 dùng t-stat này.
  2. Độ trễ thực thi 1 phiên: trọng số từ tín hiệu ngày t áp cho lợi suất t+2 (w[t] · r[t+2]).
  3. Chọn alpha theo walk-forward: mỗi năm Y = 2010…2023 áp quy tắc chỉ trên dữ liệu 2005 → Y−1
     (C2 đổi thành Sharpe > 0 ở cả ba phần bằng nhau của cửa sổ đó), rồi giữ danh mục gộp trong năm Y.
  4. Beta với lợi suất thị trường (bình quân đều universe tại t) và Sharpe sau khi trừ beta.
  5. Deflated Sharpe Ratio (Bailey & López de Prado, 2014) của C01 với 32 phép thử (16 alpha × 2 transform).
Thêm: tái lập biến thể C01 không có H04 (3 alpha) và Sharpe khi bỏ 2008–2009.

Đầu vào: dữ liệu như script 40; outputs/reports/long_short_dev/{summary.csv, pnl_correlation_2005_2023.csv}.
Đầu ra:  outputs/reports/long_short_dev/robustness/
    ic_newey_west.csv, selection_nw_{rank,raw}.csv, variants.csv, wf_selection_by_year.csv, run_stamp.json
Chạy:    python scripts/01_pipeline/47_robustness_dev.py            (khoảng 5–10 phút)
         python scripts/01_pipeline/47_robustness_dev.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path
from statistics import NormalDist

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

IN_DIR = PROJECT_ROOT / "outputs" / "reports" / "long_short_dev"
OUT_DIR = IN_DIR / "robustness"
START = pd.Timestamp("2005-01-01")
WF_YEARS = range(2010, 2024)
NW_LAGS = 20
EXCLUDE_CRISIS = (2008, 2009)
EULER_GAMMA = 0.5772156649


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, PROJECT_ROOT / "scripts" / "01_pipeline" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# Thống kê
# ---------------------------------------------------------------------------

def newey_west_t(x, lags: int = NW_LAGS) -> float:
    """t-stat của trung bình với sai số chuẩn Newey–West (trọng số Bartlett)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n <= lags + 1:
        return float("nan")
    e = x - x.mean()
    s = e @ e / n
    for lag in range(1, lags + 1):
        s += 2.0 * (1.0 - lag / (lags + 1.0)) * (e[lag:] @ e[:-lag]) / n
    return float(x.mean() / np.sqrt(s / n)) if s > 0 else float("nan")


def sharpe(x: pd.Series) -> float:
    x = x.dropna()
    sd = x.std(ddof=1)
    return float(np.sqrt(252) * x.mean() / sd) if len(x) > 20 and sd > 0 else float("nan")


def deflated_sharpe(pnl: pd.Series, trial_sharpes_annual: np.ndarray) -> dict:
    """DSR = P(SR thật > SR0), SR0 là Sharpe tối đa kỳ vọng của N phép thử vô giá trị (đơn vị ngày)."""
    x = pnl.dropna().to_numpy(dtype=float)
    t = len(x)
    sr = x.mean() / x.std(ddof=1)
    skew = float(pd.Series(x).skew())
    kurt = float(pd.Series(x).kurt()) + 3.0
    trials = np.asarray(trial_sharpes_annual, dtype=float) / np.sqrt(252)
    n = len(trials)
    z = NormalDist().inv_cdf
    sr0 = np.sqrt(trials.var(ddof=1)) * ((1 - EULER_GAMMA) * z(1 - 1 / n) + EULER_GAMMA * z(1 - 1 / (n * np.e)))
    denom = np.sqrt(1 - skew * sr + (kurt - 1) / 4 * sr ** 2)
    dsr = NormalDist().cdf((sr - sr0) * np.sqrt(t - 1) / denom)
    return {"n_trials": n, "sr0_annual": float(sr0 * np.sqrt(252)), "skew": skew, "kurtosis": kurt,
            "deflated_sharpe_prob": float(dsr)}


def select_on_window(pnls: dict, ics: dict, lo: pd.Timestamp, hi: pd.Timestamp, block_ci,
                     ic_t_min: float = 3.0, corr_max: float = 0.7, n_boot: int = 2000) -> list:
    """Quy tắc C1–C4 chỉ dùng dữ liệu (ngày thực hiện) trong [lo, hi]; C2 = ba phần bằng nhau của cửa sổ."""
    stats = []
    for name, p in pnls.items():
        x = p.loc[lo:hi].dropna()
        ic = ics[name].loc[lo:hi].dropna()
        if len(x) < 250:
            continue
        ci_lo, _ = block_ci(x.to_numpy(), stat="sharpe", n_boot=n_boot)
        cut = np.linspace(0, len(x), 4).astype(int)
        thirds = [sharpe(x.iloc[cut[i]:cut[i + 1]]) for i in range(3)]
        ic_t = ic.mean() / (ic.std(ddof=1) / np.sqrt(len(ic)))
        ok = ci_lo > 0 and all(s > 0 for s in thirds) and ic_t > ic_t_min
        stats.append((sharpe(x), name, ok))
    selected = []
    for _, name, ok in sorted(stats, reverse=True):
        if not ok:
            continue
        frame = pd.DataFrame({k: pnls[k].loc[lo:hi] for k in [name, *selected]})
        if selected and frame.corr().loc[name, selected].max() > corr_max:
            continue
        selected.append(name)
    return selected


def selftest() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(0.01, 1.0, 5000)
    t_iid = x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))
    assert abs(newey_west_t(x, lags=0) - t_iid) / abs(t_iid) < 1e-3
    ar = np.zeros(5000)
    for i in range(1, 5000):  # chuỗi tự tương quan dương: t-stat NW phải nhỏ hơn t-stat iid
        ar[i] = 0.8 * ar[i - 1] + rng.normal()
    ar += 0.05
    assert abs(newey_west_t(ar, 20)) < abs(ar.mean() / (ar.std(ddof=1) / np.sqrt(len(ar))))
    p = pd.Series(rng.normal(0.0004, 0.004, 4000))
    few = deflated_sharpe(p, np.array([0.2, 0.5, 0.8, 1.0]))
    many = deflated_sharpe(p, np.tile([0.2, 0.5, 0.8, 1.0], 25))
    assert many["sr0_annual"] > few["sr0_annual"] and many["deflated_sharpe_prob"] < few["deflated_sharpe_prob"]
    print("Selftest OK: Newey–West (lag 0 = iid; tự tương quan làm giảm t) và DSR (nhiều phép thử hơn -> SR0 cao hơn).")


# ---------------------------------------------------------------------------
# Chạy trên dữ liệu
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return

    from src.alpha import long_short_weights, turnover
    from src.data.matrix_loader import load_matrix
    from src.evaluation import block_bootstrap_ci, daily_pnl, daily_rank_ic, summarize_pnl
    from src.utils.config import load_config

    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    s40 = _load("script40", "40_evaluate_long_short_alphas_dev.py")
    s44 = _load("script44", "44_select_alphas_and_combine_dev.py")
    summary = pd.read_csv(IN_DIR / "summary.csv")
    corr = pd.read_csv(IN_DIR / "pnl_correlation_2005_2023.csv", index_col=0)
    stamp40 = json.loads((IN_DIR / "run_stamp.json").read_text())
    cand = summary[(summary["window"] == s44.WINDOW) & summary["sharpe"].notna()]
    names = sorted(cand["alpha"].unique())
    chosen = {tf: s44.apply_selection_rule(summary, corr, tf) for tf in s44.TRANSFORMS}
    c01 = chosen["rank"].loc[chosen["rank"]["selected"], "alpha"].tolist()
    log(f"{len(names)} ứng viên; C01 rank = {c01}")

    dev_end = pd.Timestamp(load_config().dev_end_date)
    adj_close = load_matrix("adj_close", dev_only=True, include_warmup=True)
    target = load_matrix("target_next_return", dev_only=True, include_warmup=True)
    strict = load_matrix("strict_membership_mask", dev_only=True, include_warmup=True)
    valid_data = load_matrix("valid_data_mask", dev_only=True, include_warmup=True)
    eligible = strict.fillna(False).astype(bool) & valid_data.fillna(False).astype(bool)
    makers = s40.handcrafted_alphas(s40.CleanBars(adj_close))
    for name, panel in s40.load_model_scores(adj_close.index, adj_close.columns, dev_end).items():
        makers[name] = (lambda p=panel: p)

    rows_keep = adj_close.index >= START - pd.Timedelta(days=40)
    cols_keep = eligible.loc[rows_keep].any(axis=0)
    cols = eligible.columns[cols_keep]
    tgt = target.loc[rows_keep, cols]
    elig = eligible.loc[rows_keep, cols]

    # Lợi suất thị trường: bình quân đều lợi suất t+1 của universe tại t, gán theo ngày thực hiện.
    rm_signal = tgt.where(elig).mean(axis=1)

    weights, pnls, ics, delay_pnls, ic_rows = {}, {}, {}, {}, []
    for name in names:
        score = makers[name]().reindex(index=adj_close.index, columns=adj_close.columns)
        ic_sig = daily_rank_ic(score.where(eligible), target)
        score = score.loc[rows_keep, cols]
        w = long_short_weights(score, eligible=elig, transform="rank")
        del score
        pdf = daily_pnl(w, tgt, dev_end=dev_end)
        p = pdf["pnl"].loc[START:dev_end]
        ic = pd.Series(ic_sig.reindex(pdf["signal_date"]).to_numpy(), index=pdf.index).loc[START:dev_end]
        ic = ic.where(p.notna())
        ref = cand[(cand["alpha"] == name) & (cand["transform"] == "rank")].iloc[0]
        if abs(sharpe(p) - ref["sharpe"]) > 1e-6:
            raise RuntimeError(f"{name}: Sharpe tính lại {sharpe(p):.6f} khác summary.csv {ref['sharpe']:.6f}.")
        pnls[name], ics[name] = p, ic
        weights[name] = w.astype("float32")
        if name in c01:
            delay_pnls[name] = daily_pnl(w.shift(1).fillna(0.0), tgt, dev_end=dev_end)["pnl"].loc[START:dev_end]
        ic_rows.append({"alpha": name, "mean_rank_ic": ic.mean(), "rank_ic_t_iid": ref["rank_ic_t"],
                        f"rank_ic_t_nw{NW_LAGS}": newey_west_t(ic.to_numpy()),
                        "ic_autocorr_lag1": ic.autocorr(1), f"pnl_t_nw{NW_LAGS}": newey_west_t(p.to_numpy())})
        log(f"  {name}: Sharpe {sharpe(p):.2f} (khớp summary), IC t iid {ref['rank_ic_t']:.1f} "
            f"-> NW {ic_rows[-1][f'rank_ic_t_nw{NW_LAGS}']:.1f}")

    # 1. Newey–West cho C3, áp lại quy tắc (C1, C2, C4 giữ nguyên).
    ic_tab = pd.DataFrame(ic_rows).sort_values("rank_ic_t_iid", ascending=False)
    ic_tab.to_csv(OUT_DIR / "ic_newey_west.csv", index=False)
    nw = ic_tab.set_index("alpha")[f"rank_ic_t_nw{NW_LAGS}"]
    summary_nw = summary.copy()
    summary_nw["rank_ic_t"] = summary_nw["alpha"].map(nw).fillna(summary_nw["rank_ic_t"])
    nw_selected = {}
    for tf in s44.TRANSFORMS:
        sel = s44.apply_selection_rule(summary_nw, corr, tf)
        sel.to_csv(OUT_DIR / f"selection_nw_{tf}.csv", index=False)
        nw_selected[tf] = sel.loc[sel["selected"], "alpha"].tolist()
        log(f"Quy tắc với C3 = t Newey–West, transform {tf}: chọn {nw_selected[tf]}")

    # 2–5. Các biến thể của danh mục gộp (rank).
    trial_sharpes = cand["sharpe"].to_numpy()
    rm_real = None
    variants = []

    def describe(label: str, p: pd.Series, note: str, sig_dates=None, wts=None) -> dict:
        nonlocal rm_real
        p = p.dropna()
        lo, hi = block_bootstrap_ci(p.to_numpy(), stat="sharpe", n_boot=args.n_boot)
        ex = p[~p.index.year.isin(EXCLUDE_CRISIS)]
        row = {"variant": label, "note": note, **summarize_pnl(p), "sharpe_ci95_lo": lo, "sharpe_ci95_hi": hi,
               f"pnl_t_nw{NW_LAGS}": newey_west_t(p.to_numpy()), "sharpe_excl_2008_2009": sharpe(ex)}
        if rm_real is not None:
            m = rm_real.reindex(p.index)
            ok = m.notna()
            beta = float(np.cov(p[ok], m[ok])[0, 1] / m[ok].var())
            hedged = p[ok] - beta * m[ok]
            row.update({"beta_mkt": beta, "corr_mkt": float(p[ok].corr(m[ok])), "sharpe_mkt_hedged": sharpe(hedged)})
        if wts is not None:
            active = wts.abs().sum(axis=1) > 0
            to = turnover(wts).where(active & active.shift(1, fill_value=False))
            row["mean_turnover"] = float(to.reindex(sig_dates).mean())
        return row

    def combined(members: list):
        wc = s44.combine_weights([weights[m].astype(float) for m in members])
        pdf = daily_pnl(wc, tgt, dev_end=dev_end)
        return wc, pdf

    wc4, pdf4 = combined(c01)
    rm_real = pd.Series(rm_signal.reindex(pdf4["signal_date"]).to_numpy(), index=pdf4.index)
    sig4 = pdf4.loc[START:dev_end, "signal_date"]
    p4 = pdf4["pnl"].loc[START:dev_end]
    variants.append(describe("C01 rank (4 alpha, kết quả chính)", p4, "+".join(c01), sig4, wc4))
    variants[-1].update(deflated_sharpe(p4, trial_sharpes))
    no_h04 = [m for m in c01 if not m.startswith("H04")]
    wc3, pdf3 = combined(no_h04)
    variants.append(describe("C01 rank không có H04 (3 alpha)", pdf3["pnl"].loc[START:dev_end], "+".join(no_h04),
                             pdf3.loc[START:dev_end, "signal_date"], wc3))
    pd4 = daily_pnl(wc4.shift(1).fillna(0.0), tgt, dev_end=dev_end)["pnl"].loc[START:dev_end]
    variants.append(describe("C01 rank, trễ 1 phiên", pd4, "w[t] · r[t+2]"))
    for name in c01:
        variants.append(describe(f"{name} rank", pnls[name], "thành phần"))
        variants.append(describe(f"{name} rank, trễ 1 phiên", delay_pnls[name], "w[t] · r[t+2]"))

    # 3. Chọn alpha theo walk-forward: chọn bằng dữ liệu đến Y−1, giữ cố định trong năm Y.
    cache, wf_rows, wf_parts = {}, [], []
    for year in WF_YEARS:
        hi = pd.Timestamp(f"{year - 1}-12-31")
        members = select_on_window(pnls, ics, START, hi, block_bootstrap_ci, n_boot=args.n_boot)
        key = tuple(sorted(members))
        if members and key not in cache:
            cache[key] = combined(list(key))[1]["pnl"]
        part = cache[key].loc[f"{year}-01-01":f"{year}-12-31"] if members else pd.Series(dtype=float)
        wf_parts.append(part)
        wf_rows.append({"year": year, "selected": "+".join(members), "n_selected": len(members),
                        "sharpe_year": sharpe(part), "same_as_c01": set(members) == set(c01)})
        log(f"  WF {year}: chọn {members} -> Sharpe năm {sharpe(part):.2f}")
    pd.DataFrame(wf_rows).to_csv(OUT_DIR / "wf_selection_by_year.csv", index=False)
    wf = pd.concat(wf_parts).sort_index()
    variants.append(describe("C01 chọn theo walk-forward, 2010–2023", wf, "quy tắc áp trên 2005 → Y−1"))
    variants.append(describe("C01 rank cố định, cùng kỳ 2010–2023", p4.loc["2010-01-01":], "so sánh"))

    out = pd.DataFrame(variants)
    out.to_csv(OUT_DIR / "variants.csv", index=False)
    (OUT_DIR / "run_stamp.json").write_text(json.dumps({
        "script": Path(__file__).name, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "commit": s40._git_commit(), "data_version": stamp40.get("data_version"), "input_run": stamp40.get("run_at"),
        "nw_lags": NW_LAGS, "wf_years": [WF_YEARS.start, WF_YEARS.stop - 1], "n_boot": args.n_boot,
        "c01_rank": c01, "selected_with_nw_c3": nw_selected, "elapsed_sec": round(time.time() - t0, 1),
    }, indent=2, default=str), encoding="utf-8")
    with pd.option_context("display.width", 250, "display.max_columns", 40):
        print(ic_tab.round(3).to_string(index=False))
        print(out.drop(columns=["note"]).round(3).to_string(index=False))
    log(f"Đã ghi kết quả vào {OUT_DIR.relative_to(PROJECT_ROOT)} ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()

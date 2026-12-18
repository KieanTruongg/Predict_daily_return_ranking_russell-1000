"""Kiểm tra script 48 (độ nhạy phí) trên dữ liệu tổng hợp."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_path = Path(__file__).resolve().parents[1] / "scripts" / "01_pipeline" / "48_cost_sensitivity_dev.py"
_spec = importlib.util.spec_from_file_location("s48", _path)
s48 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s48)

WIN = {"all": ("2012-01-01", "2100-01-01")}


def _data(n=400, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2012-01-02", periods=n)
    g = pd.Series(rng.normal(0.0008, 0.004, n), index=idx)
    t = pd.Series(rng.uniform(0.4, 0.8, n), index=idx)
    return g, t


def test_parse_label():
    assert s48.parse_label("A01|rank|ema_a0.3") == ("A01", "rank", "ema_a0.3")
    assert s48.parse_label("C01_equal_weight|raw") == ("C01_equal_weight", "raw", "combined")
    assert s48.parse_label("X") == ("X", "", "")


def test_net_equals_gross_at_zero_and_mean_formula():
    g, t = _data()
    assert s48.net_pnl(g, t, 0.0).equals(g)
    for c in (2.0, 5.0, 10.0):
        assert s48.net_pnl(g, t, c).mean() == pytest.approx(g.mean() - c * 1e-4 * t.mean())


def test_breakeven_gives_zero_mean_net():
    g, t = _data()
    be = s48.breakeven_bps(g, t)
    assert be == pytest.approx(1e4 * g.mean() / t.mean())
    assert s48.net_pnl(g, t, be).mean() == pytest.approx(0.0, abs=1e-12)


def test_sharpe_decreases_with_cost_and_rows_use_same_sample():
    g, t = _data()
    g.iloc[5] = np.nan
    t.iloc[10] = np.nan  # ngày thiếu turnover bị loại ở mọi mức phí
    rows, be_rows, year_rows = s48.evaluate_label("A|rank|base", g, t, windows=WIN, primary="all", n_boot=20)
    r = pd.DataFrame(rows).sort_values("cost_bps")
    assert r["n_days"].nunique() == 1 and r["n_days"].iloc[0] == len(g) - 2
    assert r["sharpe"].is_monotonic_decreasing
    gc, _ = s48.common_sample(g, t)
    assert r["ann_return"].iloc[0] == pytest.approx(252.0 * gc.mean())  # net ở 0 bps = gross cùng mẫu
    assert {"sharpe_ci95_lo", "sharpe_ci95_hi"} <= set(r.columns)
    yr = pd.DataFrame(year_rows)
    assert set(yr["cost_bps"]) == set(s48.COSTS_BPS) and yr["year"].nunique() >= 1


def test_select_variants_picks_highest_net_sharpe():
    g, t = _data()
    gross = pd.DataFrame({"A|rank|base": g, "A|rank|slow": g}, index=g.index)
    to = pd.DataFrame({"A|rank|base": t * 2.0, "A|rank|slow": t * 0.5}, index=g.index)
    table, be, yr = s48.run(gross, to, windows=WIN, primary="all", n_boot=0, dev_end="2100-01-01")
    chosen = s48.select_variants(table, 5.0, "all")
    assert chosen["best_variant"].iloc[0] == "slow"
    assert chosen["best_net_sharpe"].iloc[0] > chosen["base_net_sharpe"].iloc[0]


def test_dev_window_guard():
    g, t = _data()
    gross, to = g.to_frame("A|rank|base"), t.to_frame("A|rank|base")
    late = pd.DataFrame({"A|rank|base": [0.0]}, index=pd.to_datetime(["2024-01-02"]))
    with pytest.raises(RuntimeError):
        s48.run(pd.concat([gross, late]), pd.concat([to, late]), windows=WIN, primary="all", n_boot=0)


def test_mismatched_labels_are_skipped():
    g, t = _data()
    table, be, yr = s48.run(pd.DataFrame({"A|rank|base": g, "B|rank|base": g}),
                            pd.DataFrame({"A|rank|base": t}), windows=WIN, primary="all", n_boot=0,
                            dev_end="2100-01-01")
    assert set(table["label"]) == {"A|rank|base"}

"""Kiểm tra quy tắc chọn và bootstrap ghép cặp của script 50 trên dữ liệu giả."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

PATH = Path(__file__).resolve().parents[1] / "scripts" / "01_pipeline" / "50_position_methods_dev.py"
spec = importlib.util.spec_from_file_location("s50", PATH)
s50 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s50)


def _inputs(shift, noise=0.0002):
    rng = np.random.default_rng(0)
    base = pd.Series(rng.normal(0.0004, 0.004, 3000))
    e = rng.normal(0, noise, 3000)
    better = base + shift + e - e.mean()
    series = {("rank_demean", False): base, ("raw_split", False): better,
              ("rank_demean", True): base, ("raw_split", True): better}
    rows = [{"method": m, "smoothed": s, "sharpe": float(s50.sharpe(x.to_numpy())),
             "net_sharpe_5bps": float(s50.sharpe(x.to_numpy())), "sharpe_2005_2012": 1.0, "sharpe_2013_2018": 1.0,
             "sharpe_2019_2023": 1.0} for (m, s), x in series.items()]
    return pd.DataFrame(rows), series


def test_clear_winner_replaces_baseline():
    table, series = _inputs(0.0002)
    res = s50.choose(table, series, series)["performance"]
    assert res["diff_ci95"][0] > 0 and res["chosen"] == ("raw_split", False)


def test_unclear_winner_keeps_baseline():
    table, series = _inputs(0.00008, noise=0.002)
    res = s50.choose(table, series, series)["performance"]
    assert res["best"] == ("raw_split", False) and res["chosen"] == ("rank_demean", False)


def test_negative_subperiod_disqualifies():
    table, series = _inputs(0.0002)
    table.loc[table["method"] == "raw_split", "sharpe_2019_2023"] = -0.1
    assert s50.choose(table, series, series)["performance"]["best"] == ("rank_demean", False)


def test_identical_series_have_zero_difference():
    x = pd.Series(np.random.default_rng(1).normal(size=500))
    assert s50.paired_sharpe_diff_ci(x, x) == (0.0, 0.0)

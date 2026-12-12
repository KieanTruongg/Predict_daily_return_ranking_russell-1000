"""Test không cần data cho các thống kê của script 47 (Newey–West, Deflated Sharpe, chọn alpha theo cửa sổ)."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "01_pipeline" / "47_robustness_dev.py"


def _load():
    spec = importlib.util.spec_from_file_location("script47", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_selftest_runs():
    _load().selftest()


def test_select_on_window_uses_only_window_and_drops_duplicates():
    mod = _load()
    idx = pd.bdate_range("2005-01-03", periods=1500)
    rng = np.random.default_rng(1)
    base = rng.normal(0.0008, 0.005, len(idx))
    pnls = {
        "good": pd.Series(base, index=idx),
        "copy": pd.Series(base + rng.normal(0, 0.0005, len(idx)), index=idx),  # corr ~0,99 với "good"
        "noise": pd.Series(rng.normal(0.0, 0.005, len(idx)), index=idx),
    }
    ics = {k: pd.Series(np.where(k == "noise", 0.0, 0.02) + rng.normal(0, 0.05, len(idx)), index=idx) for k in pnls}

    def fake_ci(x, stat="sharpe", n_boot=0):
        s = np.sqrt(252) * np.mean(x) / np.std(x, ddof=1)
        return s - 0.5, s + 0.5

    hi = idx[999]
    sel = mod.select_on_window(pnls, ics, idx[0], hi, fake_ci)
    assert sel[0] in ("good", "copy") and len([s for s in sel if s in ("good", "copy")]) == 1
    assert "noise" not in sel
    # Dữ liệu sau `hi` không được ảnh hưởng tới lựa chọn.
    pnls_future = {k: v.copy() for k, v in pnls.items()}
    pnls_future["noise"].loc[idx[1000]:] = 0.05
    assert mod.select_on_window(pnls_future, ics, idx[0], hi, fake_ci) == sel

"""Unit tests (dữ liệu giả) cho quy tắc chọn alpha và danh mục gộp (script 44)."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    path = ROOT / "scripts" / "01_pipeline" / name
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_selection_rule_and_combination_selftest():
    _load("44_select_alphas_and_combine_dev.py").selftest()


def test_combined_weights_are_balanced_with_unit_gross():
    mod = _load("44_select_alphas_and_combine_dev.py")
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2010-01-04", periods=5)
    ws = []
    for _ in range(3):
        a = rng.normal(size=(5, 8))
        a -= a.mean(axis=1, keepdims=True)
        ws.append(pd.DataFrame(a / np.abs(a).sum(axis=1, keepdims=True), index=idx))
    wc = mod.combine_weights(ws)
    np.testing.assert_allclose(wc.sum(axis=1), 0.0, atol=1e-12)
    np.testing.assert_allclose(wc.abs().sum(axis=1), 1.0)

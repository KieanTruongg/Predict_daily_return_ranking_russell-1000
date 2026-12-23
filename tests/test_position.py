"""Kiểm tra src.portfolio.position: ràng buộc danh mục, nhân quả, giá trị tính tay."""

import numpy as np
import pandas as pd
import pytest

from src.alpha import long_short_weights
from src.portfolio import METHODS, position_weights, split_leg_weights, trailing_vol


def _panel(seed=0, n_days=90, n=50):
    rng = np.random.default_rng(seed)
    idx, cols = pd.bdate_range("2010-01-04", periods=n_days), [f"s{i}" for i in range(n)]
    s = pd.DataFrame(rng.standard_t(3, (n_days, n)), index=idx, columns=cols)
    s.iloc[5, 3] = np.nan
    s.iloc[6, 4] = np.inf
    elig = pd.DataFrame(True, index=idx, columns=cols)
    elig.iloc[30:, 0] = False
    px = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, (n_days, n)) * np.linspace(0.5, 3, n), axis=0)),
                      index=idx, columns=cols)
    return s, elig, trailing_vol(px)


def _row(values):
    return pd.DataFrame([values], index=pd.DatetimeIndex(["2010-01-04"]), columns=list("abcdefghij")[:len(values)])


@pytest.mark.parametrize("method", METHODS)
def test_book_balanced_and_eligible_only(method):
    s, elig, vol = _panel()
    w = position_weights(s, method, elig, vol=vol)
    gross = w.abs().sum(axis=1)
    active = gross > 0
    # invvol: các ngày chưa đủ 40 quan sát không có độ biến động nên không có sổ.
    assert active.iloc[45:].all() and (active.all() or method.endswith("invvol"))
    np.testing.assert_allclose(gross[active], 1.0)
    np.testing.assert_allclose(w.sum(axis=1), 0.0, atol=1e-12)
    assert (w.iloc[30:, 0] == 0).all() and w.iloc[5, 3] == 0 and w.iloc[6, 4] == 0


@pytest.mark.parametrize("method", METHODS)
def test_uses_only_same_day_scores(method):
    s, elig, vol = _panel()
    s2, vol2 = s.copy(), vol.copy()
    s2.iloc[60:] = -s2.iloc[60:] * 7
    vol2.iloc[60:] = 9.0
    pd.testing.assert_frame_equal(position_weights(s, method, elig, vol=vol).iloc[:60],
                                  position_weights(s2, method, elig, vol=vol2).iloc[:60])


def test_trailing_vol_ignores_future():
    rng = np.random.default_rng(1)
    px = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, 0.01, (90, 3)), axis=0)))
    px2 = px.copy()
    px2.iloc[70:] *= 5
    pd.testing.assert_frame_equal(trailing_vol(px).iloc[:70], trailing_vol(px2).iloc[:70])


def test_split_matches_teacher_formula():
    w = position_weights(_row([3.0, 1.0, -1.0, -1.0, 0.0]), "raw_split")
    np.testing.assert_allclose(w.iloc[0], [0.375, 0.125, -0.25, -0.25, 0.0])


def test_split_keeps_sign_when_demean_would_flip_it():
    s = _row([10.0, 1.0, -1.0])
    assert long_short_weights(s).iloc[0, 1] < 0 < position_weights(s, "raw_split").iloc[0, 1]


def test_neutral_shifts_zero_point():
    a = position_weights(_row([0.8, 0.6, 0.4, 0.3]), "raw_split", neutral=0.5)
    b = position_weights(_row([0.3, 0.1, -0.1, -0.2]), "raw_split")
    np.testing.assert_allclose(a, b)


def test_one_sided_day_is_cash():
    assert (split_leg_weights(_row([1.0, 2.0, 0.0])) == 0).all().all()


def test_tail_uses_equal_weights_on_both_ends():
    w = position_weights(_row([float(i) for i in range(10)]), "tail20").iloc[0]
    np.testing.assert_allclose(w, [-0.25, -0.25, 0, 0, 0, 0, 0, 0, 0.25, 0.25])


def test_winsor_limits_outlier():
    v = list(np.linspace(-1, 1, 9)) + [1000.0]
    assert position_weights(_row(v), "raw_split").iloc[0, -1] > position_weights(_row(v), "winsor_split").iloc[0, -1]


def test_invvol_downweights_volatile_names():
    s, vol = _row([1.0, 1.0, -1.0, -1.0]), _row([0.01, 0.02, 0.01, 0.02])
    w = position_weights(s, "split_invvol", vol=vol).iloc[0]
    assert w["a"] > w["b"] > 0 and w["c"] < w["d"] < 0


def test_unknown_method_and_missing_vol():
    with pytest.raises(ValueError):
        position_weights(_row([1.0, -1.0]), "nope")
    with pytest.raises(ValueError):
        position_weights(_row([1.0, -1.0]), "rank_invvol")

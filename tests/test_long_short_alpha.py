"""Unit tests (synthetic data) cho src.alpha: long–short balanced weights và alpha thủ công."""

import numpy as np
import pandas as pd
import pytest

from src.alpha import long_short_weights, reversal_5d_return, reversal_5d_teacher, turnover


def _frame(values, dates=None, cols=None):
    values = np.asarray(values, dtype=float)
    dates = dates or pd.bdate_range("2010-01-04", periods=values.shape[0])
    cols = cols or [f"s{i}" for i in range(values.shape[1])]
    return pd.DataFrame(values, index=dates, columns=cols)


def test_hand_computed_example():
    # s = [1, 2, 3, 6] -> mean 3 -> a = [-2, -1, 0, 3] -> sum|a| = 6
    w = long_short_weights(_frame([[1, 2, 3, 6]]))
    np.testing.assert_allclose(w.iloc[0].to_numpy(), [-2 / 6, -1 / 6, 0.0, 3 / 6])


def test_balanced_and_unit_gross_every_day():
    rng = np.random.default_rng(0)
    s = _frame(rng.normal(size=(50, 30)))
    s.iloc[5, :10] = np.nan
    for transform in ("raw", "rank", "zscore"):
        w = long_short_weights(s, transform=transform)
        np.testing.assert_allclose(w.sum(axis=1), 0.0, atol=1e-12)
        np.testing.assert_allclose(w.abs().sum(axis=1), 1.0, atol=1e-12)


def test_ineligible_and_nan_scores_get_zero_and_are_excluded_from_mean():
    s = _frame([[1.0, 2.0, 3.0, 100.0, np.nan]])
    elig = _frame([[1, 1, 1, 0, 1]]).astype(bool)
    w = long_short_weights(s, eligible=elig)
    # Only s0..s2 count: mean 2 -> a = [-1, 0, 1] -> /2
    np.testing.assert_allclose(w.iloc[0].to_numpy(), [-0.5, 0.0, 0.5, 0.0, 0.0])


def test_zero_denominator_and_too_few_names_give_flat_book():
    s = _frame([[5.0, 5.0, 5.0], [1.0, np.nan, np.nan], [np.inf, 1.0, 2.0]])
    w = long_short_weights(s)
    assert (w.iloc[0] == 0).all()          # all scores equal -> sum|a| = 0
    assert (w.iloc[1] == 0).all()          # only one valid name
    np.testing.assert_allclose(w.iloc[2].to_numpy(), [0.0, -0.5, 0.5])  # inf treated as invalid


def test_weights_on_day_t_do_not_depend_on_other_days():
    rng = np.random.default_rng(1)
    s = _frame(rng.normal(size=(20, 15)))
    w_full = long_short_weights(s)
    s_changed = s.copy()
    s_changed.iloc[10:] = rng.normal(size=(10, 15)) * 100  # rewrite the "future"
    w_changed = long_short_weights(s_changed)
    pd.testing.assert_frame_equal(w_full.iloc[:10], w_changed.iloc[:10])


def test_min_names_validation():
    with pytest.raises(ValueError):
        long_short_weights(_frame([[1, 2]]), min_names=1)


def test_turnover_two_sided():
    w = _frame([[0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [-0.5, 0.0, 0.5]])
    to = turnover(w)
    assert np.isnan(to.iloc[0])
    assert to.iloc[1] == pytest.approx(0.0)
    assert to.iloc[2] == pytest.approx(1.0 + 0.5 + 0.5)


def test_reversal_5d_teacher_formula():
    # price[-5] = Close(t-4), price[-1] = Close(t)
    close = _frame(np.array([[10.0], [11.0], [12.0], [13.0], [15.0], [14.0]]))
    alpha = reversal_5d_teacher(close, close)  # không có split: adj == giá thực
    assert alpha.iloc[:4, 0].isna().all()
    assert alpha.iloc[4, 0] == pytest.approx((10.0 - 15.0) / 5.0)
    assert alpha.iloc[5, 0] == pytest.approx((11.0 - 14.0) / 5.0)


def test_reversal_5d_return_is_scale_free():
    close = _frame(np.array([[10.0, 1000.0], [11, 1100], [12, 1200], [13, 1300], [15, 1500]]))
    alpha = reversal_5d_return(close)
    assert alpha.iloc[4, 0] == pytest.approx(alpha.iloc[4, 1])
    assert alpha.iloc[4, 0] == pytest.approx(-(15.0 / 10.0 - 1.0))

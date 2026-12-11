"""Unit tests (synthetic data) cho src.evaluation.pnl: PnL close-to-close, metrics, chốt chặn dev."""

import numpy as np
import pandas as pd
import pytest

from src.evaluation import (
    DevWindowViolation,
    block_bootstrap_ci,
    daily_pnl,
    daily_rank_ic,
    forward_returns_from_close,
    summarize_by_year,
    summarize_pnl,
)

DEV_END = pd.Timestamp("2023-12-29")


def _frame(values, start="2010-01-04", cols=None):
    values = np.asarray(values, dtype=float)
    dates = pd.bdate_range(start, periods=values.shape[0])
    cols = cols or [f"s{i}" for i in range(values.shape[1])]
    return pd.DataFrame(values, index=dates, columns=cols)


def test_forward_returns_from_close():
    close = _frame([[100.0, 50.0], [110.0, 45.0], [99.0, np.nan]])
    fwd = forward_returns_from_close(close)
    np.testing.assert_allclose(fwd.iloc[0].to_numpy(), [0.10, -0.10])
    assert fwd.iloc[1, 0] == pytest.approx(-0.10)
    assert np.isnan(fwd.iloc[1, 1])            # missing next close
    assert fwd.iloc[2].isna().all()            # no next session


def test_pnl_hand_computed_and_labelled_at_t_plus_1():
    w = _frame([[0.5, -0.5], [-0.25, 0.25], [0.0, 0.0]])
    fwd = _frame([[0.02, -0.01], [0.01, 0.03], [np.nan, np.nan]])
    out = daily_pnl(w, fwd, dev_end=DEV_END)
    assert list(out.index) == list(w.index[1:])
    assert list(out["signal_date"]) == list(w.index[:-1])
    assert out["pnl"].iloc[0] == pytest.approx(0.5 * 0.02 + 0.5 * 0.01)
    assert out["long_pnl"].iloc[0] == pytest.approx(0.01)
    assert out["short_pnl"].iloc[0] == pytest.approx(0.005)
    assert out["pnl"].iloc[1] == pytest.approx(-0.25 * 0.01 + 0.25 * 0.03)
    assert out["gross"].iloc[0] == pytest.approx(1.0)
    assert out["net"].iloc[0] == pytest.approx(0.0)


def test_missing_return_contributes_zero_and_is_reported():
    w = _frame([[0.5, -0.25, -0.25], [0.0, 0.0, 0.0]])
    fwd = _frame([[0.04, np.nan, 0.02], [np.nan, np.nan, np.nan]])
    out = daily_pnl(w, fwd, dev_end=DEV_END)
    assert out["pnl"].iloc[0] == pytest.approx(0.5 * 0.04 - 0.25 * 0.02)
    assert out["missing_gross"].iloc[0] == pytest.approx(0.25)


def test_flat_days_are_nan_not_zero():
    w = _frame([[0.0, 0.0], [0.5, -0.5], [0.0, 0.0]])
    fwd = _frame([[0.01, 0.02], [0.01, -0.01], [np.nan, np.nan]])
    out = daily_pnl(w, fwd, dev_end=DEV_END)
    assert np.isnan(out["pnl"].iloc[0])
    assert out["pnl"].iloc[1] == pytest.approx(0.01)
    assert summarize_pnl(out["pnl"])["n_days"] == 1


def test_dev_guard_blocks_returns_realised_after_dev_end():
    w = _frame([[0.5, -0.5], [0.5, -0.5]], start="2023-12-28")   # 28/12 and 29/12
    fwd = _frame([[0.01, 0.0], [0.01, 0.0]], start="2023-12-28")
    # Calendar 28/12 -> 29/12 is fine: only the 28/12 signal is evaluated.
    out = daily_pnl(w, fwd, dev_end=DEV_END)
    assert len(out) == 1
    # Extending the calendar into 2024 must be refused.
    w2 = _frame([[0.5, -0.5]] * 3, start="2023-12-28")
    fwd2 = _frame([[0.01, 0.0]] * 3, start="2023-12-28")
    with pytest.raises(DevWindowViolation):
        daily_pnl(w2, fwd2, dev_end=DEV_END)


def test_summary_formulas_follow_feedback():
    x = pd.Series([0.01, -0.005, 0.002, 0.004], index=pd.bdate_range("2010-01-04", periods=4))
    s = summarize_pnl(x)
    assert s["ann_return"] == pytest.approx(252 * x.mean())
    assert s["sharpe"] == pytest.approx(np.sqrt(252) * x.mean() / x.std(ddof=1))
    assert s["hit_rate"] == pytest.approx(0.75)
    assert s["max_drawdown"] == pytest.approx(-0.005)


def test_summary_by_year():
    idx = pd.to_datetime(["2019-12-30", "2019-12-31", "2020-01-02", "2020-01-03"])
    by = summarize_by_year(pd.Series([0.01, 0.03, -0.01, 0.01], index=idx))
    assert list(by.index) == [2019, 2020]
    assert by.loc[2019, "ann_return"] == pytest.approx(252 * 0.02)


def test_block_bootstrap_ci_brackets_the_mean():
    rng = np.random.default_rng(0)
    x = rng.normal(0.001, 0.01, size=1000)
    lo, hi = block_bootstrap_ci(x, stat="mean")
    assert lo < x.mean() < hi
    lo_s, hi_s = block_bootstrap_ci(x, stat="sharpe")
    sharpe = np.sqrt(252) * x.mean() / x.std(ddof=1)
    assert lo_s < sharpe < hi_s
    assert np.isnan(block_bootstrap_ci(x[:10])[0])


def test_rank_ic_perfect_and_inverse():
    fwd = _frame([np.arange(30, dtype=float)])
    assert daily_rank_ic(fwd, fwd).iloc[0] == pytest.approx(1.0)
    assert daily_rank_ic(-fwd, fwd).iloc[0] == pytest.approx(-1.0)
    assert np.isnan(daily_rank_ic(fwd.iloc[:, :10], fwd.iloc[:, :10]).iloc[0])  # < min_names


# ---------------------------------------------------------------------------
# Top-minus-bottom decile spread
# ---------------------------------------------------------------------------

def _spread_inputs(n_names: int = 20):
    idx = pd.bdate_range("2010-01-04", periods=2)
    cols = [f"s{i}" for i in range(n_names)]
    scores = pd.DataFrame([np.arange(n_names, dtype=float)] * 2, index=idx, columns=cols)
    fwd = pd.DataFrame([np.arange(n_names, dtype=float) / 100.0] * 2, index=idx, columns=cols)
    return scores, fwd


def test_decile_spread_hand_example():
    from src.evaluation import decile_spread

    scores, fwd = _spread_inputs(20)
    out = decile_spread(scores, fwd, q=0.1, min_names=20)
    # 20 mã -> mỗi nhóm 2 mã: top = (0.18 + 0.19)/2, bottom = (0.00 + 0.01)/2
    assert out["n_bucket"].iloc[0] == 2
    assert out["spread"].iloc[0] == pytest.approx(0.185 - 0.005)


def test_decile_spread_buckets_use_universe_at_t_not_labels():
    from src.evaluation import decile_spread

    scores, fwd = _spread_inputs(20)
    fwd.iloc[0, 19] = np.nan  # mã điểm cao nhất thiếu lợi suất t+1
    out = decile_spread(scores, fwd, q=0.1, min_names=20)
    # Nhóm top vẫn là {s18, s19}; s19 thiếu nhãn nên chỉ còn s18 trong trung bình (không kéo s17 vào).
    assert out["top"].iloc[0] == pytest.approx(0.18)
    assert out["top"].iloc[1] == pytest.approx(0.185)


def test_decile_spread_respects_eligibility_and_min_names():
    from src.evaluation import decile_spread

    scores, fwd = _spread_inputs(20)
    eligible = pd.DataFrame(True, index=scores.index, columns=scores.columns)
    eligible.iloc[0, 19] = False
    out = decile_spread(scores, fwd, eligible=eligible, q=0.1, min_names=20)
    assert np.isnan(out["spread"].iloc[0])  # còn 19 mã < min_names
    out = decile_spread(scores, fwd, eligible=eligible, q=0.1, min_names=10)
    # 19 mã -> floor(1.9) = 1 mã mỗi nhóm: top = s18, bottom = s0
    assert out["spread"].iloc[0] == pytest.approx(0.18 - 0.00)

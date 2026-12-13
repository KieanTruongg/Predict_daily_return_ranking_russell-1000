"""Kiểm tra src.portfolio.smoothing (dữ liệu tổng hợp): ràng buộc danh mục, nhân quả, giá trị tính tay, hiệu quả giảm turnover."""

import numpy as np
import pandas as pd
import pytest

from src.alpha import long_short_weights, turnover
from src.portfolio import (
    alpha_from_halflife,
    buffer_weights,
    ema_scores,
    ema_weights,
    hold_every_k,
    overlap_weights,
)

N_DAYS, N_NAMES = 120, 40


def _panel(seed=0, persistence=0.9):
    """Score AR(1) theo từng mã + nhiễu; universe có vài mã ra/vào."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2010-01-04", periods=N_DAYS)
    cols = [f"s{i}" for i in range(N_NAMES)]
    latent = np.zeros((N_DAYS, N_NAMES))
    for t in range(1, N_DAYS):
        latent[t] = persistence * latent[t - 1] + rng.normal(0, 1, N_NAMES)
    scores = pd.DataFrame(latent + rng.normal(0, 1.5, latent.shape), index=idx, columns=cols)
    elig = pd.DataFrame(True, index=idx, columns=cols)
    elig.iloc[30:50, 0] = False  # s0 rời rồi quay lại
    elig.iloc[60:, 1] = False    # s1 rời hẳn
    return scores, elig


def _check_book(w, elig, atol=1e-9):
    active = w.abs().sum(axis=1) > 0
    assert active.any()
    np.testing.assert_allclose(w[active].sum(axis=1), 0.0, atol=atol)
    np.testing.assert_allclose(w[active].abs().sum(axis=1), 1.0, atol=atol)
    assert (w.where(~elig.reindex_like(w)).abs().fillna(0.0) < 1e-15).all().all(), "vị thế ở mã không eligible"


def _mean_turnover(w):
    active = w.abs().sum(axis=1) > 0
    return turnover(w).where(active & active.shift(1, fill_value=False)).mean()


VARIANTS = {
    "ema0.3": lambda s, e, base: ema_weights(s, e, alpha=0.3),
    "ema0.1": lambda s, e, base: ema_weights(s, e, alpha=0.1),
    "buffer0.5": lambda s, e, base: buffer_weights(base, e, band_mult=0.5),
    "buffer1.0": lambda s, e, base: buffer_weights(base, e, band_mult=1.0),
    "hold5": lambda s, e, base: hold_every_k(base, 5, e),
    "overlap5": lambda s, e, base: overlap_weights(base, 5, e),
}


@pytest.mark.parametrize("name", list(VARIANTS))
def test_book_is_balanced_and_respects_eligibility(name):
    s, e = _panel()
    base = long_short_weights(s, e)
    w = VARIANTS[name](s, e, base)
    assert w.shape == base.shape
    _check_book(w.iloc[10:], e.iloc[10:])


@pytest.mark.parametrize("name", list(VARIANTS))
def test_turnover_is_reduced_on_persistent_signal(name):
    s, e = _panel()
    base = long_short_weights(s, e)
    w = VARIANTS[name](s, e, base)
    assert _mean_turnover(w.iloc[10:]) < 0.95 * _mean_turnover(base.iloc[10:])


@pytest.mark.parametrize("name", list(VARIANTS))
def test_future_perturbation_does_not_change_past(name):
    s, e = _panel()
    t = 80
    base = long_short_weights(s, e)
    w0 = VARIANTS[name](s, e, base)
    s2 = s.copy()
    s2.iloc[t + 1:] = s2.iloc[t + 1:] * np.random.default_rng(3).uniform(0.2, 5.0, s2.iloc[t + 1:].shape)
    base2 = long_short_weights(s2, e)
    w1 = VARIANTS[name](s2, e, base2)
    pd.testing.assert_frame_equal(w0.iloc[: t + 1], w1.iloc[: t + 1])


def test_identity_parameters_reproduce_baseline():
    s, e = _panel()
    base = long_short_weights(s, e)
    for w in (
        ema_weights(s, e, alpha=1.0),
        buffer_weights(base, e, band_mult=0.0),
        hold_every_k(base, 1, e),
        overlap_weights(base, 1, e),
    ):
        pd.testing.assert_frame_equal(w, base, atol=1e-12, rtol=0)


def test_ema_scores_hand_values_and_reset():
    idx = pd.bdate_range("2010-01-04", periods=5)
    s = pd.DataFrame({"a": [1.0, 3.0, np.nan, 5.0, 9.0], "b": [0.0, 0.0, 0.0, 0.0, 0.0]}, index=idx)
    out = ema_scores(s, alpha=0.5)["a"].to_numpy()
    assert out[0] == 1.0
    assert out[1] == pytest.approx(0.5 * 3.0 + 0.5 * 1.0)
    assert np.isnan(out[2])
    assert out[3] == 5.0  # sau khoảng trống: đặt lại, không dùng trạng thái cũ
    assert out[4] == pytest.approx(0.5 * 9.0 + 0.5 * 5.0)
    # eligible loại ngày đầu -> EMA bắt đầu từ ngày hợp lệ đầu tiên
    e = pd.DataFrame(True, index=idx, columns=s.columns)
    e.iloc[0] = False
    assert np.isnan(ema_scores(s, e, alpha=0.5)["a"].iloc[0])
    assert ema_scores(s, e, alpha=0.5)["a"].iloc[1] == 3.0


def test_alpha_from_halflife():
    assert alpha_from_halflife(1.0) == pytest.approx(0.5)
    assert 0.5 ** (1 / 3) == pytest.approx(1 - alpha_from_halflife(3.0))
    with pytest.raises(ValueError):
        alpha_from_halflife(0)


def test_buffer_keeps_small_changes_and_trades_big_ones():
    idx = pd.bdate_range("2010-01-04", periods=3)
    cols = list("abcd")
    day1 = [0.3, 0.2, -0.2, -0.3]
    day2 = [0.258, 0.242, -0.408, -0.092]  # a, b đổi 0.042; c, d đổi 0.208
    tgt = pd.DataFrame([day1, day2, day2], index=idx, columns=cols)
    w = buffer_weights(tgt, band_mult=0.5)  # band = 0.5 / 4 = 0.125
    np.testing.assert_allclose(w.iloc[0].to_numpy(), day1, atol=1e-12)  # ngày 1: mọi mã vượt band so với 0
    assert w.iloc[1]["a"] == pytest.approx(0.3) and w.iloc[1]["b"] == pytest.approx(0.2)  # đổi nhỏ: giữ nguyên
    assert w.iloc[1]["c"] == pytest.approx(-0.408) and w.iloc[1]["d"] == pytest.approx(-0.092)  # đổi lớn: giao dịch
    assert abs(w.iloc[1].sum()) < 1e-12 and w.iloc[1].abs().sum() == pytest.approx(1.0)
    np.testing.assert_allclose(w.iloc[2].to_numpy(), w.iloc[1].to_numpy(), atol=1e-12)  # mục tiêu không đổi: không giao dịch


def test_buffer_first_book_equals_target_and_small_new_names_stay_out():
    idx = pd.bdate_range("2010-01-04", periods=2)
    cols = list("abcde")
    day1 = [0.3, 0.2, -0.2, -0.3, 0.0]  # e chưa có vị thế
    day2 = [0.3, 0.2, -0.2, -0.3, 0.02]  # e xuất hiện với mục tiêu nhỏ hơn band (0.5 / 5 = 0.1)
    tgt = pd.DataFrame([day1, day2], index=idx, columns=cols)
    w = buffer_weights(tgt, band_mult=0.5)
    np.testing.assert_allclose(w.iloc[0].to_numpy(), day1, atol=1e-12)  # ngày đầu: đúng mục tiêu, không để sổ rỗng
    assert w.iloc[1]["e"] == 0.0  # |0.02 - 0| <= band: chưa vào sổ
    np.testing.assert_allclose(w.iloc[1].to_numpy(), w.iloc[0].to_numpy(), atol=1e-12)


def test_buffer_large_band_with_rank_scores_does_not_empty_the_book():
    s, e = _panel()
    base = long_short_weights(s, e, transform="rank")
    w = buffer_weights(base, e, band_mult=5.0)
    assert (w.abs().sum(axis=1) > 0).all()


def test_buffer_forces_exit_of_ineligible_name():
    s, e = _panel()
    base = long_short_weights(s, e)
    w = buffer_weights(base, e, band_mult=50.0)  # band khổng lồ: chỉ thoát vì mất eligible
    assert w["s1"].iloc[60:].abs().max() < 1e-15
    assert w["s0"].iloc[30:50].abs().max() < 1e-15


def test_hold_every_k_is_constant_between_rebalances():
    s, e = _panel()
    e = pd.DataFrame(True, index=e.index, columns=e.columns)  # không đổi universe -> trọng số giữ y nguyên
    base = long_short_weights(s, e)
    w = hold_every_k(base, 5, e, offset=2)
    assert w.iloc[:2].abs().sum().sum() == 0
    for start in range(2, N_DAYS - 5, 5):
        block = w.iloc[start: start + 5]
        np.testing.assert_allclose(block.to_numpy(), np.tile(base.iloc[start].to_numpy(), (len(block), 1)), atol=1e-12)
    to = turnover(w).to_numpy()
    pos = np.arange(N_DAYS)
    hold_rows = (pos >= 3) & ((pos - 2) % 5 != 0)  # hàng giữa hai lần tái cân bằng
    assert (to[hold_rows] < 1e-9).all()
    assert (to[(pos >= 3) & ((pos - 2) % 5 == 0)] > 0.1).all()


def test_overlap_equals_manual_average():
    s, e = _panel()
    e = pd.DataFrame(True, index=e.index, columns=e.columns)
    base = long_short_weights(s, e)
    w = overlap_weights(base, 3, e)
    t = 50
    manual = base.iloc[t - 2: t + 1].mean()
    manual = (manual - manual.mean()) / (manual - manual.mean()).abs().sum()
    np.testing.assert_allclose(w.iloc[t].to_numpy(), manual.to_numpy(), atol=1e-12)
    assert w.iloc[:2].abs().sum().sum() == 0


def test_script45_grid_runs_on_synthetic_data():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "01_pipeline" / "45_turnover_reduction_dev.py"
    spec = importlib.util.spec_from_file_location("s45", path)
    s45 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s45)
    score, elig, fwd = s45.synthetic_inputs(n_days=300, n_names=40)
    windows = {"all": (str(score.index[0].date()), str(score.index[-1].date()))}
    summary, by_year, pnl, to = s45.run_grid({"SYN": lambda: score}, elig, fwd, score.index[-1], windows, "all", 50)
    assert len(summary) == len(s45.VARIANTS) * len(s45.TRANSFORMS)
    base = summary[(summary.variant == "base") & (summary["transform"] == "raw")]["mean_turnover"].iloc[0]
    ema = summary[(summary.variant == "ema_a0.3") & (summary["transform"] == "raw")]["mean_turnover"].iloc[0]
    assert ema < 0.6 * base
    assert set(pnl.columns) == set(to.columns)
    assert summary.loc[summary.variant == "base", "turnover_vs_base_pct"].abs().max() < 1e-9


def _load_s45():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "01_pipeline" / "45_turnover_reduction_dev.py"
    spec = importlib.util.spec_from_file_location("s45b", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_selected_alphas_parses_selection_csv(tmp_path):
    s45 = _load_s45()
    f = tmp_path / "selection_rank.csv"
    f.write_bytes(b"alpha,transform,sharpe,selected\r\nA,rank,1.0,True\r\nB,rank,0.9,False\r\nC,rank,0.8,True\r\n")
    assert s45.selected_alphas(f) == ["A", "C"]
    g = tmp_path / "selection_raw.csv"
    g.write_text("alpha,transform,sharpe,selected\nA,raw,1.0,False\n", encoding="utf-8")
    assert s45.selected_alphas(g) == []


def test_script45_combined_spec_base_equals_combined_weights_and_variants_reduce_turnover():
    s45 = _load_s45()
    score, elig, fwd = s45.synthetic_inputs(n_days=300, n_names=40)
    score2 = 0.5 * score + 0.5 * score.shift(1).fillna(0.0)

    def build(tf):
        return s45.combine_syn([long_short_weights(score, eligible=elig, transform=tf),
                                long_short_weights(score2, eligible=elig, transform=tf)])

    windows = {"all": (str(score.index[0].date()), str(score.index[-1].date()))}
    summary, by_year, pnl, to = s45.run_grid({"C01": s45.CombinedSpec(build)}, elig, fwd, score.index[-1], windows, "all", 30)
    assert len(summary) == len(s45.VARIANTS) * len(s45.TRANSFORMS)
    # nhãn danh mục gộp có 3 thành phần: alpha|transform|variant
    assert "C01|rank|base" in pnl.columns and "C01|raw|ema_a0.3" in pnl.columns
    base = summary[(summary["variant"] == "base") & (summary["transform"] == "rank")]["mean_turnover"].iloc[0]
    ema = summary[(summary["variant"] == "ema_a0.3") & (summary["transform"] == "rank")]["mean_turnover"].iloc[0]
    assert ema < 0.6 * base
    # đường cơ sở của danh mục gộp là đúng trọng số gộp
    w = build("rank")
    ref_to = turnover(w)
    active = w.abs().sum(axis=1) > 0
    ref_to = ref_to.where(active & active.shift(1, fill_value=False))
    assert base == pytest.approx(ref_to.mean(), rel=0.03)

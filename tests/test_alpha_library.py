"""Kiểm tra rò rỉ cho src.alpha.library (dữ liệu tổng hợp).

1. Perturbation: sửa dữ liệu sau ngày t không được đổi alpha tại các ngày <= t.
2. Split-invariance (quy tắc L2): ma trận adj_* được điều chỉnh lùi theo split xảy ra SAU t.
   Alpha tại t tính trên lịch sử đầy đủ phải bằng alpha tính trên lịch sử cắt tại t
   (khi đó split chưa xảy ra nên adj == giá thực). Test perturbation không bắt được lỗi này
   vì nó chỉ sửa giá tương lai, không sửa giá quá khứ đã bị điều chỉnh.
"""

import numpy as np
import pandas as pd
import pytest

from src.alpha import (
    alpha_5_day_reversal,
    alpha_amihud_21d,
    alpha_intraday_range_rev,
    alpha_rev_1d_decay3,
    alpha_vol_confirmed_rev,
    decay_linear,
    alpha_clv_pressure_delta9,
    alpha_mom_252_skip21_volnorm,
    alpha_open_vol_corr10,
    alpha_rev_21d_volnorm,
    alpha_vol_compression_yz,
    reversal_5d_return,
    reversal_5d_teacher,
)

N_DAYS, N_NAMES, SPLIT_DAY, SPLIT_RATIO = 320, 4, 290, 2.0


def _raw_bars(seed: int = 0) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2010-01-04", periods=N_DAYS)
    cols = [f"s{i}" for i in range(N_NAMES)]
    ret = rng.normal(0, 0.015, size=(N_DAYS, N_NAMES))
    close = 50.0 * np.exp(np.cumsum(ret, axis=0)) * np.array([1.0, 3.0, 0.5, 8.0])
    open_ = close * np.exp(rng.normal(0, 0.005, size=close.shape))
    high = np.maximum(open_, close) * np.exp(np.abs(rng.normal(0, 0.006, size=close.shape)))
    low = np.minimum(open_, close) * np.exp(-np.abs(rng.normal(0, 0.006, size=close.shape)))
    volume = rng.lognormal(13, 0.4, size=close.shape)
    mk = lambda a: pd.DataFrame(a, index=idx, columns=cols)
    return {"open": mk(open_), "high": mk(high), "low": mk(low), "close": mk(close), "volume": mk(volume)}


def _with_split(raw: dict[str, pd.DataFrame], name: str = "s1") -> dict[str, pd.DataFrame]:
    """Giá thực có split SPLIT_RATIO:1 tại SPLIT_DAY cho `name`, và ma trận adj_* điều chỉnh lùi."""
    out = {k: v.copy() for k, v in raw.items()}
    for f in ("open", "high", "low", "close"):
        out[f].iloc[SPLIT_DAY:, out[f].columns.get_loc(name)] /= SPLIT_RATIO
    out["volume"].iloc[SPLIT_DAY:, out["volume"].columns.get_loc(name)] *= SPLIT_RATIO
    for f in ("open", "high", "low", "close"):
        adj = out[f].copy()
        adj.iloc[:SPLIT_DAY, adj.columns.get_loc(name)] /= SPLIT_RATIO
        out[f"adj_{f}"] = adj
    adj_v = out["volume"].copy()
    adj_v.iloc[:SPLIT_DAY, adj_v.columns.get_loc(name)] *= SPLIT_RATIO
    out["adj_volume"] = adj_v
    return out


def _truncated_view(bars: dict[str, pd.DataFrame], t: int) -> dict[str, pd.DataFrame]:
    """Dữ liệu một người đứng ở ngày t < SPLIT_DAY nhìn thấy: split chưa xảy ra nên adj == giá thực."""
    view = {k: v.iloc[: t + 1].copy() for k, v in bars.items() if not k.startswith("adj_")}
    for f in ("open", "high", "low", "close", "volume"):
        view[f"adj_{f}"] = view[f].copy()
    return view


ALPHAS = {
    "H01_amihud_21d": lambda b: alpha_amihud_21d(b["adj_close"], b["adj_volume"]),
    "H02_5_day_reversal": lambda b: alpha_5_day_reversal(b["adj_close"], b["close"]),
    "H03_rev_1d_decay3": lambda b: alpha_rev_1d_decay3(b["adj_close"]),
    "H04_intraday_range_rev": lambda b: alpha_intraday_range_rev(
        b["adj_open"], b["adj_high"], b["adj_low"], b["adj_close"]
    ),
    "H05_vol_confirmed_rev": lambda b: alpha_vol_confirmed_rev(b["adj_close"], b["adj_volume"]),
    "A01_reversal_5d_teacher": lambda b: reversal_5d_teacher(b["adj_close"], b["close"]),
    "A02_reversal_5d_return": lambda b: reversal_5d_return(b["adj_close"]),
    "H06_vol_compression_yz": lambda b: alpha_vol_compression_yz(
        b["adj_open"], b["adj_high"], b["adj_low"], b["adj_close"]
    ),
    "H07_rev_21d_volnorm": lambda b: alpha_rev_21d_volnorm(b["adj_close"]),
    "H08_mom_252_skip21_volnorm": lambda b: alpha_mom_252_skip21_volnorm(b["adj_close"]),
    "H09_open_vol_corr10": lambda b: alpha_open_vol_corr10(b["adj_open"], b["adj_volume"]),
    "H10_clv_pressure_delta9": lambda b: alpha_clv_pressure_delta9(
        b["adj_high"], b["adj_low"], b["adj_close"], b["adj_volume"], b["volume"]
    ),
}


@pytest.mark.parametrize("name", list(ALPHAS))
def test_split_invariance(name):
    bars = _with_split(_raw_bars())
    full = ALPHAS[name](bars)
    t = SPLIT_DAY - 1  # ngày cuối trước split; cửa sổ dài nhất (252) vẫn đủ dữ liệu
    trunc = ALPHAS[name](_truncated_view(bars, t))
    a, b = full.iloc[t], trunc.iloc[t]
    assert b.notna().all(), f"{name}: alpha NaN trên dữ liệu đủ dài"
    np.testing.assert_allclose(a.to_numpy(), b.to_numpy(), rtol=1e-9, atol=1e-12)


def test_split_invariance_catches_legacy_h01_h02_h05_leaks():
    """Bản gốc của H01, H02, H05 (adj lẫn thô / chênh lệch $) phải thất bại ở kiểm tra split-invariance."""
    bars = _with_split(_raw_bars())
    t = SPLIT_DAY - 1
    legacy = {
        "H01": lambda b: ((b["adj_close"] / b["adj_close"].shift(1) - 1).abs()
                          / (b["adj_close"] * b["volume"])).rolling(21, min_periods=21).mean(),
        "H02": lambda b: (b["adj_close"].shift(5) - b["adj_close"].shift(1)) / 5.0,
        "H05": lambda b: np.sign(b["adj_volume"].diff(1)) * (-b["adj_close"].diff(1)),
    }
    for name, fn in legacy.items():
        full, trunc = fn(bars).iloc[t], fn(_truncated_view(bars, t)).iloc[t]
        assert not np.isclose(full["s1"], trunc["s1"], rtol=1e-6, atol=0.0), name


def test_split_invariance_catches_price_level_leak():
    """Bản A01 cũ (chênh lệch giá trên adj_close) phải thất bại ở cùng kiểm tra."""
    bars = _with_split(_raw_bars())
    t = SPLIT_DAY - 1
    leaky = lambda b: (b["adj_close"].shift(4) - b["adj_close"]) / 5.0
    full, trunc = leaky(bars).iloc[t], leaky(_truncated_view(bars, t)).iloc[t]
    assert not np.isclose(full["s1"], trunc["s1"])
    np.testing.assert_allclose(full.drop("s1"), trunc.drop("s1"))


@pytest.mark.parametrize("name", list(ALPHAS))
def test_future_perturbation_does_not_change_past(name):
    bars = _with_split(_raw_bars())
    t = 270
    base = ALPHAS[name](bars)
    rng = np.random.default_rng(7)
    shocked = {k: v.copy() for k, v in bars.items()}
    for k, v in shocked.items():
        v.iloc[t + 1 :] = v.iloc[t + 1 :].to_numpy() * rng.uniform(0.5, 2.0, size=v.iloc[t + 1 :].shape)
    pert = ALPHAS[name](shocked)
    pd.testing.assert_frame_equal(base.iloc[: t + 1], pert.iloc[: t + 1])


def test_reversal_5d_teacher_uses_price_at_t_scale():
    # Không split: adj == close -> đúng công thức (price[-5] - price[-1]) / 5
    bars = _raw_bars()
    a = reversal_5d_teacher(bars["close"], bars["close"])
    expected = (bars["close"].shift(4) - bars["close"]) / 5.0
    pd.testing.assert_frame_equal(a, expected)


def test_h06_h10_hand_values():
    idx = pd.bdate_range("2010-01-04", periods=12)
    c = pd.DataFrame({"x": np.arange(10.0, 22.0)}, index=idx)
    h, l = c + 1.0, c - 1.0
    v = pd.DataFrame({"x": np.full(12, 100.0)}, index=idx)
    # CLV = ((C-L) - (H-C)) / (H-L) = 0 -> pressure = 0 -> H10 = 0
    h10 = alpha_clv_pressure_delta9(h, l, c, v, v)
    assert h10.iloc[:9, 0].isna().all() and h10.iloc[9:, 0].eq(0).all()
    v2 = pd.DataFrame({"x": np.arange(1.0, 13.0)}, index=idx)
    h09 = alpha_open_vol_corr10(c, v2)
    assert h09.iloc[:9, 0].isna().all()
    assert h09.iloc[9, 0] == pytest.approx(-1.0)  # open và volume tăng tuyến tính cùng nhau


def test_rank_feature_transform_is_per_day():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "01_pipeline" / "42_walk_forward_rank_features_dev.py"
    spec = importlib.util.spec_from_file_location("s42", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    df = pd.DataFrame({
        "date": pd.to_datetime(["2010-01-04"] * 3 + ["2010-01-05"] * 2),
        "f": [1.0, 3.0, 2.0, 100.0, np.nan],
    })
    r = mod.daily_rank_features(df, ["f"])["f"].to_numpy()
    np.testing.assert_allclose(r, [1 / 3 - 0.5, 0.5, 2 / 3 - 0.5, 0.5, 0.0])
    # Đổi dữ liệu ngày sau không ảnh hưởng ngày trước
    df2 = df.copy()
    df2.loc[3, "f"] = -5.0
    np.testing.assert_allclose(mod.daily_rank_features(df2, ["f"])["f"].to_numpy()[:3], r[:3])


def test_h01_h05_hand_values():
    idx = pd.bdate_range("2010-01-04", periods=30)
    c = pd.DataFrame({"x": np.full(30, 10.0)}, index=idx)
    v = pd.DataFrame({"x": np.full(30, 100.0)}, index=idx)
    # H04: C=11, O=10, H=12, L=9 -> -(11-10)/(12-9) = -1/3; H = L -> NaN
    o, h, l, cc = c.copy(), c + 2.0, c - 1.0, c + 1.0
    assert alpha_intraday_range_rev(o, h, l, cc).iloc[0, 0] == pytest.approx(-1.0 / 3.0)
    assert np.isnan(alpha_intraday_range_rev(o, o, o, cc).iloc[0, 0])
    # H05: giá +10% và khối lượng tăng -> -0.10; khối lượng giảm -> +0.10; khối lượng không đổi -> 0
    p = pd.DataFrame({"x": [100.0, 110.0, 121.0]}, index=idx[:3])
    vol = pd.DataFrame({"x": [1.0, 2.0, 1.0]}, index=idx[:3])
    r = alpha_vol_confirmed_rev(p, vol)["x"]
    assert np.isnan(r.iloc[0]) and r.iloc[1] == pytest.approx(-0.10) and r.iloc[2] == pytest.approx(0.10)
    # H02 không split: (C[t-5] - C[t-1]) / 5
    lin = pd.DataFrame({"x": np.arange(10.0, 40.0)}, index=idx)
    out = alpha_5_day_reversal(lin, lin)["x"]
    assert out.iloc[:5].isna().all() and out.iloc[5] == pytest.approx((10.0 - 14.0) / 5.0)
    # H01: |r| không đổi / dollar volume không đổi -> đúng giá trị sau 21 quan sát (22 phiên cần cho 21 lợi suất)
    g = pd.DataFrame({"x": 100.0 * 1.01 ** np.arange(30)}, index=idx)
    a = alpha_amihud_21d(g, v)["x"]
    assert a.iloc[:21].isna().all() and a.iloc[21] == pytest.approx((0.01 / (g["x"] * 100.0)).iloc[1:22].mean())


def test_decay_linear_weights_and_nan_propagation():
    idx = pd.bdate_range("2010-01-04", periods=5)
    x = pd.DataFrame({"x": [1.0, 2.0, 3.0, np.nan, 5.0]}, index=idx)
    d = decay_linear(x, 3)["x"]
    assert np.isnan(d.iloc[0]) and np.isnan(d.iloc[1])
    assert d.iloc[2] == pytest.approx((3 * 3 + 2 * 2 + 1 * 1) / 6.0)  # lag0 nặng nhất
    assert d.iloc[3:].isna().all()  # thiếu một phiên trong cửa sổ -> NaN, không lấp 0

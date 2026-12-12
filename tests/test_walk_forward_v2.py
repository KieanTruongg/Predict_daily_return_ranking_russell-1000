"""Unit tests (dữ liệu giả) cho lịch walk-forward v2 và rank feature theo ngày."""

import numpy as np
import pandas as pd
import pytest

from src.models.walk_forward_v2 import daily_rank_features, fold_sessions


def _calendar():
    sessions = pd.DatetimeIndex(["2003-12-30", "2003-12-31", "2004-01-02", "2004-12-30", "2004-12-31",
                                 "2005-01-03", "2005-06-01", "2005-12-30", "2006-01-03"])
    next_of = {sessions[i]: sessions[i + 1] for i in range(len(sessions) - 1)}
    return sessions, next_of


def test_fold_purges_train_rows_whose_label_falls_in_validation_year():
    sessions, next_of = _calendar()
    train, pred = fold_sessions(sessions, next_of, 2005, train_start=pd.Timestamp("2003-01-01"))
    # 2004-12-31 có nhãn t+1 = 2005-01-03 (năm validation) -> bị purge khỏi train
    assert pd.Timestamp("2004-12-31") not in train
    assert pd.Timestamp("2004-12-30") in train
    assert train.max() < pd.Timestamp("2005-01-01")


def test_fold_predicts_every_session_of_the_year_including_year_end():
    sessions, next_of = _calendar()
    _, pred = fold_sessions(sessions, next_of, 2005, train_start=pd.Timestamp("2003-01-01"))
    assert list(pred) == list(pd.DatetimeIndex(["2005-01-03", "2005-06-01", "2005-12-30"]))


def test_daily_rank_features_is_cross_sectional_and_centered():
    df = pd.DataFrame({
        "date": pd.to_datetime(["2010-01-04"] * 3 + ["2010-01-05"] * 2),
        "x": [10.0, 30.0, 20.0, 1000.0, np.nan],
    })
    out = daily_rank_features(df, ["x"])["x"].to_numpy()
    np.testing.assert_allclose(out[:3], [1 / 3 - 0.5, 1.0 - 0.5, 2 / 3 - 0.5])
    # Ngày 2: một mã duy nhất có giá trị -> rank 1.0 - 0.5; NaN -> 0 (không lấy thông tin ngày khác)
    np.testing.assert_allclose(out[3:], [0.5, 0.0])


def test_features_16_extends_13_and_matches_spec_order():
    from src.models.walk_forward_v2 import FEATURES_13, FEATURES_16

    assert len(FEATURES_16) == 16 and len(set(FEATURES_16)) == 16
    assert set(FEATURES_13) <= set(FEATURES_16)
    assert set(FEATURES_16) - set(FEATURES_13) == {"vol_parkinson_20d", "ret_intraday", "ret_overnight"}
    # Thứ tự theo docs/specifications/features_v1.md (mục 1).
    assert [f for f in FEATURES_16 if f in FEATURES_13] == [f for f in FEATURES_13]

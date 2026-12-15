"""LambdaMART on leak-free ridge feature matrix (no shared-26 / no FM01).

Single train (≤ TRAIN_END) → OOS predict. Fail-closed if LightGBM missing.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.data.ridge_features import RIDGE_FEATURE_NAMES, cs_zscore_long, load_ridge_feature_frame
from src.data.returns import forward_returns
from src.data.split import TRAIN_END
from src.methods.base import RESULTS, Method

LGBM_RANKER_PARAMS = {
    "objective": "lambdarank",
    "metric": "ndcg",
    "eval_at": [50, 100],
    "label_gain": list(range(10)),
    "n_estimators": 300,
    "learning_rate": 0.05,
    "num_leaves": 15,
    "max_depth": 4,
    "min_child_samples": 200,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "reg_alpha": 1.0,
    "reg_lambda": 10.0,
    "random_state": 42,
    "verbosity": -1,
}


def _regime_features(close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Simple market regime features broadcast to all names (internal panel only)."""
    mkt = close.mean(axis=1)
    ret = mkt.pct_change()
    vol = ret.rolling(21, min_periods=10).std()
    mom = mkt / mkt.shift(63) - 1.0
    ones = close * 0.0 + 1.0
    return {
        "reg_vol21": ones.mul(vol, axis=0),
        "reg_mom63": ones.mul(mom, axis=0),
        "reg_ret1": ones.mul(ret, axis=0),
    }


def _decile_grades(fwd: pd.DataFrame) -> pd.DataFrame:
    """Day-wise forward-return deciles in {0..9}."""
    pct = fwd.rank(axis=1, pct=True)
    return (pct * 10).clip(upper=9.999).floordiv(1)


class LambdaMartMethod(Method):
    method_id = "lambdamart"
    portfolio = "dollar_neutral"

    def __init__(self, use_regime: bool = True) -> None:
        self.use_regime = use_regime
        self.model = None
        self.feature_names: list[str] = []
        self.backend: str = "none"
        self._X: pd.DataFrame | None = None

    def _design(self, panels: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, list[str]]:
        X = load_ridge_feature_frame(panels, use_cache=panels["close"].shape[1] > 500)
        names = [n for n in RIDGE_FEATURE_NAMES if n in X.columns]
        if self.use_regime:
            reg = _regime_features(panels["close"])
            pieces = []
            for n, panel in sorted(reg.items()):
                s = panel.stack(future_stack=True).rename(n)
                s.index = s.index.set_names(["date", "company_id"])
                pieces.append(s)
            R = pd.concat(pieces, axis=1).reset_index()
            X = X.merge(R, on=["date", "company_id"], how="left")
            names = names + sorted(reg)
        return X, names

    def fit(self, panels: dict[str, pd.DataFrame], lib: dict[str, pd.DataFrame] | None = None) -> None:
        del lib
        try:
            import lightgbm as lgb
        except Exception as e:
            raise RuntimeError("lightgbm required for real LambdaMART (LGBMRanker)") from e

        X, names = self._design(panels)
        self.feature_names = names
        self._X = X

        fwd = forward_returns(panels["close"], 1)
        grade = _decile_grades(fwd)
        ylong = grade.stack(future_stack=True).rename("y_grade")
        ylong.index = ylong.index.set_names(["date", "company_id"])
        data = X.merge(ylong.reset_index(), on=["date", "company_id"], how="inner")
        data = data[data["date"] <= TRAIN_END].dropna(subset=names + ["y_grade"])
        data = data.sort_values(["date", "company_id"])
        if len(data) > 1_000_000:
            dates = data["date"].drop_duplicates().sample(
                n=max(1, int(1_000_000 / max(data.groupby("date").size().mean(), 1))),
                random_state=42,
            )
            data = data[data["date"].isin(dates)].sort_values(["date", "company_id"])

        # CS z-score cross-sectional ridge features only (regime cols are day-constants)
        ridge_names = [n for n in names if n in RIDGE_FEATURE_NAMES]
        data = cs_zscore_long(data, ridge_names)
        data = data.dropna(subset=names + ["y_grade"])
        data = data.sort_values(["date", "company_id"]).reset_index(drop=True)

        uniq_dates = data["date"].drop_duplicates().tolist()
        n_dates = len(uniq_dates)
        split_i = max(int(n_dates * 0.8), 1)
        train_dates = set(uniq_dates[:split_i])
        valid_dates = set(uniq_dates[split_i:])
        train = data[data["date"].isin(train_dates)]
        valid = data[data["date"].isin(valid_dates)]

        Xtr = train[names].to_numpy(dtype=float)
        ytr = train["y_grade"].to_numpy(dtype=int)
        gtr = train.groupby("date", sort=False).size().to_numpy(dtype=np.int32)

        n_est = int(LGBM_RANKER_PARAMS["n_estimators"])
        if len(valid) and len(valid_dates) >= 2:
            Xva = valid[names].to_numpy(dtype=float)
            yva = valid["y_grade"].to_numpy(dtype=int)
            gva = valid.groupby("date", sort=False).size().to_numpy(dtype=np.int32)
            probe = lgb.LGBMRanker(**LGBM_RANKER_PARAMS)
            probe.fit(
                Xtr,
                ytr,
                group=gtr,
                eval_set=[(Xva, yva)],
                eval_group=[gva],
                callbacks=[lgb.early_stopping(50, verbose=False)],
            )
            best = int(getattr(probe, "best_iteration_", 0) or 0)
            n_est = max(best, 50)
        # Refit on full train chronologically ordered sample with chosen trees
        Xall = data[names].to_numpy(dtype=float)
        yall = data["y_grade"].to_numpy(dtype=int)
        gall = data.groupby("date", sort=False).size().to_numpy(dtype=np.int32)
        params = {**LGBM_RANKER_PARAMS, "n_estimators": n_est}
        self.model = lgb.LGBMRanker(**params)
        self.model.fit(Xall, yall, group=gall)
        self.backend = "lgbm_ranker"
        print(
            f"  lambdamart backend={self.backend} features={len(names)} n_estimators={n_est}",
            flush=True,
        )

    def predict(self, panels: dict[str, pd.DataFrame]) -> pd.DataFrame:
        assert self.model is not None
        if self._X is not None:
            X = self._X
            names = self.feature_names
        else:
            X, names = self._design(panels)
        ridge_names = [n for n in names if n in RIDGE_FEATURE_NAMES]
        X = X.dropna(subset=names)
        Xz = cs_zscore_long(X, ridge_names)
        Xz = Xz.dropna(subset=names)
        pred = self.model.predict(Xz[names].to_numpy(dtype=float))
        Xz = Xz.assign(score=pred)
        return Xz.pivot(index="date", columns="company_id", values="score").sort_index()

    def run_oos(self, *, max_companies: int | None = None) -> dict:
        metrics = super().run_oos(max_companies=max_companies)
        metrics["backend"] = self.backend
        metrics["use_regime"] = self.use_regime
        metrics["n_features"] = len(self.feature_names)
        metrics["feature_set"] = "ridge_leakfree"
        out = RESULTS / "output" / self.method_id / "oos_metrics.json"
        out.write_text(json.dumps(metrics, indent=2, default=str) + "\n")
        return metrics

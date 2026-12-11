"""Regime-conditioned meta-model: combiners + walk-forward LTR (Response_2 M2–M5)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from dath.pit_mask import apply_pit_mask

ModelType = Literal["ridge", "lgbm_pointwise", "lambdamart"]


@dataclass
class WalkForwardConfig:
    first_oos_year: int = 2010
    last_oos_year: int = 2023
    purge_days: int = 5
    embargo_days: int = 10
    icir_window: int = 126
    ridge_alpha: float = 1000.0
    random_state: int = 42
    n_estimators: int = 200
    learning_rate: float = 0.05


def cs_rank_center(panel: pd.DataFrame, mask: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional percentile rank centered at 0 (uniform ≈ [-0.5, 0.5])."""
    x = apply_pit_mask(panel, mask)
    ranked = x.rank(axis=1, pct=True) - 0.5
    return ranked.fillna(0.0).where(mask.astype(bool))


def rank_alpha_library(
    alphas: dict[str, pd.DataFrame], mask: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    return {k: cs_rank_center(v, mask) for k, v in alphas.items()}


def build_labels(
    fwd_ret: pd.DataFrame,
    close: pd.DataFrame,
    mask: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Vol-scaled excess forward return (y_cont) and decile grades 0..9 (y_grade)."""
    m = mask.astype(bool)
    fwd = apply_pit_mask(fwd_ret, m)
    ret = close / close.shift(1) - 1.0
    vol = ret.rolling(21, min_periods=10).std()
    vol = apply_pit_mask(vol, m)
    floor = vol.quantile(0.10, axis=1)
    vol_f = vol.clip(lower=floor, axis=0)
    excess = fwd.sub(fwd.mean(axis=1), axis=0)
    y_cont = excess / vol_f.replace(0.0, np.nan)
    y_cont = y_cont.where(m)

    # Decile grades among active PIT names each day
    y_grade = y_cont.rank(axis=1, pct=True)
    y_grade = (y_grade * 10).clip(upper=9.999).floordiv(1).astype("float")
    y_grade = y_grade.where(m)
    return y_cont, y_grade


def combine_equal_weight(
    ranked_alphas: dict[str, pd.DataFrame], pit_mask: pd.DataFrame
) -> pd.DataFrame:
    acc = None
    for panel in ranked_alphas.values():
        acc = panel.copy() if acc is None else acc.add(panel, fill_value=0.0)
    out = acc / max(1, len(ranked_alphas))
    return out.where(pit_mask.astype(bool))


def combine_rolling_icir(
    ranked_alphas: dict[str, pd.DataFrame],
    fwd_ret: pd.DataFrame,
    pit_mask: pd.DataFrame,
    window: int = 126,
    lag: int = 2,
) -> pd.DataFrame:
    """Causal trailing IC-IR combiner; lag>=2 so Delay-1 labels never leak into day-t weights."""
    mask = pit_mask.astype(bool)
    ret_rank = fwd_ret.where(mask).rank(axis=1, pct=True) - 0.5
    daily_ics = {}
    for name, panel in ranked_alphas.items():
        num = (panel * ret_rank).sum(axis=1)
        den = np.sqrt((panel.pow(2).sum(axis=1)) * (ret_rank.pow(2).sum(axis=1))).replace(0.0, np.nan)
        daily_ics[name] = (num / den).fillna(0.0)
    ic_df = pd.DataFrame(daily_ics, index=fwd_ret.index).shift(lag)
    ic_mean = ic_df.rolling(window, min_periods=21).mean()
    ic_std = ic_df.rolling(window, min_periods=21).std().replace(0.0, np.nan)
    ic_ir = (ic_mean / (ic_std + 1e-6)).clip(lower=0.0).fillna(1.0 / len(ranked_alphas))
    w_norm = ic_ir.div(ic_ir.sum(axis=1).replace(0.0, 1.0), axis=0)
    w_shrunk = 0.80 * w_norm + 0.20 * (1.0 / len(ranked_alphas))
    combined = pd.DataFrame(0.0, index=fwd_ret.index, columns=fwd_ret.columns)
    for name, panel in ranked_alphas.items():
        combined = combined.add(panel.mul(w_shrunk[name], axis=0), fill_value=0.0)
    return combined.where(mask)


def _assemble_long_dataset(
    ranked_alphas: dict[str, pd.DataFrame],
    regimes: pd.DataFrame,
    y_cont: pd.DataFrame,
    y_grade: pd.DataFrame,
    pit_mask: pd.DataFrame,
    use_regime: bool,
    date_slice: pd.Index,
    require_target: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, pd.MultiIndex]:
    """Stack active PIT rows → (X, y_cont, y_grade, group_counts, multi_index)."""
    sub_mask = pit_mask.loc[date_slice].astype(bool)
    if require_target:
        valid_mask = sub_mask & y_cont.loc[date_slice].notna() & y_grade.loc[date_slice].notna()
    else:
        valid_mask = sub_mask

    stack_mask = valid_mask.stack()
    active_idx = stack_mask[stack_mask].index
    if len(active_idx) == 0:
        empty = np.empty((0, 1))
        return empty, np.empty(0), np.empty(0, dtype=int), np.empty(0, dtype=int), active_idx

    alpha_names = list(ranked_alphas.keys())
    cols: list[np.ndarray] = []
    alpha_2d: dict[str, np.ndarray] = {}
    for name in alpha_names:
        s = (
            ranked_alphas[name]
            .loc[date_slice]
            .stack()
            .reindex(active_idx)
            .fillna(0.0)
            .to_numpy(dtype=np.float32)
        )
        alpha_2d[name] = s
        cols.append(s)

    if use_regime:
        date_level = active_idx.get_level_values(0)
        reg_sub = regimes.reindex(date_level).fillna(0.0)
        for r_col in regimes.columns:
            cols.append(reg_sub[r_col].to_numpy(dtype=np.float32))
        m1 = reg_sub["M1_mkt_vol_yz"].to_numpy(dtype=np.float32)
        m2 = reg_sub["M2_mkt_disp"].to_numpy(dtype=np.float32)
        for name in alpha_names:
            cols.append(alpha_2d[name] * m1)
            cols.append(alpha_2d[name] * m2)

    X = np.column_stack(cols)
    if require_target:
        y_c = y_cont.loc[date_slice].stack().reindex(active_idx).to_numpy(dtype=np.float32)
        y_g = y_grade.loc[date_slice].stack().reindex(active_idx).fillna(0).to_numpy(dtype=np.int32)
    else:
        y_c = np.zeros(len(active_idx), dtype=np.float32)
        y_g = np.zeros(len(active_idx), dtype=np.int32)

    # Group sizes in chronological order of dates present in active_idx
    date_level = active_idx.get_level_values(0)
    group_counts = pd.Series(1, index=date_level).groupby(level=0, sort=False).sum().to_numpy(dtype=np.int32)
    return X, y_c, y_g, group_counts, active_idx


def parse_oof_years(env_value: str | None, cfg: WalkForwardConfig) -> tuple[int, int]:
    if not env_value:
        return cfg.first_oos_year, cfg.last_oos_year
    env_value = env_value.strip()
    if "-" in env_value:
        a, b = env_value.split("-", 1)
        return int(a), int(b)
    y = int(env_value)
    return y, y


def run_walk_forward_meta(
    ranked_alphas: dict[str, pd.DataFrame],
    regimes: pd.DataFrame,
    y_cont: pd.DataFrame,
    y_grade: pd.DataFrame,
    pit_mask: pd.DataFrame,
    model_type: ModelType = "lambdamart",
    use_regime: bool = True,
    cfg: WalkForwardConfig | None = None,
    first_year: int | None = None,
    last_year: int | None = None,
) -> pd.DataFrame:
    """Purged expanding walk-forward OOF score panel (date × ticker)."""
    import lightgbm as lgb
    from sklearn.linear_model import Ridge

    cfg = cfg or WalkForwardConfig()
    y0 = first_year if first_year is not None else cfg.first_oos_year
    y1 = last_year if last_year is not None else cfg.last_oos_year
    dates = pit_mask.index
    oof_scores = pd.DataFrame(np.nan, index=pit_mask.index, columns=pit_mask.columns)

    for test_year in range(y0, y1 + 1):
        test_dates = dates[dates.year == test_year]
        if len(test_dates) == 0:
            continue
        pre_test_dates = dates[dates < test_dates[0]]
        if len(pre_test_dates) < 504:
            continue

        usable_pre = pre_test_dates[: -cfg.purge_days] if cfg.purge_days > 0 else pre_test_dates
        val_year = test_year - 1
        val_dates_raw = usable_pre[usable_pre.year == val_year]
        train_dates_raw = usable_pre[usable_pre.year < val_year]
        train_dates = (
            train_dates_raw[: -cfg.purge_days] if len(train_dates_raw) > cfg.purge_days else train_dates_raw
        )
        val_dates = (
            val_dates_raw[cfg.embargo_days :] if len(val_dates_raw) > cfg.embargo_days else val_dates_raw
        )

        X_tr, yc_tr, yg_tr, grp_tr, _ = _assemble_long_dataset(
            ranked_alphas, regimes, y_cont, y_grade, pit_mask, use_regime, train_dates, True
        )
        X_va, yc_va, yg_va, grp_va, _ = _assemble_long_dataset(
            ranked_alphas, regimes, y_cont, y_grade, pit_mask, use_regime, val_dates, True
        )
        X_te, _, _, _, idx_te = _assemble_long_dataset(
            ranked_alphas, regimes, y_cont, y_grade, pit_mask, use_regime, test_dates, False
        )
        if len(X_tr) == 0 or len(X_te) == 0:
            print(f"  skip {test_year}: empty train/test")
            continue
        print(
            f"  {model_type} year={test_year} train={len(X_tr):,} val={len(X_va):,} test={len(X_te):,}",
            flush=True,
        )

        if model_type == "ridge":
            X_fit = np.vstack([X_tr, X_va]) if len(X_va) > 0 else X_tr
            y_fit = np.concatenate([yc_tr, yc_va]) if len(yc_va) > 0 else yc_tr
            model = Ridge(alpha=cfg.ridge_alpha, random_state=cfg.random_state)
            model.fit(X_fit, y_fit)
            preds = model.predict(X_te)
        elif model_type == "lgbm_pointwise":
            model = lgb.LGBMRegressor(
                objective="regression",
                n_estimators=cfg.n_estimators,
                learning_rate=cfg.learning_rate,
                num_leaves=15,
                max_depth=4,
                min_child_samples=200,
                subsample=0.8,
                colsample_bytree=0.8,
                reg_alpha=1.0,
                reg_lambda=10.0,
                random_state=cfg.random_state,
                n_jobs=-1,
                verbose=-1,
            )
            fit_kwargs: dict = {}
            if len(X_va) > 0:
                fit_kwargs["eval_set"] = [(X_va, yc_va)]
                fit_kwargs["callbacks"] = [lgb.early_stopping(stopping_rounds=30, verbose=False)]
            model.fit(X_tr, yc_tr, **fit_kwargs)
            preds = model.predict(X_te)
        elif model_type == "lambdamart":
            model = lgb.LGBMRanker(
                objective="lambdarank",
                metric="ndcg",
                ndcg_eval_at=[50, 100],
                label_gain=list(range(10)),
                n_estimators=cfg.n_estimators,
                learning_rate=cfg.learning_rate,
                num_leaves=15,
                max_depth=4,
                min_child_samples=200,
                subsample=0.8,
                colsample_bytree=0.8,
                reg_alpha=1.0,
                reg_lambda=10.0,
                random_state=cfg.random_state,
                n_jobs=-1,
                verbose=-1,
            )
            fit_kwargs = {"group": grp_tr}
            if len(X_va) > 0 and grp_va.sum() == len(X_va):
                fit_kwargs["eval_set"] = [(X_va, yg_va)]
                fit_kwargs["eval_group"] = [grp_va]
                fit_kwargs["callbacks"] = [lgb.early_stopping(stopping_rounds=30, verbose=False)]
            model.fit(X_tr, yg_tr, **fit_kwargs)
            preds = model.predict(X_te)
        else:
            raise ValueError(f"Unknown model_type: {model_type}")

        pred_series = pd.Series(preds, index=idx_te)
        # MultiIndex (date, ticker) → wide
        wide = pred_series.unstack()
        oof_scores.loc[wide.index, wide.columns] = wide

    return oof_scores.where(pit_mask.astype(bool))

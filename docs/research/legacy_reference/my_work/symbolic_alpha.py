"""Budgeted panel genetic programming for orthogonal symbolic alphas (Response_2 P7)."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from dath.meta_model import cs_rank_center
from dath.pit_mask import apply_pit_mask

UNARY = ("neg", "abs", "cs_rank", "ts_mean5", "ts_delta5", "ts_std10")
BINARY = ("add", "sub", "mul", "pdiv")
TERMINALS = (
    "RET_1D",
    "RET_5D",
    "INTRADAY",
    "OVERNIGHT",
    "REL_VOL",
    "RANGE_HL",
    "CLV",
    "VOL_21D",
)


@dataclass
class SymbolicGPConfig:
    pop_size: int = 24
    generations: int = 6
    max_depth: int = 3
    n_discover: int = 2
    tournament_k: int = 3
    corr_threshold: float = 0.25
    lambda_corr: float = 2.0
    # Keep small vs typical |RankIC|≈0.01 so depth is a tie-breaker, not the objective
    lambda_depth: float = 0.002
    random_state: int = 42
    # Speed: evaluate Rank IC on every Nth day
    ic_stride: int = 5


def build_terminals(ohlcv: dict[str, pd.DataFrame], mask: pd.DataFrame) -> dict[str, pd.DataFrame]:
    close = ohlcv["adj_close"]
    open_ = ohlcv["open"]
    high = ohlcv["high"]
    low = ohlcv["low"]
    volume = ohlcv["volume"]
    ret1 = close / close.shift(1) - 1.0
    raw = {
        "RET_1D": ret1,
        "RET_5D": close / close.shift(5) - 1.0,
        "INTRADAY": close / open_ - 1.0,
        "OVERNIGHT": open_ / close.shift(1) - 1.0,
        "REL_VOL": volume / volume.rolling(21, min_periods=5).mean(),
        "RANGE_HL": (high - low) / close.replace(0, np.nan),
        "CLV": ((close - low) - (high - close)) / (high - low).replace(0, np.nan),
        "VOL_21D": ret1.rolling(21, min_periods=10).std(),
    }
    return {k: cs_rank_center(v, mask) for k, v in raw.items()}


def _node_to_dict(node: Any) -> Any:
    if isinstance(node, str):
        return node
    op, kids = node[0], node[1:]
    return {"op": op, "args": [_node_to_dict(k) for k in kids]}


def _dict_to_node(d: Any) -> Any:
    if isinstance(d, str):
        return d
    return (d["op"], *[_dict_to_node(a) for a in d["args"]])


def formula_str(node: Any) -> str:
    if isinstance(node, str):
        return node
    op, *kids = node
    return f"{op}({', '.join(formula_str(k) for k in kids)})"


def eval_ast(node: Any, terminals: dict[str, pd.DataFrame], mask: pd.DataFrame) -> pd.DataFrame:
    if isinstance(node, str):
        return terminals[node]
    op, *kids = node
    args = [eval_ast(k, terminals, mask) for k in kids]
    if op == "add":
        return args[0].add(args[1], fill_value=0.0)
    if op == "sub":
        return args[0].sub(args[1], fill_value=0.0)
    if op == "mul":
        return args[0].mul(args[1], fill_value=0.0)
    if op == "pdiv":
        den = args[1].replace(0, np.nan)
        return args[0] / den
    if op == "neg":
        return -args[0]
    if op == "abs":
        return args[0].abs()
    if op == "cs_rank":
        return cs_rank_center(args[0], mask)
    if op == "ts_mean5":
        return args[0].rolling(5, min_periods=2).mean()
    if op == "ts_delta5":
        return args[0].diff(5)
    if op == "ts_std10":
        return args[0].rolling(10, min_periods=3).std()
    raise ValueError(op)


def _mean_rank_ic(scores: pd.DataFrame, fwd: pd.DataFrame, mask: pd.DataFrame, stride: int) -> tuple[float, float]:
    idx = mask.index.intersection(scores.index).intersection(fwd.index)
    s = apply_pit_mask(scores.reindex(index=idx), mask.reindex(index=idx))
    r = apply_pit_mask(fwd.reindex(index=idx), mask.reindex(index=idx))
    ics = []
    dates = s.index[:: max(stride, 1)]
    for dt in dates:
        si = s.loc[dt]
        ri = r.loc[dt]
        m = si.notna() & ri.notna()
        if int(m.sum()) < 30:
            continue
        a = si[m].rank()
        b = ri[m].rank()
        c = a.corr(b)
        if c is not None and np.isfinite(c):
            ics.append(float(c))
    if not ics:
        return 0.0, 0.0
    arr = np.asarray(ics, dtype=float)
    mu = float(arr.mean())
    sd = float(arr.std(ddof=0))
    return mu, (mu / sd if sd > 1e-12 else 0.0)


def _mean_abs_cs_corr(a: pd.DataFrame, b: pd.DataFrame, mask: pd.DataFrame, stride: int) -> float:
    idx = mask.index.intersection(a.index).intersection(b.index)
    aa = apply_pit_mask(a.reindex(index=idx), mask.reindex(index=idx))
    bb = apply_pit_mask(b.reindex(index=idx), mask.reindex(index=idx))
    vals = []
    for dt in aa.index[:: max(stride, 1)]:
        x = aa.loc[dt]
        y = bb.loc[dt]
        m = x.notna() & y.notna()
        if int(m.sum()) < 30:
            continue
        c = x[m].corr(y[m])
        if c is not None and np.isfinite(c):
            vals.append(abs(float(c)))
    return float(np.mean(vals)) if vals else 0.0


class OrthogonalSymbolicDiscoverer:
    def __init__(self, cfg: SymbolicGPConfig | None = None):
        self.cfg = cfg or SymbolicGPConfig()
        env_pop = os.environ.get("DATH_GP_POP")
        env_gen = os.environ.get("DATH_GP_GEN")
        if env_pop:
            self.cfg.pop_size = int(env_pop)
        if env_gen:
            self.cfg.generations = int(env_gen)
        self.rng = np.random.default_rng(self.cfg.random_state)

    def _random_tree(self, depth: int = 0) -> Any:
        if depth >= self.cfg.max_depth or (depth > 0 and self.rng.random() < 0.3):
            return str(self.rng.choice(TERMINALS))
        if self.rng.random() < 0.45:
            op = str(self.rng.choice(UNARY))
            return (op, self._random_tree(depth + 1))
        op = str(self.rng.choice(BINARY))
        return (op, self._random_tree(depth + 1), self._random_tree(depth + 1))

    def _depth(self, node: Any) -> int:
        if isinstance(node, str):
            return 1
        return 1 + max(self._depth(k) for k in node[1:])

    def _mutate(self, node: Any, depth: int = 0) -> Any:
        if self.rng.random() < 0.25 or isinstance(node, str):
            return self._random_tree(depth)
        op, *kids = node
        i = int(self.rng.integers(0, len(kids)))
        kids = list(kids)
        kids[i] = self._mutate(kids[i], depth + 1)
        return (op, *kids)

    def _crossover(self, a: Any, b: Any) -> Any:
        if isinstance(a, str) or self.rng.random() < 0.2:
            return copy.deepcopy(b)
        op, *kids = a
        kids = list(kids)
        i = int(self.rng.integers(0, len(kids)))
        kids[i] = self._crossover(kids[i], b)
        return (op, *kids)

    def _fitness(
        self,
        node: Any,
        terminals: dict[str, pd.DataFrame],
        fwd: pd.DataFrame,
        mask: pd.DataFrame,
        refs: list[pd.DataFrame],
    ) -> tuple[float, Any, float, float]:
        try:
            # Restrict terminals to fitness window for speed + index alignment
            term_w = {k: v.reindex(index=mask.index) for k, v in terminals.items()}
            panel = eval_ast(node, term_w, mask)
            ranked = cs_rank_center(panel, mask)
        except Exception:
            return -1e9, node, 0.0, 1.0
        ic, icir = _mean_rank_ic(ranked, fwd, mask, self.cfg.ic_stride)
        oriented = node
        if ic < 0:
            oriented = ("neg", node)
            ranked = -ranked
            ic, icir = -ic, -icir
        max_corr = 0.0
        for ref in refs:
            max_corr = max(max_corr, _mean_abs_cs_corr(ranked, ref, mask, self.cfg.ic_stride))
        pen = self.cfg.lambda_corr * max(0.0, max_corr - self.cfg.corr_threshold)
        fit = abs(ic) + 0.15 * abs(icir) - pen - self.cfg.lambda_depth * self._depth(oriented)
        return fit, oriented, ic, max_corr

    def discover_and_freeze(
        self,
        ohlcv: dict[str, pd.DataFrame],
        fwd_ret: pd.DataFrame,
        pit_mask: pd.DataFrame,
        existing_alphas: dict[str, pd.DataFrame],
        freeze_json_path: Path,
    ) -> tuple[dict[str, pd.DataFrame], list[dict]]:
        mask = pit_mask.astype(bool)
        terminals = build_terminals(ohlcv, mask)
        dates = mask.index
        tr_dates = dates[dates.year <= 2017]
        va_dates = dates[(dates.year >= 2018) & (dates.year <= 2023)]

        refs = [cs_rank_center(v, mask) for v in existing_alphas.values()]
        discovered: dict[str, pd.DataFrame] = {}
        records: list[dict] = []

        for idx in range(1, self.cfg.n_discover + 1):
            print(f"Discovering S0{idx} (pop={self.cfg.pop_size}, gen={self.cfg.generations})...", flush=True)
            pop = [self._random_tree() for _ in range(self.cfg.pop_size)]
            best_fit, best_node, best_ic, best_corr = -1e9, pop[0], 0.0, 0.0

            for g in range(self.cfg.generations):
                scored = []
                for tree in pop:
                    fit, oriented, ic, mcorr = self._fitness(
                        tree, terminals, fwd_ret.loc[tr_dates], mask.loc[tr_dates], refs
                    )
                    scored.append((fit, oriented, ic, mcorr))
                    if fit > best_fit:
                        best_fit, best_node, best_ic, best_corr = fit, oriented, ic, mcorr
                scored.sort(key=lambda x: x[0], reverse=True)
                print(f"  gen {g+1}/{self.cfg.generations} best_fit={scored[0][0]:.4f} ic={scored[0][2]:.4f}", flush=True)
                next_pop = [copy.deepcopy(x[1]) for x in scored[:4]]
                while len(next_pop) < self.cfg.pop_size:
                    def _tournament() -> Any:
                        idxs = [int(i) for i in self.rng.choice(
                            len(scored), size=min(self.cfg.tournament_k, len(scored)), replace=False
                        )]
                        best_i = max(idxs, key=lambda i: scored[i][0])
                        return scored[best_i][1]

                    p1 = _tournament()
                    if self.rng.random() < 0.6:
                        child = self._crossover(p1, _tournament())
                    else:
                        child = self._mutate(p1)
                    next_pop.append(child)
                pop = next_pop

            full = cs_rank_center(eval_ast(best_node, terminals, mask), mask)
            val_ic, _ = _mean_rank_ic(full.loc[va_dates], fwd_ret.loc[va_dates], mask.loc[va_dates], self.cfg.ic_stride)
            name = f"S0{idx}_sym_gp"
            discovered[name] = full
            refs.append(full)
            records.append(
                {
                    "alpha_name": name,
                    "formula": formula_str(best_node),
                    "train_rank_ic": round(float(best_ic), 5),
                    "val_rank_ic_2018_2023": round(float(val_ic), 5),
                    "max_abs_corr_with_library": round(float(best_corr), 4),
                    "ast": _node_to_dict(best_node),
                }
            )

        freeze_json_path.parent.mkdir(parents=True, exist_ok=True)
        freeze_json_path.write_text(json.dumps(records, indent=2))
        return discovered, records


def evolve_symbolic_alphas(
    ohlcv: dict[str, pd.DataFrame],
    mask: pd.DataFrame,
    hand_alphas: dict[str, pd.DataFrame],
    *,
    n_alphas: int = 2,
    fwd_ret: pd.DataFrame | None = None,
    freeze_json_path: Path | None = None,
) -> dict[str, pd.DataFrame]:
    from dath.config import OUTPUT_DIR
    from dath.data_loader import forward_returns_from_adj_close

    fwd = fwd_ret if fwd_ret is not None else forward_returns_from_adj_close(ohlcv["adj_close"], 1)
    cfg = SymbolicGPConfig(n_discover=n_alphas)
    path = freeze_json_path or (OUTPUT_DIR / "symbolic_formulas_frozen.json")
    panels, _ = OrthogonalSymbolicDiscoverer(cfg).discover_and_freeze(
        ohlcv, fwd, mask, hand_alphas, path
    )
    return panels


def load_frozen_symbolic_panels(
    ohlcv: dict[str, pd.DataFrame],
    mask: pd.DataFrame,
    freeze_json_path: Path,
) -> dict[str, pd.DataFrame]:
    records = json.loads(Path(freeze_json_path).read_text())
    terminals = build_terminals(ohlcv, mask)
    out = {}
    for rec in records:
        node = _dict_to_node(rec["ast"])
        out[rec["alpha_name"]] = cs_rank_center(eval_ast(node, terminals, mask), mask)
    return out

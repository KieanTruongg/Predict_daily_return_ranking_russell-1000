"""
src.evaluation
==============
Đánh giá alpha close-to-close trên development data (checkpoint v2).
"""

from src.evaluation.pnl import (
    DevWindowViolation,
    block_bootstrap_ci,
    daily_pnl,
    daily_rank_ic,
    decile_spread,
    forward_returns_from_close,
    summarize_by_year,
    summarize_pnl,
)

__all__ = [
    "DevWindowViolation",
    "block_bootstrap_ci",
    "daily_pnl",
    "daily_rank_ic",
    "decile_spread",
    "forward_returns_from_close",
    "summarize_by_year",
    "summarize_pnl",
]

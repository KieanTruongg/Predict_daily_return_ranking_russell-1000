"""
src.portfolio
=============
Công cụ giảm turnover trên danh mục long–short (việc T3): EMA score, dải đệm, giữ vị thế k ngày, tranche gối nhau.
Và các cách chuyển score thành position (src.portfolio.position).
"""

from src.portfolio.position import METHODS, position_weights, split_leg_weights, trailing_vol
from src.portfolio.smoothing import (
    alpha_from_halflife,
    buffer_weights,
    ema_scores,
    ema_weights,
    hold_every_k,
    overlap_weights,
)

__all__ = [
    "METHODS",
    "position_weights",
    "split_leg_weights",
    "trailing_vol",
    "alpha_from_halflife",
    "ema_scores",
    "ema_weights",
    "buffer_weights",
    "hold_every_k",
    "overlap_weights",
]

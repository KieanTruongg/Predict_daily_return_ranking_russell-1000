from __future__ import annotations

import numpy as np
import pandas as pd

from dath.alphas import cross_sectional_demean
from dath.pit_mask import apply_pit_mask


def scores_to_weights(
    scores: pd.DataFrame,
    mask: pd.DataFrame,
    *,
    gross_exposure: float = 1.0,
    winsor_q: float | None = 0.01,
) -> pd.DataFrame:
    """Map raw alpha scores to dollar-neutral long-short weights.

    Steps: PIT mask → optional winsorize → demean → scale so sum(|w|)=gross_exposure.
    """
    x = apply_pit_mask(scores, mask)
    if winsor_q is not None and 0 < winsor_q < 0.5:
        lo = x.quantile(winsor_q, axis=1)
        hi = x.quantile(1.0 - winsor_q, axis=1)
        x = x.clip(lower=lo, upper=hi, axis=0)

    demeaned = cross_sectional_demean(x, mask=None)  # already masked
    abs_sum = demeaned.abs().sum(axis=1).replace(0, np.nan)
    weights = demeaned.div(abs_sum, axis=0) * gross_exposure
    return weights.fillna(0.0)

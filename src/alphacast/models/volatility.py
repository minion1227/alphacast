"""GARCH(1,1) volatility forecasts (arch package) for risk bands."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd


def garch_sigma(close: pd.Series, horizon: int, lookback: int = 365) -> float:
    """Forecast std-dev of the h-day log return using GARCH(1,1) with Student-t errors."""
    from arch import arch_model

    r = np.log(close).diff().dropna().tail(lookback) * 100
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = arch_model(r, mean="Constant", vol="GARCH", p=1, q=1, dist="t").fit(disp="off")
        var = res.forecast(horizon=horizon, reindex=False).variance.iloc[-1].sum()
    return float(np.sqrt(var) / 100)

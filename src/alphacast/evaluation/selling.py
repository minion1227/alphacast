"""Miner sell-timing backtest.

A miner receives alpha emissions every day and must decide when to swap them
to TAO. Does the forecaster help? We replay the out-of-fold period (forecasts
made without seeing the future) and compare strategies by total TAO received.

Swaps are executed against the subnet pool with constant-product price impact
(``tao_out = tao_in * a / (alpha_in + a)``), so batching large sells is penalised.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from alphacast.config import Settings
from alphacast.storage import artifacts

log = logging.getLogger(__name__)


def swap_alpha_for_tao(alpha: float, tao_in: float, alpha_in: float) -> float:
    return tao_in * alpha / (alpha_in + alpha) if alpha > 0 else 0.0


def simulate(days: pd.DataFrame, signal: pd.Series | None, daily_alpha: float, max_hold: int,
             threshold: float, mode: str) -> tuple[float, pd.Series]:
    """mode: daily | weekly | hold | signal"""
    inventory, age, received = 0.0, 0, []
    n = len(days)
    for i, row in enumerate(days.itertuples()):
        inventory += daily_alpha
        age += 1
        last = i == n - 1
        if mode == "daily":
            sell = True
        elif mode == "weekly":
            sell = age >= 7
        elif mode == "hold":
            sell = last
        else:
            sell = not (signal.iloc[i] > threshold) or age >= max_hold
        tao = swap_alpha_for_tao(inventory, row.tao_in, row.alpha_in) if (sell or last) else 0.0
        if sell or last:
            inventory, age = 0.0, 0
        received.append(tao)
    s = pd.Series(received, index=days["date"]).cumsum()
    return float(s.iloc[-1]), s


def run(settings: Settings, horizon: int = 7, daily_alpha: float = 500.0, max_hold: int = 14,
        threshold: float = 0.0) -> dict:
    daily = pd.read_parquet(settings.processed_dir / "silver_daily.parquet")
    oof = pd.read_parquet(settings.artifacts_dir / "oof_predictions.parquet")
    stack = oof[(oof["model"] == "stack_nnls") & (oof["horizon"] == horizon)][["date", "y_pred", "y_true"]]
    days = daily.merge(stack, on="date", how="inner").sort_values("date").reset_index(drop=True)
    if days.empty:
        raise RuntimeError("no overlapping OOF predictions - run `alphacast train` first")

    # oracle: perfect knowledge of the realised forward return (upper bound)
    strategies = {
        "sell_daily": ("daily", None),
        "sell_weekly": ("weekly", None),
        "hold_until_end": ("hold", None),
        "model_guided": ("signal", days["y_pred"]),
        "oracle_upper_bound": ("signal", days["y_true"]),
    }
    totals, curves = {}, {}
    for name, (mode, sig) in strategies.items():
        totals[name], curves[name] = simulate(days, sig, daily_alpha, max_hold, threshold, mode)
    base = totals["sell_daily"]
    summary = {
        "horizon": horizon, "daily_alpha": daily_alpha, "max_hold_days": max_hold,
        "period": [str(days["date"].min().date()), str(days["date"].max().date())],
        "days": len(days),
        "tao_received": totals,
        "vs_sell_daily_pct": {k: 100 * (v / base - 1) for k, v in totals.items()},
    }
    pd.DataFrame(curves).reset_index().to_parquet(settings.artifacts_dir / "selling_curves.parquet", index=False)
    artifacts.save_json(settings, "selling_backtest.json", summary)
    for k, v in summary["vs_sell_daily_pct"].items():
        log.info("  %-20s %10.2f TAO  (%+.2f%% vs sell_daily)", k, totals[k], v)
    return summary


def threshold_sweep(settings: Settings, thresholds=np.linspace(-0.02, 0.05, 15)) -> pd.DataFrame:
    rows = [{"threshold": t, **run(settings, threshold=t)["vs_sell_daily_pct"]} for t in thresholds]
    return pd.DataFrame(rows)

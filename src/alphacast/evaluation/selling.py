"""Miner sell-timing replay.

A miner receives alpha emissions every day and must decide when to swap them to TAO. The replay
runs over the out-of-fold period (signals made without seeing the future) and compares rules by
the TAO they receive. It is a replay of one subnet over one period, not a proof of an optimal
policy, so every result also comes with a robustness grid.

Timing convention (the same as the forecasts'): the decision for day D uses the forecast from
D's close, which is the day's last pool snapshot. That forecast exists only after the snapshot,
so a sale is executed at a later snapshot: by default the first one after it (``delay=1``,
about four hours later), which is also after the daily job publishes its forecast.

Swaps go through the subnet pool with constant-product price impact
(``tao_out = tao_in * a / (alpha_in + a)``), so batching large sells is penalised, and an
optional proportional fee and fixed cost per sale.

Rules: sell daily, sell weekly, hold until the end, hold while the point model's 7-day forecast
is positive, hold while the headline distribution gives better-than-even odds of a rise, and the
**seven-day sign oracle**: the same hold rule fed the *realised* sign of the 7-day return. The
oracle is one rule with hindsight, not an upper bound: it sells the whole inventory at once and
is capped at a 14-day hold, and other schedules (partial sales, for one) could do better.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from alphacast.config import Settings
from alphacast.evaluation.probabilistic import QCOLS, prob_up
from alphacast.storage import artifacts

log = logging.getLogger(__name__)

RULES = ["sell_daily", "sell_weekly", "hold_until_end", "model_guided", "dist_guided", "sign_oracle_7d"]


def swap_alpha_for_tao(alpha: float, tao_in: float, alpha_in: float) -> float:
    return tao_in * alpha / (alpha_in + alpha) if alpha > 0 else 0.0


def simulate(days: pd.DataFrame, signal: pd.Series | None, daily_alpha: float, max_hold: int,
             threshold: float, mode: str, fee_pct: float = 0.0, fixed_cost: float = 0.0) -> tuple[float, pd.Series, int, pd.Series]:
    """mode: daily | weekly | hold | signal. ``days`` carries the execution reserves (tao_x, alpha_x).

    Returns (TAO received, cumulative TAO received per day, number of sales, value per day). The value is
    the TAO received so far plus the alpha still held, priced as if sold into that day's pool (after the
    fee): rules that hold can then be compared with rules that sell on any day, not only at the end."""
    inventory, age, received, value, sales = 0.0, 0, [], [], 0
    n = len(days)
    tao_x, alpha_x = days["tao_x"].to_numpy(), days["alpha_x"].to_numpy()
    sig = None if signal is None else np.asarray(signal, dtype=float)
    for i in range(n):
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
            sell = not (sig[i] > threshold) or age >= max_hold
        tao = 0.0
        if sell or last:
            tao = swap_alpha_for_tao(inventory, tao_x[i], alpha_x[i]) * (1 - fee_pct / 100) - fixed_cost
            inventory, age, sales = 0.0, 0, sales + 1
        received.append(tao)
        value.append(swap_alpha_for_tao(inventory, tao_x[i], alpha_x[i]) * (1 - fee_pct / 100))
    s = pd.Series(received, index=days["date"]).cumsum()
    return float(s.iloc[-1]), s, sales, s + pd.Series(value, index=days["date"])


def _execution_reserves(days: pd.DataFrame, snaps: pd.DataFrame, delay: int) -> pd.DataFrame:
    """Attach the pool reserves of the snapshot ``delay`` snapshots after each day's close."""
    snaps = snaps.sort_values("timestamp").reset_index(drop=True)
    day = snaps["timestamp"].dt.floor("D")
    close_idx = snaps.groupby(day).tail(1)
    pos = pd.Series(close_idx.index.to_numpy(), index=day.loc[close_idx.index].to_numpy())
    x = pos.reindex(days["date"].to_numpy()).to_numpy() + delay
    ok = ~np.isnan(x) & (x < len(snaps))
    out = days.loc[ok].copy()
    xi = x[ok].astype(int)
    out["tao_x"], out["alpha_x"] = snaps["tao_in"].to_numpy()[xi], snaps["alpha_in"].to_numpy()[xi]
    out["exec_time"] = snaps["timestamp"].to_numpy()[xi]
    return out.reset_index(drop=True)


def _signals(days: pd.DataFrame) -> dict[str, tuple[str, pd.Series | None]]:
    rules = {"sell_daily": ("daily", None), "sell_weekly": ("weekly", None), "hold_until_end": ("hold", None),
             "model_guided": ("signal", days["y_pred"]), "sign_oracle_7d": ("signal", days["y_true"])}
    if "p_up_dist" in days and days["p_up_dist"].notna().all():
        rules["dist_guided"] = ("signal", days["p_up_dist"] - 0.5)
    return rules


def replay(days: pd.DataFrame, daily_alpha: float = 500.0, max_hold: int = 14, threshold: float = 0.0,
           fee_pct: float = 0.0, fixed_cost: float = 0.0) -> dict:
    out = {}
    for name, (mode, sig) in _signals(days).items():
        tao, curve, sales, value = simulate(days, sig, daily_alpha, max_hold, threshold, mode, fee_pct, fixed_cost)
        out[name] = {"tao": tao, "curve": curve, "sales": sales, "value": value}
    return out


def _vs_daily(res: dict) -> dict:
    base = res["sell_daily"]["tao"]
    return {k: 100 * (v["tao"] / base - 1) for k, v in res.items()}


def load_days(settings: Settings, horizon: int = 7) -> tuple[pd.DataFrame, pd.DataFrame]:
    daily = pd.read_parquet(settings.processed_dir / "silver_daily.parquet")
    snaps = pd.read_parquet(settings.processed_dir / "silver_intraday.parquet",
                            columns=["timestamp", "block", "tao_in", "alpha_in"])
    snaps["timestamp"] = pd.to_datetime(snaps["timestamp"], utc=True)
    oof = pd.read_parquet(settings.artifacts_dir / "oof_predictions.parquet")
    stack = oof[(oof["model"] == "stack_nnls") & (oof["horizon"] == horizon)][["date", "y_pred", "y_true"]]
    days = daily[["date"]].merge(stack, on="date", how="inner").sort_values("date").reset_index(drop=True)
    po = settings.artifacts_dir / "prob_oof.parquet"
    if po.exists():
        p = pd.read_parquet(po)
        p = p[(p["model"] == "combo_crps") & (p["freq"] == "1d") & (p["horizon"] == horizon)]
        days = days.merge(p[["date"]].assign(p_up_dist=prob_up(p[QCOLS].to_numpy())), on="date", how="left")
    if days.empty:
        raise RuntimeError("no overlapping OOF predictions - run `alphacast train` first")
    return days, snaps


def run(settings: Settings, horizon: int = 7, daily_alpha: float = 500.0, max_hold: int = 14,
        threshold: float = 0.0, delay: int = 1) -> dict:
    days0, snaps = load_days(settings, horizon)
    days = _execution_reserves(days0, snaps, delay)
    days = days[days["p_up_dist"].notna()].reset_index(drop=True) if "p_up_dist" in days else days
    res = replay(days, daily_alpha, max_hold, threshold)
    totals = {k: v["tao"] for k, v in res.items()}
    # break-even fixed cost per sale: the per-sale cost at which a rule with fewer sales would draw
    # level with selling daily (positive = how much daily selling can absorb)
    d = res["sell_daily"]
    breakeven = {k: (d["tao"] - v["tao"]) / (d["sales"] - v["sales"]) if d["sales"] > v["sales"] else None
                 for k, v in res.items() if k != "sell_daily"}

    scenarios = []
    for kind, values, kw in [("fee_pct", [0.0, 0.05, 0.3, 1.0], "fee_pct"),
                             ("daily_alpha", [50.0, 500.0, 5000.0], "daily_alpha")]:
        for v in values:
            args = {"daily_alpha": daily_alpha, "max_hold": max_hold, "threshold": threshold} | {kw: v}
            scenarios.append({"kind": kind, "value": v, "vs_sell_daily_pct": _vs_daily(replay(days, **args))})
    for dl in (0, 1, 6):
        dd = _execution_reserves(days0, snaps, dl)
        dd = dd[dd["date"].isin(days["date"])].reset_index(drop=True)
        scenarios.append({"kind": "delay_snapshots", "value": dl,
                          "vs_sell_daily_pct": _vs_daily(replay(dd, daily_alpha, max_hold, threshold))})

    # different start dates: every 30 days, each run to the end of the period (at least 90 days)
    starts = []
    for s in range(0, len(days) - 90, 30):
        r = _vs_daily(replay(days.iloc[s:].reset_index(drop=True), daily_alpha, max_hold, threshold))
        starts.append({"start": str(pd.Timestamp(days["date"].iloc[s]).date()), "vs_sell_daily_pct": r})
    rules = [k for k in totals if k != "sell_daily"]
    start_summary = {k: {"beats_daily": int(sum(s["vs_sell_daily_pct"][k] > 0 for s in starts)),
                         "median_vs_daily_pct": float(np.median([s["vs_sell_daily_pct"][k] for s in starts]))}
                     for k in rules}
    grid = [*(s["vs_sell_daily_pct"] for s in scenarios), *(s["vs_sell_daily_pct"] for s in starts)]
    daily_best = sum(all(v["sell_daily"] >= v[k] for k in v if k != "sign_oracle_7d") for v in grid)

    summary = {
        "horizon": horizon, "daily_alpha": daily_alpha, "max_hold_days": max_hold, "delay_snapshots": delay,
        "execution": "first pool snapshot after the forecast exists (about 4h after the daily close)",
        "period": [str(days["date"].min().date()), str(days["date"].max().date())], "days": len(days),
        "tao_received": totals, "sales": {k: v["sales"] for k, v in res.items()},
        "vs_sell_daily_pct": _vs_daily(res), "breakeven_cost_per_sale_tao": breakeven,
        "robustness": {"scenarios": scenarios, "start_dates": starts, "start_summary": start_summary,
                       "n_cases": len(grid), "sell_daily_best_non_oracle": int(daily_best)},
    }
    # per day and rule: cumulative TAO received, and the value (received + unsold alpha at that day's pool)
    pd.DataFrame({**{k: v["curve"] for k, v in res.items()}, **{f"{k}:value": v["value"] for k, v in res.items()}}) \
        .reset_index().to_parquet(settings.artifacts_dir / "selling_curves.parquet", index=False)
    artifacts.save_json(settings, "selling_backtest.json", summary)
    for k, v in summary["vs_sell_daily_pct"].items():
        log.info("  %-16s %10.2f TAO  (%+.2f%% vs sell_daily, %d sales)", k, totals[k], v, res[k]["sales"])
    log.info("  sell_daily beat every non-oracle rule in %d of %d robustness cases", daily_best, len(grid))
    return summary


def threshold_sweep(settings: Settings, thresholds=np.linspace(-0.02, 0.05, 15)) -> pd.DataFrame:
    rows = [{"threshold": t, **run(settings, threshold=t)["vs_sell_daily_pct"]} for t in thresholds]
    return pd.DataFrame(rows)

"""Backtest replays: the headline model's out-of-sample forecasts, in prices, for the dashboard.

The walk-forward backtest (``prob_oof.parquet``) holds every model's quantile forecasts as log returns,
each made from data before its origin. The dashboard's "Replay a forecast" page needs only the headline
model, a few quantile levels and the recent origins, in TAO per alpha: this module derives that slim
table, written next to the backtest by ``alphacast train-prob`` and carried in the snapshot.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphacast.evaluation.probabilistic import qcol

HEADLINE = "combo_crps"
LEVELS = (0.025, 0.1, 0.5, 0.9, 0.975)
KEEP = {"1d": 150, "4h": 180}  # most recent origins per grid: about five months of days, thirty days of 4-hour bars


def frame(oof: pd.DataFrame, model: str = HEADLINE, keep: dict[str, int] | None = None) -> pd.DataFrame:
    """One row per (freq, origin, horizon): the origin close, the forecast quantiles and the realised price.

    Prices are ``close * exp(log return)``. ``realised`` is missing until the target has been observed.
    """
    keep = keep or KEEP
    cols = [qcol(lv) for lv in LEVELS]
    d = oof.loc[oof["model"] == model, ["freq", "date", "horizon", "close", "y_true", *cols]].copy()
    parts = []
    for fq, g in d.groupby("freq", sort=True):
        origins = np.sort(g["date"].unique())[-keep.get(fq, 0):] if keep.get(fq, 0) else []
        g = g[g["date"].isin(origins)]
        out = pd.DataFrame({"freq": fq, "origin": g["date"], "horizon": g["horizon"].astype(int),
                            "close": g["close"], "realised": g["close"] * np.exp(g["y_true"])})
        for c in cols:
            out[c] = g["close"] * np.exp(g[c])
        parts.append(out)
    if not parts:
        return pd.DataFrame(columns=["freq", "origin", "horizon", "close", "realised", *cols])
    return pd.concat(parts).sort_values(["freq", "origin", "horizon"]).reset_index(drop=True)


def _sig(v: float, n: int = 5) -> float | None:
    return None if v is None or not np.isfinite(v) else float(f"{v:.{n}g}")


def bundle(rep: pd.DataFrame) -> dict:
    """Columnar form for the web bundle: per grid, origins with their close, then per horizon the
    quantiles (``LEVELS``) and the realised price (null until observed)."""
    out: dict = {"levels": list(LEVELS)}
    cols = [qcol(lv) for lv in LEVELS]
    for fq, g in rep.groupby("freq", sort=True):
        hs = sorted(int(h) for h in g["horizon"].unique())
        origins = sorted(g["origin"].unique())
        idx = g.set_index(["origin", "horizon"])
        t, c, q, y = [], [], [], []
        for o in origins:
            ts = pd.Timestamp(o)
            t.append(ts.strftime("%Y-%m-%d") if fq == "1d" else ts.strftime("%Y-%m-%dT%H:%M:%SZ"))
            rows = idx.loc[o]
            c.append(_sig(float(rows["close"].iloc[0]), 6))
            q.append([[_sig(float(rows.at[h, k])) for k in cols] if h in rows.index else None for h in hs])
            y.append([_sig(float(rows.at[h, "realised"])) if h in rows.index else None for h in hs])
        out[fq] = {"h": hs, "t": t, "c": c, "q": q, "y": y}
    return out

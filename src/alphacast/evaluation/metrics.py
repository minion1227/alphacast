"""Forecast evaluation metrics and significance tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import brier_score_loss, roc_auc_score


def diebold_mariano(e_model: np.ndarray, e_bench: np.ndarray, horizon: int) -> tuple[float, float]:
    """One-sided DM test (H1: model has lower squared error than benchmark).

    Uses a Newey-West long-run variance with h-1 lags, since overlapping
    h-day targets make loss differentials autocorrelated.
    """
    return dm_from_losses(e_model**2, e_bench**2, horizon)


def dm_from_losses(loss_model: np.ndarray, loss_bench: np.ndarray, horizon: int, two_sided: bool = False,
                   lags: int | None = None) -> tuple[float, float]:
    """DM test on any per-observation loss.

    One-sided by default (H1: model loss < benchmark loss); ``two_sided`` tests H1: the losses
    differ. The Newey-West long-run variance uses Bartlett weights over ``lags`` lags
    (default h-1, the minimum for overlapping h-step targets).
    """
    d = np.asarray(loss_model, dtype=float) - np.asarray(loss_bench, dtype=float)
    d = d[~np.isnan(d)]
    n = len(d)
    if n < 10 or np.allclose(d, 0):
        return np.nan, np.nan
    L = horizon - 1 if lags is None else lags
    dc = d - d.mean()
    lrv = dc @ dc / n
    for lag in range(1, L + 1):
        lrv += 2 * (1 - lag / (L + 1)) * (dc[lag:] @ dc[:-lag]) / n
    if lrv <= 0:
        return np.nan, np.nan
    dm = d.mean() / np.sqrt(lrv / n)
    p = 2 * stats.t.sf(abs(dm), df=n - 1) if two_sided else stats.t.cdf(dm, df=n - 1)
    return float(dm), float(p)


def regression_metrics(y: np.ndarray, p: np.ndarray, horizon: int) -> dict:
    m = ~np.isnan(y) & ~np.isnan(p)
    y, p = y[m], p[m]
    err, rw_err = y - p, y  # random walk predicts 0
    nz = p != 0
    hits = int((np.sign(p[nz]) == np.sign(y[nz])).sum())
    dm, pval = diebold_mariano(err, rw_err, horizon)
    return {
        "n": int(len(y)),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "mae": float(np.mean(np.abs(err))),
        "r2_oos_vs_rw": float(1 - (err**2).sum() / (rw_err**2).sum()),
        "directional_accuracy": float(hits / nz.sum()) if nz.sum() else np.nan,
        "direction_binom_pvalue": float(stats.binomtest(hits, int(nz.sum()), 0.5, alternative="greater").pvalue)
        if nz.sum() else np.nan,
        "dm_stat_vs_rw": dm,
        "dm_pvalue_vs_rw": pval,
    }


def classification_metrics(y: np.ndarray, prob: np.ndarray) -> dict:
    m = ~np.isnan(y) & ~np.isnan(prob)
    up = (y[m] > 0).astype(int)
    prob = prob[m]
    return {
        "n": int(m.sum()),
        "roc_auc": float(roc_auc_score(up, prob)) if len(np.unique(up)) > 1 else np.nan,
        "brier": float(brier_score_loss(up, prob)),
        "brier_climatology": float(brier_score_loss(up, np.full(len(up), up.mean()))),
        "directional_accuracy": float(((prob > 0.5).astype(int) == up).mean()),
    }


def score_oof(oof: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (h, model, kind), g in oof.groupby(["horizon", "model", "kind"]):
        y, p = g["y_true"].to_numpy(float), g["y_pred"].to_numpy(float)
        met = classification_metrics(y, p) if kind == "classifier" else regression_metrics(y, p, int(h))
        rows.append({"horizon": int(h), "model": model, "kind": kind, **met})
    return pd.DataFrame(rows).sort_values(["horizon", "kind", "rmse"], na_position="last").reset_index(drop=True)


def score_by_regime(oof: pd.DataFrame, regimes: pd.Series) -> pd.DataFrame:
    """RMSE per (horizon, model, protocol regime) - does skill survive regime changes?"""
    df = oof[oof["kind"] == "regressor"].copy()
    df["regime"] = df["row"].map(regimes)
    g = df.assign(se=(df["y_true"] - df["y_pred"]) ** 2).groupby(["horizon", "regime", "model"])["se"]
    return g.mean().pow(0.5).rename("rmse").reset_index()

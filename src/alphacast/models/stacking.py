"""Stacked ensemble over base-learner out-of-fold predictions.

Meta-learner: non-negative least squares (``scipy.optimize.nnls``) without an
intercept. Because the random-walk forecast is 0, NNLS weights that sum to < 1
mean "shrink the models toward the random walk" - a useful property when the
signal-to-noise ratio is as low as it is for a thinly traded subnet token.

Honest evaluation: the stack's prediction for fold k uses weights fitted only
on OOF predictions from folds < k (a second, nested walk-forward). Folds before
``min_meta_folds`` fall back to an equal-weight average.

Prediction intervals: split-conformal on the stack's own recent OOF residuals
(distribution-free), reported next to a GARCH(1,1) volatility forecast.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import nnls


def fit_weights(P: np.ndarray, y: np.ndarray) -> np.ndarray:
    mask = ~np.isnan(P).any(axis=1) & ~np.isnan(y)
    if mask.sum() < 10:
        return np.full(P.shape[1], 1.0 / P.shape[1])
    w, _ = nnls(P[mask], y[mask])
    return w


def nested_stack(oof: pd.DataFrame, base_models: list[str], horizon: int,
                 min_meta_folds: int = 3) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (stack OOF predictions, per-fold weights) for one horizon."""
    wide = oof[oof["model"].isin(base_models)].pivot_table(index=["date", "row", "fold"], columns="model",
                                                             values="y_pred").reset_index()
    y = oof.drop_duplicates("row").set_index("row")["y_true"]
    wide["y_true"] = wide["row"].map(y)
    preds, weights = [], []
    for k in sorted(wide["fold"].unique()):
        cur = wide[wide["fold"] == k]
        # embargo: only meta-train on rows whose targets were realised before this fold starts
        hist = wide[(wide["fold"] < k) & (wide["row"] <= cur["row"].min() - horizon)]
        if hist["fold"].nunique() >= min_meta_folds:
            w = fit_weights(hist[base_models].to_numpy(), hist["y_true"].to_numpy())
        else:
            w = np.full(len(base_models), 1.0 / len(base_models))
        P = cur[base_models].to_numpy()
        preds.append(pd.DataFrame({"date": cur["date"], "row": cur["row"], "fold": k,
                                   "y_true": cur["y_true"], "y_pred": np.nan_to_num(P) @ w}))
        weights.append({"fold": k, **dict(zip(base_models, w, strict=True))})
    return pd.concat(preds, ignore_index=True), pd.DataFrame(weights)


def equal_weight(oof: pd.DataFrame, base_models: list[str]) -> pd.DataFrame:
    sub = oof[oof["model"].isin(base_models)]
    return (sub.groupby(["date", "row", "fold"], as_index=False)
               .agg(y_true=("y_true", "first"), y_pred=("y_pred", "mean")))


def conformal_quantiles(residuals: np.ndarray, levels=(0.8, 0.95)) -> dict:
    """Absolute-residual conformal quantiles (finite-sample corrected)."""
    r = np.abs(residuals)
    r = r[~np.isnan(r)]
    n = len(r)
    out = {}
    for lv in levels:
        q = min(1.0, np.ceil((n + 1) * lv) / n) if n else 1.0
        out[lv] = float(np.quantile(r, q)) if n else np.nan
    return out


def rolling_conformal_coverage(stack_oof: pd.DataFrame, horizon: int, level: float = 0.8,
                               window: int = 120) -> float:
    """Empirical coverage when each day's interval is calibrated only on realised past residuals."""
    s = stack_oof.sort_values("date")
    res = (s["y_true"] - s["y_pred"]).to_numpy()
    hits = []
    for i in range(30 + horizon, len(res)):
        past = res[max(0, i - horizon - window) : i - horizon + 1]
        q = conformal_quantiles(past, (level,))[level]
        hits.append(abs(res[i]) <= q)
    return float(np.mean(hits)) if hits else np.nan

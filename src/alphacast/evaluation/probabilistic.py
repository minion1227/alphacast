"""Scoring rules for probabilistic (quantile) forecasts.

A forecast here is a set of quantiles of the h-step log return. The headline
score is the CRPS (continuous ranked probability score), approximated from the
quantiles as ``2 * integral of pinball loss over levels``. CRPS rewards *both*
calibration (the stated 80% range really contains 80% of outcomes) and
sharpness (ranges as narrow as possible); for a point forecast it reduces to
absolute error, so it is directly comparable with MAE.

Skill is reported against ``rw_historical`` - a random walk with the trailing
historical spread of h-step returns, i.e. the honest "no information" baseline.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphacast.evaluation.metrics import dm_from_losses

# 21 levels: 0.025, 0.05, 0.10, ..., 0.95, 0.975
LEVELS = np.array([0.025, *np.round(np.arange(0.05, 0.951, 0.05), 3), 0.975])


def qcol(level: float) -> str:
    return f"q{int(round(level * 1000)):03d}"


QCOLS = [qcol(lv) for lv in LEVELS]


def pinball(y: np.ndarray, Q: np.ndarray, levels: np.ndarray = LEVELS) -> np.ndarray:
    """Pinball (quantile) loss, shape (n, n_levels)."""
    d = y[:, None] - Q
    return np.maximum(levels * d, (levels - 1) * d)


def crps(y: np.ndarray, Q: np.ndarray, levels: np.ndarray = LEVELS) -> np.ndarray:
    """Per-row CRPS from quantiles: 2 * trapezoid integral of pinball loss over (0, 1).

    The tails beyond the outermost levels are filled with the nearest level's loss.
    """
    pl = pinball(y, Q, levels)
    grid = np.concatenate([[0.0], levels, [1.0]])
    vals = np.concatenate([pl[:, :1], pl, pl[:, -1:]], axis=1)
    return 2 * np.trapezoid(vals, grid, axis=1)


def _level_idx(level: float) -> int:
    return int(np.argmin(np.abs(LEVELS - level)))


def interval_stats(y: np.ndarray, Q: np.ndarray, lo: float, hi: float) -> dict:
    """Coverage, mean width (as % of price) and Winkler interval score of [q_lo, q_hi]."""
    a, b = Q[:, _level_idx(lo)], Q[:, _level_idx(hi)]
    alpha = 1 - (hi - lo)
    inside = (y >= a) & (y <= b)
    width_pct = (np.exp(b) - np.exp(a)) * 100
    winkler = (b - a) + (2 / alpha) * ((a - y) * (y < a) + (y - b) * (y > b))
    return {"coverage": float(inside.mean()), "width_pct": float(width_pct.mean()),
            "winkler": float(winkler.mean())}


def calibration_error(y: np.ndarray, Q: np.ndarray, levels: np.ndarray = LEVELS) -> float:
    """Mean |empirical P(y <= q_tau) - tau| across levels (0 = perfectly calibrated)."""
    return float(np.mean(np.abs((y[:, None] <= Q).mean(axis=0) - levels)))


def calibration_curve(y: np.ndarray, Q: np.ndarray, levels: np.ndarray = LEVELS) -> pd.DataFrame:
    return pd.DataFrame({"level": levels, "observed": (y[:, None] <= Q).mean(axis=0)})


def prob_up(Q: np.ndarray, levels: np.ndarray = LEVELS) -> np.ndarray:
    """P(log return > 0) by linear interpolation of each row's quantile function."""
    out = np.empty(len(Q))
    for i, q in enumerate(Q):
        out[i] = 1 - np.interp(0.0, q, levels, left=0.0, right=1.0)
    return out


def score_prob(oof: pd.DataFrame, baseline: str = "rw_historical") -> pd.DataFrame:
    """Score every (freq, horizon, model) in a long quantile-OOF table."""
    rows = []
    for (freq, h), grp in oof.groupby(["freq", "horizon"], sort=True):
        base = grp[grp["model"] == baseline].set_index("row")
        base_crps = pd.Series(crps(base["y_true"].to_numpy(), base[QCOLS].to_numpy()), index=base.index)
        for model, g in grp.groupby("model", sort=False):
            g = g.set_index("row").sort_index()
            y, Q = g["y_true"].to_numpy(), g[QCOLS].to_numpy()
            c = crps(y, Q)
            bc = base_crps.reindex(g.index).to_numpy()
            med = Q[:, _level_idx(0.5)]
            nz = med != 0
            dm_c, p_c = dm_from_losses(c, bc, h) if model != baseline else (np.nan, np.nan)
            dm_p, p_p = dm_from_losses((y - med) ** 2, y**2, h)
            i80, i95 = interval_stats(y, Q, 0.1, 0.9), interval_stats(y, Q, 0.025, 0.975)
            rows.append({
                "freq": freq, "horizon": int(h), "model": model, "n": int(len(g)),
                "crps": float(c.mean()),
                "crps_skill_vs_rw": float(1 - c.mean() / np.nanmean(bc)),
                "dm_pvalue_crps": p_c,
                "calibration_error": calibration_error(y, Q),
                "coverage80": i80["coverage"], "width80_pct": i80["width_pct"], "winkler80": i80["winkler"],
                "coverage95": i95["coverage"], "width95_pct": i95["width_pct"], "winkler95": i95["winkler"],
                "median_mape_pct": float(np.mean(np.abs(np.exp(med - y) - 1)) * 100),
                "median_r2_vs_rw": float(1 - np.sum((y - med) ** 2) / np.sum(y**2)),
                "median_dm_pvalue": p_p,
                "median_direction_acc": float((np.sign(med[nz]) == np.sign(y[nz])).mean()) if nz.any() else np.nan,
            })
    return pd.DataFrame(rows)

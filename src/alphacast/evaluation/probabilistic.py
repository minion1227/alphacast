"""Scoring rules for probabilistic (quantile) forecasts.

A forecast here is a set of quantiles of the h-step log return. The headline
score is the CRPS (continuous ranked probability score), approximated from the
quantiles as ``2 * integral of pinball loss over levels``. CRPS rewards *both*
calibration (the stated 80% range really contains 80% of outcomes) and
sharpness (ranges as narrow as possible); for a point forecast it reduces to
absolute error, so it is directly comparable with MAE.

Skill is reported against two random-walk baselines that are re-estimated at
every forecast origin from fully realised returns only: ``rw_historical`` (the
trailing one-year spread of h-step returns) and ``rw_ewma`` (an exponentially
weighted volatility scaled onto the trailing distribution of standardised
returns). The headline skill is against whichever of the two scored better at
that horizon, so a model only gets credit for beating the tougher baseline.
Uncertainty in skill comes from a circular block bootstrap over contiguous
time blocks, and the Diebold-Mariano test is two-sided.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphacast.evaluation.metrics import dm_from_losses

BASELINES = ("rw_historical", "rw_ewma")
BARS_PER_DAY = {"1d": 1, "4h": 6}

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


def tail_prob(q: np.ndarray, x: float, upper: bool, levels: np.ndarray = LEVELS) -> tuple[float, str]:
    """P(log return < x) (or > x when ``upper``) from one row of quantiles, as (value, bound).

    The quantile grid only resolves probabilities between its outermost levels. Outside the
    grid the answer is a bound, not a number: a threshold below the lowest quantile means
    P(below) < 2.5%, never 0%. ``bound`` is "<" or ">" in that case (value = the grid edge)
    and "" when the threshold falls inside the grid.
    """
    lo, hi = float(levels[0]), float(levels[-1])
    if x < q[0]:
        p, b = (lo, "<") if not upper else (1 - lo, ">")
    elif x > q[-1]:
        p, b = (hi, ">") if not upper else (1 - hi, "<")
    else:
        f = float(np.interp(x, q, levels))
        p, b = (1 - f if upper else f), ""
    return round(p, 6), b


def prob_text(p: float, bound: str = "") -> str:
    """A probability as text; beyond the quantile grid it is a bound ("<2.5%"), never "0%"."""
    return f"{bound}{p * 100:.1f}%" if bound else f"{p * 100:.0f}%"


def block_bootstrap_skill(loss: np.ndarray, base: np.ndarray, block: int, n_boot: int = 2000,
                          seed: int = 0, ci: float = 0.95) -> tuple[float, float]:
    """Confidence interval for skill = 1 - mean(loss) / mean(base), by circular block bootstrap.

    Resampling whole contiguous blocks keeps the autocorrelation of overlapping multi-step
    targets and of volatility clusters inside each resample.
    """
    ok = ~np.isnan(loss) & ~np.isnan(base)
    loss, base = loss[ok], base[ok]
    n = len(loss)
    if n < 2 * block or n < 20:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    n_blocks = -(-n // block)
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = ((starts[:, :, None] + np.arange(block)[None, None, :]) % n).reshape(n_boot, -1)[:, :n]
    skill = 1 - loss[idx].mean(axis=1) / base[idx].mean(axis=1)
    a = (1 - ci) / 2
    lo, hi = np.quantile(skill, [a, 1 - a])
    return float(lo), float(hi)


def nw_lags(n: int, horizon: int) -> int:
    """Newey-West bandwidth: at least h-1 (overlapping targets), else the usual 4(n/100)^(2/9) rule."""
    return max(horizon - 1, int(4 * (n / 100) ** (2 / 9)))


def holm(p: pd.Series) -> pd.Series:
    """Holm-Bonferroni adjusted p-values (NaN kept as NaN)."""
    s = p.dropna().sort_values()
    m = len(s)
    adj = np.minimum(1, np.maximum.accumulate((m - np.arange(m)) * s.to_numpy()))
    return pd.Series(adj, index=s.index).reindex(p.index)


def score_prob(oof: pd.DataFrame, baselines: tuple[str, ...] = BASELINES, n_boot: int = 2000) -> pd.DataFrame:
    """Score every (freq, horizon, model) in a long quantile-OOF table.

    Skill columns: ``crps_skill_vs_rw`` (vs rw_historical), ``crps_skill_vs_ewma`` (vs rw_ewma) and
    ``crps_skill`` vs the stronger of the two at that horizon (named in ``baseline``), with a 95%
    block-bootstrap interval (blocks of a week, or h if longer) and a two-sided DM p-value.
    """
    rows = []
    for (freq, h), grp in oof.groupby(["freq", "horizon"], sort=True):
        base_crps = {}
        for b in baselines:
            bg = grp[grp["model"] == b].set_index("row")
            if len(bg):
                base_crps[b] = pd.Series(crps(bg["y_true"].to_numpy(), bg[QCOLS].to_numpy()), index=bg.index)
        strong = min(base_crps, key=lambda b: base_crps[b].mean())
        block = max(int(h), 7 * BARS_PER_DAY.get(freq, 1))
        for model, g in grp.groupby("model", sort=False):
            g = g.set_index("row").sort_index()
            y, Q = g["y_true"].to_numpy(), g[QCOLS].to_numpy()
            c = crps(y, Q)
            vs = {b: s.reindex(g.index).to_numpy() for b, s in base_crps.items()}
            bc = vs[strong]
            med = Q[:, _level_idx(0.5)]
            nz = med != 0
            if model != strong:
                _, p_c = dm_from_losses(c, bc, h, two_sided=True, lags=nw_lags(len(c), int(h)))
                lo, hi = block_bootstrap_skill(c, bc, block, n_boot)
            else:
                p_c, lo, hi = np.nan, np.nan, np.nan
            dm_p, p_p = dm_from_losses((y - med) ** 2, y**2, h)
            i80, i95 = interval_stats(y, Q, 0.1, 0.9), interval_stats(y, Q, 0.025, 0.975)
            rows.append({
                "freq": freq, "horizon": int(h), "model": model, "n": int(len(g)),
                "crps": float(c.mean()),
                "baseline": strong,
                "crps_skill": float(1 - c.mean() / np.nanmean(bc)),
                "skill_lo95": lo, "skill_hi95": hi,
                **{f"crps_skill_vs_{'rw' if b == 'rw_historical' else b.removeprefix('rw_')}":
                   float(1 - c.mean() / np.nanmean(v)) for b, v in vs.items()},
                "dm_pvalue_crps": p_c,
                "calibration_error": calibration_error(y, Q),
                "coverage80": i80["coverage"], "width80_pct": i80["width_pct"], "winkler80": i80["winkler"],
                "coverage95": i95["coverage"], "width95_pct": i95["width_pct"], "winkler95": i95["winkler"],
                "median_mape_pct": float(np.mean(np.abs(np.exp(med - y) - 1)) * 100),
                "median_r2_vs_rw": float(1 - np.sum((y - med) ** 2) / np.sum(y**2)),
                "median_dm_pvalue": p_p,
                "median_direction_acc": float((np.sign(med[nz]) == np.sign(y[nz])).mean()) if nz.any() else np.nan,
            })
    out = pd.DataFrame(rows)
    # one model is tested at every horizon of both grids: adjust its p-values for that family of tests
    out["dm_pvalue_holm"] = out.groupby("model", group_keys=False)["dm_pvalue_crps"].apply(holm)
    return out

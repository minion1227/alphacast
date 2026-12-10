"""Probabilistic (quantile) forecasters, combination and recalibration.

Why distributions instead of a single number: the point-forecast backtest shows
no model beats the random walk on SN61 alpha. What *is* forecastable is the
size of the next move: volatility clusters, crashes are asymmetric, and flows
change the spread of outcomes. These learners therefore predict 21 quantiles of
the h-step log return (see ``evaluation.probabilistic.LEVELS``).

Same contract as the point learners: features of any row up to the test row may
be read, targets only for ``train_idx`` rows (already realised).

Learners
--------
rw_historical   random walk + trailing one-year empirical spread of h-step returns,
                re-estimated at every origin (baseline)
rw_ewma         random walk + EWMA volatility on the standardised empirical spread,
                re-estimated at every origin (baseline)
garch_fhs       GJR-GARCH(1,1)-t filtered historical simulation: today's
                conditional volatility x the empirical distribution of
                volatility-standardised h-step returns
qr_har          linear quantile regression on HAR volatility + flow features
lgbm_quantile   LightGBM quantile boosting on all features
chronos*        zero-shot pretrained time-series transformers (Amazon Chronos-3),
                optionally with past covariates (flows, TAO/USD, turnover)

Combination: weights on the simplex minimising CRPS on past out-of-fold
forecasts (nested walk-forward, embargoed), then a two-parameter recalibration
(spread scale + median shift, fitted by CRPS on the combination's own recent
errors) that corrects drift in the overall level of volatility.
"""

from __future__ import annotations

import logging
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.impute import SimpleImputer
from sklearn.linear_model import QuantileRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from alphacast.evaluation.probabilistic import LEVELS, QCOLS, crps
from alphacast.models.learners import TrainRangeClipper, target

log = logging.getLogger(__name__)

# quantile models are fitted at these levels, then interpolated onto LEVELS
FIT_LEVELS = np.array([0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.975])


def _interp_levels(Qfit: np.ndarray, fit_levels: np.ndarray = FIT_LEVELS) -> np.ndarray:
    Qfit = np.sort(Qfit, axis=1)  # repair quantile crossing
    return np.vstack([np.interp(LEVELS, fit_levels, row) for row in Qfit])


def _train_targets(frame: pd.DataFrame, train_idx: np.ndarray, horizon: int) -> pd.Series:
    y = frame.loc[train_idx, target(horizon)]
    return y[y.notna()]


class QuantileLearner:
    name = "base"

    def fit_predict(self, frame, train_idx, test_idx, features, horizon) -> np.ndarray:  # pragma: no cover
        """Return log-return quantiles at LEVELS, shape (len(test_idx), len(LEVELS))."""
        raise NotImplementedError


# ------------------------------------------------------------------ baselines
# Both baselines are re-estimated at every forecast origin t from the price series up to t only:
# the h-step returns they learn from, log(close[i+h] / close[i]) with i + h <= t, are all realised
# by t. They never read the target columns, so the information cutoff is exactly the origin.
# Windows are stated in calendar days and converted to bars with ``bars_per_day``.
def _realised_h_returns(lc: np.ndarray, horizon: int) -> np.ndarray:
    """r[i] = lc[i+h] - lc[i], NaN where i + h runs past the series."""
    r = np.full(len(lc), np.nan)
    r[: len(lc) - horizon] = lc[horizon:] - lc[:-horizon]
    return r


class HistoricalRW(QuantileLearner):
    """Random walk (median 0) with the trailing one-year empirical spread of h-step returns,
    recomputed at every origin from returns realised by that origin."""

    name = "rw_historical"

    def __init__(self, window_days: int = 365, bars_per_day: int = 1, min_obs: int = 30):
        self.window_days, self.bars_per_day, self.min_obs = window_days, bars_per_day, min_obs

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        lc = np.log(frame["close"].to_numpy(dtype=float))
        r = _realised_h_returns(lc, horizon)
        w = self.window_days * self.bars_per_day
        out = np.empty((len(test_idx), len(LEVELS)))
        for j, t in enumerate(np.asarray(test_idx, dtype=int)):
            past = r[max(0, t - horizon - w + 1) : t - horizon + 1]  # i <= t - h: realised by t
            past = past[~np.isnan(past)]
            if len(past) < self.min_obs:
                past = r[: max(t - horizon + 1, 0)]
                past = past[~np.isnan(past)]
            q = np.quantile(past, LEVELS)
            out[j] = q - np.quantile(past, 0.5)
        return out


class EwmaRW(QuantileLearner):
    """Random walk with exponentially weighted volatility (RiskMetrics style), mapped onto the
    trailing empirical distribution of volatility-standardised h-step returns.

    sigma_t^2 is an EWMA of squared one-step log returns up to t, with a half-life stated in
    days (11.2 days = the classic daily lambda 0.94). The h-step forecast is
    sigma_t * sqrt(h) * quantiles of z_i = r_i(h) / (sigma_i * sqrt(h)) over the past year,
    centred on a zero median.
    """

    name = "rw_ewma"

    def __init__(self, halflife_days: float = 11.2, window_days: int = 365, bars_per_day: int = 1,
                 min_obs: int = 30):
        self.halflife_days, self.window_days = halflife_days, window_days
        self.bars_per_day, self.min_obs = bars_per_day, min_obs

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        lc = np.log(frame["close"].to_numpy(dtype=float))
        r1 = np.diff(lc, prepend=np.nan)
        # adjust=False: sigma at t uses returns up to t only (a causal recursion)
        sig = np.sqrt(pd.Series(r1**2).ewm(halflife=self.halflife_days * self.bars_per_day, adjust=False,
                                           ignore_na=True).mean().to_numpy())
        rh = _realised_h_returns(lc, horizon)
        z = rh / (sig * np.sqrt(horizon))
        w = self.window_days * self.bars_per_day
        out = np.empty((len(test_idx), len(LEVELS)))
        for j, t in enumerate(np.asarray(test_idx, dtype=int)):
            past = z[max(0, t - horizon - w + 1) : t - horizon + 1]
            past = past[np.isfinite(past)]
            if len(past) < self.min_obs:
                past = z[: max(t - horizon + 1, 0)]
                past = past[np.isfinite(past)]
            qz = np.quantile(past, LEVELS) - np.quantile(past, 0.5)
            out[j] = sig[t] * np.sqrt(horizon) * qz
        return out


# ------------------------------------------------------------------ GARCH-FHS
def _gjr_filter(r: np.ndarray, omega: float, alpha: float, gamma: float, beta: float, s2: float) -> np.ndarray:
    """One-step-ahead conditional variance v[t] = Var(r[t+1] | info up to t), started from ``s2``.

    ``s2`` must come from data known before the forecasts (here: the estimation window). Starting
    from the variance of the whole filtered series would let later returns into earlier forecasts.
    """
    v = np.empty(len(r))
    for t, x in enumerate(r):
        s2 = omega + (alpha + gamma * (x < 0)) * x * x + beta * s2
        v[t] = s2
    return v


class GarchFHS(QuantileLearner):
    """GJR-GARCH(1,1) with Student-t errors + filtered historical simulation.

    Parameters are estimated on returns up to the first test origin only, then
    the variance filter runs forward over the test rows with those parameters
    fixed. h-step variance uses the closed-form GARCH term structure.
    """

    name = "garch_fhs"

    def __init__(self, window: int = 730):
        self.window = window
        self._cache: dict[int, tuple] = {}

    def _fit(self, r: np.ndarray, fit_end: int):
        if fit_end not in self._cache:
            from arch import arch_model

            x = r[1 : fit_end + 1]
            x = x[~np.isnan(x)]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                res = arch_model(x, mean="Zero", vol="GARCH", p=1, o=1, q=1, dist="t").fit(disp="off")
            p = res.params
            self._cache[fit_end] = (p["omega"], p["alpha[1]"], p["gamma[1]"], p["beta[1]"], float(np.var(x)))
        return self._cache[fit_end]

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        r = np.log(frame["close"]).diff().to_numpy() * 100
        omega, alpha, gamma, beta, s2 = self._fit(r, int(test_idx[0]))
        last = int(test_idx.max())
        v1 = np.full(len(r), np.nan)
        v1[1 : last + 1] = _gjr_filter(np.nan_to_num(r[1 : last + 1]), omega, alpha, gamma, beta, s2)
        p = min(alpha + gamma / 2 + beta, 0.999)
        vbar = omega / (1 - p)
        vh = horizon * vbar + (v1 - vbar) * (1 - p**horizon) / (1 - p)
        sd = np.sqrt(np.clip(vh, 1e-12, None)) / 100  # log-return units
        y = frame[target(horizon)].to_numpy()
        tr = train_idx[~np.isnan(y[train_idx]) & ~np.isnan(sd[train_idx])][-self.window :]
        z = y[tr] / sd[tr]
        qz = np.quantile(z, LEVELS)
        return sd[test_idx, None] * qz[None, :]


# --------------------------------------------------------- quantile regression
HAR_FEATURES = [
    # volatility (HAR: daily / weekly / monthly) and range
    "abs_ret_1", "vol_7", "vol_30", "realized_vol", "hl_range",
    # flows, momentum, liquidity, network, TAO market
    "flow_7d", "flow_ema_30", "ret_7", "ret_30", "dist_ma_90", "turnover", "net_gate_value", "tao_vol_14",
    # intraday-frame equivalents
    "vol_6", "vol_42", "flow_6", "flow_42", "ret_6", "ret_42", "tao_vol_42",
]


# pool-flow information (net TAO flow and turnover), dropped together in the flow ablation
FLOW_FEATURES = ("flow_7d", "flow_ema_30", "turnover", "flow_6", "flow_42")


class LinearQuantile(QuantileLearner):
    """L1-regularised linear quantile regression on a compact HAR + flow feature set."""

    name = "qr_har"

    def __init__(self, alpha: float = 5e-4, max_train: int = 2000, exclude: tuple[str, ...] = (),
                 name: str | None = None):
        self.alpha, self.max_train, self.exclude = alpha, max_train, tuple(exclude)
        if name:
            self.name = name

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        if "abs_ret_1" not in frame.columns and "ret_1" in frame.columns:
            frame = frame.assign(abs_ret_1=frame["ret_1"].abs())
        cols = [c for c in HAR_FEATURES if c in frame.columns and c not in self.exclude]
        y = _train_targets(frame, train_idx, horizon).tail(self.max_train)
        prep = make_pipeline(SimpleImputer(strategy="median"), TrainRangeClipper(), StandardScaler())
        X = prep.fit_transform(frame.loc[y.index, cols])
        Xt = prep.transform(frame.loc[test_idx, cols])
        out = np.empty((len(test_idx), len(FIT_LEVELS)))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for j, lv in enumerate(FIT_LEVELS):
                m = QuantileRegressor(quantile=lv, alpha=self.alpha, solver="highs").fit(X, y.to_numpy())
                out[:, j] = m.predict(Xt)
        return _interp_levels(out)


# ------------------------------------------------------------- LightGBM
class LGBMQuantile(QuantileLearner):
    """Gradient-boosted quantile trees (LightGBM), heavily regularised for small samples."""

    name = "lgbm_quantile"

    def __init__(self, seed: int = 42, n_estimators: int = 200):
        self.seed, self.n_estimators = seed, n_estimators

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        from lightgbm import LGBMRegressor

        y = _train_targets(frame, train_idx, horizon)
        clip = TrainRangeClipper().fit(frame.loc[y.index, features])
        X, Xt = clip.transform(frame.loc[y.index, features]), clip.transform(frame.loc[test_idx, features])
        lo, hi = np.quantile(y, [0.002, 0.998])
        out = np.empty((len(test_idx), len(FIT_LEVELS)))
        for j, lv in enumerate(FIT_LEVELS):
            m = LGBMRegressor(objective="quantile", alpha=lv, n_estimators=self.n_estimators, learning_rate=0.03,
                              num_leaves=7, min_child_samples=30, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.7, reg_lambda=1.0, random_state=self.seed, verbose=-1)
            m.fit(X, y.to_numpy())
            out[:, j] = np.clip(m.predict(Xt), lo, hi)
        return _interp_levels(out)


# ------------------------------------------------------------- Chronos
_PIPELINES: dict[str, object] = {}


def load_chronos(model_id: str):
    if model_id not in _PIPELINES:
        from chronos import BaseChronosPipeline

        log.info("loading %s", model_id)
        _PIPELINES[model_id] = BaseChronosPipeline.from_pretrained(model_id, device_map="cpu")
    return _PIPELINES[model_id]


class ChronosQuantile(QuantileLearner):
    """Zero-shot Chronos forecaster on the price series (no training on SN61 at all).

    The context is the price history up to and including the origin; the model
    returns quantiles of the price at steps 1..max_h, converted to log returns.
    One batched call per origin set covers every horizon. Forecasts are cached
    by origin timestamp, optionally on disk (``cache_dir``): a zero-shot forecast
    from a past origin never changes, so daily reruns only compute new origins.
    """

    def __init__(self, model_id: str, max_h: int, context_length: int = 1024, covariates: tuple[str, ...] = (),
                 name: str | None = None, batch_size: int = 64, cache_dir: Path | None = None, tag: str = ""):
        self.model_id, self.max_h, self.context_length = model_id, max_h, context_length
        self.covariates, self.batch_size = tuple(covariates), batch_size
        short = model_id.split("/")[-1].replace("chronos-", "chronos").replace("-", "_")
        self.name = name or (short + ("_cov" if covariates else ""))
        self._cache: dict[int, np.ndarray] = {}  # origin timestamp (ns) -> (max_h, n_levels) log-return quantiles
        self._path = (Path(cache_dir) / f"{self.name}_{tag}_h{max_h}_c{context_length}.npz") if cache_dir else None
        if self._path is not None and self._path.exists():
            z = np.load(self._path)
            self._cache = dict(zip(z["keys"].tolist(), z["values"], strict=True))

    def _save(self) -> None:
        if self._path is not None and self._cache:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            keys = np.array(list(self._cache), dtype=np.int64)
            np.savez_compressed(self._path, keys=keys, values=np.stack([self._cache[k] for k in keys]))

    @staticmethod
    def _predict_kwargs(pipe) -> dict:
        """Disable joint (cross-series) forecasting on pipelines that support it."""
        import inspect

        params = inspect.signature(pipe.predict_quantiles).parameters
        accepts = "cross_learning" in params or any(p.kind is p.VAR_KEYWORD for p in params.values())
        return {"cross_learning": False} if accepts and not type(pipe).__name__.startswith(("ChronosPipeline",
                                                                                            "ChronosBolt")) else {}

    @staticmethod
    def _keys(frame: pd.DataFrame, origins) -> list[int]:
        return [int(pd.Timestamp(v).value) for v in frame["date"].to_numpy()[np.asarray(origins, dtype=int)]]

    def _inputs(self, frame: pd.DataFrame, origins: np.ndarray):
        price = frame["close"].to_numpy(dtype=np.float64)
        covs = {c: frame[c].to_numpy(dtype=np.float64) for c in self.covariates if c in frame.columns}
        out = []
        for t in origins:
            s = max(0, t + 1 - self.context_length)
            if covs:
                out.append({"target": price[s : t + 1].astype(np.float32),
                            "past_covariates": {k: v[s : t + 1].astype(np.float32) for k, v in covs.items()}})
            else:
                out.append(price[s : t + 1].astype(np.float32))
        return out

    def _predict(self, frame: pd.DataFrame, origins: np.ndarray) -> None:
        import torch

        keys = dict(zip(self._keys(frame, origins), (int(t) for t in origins), strict=True))
        todo = [t for k, t in keys.items() if k not in self._cache]
        if not todo:
            return
        pipe = load_chronos(self.model_id)
        close = frame["close"].to_numpy(dtype=np.float64)
        for i in range(0, len(todo), self.batch_size):
            chunk = np.array(todo[i : i + self.batch_size])
            # cross_learning=False is essential: by default Chronos-2/3 forecast every series in a
            # batch *jointly*. A batch of rolling origins of the same series would then let the
            # context ending at t+1 inform the forecast made at t - a look-ahead leak that made
            # Chronos look near-perfect (1-day R^2 ~0.9) in a first backtest. Each origin is
            # forecast on its own; tests/test_probabilistic.py guards this.
            with torch.no_grad():
                q, _ = pipe.predict_quantiles(self._inputs(frame, chunk), prediction_length=self.max_h,
                                              quantile_levels=LEVELS.tolist(), **self._predict_kwargs(pipe))
            for k, t, qt in zip(self._keys(frame, chunk), chunk, q, strict=True):
                arr = np.asarray(qt, dtype=np.float64).reshape(-1, self.max_h, len(LEVELS))[0]
                arr = np.sort(np.clip(arr, 1e-12, None), axis=1)
                self._cache[k] = np.log(arr / close[t])
        self._save()

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        self._predict(frame, test_idx)
        return np.vstack([self._cache[k][horizon - 1] for k in self._keys(frame, test_idx)])


# ------------------------------------------------------------------ registry
DAILY_COVARIATES = ("flow_1d", "turnover", "tao_ret_1", "net_gate_value")
INTRADAY_COVARIATES = ("flow_1", "turnover", "tao_ret_1")


def default_quantile_learners(seed: int, chronos_models: list[str] | None, max_h: int,
                              covariates: tuple[str, ...], context_length: int = 1024,
                              cache_dir: Path | None = None, tag: str = "",
                              bars_per_day: int = 1) -> list[QuantileLearner]:
    learners: list[QuantileLearner] = [HistoricalRW(bars_per_day=bars_per_day), EwmaRW(bars_per_day=bars_per_day),
                                       GarchFHS(), LinearQuantile(), LGBMQuantile(seed)]
    kw = {"cache_dir": cache_dir, "tag": tag}
    for i, mid in enumerate(chronos_models or []):
        learners.append(ChronosQuantile(mid, max_h, context_length, **kw))
        if i == 0 and covariates:  # covariate-informed variant of the first (smallest) model
            learners.append(ChronosQuantile(mid, max_h, context_length, covariates=covariates, **kw))
    return learners


# ------------------------------------------------------------------ walk-forward
def run_quantile_walk_forward(frame: pd.DataFrame, learners: list[QuantileLearner], features: list[str],
                              horizon: int, folds, freq: str) -> pd.DataFrame:
    import time

    rows = []
    for lr in learners:
        t0 = time.time()
        for f in folds:
            Q = lr.fit_predict(frame, f.train_idx, f.test_idx, features, horizon)
            df = pd.DataFrame(Q, columns=QCOLS)
            df.insert(0, "row", f.test_idx)
            df.insert(1, "fold", f.k)
            rows.append(df.assign(date=frame.loc[f.test_idx, "date"].to_numpy(), freq=freq, horizon=horizon,
                                  model=lr.name, y_true=frame.loc[f.test_idx, target(horizon)].to_numpy(),
                                  close=frame.loc[f.test_idx, "close"].to_numpy()))
        log.info("  [%s h=%d] %-18s %6.1fs", freq, horizon, lr.name, time.time() - t0)
    return pd.concat(rows, ignore_index=True)


# ------------------------------------------------------------------ combination
def fit_crps_weights(Qs: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Simplex weights minimising mean CRPS of the quantile average sum_m w_m Q_m.

    Qs: (n_models, n, n_levels). CRPS is convex in w, so SLSQP finds the optimum.
    """
    m = Qs.shape[0]
    ok = ~np.isnan(y) & ~np.isnan(Qs).any(axis=(0, 2))
    Qs, y = Qs[:, ok], y[ok]
    if len(y) < 30:
        return np.full(m, 1 / m)

    eq = np.full(m, 1 / m)
    f0 = crps(y, np.tensordot(eq, Qs, axes=1)).mean()

    def obj(w):  # relative to equal weights x100: raw CRPS (~0.02) sits below SLSQP's absolute tolerance
        return crps(y, np.tensordot(w, Qs, axes=1)).mean() / f0 * 100

    res = minimize(obj, eq, method="SLSQP", bounds=[(0, 1)] * m,
                   constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}],
                   options={"maxiter": 500, "ftol": 1e-10})
    w = np.clip(res.x, 0, None)
    w = w / w.sum() if w.sum() > 0 else eq
    return w if obj(w) <= obj(eq) else eq


_MED = int(np.argmin(np.abs(LEVELS - 0.5)))


def apply_recal(Q: np.ndarray, params: np.ndarray) -> np.ndarray:
    """Shift the median by ``b`` and scale the spread around it by ``s``."""
    s, b = params
    m = Q[:, _MED : _MED + 1]
    return np.sort(m + b + s * (Q - m), axis=1)


def fit_recal(y: np.ndarray, Q: np.ndarray, window: int) -> np.ndarray:
    """Two-parameter recalibration (spread scale s, median shift b) minimising CRPS on the recent past.

    Two parameters instead of one shift per level: with overlapping multi-day
    targets the effective sample is small and per-level offsets are noisy.
    """
    y, Q = y[-window:], Q[-window:]
    ok = ~np.isnan(y) & ~np.isnan(Q).any(axis=1)
    y, Q = y[ok], Q[ok]
    if len(y) < 30:
        return np.array([1.0, 0.0])
    scale = float(np.std(y)) or 1.0
    res = minimize(lambda p: crps(y, apply_recal(Q, (p[0], p[1] * scale))).mean(), np.array([1.0, 0.0]),
                   method="L-BFGS-B", bounds=[(0.5, 2.5), (-0.5, 0.5)])
    return np.array([res.x[0], res.x[1] * scale])


def _wide(oof: pd.DataFrame, models: list[str]) -> tuple[pd.DataFrame, np.ndarray]:
    base = oof[oof["model"] == models[0]].sort_values("row")[["date", "row", "fold", "y_true", "close"]]
    base = base.reset_index(drop=True)
    stack = []
    for m in models:
        q = oof[oof["model"] == m].set_index("row")[QCOLS].reindex(base["row"]).to_numpy()
        stack.append(q)
    return base, np.stack(stack)


def nested_combine(oof: pd.DataFrame, models: list[str], horizon: int, calib_window: int,
                   min_meta_folds: int = 3) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Honest CRPS-weighted combination + spread/shift recalibration.

    For fold k, weights and offsets are fitted only on OOF rows from folds < k
    whose targets were realised before fold k starts. Returns (combined OOF,
    recalibrated combined OOF, weights per fold).
    """
    base, Qs = _wide(oof, models)
    y = base["y_true"].to_numpy()
    comb = np.full(Qs.shape[1:], np.nan)
    recal = np.full(Qs.shape[1:], np.nan)
    weights = []
    for k in sorted(base["fold"].unique()):
        cur = (base["fold"] == k).to_numpy()
        first = base.loc[cur, "row"].min()
        hist = ((base["fold"] < k) & (base["row"] <= first - horizon)).to_numpy()
        if base.loc[hist, "fold"].nunique() >= min_meta_folds:
            w = fit_crps_weights(Qs[:, hist], y[hist])
            rp = fit_recal(y[hist], np.tensordot(w, Qs[:, hist], axes=1), calib_window)
        else:
            w, rp = np.full(len(models), 1 / len(models)), np.array([1.0, 0.0])
        comb[cur] = np.tensordot(w, Qs[:, cur], axes=1)
        recal[cur] = apply_recal(comb[cur], rp)
        weights.append({"fold": int(k), **dict(zip(models, map(float, w), strict=True)),
                        "recal_scale": float(rp[0]), "recal_shift": float(rp[1])})

    def frame(Q, name):
        return pd.concat([base, pd.DataFrame(Q, columns=QCOLS)], axis=1).assign(model=name)

    return frame(comb, "combo_crps"), frame(recal, "combo_recal"), pd.DataFrame(weights)

"""Base learners.

Every learner implements one method::

    fit_predict(frame, train_idx, test_idx, features, horizon) -> np.ndarray

``frame`` is the full gold feature matrix (features at row t are known at the
close of day t). Learners may read *features* of any row up to the test row
but may only read *targets* of ``train_idx`` rows; the walk-forward splitter
guarantees those targets are fully realised before the first test day.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier, XGBRegressor


def target(h: int) -> str:
    return f"y_{h}"


class TrainRangeClipper(BaseEstimator, TransformerMixin):
    """Clip each feature to its training-window [q, 1-q] quantiles.

    Regime shifts (e.g. the Aug-Oct 2026 emission-gate episode) push features
    far outside anything seen in training; linear and neural models then
    extrapolate wildly. Bounds are learned on the training fold only.
    """

    def __init__(self, q: float = 0.01):
        self.q = q

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.lo_ = np.nanquantile(X, self.q, axis=0)
        self.hi_ = np.nanquantile(X, 1 - self.q, axis=0)
        return self

    def transform(self, X):
        return np.clip(np.asarray(X, dtype=float), self.lo_, self.hi_)


def clip_to_train_targets(pred: np.ndarray, y_train: pd.Series, q: float = 0.01) -> np.ndarray:
    lo, hi = np.nanquantile(y_train, [q, 1 - q])
    return np.clip(pred, lo, hi)


class Learner:
    name: str = "base"
    kind: str = "regressor"  # or "classifier" (predicts P(up))

    def fit_predict(self, frame, train_idx, test_idx, features, horizon) -> np.ndarray:  # pragma: no cover
        raise NotImplementedError


# ----------------------------------------------------------------- baselines
class RandomWalk(Learner):
    """Efficient-market baseline: expected log return = 0 (tomorrow's price = today's)."""

    name = "random_walk"

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        return np.zeros(len(test_idx))


class Drift(Learner):
    """Recent average return (trailing 90 days of realised targets)."""

    name = "drift"

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        y = frame.loc[train_idx, target(horizon)].dropna().tail(90)
        return np.full(len(test_idx), y.mean())


# ----------------------------------------------------------------- statistical
class ARMA(Learner):
    """ARMA(1,1) on daily log returns (statsmodels), h-step forecast summed to an h-day return.

    Parameters are estimated on the training window only; for test origins the
    model filters through realised returns with fixed parameters (no refit), so
    each forecast uses only data available at its origin.
    """

    name = "arma"

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        from statsmodels.tsa.arima.model import ARIMA

        r = np.log(frame["close"]).diff().fillna(0).to_numpy()
        t0 = train_idx[0]
        train_end = test_idx[0]  # returns up to and including the day before the first test origin
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = ARIMA(r[t0:train_end], order=(1, 0, 1), trend="c").fit()
            full = res.apply(r[t0 : test_idx[-1] + 1])
        mu, phi, theta = (full.params[0], full.params[1], full.params[2])
        resid = full.resid
        out = []
        for i in test_idx:
            k = i - t0
            one_step = mu + phi * (r[i] - mu) + theta * resid[k]
            # E[r_{t+j}] = mu + phi^(j-1) * (one_step - mu)
            out.append(sum(mu + phi ** (j - 1) * (one_step - mu) for j in range(1, horizon + 1)))
        return np.asarray(out)


# ----------------------------------------------------------------- machine learning
class SklearnRegressor(Learner):
    def __init__(self, name: str, factory, impute: bool = True):
        self.name, self.factory, self.impute = name, factory, impute

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        tr = frame.loc[train_idx].dropna(subset=[target(horizon)])
        steps = [SimpleImputer(strategy="median", keep_empty_features=True), TrainRangeClipper()] if self.impute else []
        model = make_pipeline(*steps, self.factory())
        model.fit(tr[features], tr[target(horizon)])
        self.last_model_ = model
        return clip_to_train_targets(model.predict(frame.loc[test_idx, features]), tr[target(horizon)])


class SklearnDirection(Learner):
    """Classifier for P(forward return > 0)."""

    kind = "classifier"

    def __init__(self, name: str, factory):
        self.name, self.factory = name, factory

    def fit_predict(self, frame, train_idx, test_idx, features, horizon):
        tr = frame.loc[train_idx].dropna(subset=[target(horizon)])
        y = (tr[target(horizon)] > 0).astype(int)
        if y.nunique() < 2:
            return np.full(len(test_idx), float(y.mean()))
        model = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), TrainRangeClipper(),
                              self.factory())
        model.fit(tr[features], y)
        return model.predict_proba(frame.loc[test_idx, features])[:, 1]


def ridge() -> object:
    return make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-1, 4, 30)))


def random_forest(seed: int = 42) -> object:
    return RandomForestRegressor(n_estimators=400, min_samples_leaf=15, max_features=0.33,
                                 n_jobs=-1, random_state=seed)


def xgboost(seed: int = 42) -> object:
    return XGBRegressor(n_estimators=300, max_depth=3, learning_rate=0.03, subsample=0.8,
                        colsample_bytree=0.6, min_child_weight=10, reg_lambda=5.0,
                        random_state=seed, n_jobs=4, verbosity=0)


def default_learners(seed: int = 42, deep_learning: bool = True) -> list[Learner]:
    learners: list[Learner] = [
        RandomWalk(),
        Drift(),
        ARMA(),
        SklearnRegressor("ridge", ridge),
        SklearnRegressor("random_forest", lambda: random_forest(seed)),
        SklearnRegressor("xgboost", lambda: xgboost(seed), impute=False),
        SklearnDirection("logit_direction", lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000))),
        SklearnDirection("xgb_direction", lambda: XGBClassifier(n_estimators=200, max_depth=2, learning_rate=0.03,
                                                                subsample=0.8, colsample_bytree=0.6,
                                                                random_state=seed, verbosity=0)),
    ]
    if deep_learning:
        from alphacast.models.deep import KerasGRU, TorchLSTM

        learners += [TorchLSTM(seed=seed), KerasGRU(seed=seed)]
    return learners


def xgb_feature_importance(frame: pd.DataFrame, features: list[str], horizon: int, seed: int = 42) -> pd.Series:
    tr = frame.dropna(subset=[target(horizon)])
    model = xgboost(seed).fit(tr[features], tr[target(horizon)])
    gain = model.get_booster().get_score(importance_type="gain")
    return pd.Series(gain).reindex(features).fillna(0).sort_values(ascending=False)

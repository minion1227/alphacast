import numpy as np
import pandas as pd
import pytest

from alphacast.evaluation import metrics as M
from alphacast.models import stacking
from alphacast.models.learners import ARMA, Drift, RandomWalk, SklearnRegressor, ridge
from alphacast.models.walkforward import make_folds, run_walk_forward


@pytest.mark.parametrize("h", [1, 3, 7])
def test_folds_respect_embargo(h):
    folds = make_folds(400, h, min_train=100, test_size=30)
    assert folds
    for f in folds:
        assert f.train_idx.max() + h <= f.test_idx.min()  # every train target realised before test
        assert f.test_idx.max() <= 400 - 1 - h  # every test target realised
    tests = np.concatenate([f.test_idx for f in folds])
    assert len(tests) == len(np.unique(tests))


def _frame(n=320, seed=0, signal=0.0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    r = signal * np.r_[0, x[:-1]] + rng.normal(0, 0.02, n)  # SYNTHETIC
    close = 0.004 * np.exp(np.cumsum(r))
    f = pd.DataFrame({"date": pd.date_range("2025-03-01", periods=n, tz="UTC"), "close": close, "x": x})
    f["y_1"] = np.log(f["close"]).shift(-1) - np.log(f["close"])
    return f


def test_walk_forward_and_learners_run():
    f = _frame(signal=0.02)
    learners = [RandomWalk(), Drift(), ARMA(), SklearnRegressor("ridge", ridge)]
    oof = run_walk_forward(f, learners, ["x"], 1, min_train=100, test_size=30)
    assert set(oof["model"]) == {"random_walk", "drift", "arma", "ridge"}
    assert oof["y_pred"].notna().all()
    scores = M.score_oof(oof)
    rw = scores[scores.model == "random_walk"].iloc[0]
    assert rw.r2_oos_vs_rw == pytest.approx(0.0)
    # with a real (synthetic) predictive signal ridge must beat the random walk
    assert scores[scores.model == "ridge"].iloc[0].r2_oos_vs_rw > 0.2


def test_nnls_recovers_weights():
    rng = np.random.default_rng(1)
    P = rng.normal(size=(500, 3))
    y = P @ np.array([0.6, 0.0, 0.3]) + rng.normal(0, 0.01, 500)
    assert np.allclose(stacking.fit_weights(P, y), [0.6, 0.0, 0.3], atol=0.02)


def test_nested_stack_uses_only_past_folds():
    f = _frame(signal=0.02)
    learners = [Drift(), SklearnRegressor("ridge", ridge)]
    oof = run_walk_forward(f, learners, ["x"], 1, min_train=100, test_size=30)
    stack, weights = stacking.nested_stack(oof, ["drift", "ridge"], horizon=1, min_meta_folds=2)
    first = weights.iloc[0]
    assert first["drift"] == pytest.approx(0.5) and first["ridge"] == pytest.approx(0.5)  # no history yet
    assert weights.iloc[-1]["ridge"] > weights.iloc[-1]["drift"]


def test_conformal_quantiles_and_dm():
    q = stacking.conformal_quantiles(np.linspace(-1, 1, 101))
    assert 0.79 <= q[0.8] <= 0.83 and q[0.95] > q[0.8]
    rng = np.random.default_rng(2)
    y = rng.normal(size=300)
    _, p_good = M.diebold_mariano(y - (y + rng.normal(0, 0.1, 300)) + 0, y, 1)  # near-perfect model
    _, p_bad = M.diebold_mariano(y - rng.normal(0, 2, 300), y, 1)
    assert p_good < 0.01 and p_bad > 0.5

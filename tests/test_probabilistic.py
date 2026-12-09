"""Probabilistic forecasting: scoring rules, learners, combination. All data SYNTHETIC."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from alphacast.evaluation.probabilistic import LEVELS, QCOLS, crps, interval_stats, prob_up, score_prob
from alphacast.features.intraday import add_intraday_targets, intraday_feature_columns, make_intraday_features
from alphacast.models import probabilistic as P
from alphacast.models.walkforward import make_folds

Z = stats.norm.ppf(LEVELS)


def test_crps_of_point_forecast_is_absolute_error():
    y = np.array([0.03, -0.02, 0.0])
    Q = np.tile(np.array([[0.01]]), (3, len(LEVELS)))
    assert np.allclose(crps(y, Q), np.abs(y - 0.01))


def test_crps_prefers_true_distribution_and_prob_up():
    rng = np.random.default_rng(0)
    y = rng.normal(0, 1, 4000)
    true = np.tile(Z, (len(y), 1))
    assert crps(y, true).mean() < crps(y, true * 2).mean()
    assert crps(y, true).mean() < crps(y, true + 0.5).mean()
    assert crps(y, true).mean() == pytest.approx(1 / np.sqrt(np.pi), rel=0.03)  # exact CRPS of N(0,1)
    assert interval_stats(y, true, 0.1, 0.9)["coverage"] == pytest.approx(0.8, abs=0.02)
    assert prob_up(true[:1])[0] == pytest.approx(0.5)


def test_crps_weights_and_recalibration():
    rng = np.random.default_rng(1)
    y = rng.normal(0, 1, 1500)
    good, bad = np.tile(Z, (len(y), 1)), np.tile(Z + 1.5, (len(y), 1))
    w = P.fit_crps_weights(np.stack([good, bad]), y)
    assert w.sum() == pytest.approx(1) and w[0] > 0.9
    rp = P.fit_recal(y, good * 0.5, window=1500)  # spread too narrow by half
    assert rp[0] == pytest.approx(2.0, rel=0.1) and abs(rp[1]) < 0.1


def _frame(n=420, seed=0):
    rng = np.random.default_rng(seed)
    vol = 0.02 * np.exp(np.cumsum(rng.normal(0, 0.05, n)))  # SYNTHETIC stochastic volatility
    r = rng.standard_t(5, n) * vol / np.sqrt(5 / 3)
    close = 0.004 * np.exp(np.cumsum(r))
    f = pd.DataFrame({"date": pd.date_range("2025-03-01", periods=n, tz="UTC"), "close": close})
    lc = np.log(f["close"])
    f["ret_1"], f["ret_7"] = lc.diff(), lc.diff(7)
    f["vol_7"], f["vol_30"] = f["ret_1"].rolling(7).std(), f["ret_1"].rolling(30).std()
    for h in (1, 3):
        f[f"y_{h}"] = lc.shift(-h) - lc
    return f


@pytest.mark.parametrize("learner", [P.HistoricalRW(), P.GarchFHS(), P.LinearQuantile(), P.LGBMQuantile(0, 40)],
                         ids=lambda lr: lr.name)
def test_quantile_learners_shape_order_and_no_lookahead(learner):
    f = _frame()
    feats = ["ret_1", "ret_7", "vol_7", "vol_30"]
    train, test = np.arange(30, 300 - 3 + 1), np.arange(300, 330)
    Q = learner.fit_predict(f, train, test, feats, 3)
    assert Q.shape == (len(test), len(LEVELS))
    assert np.isfinite(Q).all() and (np.diff(Q, axis=1) >= -1e-12).all()
    g = f.copy()
    g.loc[test.min() - 2 :, "y_3"] = 9.9  # tamper with targets not yet realised at the first test origin
    if isinstance(learner, P.GarchFHS):
        learner._cache.clear()
    Q2 = learner.fit_predict(g, train, test, feats, 3)
    assert np.allclose(Q, Q2)


def test_prob_walk_forward_combination_and_scores():
    f = _frame()
    learners = [P.HistoricalRW(), P.GarchFHS()]
    folds = make_folds(len(f), 1, 150, 30)
    oof = P.run_quantile_walk_forward(f, learners, ["ret_1"], 1, folds, "1d")
    comb, recal, w = P.nested_combine(oof, ["rw_historical", "garch_fhs"], 1, calib_window=200)
    assert np.allclose(w[["rw_historical", "garch_fhs"]].sum(axis=1), 1)
    allq = pd.concat([oof, comb.assign(freq="1d", horizon=1), recal.assign(freq="1d", horizon=1)])
    scores = score_prob(allq)
    assert set(scores["model"]) == {"rw_historical", "garch_fhs", "combo_crps", "combo_recal"}
    assert scores.loc[scores.model == "rw_historical", "crps_skill_vs_rw"].iloc[0] == pytest.approx(0)
    assert allq[QCOLS].notna().all().all()


def test_intraday_features_no_lookahead():
    rng = np.random.default_rng(3)
    n = 600
    price = 0.004 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    s = pd.DataFrame({
        "timestamp": pd.date_range("2025-03-01", periods=n, freq="4h", tz="UTC"), "block": 5_000_000 + 1200 * np.arange(n),
        "price": price, "moving_price": pd.Series(price).ewm(span=60).mean(), "tao_in": 5000 + rng.normal(0, 5, n).cumsum(),
        "volume_cum": rng.uniform(1, 9, n).cumsum(), "tao_emission_per_block": 1e-3, "tao_usd_close": 300 + rng.normal(0, 1, n),
    })
    full = add_intraday_targets(make_intraday_features(s), [1, 6])
    part = make_intraday_features(s.iloc[:400])
    cols = intraday_feature_columns(part)
    assert np.allclose(full.loc[:399, cols].to_numpy(float), part[cols].to_numpy(float), equal_nan=True)
    assert full["y_6"].iloc[-6:].isna().all()


class _LeakyPipeline:
    """Fake Chronos-3 pipeline: with cross_learning (the library default) every forecast in a
    batch sees the latest price of the whole batch - exactly the look-ahead it would allow."""

    def predict_quantiles(self, inputs, prediction_length=None, quantile_levels=(), cross_learning=True, **kw):
        import torch

        latest = max(float(x[-1]) for x in inputs)
        out = []
        for x in inputs:
            level = latest if cross_learning else float(x[-1])
            out.append(torch.full((1, prediction_length, len(quantile_levels)), level))
        return out, None


def test_chronos_forecasts_do_not_depend_on_batch(monkeypatch):
    torch = pytest.importorskip("torch")  # noqa: F841
    monkeypatch.setattr(P, "load_chronos", lambda _mid: _LeakyPipeline())
    f = _frame()
    test = np.arange(300, 340)
    batched = P.ChronosQuantile("fake/chronos-3", 3, batch_size=64).fit_predict(f, None, test, [], 1)
    single = np.vstack([P.ChronosQuantile("fake/chronos-3", 3, batch_size=1).fit_predict(f, None, np.array([t]), [], 1)
                        for t in test])
    assert np.allclose(batched, single)
    assert np.allclose(batched, 0, atol=1e-6)  # each origin forecasts its own last price, never a later one

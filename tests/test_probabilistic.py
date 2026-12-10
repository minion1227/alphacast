"""Probabilistic forecasting: scoring rules, learners, combination. All data SYNTHETIC."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from alphacast.evaluation.metrics import dm_from_losses
from alphacast.evaluation.probabilistic import (
    LEVELS,
    QCOLS,
    block_bootstrap_skill,
    crps,
    holm,
    interval_stats,
    prob_up,
    score_prob,
    tail_prob,
)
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


LEARNERS = [P.HistoricalRW(), P.EwmaRW(), P.GarchFHS(), P.LinearQuantile(), P.LGBMQuantile(0, 40)]


@pytest.mark.parametrize("learner", LEARNERS, ids=lambda lr: lr.name)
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


def _reprice_after(f: pd.DataFrame, t: int, seed: int = 9) -> pd.DataFrame:
    """The same frame with every price after row t replaced, and all derived columns recomputed."""
    g = f[["date", "close"]].copy()
    rng = np.random.default_rng(seed)
    g.loc[t + 1 :, "close"] = g.loc[t + 1 :, "close"] * np.exp(rng.normal(0, 0.3, len(g) - t - 1))
    lc = np.log(g["close"])
    g["ret_1"], g["ret_7"] = lc.diff(), lc.diff(7)
    g["vol_7"], g["vol_30"] = g["ret_1"].rolling(7).std(), g["ret_1"].rolling(30).std()
    for h in (1, 3):
        g[f"y_{h}"] = lc.shift(-h) - lc
    return g


@pytest.mark.parametrize("learner", LEARNERS, ids=lambda lr: lr.name)
def test_forecast_at_an_origin_ignores_every_later_price(learner):
    """The information cutoff is the origin itself: rewriting the price path after origin t
    (and everything computed from it) leaves the forecast made at t unchanged."""
    f = _frame()
    feats = ["ret_1", "ret_7", "vol_7", "vol_30"]
    train, test = np.arange(30, 300 - 3 + 1), np.arange(300, 330)
    for t in (int(test[0]), int(test[12])):
        if isinstance(learner, P.GarchFHS):
            learner._cache.clear()
        a = learner.fit_predict(f, train, test, feats, 3)
        if isinstance(learner, P.GarchFHS):
            learner._cache.clear()
        b = learner.fit_predict(_reprice_after(f, t), train, test, feats, 3)
        assert np.allclose(a[: t - test[0] + 1], b[: t - test[0] + 1])


def test_baselines_adapt_within_a_fold():
    """The baselines are re-estimated at every origin, so a volatility burst inside a test fold
    widens later forecasts (the old baseline repeated one fold-start forecast for 30 days)."""
    f = _frame()
    lc = np.log(f["close"]).to_numpy()
    r = np.diff(lc, prepend=lc[0])
    r[305:315] *= 8  # a burst of large moves inside the fold
    f["close"] = 0.004 * np.exp(np.cumsum(r))
    test = np.arange(300, 330)
    for lr in (P.HistoricalRW(window_days=60), P.EwmaRW()):
        Q = lr.fit_predict(f, None, test, [], 1)
        width = Q[:, -1] - Q[:, 0]
        assert width[-1] > width[0] * 1.2, lr.name


def test_baseline_windows_are_calendar_days():
    assert P.HistoricalRW(bars_per_day=6).window_days * 6 == 365 * 6
    f = _frame(n=900)
    short = P.HistoricalRW(window_days=30, bars_per_day=6).fit_predict(f, None, np.array([800]), [], 1)
    same = P.HistoricalRW(window_days=180, bars_per_day=1).fit_predict(f, None, np.array([800]), [], 1)
    assert np.allclose(short, same)  # 30 days of 6 bars = 180 rows


def test_tail_probabilities_outside_the_grid_are_bounds():
    q = np.log(np.linspace(0.93, 1.07, len(LEVELS)))  # every quantile within 7% of today
    assert tail_prob(q, np.log(0.9), upper=False) == (0.025, "<")  # a 10% fall: below 2.5%, not 0%
    assert tail_prob(q, np.log(1.1), upper=True) == (0.025, "<")  # a 10% rise: below 2.5%
    assert tail_prob(q, np.log(0.9), upper=True) == (0.975, ">")  # ending above -10%: above 97.5%
    assert tail_prob(q, np.log(1.1), upper=False) == (0.975, ">")
    p, b = tail_prob(q, 0.0, upper=True)
    assert b == "" and p == pytest.approx(0.5, abs=0.02)  # inside the grid: an interpolated number
    p, b = tail_prob(q, float(q[0]), upper=False)
    assert b == "" and p == pytest.approx(LEVELS[0])


def test_block_bootstrap_interval_and_two_sided_dm():
    rng = np.random.default_rng(5)
    base = rng.gamma(2, 1, 3000)
    better = base * 0.9 + rng.normal(0, 0.05, 3000)
    lo, hi = block_bootstrap_skill(better, base, block=42)
    assert lo < 0.1 < hi and lo > 0.05  # true skill 10%, interval excludes 0
    lo2, hi2 = block_bootstrap_skill(base + rng.normal(0, 0.3, 3000), base, block=42)
    assert lo2 < 0 < hi2  # no real difference: the interval covers 0
    _, p1 = dm_from_losses(better, base, 1, two_sided=True, lags=8)
    _, p2 = dm_from_losses(base, better, 1, two_sided=True, lags=8)
    assert p1 == pytest.approx(p2) and p1 < 0.001  # symmetric: worse is as detectable as better
    assert holm(pd.Series([0.01, 0.04, np.nan, 0.03])).round(3).tolist()[:2] == [0.03, 0.06]


def test_prob_walk_forward_combination_and_scores():
    f = _frame()
    learners = [P.HistoricalRW(), P.EwmaRW(), P.GarchFHS()]
    names = [lr.name for lr in learners]
    folds = make_folds(len(f), 1, 150, 30)
    oof = P.run_quantile_walk_forward(f, learners, ["ret_1"], 1, folds, "1d")
    comb, recal, w = P.nested_combine(oof, names, 1, calib_window=200)
    assert np.allclose(w[names].sum(axis=1), 1)
    allq = pd.concat([oof, comb.assign(freq="1d", horizon=1), recal.assign(freq="1d", horizon=1)])
    scores = score_prob(allq, n_boot=200).set_index("model")
    assert set(scores.index) == {*names, "combo_crps", "combo_recal"}
    assert scores.loc["rw_historical", "crps_skill_vs_rw"] == pytest.approx(0)
    assert scores.loc["rw_ewma", "crps_skill_vs_ewma"] == pytest.approx(0)
    strong = scores["baseline"].iloc[0]
    assert scores.loc[strong, "crps"] == min(scores.loc["rw_historical", "crps"], scores.loc["rw_ewma", "crps"])
    assert scores.loc[strong, "crps_skill"] == pytest.approx(0)  # skill is vs the stronger baseline
    g = scores.loc["garch_fhs"]
    assert g["skill_lo95"] <= g["crps_skill"] <= g["skill_hi95"]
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

import numpy as np
import pandas as pd

from alphacast.features import engineering as fe
from tests.conftest import synthetic_chain, synthetic_network


def _daily(days=200):
    chain = synthetic_chain(days)
    return fe.daily_frame(fe.intraday_frame(chain, None), synthetic_network(chain), 61)


def test_daily_bars_are_consistent():
    d = _daily()
    assert (d["high"] >= d["close"]).all() and (d["low"] <= d["close"]).all()
    assert d["date"].is_monotonic_increasing
    # emission switches off half-way through the synthetic data
    assert d["tao_emission_day"].iloc[0] > 0 and d["tao_emission_day"].iloc[-1] == 0


def test_network_gate_features():
    d = _daily()
    assert d["net_rank"].between(1, 40).all()
    assert d["net_gate_value"].between(0, 1).all()
    assert np.allclose(d.groupby("date")["net_share"].sum(), d["net_share"])  # one row per day


def test_features_have_no_lookahead():
    """Changing the future must not change any feature value in the past."""
    d = _daily()
    cut = 150
    f_full = fe.make_features(d)
    future_shocked = d.copy()
    for c in ["open", "high", "low", "close", "tao_in", "volume_tao", "net_tao_flow"]:
        future_shocked.loc[cut:, c] = future_shocked.loc[cut:, c] * 3.0
    f_shock = fe.make_features(future_shocked)
    cols = fe.feature_columns(f_full)
    pd.testing.assert_frame_equal(f_full.loc[: cut - 1, cols], f_shock.loc[: cut - 1, cols])


def test_targets_are_forward_returns():
    f = fe.add_targets(fe.make_features(_daily()), [1, 7])
    lc = np.log(f["close"])
    assert np.isclose(f.loc[10, "y_7"], lc[17] - lc[10])
    assert f["y_7"].tail(7).isna().all()
    assert not any(c.startswith("y_") for c in fe.feature_columns(f))


def test_regime_features():
    dates = pd.Series(pd.to_datetime(["2025-03-01", "2025-12-20", "2026-08-01"], utc=True))
    r = fe.regime_features(dates)
    assert r["regime"].tolist() == ["dtao_launch", "first_halving", "emission_gate"]
    assert r.loc[2, "regime_after_emission_gate"] == 1 and r.loc[0, "regime_after_taoflow"] == 0

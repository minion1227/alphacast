"""Backtest replays: the headline model's out-of-sample forecasts, in prices, for "Replay a forecast"."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from alphacast.evaluation import replay
from alphacast.evaluation.probabilistic import qcol
from alphacast.storage import snapshot


def _oof(n: int = 6) -> pd.DataFrame:
    rows = []
    for model in ("combo_crps", "rw_historical"):
        for i, d in enumerate(pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC")):
            for h in (1, 2):
                r = {"model": model, "freq": "1d", "date": d, "horizon": h, "close": 1.0 + i,
                     "y_true": 0.01 * h if i < n - 1 else np.nan}  # the newest origin has no outcome yet
                r |= {qcol(lv): (lv - 0.5) * 0.2 for lv in replay.LEVELS}
                rows.append(r)
    return pd.DataFrame(rows)


def test_replay_keeps_the_headline_model_in_prices():
    rep = replay.frame(_oof(), keep={"1d": 4})
    assert set(rep["freq"]) == {"1d"} and rep["origin"].nunique() == 4  # the most recent four origins
    assert rep["origin"].min() == pd.Timestamp("2026-01-03", tz="UTC")
    r = rep[(rep["origin"] == pd.Timestamp("2026-01-03", tz="UTC")) & (rep["horizon"] == 2)].iloc[0]
    assert r["close"] == 3.0
    assert r["realised"] == pytest.approx(3.0 * np.exp(0.02))
    assert r[qcol(0.1)] == pytest.approx(3.0 * np.exp(-0.08)) and r[qcol(0.5)] == pytest.approx(3.0)
    assert rep.loc[rep["origin"] == rep["origin"].max(), "realised"].isna().all()  # not observed yet


def test_replay_bundle_is_columnar_strict_json():
    b = replay.bundle(replay.frame(_oof(), keep={"1d": 4}))
    json.dumps(b, allow_nan=False)
    d = b["1d"]
    assert b["levels"] == list(replay.LEVELS) and d["h"] == [1, 2]
    assert d["t"] == ["2026-01-03", "2026-01-04", "2026-01-05", "2026-01-06"]
    assert len(d["q"]) == len(d["y"]) == len(d["c"]) == 4
    assert all(q == sorted(q) for row in d["q"] for q in row)  # quantiles never cross
    assert d["y"][-1] == [None, None] and d["y"][0][1] == pytest.approx(3.0 * np.exp(0.02), rel=1e-4)


def test_the_snapshot_carries_the_replay():
    assert "prob_replay.parquet" in snapshot.ARTIFACT_FILES

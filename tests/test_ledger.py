"""Prospective track record: record as issued, score once the target snapshot exists. SYNTHETIC data."""

import json

import numpy as np
import pandas as pd
import pytest

from alphacast.evaluation import ledger
from alphacast.evaluation.probabilistic import LEVELS, QCOLS


def _snaps(start: str, n: int) -> pd.DataFrame:
    t = pd.date_range(start, periods=n, freq="4h", tz="UTC") + pd.Timedelta(minutes=70)  # 01:10, 05:10, ...
    rng = np.random.default_rng(0)
    return pd.DataFrame({"timestamp": t, "block": 9_000_000 + 1200 * np.arange(n),
                         "price": 0.004 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))})


def _forecast(snaps: pd.DataFrame, i_obs: int, issued: pd.Timestamp) -> pd.DataFrame:
    """Forecast rows like prob_pipeline writes: a 1-day path from the day's close and a 4h bar."""
    obs = snaps.iloc[i_obs]
    close = float(obs["price"])
    q = close * np.exp(np.linspace(-0.05, 0.05, len(LEVELS)))
    base = json.dumps({b: list(close * np.exp(np.linspace(-0.08, 0.08, len(LEVELS))))
                       for b in ("rw_historical", "rw_ewma")})
    rows = []
    for freq, h, step, blocks in (("1d", 1, pd.Timedelta(days=1), 7200), ("1d", 2, pd.Timedelta(days=1), 7200),
                                  ("4h", 1, pd.Timedelta(hours=4), 1200)):
        label = obs["timestamp"].floor("D") if freq == "1d" else obs["timestamp"]
        rows.append({"freq": freq, "horizon": h, "asof": label, "target_time": label + step * h,
                     "obs_time": obs["timestamp"], "obs_block": int(obs["block"]),
                     "target_obs_time": obs["timestamp"] + pd.Timedelta(seconds=12 * blocks * h),
                     "target_obs_block": int(obs["block"]) + blocks * h, "last_close": close,
                     "issued": issued, "spec": "test-spec", "baseline_quantiles": base,
                     **dict(zip(QCOLS, q, strict=True))})
    return pd.DataFrame(rows)


def test_record_is_append_only_and_scoring_waits_for_the_target(settings, tmp_path):
    lg = tmp_path / "ledger"
    snaps = _snaps("2026-12-01", 60)
    i_obs = 5  # 2026-12-01 21:10, the day's last snapshot
    issued = pd.Timestamp("2026-12-02 00:32", tz="UTC")
    _forecast(snaps, i_obs, issued).to_parquet(settings.artifacts_dir / "prob_forecast.parquet")

    # only the snapshots up to the issue time exist so far: nothing can be scored
    snaps[snaps["timestamp"] <= issued].to_parquet(settings.processed_dir / "silver_intraday.parquet")
    assert ledger.record(settings, lg) == 3
    assert ledger.record(settings, lg) == 0  # rerunning the same day adds nothing
    assert ledger.score(settings, lg) == 0

    # one more 4h snapshot: the 4h forecast matures, the daily ones do not
    snaps.iloc[: i_obs + 2].to_parquet(settings.processed_dir / "silver_intraday.parquet")
    assert ledger.score(settings, lg) == 1
    out = pd.read_csv(lg / "outcomes.csv")
    assert out["realised_block"].iloc[0] == snaps["block"].iloc[i_obs + 1]

    # two more days of snapshots: both daily targets (the days' last snapshots) mature
    snaps.iloc[: i_obs + 14].to_parquet(settings.processed_dir / "silver_intraday.parquet")
    assert ledger.score(settings, lg) == 2
    assert ledger.score(settings, lg) == 0  # never scored twice
    out = pd.read_csv(lg / "outcomes.csv").set_index("id")
    d1 = out.loc["test-spec|1d|9006000|h1"]
    assert pd.Timestamp(d1["realised_time"]) == pd.Timestamp("2026-12-02 21:10", tz="UTC")
    assert d1["crps"] < d1["crps_rw_historical"]  # the tighter forecast wins on a small move
    issued_rows = pd.read_csv(lg / "issued.csv")
    assert len(issued_rows) == 3 and (issued_rows["issued"] == "2026-12-02T00:32:00Z").all()

    s = ledger.summary(lg, now=pd.Timestamp("2026-12-04 12:00", tz="UTC"))
    assert s["spec"] == "test-spec" and s["n_issued"] == 3 and s["n_scored"] == 3 and s["n_pending"] == 0
    assert s["runs_expected"] == 3 and s["runs_missed"] == 2  # issued on the 2nd only; 3rd and 4th missed
    h1 = next(r for r in s["by_horizon"] if r["freq"] == "1d" and r["h"] == 1)
    assert h1["scored"] == 1 and h1["skill"] > 0 and h1["cov80"] in (0.0, 1.0)
    json.dumps(s, allow_nan=False)


def test_record_leaves_out_a_forecast_issued_after_its_target(settings, tmp_path):
    """Observation 2026-12-01 21:10: the 4h target is 12-02 01:10, the 1-day targets 12-02 and 12-03 21:10."""
    lg, snaps = tmp_path / "ledger", _snaps("2026-12-01", 20)
    path = settings.artifacts_dir / "prob_forecast.parquet"

    _forecast(snaps, 5, pd.Timestamp("2026-12-05", tz="UTC")).to_parquet(path)  # every target has passed
    assert ledger.record(settings, lg) == 0 and not (lg / "issued.csv").exists()

    _forecast(snaps, 5, pd.Timestamp("2026-12-02 02:00", tz="UTC")).to_parquet(path)  # only the 4h one has
    assert ledger.record(settings, lg) == 2
    rec = pd.read_csv(lg / "issued.csv")
    assert set(zip(rec["freq"], rec["horizon"], strict=True)) == {("1d", 1), ("1d", 2)}
    assert (pd.to_datetime(rec["issued"]) < pd.to_datetime(rec["target_obs_time"])).all()

    _forecast(snaps, 5, pd.Timestamp("2026-12-01 20:00", tz="UTC")).to_parquet(path)  # before its observation
    with pytest.raises(ValueError, match="before its observation"):
        ledger.record(settings, lg)


def test_previous_issue_is_the_last_night_before_the_current_one(settings, tmp_path):
    """The dashboard's "Compare with previous issue": the latest earlier issue with its target snapshots and
    quantiles; a rerun the same night is not "previous", and the first issue has none."""
    lg = tmp_path / "ledger"
    snaps = _snaps("2026-12-01", 60)
    snaps.to_parquet(settings.processed_dir / "silver_intraday.parquet")
    first, second = pd.Timestamp("2026-12-02 00:32", tz="UTC"), pd.Timestamp("2026-12-03 00:31", tz="UTC")
    for i_obs, issued in ((5, first), (11, second)):
        _forecast(snaps, i_obs, issued).to_parquet(settings.artifacts_dir / "prob_forecast.parquet")
        assert ledger.record(settings, lg) == 3

    assert ledger.previous_issue(None, lg) is None
    assert ledger.previous_issue(first.isoformat(), lg) is None  # nothing before the first issue
    for now in (second, second + pd.Timedelta(minutes=20)):  # a rerun of the same night still compares with the day before
        p = ledger.previous_issue(now.isoformat(), lg)
        assert pd.Timestamp(p["issued"]) == first and p["spec"] == "test-spec"
        assert p["levels"] == [0.025, 0.1, 0.5, 0.9, 0.975]
        assert [(r["freq"], r["h"]) for r in p["rows"]] == [("1d", 1), ("1d", 2), ("4h", 1)]
        r1 = p["rows"][0]
        assert r1["obs_block"] == snaps["block"].iloc[5] and r1["last"] == pytest.approx(snaps["price"].iloc[5])
        assert r1["q"] == sorted(r1["q"]) and r1["q"][2] == pytest.approx(r1["last"])
        # the 2-day target of the first issue is the 1-day target of the second: the two can be compared there
        assert pd.Timestamp(p["rows"][1]["target"]) == pd.Timestamp("2026-12-03", tz="UTC")
    assert pd.Timestamp(ledger.previous_issue((second + pd.Timedelta(days=1)).isoformat(), lg)["issued"]) == second

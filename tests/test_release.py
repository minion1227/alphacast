"""The release gate refuses a forecast table with a missing, duplicated or broken row, including the 4-hour
rows (the strongest result), and accepts the committed one."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from alphacast.evaluation import release

SNAP = Path(__file__).resolve().parents[1] / "snapshot" / "artifacts" / "prob_forecast.parquet"


@pytest.fixture()
def fc() -> pd.DataFrame:
    return pd.read_parquet(SNAP)


@pytest.fixture()
def now(fc) -> pd.Timestamp:
    return release._ts(fc["issued"].iloc[0]) + pd.Timedelta(minutes=5)


def test_the_published_forecast_passes(fc, settings, now):
    assert release.check(fc, settings, now) == []
    assert len(fc) == len(release.expected_rows(settings)) == 10
    lead = release.lead_times(fc)
    assert (lead > pd.Timedelta(0)).all() and lead[("4h", 1)] < pd.Timedelta(hours=4)


def _one(fc, freq, h):
    return (fc["freq"] == freq) & (fc["horizon"] == h)


@pytest.mark.parametrize("breakit, expect", [
    (lambda f: pd.concat([f, f[_one(f, "4h", 1)]]), "duplicate rows: [('4h', 1)]"),
    (lambda f: f[~_one(f, "4h", 6)], "missing rows: [('4h', 6)]"),
    (lambda f: f.assign(q500=f["q500"].where(~_one(f, "4h", 3), f["q975"] * 2)), "4h h=3: quantiles cross"),
    (lambda f: f.assign(q025=f["q025"].where(~_one(f, "4h", 1), float("nan"))), "4h h=1: quantiles must be finite"),
    (lambda f: f.assign(prob_up=f["prob_up"].where(~_one(f, "4h", 1), 1.2)), "4h h=1: prob_up=1.2 outside [0, 1]"),
    (lambda f: f.assign(issued=f["issued"].where(~_one(f, "1d", 1), f["target_obs_time"])), "1d h=1: needs observation <= issue < target"),
    (lambda f: f.assign(issued=f["issued"].where(~_one(f, "4h", 1), f["obs_time"] - pd.Timedelta(hours=1))), "4h h=1: needs observation <= issue < target"),
    (lambda f: f.assign(target_obs_block=f["target_obs_block"].where(~_one(f, "1d", 7), f["obs_block"])), "1d h=7: target block"),
])
def test_a_broken_row_is_refused(fc, settings, now, breakit, expect):
    problems = release.check(breakit(fc.copy()), settings, now)
    assert any(p.startswith(expect) for p in problems), problems


def test_stale_data_is_refused(fc, settings):
    late = release._ts(fc["obs_time"].max()) + pd.Timedelta(days=4)
    assert any("did not update" in p for p in release.check(fc, settings, late))


def test_a_4h_target_that_passed_during_the_run_is_published_with_a_note(fc, settings, now):
    late = fc.assign(issued=fc["issued"].where(~_one(fc, "4h", 1), fc["target_obs_time"] + pd.Timedelta(minutes=2)))
    notes: list[str] = []
    assert release.check(late, settings, now, notes) == []
    assert len(notes) == 1 and notes[0].startswith("4h h=1: target") and "not recorded" in notes[0]

"""The SQL warehouse keeps one row per key: a duplicated day is refused before anything is written, and
replaying the same load leaves row counts and aggregates unchanged."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from alphacast.storage import warehouse


def _daily(n: int = 40) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    return pd.DataFrame({"date": pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC"),
                         "close": 0.004 * np.exp(np.cumsum(rng.normal(0, 0.02, n))),
                         "net_tao_flow": rng.normal(0, 50, n)})


def _counts(settings) -> tuple[int, float]:
    r = warehouse.read_sql(settings, "SELECT COUNT(*) AS n, SUM(net_tao_flow) AS flow FROM silver_daily")
    return int(r["n"].iloc[0]), round(float(r["flow"].iloc[0]), 9)


def test_a_duplicated_day_is_refused_and_the_old_table_survives(settings):
    d = _daily()
    warehouse.write_table(settings, d, "silver_daily")
    before = _counts(settings)
    with pytest.raises(ValueError, match="share a key"):
        warehouse.write_table(settings, pd.concat([d, d.tail(1)]), "silver_daily")
    assert _counts(settings) == before  # nothing was replaced
    with pytest.raises(ValueError, match="null values"):
        warehouse.write_table(settings, d.assign(date=d["date"].where(d.index != 3)), "silver_daily")
    with pytest.raises(ValueError, match="no row identity"):
        warehouse.write_table(settings, d, "some_new_table")


def test_replaying_a_load_keeps_counts_and_aggregates(settings):
    d = _daily()
    warehouse.write_table(settings, d, "silver_daily")
    first = _counts(settings)
    warehouse.write_table(settings, d, "silver_daily")
    assert _counts(settings) == first == (len(d), round(float(d["net_tao_flow"].sum()), 9))


def test_the_key_is_enforced_by_a_unique_index(settings):
    warehouse.write_table(settings, _daily(), "silver_daily")
    idx = warehouse.read_sql(settings, "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'silver_daily'")
    assert "ux_silver_daily" in set(idx["name"]) and "UNIQUE" in idx["sql"].iloc[0].upper()

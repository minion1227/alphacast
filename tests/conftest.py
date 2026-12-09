"""Shared fixtures. All market data here is SYNTHETIC (seeded random walk) and
exists only to exercise the code paths offline - never to evaluate models."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from alphacast.config import Settings


def synthetic_chain(days: int = 260, per_day: int = 6, seed: int = 0) -> pd.DataFrame:
    """SYNTHETIC raw chain snapshots shaped like chain_sn61.parquet."""
    rng = np.random.default_rng(seed)
    n = days * per_day
    price = 0.004 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    tao_in = 5_000 + np.cumsum(rng.normal(0, 20, n)).clip(-4_000)
    alpha_in = tao_in / price
    t0 = pd.Timestamp("2025-03-01", tz="UTC").value // 10**6
    return pd.DataFrame({
        "block": 5_000_000 + np.arange(n) * 1_200,
        "timestamp_ms": t0 + np.arange(n) * (86_400_000 // per_day),
        "tao_in_rao": (tao_in * 1e9).astype("int64"),
        "alpha_in_rao": (alpha_in * 1e9).astype("int64"),
        "alpha_out_rao": (2 * alpha_in * 1e9).astype("int64"),
        "volume_cum_rao": np.cumsum(rng.uniform(1, 50, n) * 1e9).astype("int64"),
        "tao_in_emission_rao": np.where(np.arange(n) > n // 2, 0, 2_000_000),
        "alpha_in_emission_rao": np.full(n, 400_000_000),
        "alpha_out_emission_rao": np.full(n, 800_000_000),
        "moving_price": pd.Series(price).ewm(span=60).mean().to_numpy(),
        "alpha_sqrt_price": np.sqrt(price),
        "swap_v3_initialized": True,
        "price": price,
    })


def synthetic_network(chain: pd.DataFrame, n_subnets: int = 40, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    daily = chain.iloc[::6]
    rows = []
    for _, r in daily.iterrows():
        for n in [*range(1, n_subnets), 61]:
            mp = r["moving_price"] if n == 61 else rng.uniform(0.001, 0.05)
            rows.append({"block": r["block"], "timestamp_ms": r["timestamp_ms"], "netuid": n, "moving_price": mp})
    return pd.DataFrame(rows)


@pytest.fixture()
def settings(tmp_path) -> Settings:
    s = Settings(data_dir=tmp_path / "data", artifacts_dir=tmp_path / "artifacts",
                 database_url=f"sqlite:///{(tmp_path / 'wh.db').as_posix()}", horizons=[1, 7],
                 min_train_days=90, test_fold_days=30, enable_deep_learning=False, openai_api_key=None)
    s.ensure_dirs()
    return s


@pytest.fixture()
def raw_data(settings):
    chain = synthetic_chain()
    chain.to_parquet(settings.raw_dir / f"chain_sn{settings.netuid}.parquet", index=False)
    synthetic_network(chain).to_parquet(settings.raw_dir / "network_daily.parquet", index=False)
    return chain

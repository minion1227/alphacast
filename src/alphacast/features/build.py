"""Raw (bronze) -> silver (intraday, daily) -> gold (feature matrix) build step."""

from __future__ import annotations

import logging

import pandas as pd

from alphacast.config import Settings
from alphacast.features import engineering as fe
from alphacast.storage import warehouse

log = logging.getLogger(__name__)


def load_raw(settings: Settings) -> tuple[pd.DataFrame, pd.DataFrame | None, pd.DataFrame | None]:
    raw = settings.raw_dir
    chain = pd.read_parquet(raw / f"chain_sn{settings.netuid}.parquet")
    market = pd.read_parquet(raw / "tao_usd_hourly.parquet") if (raw / "tao_usd_hourly.parquet").exists() else None
    network = pd.read_parquet(raw / "network_daily.parquet") if (raw / "network_daily.parquet").exists() else None
    return chain, market, network


def build_all(settings: Settings, publish: bool = True) -> pd.DataFrame:
    chain, market, network = load_raw(settings)
    intraday = fe.intraday_frame(chain, market)
    daily = fe.daily_frame(intraday, network, settings.netuid)
    # drop the still-forming current UTC day so every row is a complete bar
    daily = daily[daily["date"] < pd.Timestamp.now(tz="UTC").floor("D")]
    gold = fe.add_targets(fe.make_features(daily), settings.horizons)

    p = settings.processed_dir
    p.mkdir(parents=True, exist_ok=True)
    intraday.to_parquet(p / "silver_intraday.parquet", index=False)
    daily.to_parquet(p / "silver_daily.parquet", index=False)
    gold.to_parquet(p / "gold_features.parquet", index=False)
    log.info("build: intraday=%d daily=%d features=%d cols (%s .. %s)", len(intraday), len(daily),
             len(fe.feature_columns(gold)), daily["date"].min().date(), daily["date"].max().date())

    if publish:
        warehouse.write_table(settings, intraday, "silver_intraday")
        warehouse.write_table(settings, daily, "silver_daily")
        warehouse.write_table(settings, gold, "gold_features")
    return gold

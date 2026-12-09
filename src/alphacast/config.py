"""Central configuration.

Every setting can be overridden with an environment variable (or a `.env` file);
see `.env.example` for the full list. Defaults are chosen so the whole pipeline
runs locally with zero accounts: public archive node, Binance public market data,
a SQLite warehouse and local file artifacts.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- target -----------------------------------------------------------
    netuid: int = Field(61, description="Subnet to forecast (61 = RedTeam).")

    # --- ingestion --------------------------------------------------------
    # Public archive endpoints; reads are spread across all of them (paced workers per endpoint).
    archive_rpc_urls: list[str] = [
        "https://archive.chain.opentensor.ai",
        "https://bittensor-finney.api.onfinality.io/public",
    ]
    rpc_min_interval: float = 0.25  # min seconds between requests to one endpoint
    rpc_workers_per_endpoint: int = 4
    # First block sampled. dTAO launched 2025-02-13; blocks before a subnet's
    # pool existed are dropped automatically.
    start_block: int = 4_910_000
    # 1200 blocks x 12 s = 4 hours between samples (6 per day). Set 300 for hourly
    # if you have a private archive node / higher rate limits.
    sample_every_blocks: int = 1_200
    # Network-wide snapshot (all subnets' moving prices) once a day.
    network_every_blocks: int = 7_200
    market_symbol: str = "TAOUSDT"

    # --- storage ----------------------------------------------------------
    data_dir: Path = PROJECT_ROOT / "data"
    artifacts_dir: Path = PROJECT_ROOT / "artifacts"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'warehouse.db').as_posix()}"
    mongo_uri: str | None = None  # optional raw (bronze) landing zone
    redis_url: str | None = None  # optional API cache
    s3_bucket: str | None = None  # optional artifact store
    s3_prefix: str = "alphacast"

    # --- modelling --------------------------------------------------------
    horizons: list[int] = [1, 3, 7]  # days ahead
    min_train_days: int = 180
    test_fold_days: int = 30
    random_seed: int = 42
    enable_deep_learning: bool = True

    # --- probabilistic (distribution) forecasting ----------------------------
    prob_daily_horizons: list[int] = [1, 2, 3, 4, 5, 6, 7]  # days ahead (full weekly path)
    prob_intraday_horizons: list[int] = [1, 3, 6]  # 4-hour bars ahead: 4h, 12h, 24h
    enable_chronos: bool = True  # zero-shot pretrained forecasters (extra: foundation)
    chronos_models: list[str] = ["amazon/chronos-3-mini", "amazon/chronos-3-small"]
    chronos_intraday_model: str = "amazon/chronos-3-mini"

    # --- LLM / RAG ---------------------------------------------------------
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_embedding_model: str = "text-embedding-3-small"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    def ensure_dirs(self) -> None:
        for d in (self.raw_dir, self.processed_dir, self.artifacts_dir):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_regimes() -> list[dict]:
    """Protocol regime changes that alter how alpha is emitted/priced."""
    with open(PROJECT_ROOT / "config" / "regimes.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)["regimes"]

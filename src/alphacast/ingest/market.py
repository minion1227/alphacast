"""TAO/USD market data (hourly OHLCV) from public, key-less endpoints.

Primary: Binance public market-data mirror (data-api.binance.vision), full history.
Fallback: Kraken OHLC (only the most recent 720 candles).
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
import pandas as pd
from tenacity import retry, stop_after_attempt, wait_exponential

from alphacast.config import Settings

log = logging.getLogger(__name__)
BINANCE = "https://data-api.binance.vision/api/v3/klines"
KRAKEN = "https://api.kraken.com/0/public/OHLC"
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades",
        "taker_base", "taker_quote", "ignore"]


@retry(stop=stop_after_attempt(5), wait=wait_exponential(max=20), reraise=True)
def _get(client: httpx.Client, url: str, params: dict):
    r = client.get(url, params=params)
    r.raise_for_status()
    return r.json()


def fetch_binance(symbol: str, start_ms: int, interval: str = "1h") -> pd.DataFrame:
    rows: list = []
    with httpx.Client(timeout=30) as client:
        cursor = start_ms
        while True:
            batch = _get(client, BINANCE, {"symbol": symbol, "interval": interval, "startTime": cursor, "limit": 1000})
            if not batch:
                break
            rows.extend(batch)
            cursor = batch[-1][6] + 1
            if len(batch) < 1000:
                break
    df = pd.DataFrame(rows, columns=COLS)
    out = pd.DataFrame({"timestamp": pd.to_datetime(df["open_time"], unit="ms", utc=True)})
    for c in ["open", "high", "low", "close", "volume", "quote_volume"]:
        out[f"tao_usd_{c}" if c != "volume" else "tao_volume"] = df[c].astype(float)
    return out.rename(columns={"tao_usd_quote_volume": "usd_volume"})


def fetch_kraken(since_s: int) -> pd.DataFrame:
    with httpx.Client(timeout=30) as client:
        data = _get(client, KRAKEN, {"pair": "TAOUSD", "interval": 60, "since": since_s})["result"]
    raw = pd.DataFrame(next(v for k, v in data.items() if k != "last"),
                       columns=["t", "open", "high", "low", "close", "vwap", "volume", "count"])
    out = pd.DataFrame({"timestamp": pd.to_datetime(raw["t"].astype(int), unit="s", utc=True)})
    for c in ["open", "high", "low", "close"]:
        out[f"tao_usd_{c}"] = raw[c].astype(float)
    out["tao_volume"] = raw["volume"].astype(float)
    out["usd_volume"] = out["tao_volume"] * raw["vwap"].astype(float)
    return out


def backfill_market(settings: Settings, start: str = "2025-02-01") -> pd.DataFrame:
    path: Path = settings.raw_dir / "tao_usd_hourly.parquet"
    existing = pd.read_parquet(path) if path.exists() else None
    start_ts = pd.Timestamp(start, tz="UTC") if existing is None else existing["timestamp"].max()
    try:
        new = fetch_binance(settings.market_symbol, int(start_ts.timestamp() * 1000))
    except httpx.HTTPError as exc:
        log.warning("Binance failed (%s); falling back to Kraken (recent 720h only)", exc)
        new = fetch_kraken(int(start_ts.timestamp()))
    df = pd.concat([existing, new]) if existing is not None else new
    df = df.drop_duplicates("timestamp", keep="last").sort_values("timestamp").reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    log.info("market: %d hourly candles (%s .. %s)", len(df), df.timestamp.min(), df.timestamp.max())
    return df

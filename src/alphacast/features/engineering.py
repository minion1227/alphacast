"""Feature engineering (pandas reference implementation).

All features at row t use information available at the close of day t only.
Targets are forward log returns ``y_h = log(close[t+h] / close[t])``.
A PySpark port lives in ``spark_features.py`` and is parity-tested against this module.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphacast.config import load_regimes
from alphacast.ingest.substrate import RAO_PER_TAO

BLOCKS_PER_DAY = 7_200
GATE_RANK = 32  # EmissionBarRank (spec 440)
GATE_H = 3.0


# --------------------------------------------------------------------------- silver: intraday
def intraday_frame(chain: pd.DataFrame, market: pd.DataFrame | None) -> pd.DataFrame:
    df = chain.dropna(subset=["tao_in_rao", "alpha_in_rao"]).copy()  # drop snapshots before the pool existed
    df["price"] = df["tao_in_rao"] / df["alpha_in_rao"]  # == runtime swap_currentAlphaPrice (see substrate.spot_price)
    df["timestamp"] = pd.to_datetime(df["timestamp_ms"], unit="ms", utc=True)
    df = df.sort_values("timestamp").drop_duplicates("timestamp")
    out = pd.DataFrame({
        "timestamp": df["timestamp"],
        "block": df["block"],
        "price": df["price"],
        "moving_price": df["moving_price"],
        "tao_in": df["tao_in_rao"] / RAO_PER_TAO,
        "alpha_in": df["alpha_in_rao"] / RAO_PER_TAO,
        "alpha_out": df["alpha_out_rao"] / RAO_PER_TAO,
        "volume_cum": df["volume_cum_rao"].astype(float) / RAO_PER_TAO,
        "tao_emission_per_block": df["tao_in_emission_rao"] / RAO_PER_TAO,
        "alpha_emission_per_block": (df["alpha_in_emission_rao"] + df["alpha_out_emission_rao"].fillna(0)) / RAO_PER_TAO,
    })
    # diagnostic only, never a feature: the swap's stored price (AlphaSqrtPrice squared). It froze on SN61 from
    # June to August 2026 while the reserves moved, which is why every price above comes from the reserves.
    if "alpha_sqrt_price" in df:
        out["stored_price"] = pd.to_numeric(df["alpha_sqrt_price"], errors="coerce") ** 2
    if market is not None and len(market):
        m = market.sort_values("timestamp")[["timestamp", "tao_usd_close", "usd_volume"]]
        out = pd.merge_asof(out, m, on="timestamp", direction="backward", tolerance=pd.Timedelta("2h"))
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- silver: daily
def network_daily(network: pd.DataFrame, netuid: int) -> pd.DataFrame:
    """Per-day emission-share, rank and spec-440 gate features for the target subnet."""
    if network is None or network.empty:
        return pd.DataFrame()
    n = network[network["netuid"] > 0].copy()  # netuid 0 rows are fetch sentinels
    n["date"] = pd.to_datetime(n["timestamp_ms"], unit="ms", utc=True).dt.floor("D")
    n = n.sort_values("block").groupby(["date", "netuid"], as_index=False).last()
    n["moving_price"] = n["moving_price"].clip(lower=0).fillna(0)
    n["share"] = n["moving_price"] / n.groupby("date")["moving_price"].transform("sum")
    n["rank"] = n.groupby("date")["share"].rank(ascending=False, method="first")
    n["n_subnets"] = n.groupby("date")["netuid"].transform("count")
    theta = n[n["rank"] == GATE_RANK].set_index("date")["share"].rename("gate_theta")
    tgt = n[n["netuid"] == netuid].set_index("date")[["share", "rank", "n_subnets"]]
    tgt = tgt.join(theta)
    s, th = tgt["share"], tgt["gate_theta"]
    tgt["gate_value"] = s**GATE_H / (s**GATE_H + th**GATE_H)
    tgt["share_over_bar"] = np.log((s + 1e-12) / (th + 1e-12))
    return tgt.add_prefix("net_").reset_index()


def daily_frame(intraday: pd.DataFrame, network: pd.DataFrame | None = None, netuid: int = 61) -> pd.DataFrame:
    h = intraday.set_index("timestamp")
    g = h.resample("1D")
    d = pd.DataFrame({
        "open": g["price"].first(),
        "high": g["price"].max(),
        "low": g["price"].min(),
        "close": g["price"].last(),
        "moving_price": g["moving_price"].last(),
        "tao_in": g["tao_in"].last(),
        "alpha_in": g["alpha_in"].last(),
        "alpha_out": g["alpha_out"].last(),
        "volume_cum": g["volume_cum"].last(),
        "tao_emission_per_block": g["tao_emission_per_block"].mean(),
        "alpha_emission_per_block": g["alpha_emission_per_block"].mean(),
        "n_samples": g["price"].count(),
        # the snapshot the close is read from, so a daily close can be traced to its block
        "close_block": g["block"].last(),
        "close_time": h.assign(_t=h.index)["_t"].resample("1D").last(),
    })
    if "stored_price" in h:  # the value at the close snapshot itself (last() would skip a missing one)
        d["stored_price"] = h["stored_price"].reindex(d["close_time"]).to_numpy()
    if "tao_usd_close" in h:
        d["tao_usd"] = g["tao_usd_close"].last()
        d["usd_volume_tao_market"] = g["usd_volume"].sum()
    # intraday realised volatility (daily-scaled) from the intraday samples' log returns
    hr = np.log(h["price"]).diff()
    d["realized_vol"] = hr.resample("1D").std() * np.sqrt(d["n_samples"])
    d = d[d["n_samples"] > 0].copy()
    d["volume_tao"] = d["volume_cum"].diff().clip(lower=0)
    d["tao_emission_day"] = d["tao_emission_per_block"] * BLOCKS_PER_DAY
    # net TAO flow = pool TAO change not explained by emission injection
    d["net_tao_flow"] = d["tao_in"].diff() - d["tao_emission_day"]
    d.index.name = "date"
    d = d.reset_index()
    if network is not None and len(network):
        d = d.merge(network_daily(network, netuid), on="date", how="left")
    return d


# --------------------------------------------------------------------------- gold: features
def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    down = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / down.replace(0, np.nan))


def _zscore(x: pd.Series, n: int) -> pd.Series:
    return (x - x.rolling(n).mean()) / x.rolling(n).std()


def regime_features(dates: pd.Series) -> pd.DataFrame:
    regimes = sorted(load_regimes(), key=lambda r: r["date"])
    out = pd.DataFrame(index=dates.index)
    current = pd.Series("pre", index=dates.index)
    since = pd.Series(np.nan, index=dates.index)
    for r in regimes:
        t = pd.Timestamp(r["date"], tz="UTC")
        active = dates >= t
        out[f"regime_after_{r['key']}"] = active.astype(int)
        current = current.where(~active, r["key"])
        since = since.where(~active, (dates - t).dt.days)
    out["days_since_regime_change"] = since
    out["regime"] = current
    return out


def make_features(daily: pd.DataFrame) -> pd.DataFrame:
    d = daily.sort_values("date").reset_index(drop=True).copy()
    lc = np.log(d["close"])
    f = pd.DataFrame({"date": d["date"], "close": d["close"]})

    # --- price dynamics
    r1 = lc.diff()
    for k in (1, 3, 7, 14, 30):
        f[f"ret_{k}"] = lc.diff(k)
    for lag in range(1, 6):
        f[f"ret_1_lag{lag}"] = r1.shift(lag)
    f["vol_7"] = r1.rolling(7).std()
    f["vol_30"] = r1.rolling(30).std()
    f["vol_ratio"] = f["vol_7"] / f["vol_30"]
    f["realized_vol"] = d["realized_vol"]
    f["hl_range"] = np.log(d["high"] / d["low"])
    f["rsi_14"] = _rsi(d["close"])
    ema12, ema26 = d["close"].ewm(span=12).mean(), d["close"].ewm(span=26).mean()
    macd = ema12 - ema26
    f["macd_hist_norm"] = (macd - macd.ewm(span=9).mean()) / d["close"]
    f["bb_z_20"] = _zscore(d["close"], 20)
    f["ma_ratio_7_30"] = d["close"].rolling(7).mean() / d["close"].rolling(30).mean() - 1
    f["dist_ma_90"] = lc - np.log(d["close"].rolling(90, min_periods=30).mean())
    f["drawdown"] = lc - np.log(d["close"].cummax())
    f["spot_vs_moving"] = lc - np.log(d["moving_price"].clip(lower=1e-12))

    # --- pool / liquidity / flows
    f["log_tao_in"] = np.log(d["tao_in"])
    f["d_log_tao_in_7"] = f["log_tao_in"].diff(7)
    f["flow_1d"] = d["net_tao_flow"] / d["tao_in"].shift(1)
    f["flow_7d"] = d["net_tao_flow"].rolling(7).sum() / d["tao_in"].shift(7)
    f["flow_ema_30"] = f["flow_1d"].ewm(halflife=30).mean()
    f["log_volume"] = np.log1p(d["volume_tao"])
    f["turnover"] = d["volume_tao"] / d["tao_in"]
    f["volume_z_30"] = _zscore(f["log_volume"], 30)
    f["alpha_out_growth_7"] = np.log(d["alpha_out"]).diff(7)

    # --- emissions
    f["tao_emission_day"] = d["tao_emission_day"]
    f["emission_yield"] = d["tao_emission_day"] / d["tao_in"]
    f["emission_zero"] = (d["tao_emission_per_block"] <= 0).astype(int)

    # --- network-wide (emission gate)
    for c in ["net_share", "net_rank", "net_gate_value", "net_share_over_bar"]:
        if c in d:
            f[c] = d[c].ffill()
    if "net_rank" in d:
        f["net_rank_change_7"] = f["net_rank"].diff(7)

    # --- TAO market
    if "tao_usd" in d:
        ltao = np.log(d["tao_usd"].ffill())
        f["tao_ret_1"] = ltao.diff()
        f["tao_ret_7"] = ltao.diff(7)
        f["tao_vol_14"] = ltao.diff().rolling(14).std()
        f["alpha_usd"] = d["close"] * d["tao_usd"]

    # --- calendar / regimes
    f["dow"] = d["date"].dt.day_of_week
    f = pd.concat([f, regime_features(d["date"])], axis=1)
    return f.replace([np.inf, -np.inf], np.nan)


def add_targets(f: pd.DataFrame, horizons: list[int]) -> pd.DataFrame:
    lc = np.log(f["close"])
    for h in horizons:
        f[f"y_{h}"] = lc.shift(-h) - lc
    return f


NON_FEATURES = {"date", "close", "regime", "alpha_usd"}


def feature_columns(f: pd.DataFrame) -> list[str]:
    return [c for c in f.columns if c not in NON_FEATURES and not c.startswith("y_")]

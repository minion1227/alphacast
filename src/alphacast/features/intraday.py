"""Gold features on the 4-hour grid (one row per 1,200-block chain snapshot).

Used to test whether short-horizon moves (4h / 12h / 24h) carry signal that
daily bars average away. Every feature at bar t uses only snapshots <= t; the
daily network features are taken from the *previous* completed UTC day.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphacast.features.engineering import regime_features

BAR_HOURS = 4
BARS_PER_DAY = 24 // BAR_HOURS
NON_FEATURES = {"date", "close", "regime", "block"}


def make_intraday_features(intraday: pd.DataFrame, daily_gold: pd.DataFrame | None = None) -> pd.DataFrame:
    s = intraday.sort_values("timestamp").reset_index(drop=True)
    lc = np.log(s["price"])
    r1 = lc.diff()
    f = pd.DataFrame({"date": s["timestamp"], "block": s["block"], "close": s["price"]})

    for k in (1, 3, 6, 18, 42):  # 4h, 12h, 1d, 3d, 7d
        f[f"ret_{k}"] = lc.diff(k)
    for lag in (1, 2, 3):
        f[f"ret_1_lag{lag}"] = r1.shift(lag)
    f["abs_ret_1"] = r1.abs()
    f["vol_6"] = r1.rolling(6).std()
    f["vol_42"] = r1.rolling(42).std()
    f["vol_ratio"] = f["vol_6"] / f["vol_42"]
    f["spot_vs_moving"] = lc - np.log(s["moving_price"].clip(lower=1e-12))
    f["dist_ma_42"] = lc - np.log(s["price"].rolling(42).mean())

    # flows: pool TAO change not explained by emission injected over the bar
    blocks = s["block"].diff()
    flow = s["tao_in"].diff() - s["tao_emission_per_block"] * blocks
    f["flow_1"] = flow / s["tao_in"].shift(1)
    f["flow_6"] = flow.rolling(6).sum() / s["tao_in"].shift(6)
    f["flow_42"] = flow.rolling(42).sum() / s["tao_in"].shift(42)
    f["flow_ema_18"] = f["flow_1"].ewm(halflife=18).mean()
    vol_tao = s["volume_cum"].diff().clip(lower=0)
    f["turnover"] = vol_tao / s["tao_in"]
    f["turnover_6"] = vol_tao.rolling(6).sum() / s["tao_in"]
    f["log_tao_in"] = np.log(s["tao_in"])
    f["emission_yield"] = s["tao_emission_per_block"] * 7200 / s["tao_in"]

    if "tao_usd_close" in s:
        lt = np.log(s["tao_usd_close"].ffill())
        f["tao_ret_1"] = lt.diff()
        f["tao_ret_6"] = lt.diff(6)
        f["tao_vol_42"] = lt.diff().rolling(42).std()

    hour = s["timestamp"].dt.hour + s["timestamp"].dt.minute / 60
    f["hour_sin"] = np.sin(2 * np.pi * hour / 24)
    f["hour_cos"] = np.cos(2 * np.pi * hour / 24)

    if daily_gold is not None:
        cols = [c for c in ("net_gate_value", "net_rank", "net_share_over_bar", "vol_30") if c in daily_gold]
        if cols:
            d = daily_gold[["date", *cols]].copy()
            d["avail"] = d["date"] + pd.Timedelta(days=1)  # day D is complete at 00:00 of D+1
            d = d.rename(columns={c: f"d_{c}" for c in cols}).drop(columns="date").sort_values("avail")
            f = pd.merge_asof(f.sort_values("date"), d, left_on="date", right_on="avail",
                              direction="backward").drop(columns="avail")

    f = pd.concat([f, regime_features(f["date"])], axis=1)
    return f.replace([np.inf, -np.inf], np.nan).reset_index(drop=True)


def add_intraday_targets(f: pd.DataFrame, horizons: list[int]) -> pd.DataFrame:
    lc = np.log(f["close"])
    for h in horizons:
        f[f"y_{h}"] = lc.shift(-h) - lc
    return f


def intraday_feature_columns(f: pd.DataFrame) -> list[str]:
    return [c for c in f.columns if c not in NON_FEATURES and not c.startswith("y_")]

"""Everything the web dashboard shows, as one JSON-ready dict (plus the analyst's knowledge chunks).

Built from a local pipeline run when there is one, else from the committed ``snapshot/``.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Any

import pandas as pd

from alphacast.config import Settings, get_settings, load_regimes
from alphacast.ingest import substrate
from alphacast.storage import snapshot

REPO = "https://github.com/minion1227/alphacast"
HEADLINE = "combo_crps"
BASELINE = "rw_historical"
# fixed order = fixed colour per model in the charts (colour follows the entity, never its rank)
PROB_MODELS = ["combo_crps", "combo_recal", "garch_fhs", "chronos3_mini", "chronos3_mini_cov", "chronos3_small",
               "lgbm_quantile", "qr_har"]
PROB_LABELS = {"combo_crps": "Combined (headline)", "combo_recal": "Combined + recalibrated (rejected)",
               "garch_fhs": "GJR-GARCH FHS", "chronos3_mini": "Chronos-3 mini",
               "chronos3_mini_cov": "Chronos-3 mini + flows", "chronos3_small": "Chronos-3 small",
               "lgbm_quantile": "LightGBM quantile", "qr_har": "Quantile regression",
               "rw_historical": "Random walk (baseline)"}
STRATEGIES = {"sell_daily": "Sell every day", "sell_weekly": "Sell once a week",
              "hold_until_end": "Hold until the end", "model_guided": "Sell when the model says",
              "oracle_upper_bound": "Perfect hindsight (upper bound)"}


def _num(v: Any, nd: int = 6) -> float | None:
    """A JSON-safe number: NaN/inf become null, floats keep ``nd`` significant digits."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return float(f"{f:.{nd}g}")


def _iso(ts: Any) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ") if pd.Timestamp(ts).tzinfo \
        else pd.Timestamp(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(settings: Settings, name: str) -> pd.DataFrame | None:
    f = settings.artifacts_dir / f"{name}.parquet"
    return pd.read_parquet(f) if f.exists() else None


def _json(settings: Settings, name: str) -> Any:
    f = settings.artifacts_dir / name
    return json.loads(f.read_text()) if f.exists() else None


def _forecast(pfc: pd.DataFrame, freq: str, levels: list[str]) -> list[dict]:
    f = pfc[pfc["freq"] == freq].sort_values("horizon")
    return [{
        "h": int(r["horizon"]), "asof": _iso(r["asof"]), "target": _iso(r["target_time"]),
        "last": _num(r["last_close"], 8), "median": _num(r["median_price"], 8),
        "p_up": _num(r["prob_up"], 4), "p_dn10": _num(r["prob_down_10pct"], 4), "p_up10": _num(r["prob_up_10pct"], 4),
        "q": [_num(r[c], 8) for c in levels],
        "weights": {k: _num(v, 4) for k, v in json.loads(r["weights"]).items()} if "weights" in r else {},
    } for _, r in f.iterrows()]


def _metrics(pm: pd.DataFrame) -> list[dict]:
    cols = {"crps_skill_vs_rw": "skill", "dm_pvalue_crps": "p", "coverage80": "cov80", "coverage95": "cov95",
            "width80_pct": "w80", "width95_pct": "w95", "median_mape_pct": "mape", "calibration_error": "cal_err",
            "median_direction_acc": "dir_acc", "n": "n"}
    return [{"freq": r["freq"], "h": int(r["horizon"]), "model": r["model"],
             **{v: _num(r[k], 5) for k, v in cols.items() if k in r}} for _, r in pm.iterrows()]


def _calibration(pc: pd.DataFrame) -> dict:
    out: dict = {}
    for (freq, h, model), g in pc.groupby(["freq", "horizon", "model"]):
        g = g.sort_values("level")
        out.setdefault(freq, {}).setdefault(str(int(h)), {})[model] = [
            [_num(a, 4), _num(b, 4)] for a, b in zip(g["level"], g["observed"], strict=True)]
    return out


def _daily(daily: pd.DataFrame) -> dict:
    d = daily.sort_values("date")
    col = {"close": 8, "open": 8, "high": 8, "low": 8, "net_tao_flow": 5, "net_rank": 4, "net_n_subnets": 4,
           "volume_tao": 5, "tao_in": 6, "tao_usd": 5}
    out = {"date": [pd.Timestamp(x).strftime("%Y-%m-%d") for x in d["date"]]}
    for c, nd in col.items():
        if c in d:
            out[c] = [_num(v, nd) for v in d[c]]
    return out


def _point(settings: Settings) -> dict | None:
    m = _read(settings, "model_metrics")
    if m is None:
        return None
    keep = ["horizon", "model", "kind", "n", "rmse", "mae", "r2_oos_vs_rw", "directional_accuracy",
            "dm_pvalue_vs_rw", "roc_auc", "brier"]
    metrics = [{k: (_num(r[k], 5) if k not in ("model", "kind") else r[k]) for k in keep if k in r}
               for _, r in m.iterrows()]
    imp = _read(settings, "feature_importance")
    importance = {} if imp is None else {
        str(int(h)): [[r["feature"], _num(r["gain"], 4)] for _, r in g.nlargest(15, "gain").iterrows()]
        for h, g in imp.groupby("horizon")}
    fc = _read(settings, "forecasts")
    weights = {} if fc is None else {str(int(r["horizon"])): {k: _num(v, 4) for k, v in json.loads(r["stack_weights"]).items()}
                                     for _, r in fc.iterrows()}
    return {"metrics": metrics, "importance": importance, "stack_weights": weights}


# Public endpoints that answer browsers (CORS *). The archive node goes first: it also serves the state
# from a day ago, for the 24h change. Lite nodes keep only recent state.
BROWSER_RPC = ["https://archive.chain.opentensor.ai", "https://bittensor-finney.api.onfinality.io/public",
               "https://entrypoint-finney.opentensor.ai"]


def _chain(settings: Settings) -> dict:
    """What the page needs to read the subnet's pool live from the chain: endpoints and storage keys."""
    k = substrate.subnet_keys(settings.netuid)
    return {"endpoints": BROWSER_RPC, "blocks_per_day": 7200, "refresh_s": 12,  # one block
            "history_step": 150, "history_points": 48,  # the last 24 h at 30-min steps, read once
            "keys": {"tao_in": k["tao_in_rao"], "alpha_in": k["alpha_in_rao"], "moving": k["moving_price"],
                     "volume": k["volume_cum_rao"], "time": substrate.TIMESTAMP_KEY}}


def build(settings: Settings | None = None, live: bool = False) -> dict:
    """The data bundle behind every page of the dashboard."""
    s, from_snapshot = snapshot.resolve(settings or get_settings())
    daily = pd.read_parquet(s.processed_dir / "silver_daily.parquet")
    pfc, pm, pc = _read(s, "prob_forecast"), _read(s, "prob_metrics"), _read(s, "prob_calibration")
    summary = _json(s, "prob_summary.json") or {}
    levels = [f"q{round(float(x) * 1000):03d}" for x in summary.get("levels", [])] or \
        sorted(c for c in (pfc.columns if pfc is not None else []) if c.startswith("q"))

    n_oos = None
    if pm is not None:
        sel = pm.loc[(pm["model"] == HEADLINE) & (pm["freq"] == "1d"), "n"]
        n_oos = int(sel.max()) if len(sel) else None
    asof = pd.Timestamp(pfc.loc[pfc["freq"] == "1d", "asof"].iloc[0]) if pfc is not None \
        else pd.Timestamp(daily["date"].max())

    return {
        "meta": {
            "netuid": s.netuid, "asof": _iso(asof), "made": summary.get("made"),  # when the models ran
            "built": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "n_oos": n_oos, "repo": REPO, "live": live, "from_snapshot": from_snapshot,
            "levels": [float(x) for x in summary.get("levels", [])] or [int(c[1:]) / 1000 for c in levels],
            "headline": HEADLINE, "baseline": BASELINE, "models": PROB_MODELS, "labels": PROB_LABELS,
            "strategies": STRATEGIES, "chain": _chain(s),
        },
        "forecast": {} if pfc is None else {fq: _forecast(pfc, fq, levels) for fq in sorted(pfc["freq"].unique())},
        "metrics": [] if pm is None else _metrics(pm),
        "calibration": {} if pc is None else _calibration(pc),
        "daily": _daily(daily),
        "regimes": [{k: r.get(k) for k in ("key", "short", "date", "title", "description", "approximate", "source")}
                    | {"date": str(r["date"])} for r in load_regimes()],
        "selling": _json(s, "selling_backtest.json"),
        "point": _point(s),
    }


def knowledge(settings: Settings | None = None) -> list[dict]:
    """The analyst's corpus as plain passages, for retrieval in the browser on the static site."""
    from alphacast.llm import rag

    s, _ = snapshot.resolve(settings or get_settings())
    return [{"source": d.metadata["source"], "text": d.page_content} for d in rag.build_corpus(s)]

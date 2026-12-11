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
BASELINES = ["rw_historical", "rw_ewma"]
# fixed order = fixed colour per model in the charts (colour follows the entity, never its rank)
PROB_MODELS = ["combo_crps", "combo_recal", "garch_fhs", "chronos3_mini", "chronos3_mini_cov", "chronos3_small",
               "lgbm_quantile", "qr_har"]
PROB_LABELS = {"combo_crps": "Combined (headline)", "combo_recal": "Combined + recalibrated (rejected)",
               "garch_fhs": "GJR-GARCH FHS", "chronos3_mini": "Chronos-3 mini",
               "chronos3_mini_cov": "Chronos-3 mini + covariates", "chronos3_small": "Chronos-3 small",
               "lgbm_quantile": "LightGBM quantile", "qr_har": "Quantile regression",
               "rw_historical": "Random walk, 1-year spread (baseline)",
               "rw_ewma": "Random walk, EWMA volatility (baseline)"}
STRATEGIES = {"sell_daily": "Sell every day", "sell_weekly": "Sell once a week",
              "hold_until_end": "Hold until the end", "model_guided": "Hold while the point forecast is up",
              "dist_guided": "Hold while the odds favour a rise",
              "sign_oracle_7d": "Seven-day sign oracle (hindsight)",
              "oracle_upper_bound": "Seven-day sign oracle (hindsight)"}  # the oracle's name in older snapshots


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


def _opt(r: pd.Series, k: str) -> Any:
    v = r.get(k)
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def _forecast(pfc: pd.DataFrame, freq: str, levels: list[str]) -> list[dict]:
    """Time fields: ``asof``/``target`` are bar labels; ``obs``/``tobs`` (+ blocks) are the pool
    snapshots the forecast is built on and forecasts; ``issued`` is when it was published.
    Probabilities outside the quantile grid are bounds: ``*_b`` is "<" or ">" (value = grid edge)."""
    f = pfc[pfc["freq"] == freq].sort_values("horizon")
    out = []
    for _, r in f.iterrows():
        rec = {"h": int(r["horizon"]), "asof": _iso(r["asof"]), "target": _iso(r["target_time"]),
               "last": _num(r["last_close"], 8), "median": _num(r["median_price"], 8),
               "p_up": _num(r["prob_up"], 4), "p_dn10": _num(r["prob_down_10pct"], 4),
               "p_up10": _num(r["prob_up_10pct"], 4),
               "q": [_num(r[c], 8) for c in levels],
               "weights": {k: _num(v, 4) for k, v in json.loads(r["weights"]).items()} if "weights" in r else {}}
        for k, src in (("p_up_b", "prob_up_bound"), ("p_dn10_b", "prob_down_10pct_bound"),
                       ("p_up10_b", "prob_up_10pct_bound")):
            rec[k] = _opt(r, src) or ""
        if _opt(r, "obs_time") is not None:  # older snapshots predate the explicit time fields
            rec |= {"obs": _iso(r["obs_time"]), "obs_block": int(r["obs_block"]),
                    "tobs": _iso(r["target_obs_time"]), "tobs_block": int(r["target_obs_block"])}
        if _opt(r, "issued") is not None:
            rec["issued"] = _iso(r["issued"])
        out.append(rec)
    return out


def _metrics(pm: pd.DataFrame) -> list[dict]:
    """``skill`` is vs the stronger baseline at that horizon (named in ``base``), with a 95% bootstrap
    interval [lo, hi]; ``skill_rw`` / ``skill_ewma`` are vs each baseline; ``p`` is the two-sided DM
    p-value and ``p_holm`` the same adjusted across the model's horizons."""
    if "crps_skill" not in pm:  # older snapshots: one baseline, one-sided test
        pm = pm.assign(crps_skill=pm["crps_skill_vs_rw"], baseline="rw_historical")
    cols = {"crps_skill": "skill", "skill_lo95": "lo", "skill_hi95": "hi", "crps_skill_vs_rw": "skill_rw",
            "crps_skill_vs_ewma": "skill_ewma", "dm_pvalue_crps": "p", "dm_pvalue_holm": "p_holm",
            "coverage80": "cov80", "coverage95": "cov95", "width80_pct": "w80", "width95_pct": "w95",
            "median_mape_pct": "mape", "calibration_error": "cal_err", "median_direction_acc": "dir_acc", "n": "n"}
    return [{"freq": r["freq"], "h": int(r["horizon"]), "model": r["model"], "base": r.get("baseline"),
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


def _pool_rows(d: pd.DataFrame, tcol: str, bcol: str) -> dict:
    """Where each plotted price comes from: the snapshot's block and time, the two reserves (exact enough to
    redo the division) and, while it existed, the swap's stored price."""
    out = {"t": [_iso(t) if pd.notna(t) else None for t in d[tcol]],
           "block": [int(b) if pd.notna(b) else None for b in d[bcol]],
           "tao": [_num(v, 12) for v in d["tao_in"]], "alpha": [_num(v, 12) for v in d["alpha_in"]]}
    if "stored_price" in d:
        out["stored"] = [_num(v, 8) for v in d["stored_price"]]
    return out


def _pool(settings: Settings, daily: pd.DataFrame) -> dict | None:
    """Pool snapshots behind the prices: one per daily close (aligned with ``daily``), and the last weeks of
    4-hour snapshots. None for a snapshot built before blocks were kept with the daily closes."""
    if "close_block" not in daily:
        return None
    out = {"daily": _pool_rows(daily.sort_values("date"), "close_time", "close_block")}
    p = settings.processed_dir
    src = p / "silver_intraday.parquet" if (p / "silver_intraday.parquet").exists() else p / snapshot.RECENT_INTRADAY
    if src.exists():
        r = pd.read_parquet(src).sort_values("timestamp")
        r = r[r["timestamp"] > r["timestamp"].max() - pd.Timedelta(days=snapshot.RECENT_DAYS)]
        out["recent"] = _pool_rows(r, "timestamp", "block") | {"price": [_num(v, 10) for v in r["price"]]}
    return out


def _annotations(daily: pd.DataFrame, regimes: list[dict]) -> dict:
    """Events the price chart labels, found in the data itself:
    - ``frozen``: runs of 7+ daily closes where the swap's stored price did not change while the reserves did;
    - ``bar``: days SN61 crossed the emission-gate bar (share above or below the 32nd subnet's), from the day
      the gate went live."""
    d = daily.sort_values("date").reset_index(drop=True)
    frozen = []
    if "stored_price" in d:
        sp = d["stored_price"]
        same = (sp.notna() & ((sp - sp.shift()).abs() <= 1e-12 * sp.abs())).to_numpy()
        i = 0
        while i < len(d):
            if not same[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(d) and same[j + 1]:
                j += 1
            a = i - 1  # the run starts on the first close that already shows the value
            w = d.iloc[a: j + 1]
            if len(w) >= 7 and w["close"].max() > w["close"].min():
                frozen.append({"start": w["date"].iloc[0].strftime("%Y-%m-%d"), "end": w["date"].iloc[-1].strftime("%Y-%m-%d"),
                               "value": _num(sp.iloc[a], 6), "lo": _num(w["close"].min(), 6), "hi": _num(w["close"].max(), 6),
                               **({"block0": int(w["close_block"].iloc[0]), "block1": int(w["close_block"].iloc[-1])}
                                  if "close_block" in w else {})})
            i = j + 1
    bar = []
    gate = next((r for r in regimes if r.get("key") == "emission_gate"), None)
    if gate and "net_share_over_bar" in d:
        g = d[(d["date"] >= pd.Timestamp(str(gate["date"]), tz="UTC")) & d["net_share_over_bar"].notna()]
        above = (g["net_share_over_bar"] > 0).to_numpy()
        for k in range(1, len(g)):
            if above[k] != above[k - 1]:
                r = g.iloc[k]
                bar.append({"date": r["date"].strftime("%Y-%m-%d"), "dir": "above" if above[k] else "below",
                            "rank": int(r["net_rank"]) if pd.notna(r.get("net_rank")) else None})
    return {"frozen": frozen, "bar": bar}


def _selling_curves(settings: Settings) -> dict | None:
    """Per day and rule: the TAO received so far, and the value with the unsold alpha priced at that day's pool."""
    c = _read(settings, "selling_curves")
    if c is None or c.empty:
        return None
    rules = [k for k in c.columns if k != "date" and ":" not in k]
    return {"date": [pd.Timestamp(t).strftime("%Y-%m-%d") for t in c["date"]],
            "received": {k: [_num(v, 7) for v in c[k]] for k in rules},
            "value": {k: [_num(v, 7) for v in c[f"{k}:value"]] for k in rules if f"{k}:value" in c}}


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


def _replay(settings: Settings) -> dict | None:
    """Recent out-of-sample forecasts of the headline model, for "Replay a forecast" (None before a run)."""
    from alphacast.evaluation import replay

    rep = _read(settings, "prob_replay")
    return None if rep is None or rep.empty else replay.bundle(rep)


def _chain(settings: Settings) -> dict:
    """What the page needs to read the subnet's pool live from the chain: endpoints and storage keys."""
    k = substrate.subnet_keys(settings.netuid)
    return {"endpoints": BROWSER_RPC, "blocks_per_day": 7200, "refresh_s": 12,  # one block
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
    oos = [_iso(x) for x in summary["oos"]] if summary.get("oos") else None  # the daily backtest's first/last origin
    from alphacast.evaluation import ledger

    regimes = [{k: r.get(k) for k in ("key", "short", "date", "title", "description", "approximate", "source")}
               | {"date": str(r["date"])} for r in load_regimes()]
    issued = summary.get("issued") or summary.get("made")
    return {
        "meta": {
            "netuid": s.netuid, "asof": _iso(asof),
            # when the forecast was published (older snapshots call it "made")
            "issued": summary.get("issued") or summary.get("made"), "spec": summary.get("spec"),
            "obs": _iso(summary["obs_time"]) if summary.get("obs_time") else None,
            "obs_block": summary.get("obs_block"),
            "built": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "n_oos": n_oos, "oos": oos, "repo": REPO, "live": live, "from_snapshot": from_snapshot,
            "levels": [float(x) for x in summary.get("levels", [])] or [int(c[1:]) / 1000 for c in levels],
            "headline": HEADLINE, "baselines": BASELINES, "models": PROB_MODELS, "labels": PROB_LABELS,
            "strategies": STRATEGIES, "chain": _chain(s),
        },
        "track": ledger.summary(),
        "flows": _json(s, "flow_ablation.json"),
        "forecast": {} if pfc is None else {fq: _forecast(pfc, fq, levels) for fq in sorted(pfc["freq"].unique())},
        "metrics": [] if pm is None else _metrics(pm),
        "calibration": {} if pc is None else _calibration(pc),
        "daily": _daily(daily),
        "regimes": regimes,
        "pool": _pool(s, daily),
        "annotations": _annotations(daily, regimes),
        "previous": ledger.previous_issue(issued),
        "selling": _json(s, "selling_backtest.json"),
        "selling_curves": _selling_curves(s),
        "point": _point(s),
        "replay": _replay(s),
    }


def knowledge(settings: Settings | None = None) -> list[dict]:
    """The analyst's corpus as plain passages, for retrieval in the browser on the static site."""
    from alphacast.llm import rag

    s, _ = snapshot.resolve(settings or get_settings())
    return [{"source": d.metadata["source"], "text": d.page_content} for d in rag.build_corpus(s)]

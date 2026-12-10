"""FastAPI service exposing forecasts, history, model metrics and the RAG analyst.

It also serves the web dashboard at ``/`` (redirects to ``/ui/``): the same front end as the static
site, with live data and the RAG analyst behind it.

Forecasts are produced by the daily batch pipeline (Airflow / K8s CronJob) and
read here from the artifact store; responses are cached in Redis when
``REDIS_URL`` is set (in-process TTL cache otherwise).
"""

from __future__ import annotations

import json
import time
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from alphacast import __version__
from alphacast.config import get_settings, load_regimes

app = FastAPI(title="alphacast", version=__version__,
              description="Bittensor subnet alpha price forecasts (stacked ensemble).")


class _Cache:
    def __init__(self, url: str | None, ttl: int = 300):
        self.ttl, self.mem = ttl, {}
        self.r = None
        if url:
            import redis

            self.r = redis.Redis.from_url(url, decode_responses=True)

    def get(self, key: str):
        if self.r:
            v = self.r.get(key)
            return json.loads(v) if v else None
        hit = self.mem.get(key)
        return hit[1] if hit and time.time() - hit[0] < self.ttl else None

    def set(self, key: str, value) -> None:
        if self.r:
            self.r.setex(key, self.ttl, json.dumps(value, default=str))
        else:
            self.mem[key] = (time.time(), value)


cache = _Cache(get_settings().redis_url)


def _read(path, hint: str) -> pd.DataFrame:
    """A data file the route needs: 503 with what to run when it is missing or unreadable, never a 500."""
    if not path.exists():
        raise HTTPException(503, f"{path.name} not found - run {hint} first")
    try:
        return pd.read_parquet(path)
    except Exception as exc:  # a half-written or corrupt file
        raise HTTPException(503, f"{path.name} could not be read ({type(exc).__name__}) - rerun {hint}") from exc


def _artifact(name: str) -> pd.DataFrame:
    return _read(get_settings().artifacts_dir / name, "the pipeline (`alphacast pipeline`)")


# what the service needs to answer its core routes, and the command that produces each file
REQUIRED = {"history": ("processed", "silver_daily.parquet", "`alphacast build`"),
            "distribution_forecast": ("artifacts", "prob_forecast.parquet", "`alphacast train-prob`"),
            "point_forecast": ("artifacts", "forecasts.parquet", "`alphacast train`")}


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(df.to_json(orient="records", date_format="iso"))


@app.get("/health")
def health() -> dict:
    """Liveness only: the process is up. Whether it can serve forecasts is `/ready`."""
    s = get_settings()
    summary = s.artifacts_dir / "run_summary.json"
    try:  # liveness must not depend on the artifacts: a missing or broken summary is /ready's business
        asof = json.loads(summary.read_text()).get("asof_date")
    except Exception:
        asof = None
    return {"status": "ok", "version": __version__, "netuid": s.netuid, "model_asof": asof}


SUMMARY = ("prob_summary.json", "`alphacast train-prob`")


def _forecast_times(path) -> tuple[dict, dict | None]:
    """The headline forecast's metadata, or the reason it is unusable: ({fields}, None) or ({}, problem).
    A problem names the file, the field (if one is at fault) and what is wrong with it."""
    name, cmd = SUMMARY
    bad = lambda field, error: ({}, {"file": name, "field": field, "error": error, "fix": f"rerun {cmd}"})  # noqa: E731
    try:
        ps = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return bad(None, "not found")
    except (OSError, ValueError) as exc:
        return bad(None, f"not valid JSON ({type(exc).__name__})")
    if not isinstance(ps, dict):
        return bad(None, "not a JSON object")
    times = {}
    for field in ("obs_time", "issued"):
        if ps.get(field) in (None, ""):
            return bad(field, "missing")
        try:
            t = pd.Timestamp(ps[field])
        except (TypeError, ValueError):
            return bad(field, f"not a timestamp: {ps[field]!r}")
        if pd.isna(t):
            return bad(field, f"not a timestamp: {ps[field]!r}")
        times[field] = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    if times["issued"] < times["obs_time"]:
        return bad("issued", "earlier than obs_time")
    return {"obs_time": ps["obs_time"], "obs_block": ps.get("obs_block"), "issued": ps["issued"],
            "spec": ps.get("spec")}, None


@app.get("/ready")
def ready() -> JSONResponse:
    """Readiness: every file the core routes need opens, and the headline forecast is timestamped.
    503 (with the missing pieces and the command for each) when the service cannot serve them."""
    s = get_settings()
    dirs = {"processed": s.processed_dir, "artifacts": s.artifacts_dir}
    checks, problems = {}, []
    for key, (where, name, cmd) in REQUIRED.items():
        path = dirs[where] / name
        try:
            n = len(pd.read_parquet(path))
            checks[key] = {"file": name, "rows": n, "ok": n > 0}
            if not n:
                problems.append(f"{name} is empty - rerun {cmd}")
        except FileNotFoundError:
            checks[key] = {"file": name, "ok": False}
            problems.append(f"{name} not found - run {cmd}")
        except Exception as exc:
            checks[key] = {"file": name, "ok": False}
            problems.append(f"{name} could not be read ({type(exc).__name__}) - rerun {cmd}")
    # the headline forecast must say when it was observed and issued, or a monitor cannot tell a fresh one from a stale one
    times, bad = _forecast_times(s.artifacts_dir / SUMMARY[0])
    checks["forecast_summary"] = {"file": SUMMARY[0], "ok": bad is None} | (bad or {})
    if bad:
        where = f"{bad['file']} field {bad['field']}" if bad["field"] else bad["file"]
        problems.append(f"{where} {bad['error']} - {bad['fix']}")
    body = {"status": "ready" if not problems else "not ready", "netuid": s.netuid, "checks": checks, "problems": problems} | times
    return JSONResponse(body, status_code=200 if not problems else 503)


@app.get("/forecast")
def forecast(horizon: int | None = Query(None, description="days ahead (1, 3 or 7)")) -> list[dict]:
    key = f"forecast:{horizon}"
    if (hit := cache.get(key)) is not None:
        return hit
    fc = _artifact("forecasts.parquet")
    if horizon is not None:
        fc = fc[fc["horizon"] == horizon]
        if fc.empty:
            raise HTTPException(404, f"no forecast for horizon={horizon}")
    out = _records(fc)
    for r in out:
        r["base_predictions"] = json.loads(r["base_predictions"])
        r["stack_weights"] = json.loads(r["stack_weights"])
    cache.set(key, out)
    return out


@app.get("/forecast/distribution")
def forecast_distribution(freq: str = Query("1d", description="1d (days 1-7) or 4h (4h/12h/24h bars)")) -> list[dict]:
    """Headline distribution forecast: price quantiles q025..q975, median, P(up), P(+/-10%).

    Times: ``asof``/``target_time`` are bar labels; ``obs_time``/``obs_block`` is the pool snapshot the
    forecast is built on, ``target_obs_time``/``target_obs_block`` the one it forecasts, ``issued`` when
    it was published. A probability beyond the outermost quantiles is a bound: ``prob_*_bound`` is "<"
    or ">" and the value is the grid edge (e.g. P(fall > 10%) < 0.025), "" otherwise.
    """
    key = f"forecast_dist:{freq}"
    if (hit := cache.get(key)) is not None:
        return hit
    fc = _artifact("prob_forecast.parquet")
    fc = fc[fc["freq"] == freq]
    if fc.empty:
        raise HTTPException(404, f"no distribution forecast for freq={freq}")
    out = _records(fc)
    for r in out:
        r["weights"] = json.loads(r["weights"])
        r["model_medians"] = json.loads(r["model_medians"])
        if "baseline_quantiles" in r:
            r["baseline_quantiles"] = json.loads(r["baseline_quantiles"])
    cache.set(key, out)
    return out


@app.get("/track-record")
def track_record() -> dict:
    """Prospective track record: forecasts as issued, scored once their target snapshot exists."""
    from alphacast.evaluation import ledger

    return ledger.summary()


@app.get("/metrics/probabilistic")
def metrics_probabilistic(freq: str | None = None, horizon: int | None = None) -> list[dict]:
    """CRPS skill vs random walk, calibration, coverage/width of 80% and 95% ranges, per model."""
    m = _artifact("prob_metrics.parquet")
    if freq is not None:
        m = m[m["freq"] == freq]
    if horizon is not None:
        m = m[m["horizon"] == horizon]
    return _records(m)


@app.get("/history")
def history(days: int = Query(90, ge=1, le=2000)) -> list[dict]:
    d = _read(get_settings().processed_dir / "silver_daily.parquet", "`alphacast build`").tail(days)
    cols = ["date", "open", "high", "low", "close", "tao_in", "volume_tao", "net_tao_flow", "tao_emission_day", "tao_usd"]
    return _records(d[[c for c in cols if c in d]])


@app.get("/metrics")
def metrics(horizon: int | None = None) -> list[dict]:
    m = _artifact("model_metrics.parquet")
    return _records(m if horizon is None else m[m["horizon"] == horizon])


@app.get("/selling-backtest")
def selling_backtest() -> dict:
    path = get_settings().artifacts_dir / "selling_backtest.json"
    if not path.exists():
        raise HTTPException(503, "run `alphacast backtest-selling` first")
    return json.loads(path.read_text())


@app.get("/regimes")
def regimes() -> list[dict]:
    return load_regimes()


class Question(BaseModel):
    question: str
    k: int = 6


@app.post("/ask")
def ask(q: Question) -> dict:
    from alphacast.llm import rag

    try:
        return rag.answer(get_settings(), q.question, q.k)
    except FileNotFoundError as exc:
        raise HTTPException(503, "vector index missing - run `alphacast index-knowledge`") from exc


# ------------------------------------------------------------------ web dashboard
@app.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/ui/")


@app.get("/ui/data.json", include_in_schema=False)
def ui_data() -> dict:
    if (hit := cache.get("ui:data")) is not None:
        return hit
    from alphacast.web import bundle

    out = bundle.build(get_settings(), live=True)
    cache.set("ui:data", out)
    return out


@app.get("/ui/knowledge.json", include_in_schema=False)
def ui_knowledge() -> list[dict]:
    from alphacast.web import bundle

    return bundle.knowledge(get_settings())


def _mount_ui() -> None:
    from alphacast.web.site import STATIC

    app.mount("/ui", StaticFiles(directory=STATIC, html=True), name="ui")  # after the routes above, so they win


_mount_ui()

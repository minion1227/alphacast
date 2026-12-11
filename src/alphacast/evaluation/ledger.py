"""Prospective track record: forecasts kept exactly as issued, scored when their target matures.

The walk-forward backtest says how the models *would have* done. This ledger records what the
published system actually said before each outcome existed, so the two can be compared:

* ``record``  appends today's headline forecasts (and the two baselines' forecasts from the same
  origin) to ``ledger/issued.csv``. Rows are never rewritten; a forecast is identified by its
  model specification, grid, observation block and horizon, so rerunning a day adds nothing.
* ``score``   finds issued forecasts whose target snapshot now exists, and appends the outcome
  (realised price, CRPS of the forecast and of each baseline, whether the 80% and 95% ranges
  held) to ``ledger/outcomes.csv``.
* ``summary`` aggregates both files for the dashboard: counts, missed daily runs, coverage,
  width and CRPS skill, per specification.

The daily GitHub Actions job runs ``alphacast ledger`` after the forecast and commits ``ledger/``
as github-actions[bot], so the git history time-stamps every row independently of this code.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from alphacast.config import PROJECT_ROOT, Settings
from alphacast.evaluation.probabilistic import BASELINES, LEVELS, QCOLS, crps

log = logging.getLogger(__name__)

LEDGER_DIR = PROJECT_ROOT / "ledger"
ISSUED, OUTCOMES = "issued.csv", "outcomes.csv"
MIN_JUDGE = 30  # below this many scored forecasts per horizon, coverage and skill are too noisy to judge
_I10, _I90 = int(np.argmin(np.abs(LEVELS - 0.1))), int(np.argmin(np.abs(LEVELS - 0.9)))
_ABBR = {"rw_historical": "rwh", "rw_ewma": "rwe"}


def _bcols(b: str) -> list[str]:
    return [f"{_ABBR[b]}_{c}" for c in QCOLS]


def _iso(ts) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path) if path.exists() and path.stat().st_size else pd.DataFrame()


def record(settings: Settings, ledger_dir: Path = LEDGER_DIR) -> int:
    """Append the forecasts of the latest pipeline run. Returns how many rows were new.

    A forecast is only recorded if it was issued before its target: a row whose target passed while the
    job ran (a 4-hour target, on a late start) is published but left out of the track record, so the
    record never holds a forecast that could have seen its outcome. A forecast issued before its own
    observation is a bug and stops the run."""
    import json

    fc = pd.read_parquet(settings.artifacts_dir / "prob_forecast.parquet")
    rows = []
    for r in fc.itertuples():
        issued, obs, tgt = pd.Timestamp(r.issued), pd.Timestamp(r.obs_time), pd.Timestamp(r.target_obs_time)
        if issued < obs:
            raise ValueError(f"forecast {r.freq} h={r.horizon}: issued {issued} before its observation {obs}")
        if issued >= tgt:
            log.warning("ledger: %s h=%d not recorded: issued %s, after its target %s", r.freq, r.horizon, issued, tgt)
            continue
        base = json.loads(r.baseline_quantiles)
        row = {"id": f"{r.spec}|{r.freq}|{int(r.obs_block)}|h{int(r.horizon)}", "spec": r.spec,
               "issued": _iso(issued), "freq": r.freq, "horizon": int(r.horizon),
               "origin_label": _iso(r.asof), "obs_time": _iso(obs), "obs_block": int(r.obs_block),
               "target_label": _iso(r.target_time), "target_obs_time": _iso(tgt),
               "target_obs_block": int(r.target_obs_block), "last_close": r.last_close,
               **{c: getattr(r, c) for c in QCOLS}}
        for b in BASELINES:
            row.update(dict(zip(_bcols(b), base[b], strict=True)))
        rows.append(row)
    if not rows:
        log.warning("ledger: nothing recorded - every target had passed before the forecast was issued")
        return 0
    new = pd.DataFrame(rows)
    path = ledger_dir / ISSUED
    old = _read(path)
    if len(old):
        new = new[~new["id"].isin(old["id"])]
    if new.empty:
        log.info("ledger: today's forecasts are already recorded")
        return 0
    ledger_dir.mkdir(parents=True, exist_ok=True)
    new.to_csv(path, mode="a", header=not len(old), index=False, float_format="%.10g")
    log.info("ledger: recorded %d forecasts issued %s", len(new), new["issued"].iloc[0])
    return len(new)


def _realised(snaps: pd.DataFrame, r) -> tuple | None:
    """(time, block, price) of the snapshot a matured forecast is scored on, or None if not yet there."""
    ts = snaps["timestamp"]
    if r.freq == "4h":
        hit = snaps[(snaps["block"] - r.target_obs_block).abs() <= 600]  # snapshots sit 1,200 blocks apart
        if hit.empty:
            return None
        s = hit.iloc[(hit["block"] - r.target_obs_block).abs().argmin()]
    else:  # a daily target is the day's close: its last snapshot, once the day is complete
        day = pd.Timestamp(r.target_label).floor("D")
        if not (ts >= day + pd.Timedelta(days=1)).any():
            return None
        on = snaps[ts.dt.floor("D") == day]
        if on.empty:
            return None
        s = on.iloc[-1]
    return pd.Timestamp(s["timestamp"]), int(s["block"]), float(s["price"])


def score(settings: Settings, ledger_dir: Path = LEDGER_DIR) -> int:
    """Score every issued forecast whose target snapshot now exists. Returns how many were new."""
    issued = _read(ledger_dir / ISSUED)
    if issued.empty:
        return 0
    outcomes = _read(ledger_dir / OUTCOMES)
    todo = issued if outcomes.empty else issued[~issued["id"].isin(outcomes["id"])]
    snaps = pd.read_parquet(settings.processed_dir / "silver_intraday.parquet", columns=["timestamp", "block", "price"])
    snaps["timestamp"] = pd.to_datetime(snaps["timestamp"], utc=True)
    snaps = snaps.sort_values("timestamp").reset_index(drop=True)
    now = _iso(pd.Timestamp.now(tz="UTC"))
    rows = []
    for r in todo.itertuples():
        got = _realised(snaps, r)
        if got is None:
            continue
        t, b, p = got
        y = np.array([np.log(p / r.last_close)])
        q = np.log(np.array([[getattr(r, c) for c in QCOLS]]) / r.last_close)
        row = {"id": r.id, "realised_time": _iso(t), "realised_block": b, "realised_price": p,
               "log_return": float(y[0]), "crps": float(crps(y, q)[0]),
               "in80": bool(q[0, _I10] <= y[0] <= q[0, _I90]), "in95": bool(q[0, 0] <= y[0] <= q[0, -1]),
               "width80_pct": float((np.exp(q[0, _I90]) - np.exp(q[0, _I10])) * 100)}
        for bname in BASELINES:
            qb = np.log(np.array([[getattr(r, c) for c in _bcols(bname)]]) / r.last_close)
            row[f"crps_{bname}"] = float(crps(y, qb)[0])
        rows.append(row | {"scored_at": now})
    if not rows:
        return 0
    out = pd.DataFrame(rows)
    out.to_csv(ledger_dir / OUTCOMES, mode="a", header=outcomes.empty, index=False, float_format="%.10g")
    log.info("ledger: scored %d matured forecasts", len(out))
    return len(out)


def previous_issue(current: str | None, ledger_dir: Path = LEDGER_DIR) -> dict | None:
    """The last issue recorded before ``current`` (an ISO time), as the dashboard compares it: per row the
    target snapshot and the 2.5/10/50/90/97.5% quantiles. None when the ledger holds no earlier issue."""
    issued = _read(ledger_dir / ISSUED)
    if issued.empty or not current:
        return None
    t = pd.to_datetime(issued["issued"], utc=True)
    earlier = issued[t < pd.Timestamp(current) - pd.Timedelta(minutes=30)]  # a rerun of the same night is not "previous"
    if earlier.empty:
        return None
    t = pd.to_datetime(earlier["issued"], utc=True)
    rows = earlier[t == t.max()]
    qc = ["q025", "q100", "q500", "q900", "q975"]
    return {"issued": _iso(t.max()), "spec": str(rows["spec"].iloc[0]), "levels": [0.025, 0.1, 0.5, 0.9, 0.975],
            "rows": [{"freq": r["freq"], "h": int(r["horizon"]), "obs": _iso(r["obs_time"]), "obs_block": int(r["obs_block"]),
                      "target": _iso(r["target_label"]), "tobs": _iso(r["target_obs_time"]),
                      "tobs_block": int(r["target_obs_block"]),
                      "last": float(r["last_close"]), "q": [float(r[c]) for c in qc]}
                     for _, r in rows.sort_values(["freq", "horizon"]).iterrows()]}


def _missed_days(issued: pd.DataFrame, now: pd.Timestamp) -> tuple[int, int]:
    """(expected daily runs, missed ones) since the first run. A day counts once its 00:23 UTC run
    has had six hours to finish."""
    days = pd.to_datetime(issued.loc[issued["freq"] == "1d", "issued"], utc=True).dt.floor("D").unique()
    if not len(days):
        return 0, 0
    last = (now - pd.Timedelta(hours=6)).floor("D")
    expected = pd.date_range(min(days), max(last, max(days)), freq="D")
    return len(expected), int(len(set(expected) - set(days)))


def summary(ledger_dir: Path = LEDGER_DIR, now: pd.Timestamp | None = None) -> dict:
    """The track record for the dashboard, for the latest model specification."""
    issued = _read(ledger_dir / ISSUED)
    if issued.empty:
        return {"spec": None, "n_issued": 0, "rows": [], "by_horizon": [], "min_judge": MIN_JUDGE}
    now = now or pd.Timestamp.now(tz="UTC")
    spec = issued["spec"].iloc[-1]
    iss = issued[issued["spec"] == spec]
    out = _read(ledger_dir / OUTCOMES)
    df = iss.merge(out, on="id", how="left") if len(out) else iss.assign(crps=np.nan)
    scored = df[df["crps"].notna()]
    expected, missed = _missed_days(iss, now)
    by = []
    for (fq, h), g in df.groupby(["freq", "horizon"], sort=True):
        s = g[g["crps"].notna()]
        rec = {"freq": fq, "h": int(h), "issued": int(len(g)), "scored": int(len(s)),
               "pending": int(len(g) - len(s))}
        if len(s):
            bc = {b: s[f"crps_{b}"].mean() for b in BASELINES}
            strong = min(bc, key=bc.get)
            rec |= {"cov80": float(s["in80"].astype(bool).mean()), "cov95": float(s["in95"].astype(bool).mean()),
                    "w80": float(s["width80_pct"].mean()), "crps": float(s["crps"].mean()),
                    "baseline": strong, "skill": float(1 - s["crps"].mean() / bc[strong]),
                    **{f"skill_{_ABBR[b]}": float(1 - s["crps"].mean() / v) for b, v in bc.items()}}
        by.append(rec)
    cols = ["freq", "horizon", "issued", "obs_time", "obs_block", "target_obs_time", "target_obs_block", "last_close",
            "q025", "q100", "q500", "q900", "q975", "realised_time", "realised_block", "realised_price", "in80", "in95",
            "crps", "scored_at"]
    recent = df.sort_values(["target_obs_time", "freq", "horizon"], ascending=False)
    rows = [{k: (None if pd.isna(v) else (bool(v) if k in ("in80", "in95") else v)) for k, v in r.items()}
            for r in recent[[c for c in cols if c in recent]].head(60).to_dict("records")]
    return {"spec": spec, "since": iss["issued"].min(), "latest": iss["issued"].max(),
            "n_issued": int(len(iss)), "n_scored": int(len(scored)), "n_pending": int(len(iss) - len(scored)),
            "runs_expected": expected, "runs_missed": missed, "min_judge": MIN_JUDGE,
            "specs": issued.groupby("spec")["issued"].agg(["min", "count"]).reset_index()
            .rename(columns={"min": "since", "count": "n"}).to_dict("records"),
            "by_horizon": by, "rows": rows}

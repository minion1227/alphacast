"""Release gate for the published forecast: what must hold before the daily job commits it.

Every (frequency, horizon) row the spec promises is present exactly once; every row has finite,
positive, non-crossing quantiles, probabilities in [0, 1], and a time order of last observation <=
issue < target observation (blocks likewise); and the data is fresh. The 4-hour rows matter most
(they carry the strongest result), so they are checked as strictly as the daily ones, and their
usable lead time (target - issue) is reported.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphacast.config import Settings
from alphacast.evaluation.probabilistic import QCOLS

PROBS = ("prob_up", "prob_down_10pct", "prob_up_10pct")
MAX_AGE = pd.Timedelta(days=3)


def expected_rows(settings: Settings) -> set[tuple[str, int]]:
    return ({("1d", int(h)) for h in settings.prob_daily_horizons}
            | {("4h", int(h)) for h in settings.prob_intraday_horizons})


def _ts(v) -> pd.Timestamp:
    t = pd.Timestamp(v)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def check(fc: pd.DataFrame, settings: Settings, now: pd.Timestamp | None = None,
          notes: list[str] | None = None) -> list[str]:
    """Every problem with the forecast table; empty when it may be published.

    A 4-hour row whose target passed while the job ran is not a problem: it is published (the dashboard
    marks it "target passed") and left out of the track record. That is appended to ``notes``. A daily
    row issued after its target means the run came too late and is refused."""
    now = now or pd.Timestamp.now(tz="UTC")
    problems: list[str] = []
    notes = notes if notes is not None else []
    keys = list(zip(fc["freq"], fc["horizon"].astype(int), strict=True))
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        problems.append(f"duplicate rows: {dup}")
    want = expected_rows(settings)
    if missing := sorted(want - set(keys)):
        problems.append(f"missing rows: {missing}")
    if extra := sorted(set(keys) - want):
        problems.append(f"unexpected rows: {extra}")

    for r in fc.itertuples(index=False):
        tag = f"{r.freq} h={int(r.horizon)}"
        q = np.array([getattr(r, c) for c in QCOLS], dtype=float)
        if not np.isfinite(q).all() or (q <= 0).any():
            problems.append(f"{tag}: quantiles must be finite and positive")
        elif (np.diff(q) < 0).any():
            problems.append(f"{tag}: quantiles cross")
        for c in ("median_price", "last_close"):
            v = float(getattr(r, c))
            if not (np.isfinite(v) and v > 0):
                problems.append(f"{tag}: {c} must be finite and positive")
        for c in PROBS:
            v = float(getattr(r, c))
            if not (np.isfinite(v) and 0 <= v <= 1):
                problems.append(f"{tag}: {c}={v} outside [0, 1]")
        try:
            obs, issued, target = _ts(r.obs_time), _ts(r.issued), _ts(r.target_obs_time)
        except (AttributeError, ValueError, TypeError):
            problems.append(f"{tag}: observation, issue and target times are required")
            continue
        if r.freq == "4h" and obs <= target <= issued:
            notes.append(f"{tag}: target {target:%H:%M} passed before the forecast was issued ({issued:%H:%M}); "
                         "published as passed, not recorded in the track record")
        elif not obs <= issued < target:
            problems.append(f"{tag}: needs observation <= issue < target, got {obs} / {issued} / {target}")
        if not int(r.obs_block) < int(r.target_obs_block):
            problems.append(f"{tag}: target block {int(r.target_obs_block)} is not after observation block {int(r.obs_block)}")
        if now - obs > MAX_AGE:
            problems.append(f"{tag}: built on data {now - obs} old - the chain data did not update")
    return problems


def lead_times(fc: pd.DataFrame) -> pd.Series:
    """Usable lead time of each published row: target observation - issue."""
    idx = pd.MultiIndex.from_arrays([fc["freq"], fc["horizon"].astype(int)])
    return pd.Series([_ts(t) - _ts(i) for t, i in zip(fc["target_obs_time"], fc["issued"], strict=True)], index=idx)


def summary_markdown(fc: pd.DataFrame) -> str:
    """The job summary: every published row with its target snapshot and lead time."""
    lead = lead_times(fc)
    rows = []
    for r in fc.sort_values(["freq", "horizon"]).itertuples(index=False):
        h = int(r.horizon)
        name = f"{h} day{'s' if h > 1 else ''}" if r.freq == "1d" else f"{4 * h} hours"
        lt = lead[(r.freq, h)]
        rows.append(f"| {name} | {_ts(r.target_obs_time):%a %d %b %H:%M} | {int(lt.total_seconds() // 3600)}h "
                    f"{int(lt.total_seconds() % 3600 // 60):02d}m | {r.median_price:.6f} | {r.q100:.5f} – {r.q900:.5f} | {r.prob_up:.0%} |")
    r0 = fc.iloc[0]
    head = (f"### Forecast issued {_ts(r0.issued):%Y-%m-%d %H:%M} UTC (spec {getattr(r0, 'spec', '?')})\n\n"
            "| forecast | target snapshot (UTC) | lead time | median (TAO) | 80% range | chance up |\n|---|---|---|---|---|---|")
    return "\n".join([head, *rows])

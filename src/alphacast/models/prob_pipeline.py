"""Probabilistic forecasting pipeline (daily path + 4-hour experiment).

For each frequency and horizon:
1. walk-forward every quantile learner -> out-of-fold quantiles (same embargoed
   folds as the point pipeline)
2. nested CRPS-weighted combination + per-level conformal recalibration
3. score: CRPS (+ skill and DM test vs the random-walk baseline), calibration,
   80/95% coverage and width, and the median as a point forecast
4. refit on all realised targets and forecast from the latest bar

Outputs: artifacts/prob_*.parquet, prob_summary.json, warehouse tables
gold_prob_metrics and gold_prob_forecasts.
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from alphacast.config import Settings
from alphacast.evaluation import replay
from alphacast.evaluation.probabilistic import (
    BASELINES,
    LEVELS,
    QCOLS,
    calibration_curve,
    qcol,
    score_prob,
    tail_prob,
)
from alphacast.features.engineering import feature_columns
from alphacast.features.intraday import (
    BAR_HOURS,
    BARS_PER_DAY,
    add_intraday_targets,
    intraday_feature_columns,
    make_intraday_features,
)
from alphacast.models import probabilistic as P
from alphacast.models.walkforward import make_folds
from alphacast.storage import artifacts, warehouse

log = logging.getLogger(__name__)
# Headline = plain CRPS-weighted combination. The two-parameter recalibration (combo_recal) is
# still evaluated, but scored worse than the plain combination at every horizon, so it is not used.
COMBO = "combo_crps"
# The frozen model specification behind the prospective track record (see evaluation.ledger). Any
# change to the learners, their settings, the combination or the baselines gets a new id, and the
# track record scores each specification separately.
SPEC = "v2-2026-12-10"
BLOCKS_PER_STEP = {"1d": 7200, "4h": 1200}  # 12-second blocks: one day, one 4-hour snapshot


def _final_forecast(frame, learners, features, h, oof, models, calib, warmup, step, freq, obs) -> dict:
    """Forecast from the latest bar. ``obs`` = (time, block) of the pool snapshot it is built on.

    Time fields: ``asof`` / ``target_time`` are bar labels (a daily bar is labelled by its UTC
    day and closes at that day's last snapshot; a 4-hour bar is the snapshot itself).
    ``obs_time`` / ``obs_block`` give the last observation the forecast uses, and
    ``target_obs_time`` / ``target_obs_block`` the snapshot whose price it forecasts (the same
    time of day, h days later, for the daily path). The issue time is added by ``run_prob``.
    """
    last = len(frame) - 1
    train_idx = np.arange(warmup, last - h + 1)
    Qtoday = np.stack([lr.fit_predict(frame, train_idx, np.array([last]), features, h) for lr in learners])
    base, Qs = P._wide(oof, models)
    y = base["y_true"].to_numpy()
    w = P.fit_crps_weights(Qs, y)
    del calib  # recalibration not applied to the headline (see COMBO)
    q = np.sort(np.tensordot(w, Qtoday, axes=1), axis=1)[0]
    close = float(frame.loc[last, "close"])
    asof = pd.Timestamp(frame.loc[last, "date"])
    obs_time, obs_block = pd.Timestamp(obs[0]), int(obs[1])
    dn10, dn10_b = tail_prob(q, float(np.log(0.9)), upper=False)
    up10, up10_b = tail_prob(q, float(np.log(1.1)), upper=True)
    pup, pup_b = tail_prob(q, 0.0, upper=True)
    rec = {"freq": freq, "horizon": h, "asof": asof, "target_time": asof + step * h,
           "obs_time": obs_time, "obs_block": obs_block,
           "target_obs_time": obs_time + pd.Timedelta(seconds=12 * BLOCKS_PER_STEP[freq] * h),
           "target_obs_block": obs_block + BLOCKS_PER_STEP[freq] * h,
           "last_close": close, "median_price": close * float(np.exp(q[LEVELS == 0.5][0])),
           # tail probabilities beyond the outermost quantiles are bounds: value = the grid edge,
           # *_bound = "<" or ">" (e.g. P(fall > 10%) < 2.5%), "" inside the grid
           "prob_up": pup, "prob_up_bound": pup_b,
           "prob_down_10pct": dn10, "prob_down_10pct_bound": dn10_b,
           "prob_up_10pct": up10, "prob_up_10pct_bound": up10_b,
           "weights": json.dumps(dict(zip(models, map(float, w), strict=True))),
           "model_medians": json.dumps({m: close * float(np.exp(Qtoday[i, 0, LEVELS == 0.5][0]))
                                        for i, m in enumerate(models)}),
           # the baselines' own forecasts from the same origin, kept so the track record can score them too
           "baseline_quantiles": json.dumps({m: [close * float(np.exp(v)) for v in Qtoday[i, 0]]
                                             for i, m in enumerate(models) if m in BASELINES})}
    rec.update({c: close * float(np.exp(v)) for c, v in zip(QCOLS, q, strict=True)})
    return rec


def _run_freq(frame, features, learners, horizons, freq, min_train, test_size, warmup, calib, step, obs):
    oofs, weights, forecasts = [], [], []
    models = [lr.name for lr in learners]
    for h in horizons:
        folds = make_folds(len(frame), h, min_train, test_size, warmup)
        log.info("[%s] h=%d: %d folds, %d test origins", freq, h, len(folds), sum(len(f.test_idx) for f in folds))
        oof = P.run_quantile_walk_forward(frame, learners, features, h, folds, freq)
        comb, recal, w = P.nested_combine(oof, models, h, calib)
        oofs += [oof, comb.assign(freq=freq, horizon=h), recal.assign(freq=freq, horizon=h)]
        weights.append(w.assign(freq=freq, horizon=h))
        forecasts.append(_final_forecast(frame, learners, features, h, oof, models, calib, warmup, step, freq, obs))
    return oofs, weights, forecasts


def last_snapshot_of_day(intraday: pd.DataFrame, day: pd.Timestamp) -> tuple[pd.Timestamp, int]:
    """(time, block) of the last pool snapshot on a UTC day: the observation a daily close is."""
    ts = pd.to_datetime(intraday["timestamp"], utc=True)
    day = pd.Timestamp(day).tz_convert("UTC") if pd.Timestamp(day).tzinfo else pd.Timestamp(day, tz="UTC")
    on = intraday[ts.dt.floor("D") == day.floor("D")]
    r = on.loc[pd.to_datetime(on["timestamp"], utc=True).idxmax()]
    return pd.Timestamp(r["timestamp"]), int(r["block"])


def load_intraday_frame(settings: Settings, horizons: list[int], gold: pd.DataFrame) -> pd.DataFrame:
    intr = pd.read_parquet(settings.processed_dir / "silver_intraday.parquet")
    intr["timestamp"] = pd.to_datetime(intr["timestamp"], utc=True).astype("datetime64[ns, UTC]")
    g = gold.assign(date=pd.to_datetime(gold["date"], utc=True).astype("datetime64[ns, UTC]"))
    return add_intraday_targets(make_intraday_features(intr, g), horizons)


def run_prob(settings: Settings, chronos: bool | None = None, intraday: bool = True) -> dict:
    chronos = settings.enable_chronos if chronos is None else chronos
    if chronos:
        try:
            import chronos as _  # noqa: F401
        except ImportError:
            log.warning("chronos-forecasting not installed (extra: foundation); skipping Chronos models")
            chronos = False

    gold = pd.read_parquet(settings.processed_dir / "gold_features.parquet").reset_index(drop=True)
    seed = settings.random_seed
    Hd = settings.prob_daily_horizons
    lc = np.log(gold["close"])
    for h in Hd:  # the gold table stores the point-model horizons; add the rest of the daily path
        if f"y_{h}" not in gold:
            gold[f"y_{h}"] = lc.shift(-h) - lc
    cache = settings.artifacts_dir / "chronos_cache"
    snaps = pd.read_parquet(settings.processed_dir / "silver_intraday.parquet", columns=["timestamp", "block"])
    daily_learners = P.default_quantile_learners(seed, settings.chronos_models if chronos else [], max(Hd),
                                                 P.DAILY_COVARIATES, cache_dir=cache, tag="1d")
    log.info("prob daily: %d rows, learners=%s", len(gold), [lr.name for lr in daily_learners])
    oofs, weights, forecasts = _run_freq(gold, feature_columns(gold), daily_learners, Hd, "1d",
                                         settings.min_train_days, settings.test_fold_days, 30, 365,
                                         pd.Timedelta(days=1), last_snapshot_of_day(snaps, gold["date"].iloc[-1]))

    if intraday:
        Hi = settings.prob_intraday_horizons
        frame = load_intraday_frame(settings, Hi, gold)
        il = P.default_quantile_learners(seed, [settings.chronos_intraday_model] if chronos else [], max(Hi),
                                         P.INTRADAY_COVARIATES, cache_dir=cache, tag="4h", bars_per_day=BARS_PER_DAY)
        log.info("prob 4h: %d bars, learners=%s", len(frame), [lr.name for lr in il])
        o, w, f = _run_freq(frame, intraday_feature_columns(frame), il, Hi, "4h",
                            settings.min_train_days * BARS_PER_DAY, settings.test_fold_days * BARS_PER_DAY, 60,
                            365 * BARS_PER_DAY, pd.Timedelta(hours=BAR_HOURS),
                            (frame["date"].iloc[-1], frame["block"].iloc[-1]))
        oofs, weights, forecasts = oofs + o, weights + w, forecasts + f

    oof_all = pd.concat(oofs, ignore_index=True)
    scores = score_prob(oof_all)
    calib = pd.concat([calibration_curve(g["y_true"].to_numpy(), g[QCOLS].to_numpy())
                       .assign(freq=fq, horizon=h, model=m)
                       for (fq, h, m), g in oof_all.groupby(["freq", "horizon", "model"])], ignore_index=True)
    issued = pd.Timestamp.now(tz="UTC").floor("s")  # the forecast exists from here on
    fc = pd.DataFrame(forecasts).assign(issued=issued, spec=SPEC)
    wt = pd.concat(weights, ignore_index=True)

    a = settings.artifacts_dir
    a.mkdir(parents=True, exist_ok=True)
    oof_all.to_parquet(a / "prob_oof.parquet", index=False)
    replay.frame(oof_all, COMBO).to_parquet(a / "prob_replay.parquet", index=False)  # slim copy for the dashboard
    scores.to_parquet(a / "prob_metrics.parquet", index=False)
    calib.to_parquet(a / "prob_calibration.parquet", index=False)
    fc.to_parquet(a / "prob_forecast.parquet", index=False)
    wt.to_parquet(a / "prob_weights.parquet", index=False)
    slim = fc.drop(columns=["model_medians", "baseline_quantiles"])
    daily = fc[fc["freq"] == "1d"]
    oos_dates = oof_all.loc[(oof_all["model"] == COMBO) & (oof_all["freq"] == "1d"), "date"]
    artifacts.save_json(settings, "prob_summary.json", {
        "asof": str(fc["asof"].max()), "issued": issued.strftime("%Y-%m-%dT%H:%M:%SZ"), "spec": SPEC,
        "obs_time": str(daily["obs_time"].iloc[0]) if len(daily) else None,
        "obs_block": int(daily["obs_block"].iloc[0]) if len(daily) else None,
        "oos": [str(oos_dates.min()), str(oos_dates.max())],  # the daily backtest's first and last origin
        "levels": LEVELS.tolist(), "headline_model": COMBO, "baselines": list(BASELINES),
        "chronos": chronos, "models": sorted(oof_all["model"].unique().tolist()),
        "forecast": slim.to_dict("records"),
    })
    warehouse.write_table(settings, scores, "gold_prob_metrics")
    warehouse.write_table(settings, slim, "gold_prob_forecasts")
    _log_summary(scores, fc)
    return {"scores": scores, "forecast": fc}


def _log_summary(scores: pd.DataFrame, fc: pd.DataFrame) -> None:
    from rich.console import Console
    from rich.table import Table

    console = Console()
    t = Table(title="Probabilistic walk-forward results (CRPS skill vs the stronger random-walk baseline)")
    for c in ["freq", "h", "model", "CRPS skill [95% CI]", "vs RW", "vs EWMA", "DM p (2-sided)", "cov80",
              "width80%", "cov95"]:
        t.add_column(c)
    for _, r in scores.sort_values(["freq", "horizon", "crps"]).iterrows():
        ci = "" if pd.isna(r.skill_lo95) else f" [{r.skill_lo95:+.3f}, {r.skill_hi95:+.3f}]"
        t.add_row(r.freq, str(r.horizon), r.model, f"{r.crps_skill:+.3f}{ci}", f"{r.crps_skill_vs_rw:+.3f}",
                  f"{r.get('crps_skill_vs_ewma', np.nan):+.3f}",
                  "-" if pd.isna(r.dm_pvalue_crps) else f"{r.dm_pvalue_crps:.3f}", f"{r.coverage80:.2f}",
                  f"{r.width80_pct:.1f}", f"{r.coverage95:.2f}")
    console.print(t)
    for _, r in fc.iterrows():
        console.print(f"{r.freq} h={r.horizon}: {r.last_close:.6f} -> median {r.median_price:.6f} "
                      f"[80%: {r[qcol(0.1)]:.6f}-{r[qcol(0.9)]:.6f}] P(up)={r.prob_up:.2f}")

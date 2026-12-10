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
from alphacast.evaluation.probabilistic import LEVELS, QCOLS, calibration_curve, prob_up, qcol, score_prob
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


def _final_forecast(frame, learners, features, h, oof, models, calib, warmup, step, freq) -> dict:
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
    rec = {"freq": freq, "horizon": h, "asof": asof, "target_time": asof + step * h, "last_close": close,
           "median_price": close * float(np.exp(q[LEVELS == 0.5][0])),
           "prob_up": float(prob_up(q[None, :])[0]),
           "prob_down_10pct": float(np.interp(np.log(0.9), q, LEVELS, left=0.0, right=1.0)),
           "prob_up_10pct": float(1 - np.interp(np.log(1.1), q, LEVELS, left=0.0, right=1.0)),
           "weights": json.dumps(dict(zip(models, map(float, w), strict=True))),
           "model_medians": json.dumps({m: close * float(np.exp(Qtoday[i, 0, LEVELS == 0.5][0]))
                                        for i, m in enumerate(models)})}
    rec.update({c: close * float(np.exp(v)) for c, v in zip(QCOLS, q, strict=True)})
    return rec


def _run_freq(frame, features, learners, horizons, freq, min_train, test_size, warmup, calib, step):
    oofs, weights, forecasts = [], [], []
    models = [lr.name for lr in learners]
    for h in horizons:
        folds = make_folds(len(frame), h, min_train, test_size, warmup)
        log.info("[%s] h=%d: %d folds, %d test origins", freq, h, len(folds), sum(len(f.test_idx) for f in folds))
        oof = P.run_quantile_walk_forward(frame, learners, features, h, folds, freq)
        comb, recal, w = P.nested_combine(oof, models, h, calib)
        oofs += [oof, comb.assign(freq=freq, horizon=h), recal.assign(freq=freq, horizon=h)]
        weights.append(w.assign(freq=freq, horizon=h))
        forecasts.append(_final_forecast(frame, learners, features, h, oof, models, calib, warmup, step, freq))
    return oofs, weights, forecasts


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
    daily_learners = P.default_quantile_learners(seed, settings.chronos_models if chronos else [], max(Hd),
                                                 P.DAILY_COVARIATES, cache_dir=cache, tag="1d")
    log.info("prob daily: %d rows, learners=%s", len(gold), [lr.name for lr in daily_learners])
    oofs, weights, forecasts = _run_freq(gold, feature_columns(gold), daily_learners, Hd, "1d",
                                         settings.min_train_days, settings.test_fold_days, 30, 365,
                                         pd.Timedelta(days=1))

    if intraday:
        Hi = settings.prob_intraday_horizons
        frame = load_intraday_frame(settings, Hi, gold)
        il = P.default_quantile_learners(seed, [settings.chronos_intraday_model] if chronos else [], max(Hi),
                                         P.INTRADAY_COVARIATES, cache_dir=cache, tag="4h")
        log.info("prob 4h: %d bars, learners=%s", len(frame), [lr.name for lr in il])
        o, w, f = _run_freq(frame, intraday_feature_columns(frame), il, Hi, "4h",
                            settings.min_train_days * BARS_PER_DAY, settings.test_fold_days * BARS_PER_DAY, 60,
                            365 * BARS_PER_DAY, pd.Timedelta(hours=BAR_HOURS))
        oofs, weights, forecasts = oofs + o, weights + w, forecasts + f

    oof_all = pd.concat(oofs, ignore_index=True)
    scores = score_prob(oof_all)
    calib = pd.concat([calibration_curve(g["y_true"].to_numpy(), g[QCOLS].to_numpy())
                       .assign(freq=fq, horizon=h, model=m)
                       for (fq, h, m), g in oof_all.groupby(["freq", "horizon", "model"])], ignore_index=True)
    fc = pd.DataFrame(forecasts)
    wt = pd.concat(weights, ignore_index=True)

    a = settings.artifacts_dir
    a.mkdir(parents=True, exist_ok=True)
    oof_all.to_parquet(a / "prob_oof.parquet", index=False)
    scores.to_parquet(a / "prob_metrics.parquet", index=False)
    calib.to_parquet(a / "prob_calibration.parquet", index=False)
    fc.to_parquet(a / "prob_forecast.parquet", index=False)
    wt.to_parquet(a / "prob_weights.parquet", index=False)
    artifacts.save_json(settings, "prob_summary.json", {
        "asof": str(fc["asof"].max()), "made": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
        "levels": LEVELS.tolist(), "headline_model": COMBO,
        "chronos": chronos, "models": sorted(oof_all["model"].unique().tolist()),
        "forecast": fc.drop(columns=["model_medians"]).to_dict("records"),
    })
    warehouse.write_table(settings, scores, "gold_prob_metrics")
    warehouse.write_table(settings, fc.drop(columns=["model_medians"]), "gold_prob_forecasts")
    _log_summary(scores, fc)
    return {"scores": scores, "forecast": fc}


def _log_summary(scores: pd.DataFrame, fc: pd.DataFrame) -> None:
    from rich.console import Console
    from rich.table import Table

    console = Console()
    t = Table(title="Probabilistic walk-forward results (CRPS skill vs random walk + historical spread)")
    for c in ["freq", "h", "model", "CRPS skill", "DM p", "cov80", "width80%", "cov95", "MAPE(median)"]:
        t.add_column(c)
    for _, r in scores.sort_values(["freq", "horizon", "crps"]).iterrows():
        t.add_row(r.freq, str(r.horizon), r.model, f"{r.crps_skill_vs_rw:+.3f}",
                  "-" if pd.isna(r.dm_pvalue_crps) else f"{r.dm_pvalue_crps:.3f}", f"{r.coverage80:.2f}",
                  f"{r.width80_pct:.1f}", f"{r.coverage95:.2f}", f"{r.median_mape_pct:.2f}")
    console.print(t)
    for _, r in fc.iterrows():
        console.print(f"{r.freq} h={r.horizon}: {r.last_close:.6f} -> median {r.median_price:.6f} "
                      f"[80%: {r[qcol(0.1)]:.6f}-{r[qcol(0.9)]:.6f}] P(up)={r.prob_up:.2f}")

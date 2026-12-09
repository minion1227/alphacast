"""Training / evaluation / forecasting pipeline.

For each horizon:
1. walk-forward backtest every base learner -> out-of-fold (OOF) predictions
2. nested NNLS stack + equal-weight ensemble on those OOF predictions
3. score everything (RMSE, MAE, OOS-R2 vs random walk, directional accuracy,
   Diebold-Mariano, ROC-AUC/Brier for direction classifiers, per-regime RMSE)
4. refit all learners on every realised target and forecast from today's close,
   with conformal intervals, GARCH volatility and P(up)
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from alphacast.config import Settings
from alphacast.evaluation import metrics as M
from alphacast.features.engineering import feature_columns
from alphacast.models import stacking
from alphacast.models.learners import default_learners, xgb_feature_importance
from alphacast.models.volatility import garch_sigma
from alphacast.models.walkforward import run_walk_forward
from alphacast.storage import artifacts, exporters, warehouse

log = logging.getLogger(__name__)
WARMUP = 30


def _as_model_rows(df: pd.DataFrame, name: str, horizon: int, close: pd.Series) -> pd.DataFrame:
    return df.assign(model=name, kind="regressor", horizon=horizon, close=df["row"].map(close))


def forecast_today(gold, learners, features, horizon, base_models, weights, stack_oof) -> dict:
    last = len(gold) - 1
    train_idx = np.arange(WARMUP, last - horizon + 1)
    preds = {}
    for lr in learners:
        preds[lr.name] = float(lr.fit_predict(gold, train_idx, np.array([last]), features, horizon)[0])
    point = float(sum(preds[m] * w for m, w in zip(base_models, weights, strict=True)))
    recent = stack_oof.sort_values("date").tail(120)
    resid = (recent["y_true"] - recent["y_pred"]).to_numpy()
    q = stacking.conformal_quantiles(resid)
    # P(up) from the forecast + empirical OOS residual distribution (calibrated by
    # construction). The direction classifiers' P(up) is reported for reference only:
    # out of sample their Brier score is worse than climatology.
    prob_up = float(np.mean(point + resid > 0))
    clf = {n: preds[n] for n in ("logit_direction", "xgb_direction") if n in preds}
    close = float(gold.loc[last, "close"])
    asof = pd.Timestamp(gold.loc[last, "date"])
    return {
        "asof_date": asof,
        "target_date": asof + pd.Timedelta(days=horizon),
        "horizon": horizon,
        "last_close": close,
        "pred_log_return": point,
        "pred_price": close * np.exp(point),
        "lo80": close * np.exp(point - q[0.8]),
        "hi80": close * np.exp(point + q[0.8]),
        "lo95": close * np.exp(point - q[0.95]),
        "hi95": close * np.exp(point + q[0.95]),
        "prob_up": prob_up,
        "prob_up_classifiers": float(np.mean(list(clf.values()))) if clf else np.nan,
        "garch_sigma": garch_sigma(gold["close"], horizon),
        "base_predictions": json.dumps(preds),
        "stack_weights": json.dumps(dict(zip(base_models, map(float, weights), strict=True))),
    }


def run(settings: Settings, horizons: list[int], deep_learning: bool = True) -> dict:
    gold = pd.read_parquet(settings.processed_dir / "gold_features.parquet").reset_index(drop=True)
    features = feature_columns(gold)
    learners = default_learners(settings.random_seed, deep_learning)
    base_models = [lr.name for lr in learners if lr.kind == "regressor" and lr.name != "random_walk"]
    log.info("train: %d rows, %d features, learners=%s", len(gold), len(features), [lr.name for lr in learners])

    oofs, weight_tables, forecasts, coverage, importances = [], [], [], [], []
    for h in horizons:
        oof = run_walk_forward(gold, learners, features, h, settings.min_train_days, settings.test_fold_days)
        stack_oof, w_folds = stacking.nested_stack(oof, base_models, h)
        eq = stacking.equal_weight(oof, base_models)
        oofs += [oof, _as_model_rows(stack_oof, "stack_nnls", h, gold["close"]),
                 _as_model_rows(eq, "ensemble_mean", h, gold["close"])]
        weight_tables.append(w_folds.assign(horizon=h))

        # final weights use every realised OOF prediction
        wide = oof[oof["model"].isin(base_models)].pivot_table(index="row", columns="model", values="y_pred")
        y = oof.drop_duplicates("row").set_index("row")["y_true"].reindex(wide.index)
        final_w = stacking.fit_weights(wide[base_models].to_numpy(), y.to_numpy())
        forecasts.append(forecast_today(gold, learners, features, h, base_models, final_w, stack_oof))
        coverage.append({"horizon": h,
                         "coverage80": stacking.rolling_conformal_coverage(stack_oof, h, 0.8),
                         "coverage95": stacking.rolling_conformal_coverage(stack_oof, h, 0.95)})
        importances.append(xgb_feature_importance(gold, features, h, settings.random_seed)
                           .rename("gain").rename_axis("feature").reset_index().assign(horizon=h))

    oof_all = pd.concat(oofs, ignore_index=True)
    scores = M.score_oof(oof_all)
    regime_scores = M.score_by_regime(oof_all, gold["regime"])
    fc = pd.DataFrame(forecasts)
    cov = pd.DataFrame(coverage)
    weights = pd.concat(weight_tables, ignore_index=True)
    imp = pd.concat(importances, ignore_index=True)

    a = settings.artifacts_dir
    a.mkdir(parents=True, exist_ok=True)
    oof_all.to_parquet(a / "oof_predictions.parquet", index=False)
    scores.to_parquet(a / "model_metrics.parquet", index=False)
    regime_scores.to_parquet(a / "regime_metrics.parquet", index=False)
    fc.to_parquet(a / "forecasts.parquet", index=False)
    weights.to_parquet(a / "stack_weights.parquet", index=False)
    imp.to_parquet(a / "feature_importance.parquet", index=False)
    cov.to_parquet(a / "interval_coverage.parquet", index=False)
    artifacts.save_json(settings, "run_summary.json", {
        "asof_date": str(fc["asof_date"].max().date()), "n_days": len(gold), "n_features": len(features),
        "learners": [lr.name for lr in learners], "horizons": horizons,
        "forecasts": fc.drop(columns=["base_predictions"]).to_dict("records"),
        "coverage": cov.to_dict("records"),
    })

    warehouse.write_table(settings, scores, "gold_model_metrics")
    warehouse.write_table(settings, fc, "gold_forecasts")
    warehouse.write_table(settings, regime_scores, "gold_regime_metrics")
    warehouse.create_views(settings)
    exporters.export_bi(settings)
    artifacts.sync_to_s3(settings)

    _log_summary(scores, fc, cov)
    return {"scores": scores, "forecasts": fc}


def _log_summary(scores: pd.DataFrame, fc: pd.DataFrame, cov: pd.DataFrame) -> None:
    from rich.console import Console
    from rich.table import Table

    console = Console()
    reg = scores[scores["kind"] == "regressor"]
    t = Table(title="Walk-forward OOS results (log-return targets)")
    for c in ["horizon", "model", "rmse", "r2_oos_vs_rw", "directional_accuracy", "dm_pvalue_vs_rw"]:
        t.add_column(c)
    for _, r in reg.iterrows():
        t.add_row(str(r.horizon), r.model, f"{r.rmse:.4f}", f"{r.r2_oos_vs_rw:+.3f}",
                  f"{r.directional_accuracy:.3f}" if pd.notna(r.directional_accuracy) else "-",
                  f"{r.dm_pvalue_vs_rw:.3f}" if pd.notna(r.dm_pvalue_vs_rw) else "-")
    console.print(t)
    for _, r in fc.iterrows():
        console.print(f"h={r.horizon}d  {r.asof_date.date()} close={r.last_close:.5f} -> {r.pred_price:.5f} "
                      f"[80%: {r.lo80:.5f}-{r.hi80:.5f}]  P(up)={r.prob_up:.2f}")
    console.print(cov)

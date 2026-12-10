"""Flow ablation: does pool-flow information known at forecast time sharpen the next return distribution?

Net TAO flow and the price move *together* by construction: the pool price is tao_in / alpha_in,
so TAO entering the pool raises the price in the same block. A strong same-period correlation is
therefore market mechanics, not a forecast. The forecasting question is different: given flows
up to the origin, is the *next* h-step return distribution better than one built from price and
volatility alone?

The test holds everything else fixed: the same linear quantile regression, the same leak-free
walk-forward folds, with and without the flow features (net TAO flow and turnover). It reports
the CRPS improvement from adding flows with a circular block-bootstrap 95% interval and a
two-sided Diebold-Mariano p-value. The Chronos pair from the main run (the same model with and
without covariates, whose covariates include flow) is reported alongside when it is available.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from alphacast.config import Settings
from alphacast.evaluation.metrics import dm_from_losses
from alphacast.evaluation.probabilistic import BARS_PER_DAY, QCOLS, block_bootstrap_skill, crps, nw_lags
from alphacast.features.engineering import feature_columns
from alphacast.features.intraday import intraday_feature_columns
from alphacast.models import probabilistic as P
from alphacast.models.prob_pipeline import load_intraday_frame
from alphacast.models.walkforward import make_folds
from alphacast.storage import artifacts

log = logging.getLogger(__name__)


def compare(with_q: pd.DataFrame, without_q: pd.DataFrame, freq: str, h: int) -> dict:
    """CRPS gain of ``with_q`` over ``without_q`` on their common rows (positive = flows help)."""
    a, b = with_q.set_index("row").sort_index(), without_q.set_index("row").sort_index()
    rows = a.index.intersection(b.index)
    a, b = a.loc[rows], b.loc[rows]
    y = a["y_true"].to_numpy()
    ca, cb = crps(y, a[QCOLS].to_numpy()), crps(y, b[QCOLS].to_numpy())
    lo, hi = block_bootstrap_skill(ca, cb, max(h, 7 * BARS_PER_DAY[freq]))
    _, p = dm_from_losses(ca, cb, h, two_sided=True, lags=nw_lags(len(ca), h))
    return {"freq": freq, "h": int(h), "n": int(len(rows)), "gain": float(1 - ca.mean() / cb.mean()),
            "lo95": lo, "hi95": hi, "dm_p": p}


def _qr_pair(frame, features, h, folds, freq) -> dict:
    learners = [P.LinearQuantile(), P.LinearQuantile(exclude=P.FLOW_FEATURES, name="qr_har_noflow")]
    oof = P.run_quantile_walk_forward(frame, learners, features, h, folds, freq)
    return compare(oof[oof["model"] == "qr_har"], oof[oof["model"] == "qr_har_noflow"], freq, h)


def run(settings: Settings, daily_h=(1, 3, 7), intraday_h=(1, 3, 6)) -> dict:
    gold = pd.read_parquet(settings.processed_dir / "gold_features.parquet").reset_index(drop=True)
    lc = np.log(gold["close"])
    for h in daily_h:
        if f"y_{h}" not in gold:
            gold[f"y_{h}"] = lc.shift(-h) - lc
    qr = [_qr_pair(gold, feature_columns(gold), h,
                   make_folds(len(gold), h, settings.min_train_days, settings.test_fold_days, 30), "1d") for h in daily_h]
    frame = load_intraday_frame(settings, list(intraday_h), gold)
    bpd = BARS_PER_DAY["4h"]
    qr += [_qr_pair(frame, intraday_feature_columns(frame), h,
                    make_folds(len(frame), h, settings.min_train_days * bpd, settings.test_fold_days * bpd, 60), "4h")
           for h in intraday_h]

    chronos = []
    po = settings.artifacts_dir / "prob_oof.parquet"
    if po.exists():
        oof = pd.read_parquet(po)
        for (fq, h), g in oof.groupby(["freq", "horizon"]):
            a, b = g[g["model"] == "chronos3_mini_cov"], g[g["model"] == "chronos3_mini"]
            if len(a) and len(b):
                chronos.append(compare(a, b, fq, int(h)))

    out = {"flow_features": list(P.FLOW_FEATURES), "quantile_regression": qr, "chronos_covariates": chronos,
           "note": "gain = 1 - CRPS(with flows) / CRPS(without); positive means flows known at the origin help"}
    artifacts.save_json(settings, "flow_ablation.json", out)
    for r in qr:
        log.info("  QR %s h=%d: flows %+.2f%% CRPS [%+.2f, %+.2f], p=%.3f", r["freq"], r["h"], 100 * r["gain"],
                 100 * r["lo95"], 100 * r["hi95"], r["dm_p"])
    return out

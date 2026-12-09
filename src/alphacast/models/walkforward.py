"""Expanding-window walk-forward validation with a target embargo.

For a fold whose first test origin is row ``s`` and horizon ``h``, training
rows are ``i <= s - h``: their targets log(close[i+h]/close[i]) are fully
realised by the close of day ``s``, so no future information leaks in.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from alphacast.models.learners import Learner, target

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Fold:
    k: int
    train_idx: np.ndarray
    test_idx: np.ndarray


def make_folds(n_rows: int, horizon: int, min_train: int, test_size: int, warmup: int = 30) -> list[Fold]:
    folds, k, start = [], 0, warmup + min_train
    last_origin = n_rows - 1 - horizon  # last row whose target is realised
    while start <= last_origin:
        end = min(start + test_size, last_origin + 1)
        train = np.arange(warmup, start - horizon + 1)
        folds.append(Fold(k, train, np.arange(start, end)))
        k, start = k + 1, end
    return folds


def run_walk_forward(frame: pd.DataFrame, learners: list[Learner], features: list[str], horizon: int,
                     min_train: int, test_size: int) -> pd.DataFrame:
    """Return long-format out-of-fold predictions: one row per (date, model)."""
    frame = frame.reset_index(drop=True)
    folds = make_folds(len(frame), horizon, min_train, test_size)
    log.info("h=%d: %d folds, %d test days", horizon, len(folds), sum(len(f.test_idx) for f in folds))
    rows = []
    for learner in learners:
        t0 = time.time()
        for fold in folds:
            pred = learner.fit_predict(frame, fold.train_idx, fold.test_idx, features, horizon)
            rows.append(pd.DataFrame({
                "date": frame.loc[fold.test_idx, "date"].to_numpy(),
                "row": fold.test_idx,
                "fold": fold.k,
                "horizon": horizon,
                "model": learner.name,
                "kind": learner.kind,
                "y_true": frame.loc[fold.test_idx, target(horizon)].to_numpy(),
                "y_pred": np.asarray(pred, dtype=float),
                "close": frame.loc[fold.test_idx, "close"].to_numpy(),
            }))
        log.info("  %-16s %5.1fs", learner.name, time.time() - t0)
    return pd.concat(rows, ignore_index=True)

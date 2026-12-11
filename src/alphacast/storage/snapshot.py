"""Published snapshot of the dashboard's inputs, committed to the repo.

Hosted dashboards (Streamlit Community Cloud) run from a fresh clone, where
``data/`` and ``artifacts/`` do not exist: they are rebuilt by the pipeline and
are git-ignored. ``alphacast snapshot`` copies just what the dashboard and the
RAG analyst read (about 5 MB) into ``snapshot/``; the dashboard falls back to
it when no local pipeline run is present.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from alphacast.config import PROJECT_ROOT, Settings

SNAPSHOT_DIR = PROJECT_ROOT / "snapshot"
PROCESSED_FILES = ["silver_daily.parquet"]
ARTIFACT_FILES = [
    "model_metrics.parquet", "forecasts.parquet", "feature_importance.parquet", "oof_predictions.parquet",
    "prob_forecast.parquet", "prob_metrics.parquet", "prob_calibration.parquet", "selling_backtest.json",
    "run_summary.json", "prob_summary.json", "flow_ablation.json", "prob_replay.parquet",
]
ARTIFACT_DIRS = ["vector_index"]
MARKER = "prob_forecast.parquet"  # present once the distribution pipeline has run


def write_snapshot(settings: Settings, dest: Path = SNAPSHOT_DIR) -> list[Path]:
    """Copy the dashboard's inputs from a local pipeline run into ``dest``."""
    out: list[Path] = []
    (dest / "data" / "processed").mkdir(parents=True, exist_ok=True)
    (dest / "artifacts").mkdir(parents=True, exist_ok=True)
    for name in PROCESSED_FILES:
        out.append(Path(shutil.copy2(settings.processed_dir / name, dest / "data" / "processed" / name)))
    for name in ARTIFACT_FILES:
        src = settings.artifacts_dir / name
        if src.exists():
            out.append(Path(shutil.copy2(src, dest / "artifacts" / name)))
    for name in ARTIFACT_DIRS:
        src, dst = settings.artifacts_dir / name, dest / "artifacts" / name
        if src.exists():
            shutil.rmtree(dst, ignore_errors=True)
            out.append(Path(shutil.copytree(src, dst)))
    return out


def resolve(settings: Settings, dest: Path = SNAPSHOT_DIR) -> tuple[Settings, bool]:
    """Return (settings, using_snapshot): local run outputs if present, else the committed snapshot."""
    if (settings.artifacts_dir / MARKER).exists() or not (dest / "artifacts" / MARKER).exists():
        return settings, False
    return settings.model_copy(update={"data_dir": dest / "data", "artifacts_dir": dest / "artifacts"}), True

"""Model/report artifact store: local directory, mirrored to S3 when S3_BUCKET is set."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib

from alphacast.config import Settings

log = logging.getLogger(__name__)


def save_json(settings: Settings, name: str, obj) -> Path:
    path = settings.artifacts_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str))
    return path


def load_json(settings: Settings, name: str):
    path = settings.artifacts_dir / name
    return json.loads(path.read_text()) if path.exists() else None


def save_model(settings: Settings, name: str, model) -> Path:
    path = settings.artifacts_dir / "models" / f"{name}.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return path


def sync_to_s3(settings: Settings) -> int:
    if not settings.s3_bucket:
        return 0
    import boto3

    s3 = boto3.client("s3")
    n = 0
    for path in settings.artifacts_dir.rglob("*"):
        if path.is_file():
            key = f"{settings.s3_prefix}/artifacts/{path.relative_to(settings.artifacts_dir).as_posix()}"
            s3.upload_file(str(path), settings.s3_bucket, key)
            n += 1
    log.info("s3: uploaded %d artifacts to s3://%s/%s", n, settings.s3_bucket, settings.s3_prefix)
    return n

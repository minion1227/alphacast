"""Export gold tables to BI tools and cloud warehouses.

* ``bi``        - star-schema CSV + Parquet extracts for Tableau / Power BI
                  (see docs/bi.md; or connect them straight to PostgreSQL).
* ``snowflake`` - write_pandas into SNOWFLAKE_* account (needs the `warehouse` extra).
* ``bigquery``  - load_table_from_dataframe into BIGQUERY_DATASET.
* ``s3``        - mirror artifacts + extracts to S3_BUCKET.
"""

from __future__ import annotations

import logging
import os

import pandas as pd

from alphacast.config import Settings, load_regimes
from alphacast.storage import artifacts

log = logging.getLogger(__name__)


def gold_tables(settings: Settings) -> dict[str, pd.DataFrame]:
    p, a = settings.processed_dir, settings.artifacts_dir
    tables = {
        "fact_daily_market": pd.read_parquet(p / "silver_daily.parquet"),
        "fact_features": pd.read_parquet(p / "gold_features.parquet"),
        "dim_regime": pd.DataFrame(load_regimes()),
    }
    for name, file in [("fact_model_metrics", "model_metrics.parquet"), ("fact_forecasts", "forecasts.parquet"),
                       ("fact_backtest_predictions", "oof_predictions.parquet")]:
        if (a / file).exists():
            tables[name] = pd.read_parquet(a / file)
    return tables


def _naive(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.select_dtypes(include=["datetimetz"]).columns:
        out[c] = out[c].dt.tz_localize(None)
    return out


def export_bi(settings: Settings) -> None:
    out = settings.data_dir / "bi"
    out.mkdir(parents=True, exist_ok=True)
    for name, df in gold_tables(settings).items():
        df = _naive(df)
        df.to_csv(out / f"{name}.csv", index=False)
        df.to_parquet(out / f"{name}.parquet", index=False)
    log.info("bi: extracts written to %s", out)


def export_snowflake(settings: Settings) -> None:
    import snowflake.connector
    from snowflake.connector.pandas_tools import write_pandas

    conn = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"], user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"], warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
        database=os.environ.get("SNOWFLAKE_DATABASE", "ALPHACAST"), schema=os.environ.get("SNOWFLAKE_SCHEMA", "GOLD"),
    )
    for name, df in gold_tables(settings).items():
        df = _naive(df)
        df.columns = [c.upper() for c in df.columns]
        write_pandas(conn, df, name.upper(), auto_create_table=True, overwrite=True)
        log.info("snowflake: %s <- %d rows", name, len(df))


def export_bigquery(settings: Settings) -> None:
    from google.cloud import bigquery

    client = bigquery.Client()
    dataset = os.environ.get("BIGQUERY_DATASET", "alphacast")
    cfg = bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE")
    for name, df in gold_tables(settings).items():
        client.load_table_from_dataframe(df, f"{client.project}.{dataset}.{name}", job_config=cfg).result()
        log.info("bigquery: %s <- %d rows", name, len(df))


def export(settings: Settings, target: str) -> None:
    if target == "bi":
        export_bi(settings)
    elif target == "snowflake":
        export_snowflake(settings)
    elif target == "bigquery":
        export_bigquery(settings)
    elif target == "s3":
        export_bi(settings)
        artifacts.sync_to_s3(settings)
    else:
        raise ValueError(f"unknown export target {target!r}")

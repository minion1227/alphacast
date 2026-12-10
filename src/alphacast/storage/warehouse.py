"""SQL warehouse (silver/gold layers) via SQLAlchemy.

Works unchanged against SQLite (default, zero-config), PostgreSQL or MySQL - only
``DATABASE_URL`` changes. Analytical views in ``sql/views.sql`` are written in
portable ANSI SQL (window functions) and are created after each load.

Every table has a row identity (``KEYS``). A load is validated before anything is written: the key
columns must exist, be non-null and be unique, so a duplicated day can never reach the rolling and
monthly views. The table is then replaced and, on SQLite and PostgreSQL, given a unique index on its
key, inside one transaction, so readers see either the old table or the new one. The warehouse holds
one subnet; sharing it between subnets would need ``netuid`` in every key and in the views' windows.
"""

from __future__ import annotations

import logging
import re

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from alphacast.config import PROJECT_ROOT, Settings

log = logging.getLogger(__name__)
VIEWS_SQL = PROJECT_ROOT / "sql" / "views.sql"

# the row identity of every warehouse table
KEYS: dict[str, tuple[str, ...]] = {
    "silver_intraday": ("block",),
    "silver_daily": ("date",),
    "gold_features": ("date",),
    "gold_model_metrics": ("horizon", "model"),
    "gold_forecasts": ("asof_date", "horizon"),
    "gold_regime_metrics": ("horizon", "regime", "model"),
    "gold_prob_metrics": ("freq", "horizon", "model"),
    "gold_prob_forecasts": ("freq", "horizon"),
}


def engine(settings: Settings) -> Engine:
    return create_engine(settings.database_url, future=True)


def validate(df: pd.DataFrame, name: str) -> None:
    """Refuse a load whose row identity is missing, null or duplicated."""
    key = KEYS.get(name)
    if key is None:
        raise ValueError(f"{name}: no row identity declared in warehouse.KEYS")
    missing = [c for c in key if c not in df.columns]
    if missing:
        raise ValueError(f"{name}: key column(s) {missing} missing")
    if df[list(key)].isna().any().any():
        raise ValueError(f"{name}: null values in key {key}")
    dup = df.duplicated(list(key), keep=False)
    if dup.any():
        example = df.loc[dup, list(key)].head(3).to_dict("records")
        raise ValueError(f"{name}: {int(dup.sum())} rows share a key {key}, e.g. {example}")


def write_table(settings: Settings, df: pd.DataFrame, name: str) -> None:
    validate(df, name)
    out = df.copy()
    for c in out.select_dtypes(include=["datetimetz"]).columns:
        out[c] = out[c].dt.tz_convert("UTC").dt.tz_localize(None)
    eng = engine(settings)
    with eng.begin() as conn:
        out.to_sql(name, conn, if_exists="replace", index=False, chunksize=5_000)
        if eng.dialect.name in ("sqlite", "postgresql"):  # MySQL cannot index TEXT keys without a length
            cols = ", ".join(KEYS[name])
            conn.execute(text(f"CREATE UNIQUE INDEX ux_{name} ON {name} ({cols})"))
    log.info("warehouse: %s <- %d rows", name, len(out))


def read_sql(settings: Settings, query: str, **params) -> pd.DataFrame:
    with engine(settings).connect() as conn:
        return pd.read_sql(text(query), conn, params=params)


def create_views(settings: Settings) -> None:
    sql = re.sub(r"--[^\n]*", "", VIEWS_SQL.read_text())  # drop comments before splitting
    statements = [s.strip() for s in sql.split(";") if s.strip()]
    with engine(settings).begin() as conn:
        for stmt in statements:
            name = re.search(r"VIEW\s+(\w+)", stmt, re.I).group(1)
            conn.execute(text(f"DROP VIEW IF EXISTS {name}"))
            conn.execute(text(stmt))
    log.info("warehouse: %d views created", len(statements))

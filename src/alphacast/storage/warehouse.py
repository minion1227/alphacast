"""SQL warehouse (silver/gold layers) via SQLAlchemy.

Works unchanged against SQLite (default, zero-config), PostgreSQL or MySQL - only
``DATABASE_URL`` changes. Analytical views in ``sql/views.sql`` are written in
portable ANSI SQL (window functions) and are created after each load.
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


def engine(settings: Settings) -> Engine:
    return create_engine(settings.database_url, future=True)


def write_table(settings: Settings, df: pd.DataFrame, name: str) -> None:
    out = df.copy()
    for c in out.select_dtypes(include=["datetimetz"]).columns:
        out[c] = out[c].dt.tz_convert("UTC").dt.tz_localize(None)
    with engine(settings).begin() as conn:
        out.to_sql(name, conn, if_exists="replace", index=False, chunksize=5_000)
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

"""Bronze (raw) landing zone.

Raw chain/market records are always kept as Parquet under ``data/raw``. If
``MONGO_URI`` is set they are additionally upserted into MongoDB, which is a
natural fit for schema-flexible raw payloads (runtime upgrades add new storage
fields over time - e.g. the swap-v3 fields that appeared mid-2025).
"""

from __future__ import annotations

import logging

import pandas as pd

from alphacast.config import Settings

log = logging.getLogger(__name__)


def land_raw(settings: Settings) -> None:
    if not settings.mongo_uri:
        log.info("bronze: MONGO_URI not set - raw data kept as Parquet only")
        return
    from pymongo import MongoClient, UpdateOne

    db = MongoClient(settings.mongo_uri)["alphacast"]
    for path, key in [(settings.raw_dir / f"chain_sn{settings.netuid}.parquet", ["block"]),
                      (settings.raw_dir / "network_daily.parquet", ["block", "netuid"]),
                      (settings.raw_dir / "tao_usd_hourly.parquet", ["timestamp"])]:
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        coll = db[path.stem]
        coll.create_index([(k, 1) for k in key], unique=True)
        ops = []
        for rec in df.to_dict("records"):
            # BSON ints are int64: store u128 chain values that overflow as strings
            rec = {k: (str(v) if isinstance(v, int) and abs(v) >= 2**63 else v) for k, v in rec.items()}
            ops.append(UpdateOne({k: rec[k] for k in key}, {"$set": rec}, upsert=True))
        for i in range(0, len(ops), 5_000):
            coll.bulk_write(ops[i : i + 5_000], ordered=False)
        log.info("bronze: %s -> mongodb (%d docs)", path.stem, len(ops))

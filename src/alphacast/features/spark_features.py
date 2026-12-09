"""PySpark port of the core daily feature pipeline.

Purpose: run the same transformations at scale (e.g. every subnet, block-level
data) on Spark / Databricks. It reproduces a subset of
``engineering.make_features`` with window functions, and the test suite checks
parity against the pandas reference on the same input.

Run locally:  python -m alphacast.features.spark_features data/processed/silver_daily.parquet out/
On Databricks: see databricks/feature_job.py
"""

from __future__ import annotations

import sys

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

PARITY_COLUMNS = ["ret_1", "ret_7", "ret_30", "vol_7", "vol_30", "hl_range", "ma_ratio_7_30",
                  "log_tao_in", "flow_1d", "flow_7d", "turnover", "emission_yield", "emission_zero", "drawdown"]


def spark_session(app: str = "alphacast") -> SparkSession:
    return (SparkSession.builder.appName(app).master("local[*]")
            .config("spark.sql.session.timeZone", "UTC").config("spark.ui.enabled", "false").getOrCreate())


def make_features(daily: DataFrame, partition_col: str | None = None) -> DataFrame:
    """Daily features. ``partition_col`` (e.g. netuid) lets one job process every subnet."""
    base = Window.orderBy("date") if partition_col is None else Window.partitionBy(partition_col).orderBy("date")

    def roll(n: int):
        return base.rowsBetween(-(n - 1), 0)

    df = daily.withColumn("lc", F.log("close"))
    df = df.withColumn("ret_1", F.col("lc") - F.lag("lc", 1).over(base))
    for k in (7, 30):
        df = df.withColumn(f"ret_{k}", F.col("lc") - F.lag("lc", k).over(base))
    for n in (7, 30):
        df = df.withColumn(f"vol_{n}", F.when(F.count("ret_1").over(roll(n)) == n, F.stddev_samp("ret_1").over(roll(n))))
    df = (df.withColumn("hl_range", F.log(F.col("high") / F.col("low")))
            .withColumn("ma_ratio_7_30", F.when(F.count("close").over(roll(30)) == 30,
                                                F.avg("close").over(roll(7)) / F.avg("close").over(roll(30)) - 1))
            .withColumn("log_tao_in", F.log("tao_in"))
            .withColumn("flow_1d", F.col("net_tao_flow") / F.lag("tao_in", 1).over(base))
            .withColumn("flow_7d", F.when(F.count("net_tao_flow").over(roll(7)) == 7, F.sum("net_tao_flow").over(roll(7)))
                        / F.lag("tao_in", 7).over(base))
            .withColumn("turnover", F.col("volume_tao") / F.col("tao_in"))
            .withColumn("emission_yield", F.col("tao_emission_day") / F.col("tao_in"))
            .withColumn("emission_zero", (F.col("tao_emission_per_block") <= 0).cast("int"))
            .withColumn("drawdown", F.col("lc") - F.log(F.max("close").over(base.rowsBetween(Window.unboundedPreceding, 0)))))
    keep = ["date", "close", *PARITY_COLUMNS] + ([partition_col] if partition_col else [])
    return df.select(*keep)


def main(src: str, dst: str) -> None:
    spark = spark_session()
    feats = make_features(spark.read.parquet(src))
    feats.write.mode("overwrite").parquet(dst)
    print(f"wrote {feats.count()} rows to {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

# Databricks notebook source
# MAGIC %md
# MAGIC # alphacast - Spark feature job
# MAGIC Builds daily features for **every subnet** from the silver table using the PySpark port
# MAGIC of the pandas feature pipeline (`alphacast.features.spark_features`).
# MAGIC
# MAGIC Prerequisites: the `alphacast` wheel installed on the cluster
# MAGIC (`pip install alphacast[spark]` or upload the wheel built with `uv build`), and a
# MAGIC `silver_daily` Delta table (columns as produced by `alphacast build`, plus `netuid`).

# COMMAND ----------

dbutils.widgets.text("source_table", "alphacast.silver_daily")  # noqa: F821
dbutils.widgets.text("target_table", "alphacast.gold_features_spark")  # noqa: F821
source = dbutils.widgets.get("source_table")  # noqa: F821
target = dbutils.widgets.get("target_table")  # noqa: F821

# COMMAND ----------

from alphacast.features.spark_features import make_features  # noqa: E402

daily = spark.table(source)  # noqa: F821
features = make_features(daily, partition_col="netuid" if "netuid" in daily.columns else None)
display(features.orderBy("date", ascending=False).limit(20))  # noqa: F821

# COMMAND ----------

features.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(target)
print(f"wrote {features.count()} rows to {target}")

"""Airflow DAG: daily ingest -> build -> train -> backtest -> report -> RAG index -> export.

Runs inside the alphacast Docker image (see docker-compose `airflow` profile),
so every task is a thin call into the package CLI.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

default_args = {
    "owner": "alphacast",
    "retries": 2,
    "retry_delay": timedelta(minutes=10),
    "execution_timeout": timedelta(hours=2),
}

with DAG(
    dag_id="alphacast_daily",
    description="Bittensor subnet alpha price forecasting pipeline",
    schedule="15 0 * * *",  # 00:15 UTC, right after the daily bar closes
    start_date=datetime(2025, 3, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["bittensor", "forecasting"],
) as dag:
    ingest_market = BashOperator(task_id="ingest_market", bash_command="alphacast ingest market")
    ingest_subnet = BashOperator(task_id="ingest_subnet", bash_command="alphacast ingest subnet")
    ingest_network = BashOperator(task_id="ingest_network", bash_command="alphacast ingest network")
    land_bronze = BashOperator(task_id="land_bronze_mongo", bash_command="alphacast ingest bronze")
    build = BashOperator(task_id="build_features", bash_command="alphacast build")
    train = BashOperator(task_id="train_and_forecast", bash_command="alphacast train")
    selling = BashOperator(task_id="selling_backtest", bash_command="alphacast backtest-selling")
    report = BashOperator(task_id="render_report", bash_command="alphacast report")
    index = BashOperator(task_id="index_knowledge", bash_command="alphacast index-knowledge")
    export_s3 = BashOperator(task_id="export_s3", bash_command="alphacast export s3")

    [ingest_market, ingest_subnet, ingest_network] >> land_bronze >> build >> train
    train >> [selling, index]
    selling >> report >> export_s3

"""Airflow 3 Stress-Test DAG #6: Executes sparksql_iceberg.sql on its own Spark YARN app."""

from __future__ import annotations

import os
import socket
import sys
from datetime import datetime

from airflow.sdk import DAG, Param, get_current_context, task

TEST_SCRIPTS_DIR = "/opt/airflow/test_scripts"
if TEST_SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, TEST_SCRIPTS_DIR)

JOB_INDEX = 6


def _detect_kyuubi_url() -> str:
    if os.environ.get("KYUUBI_REST_URL"):
        return os.environ["KYUUBI_REST_URL"]
    env = os.environ.get("AIRFLOW_ENV")
    if env == "cluster":
        return "https://sparkgateway.localhost"
    if env == "local":
        return "https://gateway.localhost"
    try:
        socket.getaddrinfo("sparkgateway", 10099)
        return "https://sparkgateway.localhost"
    except OSError:
        return "https://gateway.localhost"


DEFAULT_KYUUBI_URL = _detect_kyuubi_url()

with DAG(
    dag_id=f"stress_iceberg_job_{JOB_INDEX}",
    description=f"Parallel cluster stress test #{JOB_INDEX} running sparksql_iceberg.sql via Kyuubi REST",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
    is_paused_upon_creation=False,
    max_active_runs=1,
    tags=["stress-test", "iceberg", "kyuubi", "spark"],
    params={
        "kyuubi_url": Param(DEFAULT_KYUUBI_URL, type="string"),
        "sql_file": Param(f"{TEST_SCRIPTS_DIR}/sparksql_iceberg.sql", type="string"),
        "database": Param(f"stress_raw_{JOB_INDEX}", type="string"),
        "share_level": Param("CONNECTION", type="string", enum=["CONNECTION", "USER", "GROUP", "SERVER"]),
        "poll_interval": Param(2.0, type="number", minimum=0.5),
    },
) as dag:

    @task
    def run_iceberg_stress_sql() -> dict:
        from kyuubi_runner import run_sql_file

        params = get_current_context()["params"]
        kyuubi_url = str(params["kyuubi_url"])
        sql_file = str(params["sql_file"])
        target_db = str(params["database"])
        share_level = str(params["share_level"])
        poll_interval = float(params["poll_interval"])

        return run_sql_file(
            sql_path=sql_file,
            kyuubi_url=kyuubi_url,
            user="spark",
            verify_ssl=False,
            poll_interval=poll_interval,
            source_db="raw",
            target_db=target_db,
            session_configs={
                "kyuubi.engine.share.level": share_level,
                "spark.app.name": f"stress_iceberg_job_{JOB_INDEX}",
            },
        )

    run_iceberg_stress_sql()

"""Airflow 3 Controller DAG: Triggers all 6 Iceberg stress-test DAGs in parallel."""

from __future__ import annotations

import os
import socket
from datetime import datetime

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import DAG, Param

NUM_JOBS = 6
TEST_SCRIPTS_DIR = "/opt/airflow/test_scripts"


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
    dag_id="stress_iceberg_run_all",
    description="Triggers stress_iceberg_job_1..6 simultaneously to stress test 6 parallel Spark jobs",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
    is_paused_upon_creation=False,
    render_template_as_native_obj=True,
    max_active_runs=1,
    tags=["stress-test", "iceberg", "kyuubi", "spark", "orchestrator"],
    params={
        "kyuubi_url": Param(DEFAULT_KYUUBI_URL, type="string"),
        "sql_file": Param(f"{TEST_SCRIPTS_DIR}/sparksql_iceberg.sql", type="string"),
        "share_level": Param("CONNECTION", type="string", enum=["CONNECTION", "USER", "GROUP", "SERVER"]),
        "poll_interval": Param(2.0, type="number", minimum=0.5),
    },
) as dag:
    start = EmptyOperator(task_id="start_parallel_stress_test")
    done = EmptyOperator(task_id="all_stress_jobs_finished")

    triggers = [
        TriggerDagRunOperator(
            task_id=f"trigger_stress_iceberg_job_{i}",
            trigger_dag_id=f"stress_iceberg_job_{i}",
            conf={
                "kyuubi_url": "{{ params.kyuubi_url }}",
                "sql_file": "{{ params.sql_file }}",
                "database": f"stress_raw_{i}",
                "share_level": "{{ params.share_level }}",
                "poll_interval": "{{ params.poll_interval }}",
            },
            wait_for_completion=True,
            deferrable=True,
            poke_interval=5,
            allowed_states=["success"],
            failed_states=["failed"],
        )
        for i in range(1, NUM_JOBS + 1)
    ]

    start >> triggers >> done

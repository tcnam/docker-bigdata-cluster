# Docker Big Data & Lakehouse Cluster

A containerized Apache Hadoop, Spark, Hive Metastore, Kyuubi, Iceberg, Delta Lake, Airflow, and Prometheus/Grafana monitoring environment designed for local development (`local`) and multi-worker testing (`cluster`) on macOS (`arm64`) and Linux/WSL2 (`amd64`).

![Cluster Architecture](./architecture.png)

---

## Service Compatibility Matrix

### 1. Component Versions & Requirements

| Layer | Service / Component | Pinned Version | Image / Artifact | Runtime / Binary Target | Compatibility Notes & Constraints |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Base OS** | AlmaLinux Minimal | `9` | `almalinux:9-minimal` | `linux/arm64`, `linux/amd64` | Auto-selected by OS in `mise.toml` |
| **Runtime** | OpenJDK (Temurin via `mise`) | `temurin-17` (default), `temurin-8` | Managed by `mise` in `/opt/mise` (`hadoop_base`) | Java 17 & Java 8 (64-bit) | Java 17 (`/opt/mise/java-17`) is default for Hadoop/Spark/Kyuubi; Java 8 (`/opt/mise/java-8`) is pinned for **Hive `3.1.3`** |
| **Runtime** | Python (via `mise`) | `3.12` | Managed by `mise` in `/opt/mise/python` (`hadoop_base`) | CPython 3.12 | Used by PySpark `3.5.5` (`PYSPARK_PYTHON=/opt/mise/python/bin/python3`) and Airflow `3.3.2` (`/opt/airflow/.venv` via `uv`) |
| **Storage & Compute** | Apache Hadoop (HDFS + YARN + MR) | `3.4.1` | `hadoop-3.4.1.tar.gz` | Java 17 | Provides native Prometheus `/prom` endpoint (`hadoop.prometheus.endpoint.enabled=true`, Hadoop `>= 3.3.0`); `hadoop-env.sh` adds Java 17 `--add-opens` only on Java 9+ |
| **Compute Engine** | Apache Spark | `3.5.5` | `spark-3.5.5-bin-hadoop3.tgz` | Scala `2.12`, Hadoop 3, Java 17 | Uses external YARN Shuffle Service (`spark-3.5.5-yarn-shuffle.jar`) |
| **SQL Gateway** | Apache Kyuubi | `1.12.0` | `apache-kyuubi-1.12.0-bin.tgz` | Java 17, Spark `3.5.x` | Launches Spark SQL engines on YARN (`cluster` mode by default); exposes Prometheus metrics on `:10019` |
| **Catalog / Metastore** | Apache Hive (Metastore) | `3.1.3` | `apache-hive-3.1.3-bin.tar.gz` | Java 8 | Pinned to `/opt/mise/java-8` via `hive-env.sh` & `/opt/hive/.mise.toml`; runs on `gateway` (local) / `sparkgateway` (cluster) over RPC `:9083` |
| **Metastore & Metadata DB** | PostgreSQL | `13-alpine` | `postgres:13-alpine` | Alpine Linux | Stores Hive Metastore schema (`metastore`); in local mode also shared by Airflow (`airflow` DB + Celery result backend) |
| **Table Format** | Apache Iceberg | `1.7.2` | `iceberg-spark-runtime-3.5_2.12-1.7.2.jar` | Spark `3.5`, Scala `2.12` | Matches Spark `3.5.x` and Scala `2.12` (`1.5.2` JAR is archived in `docker/images/3rdjars/archive/`) |
| **Table Format** | Delta Lake | `3.3.2` | `delta-spark_2.12-3.3.2.jar` + `delta-storage-3.3.2.jar` | Spark `3.5`, Scala `2.12` | Must match Spark `3.5.x` and Scala `2.12` |
| **Remote Spark** | Spark Connect | `3.5.5` | `spark-connect_2.12-3.5.5.jar` | Spark `3.5.5`, Scala `2.12` | Must match `SPARK_VERSION` exactly |
| **Orchestration** | Apache Airflow | `3.3.2` | Installed in `hadoop_base` (`/opt/airflow/.venv` via `uv`) | Python `3.12`, CeleryExecutor | Uses `${hadoop_base_image}` (`namtr/hadoop_base:1.1`) with `pyspark==3.5.5`, `pyarrow`, `psycopg2`; `airflow-worker` mounts Hadoop & Spark configs |
| **Airflow Broker** | Redis | `7.2-bookworm` | `redis:7.2-bookworm` | Linux | Celery message broker (`redis://:@redis:6379/0`, pinned to `7.2` prior to license change) |
| **Monitoring** | cAdvisor | `v0.49.1` | `gcr.io/cadvisor/cadvisor:v0.49.1` | Multi-arch (`arm64`/`amd64`) | Scrapes container CPU, RAM, OOM, and network metrics across all nodes |
| **Monitoring** | Prometheus | `v2.55.1` | `prom/prometheus:v2.55.1` | Multi-arch (`arm64`/`amd64`) | Scrapes cAdvisor, Kyuubi `:10019/metrics`, and Hadoop/YARN `/prom` |
| **Monitoring** | Grafana | `11.4.0` | `grafana/grafana:11.4.0` | Multi-arch (`arm64`/`amd64`) | Auto-provisions Prometheus datasource & cluster overview dashboard |
| **Reverse Proxy** | Nginx | `1.27-alpine` | `nginx:1.27-alpine` | Multi-arch (`arm64`/`amd64`) | HTTPS (`:443`, HTTP `:80` → HTTPS redirect) `*.localhost` reverse proxy & UI portal (`https://localhost`) |

### 2. Cross-Service Integration Matrix

| Service | Hadoop `3.4.1` | Spark `3.5.5` | Hive `3.1.3` | Kyuubi `1.12.0` | Iceberg `1.7.2` | Delta `3.3.2` | Postgres `13` | Prometheus `2.55` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Hadoop `3.4.1`** | — | YARN + HDFS + Shuffle JAR | HDFS warehouse | YARN AM / HDFS | HDFS storage | HDFS storage | — | Native `/prom` |
| **Spark `3.5.5`** | Submits on YARN (`cluster`) | — | HMS `:9083` (`hive` catalog) | Engine (`SPARK_SQL`) | `SparkCatalog` / Extensions | `DeltaSparkSessionExtension` | Indirect via HMS | Via Kyuubi / YARN |
| **Hive `3.1.3`** | Writes to HDFS | Metastore Thrift `:9083` | — | Shared catalog | Hive catalog backend | Metastore tables | JDBC backend `:5432` | Container (cAdvisor) |
| **Kyuubi `1.12.0`** | Launches YARN engines | `spark-submit` (`3.5.5`) | Reads HMS config | — | Iceberg SQL via Spark | Delta SQL via Spark | Indirect via HMS | Native `:10019/metrics` |
| **Iceberg `1.7.2`** | Parquet/Zstd on HDFS | Spark `3.5` (`_2.12`) | Hive catalog (`type=hive`) | Supported via Spark | — | Coexists in extensions* | Indirect via HMS | — |
| **Delta `3.3.2`** | Parquet on HDFS | Spark `3.5` | Metastore tables | Supported via Spark | Coexists in extensions* | — | Indirect via HMS | — |
| **Airflow `3.3.2`** | Worker mounts Hadoop/krb5 confs | Worker mounts Spark confs + `pyspark` | Indirect via Spark / Kyuubi | Reachable on `hadoop_network` | Via Spark / Kyuubi | Via Spark / Kyuubi | Shared `metastore:5432` (`airflow` DB) | Container (cAdvisor) |
| **Monitoring Stack** | Scrapes RM/NM/NN/DN `/prom` | Container + YARN stats | Container stats | Scrapes `:10019/metrics` | — | — | Container stats | Grafana `11.4` + cAdvisor `0.49` |

*\*Note on Iceberg + Delta coexistence:* Both extensions are loaded via `spark.sql.extensions`, while `spark.sql.catalog.spark_catalog` currently points to `org.apache.iceberg.spark.SparkCatalog` (`type=hive`). To query both Iceberg and non-Iceberg (Hive/Delta) tables through `spark_catalog`, switch to `org.apache.iceberg.spark.SparkSessionCatalog` or register Iceberg under a dedicated catalog name (e.g., `spark.sql.catalog.iceberg`).

### 3. Key Version Pinning Rules
- **Runtimes via `mise`:** Java (`temurin-17` default at `/opt/mise/java-17`, `temurin-8` at `/opt/mise/java-8`) and Python (`3.12` at `/opt/mise/python`) are installed into shared `MISE_DATA_DIR=/opt/mise` (configurable via `JAVA_17_VERSION`, `JAVA_8_VERSION`, and `PYTHON_VERSION` in `.env`). Hadoop `3.4.1`, Spark `3.5.5`, Kyuubi `1.12.0`, and Airflow/PySpark run on **Java 17** and `mise`-managed **Python 3.12**, while **Hive `3.1.3`** stays pinned to **Java 8** via `hive-env.sh` (and `/opt/hive/.mise.toml`) until Hive is upgraded to `4.x`. `hadoop-env.sh` preserves a caller-set `JAVA_HOME` and only appends Java 17 `--add-opens` flags when running on Java 9+.
- **Iceberg runtime compatibility:** Currently pinned to `iceberg-spark-runtime-3.5_2.12-1.7.2.jar` in `docker/images/3rdjars/spark/` (`1.5.2` is archived in `docker/images/3rdjars/archive/`).
- **Scala binary version must be `2.12`** across `spark-3.5.5`, `iceberg-spark-runtime-3.5_2.12`, `delta-spark_2.12`, and `spark-connect_2.12`.
- **PySpark version in Airflow must match Spark:** `pyspark==3.5.5` in `docker/images/requirements.txt` is pinned to `SPARK_VERSION` (`3.5.5`) so `airflow-worker` submits compatible jobs to the cluster.
- **HDFS JAR sync after changing Spark JARs:** `entrypoint_local.sh` / `entrypoint_cluster.sh` sync `/opt/spark/jars/*.jar` to HDFS `/spark/jars/` by comparing file **counts**. If you replace a JAR 1-for-1 (same count), clear `/spark/jars/*.jar` in HDFS before restarting so the updated JAR is uploaded.

---

## Repository Structure

```text
docker-bigdata-cluster/
├── .env                                # Versions, static IPs, and container memory limits
├── mise.toml                           # Cross-platform task runner (build, start/stop, dir setup)
├── docker/
│   ├── compose/
│   │   ├── docker-compose-local.yml        # Single-worker local stack (includes monitoring, Airflow & Nginx)
│   │   ├── docker-compose-cluster.yml      # Multi-node cluster stack (3 workers + dedicated daemons, includes monitoring, Airflow & Nginx)
│   │   ├── docker-compose-monitoring.yml   # cAdvisor + Prometheus + Grafana (bind-mounted to ./services/)
│   │   ├── docker-compose-airflow.yml      # Airflow 3.3.2 CeleryExecutor stack (hadoop_base + Redis 7.2)
│   │   └── docker-compose-nginx.yml        # Nginx reverse proxy (*.localhost routing & UI portal on :80)
│   └── images/
│       ├── Dockerfile                      # Multi-stage AlmaLinux 9 slim image builder (Hadoop/Spark/Hive/Kyuubi/Airflow)
│       ├── requirements.txt                # Python / PySpark / Airflow 3.3.2 dependencies (installed via uv)
│       ├── files/                          # Local archives (Hadoop, Spark, Hive, Kyuubi, Java 17/8) [gitignored]
│       └── 3rdjars/spark/                  # Iceberg, Delta Lake, Spark Connect JARs
├── conf/
│   ├── local/                          # Hadoop, Spark, Hive, Kyuubi, Airflow, Kerberos configs (local mode)
│   │   └── airflow/                    # Minimal active airflow.cfg & full reference airflow_template.cfg
│   ├── cluster/                        # Hadoop, Spark, Hive, Kyuubi, Airflow, Kerberos configs (cluster mode)
│   ├── monitoring/                     # Prometheus scrape configs & Grafana provisioned dashboard
│   └── nginx/                          # Nginx reverse proxy configs (nginx-local.conf, nginx-cluster.conf)
├── setup_scripts/
│   ├── download_runtimes.sh            # Pre-download Java 17/8 tarballs into docker/images/files/
│   ├── entrypoint_local.sh             # Service bootstrap for local mode (Hadoop, Hive/Kyuubi, Airflow roles)
│   ├── entrypoint_cluster.sh           # Service bootstrap for cluster mode
│   └── metastore/db_init.sql           # Postgres initialization (creates Hive metastore & Airflow DBs/roles)
├── test_scripts/
│   ├── kyuubi_runner.py                # Stdlib Python Kyuubi REST API SQL runner (CLI & Airflow, with DB isolation)
│   ├── sparksql_iceberg.sql            # End-to-end Iceberg SQL benchmark (joins + windowing)
│   ├── sparksql_delta.sql              # End-to-end Delta Lake SQL test
│   └── test_dags/                      # Tracked Airflow 3 stress-test DAGs (stress_iceberg_dag_1..6 + stress_iceberg_run_all)
└── services/                           # Persistent bind-mounted data, logs & Airflow DAGs/plugins [gitignored]
```

---

## Deployment Topologies

All core stacks attach to a user-defined `hadoop_network` Docker bridge network using automatic Docker DNS service discovery (no hardcoded IPs or subnets).

### Local Stack (`docker/compose/docker-compose-local.yml` — includes `docker-compose-monitoring.yml`, `docker-compose-airflow.yml`, and `docker-compose-nginx.yml`)
| Container (DNS Name) | Memory Limit (`.env`) | Daemons / Role |
| :--- | :--- | :--- |
| `master` | `1536M` | HDFS NameNode, SecondaryNameNode, YARN ResourceManager |
| `worker` | `5632M` | HDFS DataNode, YARN NodeManager (`4096M` / `4` vcores) |
| `gateway` | `2048M` | Hive Metastore (`512m`), Kyuubi Server (`768m`), gateway |
| `metastore` | `512M` | PostgreSQL 13 (shared DB for Hive `metastore` & Airflow `airflow`) |
| `redis` | `256M` | Redis 7.2 (Celery message broker) |
| `airflow-init` | `512M` | One-shot init (`airflow db migrate` & `/opt/airflow` dir ownership; exits on completion) |
| `airflow-apiserver` | `1024M` | Airflow 3 Web UI, Core REST API & Execution API (`:8080`) |
| `airflow-scheduler` | `1536M` | Schedules DAG runs & dispatches Celery tasks |
| `airflow-dag-processor` | `512M` | Standalone Airflow 3 DAG file parser (`refresh_interval = 10s`) |
| `airflow-triggerer` | `512M` | Executes deferrable async tasks & sensors |
| `airflow-worker` | `2048M` | Celery worker (mounts Hadoop & Spark configs for cluster job submission) |
| `airflow-flower` | `256M` | Celery Flower monitoring UI (`:5555`) |
| `cadvisor` | `256M` | Docker container metrics |
| `prometheus` | `512M` | Metrics scraping & TSDB (`7d` retention) |
| `grafana` | `256M` | Dashboards (`https://grafana.localhost`) |
| `nginx` | `128M` | HTTPS reverse proxy & UI portal (`https://localhost` and `https://*.localhost`) |

### Cluster Stack (`docker/compose/docker-compose-cluster.yml` — includes `docker-compose-monitoring.yml`, `docker-compose-airflow.yml`, and `docker-compose-nginx.yml`)
| Container (DNS Name) | Memory Limit (`.env`) | Daemons / Role |
| :--- | :--- | :--- |
| `namenode` | `1536M` | HDFS NameNode |
| `resourcemanager` | `1536M` | YARN ResourceManager |
| `secondarynamenode` | `1024M` | HDFS SecondaryNameNode |
| `historyserver` | `1024M` | Spark History Server & MapReduce History Server |
| `worker1`–`worker3` | `5632M` each | HDFS DataNode + YARN NodeManager (`4096M` / `4` vcores) |
| `metastore` | `512M` | PostgreSQL 13 (shared DB for Hive `metastore` & Airflow `airflow`) |
| `sparkgateway` | `1024M` | Hive Metastore (`256m`) + Kyuubi Server (`384m`) |
| `redis` | `256M` | Redis 7.2 (Celery message broker) |
| `airflow-init` | `512M` | One-shot init (`airflow db migrate` & `/opt/airflow` dir ownership; exits on completion) |
| `airflow-apiserver` | `1024M` | Airflow 3 Web UI, Core REST API & Execution API (`:8080`) |
| `airflow-scheduler` | `1536M` | Schedules DAG runs & dispatches Celery tasks |
| `airflow-dag-processor` | `512M` | Standalone Airflow 3 DAG file parser (`refresh_interval = 10s`) |
| `airflow-triggerer` | `512M` | Executes deferrable async tasks & sensors |
| `airflow-worker` | `2048M` | Celery worker (mounts cluster Hadoop & Spark configs for cluster job submission) |
| `airflow-flower` | `256M` | Celery Flower monitoring UI (`:5555`) |
| `cadvisor` | `256M` | Docker container metrics |
| `prometheus` | `512M` | Metrics scraping & TSDB (`7d` retention, `prometheus-cluster.yml`) |
| `grafana` | `256M` | Dashboards (`https://grafana.localhost`) |
| `nginx` | `128M` | HTTPS reverse proxy & UI portal (`https://localhost` and `https://*.localhost`) |

---

## Exposed Ports & Web UIs

All Web UIs are served over **HTTPS** through Nginx on port `443` (port `80` redirects to HTTPS) with direct Web UI host port forwards removed. Only non-HTTP TCP ports (JDBC, Spark Connect, PostgreSQL) remain forwarded directly.

| Service | Access URL / Port | Local Container | Cluster Container | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Nginx UI Portal** | `https://localhost` (`:443`, `:80` → HTTPS) | `nginx` | `nginx` | Landing page with links to all UIs |
| **HDFS NameNode UI** | `https://hdfs.master.localhost` (local) / `https://namenode.localhost` (cluster) | `master` | `namenode` | `/prom` for Prometheus metrics |
| **YARN ResourceManager UI** | `https://yarn.master.localhost` (local) / `https://resourcemanager.localhost` (cluster) | `master` | `resourcemanager` | `/prom` for Prometheus metrics |
| **HDFS DataNode UI** | `https://dn.worker.localhost` (local) / `https://dn.worker{1..3}.localhost` (cluster) | `worker` | `worker1`–`worker3` | `/prom` for Prometheus metrics |
| **YARN NodeManager UI** | `https://nm.worker.localhost` (local) / `https://nm.worker{1..3}.localhost` (cluster) | `worker` | `worker1`–`worker3` | `/prom` for Prometheus metrics |
| **Spark History Server** | `https://spark.historyserver.localhost` | — | `historyserver` | Cluster stack only |
| **MR History Server** | `https://mr.historyserver.localhost` | — | `historyserver` | Cluster stack only |
| **Kyuubi REST API** | `https://gateway.localhost` (local) / `https://sparkgateway.localhost` (cluster) | `gateway` | `sparkgateway` | |
| **Airflow API Server / UI** | `https://airflow-apiserver.localhost` | `airflow-apiserver` | `airflow-apiserver` | Passwordless admin (`SimpleAuthManager`) |
| **Celery Flower** | `https://airflow-flower.localhost` | `airflow-flower` | `airflow-flower` | |
| **Grafana** | `https://grafana.localhost` | `grafana` | `grafana` | Default login: `admin`/`admin` |
| **Prometheus** | `https://prometheus.localhost` | `prometheus` | `prometheus` | `/targets` for scrape health |
| **cAdvisor** | `https://cadvisor.localhost` | `cadvisor` | `cadvisor` | Container metrics |
| **Kyuubi Thrift (JDBC)** | `localhost:10009` (`jdbc:hive2://localhost:10009/default`) | `gateway` | `sparkgateway` | Direct TCP port |
| **Spark Thrift / Connect** | `localhost:10000`, `10002`, `15002` | `gateway` | `sparkgateway` | Direct TCP ports |
| **PostgreSQL Metastore** | `localhost:5432` | `metastore` | `metastore` | Direct TCP port (`metastore` & local `airflow` DB) |

---

## Quick Start

### Prerequisites
- Docker Desktop / Docker Engine with **Compose v2.20+** (required for `include:`)
- [`mise`](https://mise.jdx.dev/) installed (or run the equivalent `docker compose` commands directly)
- Required tarballs placed in `docker/images/files/` (only needed if rebuilding `hadoop_base`):
  - `hadoop-3.4.1.tar.gz`
  - `spark-3.5.5-bin-hadoop3.tgz`
  - `apache-hive-3.1.3-bin.tar.gz`
  - `apache-kyuubi-1.12.0-bin.tgz`
  - Pre-downloaded Java archives for your target arch (`arm64` on macOS, `amd64` on Linux/WSL — fetch automatically with `mise run docker:download_runtimes`; Python is installed by `mise` during `docker build`):
    - `java-temurin-17-linux-<arch>.tar.gz`
    - `java-temurin-8-linux-<arch>.tar.gz`

### 1. Build the Base Image (optional if pulling `namtr/hadoop_base:1.1`)
```bash
# Pre-download Java 17 and Java 8 tarballs into docker/images/files/
mise run docker:download_runtimes

# Build hadoop_base (links pre-downloaded Java 17/8 via mise link and installs Python via mise)
mise run docker:rebuild
```

### 2. Local Mode (includes Monitoring, Airflow & Nginx automatically)
```bash
# Create bind-mount directories under ./services/local/ (including airflow_share/{dags,logs,plugins} and nginx/{logs,html,cache})
mise run local:credir

# Copy tracked Airflow test DAGs into ./services/local/airflow_share/dags/
mise run local:prepare_test_dag

# Generate local TLS cert for Nginx HTTPS (*.localhost) — uses mkcert if installed, otherwise openssl
mise run gen_ssl

# Start full local stack: Hadoop, Spark/Kyuubi gateway, Postgres metastore, Airflow 3.3.2, Monitoring, and Nginx
mise run local:start

# Stop and remove containers & volume bindings (keeps files on disk under ./services/local/)
mise run local:stop
```

### 3. Airflow Only (without Hadoop/Spark/Monitoring on Local Stack)
If you only want to develop or test DAGs without starting the full Hadoop/Spark stack:
```bash
# Start metastore (Postgres), redis, and all Airflow 3 services in the background
mise run local:start_airflow

# Stop only Redis and Airflow services (leaves metastore and any other running services intact)
mise run local:stop_airflow
```
*(You can also toggle only the monitoring or Nginx services on the local stack with `mise run local:start_monitoring`, `mise run local:stop_monitoring`, `mise run local:start_nginx`, and `mise run local:stop_nginx`.)*

### 4. Cluster Mode (3 Workers + Dedicated Master Daemons + Monitoring + Airflow + Nginx)
```bash
# Create bind-mount directories under ./services/cluster/ (including airflow_share/{dags,logs,plugins} and nginx/{logs,html,cache})
mise run cluster:credir

# Copy tracked Airflow test DAGs into ./services/cluster/airflow_share/dags/
mise run cluster:prepare_test_dag

# Generate local TLS cert for Nginx HTTPS (*.localhost) — uses mkcert if installed, otherwise openssl
mise run gen_ssl

# Start full cluster stack (Hadoop, Spark/Kyuubi, Postgres metastore, Airflow 3.3.2, Monitoring, and Nginx)
mise run cluster:start_d

# Toggle only Monitoring, Airflow, or Nginx services on the cluster stack
mise run cluster:start_monitoring
mise run cluster:stop_monitoring
mise run cluster:start_airflow
mise run cluster:stop_airflow
mise run cluster:start_nginx
mise run cluster:stop_nginx

# Stop cluster
mise run cluster:stop
```

---

## Airflow 3 Orchestration (Local & Cluster Stacks)

Airflow `3.3.2` is integrated into both `docker/compose/docker-compose-local.yml` and `docker/compose/docker-compose-cluster.yml` via `include: docker-compose-airflow.yml` (parameterized by `AIRFLOW_ENV=local|cluster`) and runs on the same custom `hadoop_base` image as the rest of the cluster:

- **Unified Image & Cluster Access:** Every Airflow container uses `${hadoop_base_image}` with Airflow `3.3.2` installed in `/opt/airflow/.venv` via `uv` (backed by `mise`-managed Python `3.12`). `airflow-worker` mounts `./test_scripts` (`/opt/airflow/test_scripts`), `./conf/${AIRFLOW_ENV}/hadoop` (`/opt/hadoop/etc/hadoop`), and `./conf/${AIRFLOW_ENV}/spark` (`/opt/spark/conf`) read-only, allowing tasks to invoke `spark-submit`, `hdfs`, `pyspark==3.5.5`, or `kyuubi_runner.py` directly against the active stack.
- **Shared PostgreSQL Metadata DB:** Rather than running a second Postgres container, Airflow connects to the existing `metastore:5432` (`postgres:13-alpine`) container using the dedicated `airflow` role and `airflow` database (`sql_alchemy_conn` and Celery `result_backend`), provisioned automatically on first boot by [`setup_scripts/metastore/db_init.sql`](setup_scripts/metastore/db_init.sql).
  > **Note for existing setups:** Postgres only runs `/docker-entrypoint-initdb.d/db_init.sql` when `./services/{local,cluster}/metastore` is empty. If you are upgrading an existing metastore directory created before Airflow was added, either reset it (`mise run local:deldir && mise run local:credir` or `mise run cluster:deldir && mise run cluster:credir`) or manually execute the Airflow `CREATE ROLE` / `CREATE DATABASE` statements from `setup_scripts/metastore/db_init.sql` against `metastore`.
- **Airflow 3 Architecture & Execution API:** Uses `CeleryExecutor` with Redis `7.2` (`redis://:@redis:6379/0`) and separates `airflow-apiserver` (`:8080`), `airflow-scheduler`, `airflow-dag-processor`, `airflow-triggerer`, `airflow-worker`, and `airflow-flower` (`:5555`). Workers communicate with the API Server over the Airflow 3 Execution API (`http://airflow-apiserver:8080/execution/`) authenticated with `jwt_secret`, rather than accessing Postgres directly.
- **Configuration & Auth:** Active minimal settings live in [`conf/local/airflow/airflow.cfg`](conf/local/airflow/airflow.cfg) and [`conf/cluster/airflow/airflow.cfg`](conf/cluster/airflow/airflow.cfg) (with the full default reference in [`conf/local/airflow/airflow_template.cfg`](conf/local/airflow/airflow_template.cfg)). Local auth uses Airflow 3's `SimpleAuthManager` with `simple_auth_manager_all_admins = True` so `https://airflow-apiserver.localhost` signs in as admin automatically without a password prompt.
- **DAGs, Logs & Plugins:** Bind-mounted to `./services/{local,cluster}/airflow_share/{dags,logs,plugins}` (`load_examples = False`). Tracked sample DAGs live in `test_scripts/test_dags/` — copy them into `./services/{local,cluster}/airflow_share/dags/` and `airflow-dag-processor` scans for updates every `10s`. Task execution can be monitored in Airflow UI (`https://airflow-apiserver.localhost`) and Celery Flower (`https://airflow-flower.localhost`).

---

## Memory Allocation & Spark Deploy Modes

Spark is configured in `conf/{local,cluster}/spark/spark-defaults.conf` with `spark.master = yarn` and `spark.submit.deployMode = cluster` (inherited by Kyuubi SQL engines):

- **Cluster mode (default & recommended for Kyuubi):**
  - **Gateway (`gateway`/`sparkgateway`):** runs only Hive Metastore + Kyuubi Server (no Spark Driver JVMs).
  - **YARN NodeManagers:** run each application's merged **Driver + AM** (`spark.driver.memory + spark.driver.memoryOverhead`) plus **Executors** (`spark.executor.memory + spark.executor.memoryOverhead`). `spark.yarn.am.*` is ignored.
- **Client mode:**
  - **Gateway / client node:** runs the **Driver** JVM (`spark.driver.memory` + OS overhead, outside YARN).
  - **YARN NodeManagers:** run a thin **AM** (`spark.yarn.am.memory + spark.yarn.am.memoryOverhead`) plus **Executors**.
- Every YARN container request is rounded up to a multiple of `yarn.scheduler.minimum-allocation-mb` and capped at `yarn.scheduler.maximum-allocation-mb` in `yarn-site.xml`.

---

## Monitoring & Observability

`gateway` / `sparkgateway` intentionally **does not** run a YARN NodeManager so YARN never schedules worker containers onto the gateway. Instead, full cluster observability is handled by the monitoring stack (`docker/compose/docker-compose-monitoring.yml`):

- **All containers (`gateway`, `master`, `worker*`, `metastore`, `airflow-*`, `redis`, etc.):** CPU, memory working set, % of Docker limit, and network I/O via **cAdvisor**.
- **YARN & HDFS nodes:** ResourceManager (`:8088/prom`), NodeManagers (`:8042/prom`), NameNode (`:9870/prom`), and DataNodes (`:9864/prom`) via Hadoop 3.4.1's native Prometheus endpoint.
- **Kyuubi Gateway:** JVM heap/non-heap, active connections, Spark engines, and thread pool via `:10019/metrics`.
- **Grafana:** opens directly to the pre-provisioned **BigData Cluster Overview (YARN, HDFS, Gateway & Docker)** dashboard at `https://grafana.localhost`.

---

## Running SQL Verification Tests

You can run SQL scripts either **automatically via Kyuubi REST** or manually via JDBC:

- **Automated via `mise` CLI (uses [`test_scripts/kyuubi_runner.py`](test_scripts/kyuubi_runner.py) over `https://gateway.localhost`):**
  ```bash
  mise run kyuubi:run_iceberg
  mise run kyuubi:run_delta
  mise run kyuubi:run_sql -- ./test_scripts/sparksql_iceberg.sql
  ```
- **Automated Parallel Stress Test via Airflow 3 DAGs:** Sync the tracked DAGs into Airflow with `mise run local:prepare_test_dag` or `mise run cluster:prepare_test_dag`, then open `https://airflow-apiserver.localhost` and trigger:
  - **`stress_iceberg_run_all`** ([stress_iceberg_run_all.py](test_scripts/test_dags/stress_iceberg_run_all.py)): triggers all 6 child DAGs (`stress_iceberg_job_1`–`6`) simultaneously using deferrable `TriggerDagRunOperator` tasks.
  - **`stress_iceberg_job_1`–`6`** ([stress_iceberg_dag_1.py](test_scripts/test_dags/stress_iceberg_dag_1.py)–`6`): each executes `/opt/airflow/test_scripts/sparksql_iceberg.sql` via Kyuubi REST over Nginx (`https://sparkgateway.localhost` on cluster / `https://gateway.localhost` on local, routed via Docker network aliases on `nginx`) using `kyuubi.engine.share.level=CONNECTION` (spawning 6 independent Spark YARN apps) and isolated databases (`stress_raw_1`–`stress_raw_6`).
- **Manual via BeeLine / JDBC:** Connect to `jdbc:hive2://localhost:10009/default` (user: `spark`), then run [`test_scripts/sparksql_iceberg.sql`](test_scripts/sparksql_iceberg.sql) or [`test_scripts/sparksql_delta.sql`](test_scripts/sparksql_delta.sql).

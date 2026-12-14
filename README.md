# Docker Big Data & Lakehouse Cluster

A containerized Apache Hadoop, Spark, Hive Metastore, Kyuubi, Iceberg, Delta Lake, Airflow, and Prometheus/Grafana monitoring environment designed for local development (`local`) and multi-worker testing (`cluster`) on macOS (`arm64`) and Linux/WSL2 (`amd64`).

![Cluster Architecture](./architecture.png)

---

## Service Compatibility Matrix

### 1. Component Versions & Requirements

| Layer | Service / Component | Pinned Version | Image / Artifact | Runtime / Binary Target | Compatibility Notes & Constraints |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Base OS** | AlmaLinux Minimal | `9` | `almalinux:9-minimal` | `linux/arm64`, `linux/amd64` | Auto-selected by OS in `mise.toml` |
| **Runtime** | OpenJDK | `1.8.0` (`java-1.8.0-openjdk`) | Installed in `hadoop_base` | Java 8 (64-bit) | **Required by Hive `3.1.3`** (Hive 3.1.x does not support Java 11/17) |
| **Runtime** | Python | `3.12` | Installed in `hadoop_base` (`uv`) | CPython 3.12 | Compatible with PySpark `3.5.5` and Airflow `3.3.2` |
| **Storage & Compute** | Apache Hadoop (HDFS + YARN + MR) | `3.4.1` | `hadoop-3.4.1.tar.gz` | Java 8 | Provides native Prometheus `/prom` endpoint (`hadoop.prometheus.endpoint.enabled=true`, Hadoop `>= 3.3.0`) |
| **Compute Engine** | Apache Spark | `3.5.5` | `spark-3.5.5-bin-hadoop3.tgz` | Scala `2.12`, Hadoop 3, Java 8 | Uses external YARN Shuffle Service (`spark-3.5.5-yarn-shuffle.jar`) |
| **SQL Gateway** | Apache Kyuubi | `1.12.0` | `apache-kyuubi-1.12.0-bin.tgz` | Java 8, Spark `3.5.x` | Launches Spark SQL engines on YARN (`cluster` mode by default); exposes Prometheus metrics on `:10019` |
| **Catalog / Metastore** | Apache Hive (Metastore) | `3.1.3` | `apache-hive-3.1.3-bin.tar.gz` | Java 8 | Runs on `edgenode` (local) / `sparkgateway` (cluster) over RPC `:9083` |
| **Metastore DB** | PostgreSQL | `13-alpine` | `postgres:13-alpine` | Alpine Linux | Stores Hive Metastore schema (`metastore`) |
| **Table Format** | Apache Iceberg | `1.7.2` | `iceberg-spark-runtime-3.5_2.12-1.7.2.jar` | Spark `3.5`, Scala `2.12` | **Must be `>= 1.7.2` with Spark `3.5.4+`** (older `1.5.x`/`1.6.x` crash executors with `SIGSEGV` in `VectorizedSparkParquetReaders` due to `closeIfFreeable()`) |
| **Table Format** | Delta Lake | `3.3.2` | `delta-spark_2.12-3.3.2.jar` + `delta-storage-3.3.2.jar` | Spark `3.5`, Scala `2.12` | Must match Spark `3.5.x` and Scala `2.12` |
| **Remote Spark** | Spark Connect | `3.5.5` | `spark-connect_2.12-3.5.5.jar` | Spark `3.5.5`, Scala `2.12` | Must match `SPARK_VERSION` exactly |
| **Orchestration** | Apache Airflow | `3.3.2` | `apache/airflow:3.3.2` & `uv` venv | Python `3.12`, CeleryExecutor | Paired with `pyspark==3.5.5`, `pyarrow`, `psycopg2` |
| **Airflow DB** | PostgreSQL (Airflow) | `16` | `postgres:16` | Linux | Dedicated Airflow metadata DB in `docker-compose-airflow.yml` |
| **Airflow Broker** | Redis | `7.2-bookworm` | `redis:7.2-bookworm` | Linux | Celery message broker (pinned to `7.2` prior to license change) |
| **Monitoring** | cAdvisor | `v0.49.1` | `gcr.io/cadvisor/cadvisor:v0.49.1` | Multi-arch (`arm64`/`amd64`) | Scrapes container CPU, RAM, OOM, and network metrics across all nodes |
| **Monitoring** | Prometheus | `v2.55.1` | `prom/prometheus:v2.55.1` | Multi-arch (`arm64`/`amd64`) | Scrapes cAdvisor, Kyuubi `:10019/metrics`, and Hadoop/YARN `/prom` |
| **Monitoring** | Grafana | `11.4.0` | `grafana/grafana:11.4.0` | Multi-arch (`arm64`/`amd64`) | Auto-provisions Prometheus datasource & cluster overview dashboard |

### 2. Cross-Service Integration Matrix

| Service | Hadoop `3.4.1` | Spark `3.5.5` | Hive `3.1.3` | Kyuubi `1.12.0` | Iceberg `1.7.2` | Delta `3.3.2` | Postgres `13` | Prometheus `2.55` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Hadoop `3.4.1`** | — | YARN + HDFS + Shuffle JAR | HDFS warehouse | YARN AM / HDFS | HDFS storage | HDFS storage | — | Native `/prom` |
| **Spark `3.5.5`** | Submits on YARN (`cluster`) | — | HMS `:9083` (`hive` catalog) | Engine (`SPARK_SQL`) | `SparkCatalog` / Extensions | `DeltaSparkSessionExtension` | Indirect via HMS | Via Kyuubi / YARN |
| **Hive `3.1.3`** | Writes to HDFS | Metastore Thrift `:9083` | — | Shared catalog | Hive catalog backend | Metastore tables | JDBC backend `:5432` | Container (cAdvisor) |
| **Kyuubi `1.12.0`** | Launches YARN engines | `spark-submit` (`3.5.5`) | Reads HMS config | — | Iceberg SQL via Spark | Delta SQL via Spark | Indirect via HMS | Native `:10019/metrics` |
| **Iceberg `1.7.2`** | Parquet/Zstd on HDFS | Spark `3.5` (`>= 1.7.2` req.) | Hive catalog (`type=hive`) | Supported via Spark | — | Coexists in extensions* | Indirect via HMS | — |
| **Delta `3.3.2`** | Parquet on HDFS | Spark `3.5` | Metastore tables | Supported via Spark | Coexists in extensions* | — | Indirect via HMS | — |
| **Monitoring Stack** | Scrapes RM/NM/NN/DN `/prom` | Container + YARN stats | Container stats | Scrapes `:10019/metrics` | — | — | Container stats | Grafana `11.4` + cAdvisor `0.49` |

*\*Note on Iceberg + Delta coexistence:* Both extensions are loaded via `spark.sql.extensions`, while `spark.sql.catalog.spark_catalog` currently points to `org.apache.iceberg.spark.SparkCatalog` (`type=hive`). To query both Iceberg and non-Iceberg (Hive/Delta) tables through `spark_catalog`, switch to `org.apache.iceberg.spark.SparkSessionCatalog` or register Iceberg under a dedicated catalog name (e.g., `spark.sql.catalog.iceberg`).

### 3. Key Version Pinning Rules
- **Java 8 is mandatory** as long as **Hive `3.1.3`** is used. Upgrading to Java 11/17 requires upgrading Hive to `4.x`.
- **Iceberg must stay `>= 1.7.2`** for **Spark `3.5.4+`** (`3.5.5`). Using Iceberg `1.5.2` (archived in `baseimage/3rdjars/archive/`) causes executor `SIGSEGV` crashes (`exit code 134`) during multi-batch vectorized reads.
- **Scala binary version must be `2.12`** across `spark-3.5.5`, `iceberg-spark-runtime-3.5_2.12`, `delta-spark_2.12`, and `spark-connect_2.12`.
- **HDFS JAR sync after changing Spark JARs:** `entrypoint_local.sh` / `entrypoint_cluster.sh` sync `/opt/spark/jars/*.jar` to HDFS `/spark/jars/` by comparing file **counts**. If you replace a JAR 1-for-1 (same count), clear `/spark/jars/*.jar` in HDFS before restarting so the updated JAR is uploaded.

---

## Repository Structure

```text
docker-bigdata-cluster/
├── .env                                # Versions, static IPs, and container memory limits
├── mise.toml                           # Cross-platform task runner (build, start/stop, dir setup)
├── docker-compose-local.yml            # Single-worker local stack (includes monitoring stack)
├── docker-compose-cluster.yml          # Multi-node cluster stack (3 workers + dedicated daemons)
├── docker-compose-monitoring.yml       # cAdvisor + Prometheus + Grafana (bind-mounted to ./services/)
├── docker-compose-airflow.yml          # Airflow 3.3.2 CeleryExecutor stack (Postgres 16 + Redis 7.2)
├── baseimage/
│   ├── Dockerfile                      # Multi-stage AlmaLinux 9 slim image builder
│   ├── requirements.txt                # Python / PySpark / Airflow dependencies
│   ├── files/                          # Local archives (Hadoop, Spark, Hive, Kyuubi) [gitignored]
│   └── 3rdjars/spark/                  # Iceberg, Delta Lake, Spark Connect JARs
├── conf/
│   ├── local/                          # Hadoop, Spark, Hive, Kyuubi, Kerberos configs (local mode)
│   ├── cluster/                        # Hadoop, Spark, Hive, Kyuubi, Kerberos configs (cluster mode)
│   └── monitoring/                     # Prometheus scrape configs & Grafana provisioned dashboard
├── setupScripts/
│   ├── entrypoint_local.sh             # Service bootstrap for local mode
│   ├── entrypoint_cluster.sh           # Service bootstrap for cluster mode
│   └── metastore/db_init.sql           # Postgres metastore initialization
├── test_scripts/
│   ├── sparksql_iceberg.sql            # End-to-end Iceberg SQL benchmark (joins + windowing)
│   └── sparksql_delta.sql              # End-to-end Delta Lake SQL test
└── services/                           # Persistent bind-mounted data & logs [gitignored]
```

---

## Deployment Topologies

All core stacks attach to the `hadoop_network` bridge (`172.20.0.0/16`).

### Local Stack (`docker-compose-local.yml` — includes `docker-compose-monitoring.yml`)
| Container | IP | Memory Limit (`.env`) | Daemons / Role |
| :--- | :--- | :--- | :--- |
| `master` | `172.20.0.101` | `1536M` | HDFS NameNode, SecondaryNameNode, YARN ResourceManager |
| `worker` | `172.20.0.102` | `7680M` | HDFS DataNode, YARN NodeManager (`6144M` / `4` vcores) |
| `edgenode` | `172.20.0.103` | `2048M` | Hive Metastore (`512m`), Kyuubi Server (`768m`), gateway |
| `metastore` | `172.20.0.104` | `512M` | PostgreSQL 13 (Hive Metastore DB) |
| `cadvisor` | auto | `256M` | Docker container metrics |
| `prometheus` | auto | `512M` | Metrics scraping & TSDB (`7d` retention) |
| `grafana` | auto | `256M` | Dashboards (`http://localhost:3000`) |

### Cluster Stack (`docker-compose-cluster.yml`)
| Container | IP | Memory Limit (`.env`) | Daemons / Role |
| :--- | :--- | :--- | :--- |
| `namenode` | `172.20.0.2` | `1536M` | HDFS NameNode |
| `resourcemanager` | `172.20.0.3` | `1536M` | YARN ResourceManager |
| `secondarynamenode` | `172.20.0.4` | `1024M` | HDFS SecondaryNameNode |
| `historyserver` | `172.20.0.5` | `1024M` | Spark History Server & MapReduce History Server |
| `worker1`–`worker3` | `172.20.0.6`–`.8` | `4608M` each | HDFS DataNode + YARN NodeManager |
| `metastore` | `172.20.0.10` | `512M` | PostgreSQL 13 (Hive Metastore DB) |
| `sparkgateway` | `172.20.0.11` | `1024M` | Hive Metastore (`256m`) + Kyuubi Server (`384m`) |

---

## Exposed Ports & Web UIs

| Service | Host Port | Local Container | Cluster Container | Endpoint / Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **HDFS NameNode UI** | `9870` | `master` | `namenode` | `http://localhost:9870` (`/prom` for metrics) |
| **YARN ResourceManager UI** | `8088` | `master` | `resourcemanager` | `http://localhost:8088` (`/prom` for metrics) |
| **HDFS DataNode UI** | `9864` (`9865`, `9866`) | `worker` | `worker1` (`worker2`, `worker3`) | `http://localhost:9864` (`/prom` for metrics) |
| **YARN NodeManager UI** | `8042` (`8043`, `8044`) | `worker` | `worker1` (`worker2`, `worker3`) | `http://localhost:8042` (`/prom` for metrics) |
| **Spark History Server** | `18080` | — | `historyserver` | `http://localhost:18080` |
| **MR History Server** | `19888` | — | `historyserver` | `http://localhost:19888` |
| **Kyuubi Thrift (JDBC)** | `10009` | `edgenode` | `sparkgateway` | `jdbc:hive2://localhost:10009/default` |
| **Kyuubi REST API** | `10099` | `edgenode` | `sparkgateway` | `http://localhost:10099` |
| **Kyuubi Prometheus** | `10019` | `edgenode` | `sparkgateway` | `http://localhost:10019/metrics` |
| **Spark Thrift / Connect** | `10000`, `10002`, `15002` | `edgenode` | `sparkgateway` | Optional ThriftServer & Spark Connect |
| **PostgreSQL Metastore** | `5432` | `metastore` | `metastore` | Hive Metastore relational backend |
| **Grafana** | `3000` | `grafana` | `grafana` | `http://localhost:3000` (default: `admin`/`admin`) |
| **Prometheus** | `9090` | `prometheus` | `prometheus` | `http://localhost:9090` (`/targets` for health) |
| **cAdvisor** | `8081` | `cadvisor` | `cadvisor` | `http://localhost:8081` |
| **Airflow API Server / UI** | `8080` | `airflow-apiserver` | — | `http://localhost:8080` (default: `airflow`/`airflow`) |
| **Celery Flower (optional)** | `5555` | `flower` (`--profile flower`) | — | `http://localhost:5555` |

---

## Quick Start

### Prerequisites
- Docker Desktop / Docker Engine with **Compose v2.20+** (required for `include:`)
- [`mise`](https://mise.jdx.dev/) installed (or run the equivalent `docker compose` commands directly)
- Required tarballs placed in `baseimage/files/` (only needed if rebuilding `hadoop_base`):
  - `hadoop-3.4.1.tar.gz`
  - `spark-3.5.5-bin-hadoop3.tgz`
  - `apache-hive-3.1.3-bin.tar.gz`
  - `apache-kyuubi-1.12.0-bin.tgz`

### 1. Build the Base Image (optional if pulling `namtr/hadoop_base:1.1`)
```bash
mise run docker:rebuild
```

### 2. Local Mode (includes Monitoring Stack automatically)
```bash
# Create bind-mount directories under ./services/local/
mise run local_credir

# Start Hadoop, Spark/Kyuubi gateway, Postgres metastore, cAdvisor, Prometheus, and Grafana
mise run docker:start_local

# Stop and remove containers & volume bindings (keeps files on disk under ./services/local/)
mise run docker:stop_local
```

### 3. Cluster Mode (3 Workers + Dedicated Master Daemons)
```bash
# Create bind-mount directories under ./services/cluster/
mise run cluster_credir

# Start core cluster
mise run docker:start_cluster_d

# Optionally start monitoring attached to the cluster network
mise run docker:start_monitoring_cluster

# Stop cluster
mise run docker:stop_cluster
```

### 4. Airflow Stack (optional)
```bash
docker compose -f docker-compose-airflow.yml -p airflow up -d
```

---

## Memory Allocation & Spark Deploy Modes

Spark is configured in `conf/{local,cluster}/spark/spark-defaults.conf` with `spark.master = yarn` and `spark.submit.deployMode = cluster` (inherited by Kyuubi SQL engines):

- **Cluster mode (default & recommended for Kyuubi):**
  - **Gateway (`edgenode`/`sparkgateway`):** runs only Hive Metastore + Kyuubi Server (no Spark Driver JVMs).
  - **YARN NodeManagers:** run each application's merged **Driver + AM** (`spark.driver.memory + spark.driver.memoryOverhead`) plus **Executors** (`spark.executor.memory + spark.executor.memoryOverhead`). `spark.yarn.am.*` is ignored.
- **Client mode:**
  - **Gateway / client node:** runs the **Driver** JVM (`spark.driver.memory` + OS overhead, outside YARN).
  - **YARN NodeManagers:** run a thin **AM** (`spark.yarn.am.memory + spark.yarn.am.memoryOverhead`) plus **Executors**.
- Every YARN container request is rounded up to a multiple of `yarn.scheduler.minimum-allocation-mb` and capped at `yarn.scheduler.maximum-allocation-mb` in `yarn-site.xml`.

---

## Monitoring & Observability

`edgenode` / `sparkgateway` intentionally **does not** run a YARN NodeManager so YARN never schedules worker containers onto the gateway. Instead, full cluster observability is handled by the monitoring stack (`docker-compose-monitoring.yml`):

- **All containers (`edgenode`, `master`, `worker*`, `metastore`, etc.):** CPU, memory working set, % of Docker limit, and network I/O via **cAdvisor**.
- **YARN & HDFS nodes:** ResourceManager (`:8088/prom`), NodeManagers (`:8042/prom`), NameNode (`:9870/prom`), and DataNodes (`:9864/prom`) via Hadoop 3.4.1's native Prometheus endpoint.
- **Kyuubi Gateway:** JVM heap/non-heap, active connections, Spark engines, and thread pool via `:10019/metrics`.
- **Grafana:** opens directly to the pre-provisioned **BigData Cluster Overview (YARN, HDFS, Edgenode & Docker)** dashboard at `http://localhost:3000`.

---

## Running SQL Verification Tests

Connect to Kyuubi via BeeLine or any HiveServer2/JDBC client (DBeaver, DataGrip) at `jdbc:hive2://localhost:10009/default` (user: `spark`), then run:
- **Iceberg test:** [`test_scripts/sparksql_iceberg.sql`](test_scripts/sparksql_iceberg.sql) — creates `dim_products`, `dim_stores`, `fact_sales_bronze` (1M rows), and builds `sales_analytics_gold` with joins and window aggregations.
- **Delta Lake test:** [`test_scripts/sparksql_delta.sql`](test_scripts/sparksql_delta.sql) — tests Delta table creation and SQL operations.

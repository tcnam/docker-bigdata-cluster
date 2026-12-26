# --- STAGE 1: Extraction Builder ---
FROM --platform=$BUILDPLATFORM almalinux:9-minimal AS builder

# Re-declare your ARGs exactly as before
ARG TARGETARCH
ARG HADOOP_VERSION
ARG SPARK_VERSION
ARG HIVE_VERSION
ARG KYUUBI_VERSION
ARG AIRFLOW_VERSION
ARG JAVA_17_VERSION=temurin-17
ARG JAVA_8_VERSION=temurin-8

RUN microdnf install -y tar gzip

# Copy your local source files (Apache archives + pre-downloaded Java runtimes)
COPY files/ /opt/
COPY 3rdjars/ /opt/3rdjars/
COPY krb5/ /opt/krb5/
COPY requirements.txt /opt/airflow/requirements.txt

# Extract Apache services and pre-downloaded Java runtimes to generic paths in one layer
RUN tar -xvzf /opt/hadoop-${HADOOP_VERSION}.tar.gz -C /opt && \
    mv /opt/hadoop-${HADOOP_VERSION} /opt/hadoop && \
    tar -zxvf /opt/spark-${SPARK_VERSION}-bin-hadoop3.tgz -C /opt && \
    mv /opt/spark-${SPARK_VERSION}-bin-hadoop3 /opt/spark && \
    tar -xvzf /opt/apache-hive-${HIVE_VERSION}-bin.tar.gz -C /opt && \
    mv /opt/apache-hive-${HIVE_VERSION}-bin /opt/hive && \
    tar -xvzf /opt/apache-kyuubi-${KYUUBI_VERSION}-bin.tgz -C /opt && \
    mv /opt/apache-kyuubi-${KYUUBI_VERSION}-bin /opt/kyuubi && \
    mkdir -p /opt/runtimes/java-17 /opt/runtimes/java-8 && \
    tar -xzf /opt/java-${JAVA_17_VERSION}-linux-${TARGETARCH}.tar.gz --strip-components=1 -C /opt/runtimes/java-17 && \
    tar -xzf /opt/java-${JAVA_8_VERSION}-linux-${TARGETARCH}.tar.gz --strip-components=1 -C /opt/runtimes/java-8 && \
    # Logic: Move shuffle jar and 3rd party jars here
    cp /opt/spark/yarn/spark-${SPARK_VERSION}-yarn-shuffle.jar /opt/hadoop/share/hadoop/yarn/lib/ && \
    if [ -d /opt/3rdjars/spark ]; then mv /opt/3rdjars/spark/*.jar /opt/spark/jars/; fi && \
    rm -rf /opt/hadoop/share/doc \
           /opt/spark/examples \
           /opt/spark/data \
           /opt/spark/kubernetes \
           /opt/hive/docs && \
    find /opt/hadoop -name "*.cmd" -delete && \
    find /opt/spark -name "*.cmd" -delete && \
    find /opt/spark -name "*.exe" -delete


# --- STAGE 2: Final Slim Image ---
FROM almalinux:9-minimal

ARG TARGETARCH
ARG HADOOP_VERSION
ARG SPARK_VERSION
ARG HIVE_VERSION
ARG KYUUBI_VERSION
ARG AIRFLOW_VERSION
ARG JAVA_17_VERSION=temurin-17
ARG JAVA_8_VERSION=temurin-8
ARG PYTHON_VERSION=3.12

# 1. Install Base Tools, mise, and uv (Java and Python runtimes are managed by mise below)
RUN microdnf install -y \
    wget ca-certificates ncurses \
    net-tools nc snappy \
    procps-ng psmisc \
    krb5-server krb5-workstation krb5-libs \
    shadow-utils sudo tar gzip \
    # airflow / Python C-extension build libraries (e.g., psycopg2)
    yum-utils make gcc openssl-devel bzip2-devel libffi-devel zlib-devel libpq-devel sqlite-devel \
    && \
    microdnf clean all && \
    curl https://mise.run | MISE_INSTALL_PATH=/usr/local/bin/mise sh && \
    curl -LsSf https://astral.sh/uv/install.sh | UV_INSTALL_DIR=/usr/local/bin sh && \
    rm -rf /var/cache/yum /tmp/*

# 2. Manage Java & Python runtimes via mise
#    - Java 17 (default) & Java 8 (Hive 3.1.3): pre-downloaded tarballs linked offline via mise link
#    - Python: downloaded & installed by mise at build time for PySpark and Airflow (.venv via uv)
COPY --from=builder /opt/runtimes /opt/runtimes

ENV MISE_DATA_DIR=/opt/mise \
    MISE_CONFIG_DIR=/etc/mise \
    MISE_TRUSTED_CONFIG_PATHS=/opt/hive:/etc/mise

RUN mkdir -p "${MISE_DATA_DIR}" "${MISE_CONFIG_DIR}" && \
    mise link "java@${JAVA_17_VERSION}" /opt/runtimes/java-17 && \
    mise link "java@${JAVA_8_VERSION}" /opt/runtimes/java-8 && \
    MISE_CACHE_DIR=/tmp/mise-cache mise install "python@${PYTHON_VERSION}" && \
    printf '[tools]\njava = "%s"\npython = "%s"\n' "${JAVA_17_VERSION}" "${PYTHON_VERSION}" > "${MISE_CONFIG_DIR}/config.toml" && \
    mise reshim && \
    ln -sfn "$(mise where java@${JAVA_17_VERSION})" /opt/mise/java-17 && \
    ln -sfn "$(mise where java@${JAVA_8_VERSION})" /opt/mise/java-8 && \
    ln -sfn "$(mise where python@${PYTHON_VERSION})" /opt/mise/python && \
    chmod -R a+rX /opt/runtimes "${MISE_DATA_DIR}" "${MISE_CONFIG_DIR}" && \
    rm -rf /tmp/mise-cache /tmp/*

ENV JAVA_17_HOME=/opt/mise/java-17 \
    JAVA_8_HOME=/opt/mise/java-8 \
    JAVA_HOME=/opt/mise/java-17 \
    PYTHON_HOME=/opt/mise/python
ENV PATH=${MISE_DATA_DIR}/shims:${JAVA_HOME}/bin:${PYTHON_HOME}/bin:$PATH

# 3. Copy extracted folders from Builder (The .tar.gz files stay behind)
COPY --from=builder /opt/hadoop /opt/hadoop
COPY --from=builder /opt/spark /opt/spark
COPY --from=builder /opt/hive /opt/hive
COPY --from=builder /opt/kyuubi /opt/kyuubi
COPY --from=builder /opt/krb5/* /var/kerberos/krb5kdc/
COPY --from=builder /opt/airflow/requirements.txt /opt/airflow/requirements.txt

# Pin Hive directory to Java 8 via mise for interactive/shell invocations inside /opt/hive
RUN printf '[tools]\njava = "%s"\n' "${JAVA_8_VERSION}" > /opt/hive/.mise.toml



# 4. Consolidate Environment Variables
ENV HADOOP_HOME=/opt/hadoop \
    SPARK_HOME=/opt/spark \
    HIVE_HOME=/opt/hive \
    AIRFLOW_HOME=/opt/airflow \
    AIRFLOW_CONFIG=/opt/airflow/config/airflow.cfg \
    PYSPARK_PYTHON=/opt/mise/python/bin/python3 \
    PYSPARK_DRIVER_PYTHON=/opt/mise/python/bin/python3 \
    KRB5_CONFIG=/etc/krb5.conf \
    KRB5_KDC_PROFILE=/etc/krb5kdc/kdc.conf \
    HDFS_NAMENODE_USER=hdfs \
    HDFS_DATANODE_USER=hdfs \
    HDFS_SECONDARYNAMENODE_USER=hdfs \
    YARN_RESOURCEMANAGER_USER=yarn \
    YARN_NODEMANAGER_USER=yarn \
    POSTGRES_HOST=metastore \
    POSTGRES_DB=metastore \
    POSTGRES_USER=hive \
    POSTGRES_PASSWORD=hive \
    LD_LIBRARY_PATH=/opt/hadoop/lib/native \
    HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop \
    HIVE_CONF_DIR=/opt/hive/conf \
    KYUUBI_HOME=/opt/kyuubi \
    KYUUBI_CONF_DIR=/opt/kyuubi/conf

# Separate ENV so ${*_HOME} vars above are expanded (and /usr/local/bin is included)
ENV PATH=${HADOOP_HOME}/bin:${HADOOP_HOME}/sbin:${SPARK_HOME}/bin:${SPARK_HOME}/sbin:${HIVE_HOME}/bin:${KYUUBI_HOME}/bin:${AIRFLOW_HOME}/.venv/bin:/usr/local/bin:${PATH}

# 5. Consolidated User & Directory Logic
RUN groupadd hadoop && \
    usermod -aG hadoop root && echo "root:root" | chpasswd && \
    for user in yarn hdfs mapred spark hive airflow; do \
        useradd -m -g hadoop $user && \
        echo "$user:$user" | chpasswd && \
        usermod -aG wheel $user; \
    done && \
    # Ensure the wheel group (sudoers) requires a password for security
    echo "%wheel ALL=(ALL) ALL" >> /etc/sudoers && \
    mkdir -p /var/kerberos/logs /var/data/hadoop/keytabs /var/data/hadoop/hdfs/nn \
             /var/data/hadoop/hdfs/snn /var/data/hadoop/hdfs/dn /var/data/hadoop/logs \
             /var/data/hadoop/pid /var/data/hadoop/work /var/data/hadoop/tmp /var/data/hadoop/hive/local \
             /var/data/hadoop/hive/resources /var/data/hadoop/hive/operationlog \
             /var/data/hadoop/hive/logs /workspace \
             /opt/airflow/{logs,dags,plugins,config} && \
    chown root:hadoop /var/data/hadoop/keytabs && chmod 750 /var/data/hadoop/keytabs && \
    chown -R hdfs:hadoop /var/data/hadoop/hdfs && \
    chown -R yarn:hadoop /var/data/hadoop/logs /var/data/hadoop/pid /var/data/hadoop/work /var/data/hadoop/tmp && \
    chmod -R 775 /var/data/hadoop/logs /var/data/hadoop/pid /var/data/hadoop/work /var/data/hadoop/tmp && \
    chown -R hive:hadoop /var/data/hadoop/hive /opt/hive && \
    chmod -R 775 /var/data/hadoop/hive && \
    chown -R spark:hadoop /opt/kyuubi && \
    chmod -R 775 /opt/airflow && \
    chown -R airflow:hadoop /opt/airflow


# 6. Final Profile setup (Exact strings from original)
# Mirror ENV to /etc/profile.d for login shells (e.g., `su - <user>`)
RUN mkdir -p /etc/profile.d && \
    env | while IFS='=' read -r k v; do \
      case "$k" in \
        MISE_*|JAVA_*|PYTHON_*|HADOOP_*|SPARK_*|HIVE_*|KYUUBI_*|AIRFLOW_*|PYSPARK_*|KRB5_*|HDFS_*|YARN_*|POSTGRES_*|LD_LIBRARY_PATH|PATH) \
          printf "export %s='%s'\n" "$k" "$v" ;; \
      esac; \
    done > /etc/profile.d/bigdata.sh

# 7. Secure Airflow Installation with Constraints
# Switch to airflow user so the venv is owned by the correct user, not root.
USER airflow
WORKDIR /opt/airflow

RUN UV_PYTHON_DOWNLOADS=never uv init --python "${PYTHON_HOME}/bin/python3" && \
    UV_PYTHON_DOWNLOADS=never uv add --no-cache --python "${PYTHON_HOME}/bin/python3" -r /opt/airflow/requirements.txt


# RUN python3 -m venv venv && \
#     venv/bin/pip install --upgrade pip wheel && \
#     CONSTRAINT_URL="https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt" && \
#     # venv/bin/pip install "apache-airflow==${AIRFLOW_VERSION}" --constraint "${CONSTRAINT_URL}" && \
#     venv/bin/pip install -r /opt/airflow/requirements.txt --constraint "${CONSTRAINT_URL}"

USER spark

WORKDIR /workspace
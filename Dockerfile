# ─────────────────────────────────────────────────────────────────────────────
# AIS Collision Detection — Dockerfile

FROM python:3.10-slim

LABEL maintainer="AIS Collision Detection"
LABEL description="Detects vessel collisions in Danish AIS data using PySpark"

RUN apt-get update && apt-get install -y --no-install-recommends \
    # Java runtime required by Apache Spark
    openjdk-11-jre-headless \
    # Utilities
    wget \
    curl \
    unzip \
    procps \
    && rm -rf /var/lib/apt/lists/*

ENV JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64
ENV PATH="${JAVA_HOME}/bin:${PATH}"

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /app
COPY . /app/

RUN mkdir -p /app/data /app/output

ENV SPARK_LOCAL_DIRS=/tmp/spark-tmp
RUN mkdir -p /tmp/spark-tmp

ENV PYSPARK_PYTHON=python3
ENV PYSPARK_DRIVER_PYTHON=python3

CMD ["python3", "/app/main.py"]

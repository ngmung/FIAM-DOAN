# ============================================================================
# FIAM Enterprise — Backend API  (multi-stage, production-ready)
#
# Stage 1  builder  — installs all Python deps (includes build tools)
# Stage 2  runtime  — Python 3.11-slim + Java 17 JRE + pre-built venv only
#
# Final image size target: ~700 MB  (vs ~1.1 GB single-stage with full JDK)
# Compatible with: PySpark 3.4.x  ↔  bitnami/spark:3.4 cluster
# ============================================================================

# ── Stage 1: dependency builder ──────────────────────────────────────────────
FROM python:3.11-slim AS builder

# Build tools needed by packages with native C/C++ extensions:
#   shap → C extension,  prophet → pystan backend
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        g++ \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Install into a self-contained venv so we can copy it cleanly to runtime.
# Upgrade pip/wheel first to get the latest pre-built wheel index.
COPY requirements.txt .
RUN python -m venv /venv \
    && /venv/bin/pip install --no-cache-dir --upgrade pip setuptools wheel \
    && /venv/bin/pip install --no-cache-dir -r requirements.txt


# ── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Java 17 JRE headless — smallest JRE available on Debian bookworm.
# Required by PySpark driver process when submitting jobs to Spark cluster.
# "headless" saves ~100 MB by excluding GUI/audio libraries.
RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-21-jre-headless \
        curl \
    && rm -rf /var/lib/apt/lists/* \
    # Create an architecture-agnostic JAVA_HOME symlink so PySpark can find
    # the JRE regardless of whether the host is amd64 or arm64.
    && ln -sf "$(dirname "$(dirname "$(readlink -f /usr/bin/java)")")" /opt/java-21

# ── Environment: Java ─────────────────────────────────────────────────────────
ENV JAVA_HOME=/opt/java-21
ENV PATH="${JAVA_HOME}/bin:${PATH}"

# ── Environment: PySpark ─────────────────────────────────────────────────────
# Point PySpark at the venv Python so it doesn't fall back to system Python.
ENV PYSPARK_PYTHON=/venv/bin/python3
ENV PYSPARK_DRIVER_PYTHON=/venv/bin/python3

# ── Environment: Python runtime ───────────────────────────────────────────────
ENV PYTHONIOENCODING=utf-8
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Activate the virtual environment for all subsequent layers and the running
# container — PATH takes priority over system Python.
ENV VIRTUAL_ENV=/venv
ENV PATH="/venv/bin:${PATH}"

# ── Python import path ────────────────────────────────────────────────────────
# /app/app  → Flask app root: api/, services/, company_paths.py, main.py, …
# /app      → project root:   app/ (package), src/ (ETL pipeline)
#
# This dual-path setup makes BOTH invocation styles work correctly:
#   • python app/main.py       (dev / docker-compose command override)
#   • gunicorn app.main:app    (production CMD below)
ENV PYTHONPATH=/app/app:/app

# Copy the pre-built virtual environment from the builder stage.
# Only the installed packages cross the stage boundary — no compilers.
COPY --from=builder /venv /venv

WORKDIR /app

# Copy application source — data/ and models/ are injected at runtime via
# Docker volume mounts (see docker-compose volumes section).
COPY app/ ./app/
COPY src/ ./src/

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c \
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/healthz', timeout=3)" \
        || exit 1

# Production default: gunicorn with 2 workers, 120 s timeout.
# The docker-compose "command:" key overrides this for dev / enterprise stacks.
CMD ["gunicorn", \
     "--workers",        "2", \
     "--timeout",        "120", \
     "--bind",           "0.0.0.0:5000", \
     "--access-logfile", "-", \
     "--error-logfile",  "-", \
     "app.main:app"]

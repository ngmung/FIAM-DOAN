# ============================================================================
# FIAM Enterprise — Backend API  (multi-stage, production-ready)
#
# Stage 1  builder  — installs all Python deps in 3 cache-optimised layers
# Stage 2  runtime  — Python 3.11-slim + Java 17 JRE + pre-built venv only
#
# Requirements layering (outermost → innermost cache):
#   Layer 1  requirements.core.txt  flask, requests, filelock, bcrypt, test
#   Layer 2  requirements.data.txt  pandas, numpy, pyspark, mlflow, scikit-learn
#   Layer 3  requirements.ai.txt    openai, anthropic  (optional cloud LLM)
#
# Ollama (COPILOT_MODE=ollama) runs as a separate container — no extra deps.
# MLflow server runs as a separate container (deploy/mlflow/Dockerfile).
#
# Final image size target: ~700 MB  (vs ~1.1 GB single-stage with full JDK)
# Compatible with: PySpark 3.4.x  ↔  apache/spark:3.4.4 cluster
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

# Common pip flags — defined once, reused in every install layer.
# --prefer-binary  : download pre-built wheels, skip source compilation
# --default-timeout: prevents hanging on slow PyPI mirrors
# --retries        : retry transient network errors (crucial for large AI deps)
ENV PIP_FLAGS="--no-cache-dir --prefer-binary --default-timeout=1000 --retries 10"

# Upgrade pip/wheel/setuptools first so we get the latest wheel index.
RUN python -m venv /venv \
    && /venv/bin/pip install $PIP_FLAGS --upgrade pip setuptools wheel

# ── Install Layer 1: core API / web / utils ──────────────────────────────────
# flask, gunicorn, mysql-connector, requests, filelock, bcrypt, test tools.
# Most stable layer — changes rarely → Docker cache invalidated last.
COPY requirements.core.txt .
RUN /venv/bin/pip install $PIP_FLAGS -r requirements.core.txt

# ── Install Layer 2: data / ML / Spark / viz ─────────────────────────────────
# pandas, numpy, pyarrow, pyspark, scikit-learn, xgboost, shap, prophet,
# mlflow client, streamlit, plotly.
# Heavy C extensions — --prefer-binary avoids compiling from source.
COPY requirements.data.txt .
RUN /venv/bin/pip install $PIP_FLAGS -r requirements.data.txt

# ── Install Layer 3: AI / LLM cloud backends (optional) ──────────────────────
# openai, anthropic — only active when COPILOT_MODE=openai or claude.
# COPILOT_MODE=ollama needs nothing extra (uses requests already in Layer 1).
# Placed last so AI library updates don't bust the data layer cache.
COPY requirements.ai.txt .
RUN /venv/bin/pip install $PIP_FLAGS -r requirements.ai.txt


# ── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Java 17 JRE headless — required by PySpark driver.
# "headless" saves ~100 MB by excluding GUI/audio libs.
RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-21-jre-headless \
        curl \
    && rm -rf /var/lib/apt/lists/* \
    # Arch-agnostic JAVA_HOME symlink (works on amd64 and arm64)
    && ln -sf "$(dirname "$(dirname "$(readlink -f /usr/bin/java)")")" /opt/java-21

# ── Environment: Java ─────────────────────────────────────────────────────────
ENV JAVA_HOME=/opt/java-21
ENV PATH="${JAVA_HOME}/bin:${PATH}"

# ── Environment: PySpark ─────────────────────────────────────────────────────
ENV PYSPARK_PYTHON=/venv/bin/python3
ENV PYSPARK_DRIVER_PYTHON=/venv/bin/python3

# ── Environment: Python runtime ───────────────────────────────────────────────
ENV PYTHONIOENCODING=utf-8
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Activate the virtual environment for all subsequent layers and the container.
ENV VIRTUAL_ENV=/venv
ENV PATH="/venv/bin:${PATH}"

# ── Python import path ────────────────────────────────────────────────────────
# /app/app → Flask app root: api/, services/, company_paths.py, main.py
# /app     → project root:   app/ (package), src/ (ETL pipeline)
ENV PYTHONPATH=/app/app:/app

# Copy the pre-built venv from builder — no compilers cross the boundary.
COPY --from=builder /venv /venv

WORKDIR /app

# Copy application source — data/ and models/ are injected via volume mounts.
COPY app/ ./app/
COPY src/ ./src/

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c \
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/healthz', timeout=3)" \
        || exit 1

# Production default: gunicorn 2 workers, 120 s timeout.
# docker-compose "command:" key overrides this for dev / enterprise stacks.
CMD ["gunicorn", \
     "--workers",        "2", \
     "--timeout",        "120", \
     "--bind",           "0.0.0.0:5000", \
     "--access-logfile", "-", \
     "--error-logfile",  "-", \
     "app.main:app"]

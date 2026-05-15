import os
import sys

# ── Load .env variables ────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    _env_path = os.path.join(os.path.dirname(__file__), "..", "..", ".env")
    load_dotenv(_env_path, override=True)
except ImportError:
    pass

# ── Fix encoding Windows ──────────────────────────────────────────
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYSPARK_PYTHON",        sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

# ── Fix Hadoop winutils warning on Windows ─────────────────────────
os.environ.setdefault("HADOOP_HOME", "C:/hadoop")

from pyspark.sql import SparkSession


def create_spark(app_name: str = "FIAM_Analytics") -> SparkSession:
    return (
        SparkSession.builder
        .appName(app_name)
        .master("local[*]")
        .config("spark.sql.session.timeZone", "Asia/Ho_Chi_Minh")
        .config("spark.driver.extraJavaOptions",
                "-Dfile.encoding=UTF-8 -Duser.timezone=Asia/Ho_Chi_Minh")
        .config("spark.executor.extraJavaOptions",
                "-Dfile.encoding=UTF-8")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )


def get_spark_session(app_name: str = "FIAM_Analytics") -> SparkSession:
    return create_spark(app_name)

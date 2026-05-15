# src/test_spark_read.py
import sys
import os
sys.stdout.reconfigure(encoding="utf-8")

# Add project root so "src" module is importable
_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _root not in sys.path:
    sys.path.insert(0, _root)

from src.common.spark_session import create_spark


def test_spark_environment():
    spark = create_spark("SparkEnvTest")
    print(f"Spark version : {spark.version}")
    print(f"Python        : {sys.executable}")

    # Use generated invoices.parquet (English columns)
    df = spark.read.parquet("data/raw/invoices.parquet")
    print(f"Row count     : {df.count():,}")
    df.printSchema()

    # Simple transform test
    from pyspark.sql import functions as F
    result = df.groupBy("customer_id").agg(
        F.count("*").alias("invoice_count")
    )
    print(f"Unique customers: {result.count():,}")
    print("Spark environment OK")
    spark.stop()


if __name__ == "__main__":
    test_spark_environment()

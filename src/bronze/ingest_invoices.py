# src/bronze/ingest_invoices.py
import sys
import os
sys.stdout.reconfigure(encoding="utf-8")

# Add project root so "src" module is importable from any working directory
_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _root not in sys.path:
    sys.path.insert(0, _root)

from src.common.spark_session import create_spark
from pyspark.sql import functions as F


INVOICES_PATH  = "data/raw/invoices.parquet"
CUSTOMERS_PATH = "data/raw/customers.parquet"
OUT_PATH       = "data/bronze/invoices"


def run_bronze():
    spark = create_spark("Bronze_Ingest")

    invoices  = spark.read.parquet(INVOICES_PATH)
    customers = spark.read.parquet(CUSTOMERS_PATH)

    print(f"Invoices  count : {invoices.count():,}")
    print(f"Customers count : {customers.count():,}")

    # Validate
    null_check = invoices.filter(F.col("customer_id").isNull()).count()
    assert null_check == 0, f"Found {null_check} null customer_id"
    print(f"Null customer_id check: {null_check} (OK)")

    # Add year_month column (already present, but ensure consistency)
    invoices = invoices.withColumn(
        "year_month",
        F.substring(F.col("invoice_date"), 1, 7)
    )

    # Write partitioned by year_month
    invoices.write.partitionBy("year_month").parquet(OUT_PATH, mode="overwrite")
    print(f"Saved to {OUT_PATH}")

    spark.stop()
    print("Bronze done")


if __name__ == "__main__":
    run_bronze()

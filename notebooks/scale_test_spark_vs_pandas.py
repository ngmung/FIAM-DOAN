"""
Scale test Spark vs Pandas and save JSON report.
"""
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd
from pyspark.sql import functions as F
from pyspark.sql.window import Window

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.common.spark_session import create_spark


DATA_PATH = "data/raw/invoices.parquet"
OUT_PATH = "reports/scale_test_results.json"
SCALES = [50_000, 100_000, 200_000, 350_000]


def timed(fn):
    t0 = time.perf_counter()
    fn()
    return round(time.perf_counter() - t0, 3)


def run_scale_test():
    Path("reports").mkdir(exist_ok=True)

    base_pd = pd.read_parquet(DATA_PATH)
    total_rows = len(base_pd)
    scales = [s for s in SCALES if s <= total_rows] + [total_rows]

    spark = create_spark("Scale_Test")
    base_sp = spark.read.parquet(DATA_PATH).cache()
    base_sp.count()

    results = {"total_rows": total_rows, "scales": []}

    for n in scales:
        print(f"\nTesting scale: {n:,} rows")
        pd_df = base_pd.head(n).copy()
        sp_df = base_sp.limit(n).cache()
        sp_df.count()

        pd_group = timed(
            lambda: pd_df.groupby("customer_id").agg(
                total=("invoice_amount", "sum"),
                avg_delay=("overdue_days", "mean"),
            )
        )
        sp_group = timed(
            lambda: sp_df.groupBy("customer_id").agg(
                F.sum("invoice_amount").alias("total"),
                F.avg("overdue_days").alias("avg_delay"),
            ).collect()
        )

        win = Window.partitionBy("customer_id").orderBy("invoice_date").rowsBetween(-60, 0)
        pd_roll = timed(
            lambda: (
                pd_df.sort_values(["customer_id", "invoice_date"])
                .groupby("customer_id")["overdue_days"]
                .transform(lambda x: (x > 30).rolling(3, min_periods=1).mean())
            )
        )
        sp_roll = timed(
            lambda: sp_df.withColumn(
                "rolling_late_ratio",
                F.avg(F.when(F.col("overdue_days") > 30, 1).otherwise(0)).over(win),
            ).collect()
        )

        row = {
            "rows": n,
            "pandas": {"groupby_agg": pd_group, "rolling_window": pd_roll},
            "spark": {"groupby_agg": sp_group, "rolling_window": sp_roll},
            "spark_over_pandas": {
                "groupby_agg": round(sp_group / pd_group, 2) if pd_group else None,
                "rolling_window": round(sp_roll / pd_roll, 2) if pd_roll else None,
            },
        }
        results["scales"].append(row)
        print(
            f"  GroupBy   - Pandas: {pd_group:.3f}s | Spark: {sp_group:.3f}s | Ratio: {row['spark_over_pandas']['groupby_agg']}x"
        )
        print(
            f"  Window    - Pandas: {pd_roll:.3f}s | Spark: {sp_roll:.3f}s | Ratio: {row['spark_over_pandas']['rolling_window']}x"
        )

    spark.stop()

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    run_scale_test()

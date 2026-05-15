"""
Benchmark Spark vs Pandas tren 4 phep tinh thuc te cua du an.
Chay sau khi generate_data.py da sinh ra data/raw/invoices.parquet
"""
import time
import json
import sys
import os
sys.stdout.reconfigure(encoding="utf-8")

# Add project root so "src" module is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pandas as pd
from pathlib import Path
from src.common.spark_session import create_spark
from pyspark.sql import functions as F
from pyspark.sql.window import Window


DATA_PATH = "data/raw/invoices.parquet"
OUT_PATH  = "reports/benchmark_results.json"


def bench(label: str, fn) -> float:
    t0 = time.perf_counter()
    fn()
    elapsed = round(time.perf_counter() - t0, 3)
    print(f"  {label:40s}: {elapsed:.3f}s")
    return elapsed


def run_benchmark():
    results = {"dataset_rows": 0, "pandas": {}, "spark": {}}
    Path("reports").mkdir(exist_ok=True)

    # ── Load data ────────────────────────────────────────────────
    print("\nLoading data...")
    df_pd = pd.read_parquet(DATA_PATH)
    results["dataset_rows"] = len(df_pd)
    print(f"   Rows: {len(df_pd):,}")

    spark  = create_spark("Benchmark")
    df_sp  = spark.read.parquet(DATA_PATH)
    df_sp.cache()
    df_sp.count()   # trigger cache

    # ── Pandas benchmarks ────────────────────────────────────────
    print("\nPandas:")

    results["pandas"]["groupby_agg"] = bench(
        "GroupBy + Agg",
        lambda: df_pd.groupby("customer_id").agg(
            total=("invoice_amount", "sum"),
            avg_delay=("overdue_days", "mean"),
            count=("invoice_id", "count"),
        )
    )

    results["pandas"]["monthly_summary"] = bench(
        "Monthly summary",
        lambda: df_pd.groupby(["customer_id", "year_month"]).agg(
            revenue=("invoice_amount", "sum"),
            overdue_count=("overdue_days", lambda x: (x > 30).sum()),
        )
    )

    results["pandas"]["rolling_window"] = bench(
        "Rolling window 3-month late ratio",
        lambda: (
            df_pd.sort_values(["customer_id", "invoice_date"])
                 .groupby("customer_id")["overdue_days"]
                 .transform(lambda x: (x > 30).rolling(3, min_periods=1).mean())
        )
    )

    results["pandas"]["filter_sort"] = bench(
        "Filter overdue + sort by amount",
        lambda: (
            df_pd[df_pd["overdue_days"] > 30]
                 .sort_values("invoice_amount", ascending=False)
                 .head(100)
        )
    )

    # ── Spark benchmarks ─────────────────────────────────────────
    print("\nSpark:")

    results["spark"]["groupby_agg"] = bench(
        "GroupBy + Agg",
        lambda: df_sp.groupBy("customer_id").agg(
            F.sum("invoice_amount").alias("total"),
            F.avg("overdue_days").alias("avg_delay"),
            F.count("invoice_id").alias("count"),
        ).collect()
    )

    results["spark"]["monthly_summary"] = bench(
        "Monthly summary",
        lambda: df_sp.groupBy("customer_id", "year_month").agg(
            F.sum("invoice_amount").alias("revenue"),
            F.sum(F.when(F.col("overdue_days") > 30, 1).otherwise(0))
             .alias("overdue_count"),
        ).collect()
    )

    w = (Window.partitionBy("customer_id")
               .orderBy("invoice_date")
               .rowsBetween(-60, 0))
    results["spark"]["rolling_window"] = bench(
        "Rolling window (Spark Window fn)",
        lambda: df_sp.withColumn(
            "rolling_late_ratio",
            F.avg(F.when(F.col("overdue_days") > 30, 1).otherwise(0)).over(w)
        ).collect()
    )

    results["spark"]["filter_sort"] = bench(
        "Filter overdue + sort by amount",
        lambda: (
            df_sp.filter(F.col("overdue_days") > 30)
                 .orderBy(F.col("invoice_amount").desc())
                 .limit(100)
                 .collect()
        )
    )

    spark.stop()

    # ── So sanh & luu ────────────────────────────────────────────
    print("\nBenchmark Results:")
    print(f"{'Operation':40s} {'Pandas':>10s} {'Spark':>10s} {'Ratio':>10s} {'Winner':>12s}")
    print("-" * 80)
    for key in results["pandas"]:
        p = results["pandas"][key]
        s = results["spark"][key]
        ratio = s / p if p > 0 else 0
        winner = "Spark" if ratio < 1 else "Pandas"
        print(f"{key:40s} {p:>9.3f}s {s:>9.3f}s {ratio:>9.2f}x  {winner:>12s}")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    run_benchmark()

"""
Benchmark Spark vs Pandas
Đo thời gian và memory cho các phép tính cốt lõi trong pipeline
Output: reports/benchmark_results.json
"""
import os
import time
import json
import tracemalloc
import pandas as pd
import numpy as np

os.makedirs("reports", exist_ok=True)

# ── Load data ────────────────────────────────────────────────────────
print("Loading data...")
df_pd = pd.read_parquet("data/silver/silver_customer_monthly_base")
print(f"Dataset: {len(df_pd)} rows x {len(df_pd.columns)} cols")
print()

results = {}


def measure(label, func):
    """Đo thời gian và memory của một hàm"""
    # Warm up
    func()

    # Đo chính thức — 3 lần lấy trung bình
    times = []
    mems  = []
    for _ in range(3):
        tracemalloc.start()
        t0 = time.perf_counter()
        func()
        t1 = time.perf_counter()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        times.append(t1 - t0)
        mems.append(peak / 1024 / 1024)  # MB

    avg_time = round(np.mean(times), 4)
    avg_mem  = round(np.mean(mems), 2)
    print(f"  {label:40s}: {avg_time:.3f}s | {avg_mem:.1f} MB")
    return avg_time, avg_mem


# ════════════════════════════════════════════════════════════════════
# PANDAS BENCHMARKS
# ════════════════════════════════════════════════════════════════════
print("=== PANDAS ===")

# 1. Group by + aggregate
def pandas_groupby():
    return df_pd.groupby(["customer_id", "month"]).agg(
        total_sales=("total_sales", "sum"),
        total_payment=("total_payment", "sum"),
        invoice_count=("invoice_count", "sum"),
    ).reset_index()

pd_gb_time, pd_gb_mem = measure("Group by + aggregate", pandas_groupby)

# 2. Rolling window 3 tháng
def pandas_rolling():
    df = df_pd.sort_values(["customer_id", "month"])
    df["sales_3m"] = (
        df.groupby("customer_id")["total_sales"]
        .transform(lambda x: x.rolling(3, min_periods=1).sum())
    )
    df["payment_3m"] = (
        df.groupby("customer_id")["total_payment"]
        .transform(lambda x: x.rolling(3, min_periods=1).sum())
    )
    return df

pd_roll_time, pd_roll_mem = measure("Rolling window 3 months", pandas_rolling)

# 3. Lag features
def pandas_lag():
    df = df_pd.sort_values(["customer_id", "month"])
    df["sales_lag_1"] = df.groupby("customer_id")["total_sales"].shift(1)
    df["sales_lag_3"] = df.groupby("customer_id")["total_sales"].shift(3)
    df["payment_lag_1"] = df.groupby("customer_id")["total_payment"].shift(1)
    return df

pd_lag_time, pd_lag_mem = measure("Lag features (1, 3)", pandas_lag)

# 4. Join 2 bảng
df_customers = pd.read_parquet("data/silver/silver_customers")

def pandas_join():
    return df_pd.merge(df_customers, on="customer_name_std", how="left")

pd_join_time, pd_join_mem = measure("Join 2 tables", pandas_join)

# 5. Filter + sort + top-N
def pandas_filter_sort():
    return (
        df_pd[df_pd["total_sales"] > 0]
        .sort_values(["customer_id", "total_sales"], ascending=[True, False])
        .groupby("customer_id")
        .head(3)
    )

pd_filter_time, pd_filter_mem = measure("Filter + sort + top-N", pandas_filter_sort)


# ════════════════════════════════════════════════════════════════════
# SPARK BENCHMARKS
# ════════════════════════════════════════════════════════════════════
print()
print("=== SPARK ===")

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window

spark = SparkSession.builder.master("local[*]").appName("benchmark").getOrCreate()
spark.sparkContext.setLogLevel("ERROR")

df_sp = spark.read.parquet("data/silver/silver_customer_monthly_base")
df_sp.cache()
df_sp.count()  # trigger cache

# 1. Group by + aggregate
def spark_groupby():
    return df_sp.groupBy("customer_id", "month").agg(
        F.sum("total_sales").alias("total_sales"),
        F.sum("total_payment").alias("total_payment"),
        F.sum("invoice_count").alias("invoice_count"),
    ).count()

sp_gb_time, sp_gb_mem = measure("Group by + aggregate", spark_groupby)

# 2. Rolling window 3 tháng
def spark_rolling():
    w3 = Window.partitionBy("customer_id").orderBy("month").rowsBetween(-2, 0)
    return (
        df_sp
        .withColumn("sales_3m", F.sum("total_sales").over(w3))
        .withColumn("payment_3m", F.sum("total_payment").over(w3))
        .count()
    )

sp_roll_time, sp_roll_mem = measure("Rolling window 3 months", spark_rolling)

# 3. Lag features
def spark_lag():
    w = Window.partitionBy("customer_id").orderBy("month")
    return (
        df_sp
        .withColumn("sales_lag_1", F.lag("total_sales", 1).over(w))
        .withColumn("sales_lag_3", F.lag("total_sales", 3).over(w))
        .withColumn("payment_lag_1", F.lag("total_payment", 1).over(w))
        .count()
    )

sp_lag_time, sp_lag_mem = measure("Lag features (1, 3)", spark_lag)

# 4. Join 2 bảng
df_sp_customers = spark.read.parquet("data/silver/silver_customers")

def spark_join():
    return df_sp.join(df_sp_customers, on="customer_name_std", how="left").count()

sp_join_time, sp_join_mem = measure("Join 2 tables", spark_join)

# 5. Filter + sort + top-N
def spark_filter_sort():
    w = Window.partitionBy("customer_id").orderBy(F.desc("total_sales"))
    return (
        df_sp.filter(F.col("total_sales") > 0)
        .withColumn("rn", F.row_number().over(w))
        .filter(F.col("rn") <= 3)
        .count()
    )

sp_filter_time, sp_filter_mem = measure("Filter + sort + top-N", spark_filter_sort)

spark.stop()


# ════════════════════════════════════════════════════════════════════
# KẾT QUẢ
# ════════════════════════════════════════════════════════════════════
print()
print("=" * 75)
print(f"{'Phep tinh':<35} {'Pandas(s)':>10} {'Spark(s)':>10} {'Spark/Pandas':>12} {'Pandas MB':>10} {'Spark MB':>10}")
print("=" * 75)

ops = [
    ("Group by + aggregate",    pd_gb_time,     sp_gb_time,     pd_gb_mem,     sp_gb_mem),
    ("Rolling window 3 months", pd_roll_time,   sp_roll_time,   pd_roll_mem,   sp_roll_mem),
    ("Lag features (1, 3)",     pd_lag_time,    sp_lag_time,    pd_lag_mem,    sp_lag_mem),
    ("Join 2 tables",           pd_join_time,   sp_join_time,   pd_join_mem,   sp_join_mem),
    ("Filter + sort + top-N",   pd_filter_time, sp_filter_time, pd_filter_mem, sp_filter_mem),
]

benchmark_results = []
for name, pt, st, pm, sm in ops:
    ratio = round(st / pt, 2) if pt > 0 else 0
    faster = "Spark" if st < pt else "Pandas"
    print(f"{name:<35} {pt:>10.3f} {st:>10.3f} {ratio:>11.2f}x {pm:>10.1f} {sm:>10.1f}")
    benchmark_results.append({
        "operation"       : name,
        "pandas_sec"      : pt,
        "spark_sec"       : st,
        "ratio_spark_pandas": ratio,
        "pandas_mb"       : pm,
        "spark_mb"        : sm,
        "faster"          : faster,
    })

print("=" * 75)
print(f"Dataset: {len(df_pd)} rows | Machine: local[*]")

# Save kết quả
output = {
    "dataset_rows"  : len(df_pd),
    "dataset_cols"  : len(df_pd.columns),
    "machine"       : "local[*] Spark",
    "results"       : benchmark_results,
    "conclusion"    : {
        "spark_wins"  : [r["operation"] for r in benchmark_results if r["faster"] == "Spark"],
        "pandas_wins" : [r["operation"] for r in benchmark_results if r["faster"] == "Pandas"],
        "note"        : "Spark overhead cao hon pandas voi dataset nho. Loi the Spark ro rang khi scale len 10x+ dataset.",
    }
}

with open("reports/benchmark_results.json", "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

print()
print("Saved to reports/benchmark_results.json")
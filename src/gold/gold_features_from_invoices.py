"""
Gold layer: window features 1/3/6 tháng → feature table cho ML
"""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ["PYTHONIOENCODING"] = "utf-8"

from src.common.spark_session import get_spark_session
from pyspark.sql import functions as F
from pyspark.sql.window import Window

IN_PATH  = "data/silver/silver_invoices_monthly"
OUT_PATH = "data/gold/gold_features_invoices"

def main():
    spark = get_spark_session("Gold_Features")

    df = spark.read.parquet(IN_PATH)
    df = df.withColumn("year_month_dt",
                       F.to_date(F.concat_ws("-", F.col("year_month"), F.lit("01"))))
    df = df.orderBy("customer_id", "year_month_dt")

    # Window specs
    w_1m  = Window.partitionBy("customer_id") \
                  .orderBy("year_month_dt") \
                  .rowsBetween(-1, -1)
    w_3m  = Window.partitionBy("customer_id") \
                  .orderBy("year_month_dt") \
                  .rowsBetween(-3, -1)
    w_6m  = Window.partitionBy("customer_id") \
                  .orderBy("year_month_dt") \
                  .rowsBetween(-6, -1)
    w_12m = Window.partitionBy("customer_id") \
                  .orderBy("year_month_dt") \
                  .rowsBetween(-12, -1)

    features = df \
        .withColumn("late_ratio_1m",  F.avg("late_ratio").over(w_1m)) \
        .withColumn("late_ratio_3m",  F.avg("late_ratio").over(w_3m)) \
        .withColumn("late_ratio_6m",  F.avg("late_ratio").over(w_6m)) \
        .withColumn("late_ratio_12m", F.avg("late_ratio").over(w_12m)) \
        .withColumn("avg_delay_3m",   F.avg("avg_delay_days").over(w_3m)) \
        .withColumn("avg_delay_6m",   F.avg("avg_delay_days").over(w_6m)) \
        .withColumn("total_invoiced_3m", F.sum("total_invoiced").over(w_3m)) \
        .withColumn("total_paid_3m",     F.sum("total_paid").over(w_3m)) \
        .withColumn("overdue_amt_3m",    F.sum("overdue_amount").over(w_3m)) \
        .withColumn("collection_ratio_3m", F.avg("collection_ratio").over(w_3m)) \
        .withColumn("trend_late_1m_vs_3m",
                    F.col("late_ratio_1m") - F.col("late_ratio_3m")) \
        .withColumn("label_high_risk",
                    F.when(
                        (F.col("late_ratio") > 0.3) |
                        (F.col("overdue_amount") > F.col("total_invoiced") * 0.2),
                        1).otherwise(0))

    # Bỏ các dòng chưa đủ lịch sử (3 tháng đầu)
    features = features.filter(F.col("late_ratio_3m").isNotNull())

    # H5: Điền 0.0 cho tất cả feature columns còn NULL (KH không có dữ liệu trong cửa sổ)
    _FEATURE_COLS = [
        "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
        "avg_delay_3m", "avg_delay_6m",
        "total_invoiced_3m", "total_paid_3m", "overdue_amt_3m",
        "collection_ratio_3m", "trend_late_1m_vs_3m",
    ]
    _existing = [c for c in _FEATURE_COLS if c in features.columns]
    features = features.fillna(0.0, subset=_existing)

    # Phát hiện Inf (vẫn có thể tồn tại từ upstream division-by-zero)
    for _c in _existing:
        _inf_rows = features.filter(
            F.isnan(F.col(_c).cast("double")) |
            (F.col(_c).cast("double") == float("inf")) |
            (F.col(_c).cast("double") == float("-inf"))
        ).count()
        if _inf_rows > 0:
            print(f"[gold_features_invoices] WARN: '{_c}' có {_inf_rows} NaN/Inf — sẽ bị thay bằng 0.", flush=True)
            features = features.withColumn(
                _c,
                F.when(
                    F.isnan(F.col(_c).cast("double")) |
                    (F.col(_c).cast("double") == float("inf")) |
                    (F.col(_c).cast("double") == float("-inf")),
                    F.lit(0.0)
                ).otherwise(F.col(_c))
            )

    features.write.parquet(OUT_PATH, mode="overwrite")
    print(f"Gold rows: {features.count():,}")
    print(f"Label distribution:")
    features.groupBy("label_high_risk").count().show()
    print(f"Saved to {OUT_PATH}")
    spark.stop()

if __name__ == "__main__":
    main()
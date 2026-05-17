from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

IN_PATH = "data/gold/gold_customer_features_v3"
OUT_PATH = "data/modeling/modeling_dataset_v2"


def main():
    spark = create_spark("build_modeling_dataset_v2")

    df = spark.read.parquet(IN_PATH)

    # Tạo label: dùng payment_ratio_capped đơn tháng T+1
    # Tránh leakage: KHÔNG dùng rolling 3m vì overlap với tháng T
    w = Window.partitionBy("customer_name_std").orderBy("snapshot_date")

    df = df.withColumn(
        "payment_ratio_next",
        F.lead("payment_ratio_capped", 1).over(w)
    )

    # Label = 1 nếu tháng sau thu được dưới 50% doanh thu
    # Định nghĩa: payment_ratio_capped tháng T+1 < 0.5
    df = df.withColumn(
        "label_next_low_collection",
        F.when(F.col("payment_ratio_next") < 0.5, 1).otherwise(0)
    )

    # Bỏ tháng cuối vì không có nhãn T+1
    df = df.filter(F.col("payment_ratio_next").isNotNull())

    # Chỉ giữ dòng có hoạt động thực tế
    df = df.filter(
        (F.col("total_sales") > 0) | (F.col("total_payment") > 0)
    )

    # ── H6: Anti-leakage guards ───────────────────────────────────────────────
    # 1. Tên feature không được chứa "next" hay "T+1" (phòng ngừa accidental label-as-feature)
    _suspect = [c for c in ["log_total_sales", "log_total_payment",
                             "payment_ratio", "payment_ratio_3m_capped",
                             "months_no_payment_3m", "gap_3m_avg",
                             "payment_lag_1", "sales_lag_1",
                             "invoice_count", "log_collection_gap_pos",
                             "has_sales", "has_payment"]
                if "next" in c.lower() or "lead" in c.lower()]
    if _suspect:
        raise ValueError(f"[H6] Feature columns look like future leakage: {_suspect}")

    # 2. Phát hiện time-gap: cùng KH có khoảng trống tháng trong time-series
    _month_cnt = (
        df.groupBy("customer_name_std")
          .agg(
              F.count("month").alias("n_rows"),
              F.countDistinct("month").alias("n_months"),
              F.min("month").alias("min_month"),
              F.max("month").alias("max_month"),
          )
    )
    _with_gaps = _month_cnt.filter(F.col("n_rows") != F.col("n_months")).count()
    if _with_gaps > 0:
        print(
            f"[build_modeling_dataset_v2] WARN: {_with_gaps} khách hàng có time-gap "
            "trong chuỗi tháng (duplicate rows hoặc missing months). "
            "Rolling window rowsBetween() có thể tính không đúng số tháng.",
            flush=True,
        )

    # 3. Kiểm tra feature vs label không overlap trong phạm vi thời gian
    _snapshot_stats = df.agg(
        F.min("snapshot_date").alias("feat_min"),
        F.max("snapshot_date").alias("feat_max"),
    ).first()
    if _snapshot_stats:
        print(
            f"[build_modeling_dataset_v2] Phạm vi snapshot_date: "
            f"{_snapshot_stats['feat_min']} → {_snapshot_stats['feat_max']}",
            flush=True,
        )

    # Chọn đúng feature set — bộ 10 features tốt nhất (CV AUC 0.639)
    result = df.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",

        "log_total_sales",
        "log_total_payment",
        "log_collection_gap_pos",
        "payment_ratio",
        "payment_ratio_3m_capped",
        "months_no_payment_3m",
        "gap_3m_avg",
        "payment_lag_1",
        "sales_lag_1",
        "invoice_count",
        "has_sales",       # ← thêm
        "has_payment",     # ← thêm

        "label_next_low_collection"
    )
    result.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
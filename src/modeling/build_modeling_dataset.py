from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

IN_PATH = "data/gold/gold_customer_features_v3"
OUT_PATH = "data/modeling/modeling_dataset_v1"


def main():
    spark = create_spark("build_modeling_dataset")

    df = spark.read.parquet(IN_PATH)

    # đảm bảo có cột clean phục vụ model
    if "collection_gap_pos" not in df.columns:
        df = df.withColumn(
            "collection_gap_pos",
            F.when(F.col("collection_gap") > 0, F.col("collection_gap")).otherwise(F.lit(0.0))
        )

    if "collection_gap_neg" not in df.columns:
        df = df.withColumn(
            "collection_gap_neg",
            F.when(F.col("collection_gap") < 0, F.abs(F.col("collection_gap"))).otherwise(F.lit(0.0))
        )

    if "payment_ratio_3m_capped" not in df.columns:
        df = df.withColumn(
            "payment_ratio_3m_capped",
            F.when(F.col("payment_ratio_3m_avg") > 1, F.lit(1.0))
             .when(F.col("payment_ratio_3m_avg") < 0, F.lit(0.0))
             .otherwise(F.col("payment_ratio_3m_avg"))
        )

    if "log_total_sales" not in df.columns:
        df = df.withColumn("log_total_sales", F.log1p(F.col("total_sales")))

    if "log_total_payment" not in df.columns:
        df = df.withColumn("log_total_payment", F.log1p(F.col("total_payment")))

    if "log_collection_gap_pos" not in df.columns:
        df = df.withColumn("log_collection_gap_pos", F.log1p(F.col("collection_gap_pos")))

    # tạo label dự báo tháng sau
    w = Window.partitionBy("customer_name_std").orderBy("month")

    df = df.withColumn("label_next_risk", F.lead("is_risky", 1).over(w))

    # bỏ tháng cuối vì không có nhãn t+1
    df = df.filter(F.col("label_next_risk").isNotNull())

    # lọc modeling panel: bỏ bớt các tháng hoàn toàn chết
    df = df.filter(
        (F.col("total_sales") > 0) |
        (F.col("total_payment") > 0) |
        (F.col("collection_gap_pos") > 0) |
        (F.col("sales_3m_sum") > 0) |
        (F.col("payment_3m_sum") > 0)
    )

    # chọn cột cuối cho modeling
    result = df.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",

        # base features
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "total_payment",
        "payment_count",
        "avg_payment_value",
        "gap",
        "payment_ratio",
        "has_sales",
        "has_payment",

        # lag features
        "sales_lag_1",
        "sales_lag_3",
        "payment_lag_1",
        "payment_lag_3",
        "gap_lag_1",

        # rolling features
        "sales_3m_sum",
        "payment_3m_sum",
        "gap_3m_avg",
        "payment_ratio_3m_avg",
        "payment_ratio_3m_capped",
        "months_no_payment_3m",

        # cleaned risk-related numeric features
        "collection_gap_pos",
        "collection_gap_neg",
        "log_total_sales",
        "log_total_payment",
        "log_collection_gap_pos",

        # label
        "label_next_risk"
    )

    result.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
from pyspark.sql import functions as F
from pyspark.sql.window import Window
from src.common.spark_session import create_spark

IN_PATH = "data/gold/gold_customer_features_v1"
OUT_PATH = "data/gold/gold_customer_features_v2"


def main():
    spark = create_spark("gold_features_v2")

    df = spark.read.parquet(IN_PATH)

    w3 = (
        Window.partitionBy("customer_name_std")
        .orderBy("month")
        .rowsBetween(-2, 0)
    )

    df = df.withColumn("sales_3m_sum", F.sum("total_sales").over(w3))
    df = df.withColumn("payment_3m_sum", F.sum("total_payment").over(w3))
    df = df.withColumn("gap_3m_avg", F.avg("gap").over(w3))
    df = df.withColumn("payment_ratio_3m_avg", F.avg("payment_ratio").over(w3))

    df = df.withColumn(
        "months_no_payment_3m",
        F.sum(F.when(F.col("has_payment") == 0, 1).otherwise(0)).over(w3)
    )

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
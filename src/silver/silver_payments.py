from pyspark.sql import functions as F
from src.common.spark_session import create_spark

IN_PATH = "data/bronze/bronze_thu_tien"
OUT_PATH = "data/silver/silver_payments"


def main():
    spark = create_spark("silver_payments")

    df = spark.read.parquet(IN_PATH)

    result = (
        df.groupBy("customer_name_std", "month")
        .agg(
            F.sum("payment_amount").alias("total_payment"),
            F.count("*").alias("payment_count"),
            F.avg("payment_amount").alias("avg_payment_value"),
            F.max("payment_date").alias("last_payment_date")
        )
    )

    result.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
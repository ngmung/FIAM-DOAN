from src.common.spark_session import create_spark

IN_PATH = "data/bronze/bronze_khach_hang"
OUT_PATH = "data/silver/silver_customers"


def main():
    spark = create_spark("silver_customers")

    df = spark.read.parquet(IN_PATH)

    # Giữ 1 bản ghi cho mỗi customer_name_std
    df = df.dropDuplicates(["customer_name_std"])

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
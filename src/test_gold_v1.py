from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_gold_v1")

    df = spark.read.parquet("data/gold/gold_customer_features_v1")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.select(
        "customer_name_std",
        "month",
        "total_sales",
        "sales_lag_1",
        "sales_lag_3",
        "total_payment",
        "payment_lag_1"
    ).show(20, truncate=False)

if __name__ == "__main__":
    main()
    
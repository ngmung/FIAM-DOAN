from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_gold_v2")

    df = spark.read.parquet("data/gold/gold_customer_features_v2")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.select(
        "customer_name_std",
        "month",
        "total_sales",
        "total_payment",
        "sales_3m_sum",
        "payment_3m_sum",
        "gap_3m_avg",
        "payment_ratio_3m_avg",
        "months_no_payment_3m"
    ).show(20, truncate=False)

if __name__ == "__main__":
    main()
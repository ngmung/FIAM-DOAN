from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_gold_v3")

    df = spark.read.parquet("data/gold/gold_customer_features_v3")

    df.select(
        "customer_name_std",
        "month",
        "collection_gap",
        "months_no_payment_3m",
        "payment_ratio_3m_avg",
        "risk_score",
        "is_risky"
    ).show(20, truncate=False)

if __name__ == "__main__":
    main()
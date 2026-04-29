from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_risk_dashboard_table")

    df = spark.read.parquet("data/marts/risk_dashboard_table")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(20, truncate=False)

    print("=== RISK LEVEL CHECK ===")
    df.groupBy("risk_level").count().show()

if __name__ == "__main__":
    main()
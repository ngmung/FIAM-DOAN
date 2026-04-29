from src.common.spark_session import create_spark

def main():
    spark = create_spark("test_modeling_dataset_v2")

    df = spark.read.parquet("data/modeling/modeling_dataset_v2")

    print("=== SCHEMA ===")
    df.printSchema()

    print("=== SAMPLE DATA ===")
    df.show(20, truncate=False)

    print("=== COUNT ===")
    print(df.count())

    print("=== LABEL CHECK ===")
    df.groupBy("label_next_low_collection").count().show()

    print("=== MONTH CHECK ===")
    df.groupBy("month").count().orderBy("month").show(20, truncate=False)

if __name__ == "__main__":
    main()
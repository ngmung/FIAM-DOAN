from src.common.spark_session import create_spark

def main():
    spark = create_spark("export_model_csv")

    # đọc dataset modeling
    df = spark.read.parquet("data/modeling/modeling_dataset_v1")

    # ghi ra CSV (gộp 1 file)
    df.coalesce(1).write \
        .mode("overwrite") \
        .option("header", True) \
        .csv("data/export/modeling_csv")

    print("Đã export CSV tại data/export/modeling_csv")

if __name__ == "__main__":
    main()
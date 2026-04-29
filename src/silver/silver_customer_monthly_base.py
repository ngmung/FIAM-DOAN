from pyspark.sql import functions as F
from src.common.spark_session import create_spark

GRID_PATH = "data/silver/silver_customer_month_grid"
SALES_PATH = "data/silver/silver_sales"
PAYMENTS_PATH = "data/silver/silver_payments"
CUSTOMERS_PATH = "data/silver/silver_customers"
OUT_PATH = "data/silver/silver_customer_monthly_base"


def main():
    spark = create_spark("silver_customer_monthly_base")

    # Đọc dữ liệu
    grid = spark.read.parquet(GRID_PATH)
    sales = spark.read.parquet(SALES_PATH)
    payments = spark.read.parquet(PAYMENTS_PATH)
    customers = spark.read.parquet(CUSTOMERS_PATH)

    # Tránh trùng cột từ sales
    if "customer_id" in sales.columns:
        sales = sales.drop("customer_id")
    if "customer_name" in sales.columns:
        sales = sales.drop("customer_name")

    # Join dữ liệu
    df = (
        grid
        .join(sales, on=["customer_name_std", "month"], how="left")
        .join(payments, on=["customer_name_std", "month"], how="left")
        .join(customers, on=["customer_name_std"], how="left")
    )

    # Fill null cho các cột số
    fill_zero_cols = [
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "total_payment",
        "payment_count",
        "avg_payment_value",
    ]
    fill_map = {c: 0 for c in fill_zero_cols if c in df.columns}
    df = df.fillna(fill_map)

    # Tạo ngày snapshot cuối tháng từ cột month dạng yyyy-MM
    df = df.withColumn(
        "snapshot_date",
        F.last_day(F.to_date(F.concat(F.col("month"), F.lit("-01"))))
    )

    # Feature cơ bản
    df = df.withColumn("gap", F.col("total_sales") - F.col("total_payment"))

    # payment_ratio = total_payment / total_sales trong tháng đó
    # Lưu ý: có thể > 1 nếu KH trả nợ cũ từ tháng trước → bình thường
    # Sẽ được cap về 1.0 ở tầng gold khi dùng làm feature
    df = df.withColumn(
        "payment_ratio",
        F.when(
            F.col("total_sales") > 0,
            F.col("total_payment") / F.col("total_sales")
        ).otherwise(F.lit(0.0))
    )

    df = df.withColumn(
        "has_sales",
        F.when(F.col("total_sales") > 0, F.lit(1)).otherwise(F.lit(0))
    )

    df = df.withColumn(
        "has_payment",
        F.when(F.col("total_payment") > 0, F.lit(1)).otherwise(F.lit(0))
    )

    # Chọn cột cuối cùng
    df = df.select(
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",
        "address",
        "tax_code",
        "phone",
        "total_sales",
        "invoice_count",
        "avg_invoice_value",
        "max_invoice_value",
        "total_payment",
        "payment_count",
        "avg_payment_value",
        "last_payment_date",
        "gap",
        "payment_ratio",
        "has_sales",
        "has_payment"
    )

    # ✅ FIX 1: Chỉ giữ tháng có giao dịch thực tế
    # Loại bỏ tháng KH không có bán hàng lẫn thu tiền
    df = df.filter(
        (F.col("total_sales") > 0) | (F.col("total_payment") > 0)
    )

    # ✅ FIX 2: Loại NCC ngay từ tầng silver
    # NCC = nhà cung cấp, không phải khách hàng phải thu
    df = df.filter(~F.col("customer_id").startswith("NCC"))

    # ✅ FIX 3: Chỉ giữ mã khách hàng hợp lệ (bắt đầu bằng KH)
    df = df.filter(F.col("customer_id").startswith("KH"))

    # Log số dòng sau khi filter
    count = df.count()
    print(f"Silver rows sau khi filter: {count}")

    df.write.mode("overwrite").parquet(OUT_PATH)
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
import os
import sys
import pandas as pd

DATA_MAP = {
    # RAW
    "raw_hoa_don": "data/raw/hoa_don.parquet",
    "raw_ban_hang": "data/raw/ban_hang.parquet",
    "raw_thu_tien_gui": "data/raw/thu_tien_gui.parquet",
    "raw_thu_tien_mat": "data/raw/thu_tien_mat.parquet",
    "raw_khach_hang": "data/raw/khach_hang.parquet",

    # BRONZE
    "bronze_ban_hang": "data/bronze/bronze_ban_hang",
    "bronze_thu_tien": "data/bronze/bronze_thu_tien",
    "bronze_khach_hang": "data/bronze/bronze_khach_hang",

    # SILVER
    "silver_sales": "data/silver/silver_sales",
    "silver_payments": "data/silver/silver_payments",
    "silver_customers": "data/silver/silver_customers",
    "silver_grid": "data/silver/silver_customer_month_grid",
    "silver_base": "data/silver/silver_customer_monthly_base",

    # GOLD
    "gold_v1": "data/gold/gold_customer_features_v1",
    "gold_v2": "data/gold/gold_customer_features_v2",
    "gold_v3": "data/gold/gold_customer_features_v3",

    # MODELING
    "model_v1": "data/modeling/modeling_dataset_v1",
    "model_v2": "data/modeling/modeling_dataset_v2",

    # MARTS / DASHBOARD
    "dashboard": "data/marts/risk_dashboard_table",
}

OUTPUT_DIR = "csv_preview"  # đổi tên thư mục output


def main():
    if len(sys.argv) < 2:
        print("Cách dùng: python export_any_to_csv.py <key>")
        print("Ví dụ: python export_any_to_csv.py gold_v3")
        print("Các key hợp lệ:")
        for k in DATA_MAP:
            print("-", k)
        return

    key = sys.argv[1]

    if key not in DATA_MAP:
        print(f"Key không tồn tại: {key}")
        print("Các key hợp lệ:")
        for k in DATA_MAP:
            print("-", k)
        return

    path = DATA_MAP[key]
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    df = pd.read_parquet(path)

    out_file = os.path.join(OUTPUT_DIR, f"{key}.csv")  # đổi .xlsx → .csv
    df.to_csv(out_file, index=False, encoding="utf-8-sig")  # utf-8-sig để không lỗi tiếng Việt

    print(f"Đã export: {out_file}")
    print(f"Số dòng, cột: {df.shape}")
    print("Cột dữ liệu:")
    print(df.columns.tolist())


if __name__ == "__main__":
    main()
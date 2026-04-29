import os
import pandas as pd

LANDING_DIR = "data/landing"
RAW_DIR = "data/raw"

FILE_CONFIGS = {
    "Hoa_don.xlsx": {"output": "hoa_don.parquet", "skiprows": 2},
    "Ban_hang.xlsx": {"output": "ban_hang.parquet", "skiprows": 2},
    "Thu_tien_gui.xlsx": {"output": "thu_tien_gui.parquet", "skiprows": 2},
    "Thu_tien_mat.xlsx": {"output": "thu_tien_mat.parquet", "skiprows": 2},
    "Danh_sach_khach_hang.xlsx": {"output": "khach_hang.parquet", "skiprows": 2},
    # tạm thời bỏ file công nợ khỏi pipeline chính
}

def main():
    os.makedirs(RAW_DIR, exist_ok=True)

    for excel_name, cfg in FILE_CONFIGS.items():
        in_path = os.path.join(LANDING_DIR, excel_name)
        out_path = os.path.join(RAW_DIR, cfg["output"])

        print(f"\nReading: {excel_name}")

        df = pd.read_excel(in_path, skiprows=cfg["skiprows"])

        df = df.dropna(axis=0, how="all")
        df = df.dropna(axis=1, how="all")
        df = df.reset_index(drop=True)

        # Ép toàn bộ raw về string để tránh lỗi mixed types từ Excel
        df = df.astype("string")

        print("Columns:", list(df.columns))
        print(f"Rows: {len(df)}")
        print(f"Saving: {out_path}")

        df.to_parquet(out_path, index=False)

    print("\nDONE ingestion clean.")


if __name__ == "__main__":
    main()
"""
Bronze layer cho bảng công nợ phải thu theo tuổi nợ.
Phiên bản PANDAS-ONLY do Python 3.13 chưa tương thích PySpark khi write.

[FIX v2] Cải thiện filter:
- Loại dòng "Cộng nhóm: <<Khác>>" (dòng tổng cộng, 59 tỷ giả)
- TÁCH RIÊNG: KH (khách hàng) vs NCC (nhà cung cấp)
- Loại text rác từ phần header lặp
- Chỉ giữ customer_code có format đúng (KH/CN + số)
"""
import os
import re
import shutil
import pandas as pd

RAW_PATH = "data/raw/phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"
OUT_DIR = "data/bronze/bronze_cong_no"
OUT_PATH = os.path.join(OUT_DIR, "part-00000.snappy.parquet")
SUCCESS_FLAG = os.path.join(OUT_DIR, "_SUCCESS")

COLUMN_MAP = {
    "CÔNG TY TNHH VẬT LIỆU XÂY DỰNG PHƯƠNG BẮC": "customer_code",
    "Unnamed: 1": "customer_name",
    "Unnamed: 3": "address",
    "Unnamed: 5": "total_debt",
    "Unnamed: 7": "no_due_date_debt",
    "Unnamed: 8": "before_due_0_30",
    "Unnamed: 9": "before_due_31_60",
    "Unnamed: 10": "before_due_61_90",
    "Unnamed: 11": "before_due_91_120",
    "Unnamed: 12": "before_due_over_120",
    "Unnamed: 13": "before_due_total",
    "Unnamed: 15": "overdue_1_30",
    "Unnamed: 16": "overdue_31_60",
    "Unnamed: 17": "overdue_61_90",
    "Unnamed: 18": "overdue_91_120",
    "Unnamed: 19": "overdue_over_120",
    "Unnamed: 20": "overdue_total",
}

NUMERIC_COLS = [
    "total_debt", "no_due_date_debt",
    "before_due_0_30", "before_due_31_60", "before_due_61_90",
    "before_due_91_120", "before_due_over_120", "before_due_total",
    "overdue_1_30", "overdue_31_60", "overdue_61_90",
    "overdue_91_120", "overdue_over_120", "overdue_total",
]

# Pattern cho mã hợp lệ: KH + 5-6 số, hoặc NCC + số, hoặc CN + số
VALID_CODE_PATTERN = re.compile(r"^(KH|NCC|CN)\d+$", re.IGNORECASE)


def main():
    print(f"[INFO] Reading {RAW_PATH}")
    df = pd.read_parquet(RAW_PATH)

    df = df.iloc[9:].reset_index(drop=True)
    df = df.rename(columns=COLUMN_MAP)
    df = df[list(COLUMN_MAP.values())]

    # Filter ban đầu
    df = df[df["customer_code"].notna()].copy()
    df["customer_code"] = df["customer_code"].astype(str).str.strip()
    df = df[df["customer_code"] != ""]

    n_before = len(df)
    print(f"[INFO] Rows after basic filter: {n_before}")

    # ==== FILTER NGHIÊM NGẶT: Chỉ giữ mã có format đúng ====
    valid_mask = df["customer_code"].apply(lambda x: bool(VALID_CODE_PATTERN.match(x)))
    n_invalid = (~valid_mask).sum()
    print(f"[INFO] Loại {n_invalid} dòng có mã không hợp lệ:")
    print(df.loc[~valid_mask, "customer_code"].head(15).tolist())
    df = df[valid_mask].copy()

    # ==== TÁCH LOẠI: KH vs NCC ====
    df["entity_type"] = df["customer_code"].apply(
        lambda x: "customer" if x.upper().startswith("KH") else "supplier"
    )

    # Cast numeric
    for col in NUMERIC_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype("float64")

    df["customer_name"] = df["customer_name"].astype(str).str.strip()
    df["address"] = df["address"].astype(str).str.strip()
    df["customer_name_std"] = (
        df["customer_name"]
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .str.upper()
    )
    df = df[df["customer_name_std"].notna()]
    df = df[df["customer_name_std"] != ""]
    df = df[df["customer_name_std"] != "NAN"]

    df["snapshot_date"] = pd.Timestamp("2025-12-31").date()

    df = df[[
        "customer_code", "customer_name", "customer_name_std", "address",
        "entity_type", "snapshot_date",
        "total_debt", "no_due_date_debt",
        "before_due_0_30", "before_due_31_60", "before_due_61_90",
        "before_due_91_120", "before_due_over_120", "before_due_total",
        "overdue_1_30", "overdue_31_60", "overdue_61_90",
        "overdue_91_120", "overdue_over_120", "overdue_total",
    ]]

    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_DIR, exist_ok=True)
    df.to_parquet(OUT_PATH, engine="pyarrow", compression="snappy", index=False)
    open(SUCCESS_FLAG, "w").close()

    # ==== Báo cáo phân loại ====
    print()
    print("=" * 60)
    print(f"[OK] Saved to {OUT_DIR}")
    print(f"[OK] Total rows after cleaning: {len(df)}")
    print()
    print("PHÂN LOẠI ENTITY")
    print("-" * 60)
    summary = df.groupby("entity_type").agg(
        so_dong=("customer_code", "count"),
        tong_no=("total_debt", "sum")
    )
    print(summary.to_string())

    print()
    print("CHỈ TÍNH KHÁCH HÀNG (entity_type='customer')")
    print("-" * 60)
    customers = df[df["entity_type"] == "customer"]
    print(f"Số KH: {len(customers)}")
    print(f"Tổng nợ KH: {customers['total_debt'].sum():,.0f} VND")
    print(f"Tổng overdue KH: {customers['overdue_total'].sum():,.0f} VND")
    print(f"Tổng before_due KH: {customers['before_due_total'].sum():,.0f} VND")
    print(f"Tổng no_due_date KH: {customers['no_due_date_debt'].sum():,.0f} VND")

    print()
    print("TOP 5 KH NỢ CAO NHẤT")
    print("-" * 60)
    top5 = customers.nlargest(5, "total_debt")[["customer_code", "customer_name", "total_debt"]]
    print(top5.to_string(index=False))


if __name__ == "__main__":
    main()
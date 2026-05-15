"""
Bronze layer cho bảng công nợ phải thu theo tuổi nợ.
Phiên bản PANDAS-ONLY do Python 3.13 chưa tương thích PySpark khi write.

[FIX v2] Cải thiện filter:
- Loại dòng "Cộng nhóm: <<Khác>>" (dòng tổng cộng, 59 tỷ giả)
- TÁCH RIÊNG: KH (khách hàng) vs NCC (nhà cung cấp)
- Loại text rác từ phần header lặp
- Chỉ giữ customer_code có format đúng (KH/CN + số)

[FIX v3] Multi-tenant support:
- Thêm --company-id để đọc/ghi theo tenant path
- COLUMN_MAP bỏ hardcode tên công ty: cột đầu tiên rename theo df.columns[0] tại runtime
"""
import argparse
import os
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

LEGACY_RAW_PATH = "data/raw/phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"
LEGACY_OUT_DIR = "data/bronze/bronze_cong_no"

# Cột đầu tiên trong MISA export là tên công ty — khác nhau mỗi tenant, xử lý tại runtime
COLUMN_MAP = {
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


def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_RAW_PATH, LEGACY_OUT_DIR
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_raw_dir
        return (
            str(get_raw_dir(company_id) / "phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"),
            str(get_bronze_dir(company_id) / "bronze_cong_no"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "raw" / "phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"),
            str(base / "bronze" / "bronze_cong_no"),
        )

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
    parser = argparse.ArgumentParser(description="Bronze layer: cong_no")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    raw_path, out_dir = _resolve_paths(company_id)
    out_path = os.path.join(out_dir, "part-00000.snappy.parquet")
    success_flag = os.path.join(out_dir, "_SUCCESS")

    if company_id:
        print(f"[bronze_cong_no] company_id={company_id}")
    else:
        print("[bronze_cong_no] No company_id — using legacy global paths")
    print(f"[bronze_cong_no] raw={raw_path}")
    print(f"[bronze_cong_no] out={out_dir}")

    if not Path(raw_path).exists():
        print(
            f"ERROR: phan_tich_cong_no...parquet không tồn tại: {raw_path}\n"
            f"Hãy upload file và chạy excel_to_raw.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[INFO] Reading {raw_path}")
    df = pd.read_parquet(raw_path)

    df = df.iloc[9:].reset_index(drop=True)
    # Cột đầu tiên là tên công ty (khác nhau mỗi tenant) — rename theo position
    df = df.rename(columns={df.columns[0]: "customer_code"})
    df = df.rename(columns=COLUMN_MAP)
    df = df[["customer_code"] + list(COLUMN_MAP.values())]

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

    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="snappy", index=False)
    open(success_flag, "w").close()

    # ==== Báo cáo phân loại ====
    print()
    print("=" * 60)
    print(f"[OK] Saved to {out_dir}")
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
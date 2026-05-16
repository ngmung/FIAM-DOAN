"""
Gold layer: AGING FEATURES
Phiên bản PANDAS-ONLY do Python 3.13 chưa tương thích PySpark khi write.

Tính các features về tuổi nợ và hành vi thanh toán để bổ sung cho ML model.

Nguồn input (per-tenant khi dùng --company-id):
- bronze_cong_no   (snapshot công nợ chính thức từ kế toán)
- bronze_thu_tien  (lịch sử thanh toán, để tính days_since_last_payment)
- bronze_ban_hang  (lịch sử bán hàng, để tính revenue trung bình)

Output: gold_aging_features
Schema:
- customer_code, customer_name, customer_name_std, snapshot_date
- aging_total_debt              (số dư nợ chính thức từ kế toán)
- aging_days_since_last_payment (KH đã bao lâu chưa thanh toán)
- aging_days_since_last_invoice (KH đã bao lâu không phát sinh hóa đơn)
- aging_lifetime_payment_ratio  (tỷ lệ thu hồi cả kỳ = total_payment / total_sales)
- aging_debt_to_revenue_ratio   (debt / monthly_avg_revenue, ~ số tháng nợ)
- aging_risk_score              (0-1, weighted combine)
- aging_risk_band               (LOW / MEDIUM / HIGH)
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LEGACY_CONG_NO_PATH = "data/bronze/bronze_cong_no"
LEGACY_THU_TIEN_PATH = "data/bronze/bronze_thu_tien"
LEGACY_BAN_HANG_PATH = "data/bronze/bronze_ban_hang"
LEGACY_OUT_DIR = "data/gold/gold_aging_features"


def _resolve_paths(company_id: str | None) -> tuple[str, str, str, str]:
    if not company_id:
        return LEGACY_CONG_NO_PATH, LEGACY_THU_TIEN_PATH, LEGACY_BAN_HANG_PATH, LEGACY_OUT_DIR
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_gold_dir
        bronze = get_bronze_dir(company_id)
        return (
            str(bronze / "bronze_cong_no"),
            str(bronze / "bronze_thu_tien"),
            str(bronze / "bronze_ban_hang"),
            str(get_gold_dir(company_id) / "gold_aging_features"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "bronze" / "bronze_cong_no"),
            str(base / "bronze" / "bronze_thu_tien"),
            str(base / "bronze" / "bronze_ban_hang"),
            str(base / "gold" / "gold_aging_features"),
        )


def main():
    parser = argparse.ArgumentParser(description="Gold layer: aging features")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    cong_no_path, thu_tien_path, ban_hang_path, out_dir = _resolve_paths(company_id)
    out_path = os.path.join(out_dir, "part-00000.snappy.parquet")
    success_flag = os.path.join(out_dir, "_SUCCESS")

    # Snapshot date: ngày chạy script — dùng để tính days_since_last_payment/invoice
    snapshot_date = pd.Timestamp.today().normalize()

    if company_id:
        print(f"[gold_aging_features] company_id={company_id}")
    else:
        print("[gold_aging_features] No company_id — using legacy global paths")
    print(f"[gold_aging_features] cong_no ={cong_no_path}")
    print(f"[gold_aging_features] thu_tien={thu_tien_path}")
    print(f"[gold_aging_features] ban_hang={ban_hang_path}")
    print(f"[gold_aging_features] out     ={out_dir}")
    print(f"[gold_aging_features] snapshot={snapshot_date.date()}")

    for path, label, prereq in [
        (cong_no_path,  "bronze_cong_no",  "bronze_cong_no.py"),
        (thu_tien_path, "bronze_thu_tien", "bronze_thu_tien.py"),
        (ban_hang_path, "bronze_ban_hang", "bronze_ban_hang.py"),
    ]:
        if not Path(path).exists():
            print(
                f"ERROR: {label} không tồn tại: {path}\n"
                f"Hãy chạy {prereq} --company-id {company_id or ''} trước.",
                file=sys.stderr,
            )
            sys.exit(1)

    print("=" * 60)
    print("GOLD: AGING FEATURES")
    print("=" * 60)

    # ===== 1) Đọc 3 nguồn =====
    print("\n[1] Reading bronze tables...")
    cong_no = pd.read_parquet(cong_no_path)
    thu_tien = pd.read_parquet(thu_tien_path)
    ban_hang = pd.read_parquet(ban_hang_path)

    # Chỉ lấy customer (loại supplier)
    cong_no = cong_no[cong_no["entity_type"] == "customer"].copy()
    print(f"    cong_no (customers only): {len(cong_no)} rows")
    print(f"    thu_tien:                 {len(thu_tien)} rows")
    print(f"    ban_hang:                 {len(ban_hang)} rows")

    # ===== 2) Tính features từ thu_tien =====
    print("\n[2] Computing payment features...")
    thu_tien["payment_date"] = pd.to_datetime(thu_tien["payment_date"])

    payment_agg = thu_tien.groupby("customer_name_std").agg(
        last_payment_date=("payment_date", "max"),
        total_payment=("payment_amount", "sum"),
        payment_count=("payment_amount", "count"),
    ).reset_index()

    # Days since last payment
    payment_agg["aging_days_since_last_payment"] = (
        snapshot_date - payment_agg["last_payment_date"]
    ).dt.days

    # ===== 3) Tính features từ ban_hang =====
    print("[3] Computing sales features...")
    ban_hang["sale_date"] = pd.to_datetime(ban_hang["sale_date"])

    sales_agg = ban_hang.groupby("customer_name_std").agg(
        last_invoice_date=("sale_date", "max"),
        first_sale_date=("sale_date", "min"),
        total_sales=("sale_amount", "sum"),
        sales_count=("sale_amount", "count"),
        active_months=("month", "nunique"),
    ).reset_index()

    sales_agg["aging_days_since_last_invoice"] = (
        snapshot_date - sales_agg["last_invoice_date"]
    ).dt.days

    # Doanh thu trung bình tháng (chỉ tính những tháng có hoạt động)
    sales_agg["monthly_avg_revenue"] = (
        sales_agg["total_sales"] / sales_agg["active_months"].clip(lower=1)
    )

    # ===== 4) Join 3 bảng =====
    print("[4] Joining tables...")
    df = cong_no[[
        "customer_code", "customer_name", "customer_name_std",
        "snapshot_date", "total_debt"
    ]].rename(columns={"total_debt": "aging_total_debt"})

    df = df.merge(payment_agg, on="customer_name_std", how="left")
    df = df.merge(sales_agg, on="customer_name_std", how="left")

    # ===== 5) Fill NA cho KH không có lịch sử thanh toán/bán hàng =====
    # KH có nợ nhưng không có payment → set days_since = giá trị lớn (rủi ro cao)
    BIG_DAYS = 9999
    df["aging_days_since_last_payment"] = df["aging_days_since_last_payment"].fillna(BIG_DAYS).astype(int)
    df["aging_days_since_last_invoice"] = df["aging_days_since_last_invoice"].fillna(BIG_DAYS).astype(int)
    df["total_payment"] = df["total_payment"].fillna(0.0)
    df["total_sales"] = df["total_sales"].fillna(0.0)
    df["payment_count"] = df["payment_count"].fillna(0).astype(int)
    df["sales_count"] = df["sales_count"].fillna(0).astype(int)
    df["active_months"] = df["active_months"].fillna(0).astype(int)
    df["monthly_avg_revenue"] = df["monthly_avg_revenue"].fillna(0.0)

    # ===== 6) Composite features =====
    print("[5] Computing composite features...")

    # Lifetime payment ratio = total_payment / total_sales (cap [0, 1.5])
    df["aging_lifetime_payment_ratio"] = np.where(
        df["total_sales"] > 0,
        (df["total_payment"] / df["total_sales"]).clip(0, 1.5),
        0.0
    )

    # Debt to revenue ratio = nợ tương đương bao nhiêu tháng doanh thu
    # Fallback 0.0 khi không có dữ liệu bán hàng — sig_dtr sẽ dùng debt_rank thay thế.
    df["aging_debt_to_revenue_ratio"] = np.where(
        df["monthly_avg_revenue"] > 0,
        (df["aging_total_debt"] / df["monthly_avg_revenue"]).clip(0, 36),
        0.0,
    )

    # ===== 7) Aging risk score (0-1) =====
    # Công thức weighted: 4 tín hiệu rủi ro
    # - days_since_last_payment (thời gian trễ hạn): 35%
    # - debt_to_revenue (mức độ tập trung nợ):       30%
    # - lifetime_payment_ratio nghịch (tỷ lệ thu):  20%
    # - days_since_last_invoice (KH không hoạt động):15%
    #
    # Khi không có dữ liệu join (BIG_DAYS / no sales), dùng giá trị trung lập (0.5)
    # thay vì giá trị cực đại — "không biết" ≠ "chắc chắn xấu".
    # Tín hiệu phân biệt duy nhất còn lại: hạng nợ tương đối trong portfolio.

    has_payment = df["aging_days_since_last_payment"] < BIG_DAYS
    has_invoice  = df["aging_days_since_last_invoice"] < BIG_DAYS
    has_sales    = df["monthly_avg_revenue"] > 0

    # 1) days_since_last_payment: 0 ngày → 0, 180 ngày → 1.  Neutral=0.5 khi không có dữ liệu.
    sig_dslp = np.where(
        has_payment,
        (df["aging_days_since_last_payment"] / 180).clip(0, 1),
        0.5,
    )

    # 2) debt_to_revenue_ratio khi có dữ liệu sales.
    #    Khi không có: dùng hạng nợ trong portfolio (0=nhỏ nhất, 1=lớn nhất).
    debt_rank = df["aging_total_debt"].rank(pct=True).where(df["aging_total_debt"] > 0, 0.0)
    sig_dtr = np.where(
        has_sales,
        (df["aging_debt_to_revenue_ratio"] / 6).clip(0, 1),
        debt_rank,
    )

    # 3) lifetime_payment_ratio: 1 → 0 (tốt), 0 → 1 (rủi ro).  Neutral=0.5 khi không có.
    sig_lpr = np.where(
        has_sales,
        (1 - df["aging_lifetime_payment_ratio"].clip(0, 1)).clip(0, 1),
        0.5,
    )

    # 4) days_since_last_invoice: 0 → 0, 180 ngày → 1.  Neutral=0.5 khi không có.
    sig_dsli = np.where(
        has_invoice,
        (df["aging_days_since_last_invoice"] / 180).clip(0, 1),
        0.5,
    )

    df["aging_risk_score"] = (
        0.35 * sig_dslp +
        0.30 * sig_dtr +
        0.20 * sig_lpr +
        0.15 * sig_dsli
    ).clip(0, 1).round(4)

    # KH có total_debt = 0 → risk = 0 (không nợ thì không rủi ro)
    df.loc[df["aging_total_debt"] == 0, "aging_risk_score"] = 0.0

    # Risk band
    df["aging_risk_band"] = pd.cut(
        df["aging_risk_score"],
        bins=[-0.01, 0.3, 0.6, 1.01],
        labels=["LOW", "MEDIUM", "HIGH"]
    ).astype(str)

    # ===== 8) Sắp xếp output =====
    df = df[[
        "customer_code", "customer_name", "customer_name_std", "snapshot_date",
        "aging_total_debt",
        "aging_days_since_last_payment",
        "aging_days_since_last_invoice",
        "aging_lifetime_payment_ratio",
        "aging_debt_to_revenue_ratio",
        "aging_risk_score",
        "aging_risk_band",
        # Supporting columns (có thể hữu ích cho dashboard):
        "total_sales", "total_payment", "payment_count", "sales_count",
        "active_months", "monthly_avg_revenue",
        "last_payment_date", "last_invoice_date",
    ]].sort_values("aging_risk_score", ascending=False).reset_index(drop=True)

    # ===== 9) Save =====
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="snappy", index=False)
    open(success_flag, "w").close()

    # ===== 10) Báo cáo =====
    print()
    print("=" * 60)
    print(f"[OK] Saved to {out_dir}")
    print(f"[OK] Total rows: {len(df)}")
    print()
    print("PHÂN BỐ RISK BAND")
    print("-" * 60)
    band_dist = df["aging_risk_band"].value_counts()
    for band, count in band_dist.items():
        pct = count / len(df) * 100
        print(f"  {band:8s}: {count:4d} KH ({pct:5.1f}%)")

    print()
    print("THỐNG KÊ AGING_RISK_SCORE")
    print("-" * 60)
    print(df["aging_risk_score"].describe().round(3).to_string())

    print()
    print("TOP 10 KH RỦI RO CAO NHẤT (theo aging_risk_score)")
    print("-" * 60)
    top10 = df.head(10)[[
        "customer_code", "customer_name",
        "aging_total_debt", "aging_days_since_last_payment",
        "aging_debt_to_revenue_ratio", "aging_risk_score", "aging_risk_band"
    ]]
    print(top10.to_string(index=False))


if __name__ == "__main__":
    main()

"""
Gold layer: AGING FEATURES
Phiên bản PANDAS-ONLY do Python 3.13 chưa tương thích PySpark khi write.

Tính các features về tuổi nợ và hành vi thanh toán để bổ sung cho ML model.

Nguồn input:
- data/bronze/bronze_cong_no   (snapshot công nợ 31/12/2025, tổng dư nợ chính thức)
- data/bronze/bronze_thu_tien  (lịch sử thanh toán, để tính days_since_last_payment)
- data/bronze/bronze_ban_hang  (lịch sử bán hàng, để tính revenue trung bình)

Output: data/gold/gold_aging_features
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
import os
import shutil
import pandas as pd
import numpy as np

CONG_NO_PATH = "data/bronze/bronze_cong_no"
THU_TIEN_PATH = "data/bronze/bronze_thu_tien"
BAN_HANG_PATH = "data/bronze/bronze_ban_hang"

OUT_DIR = "data/gold/gold_aging_features"
OUT_PATH = os.path.join(OUT_DIR, "part-00000.snappy.parquet")
SUCCESS_FLAG = os.path.join(OUT_DIR, "_SUCCESS")

# Snapshot date: ngày kết sổ công nợ
SNAPSHOT_DATE = pd.Timestamp("2025-12-31")


def main():
    print("=" * 60)
    print("GOLD: AGING FEATURES")
    print("=" * 60)

    # ===== 1) Đọc 3 nguồn =====
    print("\n[1] Reading bronze tables...")
    cong_no = pd.read_parquet(CONG_NO_PATH)
    thu_tien = pd.read_parquet(THU_TIEN_PATH)
    ban_hang = pd.read_parquet(BAN_HANG_PATH)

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
        SNAPSHOT_DATE - payment_agg["last_payment_date"]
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
        SNAPSHOT_DATE - sales_agg["last_invoice_date"]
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
    df["aging_debt_to_revenue_ratio"] = np.where(
        df["monthly_avg_revenue"] > 0,
        (df["aging_total_debt"] / df["monthly_avg_revenue"]).clip(0, 36),
        np.where(df["aging_total_debt"] > 0, 36.0, 0.0)  # KH có nợ mà không có sales = max risk
    )

    # ===== 7) Aging risk score (0-1) =====
    # Công thức weighted: 4 tín hiệu rủi ro
    # - days_since_last_payment (thời gian trễ hạn): 35%
    # - debt_to_revenue (mức độ tập trung nợ):       30%
    # - lifetime_payment_ratio nghịch (tỷ lệ thu):  20%
    # - days_since_last_invoice (KH không hoạt động):15%

    # Normalize từng signal về [0, 1]
    # 1) days_since_last_payment: 0 ngày → 0, 180 ngày → 1
    sig_dslp = (df["aging_days_since_last_payment"] / 180).clip(0, 1)

    # 2) debt_to_revenue_ratio: 0 → 0, 6 tháng → 1
    sig_dtr = (df["aging_debt_to_revenue_ratio"] / 6).clip(0, 1)

    # 3) lifetime_payment_ratio: 1 → 0 (tốt), 0 → 1 (rủi ro)
    sig_lpr = (1 - df["aging_lifetime_payment_ratio"].clip(0, 1)).clip(0, 1)

    # 4) days_since_last_invoice: 0 → 0, 180 ngày → 1
    sig_dsli = (df["aging_days_since_last_invoice"] / 180).clip(0, 1)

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
    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_DIR, exist_ok=True)
    df.to_parquet(OUT_PATH, engine="pyarrow", compression="snappy", index=False)
    open(SUCCESS_FLAG, "w").close()

    # ===== 10) Báo cáo =====
    print()
    print("=" * 60)
    print(f"[OK] Saved to {OUT_DIR}")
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
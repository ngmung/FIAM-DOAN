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
- aging_days_since_last_payment (KH đã bao lâu chưa thanh toán, tính từ reference_date)
- aging_days_since_last_invoice (KH đã bao lâu không phát sinh hóa đơn, tính từ reference_date)
- aging_days_invalid            (True nếu aging_days vượt quá dataset_range + 90)
- aging_lifetime_payment_ratio  (tỷ lệ thu hồi cả kỳ = total_payment / total_sales)
- aging_debt_to_revenue_ratio   (debt / monthly_avg_revenue, ~ số tháng nợ)
- aging_risk_score              (0-1, weighted combine — xem công thức bên dưới)
- aging_risk_band               (LOW / MEDIUM / HIGH)

FORMULA v2 (không để debt lớn = rủi ro cao tự động):
  40% payment_recency    — bao lâu chưa trả, chuẩn hóa 90 ngày
  30% unpaid_ratio       — (1 - lifetime_payment_ratio)
  20% payment_frequency  — (1 - payment_count/active_months), KH không trả đều = rủi ro
  10% debt_depth         — debt_to_revenue / 3 tháng (ít trọng số hơn v1)

reference_date = max(snapshot_date từ cong_no, max payment_date, max sale_date)
                KHÔNG dùng today() để tránh thổi phồng overdue_days.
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

    if company_id:
        print(f"[gold_aging_features] company_id={company_id}")
    else:
        print("[gold_aging_features] No company_id — using legacy global paths")
    print(f"[gold_aging_features] cong_no ={cong_no_path}")
    print(f"[gold_aging_features] thu_tien={thu_tien_path}")
    print(f"[gold_aging_features] ban_hang={ban_hang_path}")
    print(f"[gold_aging_features] out     ={out_dir}")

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

    # ===== 2) Xác định reference_date từ dữ liệu =====
    # QUAN TRỌNG: Dùng max date của dataset, KHÔNG dùng today().
    # Dùng today() làm reference_date sẽ thổi phồng overdue_days cho KH cũ,
    # khiến mọi KH không thanh toán gần đây bị gán risk = 100/100.
    thu_tien["payment_date"] = pd.to_datetime(thu_tien["payment_date"])
    ban_hang["sale_date"] = pd.to_datetime(ban_hang["sale_date"])

    max_payment_date = thu_tien["payment_date"].max()
    max_sale_date    = ban_hang["sale_date"].max()

    # snapshot_date trong cong_no = ngày chốt số liệu kế toán, đây là mốc tốt nhất
    cong_no_dates = pd.to_datetime(cong_no["snapshot_date"], errors="coerce").dropna()
    max_cong_no_date = cong_no_dates.max() if len(cong_no_dates) > 0 else pd.NaT

    candidates = [d for d in [max_payment_date, max_sale_date, max_cong_no_date] if pd.notna(d)]
    if not candidates:
        # Fallback cuối cùng nếu không có date nào hợp lệ
        reference_date = pd.Timestamp.today().normalize()
        print(f"[WARN] Không tìm được date từ dataset — dùng today={reference_date.date()} làm fallback")
    else:
        reference_date = max(candidates)
        if hasattr(reference_date, "normalize"):
            reference_date = reference_date.normalize()
        else:
            reference_date = pd.Timestamp(reference_date).normalize()

    print(f"[gold_aging_features] reference_date = {reference_date.date()} (từ dataset max, không phải today)")

    # Dataset range để sanity-check
    min_sale_date  = ban_hang["sale_date"].min()
    earliest_date  = pd.Timestamp(min_sale_date).normalize() if pd.notna(min_sale_date) else reference_date
    dataset_range_days = int((reference_date - earliest_date).days)
    max_valid_aging_days = dataset_range_days + 90

    print(f"[gold_aging_features] dataset_range = {dataset_range_days} ngày "
          f"({earliest_date.date()} → {reference_date.date()})")
    print(f"[gold_aging_features] max_valid_aging_days = {max_valid_aging_days} "
          f"(dataset_range + 90)")

    # ===== 3) Tính features từ thu_tien =====
    print("\n[2] Computing payment features...")

    payment_agg = thu_tien.groupby("customer_name_std").agg(
        last_payment_date=("payment_date", "max"),
        total_payment=("payment_amount", "sum"),
        payment_count=("payment_amount", "count"),
    ).reset_index()

    # Dùng reference_date (dataset max), KHÔNG dùng today()
    payment_agg["aging_days_since_last_payment"] = (
        reference_date - payment_agg["last_payment_date"]
    ).dt.days.clip(lower=0)  # âm = payment_date > reference_date (lỗi data) → set 0

    # ===== 4) Tính features từ ban_hang =====
    print("[3] Computing sales features...")

    sales_agg = ban_hang.groupby("customer_name_std").agg(
        last_invoice_date=("sale_date", "max"),
        first_sale_date=("sale_date", "min"),
        total_sales=("sale_amount", "sum"),
        sales_count=("sale_amount", "count"),
        active_months=("month", "nunique"),
    ).reset_index()

    sales_agg["aging_days_since_last_invoice"] = (
        reference_date - sales_agg["last_invoice_date"]
    ).dt.days.clip(lower=0)

    # Doanh thu trung bình tháng
    sales_agg["monthly_avg_revenue"] = (
        sales_agg["total_sales"] / sales_agg["active_months"].clip(lower=1)
    )

    # ===== 5) Join 3 bảng =====
    print("[4] Joining tables...")
    df = cong_no[[
        "customer_code", "customer_name", "customer_name_std",
        "snapshot_date", "total_debt"
    ]].rename(columns={"total_debt": "aging_total_debt"})

    df = df.merge(payment_agg, on="customer_name_std", how="left")
    df = df.merge(sales_agg, on="customer_name_std", how="left")

    # ===== 6) Fill NA cho KH không có lịch sử =====
    BIG_DAYS = 9999  # sentinel: chưa có lịch sử → không biết = trung lập khi tính score
    df["aging_days_since_last_payment"] = df["aging_days_since_last_payment"].fillna(BIG_DAYS).astype(int)
    df["aging_days_since_last_invoice"] = df["aging_days_since_last_invoice"].fillna(BIG_DAYS).astype(int)
    df["total_payment"] = df["total_payment"].fillna(0.0)
    df["total_sales"] = df["total_sales"].fillna(0.0)
    df["payment_count"] = df["payment_count"].fillna(0).astype(int)
    df["sales_count"] = df["sales_count"].fillna(0).astype(int)
    df["active_months"] = df["active_months"].fillna(0).astype(int)
    df["monthly_avg_revenue"] = df["monthly_avg_revenue"].fillna(0.0)

    # ===== 7) Sanity cap: invalid aging_days =====
    # Nếu aging_days > dataset_range + 90 (và không phải BIG_DAYS sentinel),
    # thì khả năng cao là lỗi dữ liệu (timestamp bị tính sai đơn vị, v.v.)
    invalid_mask = (
        (df["aging_days_since_last_payment"] > max_valid_aging_days) &
        (df["aging_days_since_last_payment"] != BIG_DAYS)
    )
    df["aging_days_invalid"] = invalid_mask

    if invalid_mask.any():
        print(f"\n[WARN] {invalid_mask.sum()} KH có aging_days_since_last_payment "
              f"vượt quá dataset_range + 90 = {max_valid_aging_days} ngày:")
        invalid_rows = df.loc[invalid_mask, [
            "customer_name", "aging_days_since_last_payment", "aging_total_debt"
        ]]
        print(invalid_rows.to_string(index=False))
        # Đánh dấu invalid và loại khỏi scoring bằng cách set = BIG_DAYS (trung lập)
        df.loc[invalid_mask, "aging_days_since_last_payment"] = BIG_DAYS

    # ===== 8) Composite features =====
    print("\n[5] Computing composite features...")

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
        0.0,
    )

    # ===== 9) Aging risk score (v2) =====
    #
    # CÔNG THỨC v2 — không để nợ lớn = rủi ro cao tự động:
    #
    # 40% payment_recency    — bao lâu chưa trả, chuẩn hóa ở 90 ngày (không 180)
    #                          Khách không trả 3 tháng = rủi ro cao
    # 30% unpaid_ratio       — (1 - lifetime_payment_ratio): tỷ lệ chưa thu hồi
    #                          Khách trả gần đủ hóa đơn → thấp rủi ro
    # 20% payment_frequency  — (1 - payment_count/active_months): tần suất thanh toán
    #                          Trả đều mỗi tháng → 0 rủi ro | Không bao giờ trả → 1
    # 10% debt_depth         — debt_to_revenue / 3 tháng (giảm từ 30% → 10%)
    #                          Nợ lớn chỉ đóng góp nhỏ, không phải yếu tố chính
    #
    # Khi không có dữ liệu join → 0.5 (trung lập, không giả định cực xấu hay cực tốt)

    has_payment = df["aging_days_since_last_payment"] < BIG_DAYS
    has_sales    = df["monthly_avg_revenue"] > 0
    has_activity = df["active_months"] > 0

    # 1) Payment recency: 0 ngày → 0, 90 ngày → 1 (ngưỡng 90 ngày = nghiêm trọng)
    sig_recency = np.where(
        has_payment,
        (df["aging_days_since_last_payment"] / 90.0).clip(0, 1),
        0.5,  # không biết → trung lập
    )

    # 2) Unpaid ratio: tỷ lệ chưa thu hồi trong toàn bộ lịch sử
    #    lifetime_payment_ratio = 1 → trả hết → sig_unpaid = 0 (tốt)
    #    lifetime_payment_ratio = 0 → chưa trả gì → sig_unpaid = 1 (xấu)
    sig_unpaid = np.where(
        has_sales,
        (1.0 - df["aging_lifetime_payment_ratio"].clip(0, 1)).clip(0, 1),
        0.5,
    )

    # 3) Payment frequency: trả bao lâu một lần trong các tháng có hoạt động
    #    payment_freq = payment_count / active_months (≥1 = tốt, 0 = chưa bao giờ trả)
    payment_freq = np.where(
        has_activity,
        (df["payment_count"] / df["active_months"].clip(lower=1)).clip(0, 1),
        0.0,
    )
    sig_frequency = np.where(
        has_activity,
        1.0 - payment_freq,  # 0 = trả đều mỗi tháng, 1 = không bao giờ trả
        0.5,
    )

    # 4) Debt depth: nợ tương đương bao nhiêu tháng, chuẩn hóa ở 3 tháng
    #    (giảm ngưỡng từ 6 → 3 tháng và trọng số từ 30% → 10%)
    debt_rank = df["aging_total_debt"].rank(pct=True).where(df["aging_total_debt"] > 0, 0.0)
    sig_debt = np.where(
        has_sales,
        (df["aging_debt_to_revenue_ratio"] / 3.0).clip(0, 1),
        debt_rank * 0.5,  # không có sales → dùng hạng nợ nhưng giảm một nửa
    )

    df["aging_risk_score"] = (
        0.40 * sig_recency +
        0.30 * sig_unpaid +
        0.20 * sig_frequency +
        0.10 * sig_debt
    ).clip(0, 1).round(4)

    # KH không nợ → không rủi ro
    df.loc[df["aging_total_debt"] == 0, "aging_risk_score"] = 0.0

    # Risk band
    df["aging_risk_band"] = pd.cut(
        df["aging_risk_score"],
        bins=[-0.01, 0.3, 0.6, 1.01],
        labels=["LOW", "MEDIUM", "HIGH"]
    ).astype(str)

    # ===== 10) Sắp xếp output =====
    df = df[[
        "customer_code", "customer_name", "customer_name_std", "snapshot_date",
        "aging_total_debt",
        "aging_days_since_last_payment",
        "aging_days_since_last_invoice",
        "aging_days_invalid",
        "aging_lifetime_payment_ratio",
        "aging_debt_to_revenue_ratio",
        "aging_risk_score",
        "aging_risk_band",
        # Supporting columns:
        "total_sales", "total_payment", "payment_count", "sales_count",
        "active_months", "monthly_avg_revenue",
        "last_payment_date", "last_invoice_date",
    ]].sort_values("aging_risk_score", ascending=False).reset_index(drop=True)

    # ===== 11) Save =====
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="snappy", index=False)
    open(success_flag, "w").close()

    # ===== 12) Báo cáo =====
    print()
    print("=" * 60)
    print(f"[OK] Saved to {out_dir}")
    print(f"[OK] Total rows: {len(df)}")
    print(f"[OK] reference_date used: {reference_date.date()}")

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

    print()
    print("DEBUG — MẪU 20 KH (tên, due_date proxy, reference_date, overdue_days, unpaid, score)")
    print("-" * 60)
    debug_cols = {
        "customer_name": "Tên KH",
        "last_payment_date": "last_payment_date",
        "aging_days_since_last_payment": "overdue_days",
        "aging_total_debt": "unpaid_amount",
        "aging_risk_score": "risk_score",
    }
    debug_df = df.head(20)[list(debug_cols.keys())].rename(columns=debug_cols).copy()
    debug_df.insert(2, "reference_date", str(reference_date.date()))
    print(debug_df.to_string(index=False))

    if invalid_mask.any():
        print()
        print(f"[WARN] {invalid_mask.sum()} KH bị đánh dấu aging_days_invalid=True "
              f"và loại khỏi risk scoring (aging_days_since_last_payment đặt về {BIG_DAYS})")


if __name__ == "__main__":
    main()

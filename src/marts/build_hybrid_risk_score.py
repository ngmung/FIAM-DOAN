"""
Marts layer: HYBRID RISK SCORE (v3 - multi-tenant aware)
Phiên bản PANDAS-ONLY do Python 3.13 chưa tương thích PySpark khi write.

[CHANGES v3]
- Thêm copy sang path multi-tenant để app/utils.py đọc được

[CHANGES v4]
- Thêm --company-id để tenantize đường dẫn input/output
- Không company_id: giữ nguyên legacy behavior (ghi data/marts + copy sang company_1_phuong_bac)
"""
import argparse
import os
import json
import shutil
import sys
from pathlib import Path

import pandas as pd
import numpy as np
import joblib

# ===== Config =====
ML_WEIGHT = 0.2
AGING_WEIGHT = 0.8
NO_DEBT_DAMPING = 0.3

# Legacy paths (no --company-id)
LEGACY_GOLD_FEATURES_PATH = "data/gold/gold_customer_features_v3"
LEGACY_AGING_PATH = "data/gold/gold_aging_features"
LEGACY_OUT_DIR = "data/marts"
LEGACY_MULTITENANT_DIR = "data/companies/company_1_phuong_bac/marts"

# Model paths — shared across all tenants (không phải per-tenant)
MODEL_PATH = "models/low_collection_model_v2.pkl"
META_PATH = "models/low_collection_model_v2_meta.json"


def _resolve_paths(company_id: str | None) -> tuple[str, str, str]:
    if not company_id:
        return LEGACY_GOLD_FEATURES_PATH, LEGACY_AGING_PATH, LEGACY_OUT_DIR
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_gold_dir, get_marts_dir
        gold = get_gold_dir(company_id)
        return (
            str(gold / "gold_customer_features_v3"),
            str(gold / "gold_aging_features"),
            str(get_marts_dir(company_id)),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "gold" / "gold_customer_features_v3"),
            str(base / "gold" / "gold_aging_features"),
            str(base / "marts"),
        )


def main():
    parser = argparse.ArgumentParser(description="Marts: hybrid risk score")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    gold_path, aging_path, out_dir = _resolve_paths(company_id)
    out_csv = os.path.join(out_dir, "risk_dashboard_table_v2.csv")
    out_parquet_dir = os.path.join(out_dir, "risk_dashboard_table_v2")
    out_parquet = os.path.join(out_parquet_dir, "part-00000.snappy.parquet")

    if company_id:
        print(f"[build_hybrid_risk_score] company_id={company_id}")
    else:
        print("[build_hybrid_risk_score] No company_id — using legacy global paths")
    print(f"[build_hybrid_risk_score] gold_v3 ={gold_path}")
    print(f"[build_hybrid_risk_score] aging   ={aging_path}")
    print(f"[build_hybrid_risk_score] out     ={out_dir}")

    for path, label, prereq in [
        (gold_path,  "gold_customer_features_v3", "gold_customer_features_v3.py"),
        (aging_path, "gold_aging_features",        "gold_aging_features.py"),
    ]:
        if not Path(path).exists():
            print(
                f"ERROR: {label} không tồn tại: {path}\n"
                f"Hãy chạy {prereq} --company-id {company_id or ''} trước.",
                file=sys.stderr,
            )
            sys.exit(1)

    print("=" * 60)
    print("MARTS: HYBRID RISK SCORE")
    print("=" * 60)

    # ===== 1) Load model + meta =====
    print("\n[1] Loading ML model...")
    model = joblib.load(MODEL_PATH)
    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)
    feature_cols = meta["feature_cols"]
    ml_auc = meta.get("roc_auc", None)
    print(f"    Model: {meta['model_name']}")
    print(f"    Test AUC: {ml_auc}")
    if ml_auc is not None and ml_auc < 0.6:
        print(f"    ⚠️  AUC = {ml_auc:.3f} < 0.6 → ML weight giảm xuống {ML_WEIGHT}")

    # ===== 2) ML score =====
    print("\n[2] Computing ML scores...")
    gold = pd.read_parquet(gold_path)
    gold["snapshot_date"] = pd.to_datetime(gold["snapshot_date"], errors="coerce")
    gold_latest = gold.sort_values("snapshot_date").groupby("customer_name_std").tail(1).copy()

    for c in feature_cols:
        gold_latest[c] = pd.to_numeric(gold_latest[c], errors="coerce").fillna(0.0)

    X = gold_latest[feature_cols]
    ml_probs = model.predict_proba(X)[:, 1]
    gold_latest["ml_risk_score"] = ml_probs.round(4)

    ml_df = gold_latest[[
        "customer_name_std", "customer_name", "month", "snapshot_date",
        "ml_risk_score"
    ]].rename(columns={"customer_name": "customer_name_from_panel"})
    print(f"    ML scores: {len(ml_df)} customers")

    # ===== 3) Aging =====
    print("\n[3] Loading aging features...")
    aging = pd.read_parquet(aging_path)
    print(f"    Aging features: {len(aging)} customers")

    aging_df = aging[[
        "customer_code", "customer_name", "customer_name_std",
        "aging_total_debt",
        "aging_days_since_last_payment",
        "aging_days_since_last_invoice",
        "aging_lifetime_payment_ratio",
        "aging_debt_to_revenue_ratio",
        "aging_risk_score",
        "aging_risk_band",
        "monthly_avg_revenue",
        "last_payment_date",
        "last_invoice_date",
    ]].rename(columns={"customer_name": "customer_name_from_aging"})

    # ===== 4) Outer join =====
    print("\n[4] Joining ML + Aging...")
    df = aging_df.merge(ml_df, on="customer_name_std", how="outer")

    df["customer_name"] = df["customer_name_from_aging"].fillna(
        df["customer_name_from_panel"]
    )
    df = df.drop(columns=["customer_name_from_aging", "customer_name_from_panel"])

    has_ml = df["ml_risk_score"].notna().sum()
    has_aging = df["aging_risk_score"].notna().sum()
    has_both = (df["ml_risk_score"].notna() & df["aging_risk_score"].notna()).sum()
    only_ml = (df["ml_risk_score"].notna() & df["aging_risk_score"].isna()).sum()
    only_aging = (df["ml_risk_score"].isna() & df["aging_risk_score"].notna()).sum()
    print(f"    Total: {len(df)} | Cả 2: {has_both} | Chỉ ML: {only_ml} | Chỉ Aging: {only_aging}")

    # ===== 5) Hybrid score =====
    print("\n[5] Computing hybrid score...")
    df["ml_score_filled"] = df["ml_risk_score"].fillna(0)
    df["aging_score_filled"] = df["aging_risk_score"].fillna(0)

    df["final_risk_score"] = np.where(
        df["ml_risk_score"].notna() & df["aging_risk_score"].notna(),
        ML_WEIGHT * df["ml_score_filled"] + AGING_WEIGHT * df["aging_score_filled"],
        np.where(
            df["aging_risk_score"].notna(),
            df["aging_score_filled"],
            df["ml_score_filled"]
        )
    )

    has_real_debt = (df["aging_total_debt"].fillna(0) > 0)
    df["final_risk_score"] = np.where(
        has_real_debt,
        df["final_risk_score"],
        df["final_risk_score"] * NO_DEBT_DAMPING
    ).round(4)

    df["final_risk_band"] = pd.cut(
        df["final_risk_score"],
        bins=[-0.01, 0.3, 0.6, 1.01],
        labels=["LOW", "MEDIUM", "HIGH"]
    ).astype(str)

    # ===== 6) risk_source =====
    def explain_risk(row):
        reasons = []
        debt = row.get("aging_total_debt") or 0

        if pd.notna(row.get("aging_risk_score")) and row["aging_risk_score"] >= 0.5:
            dslp = row.get("aging_days_since_last_payment")
            if pd.notna(dslp) and dslp >= 90:
                if dslp >= 9000:
                    reasons.append("Chưa từng thanh toán")
                else:
                    reasons.append(f"Đã {int(dslp)} ngày không thanh toán")

            dtr = row.get("aging_debt_to_revenue_ratio")
            if pd.notna(dtr) and dtr >= 6:
                reasons.append(f"Nợ ~{dtr:.0f} tháng doanh thu")

            lpr = row.get("aging_lifetime_payment_ratio")
            if pd.notna(lpr) and lpr < 0.3 and debt > 0:
                reasons.append(f"Tỷ lệ thu hồi thấp ({lpr:.0%})")

        ml = row.get("ml_risk_score")
        if pd.notna(ml) and ml >= 0.6:
            reasons.append(f"ML dự báo thu hồi thấp ({ml:.2f})")

        if not reasons:
            if debt == 0:
                return "Không có nợ"
            return "Bình thường"

        return " | ".join(reasons)

    df["risk_source"] = df.apply(explain_risk, axis=1)

    # ===== 7) suggested_action =====
    def suggest_action(row):
        score = row["final_risk_score"]
        debt = row.get("aging_total_debt") or 0
        if debt == 0:
            return "—"
        if score >= 0.7:
            return "P1 - Liên hệ ngay, gửi công văn nhắc nợ"
        elif score >= 0.5:
            return "P2 - Theo dõi sát, gọi điện trong 7 ngày"
        elif score >= 0.3:
            return "P3 - Giám sát định kỳ"
        else:
            return "P4 - Bình thường"

    df["suggested_action"] = df.apply(suggest_action, axis=1)

    # ===== 8) Output columns =====
    df = df.sort_values("final_risk_score", ascending=False).reset_index(drop=True)

    output_cols = [
        "customer_code", "customer_name_std", "customer_name",
        "snapshot_date", "month",
        "aging_total_debt",
        "aging_days_since_last_payment",
        "aging_days_since_last_invoice",
        "aging_lifetime_payment_ratio",
        "aging_debt_to_revenue_ratio",
        "monthly_avg_revenue",
        "last_payment_date",
        "last_invoice_date",
        "ml_risk_score",
        "aging_risk_score",
        "final_risk_score",
        "aging_risk_band",
        "final_risk_band",
        "risk_source",
        "suggested_action",
    ]
    df = df[[c for c in output_cols if c in df.columns]]

    # ===== 9) Save =====
    print("\n[6] Saving to mart path...")
    os.makedirs(out_dir, exist_ok=True)
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    if os.path.exists(out_parquet_dir):
        shutil.rmtree(out_parquet_dir)
    os.makedirs(out_parquet_dir, exist_ok=True)
    df.to_parquet(out_parquet, engine="pyarrow", compression="snappy", index=False)
    print(f"    [OK] {out_csv}")
    print(f"    [OK] {out_parquet_dir}")

    # ===== 10) Legacy copy (chỉ khi không có company_id) =====
    if not company_id:
        print("\n[7] Copying to legacy multi-tenant path (company_1_phuong_bac)...")
        multitenant_csv = os.path.join(LEGACY_MULTITENANT_DIR, "risk_dashboard_table_v2.csv")
        multitenant_parquet_dir = os.path.join(LEGACY_MULTITENANT_DIR, "risk_dashboard_table_v2")
        os.makedirs(LEGACY_MULTITENANT_DIR, exist_ok=True)
        shutil.copy2(out_csv, multitenant_csv)
        if os.path.exists(multitenant_parquet_dir):
            shutil.rmtree(multitenant_parquet_dir)
        shutil.copytree(out_parquet_dir, multitenant_parquet_dir)
        print(f"    [OK] {multitenant_csv}")
        print(f"    [OK] {multitenant_parquet_dir}")

    # ===== 11) Báo cáo =====
    print()
    print("=" * 60)
    print(f"[OK] Total rows: {len(df)}")

    print()
    print("PHÂN BỐ FINAL_RISK_BAND")
    print("-" * 60)
    band_dist = df["final_risk_band"].value_counts()
    for band in ["HIGH", "MEDIUM", "LOW"]:
        count = band_dist.get(band, 0)
        pct = count / len(df) * 100 if len(df) > 0 else 0
        print(f"  {band:8s}: {count:4d} KH ({pct:5.1f}%)")

    print()
    print("PHÂN LOẠI THEO TÌNH TRẠNG NỢ")
    print("-" * 60)
    df_with_debt = df[df["aging_total_debt"].fillna(0) > 0]
    df_no_debt = df[df["aging_total_debt"].fillna(0) == 0]
    print(f"  Có nợ:    {len(df_with_debt):4d} KH | Tổng nợ: {df_with_debt['aging_total_debt'].sum():>20,.0f} VND")
    print(f"  Không nợ: {len(df_no_debt):4d} KH")


if __name__ == "__main__":
    main()

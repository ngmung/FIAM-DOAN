"""
Export mart CSV cho Dashboard API (multi-tenant) từ pipeline invoices mô phỏng.

Input (project-level):
- data/silver/silver_invoices_monthly
- data/gold/gold_features_invoices
- models/risk_model_best.pkl (optional, nếu có sẽ tính risk_probability/risk_score_100)
- data/raw/customers.parquet (optional, để lấy customer_name/industry/region/tier)

Output (tenant-level):
- data/companies/<company_folder>/marts/risk_dashboard_table_v2.csv

Chạy:
  python src/marts/export_tenant_mart_from_invoices.py --company-id PB2025
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Ensure imports work from repo root
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from app.company_paths import get_company_path, get_project_root


SILVER_PATH = Path("data/silver/silver_invoices_monthly")
GOLD_PATH = Path("data/gold/gold_features_invoices")
CUSTOMERS_PATH = Path("data/raw/customers.parquet")
MODEL_PATH = Path("models/risk_model_best.pkl")
META_PATH = Path("models/risk_model_meta.json")


def _safe_float(x, default: float = 0.0) -> float:
    try:
        if x is None:
            return default
        v = float(x)
        if np.isnan(v) or np.isinf(v):
            return default
        return v
    except Exception:
        return default


def _last_day_of_month(ym: str) -> str:
    # ym: "YYYY-MM"
    dt = pd.to_datetime(f"{ym}-01", errors="coerce")
    if pd.isna(dt):
        return ""
    return (dt + pd.offsets.MonthEnd(0)).date().isoformat()


def _load_model_and_features():
    if not MODEL_PATH.exists() or not META_PATH.exists():
        return None, None
    try:
        import pickle
        import json

        with open(MODEL_PATH, "rb") as f:
            model = pickle.load(f)
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        feats = meta.get("features") or meta.get("feature_cols") or []
        feats = [str(c) for c in feats]
        return model, feats
    except Exception:
        return None, None


def build_mart_dataframe() -> pd.DataFrame:
    if not SILVER_PATH.exists():
        raise FileNotFoundError(f"Missing {SILVER_PATH}")
    if not GOLD_PATH.exists():
        raise FileNotFoundError(f"Missing {GOLD_PATH}")

    silver = pd.read_parquet(SILVER_PATH)
    gold = pd.read_parquet(GOLD_PATH)

    # Standardize keys
    silver["customer_id"] = silver["customer_id"].astype(str).str.strip()
    silver["year_month"] = silver["year_month"].astype(str).str.strip()
    gold["customer_id"] = gold["customer_id"].astype(str).str.strip()
    gold["year_month"] = gold["year_month"].astype(str).str.strip()

    # Monthly sales/payment for dashboard (map invoices -> total_sales/total_payment)
    base = silver.rename(
        columns={
            "year_month": "month",
            "total_invoiced": "total_sales",
            "total_paid": "total_payment",
        }
    ).copy()

    # Compute cumulative outstanding per customer over time -> collection_gap
    base = base.sort_values(["customer_id", "month"])
    base["total_sales"] = pd.to_numeric(base["total_sales"], errors="coerce").fillna(0.0)
    base["total_payment"] = pd.to_numeric(base["total_payment"], errors="coerce").fillna(0.0)
    base["cumulative_sales"] = base.groupby("customer_id")["total_sales"].cumsum()
    base["cumulative_payment"] = base.groupby("customer_id")["total_payment"].cumsum()
    base["collection_gap"] = (base["cumulative_sales"] - base["cumulative_payment"]).clip(lower=0.0)

    # Snapshot date for each month
    base["snapshot_date"] = base["month"].apply(_last_day_of_month)

    # Risk scoring per month from Gold + model (preferred)
    model, feats = _load_model_and_features()
    risk = gold[["customer_id", "year_month"]].rename(columns={"year_month": "month"}).copy()

    if model is not None and feats:
        for c in feats:
            if c not in gold.columns:
                gold[c] = 0.0
        X = gold[feats].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        probs = np.asarray(model.predict_proba(X)[:, 1], dtype=np.float64)
        probs = np.clip(np.nan_to_num(probs, nan=0.0), 0.0, 1.0)
        risk["risk_probability"] = probs
    else:
        # Fallback: use late_ratio_3m as a proxy (not ML)
        proxy = pd.to_numeric(gold.get("late_ratio_3m", 0), errors="coerce").fillna(0.0).clip(0, 1)
        risk["risk_probability"] = proxy.values if hasattr(proxy, "values") else 0.0

    risk["risk_score_100"] = (risk["risk_probability"] * 100.0).round(2)
    risk["risk_level"] = risk["risk_score_100"].apply(
        lambda s: "Cao" if float(s) >= 70 else ("Trung bình" if float(s) >= 40 else "Thấp")
    )
    risk["is_risky"] = (risk["risk_score_100"] >= 70).astype(int)

    # Join base + risk
    out = base.merge(risk, on=["customer_id", "month"], how="left")
    out["risk_probability"] = pd.to_numeric(out["risk_probability"], errors="coerce").fillna(0.0).clip(0, 1)
    out["risk_score_100"] = pd.to_numeric(out["risk_score_100"], errors="coerce").fillna(0.0).clip(0, 100)
    out["risk_level"] = out["risk_level"].fillna("Thấp")
    out["is_risky"] = pd.to_numeric(out["is_risky"], errors="coerce").fillna(0).astype(int)

    # Customer attributes (optional)
    if CUSTOMERS_PATH.exists():
        cust = pd.read_parquet(CUSTOMERS_PATH)
        cust["customer_id"] = cust["customer_id"].astype(str).str.strip()
        if "customer_name" not in cust.columns:
            cust["customer_name"] = cust["customer_id"]
        out = out.merge(
            cust[
                [c for c in ["customer_id", "customer_name", "industry", "tier", "region"] if c in cust.columns]
            ],
            on="customer_id",
            how="left",
        )
    else:
        out["customer_name"] = out["customer_id"]

    # Fill missing customer_name
    out["customer_name"] = out["customer_name"].fillna(out["customer_id"]).astype(str)

    # Keep columns compatible with dashboard_api normalization
    keep = [
        "customer_id",
        "customer_name",
        "month",
        "snapshot_date",
        "total_sales",
        "total_payment",
        "collection_gap",
        "risk_probability",
        "risk_score_100",
        "risk_level",
        "is_risky",
    ]
    for extra in ["industry", "tier", "region"]:
        if extra in out.columns:
            keep.append(extra)
    keep += [
        "invoice_count",
        "late_ratio",
        "avg_delay_days",
        "overdue_amount",
        "total_invoiced",
        "total_paid",
    ]
    keep = [c for c in keep if c in out.columns]
    out = out[keep].copy()

    # Coerce numeric columns
    for c in ["total_sales", "total_payment", "collection_gap", "risk_probability", "risk_score_100"]:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0.0)

    return out.sort_values(["month", "risk_score_100"], ascending=[True, False])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--company-id", default="PB2025")
    args = ap.parse_args()

    company_id = str(args.company_id).strip()
    mart_path = get_company_path(company_id, "marts/risk_dashboard_table_v2.csv")
    mart_path.parent.mkdir(parents=True, exist_ok=True)

    df = build_mart_dataframe()
    df.to_csv(mart_path, index=False, encoding="utf-8-sig")

    print(f"Saved mart to: {mart_path}")
    print(f"Rows: {len(df):,} | Unique customers: {df['customer_id'].nunique():,}")


if __name__ == "__main__":
    main()


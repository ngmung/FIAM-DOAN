"""
SHAP Analysis — Giải thích model risk scoring
Output:
  - data/gold/shap_global.csv       : Global feature importance
  - data/gold/shap_per_customer.csv : Per-customer SHAP values
  - csv_preview/dashboard.csv       : Cập nhật thêm cột top3_factors
"""
import os
import json
import joblib
import numpy as np
import pandas as pd
import shap

MODEL_PATH     = "models/low_collection_model_v2.pkl"
META_PATH      = "models/low_collection_model_v2_meta.json"
DATA_PATH      = "data/modeling/modeling_dataset_v2"
GOLD_PATH      = "data/gold/gold_customer_features_v3"
OUT_DIR        = "data/gold"
DASHBOARD_PATH = "csv_preview/dashboard.csv"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    # ── Load model & metadata ────────────────────────────────────────
    model = joblib.load(MODEL_PATH)
    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)

    feat = meta["feature_cols"]

    # ── Load gold data — tính SHAP trên toàn bộ KH ──────────────────
    gold = pd.read_parquet(GOLD_PATH)
    gold = gold[gold["total_sales"] > 0].copy()
    gold = gold[gold["customer_id"].str.startswith("KH", na=False)].copy()

    for c in feat:
        if c in gold.columns:
            gold[c] = pd.to_numeric(gold[c], errors="coerce").fillna(0.0)
        else:
            gold[c] = 0.0

    X_gold = gold[feat]

    # ── Tính SHAP values ─────────────────────────────────────────────
    print(f"Dang tinh SHAP values tren {len(X_gold)} records...")
    explainer   = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(X_gold)

    # Lấy SHAP cho class 1 (rủi ro)
    if isinstance(shap_values, list):
        shap_arr = shap_values[1]
    else:
        shap_arr = shap_values

    shap_arr = np.array(shap_arr)
    if shap_arr.ndim == 3:
        shap_arr = shap_arr[:, :, 1]

    print(f"SHAP array shape: {shap_arr.shape}")

    # ── 1. Global SHAP ───────────────────────────────────────────────
    global_importance = pd.DataFrame({
        "feature"       : feat,
        "mean_abs_shap" : np.abs(shap_arr).mean(axis=0),
        "mean_shap"     : shap_arr.mean(axis=0),
    }).sort_values("mean_abs_shap", ascending=False).reset_index(drop=True)

    global_importance["rank"] = range(1, len(global_importance) + 1)

    global_path = os.path.join(OUT_DIR, "shap_global.csv")
    global_importance.to_csv(global_path, index=False, encoding="utf-8-sig")

    print("\n=== GLOBAL SHAP (Top 10 features) ===")
    print(global_importance[["rank", "feature", "mean_abs_shap", "mean_shap"]].to_string(index=False))

    # ── 2. Per-customer SHAP ─────────────────────────────────────────
    shap_df = pd.DataFrame(shap_arr, columns=[f"shap_{c}" for c in feat])
    shap_df["customer_id"]    = gold["customer_id"].values
    shap_df["customer_name"]  = gold["customer_name"].values
    shap_df["month"]          = gold["month"].values
    shap_df["base_value"]     = explainer.expected_value[1]
    shap_df["shap_sum"]       = shap_arr.sum(axis=1)
    shap_df["predicted_prob"] = model.predict_proba(X_gold)[:, 1]

    # Top 3 factors cho mỗi KH
    shap_cols = [f"shap_{c}" for c in feat]

    def top3_factors(row):
        vals = {c.replace("shap_", ""): row[c] for c in shap_cols}
        sorted_vals = sorted(vals.items(), key=lambda x: abs(x[1]), reverse=True)
        factors = []
        for fname, fval in sorted_vals[:3]:
            direction = "tang rui ro" if fval > 0 else "giam rui ro"
            factors.append(f"{fname} ({direction})")
        return " | ".join(factors)

    shap_df["top3_factors"] = shap_df.apply(top3_factors, axis=1)

    per_customer_path = os.path.join(OUT_DIR, "shap_per_customer.csv")
    shap_df.to_csv(per_customer_path, index=False, encoding="utf-8-sig")

    print(f"\n=== PER-CUSTOMER SHAP ===")
    print(f"Saved {len(shap_df)} records to {per_customer_path}")
    print("\nVi du 3 dong dau:")
    print(shap_df[["customer_id", "month", "predicted_prob", "top3_factors"]].head(3).to_string(index=False))

    # ── 3. Merge top3_factors vào dashboard ──────────────────────────
    if os.path.exists(DASHBOARD_PATH):
        dashboard = pd.read_csv(DASHBOARD_PATH)

        # Bỏ cột cũ nếu có
        if "top3_factors" in dashboard.columns:
            dashboard = dashboard.drop(columns=["top3_factors"])

        # Merge theo customer_id + month
        merge_cols = shap_df[["customer_id", "month", "top3_factors"]].copy()
        dashboard = dashboard.merge(merge_cols, on=["customer_id", "month"], how="left")

        dashboard.to_csv(DASHBOARD_PATH, index=False, encoding="utf-8-sig")

        non_null = dashboard["top3_factors"].notna().sum()
        print(f"\n=== DASHBOARD UPDATED ===")
        print(f"top3_factors: {non_null} / {len(dashboard)} dong co giai thich")

    # ── 4. Summary ───────────────────────────────────────────────────
    print(f"\n=== SUMMARY ===")
    print(f"Base value (xac suat nen): {explainer.expected_value[1]:.3f}")
    print(f"SHAP computed for: {len(shap_df)} records")
    print(f"Global SHAP: {global_path}")
    print(f"Per-customer SHAP: {per_customer_path}")


if __name__ == "__main__":
    main()
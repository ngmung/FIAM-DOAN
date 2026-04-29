import os
import json
import joblib
import pandas as pd

IN_PATH = "data/gold/gold_customer_features_v3"
OUT_PATH = "csv_preview/dashboard.csv"

MODEL_PATH = "models/low_collection_model_v2.pkl"
META_PATH = "models/low_collection_model_v2_meta.json"


def normalize_series(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").fillna(0.0)
    min_v, max_v = s.min(), s.max()
    if max_v == min_v:
        return pd.Series([0.0] * len(s), index=s.index)
    return (s - min_v) / (max_v - min_v)


def get_action_suggestion(row) -> str:
    if row["risk_level"] == "HIGH" and row["months_no_payment_3m"] >= 2:
        return "Call immediately"
    if row["risk_level"] == "HIGH":
        return "Priority follow-up"
    if row["risk_level"] == "MEDIUM":
        return "Monitor this week"
    return "Routine monitoring"


def main():
    pdf = pd.read_parquet(IN_PATH)

    # ✅ FIX 1: Chỉ giữ tháng có giao dịch thực tế
    pdf = pdf[(pdf["total_sales"] > 0) | (pdf["total_payment"] > 0)].copy()
    print(f"Sau khi filter giao dich: {len(pdf)} dong")

    # ✅ FIX 2: Loại NCC (nhà cung cấp, không phải khách hàng)
    pdf = pdf[~pdf["customer_id"].str.startswith("NCC", na=False)].copy()
    print(f"Sau khi loai NCC: {len(pdf)} dong")

    # ✅ FIX 3: Loại mã khách hàng không đúng format (phải bắt đầu bằng KH)
    pdf = pdf[pdf["customer_id"].str.startswith("KH", na=False)].copy()
    print(f"Sau khi loai ma khong hop le: {len(pdf)} dong")

    # ✅ FIX 4: Cap payment_ratio_3m_avg về tối đa 1.0
    # Lý do: KH trả nợ cũ làm ratio > 1, không phản ánh rủi ro thực tế tháng này
    if "payment_ratio_3m_avg" in pdf.columns:
        pdf["payment_ratio_3m_avg"] = pdf["payment_ratio_3m_avg"].clip(upper=1.0)
        print(f"Da cap payment_ratio_3m_avg: max = {pdf['payment_ratio_3m_avg'].max():.2f}")

    # ✅ FIX 5: Loại KH không có bán hàng (total_sales = 0)
    # KH chỉ thu tiền nợ cũ, không có sales → payment_ratio = 0 → model hiểu nhầm rủi ro cao
    pdf = pdf[pdf["total_sales"] > 0].copy()
    print(f"Sau khi loai KH khong co ban hang: {len(pdf)} dong")

    # Load model
    model = joblib.load(MODEL_PATH)
    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)

    feature_cols = meta["feature_cols"]
    threshold = float(meta.get("threshold", 0.5))

    missing_features = [c for c in feature_cols if c not in pdf.columns]
    if missing_features:
        raise ValueError(f"Missing feature columns: {missing_features}")

    for c in feature_cols:
        pdf[c] = pd.to_numeric(pdf[c], errors="coerce").fillna(0.0)

    X = pdf[feature_cols]
    pdf["risk_probability"] = model.predict_proba(X)[:, 1]

    # ✅ FIX: Dùng percentile rank thay raw probability
    # Lý do: model chỉ cho xác suất trong khoảng 0.2-0.8, không phân tách tốt
    # Percentile rank đảm bảo phân phối đều từ 0-100
    pdf["risk_score_100"] = (
        pdf["risk_probability"].rank(pct=True) * 100
    ).round(1)

    # Phân tầng risk_level theo percentile cố định
    # TOP 20% = HIGH, 20-50% = MEDIUM, dưới 50% = LOW
    def map_risk_level(score):
        if score >= 80:
            return "HIGH"
        elif score >= 50:
            return "MEDIUM"
        return "LOW"

    pdf["risk_level"] = pdf["risk_score_100"].apply(map_risk_level)
    pdf["is_risky"] = (pdf["risk_level"] == "HIGH").astype(int)

    # Priority score
    gap_component = normalize_series(pdf["log_collection_gap_pos"])
    no_payment_component = normalize_series(pdf["months_no_payment_3m"])

    pdf["priority_score"] = (
        pdf["risk_probability"] * 0.60
        + gap_component * 0.25
        + no_payment_component * 0.15
    ) * 100.0
    pdf["priority_score"] = pdf["priority_score"].round(1)

    pdf["action_suggestion"] = pdf.apply(get_action_suggestion, axis=1)

    # ✅ Thêm expected_cash_recovery — gắn decision với tiền
    # Định nghĩa: số tiền kỳ vọng thu được = nợ còn lại × (1 - xác suất rủi ro)
    pdf["expected_cash_recovery"] = (
        pdf["collection_gap"].clip(lower=0) * (1 - pdf["risk_probability"])
    ).round(0)

    # Sắp xếp theo tháng và risk
    pdf = pdf.sort_values(
        ["month", "risk_probability", "priority_score"],
        ascending=[True, False, False]
    ).copy()

    result = pdf[[
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",
        "total_sales",
        "total_payment",
        "collection_gap",
        "months_no_payment_3m",
        "payment_ratio_3m_avg",
        "risk_probability",
        "risk_score_100",
        "risk_level",
        "is_risky",
        "priority_score",
        "action_suggestion",
        "expected_cash_recovery",
        "risk_signal_rule_based",
        "risk_hint_rule_based",
    ]].copy()

    os.makedirs("csv_preview", exist_ok=True)
    result.to_csv(OUT_PATH, index=False, encoding="utf-8-sig")

    print(f"\nSaved dashboard to {OUT_PATH}")
    print(f"Dashboard rows: {len(result)}")
    print(f"KH unique: {result['customer_id'].nunique()}")
    print(f"\nRisk level distribution:")
    print(result['risk_level'].value_counts())
    print(f"\nAction suggestion distribution:")
    print(result['action_suggestion'].value_counts())


if __name__ == "__main__":
    main()
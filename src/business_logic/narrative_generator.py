"""
Tự động sinh narrative tiếng Việt cho từng khách hàng
"""
import sys
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
import numpy as np
from pathlib import Path

GOLD_PATH = Path("data/gold/gold_features_invoices")
SHAP_PATH = Path("data/gold/shap_per_customer.csv")
OUT_PATH  = Path("data/gold/customer_narratives.csv")


RISK_LEVELS = {
    (0.0, 0.4):  ("THẤP",       "Khách hàng có lịch sử thanh toán tốt."),
    (0.4, 0.7):  ("TRUNG BÌNH", "Khách hàng cần theo dõi thêm."),
    (0.7, 1.01): ("CAO",        "Khách hàng có nguy cơ rủi ro cao."),
}

FACTOR_LABELS = {
    "late_ratio_1m":       "tỷ lệ trễ hạn tháng gần nhất",
    "late_ratio_3m":       "tỷ lệ trễ hạn 3 tháng",
    "late_ratio_6m":       "tỷ lệ trễ hạn 6 tháng",
    "late_ratio_12m":      "tỷ lệ trễ hạn 12 tháng",
    "avg_delay_3m":        "số ngày trễ trung bình 3 tháng",
    "avg_delay_6m":        "số ngày trễ trung bình 6 tháng",
    "collection_ratio":    "tỷ lệ thu hồi hiện tại",
    "collection_ratio_3m": "tỷ lệ thu hồi 3 tháng",
    "overdue_amt_3m":      "tổng nợ quá hạn 3 tháng",
    "total_invoiced_3m":   "doanh thu 3 tháng",
    "trend_late_1m_vs_3m": "xu hướng trễ hạn gần đây",
    "invoice_count":       "số hóa đơn",
}


def get_risk_level(prob: float) -> tuple:
    for (lo, hi), (level, desc) in RISK_LEVELS.items():
        if lo <= prob < hi:
            return level, desc
    return "CAO", ""


def format_value(feature: str, value: float) -> str:
    if "ratio" in feature:
        return f"{value:.1%}"
    elif "amt" in feature or "invoiced" in feature:
        return f"{value/1e9:.1f} tỷ"
    elif "delay" in feature:
        return f"{value:.1f} ngày"
    else:
        return f"{value:.2f}"


def generate_narrative(row: pd.Series) -> str:
    prob       = float(row.get("risk_probability", 0.5))
    cust_id    = row.get("customer_id", "KH")
    month      = row.get("year_month", "")
    level, _   = get_risk_level(prob)

    # Xác định top 3 yếu tố ảnh hưởng
    factors = []
    feature_cols = [c for c in FACTOR_LABELS if c in row.index]

    for f in feature_cols:
        val = row.get(f, 0)
        if pd.isna(val):
            continue
        label = FACTOR_LABELS[f]

        if "ratio" in f and val > 0.3:
            factors.append((f, val, f"{label} ở mức cao ({format_value(f, val)})"))
        elif "delay" in f and val > 20:
            factors.append((f, val, f"{label} kéo dài ({format_value(f, val)})"))
        elif "trend" in f and val > 0.1:
            factors.append((f, val, f"{label} đang xấu đi (+{format_value(f, val)})"))
        elif "overdue_amt" in f and val > 0:
            factors.append((f, val, f"{label} tồn đọng ({format_value(f, val)})"))

    factors = sorted(factors, key=lambda x: abs(x[1]), reverse=True)[:3]

    # Sinh narrative
    if not factors:
        return (f"Khách hàng {cust_id} được đánh giá RỦI RO {level} "
                f"(tháng {month}). Không phát hiện yếu tố bất thường rõ ràng.")

    factor_text = "; ".join([f"({i+1}) {f[2]}" for i, f in enumerate(factors)])

    # Xu hướng
    trend = row.get("trend_late_1m_vs_3m", 0)
    if pd.isna(trend):
        trend = 0
    trend_text = (
        "XẤU ĐI so với tháng trước" if trend > 0.05
        else "CẢI THIỆN so với tháng trước" if trend < -0.05
        else "ỔN ĐỊNH so với tháng trước"
    )

    narrative = (
        f"Khách hàng {cust_id} được xếp RỦI RO {level} "
        f"(điểm: {int(prob*100)}/100, tháng {month}) "
        f"chủ yếu do {len(factors)} yếu tố: {factor_text}. "
        f"Xu hướng: {trend_text}."
    )
    return narrative


def run_narrative_generation():
    import pickle

    # Load gold + model scores
    gold = pd.read_parquet(GOLD_PATH)
    latest = (
        gold.sort_values("year_month")
            .groupby("customer_id")
            .last()
            .reset_index()
    )

    # Load risk probabilities
    try:
        with open("models/risk_model_best.pkl", "rb") as f:
            model = pickle.load(f)
        features = [
            "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
            "avg_delay_3m", "avg_delay_6m", "collection_ratio", "collection_ratio_3m",
            "overdue_amt_3m", "total_invoiced_3m", "trend_late_1m_vs_3m", "invoice_count",
        ]
        X = latest[features].fillna(0)
        latest["risk_probability"] = model.predict_proba(X)[:, 1]
    except Exception:
        latest["risk_probability"] = 0.5

    # Sinh narrative cho từng KH
    latest["narrative"] = latest.apply(generate_narrative, axis=1)
    latest["risk_level"] = latest["risk_probability"].apply(
        lambda p: get_risk_level(p)[0]
    )

    # Lưu
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out = latest[["customer_id", "year_month",
                  "risk_probability", "risk_level", "narrative"]]
    out.to_csv(OUT_PATH, index=False, encoding="utf-8-sig")

    print(f"✅ Narratives: {len(out)} khách hàng")
    print(f"✅ Saved: {OUT_PATH}")
    print("\nVí dụ 3 narrative:")
    for _, row in out.head(3).iterrows():
        print(f"\n  [{row['risk_level']}] {row['narrative']}")

    return out


if __name__ == "__main__":
    run_narrative_generation()
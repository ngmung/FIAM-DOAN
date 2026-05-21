"""
SHAP visualization data service.
Reads shap_global.csv and shap_per_customer.csv per tenant and returns
structured data for frontend charts (global bar, beeswarm, dependence).
"""
from pathlib import Path
import pandas as pd

from company_paths import get_company_path

_GLOBAL_FILE = "gold/shap_global.csv"
_PER_KH_FILE = "gold/shap_per_customer.csv"

SHAP_FEATURES = [
    "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
    "avg_delay_3m", "avg_delay_6m",
    "collection_ratio", "collection_ratio_3m",
    "overdue_amt_3m", "total_invoiced_3m",
    "trend_late_1m_vs_3m", "invoice_count",
]

_FEATURE_LABELS: dict[str, str] = {
    "late_ratio_1m": "Tỷ lệ trễ 1T",
    "late_ratio_3m": "Tỷ lệ trễ 3T",
    "late_ratio_6m": "Tỷ lệ trễ 6T",
    "late_ratio_12m": "Tỷ lệ trễ 12T",
    "avg_delay_3m": "Trễ TB 3T (ngày)",
    "avg_delay_6m": "Trễ TB 6T (ngày)",
    "collection_ratio": "Thu hồi tổng (%)",
    "collection_ratio_3m": "Thu hồi 3T (%)",
    "overdue_amt_3m": "Nợ QH 3T",
    "total_invoiced_3m": "DT 3T",
    "trend_late_1m_vs_3m": "Xu hướng trễ",
    "invoice_count": "Số HĐ",
}


def _load_df(company_id, sub_path: str) -> pd.DataFrame:
    path = Path(get_company_path(company_id, sub_path))
    if not path.exists():
        return pd.DataFrame()

    try:
        return pd.read_csv(path)
    except Exception:
        return pd.DataFrame()


def get_global_bar_data(company_id) -> list[dict]:
    """Sorted feature importance from shap_global.csv."""
    df = _load_df(company_id, _GLOBAL_FILE)

    if df.empty or "feature" not in df.columns or "mean_abs_shap" not in df.columns:
        return []

    df = df.copy()

    df["mean_abs_shap"] = (
        pd.to_numeric(df["mean_abs_shap"], errors="coerce")
        .fillna(0)
    )

    if "mean_shap" in df.columns:
        df["mean_shap"] = (
            pd.to_numeric(df["mean_shap"], errors="coerce")
            .fillna(0)
        )
    else:
        df["mean_shap"] = 0.0

    df = df.sort_values("mean_abs_shap", ascending=False).reset_index(drop=True)

    return [
        {
            "rank": i + 1,
            "feature": str(row["feature"]),
            "label": _FEATURE_LABELS.get(str(row["feature"]), str(row["feature"])),
            "mean_abs_shap": round(float(row["mean_abs_shap"]), 6),
            "mean_shap": round(float(row["mean_shap"]), 6),
        }
        for i, (_, row) in enumerate(df.iterrows())
    ]


def get_beeswarm_data(company_id, max_rows: int = 200) -> list[dict]:
    """Long-format SHAP values for beeswarm scatter: one row per customer × feature."""
    df = _load_df(company_id, _PER_KH_FILE)

    if df.empty:
        return []

    if len(df) > max_rows:
        df = df.sample(max_rows, random_state=42)

    shap_cols = [
        c for c in df.columns
        if c.startswith("shap_") and c[5:] in SHAP_FEATURES
    ]

    if not shap_cols:
        return []

    rows: list[dict] = []

    for _, row in df.iterrows():
        cid = str(row.get("customer_id", ""))

        try:
            prob = float(row.get("predicted_prob", 0) or 0)
        except (TypeError, ValueError):
            prob = 0.0

        for col in shap_cols:
            feat = col[5:]
            sv = row.get(col)

            if pd.isna(sv):
                continue

            try:
                rows.append({
                    "feature": feat,
                    "label": _FEATURE_LABELS.get(feat, feat),
                    "shap_value": round(float(sv), 6),
                    "predicted_prob": round(prob, 4),
                    "customer_id": cid,
                })
            except (TypeError, ValueError):
                continue

    return rows


def get_dependence_data(company_id, feature: str) -> list[dict]:
    """SHAP value distribution for one feature vs predicted_prob."""
    if feature not in SHAP_FEATURES:
        return []

    df = _load_df(company_id, _PER_KH_FILE)

    if df.empty:
        return []

    shap_col = f"shap_{feature}"

    if shap_col not in df.columns:
        return []

    rows: list[dict] = []

    for _, row in df.iterrows():
        sv = row.get(shap_col)
        prob = row.get("predicted_prob")

        if pd.isna(sv) or pd.isna(prob):
            continue

        try:
            rows.append({
                "feature": feature,
                "label": _FEATURE_LABELS.get(feature, feature),
                "shap_value": round(float(sv), 6),
                "predicted_prob": round(float(prob), 4),
                "customer_id": str(row.get("customer_id", "")),
                "customer_name": str(row.get("customer_name", "")),
            })
        except (TypeError, ValueError):
            continue

    return rows
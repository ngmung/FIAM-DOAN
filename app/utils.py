"""Legacy Streamlit data helpers — not imported by Flask API runtime."""
import pandas as pd
from company_paths import get_company_path


company_id = 1

DASHBOARD_PATH = get_company_path(company_id, "marts/risk_dashboard_table.csv")
SHAP_GLOBAL_PATH = get_company_path(company_id, "gold/shap_global.csv")
SHAP_PER_KH_PATH = get_company_path(company_id, "gold/shap_per_customer.csv")
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_PATH = PROJECT_ROOT / "reports" / "benchmark_results.json"
MODELS_DIR = PROJECT_ROOT / "models"

import streamlit as st  # noqa: E402 — legacy Streamlit UI only


@st.cache_data
def load_dashboard():
    try:
        df = pd.read_csv(DASHBOARD_PATH)
    except Exception:
        return pd.DataFrame()

    if df.empty:
        return pd.DataFrame()

    if "month" in df.columns:
        df["month"] = df["month"].astype(str)

    numeric_cols = [
        "total_sales", "total_payment", "collection_gap",
        "months_no_payment_3m", "payment_ratio_3m_avg",
        "risk_probability", "risk_score_100", "is_risky",
        "priority_score", "expected_cash_recovery",
        "risk_signal_rule_based", "risk_hint_rule_based",
    ]

    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

    return df


@st.cache_data
def load_shap_global():
    try:
        return pd.read_csv(SHAP_GLOBAL_PATH)
    except Exception:
        return pd.DataFrame()


@st.cache_data
def load_shap_per_customer():
    try:
        return pd.read_csv(SHAP_PER_KH_PATH)
    except Exception:
        return pd.DataFrame()


@st.cache_data
def load_benchmark():
    import json
    try:
        with open(BENCHMARK_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def fmt_vnd(val):
    try:
        val = float(val)
        if abs(val) >= 1e9:
            return f"{val / 1e9:.2f} tỷ"
        elif abs(val) >= 1e6:
            return f"{val / 1e6:.1f} tr"
        else:
            return f"{val:,.0f}"
    except Exception:
        return "—"


def fmt_pct(val):
    try:
        return f"{float(val) * 100:.1f}%"
    except Exception:
        return "—"


def risk_badge(level):
    mapping = {
        "HIGH": '<span class="badge badge-high">HIGH</span>',
        "MEDIUM": '<span class="badge badge-medium">MEDIUM</span>',
        "LOW": '<span class="badge badge-low">LOW</span>',
    }
    return mapping.get(str(level).upper(), level)


def action_badge(action):
    mapping = {
        "Call immediately": '<span class="action-call">Gọi ngay</span>',
        "Priority follow-up": '<span class="action-priority">Ưu tiên</span>',
        "Monitor this week": '<span class="action-monitor">Theo dõi</span>',
        "Routine monitoring": '<span class="action-routine">Thường lệ</span>',
    }
    return mapping.get(action, action)


def header_bar(title, subtitle="", icon=""):
    st.markdown(f"""
    <div class="header-bar">
        <div>
            <h2>{icon} {title}</h2>
            <p>{subtitle}</p>
        </div>
    </div>
    """, unsafe_allow_html=True)


def kpi_card(label, value, sub="", color="green"):
    css_class = {
        "green": "",
        "red": "danger",
        "orange": "warning",
        "blue": "info",
    }.get(color, "")

    return f"""
    <div class="kpi-card {css_class}">
        <div class="kpi-label">{label}</div>
        <div class="kpi-value">{value}</div>
        <div class="kpi-sub">{sub}</div>
    </div>
    """


def section_card_start(title, icon=""):
    st.markdown(f"""
    <div class="section-card">
        <div class="section-title">{icon} {title}</div>
    """, unsafe_allow_html=True)


def section_card_end():
    st.markdown("</div>", unsafe_allow_html=True)


def get_latest(df):
    if df is None or df.empty:
        return pd.DataFrame()

    if "customer_id" not in df.columns or "month" not in df.columns:
        return pd.DataFrame()

    return df.sort_values("month").groupby("customer_id").last().reset_index()
# Path cho dashboard v2 (hybrid risk score: ML + Aging)
DASHBOARD_V2_PATH = get_company_path(company_id, "marts/risk_dashboard_table_v2.csv")
 
 
@st.cache_data
def load_dashboard_v2():
    """
    Load risk_dashboard_table_v2 với hybrid risk score (ML 20% + Aging 80%).
 
    Schema:
    - customer_code, customer_name_std, customer_name
    - snapshot_date, month
    - aging_total_debt, aging_days_since_last_payment, aging_days_since_last_invoice
    - aging_lifetime_payment_ratio, aging_debt_to_revenue_ratio
    - monthly_avg_revenue, last_payment_date, last_invoice_date
    - ml_risk_score, aging_risk_score, final_risk_score
    - aging_risk_band, final_risk_band
    - risk_source, suggested_action
    """
    try:
        df = pd.read_csv(DASHBOARD_V2_PATH)
    except Exception:
        return pd.DataFrame()
 
    if df.empty:
        return pd.DataFrame()
 
    # Numeric columns
    numeric_cols = [
        "aging_total_debt",
        "aging_days_since_last_payment",
        "aging_days_since_last_invoice",
        "aging_lifetime_payment_ratio",
        "aging_debt_to_revenue_ratio",
        "monthly_avg_revenue",
        "ml_risk_score",
        "aging_risk_score",
        "final_risk_score",
    ]
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
 
    # Date columns
    for c in ["snapshot_date", "last_payment_date", "last_invoice_date"]:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c], errors="coerce")
 
    # String columns
    for c in ["customer_code", "customer_name", "customer_name_std",
              "final_risk_band", "aging_risk_band", "risk_source", "suggested_action"]:
        if c in df.columns:
            df[c] = df[c].astype(str).fillna("")
 
    return df
@st.cache_data
def load_model_meta():
    """
    Đọc metadata của các model đã train từ thư mục models/.
    Trả về dict gồm thông tin model + AUC + thời gian train.
    """
    import json
    from datetime import datetime

    meta_files = {
        "risk_model": MODELS_DIR / "low_collection_model_v2_meta.json",
    }

    result = {
        "risk_model_name": None,
        "risk_model_type": None,
        "auc": None,
        "forecast_model": None,
        "rmse": None,
        "explain_algo": None,
        "last_train": None,
    }

    # Đọc Risk Model metadata
    risk_meta_path = meta_files["risk_model"]
    if risk_meta_path.exists():
        try:
            with open(risk_meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            result["risk_model_name"] = meta.get("model_name")
            result["risk_model_type"] = meta.get("model_type")
            # Ưu tiên cv_auc_mean (đáng tin hơn roc_auc do test set nhỏ)
            result["auc"] = meta.get("cv_auc_mean") or meta.get("roc_auc")

            # Lấy thời gian sửa file làm thời điểm train
            ts = risk_meta_path.stat().st_mtime
            result["last_train"] = datetime.fromtimestamp(ts).strftime("%d/%m/%Y")
        except Exception:
            pass

    # Kiểm tra có dùng SHAP không (file shap_global.csv tồn tại)
    shap_path = get_company_path(1, "gold/shap_global.csv")
    if Path(shap_path).exists():
        result["explain_algo"] = "SHAP"

    return result
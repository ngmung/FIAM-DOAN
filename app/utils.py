import pandas as pd
import streamlit as st
from app.company_paths import get_company_path


company_id = "company_1_phuong_bac"

DASHBOARD_PATH = get_company_path(company_id, "marts/risk_dashboard_table.csv")
SHAP_GLOBAL_PATH = get_company_path(company_id, "gold/shap_global.csv")
SHAP_PER_KH_PATH = get_company_path(company_id, "gold/shap_per_customer.csv")
BENCHMARK_PATH = "../reports/benchmark_results.json"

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
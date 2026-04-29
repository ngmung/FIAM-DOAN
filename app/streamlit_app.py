import sys, os
sys.path.insert(0, os.path.dirname(__file__))

import streamlit as st
import pandas as pd
from services.db_service import get_db_connection, get_env

from auth import (
    show_login_page, show_company_select, show_sidebar_user,
    is_logged_in, get_step, get_connection, log_action
)
from data_scope import filter_by_role
from styles import get_css
from utils import load_dashboard, get_latest


st.set_page_config(
    page_title="FIAM — Risk Intelligence Platform",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ═══════════════════════════════════════════════════════════
# INVITE TOKEN
# ═══════════════════════════════════════════════════════════
query_params = st.query_params

if "invite_token" in query_params:
    token = query_params["invite_token"]
    from pages.common.activate_account import render_activation_page
    render_activation_page(token)
    st.stop()

# ═══════════════════════════════════════════════════════════
# LOGIN TOKEN FROM BACKEND
# ═══════════════════════════════════════════════════════════
def restore_session_from_login_token():
    token = st.query_params.get("token")

    if not token:
        return

    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                ls.token,
                ls.user_id,
                ls.username,
                ls.role,
                ls.company_id,
                ls.expires_at,
                u.full_name,
                u.email,
                u.initials,
                u.status
            FROM login_sessions ls
            JOIN users u ON u.id = ls.user_id
            WHERE ls.token = %s
              AND ls.expires_at > NOW()
            LIMIT 1
        """, (token,))

        session = cursor.fetchone()

        if not session:
            st.error("Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
            st.stop()

        if session["status"] != "active":
            st.error("Tài khoản chưa được kích hoạt hoặc đã bị khóa.")
            st.stop()

        st.session_state["logged_in"] = True
        st.session_state["step"] = "main"

        st.session_state["login_token"] = session["token"]
        st.session_state["user_id"] = session["user_id"]
        st.session_state["username"] = session["username"]
        st.session_state["role"] = session["role"]
        st.session_state["company_id"] = session["company_id"]

        st.session_state["name"] = session.get("full_name") or session["username"]
        st.session_state["email"] = session.get("email")
        st.session_state["initials"] = session.get("initials") or session["username"][:2].upper()

        st.query_params.clear()
        st.rerun()

    finally:
        if conn:
            conn.close()


restore_session_from_login_token()
# ═══════════════════════════════════════════════════════════
# AUTH FLOW
# ═══════════════════════════════════════════════════════════
if not is_logged_in():
    show_login_page()
    st.stop()

step = get_step()

if step == "choose_company":
    show_company_select()
    st.stop()


# ═══════════════════════════════════════════════════════════
# INIT
# ═══════════════════════════════════════════════════════════
st.markdown(get_css(), unsafe_allow_html=True)

name = st.session_state.get("name", "")
initials = st.session_state.get("initials", "??")
role = st.session_state.get("role", "")
DEFAULT_PAGE_BY_ROLE = {
    "SuperAdmin": "Tổng quan",
    "CompanyAdmin": "Quản trị công ty",
    "Accountant": "Tổng quan",
    "Manager": "Tổng quan",
}
username = st.session_state.get("username", "")

ROLE_LABELS = {
    "SuperAdmin": "God Mode",
    "CompanyAdmin": "Admin công ty",
    "Accountant": "Kế toán",
    "Manager": "Quản lý",
}

role_display = ROLE_LABELS.get(role, role)


# ═══════════════════════════════════════════════════════════
# DATA HELPERS
# ═══════════════════════════════════════════════════════════
@st.cache_data(ttl=30)
def get_search_data():
    conn = get_connection()

    if not conn:
        return [], []

    try:
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, name, industry, city, tax
            FROM companies
            WHERE status = 'active'
        """)
        companies = cursor.fetchall()

        cursor.execute("""
            SELECT id, username, full_name, email, role
            FROM users
            WHERE status = 'active'
        """)
        users = cursor.fetchall()

        return companies, users

    finally:
        conn.close()


@st.cache_data(ttl=30)
def get_pending_users():
    conn = get_connection()

    if not conn:
        return []

    try:
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, username, full_name, email, role, created_at
            FROM users
            WHERE status = 'pending'
            ORDER BY created_at DESC
            LIMIT 10
        """)

        return cursor.fetchall()

    finally:
        conn.close()


def get_high_risk_alerts(limit=5):
    try:
        risk_df = load_dashboard()
        risk_df = filter_by_role(risk_df)

        if risk_df is None or risk_df.empty:
            return pd.DataFrame()

        if "risk_score_100" not in risk_df.columns:
            return pd.DataFrame()

        latest_risk = get_latest(risk_df)

        if latest_risk is None or latest_risk.empty:
            return pd.DataFrame()

        high_risk_df = latest_risk[latest_risk["risk_score_100"] > 70].copy()
        high_risk_df = high_risk_df.sort_values("risk_score_100", ascending=False)

        return high_risk_df.head(limit)

    except Exception:
        return pd.DataFrame()


def fuzzy_match(query, text):
    if not query or not text:
        return False

    query = query.lower().strip()
    text = str(text).lower()

    if query in text:
        return True

    q_idx = 0

    for ch in text:
        if q_idx < len(query) and ch == query[q_idx]:
            q_idx += 1

    return q_idx == len(query)


# ═══════════════════════════════════════════════════════════
# CSS MAIN ACTIONS
# ═══════════════════════════════════════════════════════════
st.markdown("""
<style>
[data-testid="stHeader"] {
    display: none !important;
    height: 0 !important;
}
.main .block-container {
    padding-top: 0 !important;
    padding-left: 28px !important;
    padding-right: 28px !important;
}
.top-actions-wrap {
    position: fixed !important;
    top: 18px !important;
    right: 28px !important;
    z-index: 9999 !important;
    margin: 0 !important;
    padding: 0 !important;
    height: 0 !important;
}

.top-actions-wrap + div {
    position: fixed !important;
    top: 18px !important;
    right: 28px !important;
    z-index: 9999 !important;
    width: 300px !important;
}

.top-actions-wrap + div [data-testid="stHorizontalBlock"] {
    gap: 8px !important;
    justify-content: flex-end !important;
}

.top-actions-wrap + div .stButton > button {
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    color: #0f172a !important;
    width: 46px !important;
    height: 46px !important;
    min-height: 46px !important;
    padding: 0 !important;
    border-radius: 12px !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08) !important;
    font-size: 16px !important;
}

.top-actions-wrap + div .stButton > button p {
    font-size: 16px !important;
    margin: 0 !important;
}
.top-actions-wrap [data-testid="stHorizontalBlock"] {
    gap: 8px !important;
    align-items: center !important;
}

.top-actions-wrap .stButton > button {
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    color: #0f172a !important;
    width: 46px !important;
    height: 46px !important;
    min-height: 46px !important;
    padding: 0 !important;
    border-radius: 12px !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08) !important;
    font-size: 16px !important;
}

.top-actions-wrap .stButton > button:hover {
    background: #f8fafc !important;
    border-color: #cbd5e1 !important;
    transform: none !important;
}

.top-actions-wrap .stButton > button p {
    font-size: 16px !important;
    margin: 0 !important;
}

.search-panel,
.notif-panel,
.user-dropdown-panel,
.quick-panel {
    background: #ffffff;
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 18px;
    box-shadow: 0 10px 28px rgba(15, 23, 42, 0.08);
    border: 1px solid #e2e8f0;
}

.user-dropdown-panel {
    max-width: 320px;
    margin-left: auto;
}

.panel-head {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
    padding-bottom: 10px;
    border-bottom: 1px solid #f1f5f9;
    font-size: 14px;
    font-weight: 800;
    color: #0f172a;
}

.result-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 9px 12px;
    border-radius: 10px;
    margin-bottom: 4px;
}

.result-item:hover {
    background: #f8fafc;
}

.result-icon {
    width: 34px;
    height: 34px;
    border-radius: 9px;
    display: flex;
    align-items: center;
    justify-content: center;
}

.ri-page { background: #dbeafe; color: #2563eb; }
.ri-company { background: #dcfce7; color: #16a34a; }
.ri-user { background: #fef3c7; color: #d97706; }

.result-title {
    font-size: 13px;
    font-weight: 700;
    color: #0f172a;
}

.result-sub {
    font-size: 11px;
    color: #64748b;
}

.notif-item {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 11px 14px;
    border-radius: 12px;
    border: 1px solid #f1f5f9;
    margin-bottom: 8px;
    background: #fafbfc;
}

.notif-item.urgent {
    border-color: #fecaca;
    background: #fef2f2;
}

.notif-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #f59e0b;
    margin-top: 6px;
}

.notif-dot.urgent {
    background: #dc2626;
}

.notif-title {
    font-size: 13px;
    font-weight: 800;
    color: #0f172a;
}

.notif-desc {
    font-size: 11px;
    color: #64748b;
    margin-top: 3px;
}

.notif-time {
    font-size: 10px;
    color: #94a3b8;
    margin-top: 4px;
}

.udd-head {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px;
}

.udd-avatar {
    width: 48px;
    height: 48px;
    border-radius: 50%;
    background: #2563eb;
    color: white;
    font-weight: 900;
    font-size: 15px;
    display: flex;
    align-items: center;
    justify-content: center;
}

.udd-name {
    font-size: 14px;
    font-weight: 900;
    color: #0f172a;
}

.udd-email {
    font-size: 11px;
    color: #64748b;
}

.udd-role {
    display: inline-block;
    background: #f1f5f9;
    color: #0f172a;
    font-size: 10px;
    font-weight: 800;
    padding: 3px 8px;
    border-radius: 999px;
    margin-top: 4px;
}

.qa-item {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 11px 14px;
    border-radius: 12px;
    background: #fafbfc;
    border: 1px solid #f1f5f9;
    margin-bottom: 8px;
}

.qa-icon {
    width: 38px;
    height: 38px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #ede9fe;
    color: #7c3aed;
}

.qa-title {
    font-size: 13px;
    font-weight: 800;
    color: #0f172a;
}

.qa-desc {
    font-size: 11px;
    color: #64748b;
}

.mini-section-title {
    font-size: 10px;
    font-weight: 800;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin: 14px 0 8px;
}
</style>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# SIDEBAR — MUST BE EARLY

page = show_sidebar_user()

if st.session_state.get("_current_page") != page:
    st.session_state["_current_page"] = page


# ═══════════════════════════════════════════════════════════
# SESSION STATE
# ═══════════════════════════════════════════════════════════
for key in ["show_search", "show_notif", "show_quick", "show_user_menu"]:
    if key not in st.session_state:
        st.session_state[key] = False


pending_users = get_pending_users()
pending_count = len(pending_users)

high_risk_alerts = get_high_risk_alerts(limit=5)
risk_alert_count = 0 if high_risk_alerts.empty else len(high_risk_alerts)

total_alerts = pending_count + risk_alert_count


# ═══════════════════════════════════════════════════════════
# SEARCH PANEL
# ═══════════════════════════════════════════════════════════
if st.session_state.show_search:
    st.markdown('<div class="search-panel">', unsafe_allow_html=True)
    st.markdown('<div class="panel-head">🔍 Tìm kiếm thông minh</div>', unsafe_allow_html=True)

    query = st.text_input(
        "Tìm kiếm",
        placeholder="Gõ tên công ty, user hoặc trang...",
        label_visibility="collapsed",
        key="search_input",
    )

    if query:
        companies_data, users_data = get_search_data()

        pages_db = [
            {"title": "🏠 Tổng quan", "desc": "Risk Intelligence Dashboard"},
            {"title": "📈 Phân tích doanh thu", "desc": "Forecast + AI insights"},
            {"title": "⚠️ Rủi ro khách hàng", "desc": "Risk score + SHAP"},
            {"title": "🎯 Ưu tiên thu hồi", "desc": "Priority recovery list"},
            {"title": "🔍 Giải thích SHAP", "desc": "Feature importance"},
            {"title": "👥 Phân khúc KH", "desc": "Customer segmentation"},
            {"title": "⚡ Benchmark Spark", "desc": "Pipeline performance"},
            {"title": "🌐 Công ty", "desc": "Manage companies"},
            {"title": "👥 Người dùng", "desc": "Manage users"},
            {"title": "🔐 Phân quyền", "desc": "Role permissions"},
            {"title": "⚙️ Spark Jobs", "desc": "Pipeline jobs"},
            {"title": "🧠 Model Registry", "desc": "ML models"},
            {"title": "📦 Data Pipeline", "desc": "Bronze/Silver/Gold"},
            {"title": "🔒 Bảo mật", "desc": "Security settings"},
            {"title": "📋 Audit Log", "desc": "Activity log"},
            {"title": "🚨 Cảnh báo", "desc": "System alerts"},
        ]

        matched_pages = [
            p for p in pages_db
            if fuzzy_match(query, p["title"]) or fuzzy_match(query, p["desc"])
        ]

        matched_companies = [
            c for c in companies_data
            if fuzzy_match(query, c["name"])
            or fuzzy_match(query, c["id"])
            or fuzzy_match(query, c.get("industry", ""))
            or fuzzy_match(query, c.get("city", ""))
        ]

        matched_users = [
            u for u in users_data
            if fuzzy_match(query, u["full_name"])
            or fuzzy_match(query, u["username"])
            or fuzzy_match(query, u["email"])
        ]

        total = len(matched_pages) + len(matched_companies) + len(matched_users)

        if total == 0:
            st.markdown(
                f'<div style="padding:20px;text-align:center;color:#64748b;">Không tìm thấy kết quả cho <b>{query}</b></div>',
                unsafe_allow_html=True,
            )
        else:
            if matched_pages:
                st.markdown(
                    f'<div class="mini-section-title">Trang ({len(matched_pages)})</div>',
                    unsafe_allow_html=True,
                )

                for p in matched_pages[:5]:
                    st.markdown(f"""
                    <div class="result-item">
                        <div class="result-icon ri-page">📄</div>
                        <div style="flex:1;">
                            <div class="result-title">{p["title"]}</div>
                            <div class="result-sub">{p["desc"]}</div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

            if matched_companies:
                st.markdown(
                    f'<div class="mini-section-title">Công ty ({len(matched_companies)})</div>',
                    unsafe_allow_html=True,
                )

                for c in matched_companies[:5]:
                    st.markdown(f"""
                    <div class="result-item">
                        <div class="result-icon ri-company">🏢</div>
                        <div style="flex:1;">
                            <div class="result-title">{c["name"]}</div>
                            <div class="result-sub">#{c["id"]} · {c.get("industry", "")} · {c.get("city", "")}</div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

            if matched_users:
                st.markdown(
                    f'<div class="mini-section-title">Người dùng ({len(matched_users)})</div>',
                    unsafe_allow_html=True,
                )

                for u in matched_users[:5]:
                    st.markdown(f"""
                    <div class="result-item">
                        <div class="result-icon ri-user">👤</div>
                        <div style="flex:1;">
                            <div class="result-title">{u["full_name"]}</div>
                            <div class="result-sub">@{u["username"]} · {u["email"]} · {u["role"] or "—"}</div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
    else:
        st.markdown(
            '<div style="padding:14px;text-align:center;color:#64748b;font-size:12px;">Gõ tên công ty, user hoặc trang để tìm kiếm</div>',
            unsafe_allow_html=True,
        )

    st.markdown("</div>", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# QUICK PANEL
# ═══════════════════════════════════════════════════════════
if st.session_state.show_quick:
    st.markdown('<div class="quick-panel">', unsafe_allow_html=True)
    st.markdown('<div class="panel-head">⚡ Quick Actions</div>', unsafe_allow_html=True)

    quick_actions = [
        {"icon": "🔄", "title": "Retrain Model", "desc": "Huấn luyện lại model với dữ liệu mới"},
        {"icon": "⚡", "title": "Run Spark Pipeline", "desc": "Chạy toàn bộ Bronze → Silver → Gold"},
        {"icon": "📊", "title": "Generate Report", "desc": "Xuất báo cáo tổng quan PDF/Excel"},
        {"icon": "🎯", "title": "Benchmark Spark vs Pandas", "desc": "Chạy benchmark performance"},
        {"icon": "🔍", "title": "Scan Model Drift", "desc": "Kiểm tra drift các version model"},
    ]

    for qa in quick_actions:
        st.markdown(f"""
        <div class="qa-item">
            <div class="qa-icon">{qa["icon"]}</div>
            <div style="flex:1;">
                <div class="qa-title">{qa["title"]}</div>
                <div class="qa-desc">{qa["desc"]}</div>
            </div>
            <span style="color:#cbd5e1;font-size:14px;">→</span>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# NOTIFICATION PANEL
# ═══════════════════════════════════════════════════════════
if st.session_state.show_notif:
    st.markdown('<div class="notif-panel">', unsafe_allow_html=True)
    st.markdown(
        f'<div class="panel-head">🔔 Thông báo <span style="margin-left:auto;background:#dc2626;color:white;font-size:10px;padding:2px 8px;border-radius:999px;">{total_alerts}</span></div>',
        unsafe_allow_html=True,
    )

    if pending_users:
        st.markdown(
            f'<div class="mini-section-title">User chờ duyệt ({len(pending_users)})</div>',
            unsafe_allow_html=True,
        )

        for u in pending_users[:5]:
            time_str = u["created_at"].strftime("%d/%m %H:%M") if u.get("created_at") else ""

            st.markdown(f"""
            <div class="notif-item">
                <div class="notif-dot"></div>
                <div style="flex:1;">
                    <div class="notif-title">📝 {u["full_name"]} đăng ký</div>
                    <div class="notif-desc">@{u["username"]} · {u["email"]}</div>
                    <div class="notif-time">{time_str} · Vào <b>Người dùng</b></div>
                </div>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.markdown(
            '<div style="padding:12px;text-align:center;color:#64748b;font-size:12px;">Không có user chờ duyệt</div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        f'<div class="mini-section-title">Risk Score cao ({risk_alert_count})</div>',
        unsafe_allow_html=True,
    )

    if high_risk_alerts.empty:
        st.markdown(
            '<div style="padding:12px;text-align:center;color:#64748b;font-size:12px;">Chưa có dữ liệu risk hoặc không có khách hàng risk cao</div>',
            unsafe_allow_html=True,
        )
    else:
        for _, row in high_risk_alerts.iterrows():
            customer_id = row.get("customer_id", "—")
            risk_score = row.get("risk_score_100", 0)
            collection_gap = row.get("collection_gap", 0)

            st.markdown(f"""
            <div class="notif-item urgent">
                <div class="notif-dot urgent"></div>
                <div style="flex:1;">
                    <div class="notif-title">⚠️ Khách hàng {customer_id}</div>
                    <div class="notif-desc">Risk score {risk_score:.0f} · Công nợ {collection_gap:,.0f}</div>
                    <div class="notif-time">Dữ liệu mới nhất · Vào <b>Rủi ro khách hàng</b></div>
                </div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# USER PANEL
# ═══════════════════════════════════════════════════════════
if st.session_state.show_user_menu:
    st.markdown(f"""
    <div class="user-dropdown-panel">
        <div class="udd-head">
            <div class="udd-avatar">{initials}</div>
            <div>
                <div class="udd-name">{name}</div>
                <div class="udd-email">@{username}</div>
                <div class="udd-role">{role_display}</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    dc1, dc2, dc3 = st.columns(3)

    with dc1:
        if st.button("👤 Hồ sơ", key="btn_profile_dd", use_container_width=True):
            st.session_state.show_user_menu = False
            st.toast("Chọn 'Hồ sơ' trong sidebar", icon="💡")

    with dc2:
        if st.button("⚙️ Cài đặt", key="btn_settings_dd", use_container_width=True):
            st.session_state.show_user_menu = False
            st.toast("Tính năng đang phát triển", icon="⚙️")

    with dc3:
        if st.button("🚪 Đăng xuất", key="btn_logout_dd", use_container_width=True):
            token = st.session_state.get("login_token")

            if token:
                try:
                    conn = get_db_connection()
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM login_sessions WHERE token = %s", (token,))
                    conn.commit()
                    conn.close()
                except Exception:
                    pass

            log_action(username, "LOGOUT", "Đăng xuất từ topbar")
            st.session_state.clear()
            st.rerun()


# ═══════════════════════════════════════════════════════════
# DATA
# ═══════════════════════════════════════════════════════════
df = load_dashboard()
df = filter_by_role(df)
from routes import render_page
from services.permission_service import can_access, get_default_page

if not can_access(role, page):
    st.warning("⛔ Bạn không có quyền truy cập trang này.")
    page = get_default_page(role)

render_page(page, df)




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

if str(get_env("LEGACY_STREAMLIT_ENABLED", "false")).lower() not in ("1", "true", "yes"):
    st.warning("Legacy Streamlit app is disabled. Use React frontend + Flask API as the primary path.")
    st.stop()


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
def _load_company_dict(cursor, company_id: str) -> dict:
    """Load full company dict (including company_type) from DB by id."""
    if not company_id:
        return {}
    cursor.execute(
        """
        SELECT id, name, tax, city, industry, email, phone, status,
               COALESCE(company_type, 'client') AS company_type,
               owner_user_id
        FROM companies
        WHERE id = %s
        LIMIT 1
        """,
        (str(company_id).strip(),),
    )
    row = cursor.fetchone()
    return dict(row) if row else {}


def _resolve_owner_company_name(cursor, company_row: dict) -> str:
    """For a client company, return the name of the owner company (same owner_user_id, type='owner')."""
    if not company_row or company_row.get("company_type") != "client":
        return ""
    owner_uid = company_row.get("owner_user_id")
    if not owner_uid:
        return ""
    cursor.execute(
        """
        SELECT name FROM companies
        WHERE owner_user_id = %s AND COALESCE(company_type,'client') = 'owner'
        LIMIT 1
        """,
        (owner_uid,),
    )
    row = cursor.fetchone()
    return row["name"] if row else ""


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

        # Load full company dict so company_type is available immediately
        company_dict = _load_company_dict(cursor, session.get("company_id"))
        owner_co_name = _resolve_owner_company_name(cursor, company_dict)

        st.session_state["logged_in"]          = True
        st.session_state["step"]               = "main"
        st.session_state["login_token"]        = session["token"]
        st.session_state["user_id"]            = session["user_id"]
        st.session_state["username"]           = session["username"]
        st.session_state["role"]               = session["role"]
        st.session_state["company_id"]         = session["company_id"]
        st.session_state["company"]            = company_dict
        st.session_state["owner_company_name"] = owner_co_name
        st.session_state["name"]               = session.get("full_name") or session["username"]
        st.session_state["email"]              = session.get("email")
        st.session_state["initials"]           = (
            session.get("initials") or session["username"][:2].upper()
        )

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
    "SuperAdmin":   "God Mode",
    "CompanyAdmin": "Quản trị viên Workspace",
    "Accountant":   "Kế toán",
    "Manager":      "Quản lý",
}

# role_display: differentiate owner vs client for CompanyAdmin
_rd_co_type = (
    st.session_state.get("company", {}).get("company_type", "client")
    if isinstance(st.session_state.get("company"), dict) else "client"
)
if role == "CompanyAdmin" and _rd_co_type == "client":
    role_display = "Admin khách hàng"
elif role == "CompanyAdmin":
    role_display = "Quản trị viên Workspace"
else:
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


@st.cache_data(ttl=60)
def get_user_companies(user_id):
    conn = get_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT c.id, c.name, c.industry, c.city,
                   COALESCE(c.company_type, 'client') AS company_type
            FROM companies c
            JOIN user_companies uc ON c.id = uc.company_id
            WHERE uc.user_id = %s AND c.status = 'active'
            ORDER BY c.company_type DESC, c.name ASC
        """, (user_id,))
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

/* Company switcher chip — LEFT side of topbar */
.company-topbar-wrap + div {
    position: fixed !important;
    top: 14px !important;
    left: 268px !important;
    z-index: 9998 !important;
    width: auto !important;
    max-width: 280px !important;
}
.company-topbar-wrap + div .stButton > button {
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    color: #0f172a !important;
    height: 42px !important;
    min-height: 42px !important;
    padding: 0 16px !important;
    border-radius: 10px !important;
    box-shadow: 0 1px 3px rgba(15,23,42,0.08) !important;
    font-size: 13px !important;
    font-weight: 700 !important;
    white-space: nowrap !important;
    letter-spacing: 0 !important;
}
.company-topbar-wrap + div .stButton > button:hover {
    background: #f8fafc !important;
    border-color: #cbd5e1 !important;
}
.company-static-chip {
    position: fixed;
    top: 14px;
    left: 268px;
    z-index: 9998;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: white;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 700;
    color: #0f172a;
    box-shadow: 0 1px 3px rgba(15,23,42,0.08);
    pointer-events: none;
}

/* Topbar right action buttons */
.top-actions-wrap + div {
    position: fixed !important;
    top: 14px !important;
    right: 28px !important;
    z-index: 9999 !important;
    width: 220px !important;
}
.top-actions-wrap + div [data-testid="stHorizontalBlock"] {
    gap: 6px !important;
    justify-content: flex-end !important;
}
.top-actions-wrap + div .stButton > button {
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    color: #0f172a !important;
    width: 44px !important;
    height: 44px !important;
    min-height: 44px !important;
    padding: 0 !important;
    border-radius: 11px !important;
    box-shadow: 0 1px 3px rgba(15,23,42,0.08) !important;
    font-size: 15px !important;
    font-weight: 700 !important;
}
.top-actions-wrap + div .stButton > button:hover {
    background: #f8fafc !important;
    border-color: #cbd5e1 !important;
    transform: none !important;
}
.top-actions-wrap + div .stButton > button p {
    font-size: 15px !important;
    margin: 0 !important;
}

/* ── Company switcher panel ──────────────────────────────── */
.switcher-panel {
    background: #ffffff;
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 18px;
    box-shadow: 0 10px 28px rgba(15,23,42,0.08);
    border: 1px solid #e2e8f0;
    max-width: 340px;
}
.sw-section-label {
    font-size: 9px;
    font-weight: 900;
    letter-spacing: .12em;
    text-transform: uppercase;
    color: #94a3b8;
    padding: 8px 4px 4px;
}
.sw-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 9px 10px;
    border-radius: 8px;
    cursor: pointer;
    transition: background .12s;
}
.sw-item:hover { background: #f8fafc; }
.sw-item.active { background: #f0fdf4; }
.sw-item-icon {
    width: 32px; height: 32px;
    border-radius: 8px;
    display: flex; align-items: center; justify-content: center;
    font-size: 14px; font-weight: 800; flex-shrink: 0;
}
.sw-item-icon.owner { background: #d1fae5; color: #065f46; }
.sw-item-icon.client { background: #ede9fe; color: #4338ca; }
.sw-item-body { flex: 1; min-width: 0; }
.sw-item-name {
    font-size: 13px; font-weight: 700; color: #0f172a;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.sw-item-meta { font-size: 11px; color: #64748b; margin-top: 1px; }
.sw-item-check { font-size: 13px; color: #0d9373; font-weight: 900; }

/* ── Workspace context strip (persistent when in CLIENT) ─── */
.ws-context-strip {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 9px 16px;
    border-radius: 10px;
    margin-bottom: 16px;
    font-size: 13px;
    border: 1px solid;
}
.ws-context-strip.client {
    background: #eef2ff;
    border-color: #c7d2fe;
    color: #3730a3;
}
.ws-context-strip.owner {
    background: #f0fdf4;
    border-color: #bbf7d0;
    color: #065f46;
}
.ws-strip-icon { font-size: 16px; flex-shrink: 0; }
.ws-strip-body { flex: 1; }
.ws-strip-title { font-weight: 800; font-size: 13px; }
.ws-strip-meta { font-size: 11px; opacity: .7; margin-top: 1px; }
.ws-strip-actions { display: flex; gap: 8px; flex-shrink: 0; }

/* ── Sidebar chrome — CLIENT mode overrides accent color ─── */
[data-ws-mode="client"] section[data-testid="stSidebar"] .sb-brand-name {
    color: #818cf8 !important;
}
[data-ws-mode="client"] section[data-testid="stSidebar"] .sb-company-ctx {
    border-color: rgba(99,102,241,0.45) !important;
}
[data-ws-mode="client"] section[data-testid="stSidebar"] .sb-ctx-label span {
    background: #4338ca !important;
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
for key in ["show_search", "show_notif", "show_quick", "show_user_menu", "show_company_switcher"]:
    if key not in st.session_state:
        st.session_state[key] = False

# Pending users only relevant for SuperAdmin
if role == "SuperAdmin":
    pending_users = get_pending_users()
else:
    pending_users = []
pending_count = len(pending_users)

high_risk_alerts = get_high_risk_alerts(limit=5)
risk_alert_count = 0 if high_risk_alerts.empty else len(high_risk_alerts)

# Non-SA only see risk alerts (their own company), not platform-wide pending users
total_alerts = (pending_count + risk_alert_count) if role == "SuperAdmin" else risk_alert_count


# ═══════════════════════════════════════════════════════════
# TOPBAR LEFT — COMPANY CHIP / SWITCHER
# ═══════════════════════════════════════════════════════════
_company = st.session_state.get("company", {})
_company_name = _company.get("name", "") if isinstance(_company, dict) else ""
_user_id = st.session_state.get("user_id")

if role != "SuperAdmin" and _company_name:
    _user_companies = get_user_companies(_user_id) if _user_id else []
    _is_multi = len(_user_companies) > 1

    _co_type = st.session_state.get("company", {})
    _co_type = _co_type.get("company_type", "client") if isinstance(_co_type, dict) else "client"
    _co_icon = "🏠" if _co_type == "owner" else "🏢"
    _co_tag  = " · Nội bộ" if _co_type == "owner" else " · Khách hàng"
    if _is_multi:
        st.markdown('<div class="company-topbar-wrap"></div>', unsafe_allow_html=True)
        _chip_label = f"{_co_icon}  {_company_name[:20]}{'…' if len(_company_name) > 20 else ''}{_co_tag}  ▾"
        if st.button(_chip_label, key="btn_company_switch"):
            st.session_state.show_company_switcher = not st.session_state.show_company_switcher
            st.session_state.show_search = False
            st.session_state.show_notif = False
            st.session_state.show_quick = False
            st.session_state.show_user_menu = False
            st.rerun()
    else:
        _short = _company_name[:26] + ("…" if len(_company_name) > 26 else "")
        st.markdown(
            f'<div class="company-static-chip">{_co_icon}&nbsp; {_short}{_co_tag}</div>',
            unsafe_allow_html=True,
        )


# ═══════════════════════════════════════════════════════════
# TOPBAR RIGHT — ACTION BUTTONS
# ═══════════════════════════════════════════════════════════
st.markdown('<div class="top-actions-wrap"></div>', unsafe_allow_html=True)
_tb1, _tb2, _tb3, _tb4 = st.columns([1, 1, 1, 1])

with _tb1:
    if st.button("🔍", key="btn_search_toggle", help="Tìm kiếm"):
        st.session_state.show_search = not st.session_state.show_search
        st.session_state.show_notif = False
        st.session_state.show_quick = False
        st.session_state.show_user_menu = False
        st.session_state.show_company_switcher = False
        st.rerun()

with _tb2:
    _notif_badge = f"🔔" if total_alerts == 0 else f"🔔{total_alerts}"
    if st.button(_notif_badge, key="btn_notif_toggle", help="Thông báo"):
        st.session_state.show_notif = not st.session_state.show_notif
        st.session_state.show_search = False
        st.session_state.show_quick = False
        st.session_state.show_user_menu = False
        st.session_state.show_company_switcher = False
        st.rerun()

with _tb3:
    if st.button("⚡", key="btn_quick_toggle", help="Quick Actions"):
        st.session_state.show_quick = not st.session_state.show_quick
        st.session_state.show_search = False
        st.session_state.show_notif = False
        st.session_state.show_user_menu = False
        st.session_state.show_company_switcher = False
        st.rerun()

with _tb4:
    if st.button(initials, key="btn_user_toggle", help=name):
        st.session_state.show_user_menu = not st.session_state.show_user_menu
        st.session_state.show_search = False
        st.session_state.show_notif = False
        st.session_state.show_quick = False
        st.session_state.show_company_switcher = False
        st.rerun()


# ═══════════════════════════════════════════════════════════
# COMPANY SWITCHER PANEL — grouped hierarchy
# ═══════════════════════════════════════════════════════════
if st.session_state.get("show_company_switcher") and role != "SuperAdmin":
    _sw_companies = get_user_companies(_user_id) if _user_id else []
    if _sw_companies:
        # Split into owner and clients; owner always first
        _sw_owner   = [c for c in _sw_companies if c.get("company_type") == "owner"]
        _sw_clients = [c for c in _sw_companies if c.get("company_type") != "owner"]
        _cur_cid    = str(st.session_state.get("company_id", ""))
        # Resolve owner_name once so we can set it on switch
        _owner_name_for_session = _sw_owner[0]["name"] if _sw_owner else ""

        st.markdown('<div class="switcher-panel">', unsafe_allow_html=True)
        st.markdown(
            '<div class="panel-head" style="margin-bottom:8px;">Chuyển workspace</div>',
            unsafe_allow_html=True,
        )

        def _do_switch(target_co: dict):
            """Persist company switch to session + DB."""
            st.session_state["company_id"] = target_co["id"]
            st.session_state["company"]    = target_co
            # Track owner name so sidebar badge can show "Quản lý bởi"
            if target_co.get("company_type") == "client":
                st.session_state["owner_company_name"] = _owner_name_for_session
            else:
                st.session_state["owner_company_name"] = ""
            # Clear per-context dismissed banners on every company switch
            st.session_state.pop("ctx_banner_dismissed_owner",  None)
            st.session_state.pop("ctx_banner_dismissed_client", None)
            try:
                _sw_conn = get_connection()
                if _sw_conn:
                    _sw_cur = _sw_conn.cursor()
                    _sw_cur.execute(
                        "UPDATE login_sessions SET company_id = %s WHERE token = %s",
                        (target_co["id"], st.session_state.get("login_token")),
                    )
                    _sw_conn.commit()
                    _sw_conn.close()
            except Exception:
                pass
            log_action(username, "SWITCH_COMPANY", target_co["name"])
            st.session_state.show_company_switcher = False

        # ── OWNER group ──
        if _sw_owner:
            st.markdown(
                '<div class="sw-section-label">🏠 Không gian của tôi</div>',
                unsafe_allow_html=True,
            )
            for _co in _sw_owner:
                _is_cur = str(_co["id"]) == _cur_cid
                _label  = f"{'✓ ' if _is_cur else ''}{_co['name']}"
                if st.button(_label, key=f"sw_co_{_co['id']}", use_container_width=True,
                             type="primary" if _is_cur else "secondary"):
                    if not _is_cur:
                        _do_switch(_co)
                    else:
                        st.session_state.show_company_switcher = False
                    st.rerun()

        # ── CLIENT group ──
        if _sw_clients:
            _client_label = f"🏢 Công ty khách hàng ({len(_sw_clients)})"
            st.markdown(
                f'<div class="sw-section-label" style="margin-top:10px;">{_client_label}</div>',
                unsafe_allow_html=True,
            )
            for _co in _sw_clients:
                _is_cur = str(_co["id"]) == _cur_cid
                _label  = f"{'✓ ' if _is_cur else ''}{_co['name']}"
                if st.button(_label, key=f"sw_co_{_co['id']}", use_container_width=True,
                             type="primary" if _is_cur else "secondary"):
                    if not _is_cur:
                        _do_switch(_co)
                    else:
                        st.session_state.show_company_switcher = False
                    st.rerun()

        if not _sw_clients:
            st.markdown(
                '<div style="font-size:11px;color:#94a3b8;padding:8px 4px;">'
                'Chưa có công ty khách hàng. Tạo mới trong <b>Công ty khách hàng</b>.</div>',
                unsafe_allow_html=True,
            )

        st.markdown("</div>", unsafe_allow_html=True)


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
        _sa_pages_db = [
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
            {"title": "📋 Audit Log", "desc": "Activity log"},
            {"title": "🚨 Cảnh báo", "desc": "System alerts"},
        ]
        _ca_pages_db = [
            {"title": "🏠 Tổng quan", "desc": "AI Command Center"},
            {"title": "📤 Upload dữ liệu", "desc": "Tải lên dữ liệu kế toán"},
            {"title": "⚙️ Trạng thái xử lý", "desc": "Theo dõi pipeline ETL"},
            {"title": "📋 Công nợ", "desc": "Danh sách công nợ"},
            {"title": "⚠️ Rủi ro khách hàng", "desc": "Risk score + SHAP"},
            {"title": "📈 Dự báo doanh thu", "desc": "Dự báo dòng tiền 30–90 ngày"},
            {"title": "🤖 AI Insights", "desc": "Phân tích tự động từ AI"},
            {"title": "📄 Báo cáo", "desc": "Xuất Excel/PDF báo cáo"},
            {"title": "👥 Nhân viên", "desc": "Mời và quản lý nhân viên"},
            {"title": "🏢 Cấu hình công ty", "desc": "Thông tin công ty"},
        ]

        if role == "SuperAdmin":
            pages_db = _sa_pages_db
            companies_data, users_data = get_search_data()
        else:
            pages_db = _ca_pages_db
            companies_data, users_data = [], []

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
    _notif_company = st.session_state.get("company", {})
    _notif_co_name = _notif_company.get("name", "") if isinstance(_notif_company, dict) else ""
    _notif_head = (
        f"🔔 Thông báo"
        if role == "SuperAdmin"
        else f"🔔 [{_notif_co_name}]" if _notif_co_name else "🔔 Thông báo"
    )
    _badge_html = (
        f'<span style="margin-left:auto;background:#dc2626;color:white;font-size:10px;padding:2px 8px;border-radius:999px;">{total_alerts}</span>'
        if total_alerts > 0
        else ""
    )

    st.markdown('<div class="notif-panel">', unsafe_allow_html=True)
    st.markdown(
        f'<div class="panel-head">{_notif_head} {_badge_html}</div>',
        unsafe_allow_html=True,
    )

    # Pending users — SuperAdmin only
    if role == "SuperAdmin":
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

    # High-risk alerts — all roles (scoped to their company data)
    _risk_section_title = (
        f"Risk Score cao ({risk_alert_count})"
        if role == "SuperAdmin"
        else f"Khách hàng rủi ro cao ({risk_alert_count})"
    )
    st.markdown(
        f'<div class="mini-section-title">{_risk_section_title}</div>',
        unsafe_allow_html=True,
    )

    if high_risk_alerts.empty:
        st.markdown(
            '<div style="padding:12px;text-align:center;color:#64748b;font-size:12px;">Không có khách hàng rủi ro cao hoặc chưa có dữ liệu</div>',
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
                    <div class="notif-time">Dữ liệu mới nhất · Xem <b>Rủi ro khách hàng</b></div>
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
# WORKSPACE CONTEXT — inject CSS chrome + persistent strip
# ═══════════════════════════════════════════════════════════
_ws_company     = st.session_state.get("company", {})
_ws_type        = _ws_company.get("company_type", "client") if isinstance(_ws_company, dict) else "client"
_ws_name        = _ws_company.get("name", "") if isinstance(_ws_company, dict) else ""
_owner_name     = st.session_state.get("owner_company_name", "")  # populated at login (see note below)

if role not in ("SuperAdmin",) and _ws_name:
    # ── 1. Inject CSS data-attribute on <body> so sidebar chrome flips ──
    _ws_accent = "#0d9373" if _ws_type == "owner" else "#6366f1"
    st.markdown(f"""
    <script>
    document.body.setAttribute('data-ws-mode', '{_ws_type}');
    </script>
    <style>
    /* Dynamic accent based on workspace type */
    section[data-testid="stSidebar"] .sb-brand-name {{
        color: {_ws_accent} !important;
    }}
    section[data-testid="stSidebar"] .sb-company-ctx {{
        border-left: 3px solid {_ws_accent} !important;
    }}
    </style>
    """, unsafe_allow_html=True)

    # ── 2. Persistent context strip (always visible, non-dismissable for client) ──
    if _ws_type == "client":
        _managed_by = f" · Quản lý bởi: <b>{_owner_name}</b>" if _owner_name else ""
        _strip_cols = st.columns([8, 2])
        with _strip_cols[0]:
            st.markdown(f"""
            <div class="ws-context-strip client">
                <div class="ws-strip-icon">🏢</div>
                <div class="ws-strip-body">
                    <div class="ws-strip-title">Đang xem: {_ws_name}</div>
                    <div class="ws-strip-meta">Workspace khách hàng{_managed_by}</div>
                </div>
            </div>
            """, unsafe_allow_html=True)
        with _strip_cols[1]:
            if st.button("← Về Hub nội bộ", key="btn_back_to_hub", use_container_width=True):
                _all_cos  = get_user_companies(st.session_state.get("user_id"))
                _owner_co = next((c for c in _all_cos if c.get("company_type") == "owner"), None)
                if _owner_co:
                    st.session_state["company_id"]         = _owner_co["id"]
                    st.session_state["company"]            = _owner_co
                    st.session_state["owner_company_name"] = ""
                    # Clear per-context dismissed banners so they show fresh in the new context
                    st.session_state.pop("ctx_banner_dismissed_owner",  None)
                    st.session_state.pop("ctx_banner_dismissed_client", None)
                    try:
                        _hub_conn = get_connection()
                        if _hub_conn:
                            _hub_cur = _hub_conn.cursor()
                            _hub_cur.execute(
                                "UPDATE login_sessions SET company_id = %s WHERE token = %s",
                                (_owner_co["id"], st.session_state.get("login_token")),
                            )
                            _hub_conn.commit()
                            _hub_conn.close()
                    except Exception:
                        pass
                    st.session_state.show_company_switcher = False
                    log_action(username, "SWITCH_COMPANY", _owner_co["name"])
                    st.rerun()
                else:
                    st.toast("Không tìm thấy workspace nội bộ", icon="⚠️")
    else:
        # Owner: subtle indicator only, not a banner
        st.markdown(f"""
        <div class="ws-context-strip owner" style="padding:6px 14px;">
            <div class="ws-strip-icon">🏠</div>
            <div class="ws-strip-body">
                <div class="ws-strip-title" style="font-size:12px;">Không gian làm việc nội bộ — {_ws_name}</div>
            </div>
        </div>
        """, unsafe_allow_html=True)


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




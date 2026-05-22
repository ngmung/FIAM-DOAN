"""
═══════════════════════════════════════════════════════════════════
  TRANG: YÊU CẦU ĐĂNG KÝ DOANH NGHIỆP — DASHBOARD SUPERADMIN
═══════════════════════════════════════════════════════════════════

Vị trí gắn vào project:
  - Đặt file này tên: registration_requests.py
  - Trong app.py (hoặc file router chính), khi role=='SuperAdmin' và
    page=='Yêu cầu đăng ký', gọi: show_registration_requests()

Yêu cầu trước khi dùng:
  1. Trong auth.py → SUPERADMIN_SECTIONS, thêm "Yêu cầu đăng ký"
     vào nhóm "HỆ THỐNG":
     ("HỆ THỐNG", ["Công ty", "Người dùng", "Yêu cầu đăng ký", "Phân quyền"])
  
  2. Trong PAGE_ICONS, thêm:
     "Yêu cầu đăng ký": "📋",
  
  3. Tạo bảng rejection_notes (chạy SQL ở cuối file này nếu chưa có)

Author: FIAM Project — 2025
Legacy Streamlit UI only — not imported by Flask API runtime.
═══════════════════════════════════════════════════════════════════
"""

import mysql.connector
from mysql.connector import Error
from datetime import datetime
import pandas as pd

import streamlit as st  # noqa: E402 — legacy Streamlit UI only

# Import từ auth.py — đã có sẵn
from auth import get_connection, log_action, TEAL, TEAL2, TEAL3


# ══════════════════════════════════════════════════════════════════
# DATABASE FUNCTIONS — CRUD cho yêu cầu đăng ký
# ══════════════════════════════════════════════════════════════════

def fetch_requests(status_filter=None):
    """
    Lấy danh sách yêu cầu đăng ký kèm thông tin admin.
    JOIN companies + users (qua user_companies) để có cả 2 phía.
    
    Args:
        status_filter: 'pending' | 'active' | 'rejected' | None (lấy tất cả)
    
    Returns: list[dict]
    """
    conn = get_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor(dictionary=True)
        sql = """
            SELECT 
                c.id           AS company_id,
                c.name         AS company_name,
                c.tax,
                c.city,
                c.industry,
                c.phone        AS company_phone,
                c.email        AS company_email,
                c.status       AS company_status,
                u.id           AS user_id,
                u.username,
                u.full_name,
                u.email        AS admin_email,
                u.phone        AS admin_phone,
                u.role,
                u.status       AS user_status,
                u.created_at   AS registered_at,
                rn.reason      AS reject_reason,
                rn.rejected_at,
                rn.rejected_by_username
            FROM companies c
            JOIN user_companies uc ON c.id = uc.company_id
            JOIN users u           ON u.id = uc.user_id
            LEFT JOIN rejection_notes rn ON rn.company_id = c.id
            WHERE u.role = 'CompanyAdmin'
        """
        params = []
        if status_filter:
            sql += " AND c.status = %s"
            params.append(status_filter)
        sql += " ORDER BY u.created_at DESC"
        
        cursor.execute(sql, params)
        return cursor.fetchall()
    except Error as e:
        st.error(f"Lỗi truy vấn: {e}")
        return []
    finally:
        conn.close()


def get_status_counts():
    """Đếm số lượng yêu cầu theo từng trạng thái."""
    conn = get_connection()
    if not conn:
        return {"pending": 0, "active": 0, "rejected": 0, "total": 0}
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT c.status, COUNT(*) AS n
            FROM companies c
            JOIN user_companies uc ON c.id = uc.company_id
            JOIN users u           ON u.id = uc.user_id
            WHERE u.role = 'CompanyAdmin'
            GROUP BY c.status
        """)
        rows = cursor.fetchall()
        result = {"pending": 0, "active": 0, "rejected": 0}
        for r in rows:
            if r["status"] in result:
                result[r["status"]] = r["n"]
        result["total"] = sum(result.values())
        return result
    except Exception:
        return {"pending": 0, "active": 0, "rejected": 0, "total": 0}
    finally:
        conn.close()


def approve_request(company_id, user_id, by_username):
    """
    DUYỆT yêu cầu: chuyển status của cả company + user → 'active'.
    Chạy trong 1 transaction.
    """
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối DB!"
    try:
        conn.start_transaction()
        cursor = conn.cursor()
        cursor.execute("UPDATE companies SET status='active' WHERE id=%s", (company_id,))
        cursor.execute("UPDATE users     SET status='active' WHERE id=%s", (user_id,))
        # Xóa rejection_note nếu có (trường hợp duyệt lại sau khi từng từ chối)
        cursor.execute("DELETE FROM rejection_notes WHERE company_id=%s", (company_id,))
        conn.commit()
        log_action(by_username, "APPROVE_COMPANY",
                   f"Duyệt công ty {company_id} (user_id={user_id})")
        return True, "Đã duyệt thành công!"
    except Error as e:
        conn.rollback()
        return False, f"Lỗi: {e}"
    finally:
        conn.close()


def reject_request(company_id, user_id, reason, by_username):
    """
    TỪ CHỐI yêu cầu: chuyển status → 'rejected', lưu lý do vào rejection_notes.
    """
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối DB!"
    try:
        conn.start_transaction()
        cursor = conn.cursor()
        cursor.execute("UPDATE companies SET status='rejected' WHERE id=%s", (company_id,))
        cursor.execute("UPDATE users     SET status='rejected' WHERE id=%s", (user_id,))
        # Insert/Update reject reason (xóa cũ → insert mới để tránh trùng)
        cursor.execute("DELETE FROM rejection_notes WHERE company_id=%s", (company_id,))
        cursor.execute(
            """INSERT INTO rejection_notes (company_id, reason, rejected_by_username)
               VALUES (%s, %s, %s)""",
            (company_id, reason, by_username)
        )
        conn.commit()
        log_action(by_username, "REJECT_COMPANY",
                   f"Từ chối công ty {company_id} — Lý do: {reason}")
        return True, "Đã từ chối yêu cầu."
    except Error as e:
        conn.rollback()
        return False, f"Lỗi: {e}"
    finally:
        conn.close()


def mock_send_email(to_email, subject, body):
    """
    Mock gửi email — thực tế chỉ log ra audit_log + hiện toast.
    Sau này bạn thay bằng smtplib hoặc SendGrid là chạy thật.
    """
    log_action(
        st.session_state.get("username", "system"),
        "EMAIL_SENT",
        f"To: {to_email} | Subject: {subject}"
    )
    return True


# ══════════════════════════════════════════════════════════════════
# CSS — đồng bộ tông teal với phần còn lại của FIAM
# ══════════════════════════════════════════════════════════════════
PAGE_CSS = f"""
<style>
.req-page-header {{
    background: linear-gradient(135deg, {TEAL3}, {TEAL});
    border-radius: 14px;
    padding: 24px 32px;
    color: white;
    margin-bottom: 24px;
    box-shadow: 0 4px 16px rgba(11,191,138,0.2);
}}
.req-page-title {{
    font-size: 24px; font-weight: 800; margin-bottom: 4px;
}}
.req-page-sub {{
    font-size: 13px; opacity: 0.85;
}}

.kpi-card {{
    background: white;
    border: 1px solid #d4ece4;
    border-radius: 12px;
    padding: 18px 20px;
    text-align: center;
    transition: all 0.2s;
}}
.kpi-card:hover {{
    transform: translateY(-2px);
    box-shadow: 0 4px 16px rgba(11,191,138,0.12);
}}
.kpi-icon {{ font-size: 28px; margin-bottom: 4px; }}
.kpi-num {{
    font-size: 28px; font-weight: 800; color: #0a1f14; line-height: 1.1;
}}
.kpi-label {{
    font-size: 11px; color: #4d6b5e;
    text-transform: uppercase; letter-spacing: 0.5px; margin-top: 4px;
}}
.kpi-pending  .kpi-num {{ color: #d97706; }}
.kpi-active   .kpi-num {{ color: {TEAL3}; }}
.kpi-rejected .kpi-num {{ color: #dc2626; }}

.req-card {{
    background: white;
    border: 1px solid #d4ece4;
    border-radius: 12px;
    padding: 18px 22px;
    margin-bottom: 12px;
    transition: all 0.15s;
}}
.req-card:hover {{ box-shadow: 0 2px 12px rgba(11,191,138,0.12); }}
.req-card-header {{
    display: flex; align-items: center; gap: 12px; margin-bottom: 10px;
}}
.req-card-icon {{
    width: 44px; height: 44px;
    background: #e6f9f3; border-radius: 10px;
    display: flex; align-items: center; justify-content: center;
    font-size: 22px; flex-shrink: 0;
}}
.req-card-title {{
    font-size: 15px; font-weight: 700; color: #0a1f14;
}}
.req-card-meta {{
    font-size: 12px; color: #4d6b5e; margin-top: 2px;
}}
.req-info-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 6px 16px;
    font-size: 13px; color: #4d6b5e; padding: 10px 0;
    border-top: 1px solid #f0f7f4;
}}
.req-info-grid b {{ color: #0a1f14; font-weight: 600; }}

.status-badge {{
    display: inline-block; padding: 3px 10px; border-radius: 12px;
    font-size: 11px; font-weight: 700;
    text-transform: uppercase; letter-spacing: 0.4px;
}}
.status-pending  {{ background: #fef3c7; color: #d97706; }}
.status-active   {{ background: #d4f5eb; color: {TEAL3}; }}
.status-rejected {{ background: #fee2e2; color: #dc2626; }}

.reject-note {{
    background: #fef2f2;
    border-left: 3px solid #dc2626;
    padding: 10px 14px;
    margin-top: 10px;
    font-size: 13px; color: #991b1b;
    border-radius: 0 6px 6px 0;
}}
.reject-note b {{ color: #7f1d1d; }}
</style>
"""


# ══════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════
def _format_dt(dt):
    """Format datetime sang dạng dd/mm/yyyy HH:MM."""
    if not dt:
        return "—"
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except Exception:
            return dt
    return dt.strftime("%d/%m/%Y %H:%M")


def _initials(full_name):
    parts = (full_name or "").split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    return (full_name or "??")[:2].upper()


def _render_request_card(req, mode="pending"):
    """
    Render 1 thẻ yêu cầu đăng ký — dùng chung cho cả 3 tab.
    
    Args:
        req: dict 1 record từ fetch_requests()
        mode: 'pending' | 'active' | 'rejected'
    """
    company_id = req["company_id"]
    
    # ── Card header ──
    st.markdown(f"""
    <div class="req-card">
        <div class="req-card-header">
            <div class="req-card-icon">🏢</div>
            <div style="flex:1;">
                <div class="req-card-title">{req["company_name"]}</div>
                <div class="req-card-meta">
                    Mã: <b>{company_id}</b> · MST: {req["tax"]} · 
                    <span class="status-badge status-{req["company_status"]}">{
                        {"pending":"Chờ duyệt","active":"Đã duyệt","rejected":"Từ chối"}.get(req["company_status"], req["company_status"])
                    }</span>
                </div>
            </div>
        </div>
        <div class="req-info-grid">
            <div>👤 Người quản trị: <b>{req["full_name"]}</b> ({req["username"]})</div>
            <div>📧 Email: <b>{req["admin_email"]}</b></div>
            <div>📞 SĐT: <b>{req["admin_phone"] or "—"}</b></div>
            <div>📍 Tỉnh/TP: <b>{req["city"] or "—"}</b></div>
            <div>🏷️ Ngành: <b>{req["industry"] or "—"}</b></div>
            <div>⏱ Đăng ký: <b>{_format_dt(req["registered_at"])}</b></div>
        </div>
        {f'<div class="reject-note">❌ <b>Lý do từ chối:</b> {req["reject_reason"]}<br>👤 Bởi: <b>{req["rejected_by_username"]}</b> · {_format_dt(req["rejected_at"])}</div>' if mode == "rejected" and req.get("reject_reason") else ""}
    </div>
    """, unsafe_allow_html=True)
    
    # ── Action buttons ──
    if mode == "pending":
        col1, col2, col3, _ = st.columns([1, 1, 1, 3])
        
        with col1:
            if st.button("🔍 Chi tiết", key=f"detail_{company_id}", use_container_width=True):
                st.session_state[f"show_detail_{company_id}"] = not st.session_state.get(f"show_detail_{company_id}", False)
                st.rerun()
        
        with col2:
            if st.button("✅ Duyệt", key=f"approve_{company_id}",
                         use_container_width=True, type="primary"):
                st.session_state[f"confirm_approve_{company_id}"] = True
                st.rerun()
        
        with col3:
            if st.button("❌ Từ chối", key=f"reject_{company_id}", use_container_width=True):
                st.session_state[f"show_reject_{company_id}"] = True
                st.rerun()
    
    # ── Show detail expander ──
    if st.session_state.get(f"show_detail_{company_id}"):
        with st.expander("📋 Chi tiết yêu cầu", expanded=True):
            cdetail1, cdetail2 = st.columns(2)
            with cdetail1:
                st.markdown("**🏢 Thông tin công ty**")
                st.text(f"Mã công ty:    {company_id}")
                st.text(f"Tên công ty:   {req['company_name']}")
                st.text(f"Mã số thuế:    {req['tax']}")
                st.text(f"Ngành nghề:    {req['industry'] or '—'}")
                st.text(f"Thành phố:     {req['city'] or '—'}")
            with cdetail2:
                st.markdown("**👤 Người quản trị**")
                st.text(f"Họ và tên:     {req['full_name']}")
                st.text(f"Username:      {req['username']}")
                st.text(f"Email:         {req['admin_email']}")
                st.text(f"SĐT:           {req['admin_phone'] or '—'}")
                st.text(f"Đăng ký lúc:   {_format_dt(req['registered_at'])}")
    
    # ── Confirm approve ──
    if st.session_state.get(f"confirm_approve_{company_id}"):
        with st.container():
            st.warning(f"⚠️ Bạn chắc chắn muốn DUYỆT công ty **{req['company_name']}**?")
            ca, cb, _ = st.columns([1, 1, 4])
            with ca:
                if st.button("✅ Xác nhận", key=f"do_approve_{company_id}",
                             type="primary", use_container_width=True):
                    ok, msg = approve_request(
                        company_id, req["user_id"],
                        st.session_state.get("username", "")
                    )
                    if ok:
                        # Mock send email
                        mock_send_email(
                            to_email=req["admin_email"],
                            subject=f"FIAM — Tài khoản '{req['company_name']}' đã được kích hoạt",
                            body=f"""Xin chào {req['full_name']},

Yêu cầu đăng ký doanh nghiệp của bạn đã được phê duyệt.
Bạn có thể đăng nhập với tài khoản: {req['username']}

Trân trọng,
FIAM Team"""
                        )
                        st.success(f"✅ {msg} — Email thông báo đã gửi tới {req['admin_email']}")
                        # Cleanup state
                        for k in [f"confirm_approve_{company_id}", f"show_detail_{company_id}"]:
                            st.session_state.pop(k, None)
                        st.rerun()
                    else:
                        st.error(msg)
            with cb:
                if st.button("Hủy", key=f"cancel_approve_{company_id}", use_container_width=True):
                    st.session_state.pop(f"confirm_approve_{company_id}", None)
                    st.rerun()
    
    # ── Reject form ──
    if st.session_state.get(f"show_reject_{company_id}"):
        with st.container():
            st.markdown("##### ❌ Nhập lý do từ chối")
            reason = st.text_area(
                "Lý do",
                placeholder="VD: Mã số thuế không hợp lệ / Email không đúng định dạng / Doanh nghiệp đã đăng ký trước...",
                key=f"reason_{company_id}",
                height=80,
                label_visibility="collapsed"
            )
            ra, rb, _ = st.columns([1, 1, 4])
            with ra:
                if st.button("❌ Xác nhận từ chối", key=f"do_reject_{company_id}",
                             type="primary", use_container_width=True):
                    if not reason or len(reason.strip()) < 5:
                        st.error("Lý do tối thiểu 5 ký tự!")
                    else:
                        ok, msg = reject_request(
                            company_id, req["user_id"], reason.strip(),
                            st.session_state.get("username", "")
                        )
                        if ok:
                            mock_send_email(
                                to_email=req["admin_email"],
                                subject=f"FIAM — Yêu cầu đăng ký '{req['company_name']}' bị từ chối",
                                body=f"""Xin chào {req['full_name']},

Rất tiếc, yêu cầu đăng ký doanh nghiệp của bạn đã bị từ chối.

Lý do: {reason.strip()}

Bạn có thể đăng ký lại với thông tin đã chỉnh sửa.

Trân trọng,
FIAM Team"""
                            )
                            st.success(f"✅ {msg} — Email thông báo đã gửi tới {req['admin_email']}")
                            for k in [f"show_reject_{company_id}", f"reason_{company_id}"]:
                                st.session_state.pop(k, None)
                            st.rerun()
                        else:
                            st.error(msg)
            with rb:
                if st.button("Hủy", key=f"cancel_reject_{company_id}", use_container_width=True):
                    st.session_state.pop(f"show_reject_{company_id}", None)
                    st.rerun()


# ══════════════════════════════════════════════════════════════════
# MAIN PAGE — gọi từ app.py khi page == "Yêu cầu đăng ký"
# ══════════════════════════════════════════════════════════════════
def show_registration_requests():
    """Trang quản lý yêu cầu đăng ký doanh nghiệp — dành cho SuperAdmin."""
    
    # Bảo mật
    if st.session_state.get("role") != "SuperAdmin":
        st.error("⛔ Chỉ SuperAdmin được truy cập trang này!")
        return
    
    st.markdown(PAGE_CSS, unsafe_allow_html=True)
    
    # ── Header ──
    st.markdown("""
    <div class="req-page-header">
        <div class="req-page-title">📋 Yêu cầu đăng ký doanh nghiệp</div>
        <div class="req-page-sub">Phê duyệt hoặc từ chối yêu cầu dùng thử FIAM từ các doanh nghiệp</div>
    </div>
    """, unsafe_allow_html=True)
    
    # ── KPI Cards ──
    counts = get_status_counts()
    k1, k2, k3, k4 = st.columns(4)
    
    with k1:
        st.markdown(f"""
        <div class="kpi-card">
            <div class="kpi-icon">📊</div>
            <div class="kpi-num">{counts['total']}</div>
            <div class="kpi-label">Tổng yêu cầu</div>
        </div>
        """, unsafe_allow_html=True)
    
    with k2:
        st.markdown(f"""
        <div class="kpi-card kpi-pending">
            <div class="kpi-icon">⏳</div>
            <div class="kpi-num">{counts['pending']}</div>
            <div class="kpi-label">Chờ duyệt</div>
        </div>
        """, unsafe_allow_html=True)
    
    with k3:
        st.markdown(f"""
        <div class="kpi-card kpi-active">
            <div class="kpi-icon">✅</div>
            <div class="kpi-num">{counts['active']}</div>
            <div class="kpi-label">Đã duyệt</div>
        </div>
        """, unsafe_allow_html=True)
    
    with k4:
        st.markdown(f"""
        <div class="kpi-card kpi-rejected">
            <div class="kpi-icon">❌</div>
            <div class="kpi-num">{counts['rejected']}</div>
            <div class="kpi-label">Từ chối</div>
        </div>
        """, unsafe_allow_html=True)
    
    st.markdown("<div style='height:24px'></div>", unsafe_allow_html=True)
    
    # ── 3 TABS ──
    tab1, tab2, tab3 = st.tabs([
        f"⏳ Chờ duyệt ({counts['pending']})",
        f"✅ Đã duyệt ({counts['active']})",
        f"❌ Từ chối ({counts['rejected']})",
    ])
    
    # TAB 1: PENDING
    with tab1:
        pending_list = fetch_requests(status_filter="pending")
        if not pending_list:
            st.info("🎉 Không có yêu cầu nào đang chờ duyệt!")
        else:
            st.markdown(f"**{len(pending_list)} yêu cầu đang chờ phê duyệt**")
            st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
            for req in pending_list:
                _render_request_card(req, mode="pending")
    
    # TAB 2: ACTIVE
    with tab2:
        active_list = fetch_requests(status_filter="active")
        if not active_list:
            st.info("Chưa có công ty nào được duyệt.")
        else:
            # Hiển thị dạng table cho gọn
            df = pd.DataFrame([{
                "Mã": r["company_id"],
                "Tên công ty": r["company_name"],
                "MST": r["tax"],
                "Người quản trị": r["full_name"],
                "Email": r["admin_email"],
                "Ngày đăng ký": _format_dt(r["registered_at"]),
            } for r in active_list])
            st.dataframe(df, use_container_width=True, hide_index=True)
    
    # TAB 3: REJECTED
    with tab3:
        rejected_list = fetch_requests(status_filter="rejected")
        if not rejected_list:
            st.info("Chưa có yêu cầu nào bị từ chối.")
        else:
            st.markdown(f"**{len(rejected_list)} yêu cầu đã bị từ chối**")
            st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
            for req in rejected_list:
                _render_request_card(req, mode="rejected")


# ══════════════════════════════════════════════════════════════════
# SQL CẦN CHẠY 1 LẦN ĐỂ TẠO BẢNG rejection_notes
# ══════════════════════════════════════════════════════════════════
"""
-- Mở MySQL Workbench, chạy 1 lần SQL này:

USE fiam_db;

CREATE TABLE IF NOT EXISTS rejection_notes (
    id                    INT AUTO_INCREMENT PRIMARY KEY,
    company_id            VARCHAR(20) NOT NULL,
    reason                TEXT NOT NULL,
    rejected_by_username  VARCHAR(50),
    rejected_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_company (company_id)
);
"""
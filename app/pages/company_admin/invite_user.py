"""
admin_invite.py — Trang Mời nhân viên cho Admin công ty / SuperAdmin
Luồng:
  1. Admin điền form (email, họ tên, role)
  2. Hệ thống tạo user với status='invited' + invite_token
  3. Gửi email chứa link kích hoạt
  4. User click link → đặt password → active
"""
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from auth import get_connection, log_action
from email_service import send_invite_email, generate_invite_token


# ═══════════════════════════════════════════════════════════
# DATA HELPERS
# ═══════════════════════════════════════════════════════════
def get_admin_companies(username: str):
    """Lấy danh sách công ty mà admin này quản lý"""
    conn = get_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT role FROM users WHERE username=%s", (username,))
        u = cursor.fetchone()
        if u and u['role'] == 'SuperAdmin':
            cursor.execute("SELECT id, name FROM companies WHERE status='active' ORDER BY name")
            return cursor.fetchall()
        cursor.execute("""
            SELECT c.id, c.name 
            FROM companies c
            JOIN user_companies uc ON uc.company_id = c.id
            JOIN users u ON u.id = uc.user_id
            WHERE u.username = %s AND c.status='active'
        """, (username,))
        return cursor.fetchall()
    finally:
        conn.close()


def get_invited_users(company_id=None):
    """Lấy danh sách user được mời (status='invited')"""
    conn = get_connection()
    if not conn:
        return pd.DataFrame()
    try:
        where = "u.status = 'invited'"
        params = ()
        if company_id:
            where += " AND uc.company_id = %s"
            params = (company_id,)
        query = f"""
            SELECT DISTINCT u.id, u.username, u.full_name, u.email, u.role,
                   u.invited_by, u.invited_at, u.invite_token_expires,
                   c.name as company_name
            FROM users u
            LEFT JOIN user_companies uc ON u.id = uc.user_id
            LEFT JOIN companies c ON c.id = uc.company_id
            WHERE {where}
            ORDER BY u.invited_at DESC
        """
        return pd.read_sql(query, conn, params=params)
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# CREATE / RESEND / CANCEL INVITE
# ═══════════════════════════════════════════════════════════
def create_invite(email, full_name, role, company_id, inviter_username, inviter_name, company_name):
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối database"
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id, status FROM users WHERE email = %s", (email,))
        existing = cursor.fetchone()
        if existing:
            if existing['status'] == 'invited':
                return False, f"Email {email} đã được mời trước đó (chưa kích hoạt)"
            return False, f"Email {email} đã được đăng ký"

        username_base = email.split('@')[0].lower().replace('.', '_')
        username = username_base
        counter = 1
        while True:
            cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
            if not cursor.fetchone():
                break
            username = f"{username_base}_{counter}"
            counter += 1

        parts = full_name.strip().split()
        if len(parts) >= 2:
            initials = (parts[0][0] + parts[-1][0]).upper()
        else:
            initials = full_name[:2].upper()

        token = generate_invite_token()
        expires = datetime.now() + timedelta(days=7)

        cursor.execute("""
            INSERT INTO users 
                (username, password, full_name, email, role, initials, status,
                 invite_token, invite_token_expires, invited_by, invited_at)
            VALUES 
                (%s, NULL, %s, %s, %s, %s, 'invited',
                 %s, %s, %s, NOW())
        """, (username, full_name, email, role, initials, token, expires, inviter_username))
        user_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO user_companies (user_id, company_id) VALUES (%s, %s)
        """, (user_id, company_id))

        conn.commit()

        ok = send_invite_email(
            to_email=email,
            full_name=full_name,
            role=role,
            company_name=company_name,
            invite_token=token,
            inviter_name=inviter_name,
        )

        if ok:
            log_action(inviter_username, "INVITE_USER", f"{email} ({role}) → {company_name}")
            return True, f"✅ Đã tạo user {username} và gửi email tới {email}"
        else:
            cursor.execute("DELETE FROM user_companies WHERE user_id=%s", (user_id,))
            cursor.execute("DELETE FROM users WHERE id=%s", (user_id,))
            conn.commit()
            return False, "Không gửi được email (kiểm tra SMTP trong app/.env)."
    except Exception as e:
        conn.rollback()
        return False, f"Lỗi: {e}"
    finally:
        conn.close()


def resend_invite(user_id, inviter_username):
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối"
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT u.*, c.name as company_name
            FROM users u
            LEFT JOIN user_companies uc ON uc.user_id = u.id
            LEFT JOIN companies c ON c.id = uc.company_id
            WHERE u.id = %s AND u.status = 'invited'
        """, (user_id,))
        user = cursor.fetchone()
        if not user:
            return False, "Không tìm thấy user"

        new_token = generate_invite_token()
        new_expires = datetime.now() + timedelta(days=7)
        cursor.execute("""
            UPDATE users SET invite_token=%s, invite_token_expires=%s, invited_at=NOW()
            WHERE id=%s
        """, (new_token, new_expires, user_id))
        conn.commit()

        ok = send_invite_email(
            to_email=user['email'],
            full_name=user['full_name'],
            role=user['role'],
            company_name=user.get('company_name', '—'),
            invite_token=new_token,
            inviter_name="Admin FIAM",
        )

        if ok:
            log_action(inviter_username, "RESEND_INVITE", user['email'])
            return True, f"Đã gửi lại email tới {user['email']}"
        return False, "Không gửi được email (SMTP)."
    finally:
        conn.close()


def cancel_invite(user_id, inviter_username):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT email FROM users WHERE id=%s AND status='invited'", (user_id,))
        r = cursor.fetchone()
        if r:
            cursor.execute("DELETE FROM user_companies WHERE user_id=%s", (user_id,))
            cursor.execute("DELETE FROM users WHERE id=%s", (user_id,))
            conn.commit()
            log_action(inviter_username, "CANCEL_INVITE", r[0])
            return True
        return False
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# RENDER UI — Card custom, KHÔNG dùng expander
# ═══════════════════════════════════════════════════════════
def render_tab_invite():
    username = st.session_state.get("username", "")
    inviter_name = st.session_state.get("name", "Admin")
    role = st.session_state.get("role", "")

    if role not in ("SuperAdmin", "CompanyAdmin"):
        st.warning("⚠️ Chỉ SuperAdmin hoặc Admin công ty mới có quyền mời nhân viên")
        return

    # ── HEADER TAB ──
    st.markdown("""
    <div style="margin-bottom:20px;">
        <h3 style="margin:0;font-size:20px;font-weight:800;color:#0a1f14;">
            ✉️ Mời nhân viên
        </h3>
        <p style="margin:6px 0 0;font-size:13px;color:#4d6b5e;">
            Gửi email mời kế toán/quản lý tham gia công ty
        </p>
    </div>
    """, unsafe_allow_html=True)

    companies = get_admin_companies(username)
    if not companies:
        st.error("❌ Bạn chưa thuộc công ty nào. Liên hệ SuperAdmin.")
        return

    # ═══════════════════════════════════════════════════════
    # CARD: FORM MỜI MỚI (thay cho expander)
    # ═══════════════════════════════════════════════════════
    st.markdown("""
    <div style="background:white;border:1.5px solid #d4ece4;border-radius:14px;padding:0;margin-bottom:24px;box-shadow:0 2px 12px rgba(11,191,138,.08);overflow:hidden;">
        <div style="background:linear-gradient(135deg,#078a63,#0bbf8a);padding:16px 24px;display:flex;align-items:center;gap:12px;">
            <div style="width:38px;height:38px;border-radius:10px;background:rgba(255,255,255,0.2);border:1.5px solid rgba(255,255,255,0.3);display:flex;align-items:center;justify-content:center;font-size:18px;">
                ➕
            </div>
            <div>
                <div style="font-size:15px;font-weight:800;color:white;">Thêm nhân viên mới</div>
                <div style="font-size:11px;color:rgba(255,255,255,0.85);margin-top:2px;">Điền thông tin để gửi lời mời qua email</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── FORM (nằm ngay dưới header card) ──
    with st.form("invite_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            new_name = st.text_input("Họ tên *", placeholder="Nguyễn Văn A")
            new_email = st.text_input("Email *", placeholder="name@gmail.com")
        with c2:
            if role == "SuperAdmin":
                role_opts = ["CompanyAdmin", "Accountant", "Manager"]
            else:
                role_opts = ["Accountant", "Manager"]

            role_labels_map = {
                "CompanyAdmin": "🏢 Admin Công ty",
                "Accountant":   "📊 Kế toán",
                "Manager":      "📈 Quản lý",
            }
            new_role = st.selectbox(
                "Vai trò *",
                options=role_opts,
                format_func=lambda x: role_labels_map.get(x, x),
            )

            company_opts = {c['name']: c['id'] for c in companies}
            selected_company_name = st.selectbox("Công ty *", list(company_opts.keys()))
            selected_company_id = company_opts[selected_company_name]

        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
        submitted = st.form_submit_button("✉️ Gửi lời mời qua email", use_container_width=True, type="primary")

        if submitted:
            if not new_name or not new_email:
                st.error("❌ Vui lòng điền đầy đủ Họ tên và Email")
            elif '@' not in new_email or '.' not in new_email:
                st.error("❌ Email không hợp lệ")
            else:
                with st.spinner("🔄 Đang gửi email..."):
                    ok, msg = create_invite(
                        email=new_email.strip(),
                        full_name=new_name.strip(),
                        role=new_role,
                        company_id=selected_company_id,
                        inviter_username=username,
                        inviter_name=inviter_name,
                        company_name=selected_company_name,
                    )
                if ok:
                    st.success(msg)
                    st.balloons()
                    st.cache_data.clear()
                else:
                    st.error(msg)

    # ═══════════════════════════════════════════════════════
    # DANH SÁCH USER CHỜ KÍCH HOẠT
    # ═══════════════════════════════════════════════════════
    st.markdown("<div style='height:24px'></div>", unsafe_allow_html=True)

    if role == "CompanyAdmin":
        if companies:
            df = get_invited_users(company_id=companies[0]['id'])
        else:
            df = pd.DataFrame()
    else:
        df = get_invited_users()

    st.markdown(f"""
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
        <div>
            <h4 style="margin:0;font-size:16px;font-weight:800;color:#0a1f14;">
                ⏳ Đang chờ kích hoạt
            </h4>
            <p style="margin:2px 0 0;font-size:11px;color:#4d6b5e;">
                Danh sách người dùng đã được mời nhưng chưa đặt mật khẩu
            </p>
        </div>
        <div style="background:#fef3c7;color:#92400e;font-size:12px;font-weight:700;padding:6px 14px;border-radius:20px;">
            {len(df)} lời mời
        </div>
    </div>
    """, unsafe_allow_html=True)

    if df.empty:
        st.markdown("""
        <div style="background:white;border:1px dashed #d4ece4;border-radius:12px;padding:40px 20px;text-align:center;">
            <div style="font-size:48px;margin-bottom:12px;">📭</div>
            <div style="font-size:14px;font-weight:600;color:#4d6b5e;">Không có lời mời nào đang chờ kích hoạt</div>
            <div style="font-size:12px;color:#8bbfaa;margin-top:6px;">Gửi lời mời mới ở form phía trên để bắt đầu</div>
        </div>
        """, unsafe_allow_html=True)
        return

    for _, row in df.iterrows():
        expires = row['invite_token_expires']
        is_expired = expires and expires < datetime.now()
        status_text = "⚠️ HẾT HẠN" if is_expired else "⏳ CHỜ KÍCH HOẠT"
        status_color = "#ef4444" if is_expired else "#f59e0b"
        status_bg = "#fef2f2" if is_expired else "#fef3c7"

        role_color = {
            'CompanyAdmin': '#0bbf8a',
            'Accountant':   '#3b82f6',
            'Manager':      '#f59e0b',
        }.get(row['role'], '#64748b')

        invited_str = row['invited_at'].strftime("%d/%m/%Y %H:%M") if pd.notna(row['invited_at']) else ""
        expires_str = expires.strftime("%d/%m/%Y") if expires else ""

        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-left:4px solid {status_color};border-radius:10px;padding:16px 20px;margin-bottom:10px;">
            <div style="display:flex;align-items:center;gap:14px;">
                <div style="width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;font-weight:800;font-size:16px;display:flex;align-items:center;justify-content:center;flex-shrink:0;">
                    ✉️
                </div>
                <div style="flex:1;min-width:0;">
                    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:3px;">
                        <span style="font-size:14px;font-weight:700;color:#0a1f14;">{row['full_name']}</span>
                        <span style="background:{role_color}20;color:{role_color};font-size:10px;font-weight:700;padding:2px 8px;border-radius:4px;">
                            {row['role']}
                        </span>
                        <span style="background:{status_bg};color:{status_color};font-size:10px;font-weight:700;padding:2px 8px;border-radius:4px;">
                            {status_text}
                        </span>
                    </div>
                    <div style="font-size:12px;color:#4d6b5e;">
                        📧 {row['email']} · 🏢 {row.get('company_name', '—')}
                    </div>
                    <div style="font-size:10px;color:#8bbfaa;margin-top:3px;">
                        👤 Mời bởi: <b>{row.get('invited_by', '—')}</b> · 🕐 {invited_str} · ⏰ Hết hạn: {expires_str}
                    </div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3 = st.columns([1, 1, 5])
        with c1:
            if st.button("🔁 Gửi lại", key=f"resend_{row['id']}", use_container_width=True):
                with st.spinner("Đang gửi..."):
                    ok, msg = resend_invite(row['id'], username)
                if ok:
                    st.success(msg)
                    st.cache_data.clear()
                    st.rerun()
                else:
                    st.error(msg)
        with c2:
            if st.button("❌ Hủy", key=f"cancel_{row['id']}", use_container_width=True):
                if cancel_invite(row['id'], username):
                    st.success("Đã hủy lời mời")
                    st.cache_data.clear()
                    st.rerun()
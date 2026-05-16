import streamlit as st
import mysql.connector
from mysql.connector import Error
from services.db_service import get_env

DB_CONFIG = {
    "host":     get_env("DB_HOST", "db"),
    "port":     int(get_env("DB_PORT", "3306")),
    "user":     get_env("DB_USER", "root"),
    "password": get_env("DB_PASSWORD", ""),
    "database": get_env("DB_NAME", "fiam_db"),
}

BLUE  = "#0ea5e9"
BLUE2 = "#6366f1"

def get_conn():
    try:
        return mysql.connector.connect(**DB_CONFIG)
    except Error as e:
        st.error(f"Lỗi kết nối: {e}")
        return None

def get_user_info(username):
    conn = get_conn()
    if not conn: return None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
        return cursor.fetchone()
    finally:
        conn.close()

def get_user_companies(user_id):
    conn = get_conn()
    if not conn: return []
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT c.* FROM companies c
            JOIN user_companies uc ON c.id = uc.company_id
            WHERE uc.user_id = %s
        """, (user_id,))
        return cursor.fetchall()
    except:
        return []
    finally:
        conn.close()

def update_user_info(username, full_name, email, phone):
    conn = get_conn()
    if not conn: return False, "Lỗi kết nối!"
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE users SET full_name=%s, email=%s, phone=%s
            WHERE username=%s
        """, (full_name, email, phone, username))
        conn.commit()
        # Cập nhật session
        parts = full_name.split()
        initials = (parts[0][0] + parts[-1][0]).upper() if len(parts) >= 2 else full_name[:2].upper()
        cursor.execute("UPDATE users SET initials=%s WHERE username=%s", (initials, username))
        conn.commit()
        st.session_state["name"] = full_name
        st.session_state["initials"] = initials
        return True, "Cập nhật thành công!"
    except Error as e:
        return False, f"Lỗi: {e}"
    finally:
        conn.close()

def update_password(username, old_pass, new_pass):
    conn = get_conn()
    if not conn: return False, "Lỗi kết nối!"
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT password FROM users WHERE username=%s", (username,))
        user = cursor.fetchone()
        if not user or user["password"] != old_pass:
            return False, "Mật khẩu cũ không đúng!"
        cursor.execute("UPDATE users SET password=%s WHERE username=%s", (new_pass, username))
        conn.commit()
        return True, "Đổi mật khẩu thành công!"
    except Error as e:
        return False, f"Lỗi: {e}"
    finally:
        conn.close()

def render():
    username = st.session_state.get("username", "")
    role     = st.session_state.get("role", "")
    
    # Lấy thông tin user
    user = get_user_info(username)
    if not user:
        st.error("Không tìm thấy thông tin người dùng!")
        return

    # Header
    st.markdown(f"""
    <style>
    .profile-header {{
        background: linear-gradient(135deg, {BLUE}, {BLUE2});
        border-radius: 16px;
        padding: 28px 32px;
        margin-bottom: 24px;
        display: flex;
        align-items: center;
        gap: 20px;
    }}
    .profile-avatar {{
        width: 72px;
        height: 72px;
        background: rgba(255,255,255,0.2);
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 28px;
        font-weight: 800;
        color: white;
        border: 3px solid rgba(255,255,255,0.4);
        flex-shrink: 0;
    }}
    .profile-info h2 {{
        color: white;
        font-size: 20px;
        font-weight: 800;
        margin: 0 0 4px;
    }}
    .profile-info p {{
        color: rgba(255,255,255,0.8);
        font-size: 13px;
        margin: 0;
    }}
    .profile-badge {{
        background: rgba(255,255,255,0.2);
        border: 1px solid rgba(255,255,255,0.3);
        border-radius: 20px;
        padding: 4px 14px;
        font-size: 12px;
        color: white;
        font-weight: 600;
        margin-top: 6px;
        display: inline-block;
    }}
    .info-card {{
        background: white;
        border-radius: 12px;
        padding: 24px;
        border: 1px solid #e2e8f0;
        box-shadow: 0 2px 8px rgba(0,0,0,.04);
        margin-bottom: 20px;
    }}
    .info-card-title {{
        font-size: 15px;
        font-weight: 700;
        color: #0a2540;
        margin-bottom: 20px;
        padding-bottom: 12px;
        border-bottom: 2px solid #f0f9ff;
        display: flex;
        align-items: center;
        gap: 8px;
    }}
    .company-tag {{
        background: linear-gradient(135deg, rgba(14,165,233,.08), rgba(99,102,241,.08));
        border: 1px solid rgba(14,165,233,.2);
        border-radius: 8px;
        padding: 10px 16px;
        margin-bottom: 10px;
        display: flex;
        align-items: center;
        gap: 10px;
    }}
    .company-icon {{
        width: 36px;
        height: 36px;
        background: linear-gradient(135deg, {BLUE}, {BLUE2});
        border-radius: 8px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: white;
        font-size: 12px;
        font-weight: 700;
        flex-shrink: 0;
    }}
    </style>

    <div class="profile-header">
        <div class="profile-avatar">{user['initials']}</div>
        <div class="profile-info">
            <h2>{user['full_name']}</h2>
            <p>@{user['username']} · {user['email'] or 'Chưa có email'}</p>
            <span class="profile-badge">{role}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 2 cột
    col1, col2 = st.columns([1.2, 1])

    # ── Cột trái: Thông tin cá nhân ──────────────────────────
    with col1:
        st.markdown('<div class="info-card">', unsafe_allow_html=True)
        st.markdown('<div class="info-card-title">✏️ Thông tin cá nhân</div>', unsafe_allow_html=True)

        with st.form("form_profile"):
            full_name = st.text_input("Họ và tên", value=user["full_name"])
            email     = st.text_input("Email", value=user["email"] or "")

            # Thêm cột phone nếu có
            phone = st.text_input(
                "Số điện thoại",
                value=user.get("phone", "") or ""
            )

            st.text_input(
                "Tên đăng nhập",
                value=user["username"],
                disabled=True,
                help="Tên đăng nhập không thể thay đổi"
            )
            st.text_input(
                "Vai trò",
                value=role,
                disabled=True
            )

            submitted = st.form_submit_button(
                "💾 Lưu thông tin",
                use_container_width=True,
                type="primary"
            )
            if submitted:
                if not full_name.strip():
                    st.error("Vui lòng nhập họ tên!")
                else:
                    ok, msg = update_user_info(username, full_name.strip(), email.strip(), phone.strip())
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

        st.markdown('</div>', unsafe_allow_html=True)

        # ── Đổi mật khẩu ─────────────────────────────────────
        st.markdown('<div class="info-card">', unsafe_allow_html=True)
        st.markdown('<div class="info-card-title">🔐 Đổi mật khẩu</div>', unsafe_allow_html=True)

        with st.form("form_password"):
            old_pass  = st.text_input("Mật khẩu cũ", type="password")
            new_pass  = st.text_input("Mật khẩu mới", type="password")
            conf_pass = st.text_input("Xác nhận mật khẩu mới", type="password")

            submitted_pass = st.form_submit_button(
                "🔑 Đổi mật khẩu",
                use_container_width=True
            )
            if submitted_pass:
                if not old_pass or not new_pass or not conf_pass:
                    st.error("Vui lòng điền đầy đủ thông tin!")
                elif new_pass != conf_pass:
                    st.error("Mật khẩu mới không khớp!")
                elif len(new_pass) < 8:
                    st.error("Mật khẩu mới phải có ít nhất 8 ký tự!")
                else:
                    ok, msg = update_password(username, old_pass, new_pass)
                    if ok:
                        st.success(f"✅ {msg}")
                    else:
                        st.error(f"❌ {msg}")

        st.markdown('</div>', unsafe_allow_html=True)

    # ── Cột phải: Công ty & Thông tin tài khoản ──────────────
    with col2:
        st.markdown('<div class="info-card">', unsafe_allow_html=True)
        st.markdown('<div class="info-card-title">🏢 Công ty được gán</div>', unsafe_allow_html=True)

        companies = get_user_companies(user["id"])
        if companies:
            for c in companies:
                st.markdown(f"""
                <div class="company-tag">
                    <div class="company-icon">{c['name'][:2]}</div>
                    <div>
                        <div style="font-size:13px;font-weight:600;color:#0a2540;">{c['name']}</div>
                        <div style="font-size:11px;color:#64748b;">MST: {c.get('tax','N/A')} · {c.get('city','N/A')}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("Chưa được gán công ty nào.")

        st.markdown('</div>', unsafe_allow_html=True)

        # Thông tin tài khoản
        st.markdown('<div class="info-card">', unsafe_allow_html=True)
        st.markdown('<div class="info-card-title">ℹ️ Thông tin tài khoản</div>', unsafe_allow_html=True)

        st.markdown(f"""
        <div style="display:flex;flex-direction:column;gap:12px;">
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #f1f5f9;">
                <span style="font-size:13px;color:#64748b;">Trạng thái</span>
                <span style="font-size:13px;font-weight:600;color:#10b981;">● Active</span>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #f1f5f9;">
                <span style="font-size:13px;color:#64748b;">Vai trò</span>
                <span style="font-size:13px;font-weight:600;color:{BLUE};">{role}</span>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #f1f5f9;">
                <span style="font-size:13px;color:#64748b;">Ngày tạo</span>
                <span style="font-size:13px;font-weight:500;color:#0a2540;">
                    {str(user['created_at'])[:10] if user.get('created_at') else 'N/A'}
                </span>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;">
                <span style="font-size:13px;color:#64748b;">Số công ty</span>
                <span style="font-size:13px;font-weight:600;color:{BLUE};">{len(companies)}</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown('</div>', unsafe_allow_html=True)
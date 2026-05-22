"""
activate_account.py — Trang đặt mật khẩu lần đầu
Khi user click link ?invite_token=xxx từ email
"""
import streamlit as st
from datetime import datetime
from auth import get_connection, log_action


def get_user_by_token(token: str):
    """Tìm user theo invite_token"""
    conn = get_connection()
    if not conn: return None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT u.*, c.name as company_name
            FROM users u
            LEFT JOIN user_companies uc ON uc.user_id = u.id
            LEFT JOIN companies c ON c.id = uc.company_id
            WHERE u.invite_token = %s AND u.status = 'invited'
            LIMIT 1
        """, (token,))
        return cursor.fetchone()
    finally:
        conn.close()


def activate_user(token: str, new_password: str):
    """Kích hoạt user: set password + status='active' + xóa token"""
    conn = get_connection()
    if not conn: return False, "Lỗi kết nối"
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT id, username FROM users
            WHERE invite_token = %s AND status = 'invited'
            AND (invite_token_expires IS NULL OR invite_token_expires > NOW())
        """, (token,))
        user = cursor.fetchone()
        if not user:
            return False, "Token không hợp lệ hoặc đã hết hạn"
        
        cursor.execute("""
            UPDATE users 
            SET password = %s, status = 'active',
                invite_token = NULL, invite_token_expires = NULL
            WHERE id = %s
        """, (new_password, user['id']))
        conn.commit()
        
        log_action(user['username'], "ACTIVATE_ACCOUNT", "User kích hoạt qua email invite")
        return True, f"Kích hoạt thành công! Username: {user['username']}"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


def render_activation_page(token: str):
    """Hiển thị trang đặt password"""
    st.set_page_config(
        page_title="Kích hoạt tài khoản — FIAM",
        page_icon="🔑",
        layout="centered",
    )
    
    # CSS
    st.markdown("""
    <style>
    .main .block-container { padding-top: 40px; max-width: 500px; }
    .activate-header {
        background: linear-gradient(135deg, #078a63, #0bbf8a);
        border-radius: 16px 16px 0 0;
        padding: 30px;
        text-align: center;
        color: white;
        margin: 0 -20px;
    }
    .activate-logo { font-size: 32px; font-weight: 800; letter-spacing: 2px; }
    .activate-tag  { font-size: 12px; opacity: 0.9; letter-spacing: 1px; margin-top: 4px; }
    .activate-card {
        background: white;
        border: 1px solid #d4ece4;
        border-top: none;
        border-radius: 0 0 16px 16px;
        padding: 30px;
        margin: 0 -20px;
    }
    .activate-welcome {
        font-size: 20px; font-weight: 800; color: #0a1f14;
        margin-bottom: 8px;
    }
    .activate-info-card {
        background: linear-gradient(135deg, #e6f9f3, #d4f5eb);
        border: 1.5px solid #0bbf8a;
        border-radius: 10px;
        padding: 16px 18px;
        margin: 16px 0;
    }
    [data-testid="stHeader"] { display: none !important; }
    </style>
    """, unsafe_allow_html=True)
    
    # Lấy user từ token
    user = get_user_by_token(token)
    
    if not user:
        st.markdown("""
        <div class="activate-header">
            <div class="activate-logo">FIAM</div>
            <div class="activate-tag">RISK INTELLIGENCE PLATFORM</div>
        </div>
        <div class="activate-card">
            <h2 style="color:#ef4444;margin:0 0 10px;">❌ Link không hợp lệ</h2>
            <p style="color:#4d6b5e;font-size:13px;">
                Link kích hoạt đã hết hạn, đã được sử dụng, hoặc không tồn tại.
            </p>
            <p style="color:#4d6b5e;font-size:13px;">
                Vui lòng liên hệ Admin công ty để được <b>gửi lại lời mời</b>.
            </p>
        </div>
        """, unsafe_allow_html=True)
        return
    
    # Check hết hạn
    if user.get('invite_token_expires') and user['invite_token_expires'] < datetime.now():
        st.markdown(f"""
        <div class="activate-header">
            <div class="activate-logo">FIAM</div>
            <div class="activate-tag">RISK INTELLIGENCE PLATFORM</div>
        </div>
        <div class="activate-card">
            <h2 style="color:#ef4444;margin:0 0 10px;">⚠️ Link đã hết hạn</h2>
            <p style="color:#4d6b5e;font-size:13px;">
                Link kích hoạt này đã hết hạn vào <b>{user['invite_token_expires'].strftime('%d/%m/%Y')}</b>.
            </p>
            <p style="color:#4d6b5e;font-size:13px;">
                Vui lòng liên hệ Admin để được gửi lại lời mời mới.
            </p>
        </div>
        """, unsafe_allow_html=True)
        return
    
    role_labels = {
        'CompanyAdmin': '🏢 Admin Công ty',
        'Accountant':   '📊 Kế toán',
        'Manager':      '📈 Quản lý',
    }
    role_label = role_labels.get(user['role'], user['role'])
    
    st.markdown(f"""
    <div class="activate-header">
        <div class="activate-logo">FIAM</div>
        <div class="activate-tag">RISK INTELLIGENCE PLATFORM</div>
    </div>
    <div class="activate-card">
        <div class="activate-welcome">🎉 Chào mừng, {user['full_name']}!</div>
        <p style="color:#4d6b5e;font-size:13px;margin:0 0 16px;">
            Bạn được mời tham gia FIAM. Vui lòng đặt mật khẩu để kích hoạt tài khoản.
        </p>
        <div class="activate-info-card">
            <div style="font-size:11px;color:#4d6b5e;font-weight:600;text-transform:uppercase;letter-spacing:1px;">Thông tin tài khoản</div>
            <div style="font-size:14px;font-weight:700;color:#0a1f14;margin-top:6px;">
                👤 {user['username']}
            </div>
            <div style="font-size:12px;color:#4d6b5e;margin-top:2px;">
                📧 {user['email']}
            </div>
            <div style="font-size:12px;color:#078a63;margin-top:6px;font-weight:600;">
                {role_label} · 🏢 {user.get('company_name', '—')}
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # Form đặt password
    with st.form("activate_form"):
        pw1 = st.text_input("🔑 Mật khẩu mới", type="password", placeholder="Ít nhất 8 ký tự")
        pw2 = st.text_input("🔑 Xác nhận mật khẩu", type="password", placeholder="Nhập lại mật khẩu")
        
        submitted = st.form_submit_button("✅ Kích hoạt tài khoản", use_container_width=True, type="primary")
        
        if submitted:
            if len(pw1) < 8:
                st.error("Mật khẩu phải có ít nhất 8 ký tự")
            elif pw1 != pw2:
                st.error("Mật khẩu xác nhận không khớp")
            else:
                ok, msg = activate_user(token, pw1)
                if ok:
                    st.success(f"✅ {msg}")
                    st.balloons()
                    st.markdown(f"""
                    <div style="background:#e6f9f3;border:1px solid #0bbf8a;border-radius:10px;padding:20px;margin-top:16px;text-align:center;">
                        <div style="font-size:15px;font-weight:700;color:#078a63;margin-bottom:8px;">
                            🎉 Tài khoản đã được kích hoạt!
                        </div>
                        <p style="font-size:12px;color:#4d6b5e;margin:0 0 12px;">
                            Bạn có thể đăng nhập với username <b>{user['username']}</b>
                        </p>
                        <a href="http://localhost:8501" style="display:inline-block;background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;text-decoration:none;padding:10px 30px;border-radius:8px;font-weight:700;font-size:13px;">
                            🚀 Đăng nhập ngay
                        </a>
                    </div>
                    """, unsafe_allow_html=True)
                    st.stop()
                else:
                    st.error(msg)
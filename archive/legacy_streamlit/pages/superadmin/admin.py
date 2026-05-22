"""
Trang Quản trị hệ thống — Dành cho SuperAdmin / CompanyAdmin
5 Tab:
1. Công ty         — Card UI, thêm mới, khóa, xem chi tiết
2. Users           — CRUD users, duyệt pending
3. Mời nhân viên   — Gửi email mời (tích hợp email_service)
4. Phân quyền      — Ma trận user × company
5. Audit Log       — Xem lịch sử hoạt động
"""
import streamlit as st
import pandas as pd
from datetime import datetime
from auth import get_connection, log_action


# ═══════════════════════════════════════════════════════════
# DATABASE QUERIES
# ═══════════════════════════════════════════════════════════
def fetch_all_companies():
    conn = get_connection()
    if not conn:
        return pd.DataFrame()
    try:
        query = """
            SELECT c.*, 
                (SELECT COUNT(*) FROM user_companies uc WHERE uc.company_id = c.id) as user_count
            FROM companies c
            ORDER BY c.created_at DESC
        """
        return pd.read_sql(query, conn)
    finally:
        conn.close()


def fetch_all_users():
    conn = get_connection()
    if not conn:
        return pd.DataFrame()
    try:
        query = """
            SELECT u.id, u.username, u.full_name, u.email, u.role, u.status, u.initials, u.created_at,
                (SELECT GROUP_CONCAT(c.name SEPARATOR ', ') 
                 FROM user_companies uc 
                 JOIN companies c ON c.id = uc.company_id 
                 WHERE uc.user_id = u.id) as companies
            FROM users u
            ORDER BY u.created_at DESC
        """
        return pd.read_sql(query, conn)
    finally:
        conn.close()


def fetch_company_detail(company_id):
    conn = get_connection()
    if not conn:
        return None, pd.DataFrame()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM companies WHERE id=%s", (company_id,))
        company = cursor.fetchone()

        query = """
            SELECT u.id, u.username, u.full_name, u.email, u.role, u.status, u.initials
            FROM users u
            JOIN user_companies uc ON u.id = uc.user_id
            WHERE uc.company_id = %s
            ORDER BY u.role, u.username
        """
        users_df = pd.read_sql(query, conn, params=(company_id,))
        return company, users_df
    finally:
        conn.close()


def fetch_audit_log(limit=100):
    conn = get_connection()
    if not conn:
        return pd.DataFrame()
    try:
        query = f"""
            SELECT username, action, detail, created_at
            FROM audit_log
            ORDER BY created_at DESC
            LIMIT {limit}
        """
        return pd.read_sql(query, conn)
    finally:
        conn.close()


def fetch_user_company_matrix():
    conn = get_connection()
    if not conn:
        return pd.DataFrame()
    try:
        query = """
            SELECT DISTINCT
                u.id AS user_id, u.username, u.full_name, u.role,
                c.id AS company_id, c.name AS company_name
            FROM user_companies uc
            JOIN users u     ON u.id = uc.user_id
            JOIN companies c ON c.id = uc.company_id
            ORDER BY c.name, u.username
        """
        return pd.read_sql(query, conn)
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# CRUD OPERATIONS
# ═══════════════════════════════════════════════════════════
def create_company(comp_id, name, tax, city, industry):
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối DB"
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO companies (id, name, tax, city, industry, status) 
            VALUES (%s, %s, %s, %s, %s, 'active')
        """, (comp_id, name, tax, city, industry))
        conn.commit()
        return True, f"Đã tạo công ty {name}"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


def update_company_status(comp_id, status):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE companies SET status=%s WHERE id=%s", (status, comp_id))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def delete_company(comp_id):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM companies WHERE id=%s", (comp_id,))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def update_user_status(user_id, status):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET status=%s WHERE id=%s", (status, user_id))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def update_user_role(user_id, role):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET role=%s WHERE id=%s", (role, user_id))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def reset_user_password(user_id, new_password):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password=%s WHERE id=%s", (new_password, user_id))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def delete_user(user_id):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE id=%s", (user_id,))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def assign_user_company(user_id, company_id):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT IGNORE INTO user_companies (user_id, company_id) 
            VALUES (%s, %s)
        """, (user_id, company_id))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def unassign_user_company(user_id, company_id):
    conn = get_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM user_companies WHERE user_id=%s AND company_id=%s",
            (user_id, company_id)
        )
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# TAB 1: QUẢN LÝ CÔNG TY
# ═══════════════════════════════════════════════════════════
def render_tab_companies():
    selected_comp = st.session_state.get("selected_company_detail")
    if selected_comp:
        render_company_detail(selected_comp)
        return

    st.markdown("""
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;">
        <div>
            <h3 style="margin:0;font-size:18px;font-weight:700;color:#0a1f14;">🏢 Danh sách công ty</h3>
            <p style="margin:4px 0 0;font-size:12px;color:#4d6b5e;">Click vào công ty để xem chi tiết · Thêm công ty mới để mở rộng hệ thống</p>
        </div>
    </div>
    """, unsafe_allow_html=True)

    df = fetch_all_companies()

    if not df.empty:
        st.markdown(f"""
        <div style="display:flex;gap:12px;margin-bottom:16px;flex-wrap:wrap;">
            <div style="background:#e6f9f3;color:#078a63;padding:8px 14px;border-radius:8px;font-size:12px;font-weight:600;">
                📊 Tổng: <b>{len(df)}</b>
            </div>
            <div style="background:#e6f9f3;color:#078a63;padding:8px 14px;border-radius:8px;font-size:12px;font-weight:600;">
                ✅ Active: <b>{len(df[df['status']=='active'])}</b>
            </div>
            <div style="background:#fef2f2;color:#ef4444;padding:8px 14px;border-radius:8px;font-size:12px;font-weight:600;">
                🔒 Inactive: <b>{len(df[df['status']=='inactive'])}</b>
            </div>
        </div>
        """, unsafe_allow_html=True)

    cols = st.columns(3)
    col_idx = 0

    for _, row in df.iterrows():
        status_active = row['status'] == 'active'
        badge_text = "Đang hoạt động" if status_active else "Đã khóa"
        badge_color = "#0bbf8a" if status_active else "#ef4444"
        badge_bg = "#e6f9f3" if status_active else "#fef2f2"

        name_parts = str(row['name']).split()
        icon_letters = ''.join([p[0] for p in name_parts if p][:2]).upper() if name_parts else 'CT'

        with cols[col_idx]:
            st.markdown(f"""
            <div style="background:white;border:1.5px solid #d4ece4;border-radius:12px;padding:18px;margin-bottom:14px;min-height:180px;position:relative;">
                <div style="display:flex;align-items:flex-start;gap:12px;margin-bottom:12px;">
                    <div style="width:44px;height:44px;border-radius:10px;background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:15px;flex-shrink:0;">
                        {icon_letters}
                    </div>
                    <div style="flex:1;min-width:0;">
                        <div style="font-size:13px;font-weight:700;color:#0a1f14;line-height:1.3;word-break:break-word;">
                            {row['name']}
                        </div>
                        <div style="font-size:11px;color:#8bbfaa;margin-top:3px;font-weight:600;">
                            #{row['id']}
                        </div>
                    </div>
                </div>
                <div style="display:flex;align-items:center;gap:6px;margin-bottom:10px;">
                    <span style="background:{badge_bg};color:{badge_color};font-size:10px;font-weight:700;padding:3px 8px;border-radius:4px;">
                        ● {badge_text}
                    </span>
                </div>
                <div style="font-size:11px;color:#4d6b5e;line-height:1.7;">
                    🏭 {row['industry'] or 'Chưa cập nhật'}<br>
                    📍 {row['city'] or 'Chưa cập nhật'}<br>
                    💼 MST: {row['tax'] or '—'}
                </div>
                <div style="display:flex;gap:10px;margin-top:12px;padding-top:10px;border-top:1px dashed #d4ece4;">
                    <div style="font-size:11px;color:#078a63;font-weight:700;">
                        👥 {row['customers']:,} KH
                    </div>
                    <div style="font-size:11px;color:#078a63;font-weight:700;">
                        · 👤 {row['user_count']} user
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

            if st.button(f"👁 Xem chi tiết {row['id']}", key=f"view_{row['id']}", use_container_width=True):
                st.session_state["selected_company_detail"] = row['id']
                st.rerun()

        col_idx = (col_idx + 1) % 3

    # Card THÊM CÔNG TY
    with cols[col_idx]:
        st.markdown("""
        <div style="background:#f2fbf7;border:2px dashed #0bbf8a;border-radius:12px;padding:18px;margin-bottom:14px;min-height:180px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;">
            <div style="width:56px;height:56px;border-radius:50%;background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;display:flex;align-items:center;justify-content:center;font-size:28px;font-weight:300;margin-bottom:10px;">
                +
            </div>
            <div style="font-size:14px;font-weight:700;color:#078a63;margin-bottom:4px;">
                Thêm công ty mới
            </div>
            <div style="font-size:11px;color:#4d6b5e;">
                Mở rộng hệ thống FIAM
            </div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("+ Thêm công ty", key="btn_add_company", use_container_width=True):
            st.session_state["show_add_company_form"] = True

    # Form thêm công ty
    if st.session_state.get("show_add_company_form"):
        st.markdown("---")
        st.markdown("""
        <div style="background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;padding:14px 20px;border-radius:10px 10px 0 0;margin-top:16px;">
            <h4 style="margin:0;font-size:15px;font-weight:700;">➕ Thêm công ty mới vào hệ thống</h4>
        </div>
        """, unsafe_allow_html=True)

        with st.form("add_company_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                comp_id = st.text_input("Mã công ty *", placeholder="VD: ABC2025")
                name = st.text_input("Tên công ty *", placeholder="CÔNG TY TNHH ABC")
                tax = st.text_input("Mã số thuế", placeholder="0123456789")
            with c2:
                city = st.text_input("Thành phố", placeholder="Hà Nội")
                industry = st.text_input("Ngành nghề", placeholder="Vật liệu xây dựng")

            c3, c4 = st.columns(2)
            with c3:
                submitted = st.form_submit_button("✓ Tạo công ty", use_container_width=True)
            with c4:
                cancelled = st.form_submit_button("✗ Hủy", use_container_width=True)

            if submitted:
                if not comp_id or not name:
                    st.error("Vui lòng nhập Mã và Tên công ty!")
                else:
                    ok, msg = create_company(comp_id.upper(), name, tax, city, industry)
                    if ok:
                        log_action(st.session_state.get("username", ""), "CREATE_COMPANY", f"{comp_id}: {name}")
                        st.success(msg)
                        st.session_state["show_add_company_form"] = False
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        st.error(f"Lỗi: {msg}")

            if cancelled:
                st.session_state["show_add_company_form"] = False
                st.rerun()


# ═══════════════════════════════════════════════════════════
# CHI TIẾT 1 CÔNG TY
# ═══════════════════════════════════════════════════════════
def render_company_detail(company_id):
    company, users_df = fetch_company_detail(company_id)
    if not company:
        st.error("Không tìm thấy công ty")
        if st.button("← Quay lại"):
            st.session_state["selected_company_detail"] = None
            st.rerun()
        return

    if st.button("← Quay lại danh sách"):
        st.session_state["selected_company_detail"] = None
        st.rerun()

    name_parts = str(company['name']).split()
    icon_letters = ''.join([p[0] for p in name_parts if p][:2]).upper() if name_parts else 'CT'

    status_active = company['status'] == 'active'
    badge_text = "Đang hoạt động" if status_active else "Đã khóa"
    badge_bg = "rgba(255,255,255,0.25)"

    st.markdown(f"""
    <div style="background:linear-gradient(135deg,#078a63,#0bbf8a);border-radius:12px;padding:24px 28px;color:white;margin-bottom:20px;">
        <div style="display:flex;align-items:center;gap:18px;">
            <div style="width:64px;height:64px;border-radius:14px;background:rgba(255,255,255,0.2);display:flex;align-items:center;justify-content:center;font-weight:800;font-size:22px;border:2px solid rgba(255,255,255,0.3);">
                {icon_letters}
            </div>
            <div style="flex:1;">
                <div style="font-size:11px;opacity:0.8;font-weight:600;margin-bottom:3px;">#{company['id']}</div>
                <h2 style="margin:0;font-size:20px;font-weight:800;">{company['name']}</h2>
                <div style="font-size:12px;opacity:0.9;margin-top:6px;">
                    <span style="background:{badge_bg};padding:3px 10px;border-radius:4px;font-weight:700;">● {badge_text}</span>
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-radius:10px;padding:16px;text-align:center;">
            <div style="font-size:11px;color:#4d6b5e;font-weight:600;margin-bottom:6px;">🏭 NGÀNH NGHỀ</div>
            <div style="font-size:13px;font-weight:700;color:#0a1f14;">{company['industry'] or '—'}</div>
        </div>
        """, unsafe_allow_html=True)
    with c2:
        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-radius:10px;padding:16px;text-align:center;">
            <div style="font-size:11px;color:#4d6b5e;font-weight:600;margin-bottom:6px;">📍 THÀNH PHỐ</div>
            <div style="font-size:13px;font-weight:700;color:#0a1f14;">{company['city'] or '—'}</div>
        </div>
        """, unsafe_allow_html=True)
    with c3:
        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-radius:10px;padding:16px;text-align:center;">
            <div style="font-size:11px;color:#4d6b5e;font-weight:600;margin-bottom:6px;">💼 MÃ SỐ THUẾ</div>
            <div style="font-size:13px;font-weight:700;color:#0a1f14;">{company['tax'] or '—'}</div>
        </div>
        """, unsafe_allow_html=True)
    with c4:
        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-radius:10px;padding:16px;text-align:center;">
            <div style="font-size:11px;color:#4d6b5e;font-weight:600;margin-bottom:6px;">👥 KHÁCH HÀNG</div>
            <div style="font-size:18px;font-weight:800;color:#078a63;">{company['customers']:,}</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
    b1, b2, b3, _ = st.columns([1.2, 1.2, 1.2, 2])
    with b1:
        if status_active:
            if st.button("🔒 Khóa công ty", use_container_width=True):
                update_company_status(company_id, 'inactive')
                log_action(st.session_state.get("username", ""), "LOCK_COMPANY", company_id)
                st.cache_data.clear()
                st.rerun()
        else:
            if st.button("🔓 Mở khóa", use_container_width=True):
                update_company_status(company_id, 'active')
                log_action(st.session_state.get("username", ""), "UNLOCK_COMPANY", company_id)
                st.cache_data.clear()
                st.rerun()
    with b2:
        if st.button("🗑 Xóa công ty", use_container_width=True):
            st.session_state[f"confirm_del_detail_{company_id}"] = True
    with b3:
        if st.session_state.get(f"confirm_del_detail_{company_id}"):
            if st.button("✓ Xác nhận xóa", use_container_width=True):
                delete_company(company_id)
                log_action(st.session_state.get("username", ""), "DELETE_COMPANY", company_id)
                st.session_state["selected_company_detail"] = None
                st.cache_data.clear()
                st.rerun()

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
    st.markdown(f"""
    <div style="background:white;border:1px solid #d4ece4;border-radius:10px;padding:18px;">
        <h4 style="margin:0 0 14px;font-size:15px;font-weight:700;color:#0a1f14;">
            👥 Thành viên công ty ({len(users_df)})
        </h4>
    """, unsafe_allow_html=True)

    if users_df.empty:
        st.info("Chưa có thành viên nào trong công ty này")
    else:
        for _, u in users_df.iterrows():
            role_color = {
                'CompanyAdmin': '#0bbf8a',
                'Accountant':   '#3b82f6',
                'Manager':      '#f59e0b',
                'SuperAdmin':   '#7c3aed',
            }.get(u['role'], '#64748b')
            status_color = {'active': '#0bbf8a', 'pending': '#f59e0b', 'inactive': '#ef4444', 'invited': '#06b6d4'}.get(u['status'], '#64748b')
            status_bg    = {'active': '#e6f9f3', 'pending': '#fef3c7', 'inactive': '#fef2f2', 'invited': '#cffafe'}.get(u['status'], '#f1f5f9')

            st.markdown(f"""
            <div style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid #f1f5f9;">
                <div style="width:36px;height:36px;border-radius:50%;background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:12px;flex-shrink:0;">
                    {u['initials'] or '??'}
                </div>
                <div style="flex:1;">
                    <div style="font-size:13px;font-weight:700;color:#0a1f14;">{u['full_name']}</div>
                    <div style="font-size:11px;color:#4d6b5e;">@{u['username']} · {u['email']}</div>
                </div>
                <span style="background:{role_color}20;color:{role_color};font-size:10px;font-weight:700;padding:3px 8px;border-radius:4px;">{u['role'] or '—'}</span>
                <span style="background:{status_bg};color:{status_color};font-size:10px;font-weight:700;padding:3px 8px;border-radius:4px;">{u['status'].upper()}</span>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# TAB 2: QUẢN LÝ USERS
# ═══════════════════════════════════════════════════════════
def render_tab_users():
    st.markdown("""
    <div style="margin-bottom:14px;">
        <h3 style="margin:0;font-size:18px;font-weight:700;color:#0a1f14;">👥 Quản lý người dùng</h3>
        <p style="margin:4px 0 0;font-size:12px;color:#4d6b5e;">Duyệt, phân quyền, khóa tài khoản</p>
    </div>
    """, unsafe_allow_html=True)

    df = fetch_all_users()
    if df.empty:
        st.info("Chưa có user nào")
        return

    c1, c2, c3 = st.columns(3)
    with c1:
        role_filter = st.selectbox("Lọc theo Role", ["Tất cả", "SuperAdmin", "CompanyAdmin", "Accountant", "Manager"])
    with c2:
        status_filter = st.selectbox("Lọc theo Status", ["Tất cả", "active", "pending", "inactive", "invited"])
    with c3:
        search = st.text_input("🔍 Tìm theo tên/email", placeholder="Nguyễn...")

    filtered = df.copy()
    if role_filter != "Tất cả":
        filtered = filtered[filtered['role'] == role_filter]
    if status_filter != "Tất cả":
        filtered = filtered[filtered['status'] == status_filter]
    if search:
        mask = (filtered['full_name'].str.contains(search, case=False, na=False)) | \
               (filtered['email'].str.contains(search, case=False, na=False)) | \
               (filtered['username'].str.contains(search, case=False, na=False))
        filtered = filtered[mask]

    st.markdown(f"""
    <div style="font-size:12px;color:#4d6b5e;margin:12px 0 8px;">
        Tổng: <b style="color:#078a63;">{len(df)}</b> · 
        Active: <b style="color:#0bbf8a;">{len(df[df['status']=='active'])}</b> · 
        Pending: <b style="color:#f59e0b;">{len(df[df['status']=='pending'])}</b> · 
        Invited: <b style="color:#06b6d4;">{len(df[df['status']=='invited'])}</b> · 
        Inactive: <b style="color:#ef4444;">{len(df[df['status']=='inactive'])}</b>
    </div>
    """, unsafe_allow_html=True)

    if filtered.empty:
        st.warning("Không tìm thấy user nào khớp")
        return

    for _, row in filtered.iterrows():
        status_color = {'active': '#0bbf8a', 'pending': '#f59e0b', 'inactive': '#ef4444', 'invited': '#06b6d4'}.get(row['status'], '#64748b')
        status_bg    = {'active': '#e6f9f3', 'pending': '#fef3c7', 'inactive': '#fef2f2', 'invited': '#cffafe'}.get(row['status'], '#f1f5f9')
        role_color   = {
            'SuperAdmin':   '#7c3aed',
            'CompanyAdmin': '#0bbf8a',
            'Accountant':   '#3b82f6',
            'Manager':      '#f59e0b',
        }.get(row['role'], '#64748b')

        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-radius:10px;padding:14px 18px;margin-bottom:10px;">
            <div style="display:flex;align-items:center;gap:12px;">
                <div style="width:42px;height:42px;border-radius:50%;background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;font-weight:800;display:flex;align-items:center;justify-content:center;flex-shrink:0;">
                    {row['initials'] or '??'}
                </div>
                <div style="flex:1;">
                    <div style="display:flex;align-items:center;gap:10px;margin-bottom:3px;flex-wrap:wrap;">
                        <span style="font-size:14px;font-weight:700;color:#0a1f14;">{row['full_name']}</span>
                        <span style="background:{role_color}20;color:{role_color};font-size:10px;font-weight:700;padding:3px 8px;border-radius:4px;">{row['role'] or 'Chưa có role'}</span>
                        <span style="background:{status_bg};color:{status_color};font-size:10px;font-weight:700;padding:3px 8px;border-radius:4px;">{row['status'].upper()}</span>
                    </div>
                    <div style="font-size:11px;color:#4d6b5e;">@{row['username']} · {row['email']}</div>
                    <div style="font-size:11px;color:#8bbfaa;margin-top:2px;">🏢 {row['companies'] or 'Chưa gán công ty'}</div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            if row['status'] == 'pending':
                if st.button("✅ Duyệt", key=f"approve_{row['id']}", use_container_width=True):
                    update_user_status(row['id'], 'active')
                    log_action(st.session_state.get("username", ""), "APPROVE_USER", row['username'])
                    st.cache_data.clear()
                    st.rerun()
        with c2:
            if row['status'] == 'active':
                if st.button("🔒 Khóa", key=f"lock_u_{row['id']}", use_container_width=True):
                    update_user_status(row['id'], 'inactive')
                    log_action(st.session_state.get("username", ""), "LOCK_USER", row['username'])
                    st.cache_data.clear()
                    st.rerun()
            elif row['status'] == 'inactive':
                if st.button("🔓 Mở", key=f"unlock_u_{row['id']}", use_container_width=True):
                    update_user_status(row['id'], 'active')
                    log_action(st.session_state.get("username", ""), "UNLOCK_USER", row['username'])
                    st.cache_data.clear()
                    st.rerun()
        with c3:
            role_opts = ["SuperAdmin", "CompanyAdmin", "Accountant", "Manager"]
            current_role = row['role'] if row['role'] in role_opts else "Manager"
            new_role = st.selectbox(
                "Đổi role",
                role_opts,
                index=role_opts.index(current_role),
                key=f"role_{row['id']}",
                label_visibility="collapsed"
            )
            if new_role != row['role']:
                if st.button("Lưu role", key=f"save_role_{row['id']}", use_container_width=True):
                    update_user_role(row['id'], new_role)
                    log_action(st.session_state.get("username", ""), "CHANGE_ROLE", f"{row['username']} → {new_role}")
                    st.cache_data.clear()
                    st.rerun()
        with c4:
            if st.button("🔑 Reset PW", key=f"pw_{row['id']}", use_container_width=True):
                reset_user_password(row['id'], "Reset@123")
                log_action(st.session_state.get("username", ""), "RESET_PW", row['username'])
                st.success("Password: Reset@123")
        with c5:
            if st.button("🗑 Xóa", key=f"del_u_{row['id']}", use_container_width=True):
                delete_user(row['id'])
                log_action(st.session_state.get("username", ""), "DELETE_USER", row['username'])
                st.cache_data.clear()
                st.rerun()


# ═══════════════════════════════════════════════════════════
# TAB 4: PHÂN QUYỀN (Bỏ expander, dùng card đẹp)
# ═══════════════════════════════════════════════════════════
def render_tab_permissions():
    st.markdown("""
    <div style="margin-bottom:20px;">
        <h3 style="margin:0;font-size:20px;font-weight:800;color:#0a1f14;">
            🔐 Phân quyền User × Công ty
        </h3>
        <p style="margin:6px 0 0;font-size:13px;color:#4d6b5e;">
            Gán hoặc bỏ gán user vào công ty
        </p>
    </div>
    """, unsafe_allow_html=True)

    users_df = fetch_all_users()
    companies_df = fetch_all_companies()

    if users_df.empty or companies_df.empty:
        st.info("Cần có ít nhất 1 user và 1 công ty")
        return

    # ═══════════════════════════════════════════════════════
    # CARD: FORM GÁN USER (thay cho expander)
    # ═══════════════════════════════════════════════════════
    st.markdown("""
    <div style="background:white;border:1.5px solid #d4ece4;border-radius:14px;padding:0;margin-bottom:24px;box-shadow:0 2px 12px rgba(11,191,138,.08);overflow:hidden;">
        <div style="background:linear-gradient(135deg,#078a63,#0bbf8a);padding:16px 24px;display:flex;align-items:center;gap:12px;">
            <div style="width:38px;height:38px;border-radius:10px;background:rgba(255,255,255,0.2);border:1.5px solid rgba(255,255,255,0.3);display:flex;align-items:center;justify-content:center;font-size:18px;">
                ➕
            </div>
            <div>
                <div style="font-size:15px;font-weight:800;color:white;">Gán user vào công ty</div>
                <div style="font-size:11px;color:rgba(255,255,255,0.85);margin-top:2px;">Chọn user và công ty để thiết lập quyền truy cập</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Form gán (không dùng expander)
    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        user_opts = {f"{row['full_name']} (@{row['username']}) - {row['role'] or 'No role'}": row['id']
                    for _, row in users_df[users_df['role'] != 'SuperAdmin'].iterrows()}
        if not user_opts:
            st.warning("Chưa có user nào để gán")
            return
        selected_user_label = st.selectbox("Chọn user", list(user_opts.keys()))
        selected_user_id = user_opts[selected_user_label]
    with c2:
        company_opts = {row['name']: row['id']
                       for _, row in companies_df[companies_df['status'] == 'active'].iterrows()}
        if not company_opts:
            st.warning("Chưa có công ty active")
            return
        selected_company_label = st.selectbox("Chọn công ty", list(company_opts.keys()))
        selected_company_id = company_opts[selected_company_label]
    with c3:
        st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
        if st.button("✓ Gán", use_container_width=True, type="primary"):
            if assign_user_company(selected_user_id, selected_company_id):
                log_action(st.session_state.get("username", ""), "ASSIGN_USER_COMPANY",
                          f"User {selected_user_id} → {selected_company_id}")
                st.success("Đã gán thành công!")
                st.cache_data.clear()
                st.rerun()

    # ═══════════════════════════════════════════════════════
    # MA TRẬN PHÂN QUYỀN
    # ═══════════════════════════════════════════════════════
    matrix_df = fetch_user_company_matrix()
    if matrix_df.empty:
        st.info("Chưa có phân quyền nào")
        return

    st.markdown("""
    <div style="margin-top:24px;margin-bottom:14px;">
        <h4 style="margin:0;font-size:16px;font-weight:800;color:#0a1f14;">
            📊 Ma trận phân quyền hiện tại
        </h4>
        <p style="margin:2px 0 0;font-size:11px;color:#4d6b5e;">
            Danh sách user đang có quyền truy cập vào từng công ty
        </p>
    </div>
    """, unsafe_allow_html=True)

    # Counter để đảm bảo key unique
    btn_counter = 0

    for comp_id in matrix_df['company_id'].unique():
        comp_data = matrix_df[matrix_df['company_id'] == comp_id]
        comp_name = comp_data.iloc[0]['company_name']

        st.markdown(f"""
        <div style="background:linear-gradient(135deg,#078a63,#0bbf8a);color:white;padding:10px 16px;border-radius:10px 10px 0 0;font-weight:700;font-size:13px;margin-top:14px;">
            🏢 {comp_name} · <span style="opacity:0.8;font-weight:500;">{len(comp_data)} thành viên</span>
        </div>
        """, unsafe_allow_html=True)

        for _, row in comp_data.iterrows():
            btn_counter += 1

            role_color = {
                'CompanyAdmin': '#0bbf8a',
                'Accountant':   '#3b82f6',
                'Manager':      '#f59e0b',
            }.get(row['role'], '#64748b')

            st.markdown(f"""
            <div style="background:white;border:1px solid #d4ece4;border-top:none;padding:10px 16px;display:flex;justify-content:space-between;align-items:center;">
                <div style="font-size:12px;">
                    <b style="color:#0a1f14;">{row['full_name']}</b> 
                    <span style="color:#8bbfaa;">· @{row['username']}</span>
                    <span style="background:{role_color}20;color:{role_color};font-size:10px;font-weight:700;padding:2px 8px;border-radius:4px;margin-left:8px;">{row['role'] or '—'}</span>
                </div>
            </div>
            """, unsafe_allow_html=True)

            if st.button("❌ Bỏ gán", key=f"unassign_btn_{btn_counter}"):
                unassign_user_company(row['user_id'], comp_id)
                log_action(st.session_state.get("username", ""), "UNASSIGN_USER_COMPANY",
                          f"User {row['username']} from {comp_id}")
                st.cache_data.clear()
                st.rerun()


# ═══════════════════════════════════════════════════════════
# TAB 5: AUDIT LOG
# ═══════════════════════════════════════════════════════════
def render_tab_audit():
    st.markdown("""
    <div style="margin-bottom:14px;">
        <h3 style="margin:0;font-size:18px;font-weight:700;color:#0a1f14;">📋 Audit Log</h3>
        <p style="margin:4px 0 0;font-size:12px;color:#4d6b5e;">Lịch sử toàn bộ hoạt động trên hệ thống</p>
    </div>
    """, unsafe_allow_html=True)

    df = fetch_audit_log(limit=200)
    if df.empty:
        st.info("Chưa có log nào")
        return

    c1, c2 = st.columns(2)
    with c1:
        user_filter = st.selectbox("User", ["Tất cả"] + sorted(df['username'].dropna().unique().tolist()))
    with c2:
        action_filter = st.selectbox("Action", ["Tất cả"] + sorted(df['action'].dropna().unique().tolist()))

    filtered = df.copy()
    if user_filter != "Tất cả":
        filtered = filtered[filtered['username'] == user_filter]
    if action_filter != "Tất cả":
        filtered = filtered[filtered['action'] == action_filter]

    st.markdown(f"""
    <div style="font-size:12px;color:#4d6b5e;margin:12px 0;">
        Hiển thị <b style="color:#078a63;">{len(filtered)}</b> / {len(df)} log gần nhất
    </div>
    """, unsafe_allow_html=True)

    csv = filtered.to_csv(index=False).encode('utf-8')
    st.download_button("📥 Export CSV", csv, file_name="audit_log.csv", mime="text/csv")

    for _, row in filtered.head(50).iterrows():
        action = str(row['action'] or '')
        action_color = '#0bbf8a'
        action_icon = '✓'
        if 'LOGIN' in action:
            action_color = '#3b82f6'; action_icon = '🔐'
        elif 'LOGOUT' in action:
            action_color = '#64748b'; action_icon = '👋'
        elif 'DELETE' in action or 'LOCK' in action:
            action_color = '#ef4444'; action_icon = '⚠️'
        elif 'CREATE' in action or 'APPROVE' in action or 'ACTIVATE' in action:
            action_color = '#0bbf8a'; action_icon = '✓'
        elif 'REGISTER' in action or 'INVITE' in action:
            action_color = '#f59e0b'; action_icon = '📝'

        time_str = row['created_at'].strftime("%d/%m/%Y %H:%M:%S") if pd.notna(row['created_at']) else ""

        st.markdown(f"""
        <div style="background:white;border:1px solid #d4ece4;border-left:3px solid {action_color};border-radius:6px;padding:10px 14px;margin-bottom:6px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;">
                <div style="flex:1;">
                    <span style="font-size:13px;font-weight:700;color:#0a1f14;">{action_icon} {row['username'] or 'system'}</span>
                    <span style="background:{action_color}20;color:{action_color};font-size:10px;font-weight:700;padding:2px 8px;border-radius:4px;margin-left:8px;">{action}</span>
                    <div style="font-size:11px;color:#4d6b5e;margin-top:3px;">{row['detail'] or '—'}</div>
                </div>
                <div style="font-size:10px;color:#8bbfaa;white-space:nowrap;">{time_str}</div>
            </div>
        </div>
        """, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════
def render():
    role = st.session_state.get("role", "")

    if role == "SuperAdmin":
        title = "🌐 Quản trị hệ thống"
        subtitle = "Quản lý toàn bộ công ty, người dùng và phân quyền trong hệ thống FIAM"
    else:
        title = "🏢 Quản trị công ty"
        subtitle = "Quản lý user trong công ty của bạn"

    if not st.session_state.get("selected_company_detail"):
        st.markdown(f"""
        <div class="page-title-wrap">
            <div>
                <div class="page-title">{title}</div>
                <div class="page-subtitle">{subtitle}</div>
            </div>
        </div>
        """, unsafe_allow_html=True)

    from pages.company_admin.invite_user import render_tab_invite

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "🏢 Công ty",
        "👥 Users",
        "✉️ Mời nhân viên",
        "🔐 Phân quyền",
        "📋 Audit Log",
    ])

    with tab1:
        render_tab_companies()
    with tab2:
        render_tab_users()
    with tab3:
        render_tab_invite()
    with tab4:
        render_tab_permissions()
    with tab5:
        render_tab_audit()
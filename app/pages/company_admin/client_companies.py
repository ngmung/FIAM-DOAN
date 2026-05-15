"""
Trang quản lý công ty khách hàng (client tenants).
Chỉ dành cho CompanyAdmin của workspace owner (company_type='owner').
"""
import streamlit as st
from services.db_service import get_db_connection


def _get_client_companies(owner_user_id: int, owner_company_id: str) -> list[dict]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT c.id, c.name, c.tax, c.city, c.industry,
                   c.status, c.created_at,
                   COALESCE(c.company_type, 'client') AS company_type,
                   (SELECT COUNT(*) FROM user_companies uc WHERE uc.company_id = c.id) AS member_count
            FROM companies c
            WHERE COALESCE(c.company_type, 'client') = 'client'
              AND c.owner_user_id = %s
              AND c.id != %s
            ORDER BY c.created_at DESC
            """,
            (owner_user_id, str(owner_company_id)),
        )
        return cur.fetchall() or []
    except Exception as e:
        st.error(f"Lỗi tải danh sách: {e}")
        return []
    finally:
        if conn:
            conn.close()


def _create_client_company(
    owner_user_id: int,
    name: str,
    tax: str,
    city: str,
    industry: str,
    phone: str,
    email: str,
) -> tuple[bool, str, str]:
    """Returns (ok, message, new_company_id)."""
    import re, time as _time
    name = name.strip()
    if not name:
        return False, "Tên công ty không được để trống.", ""

    words = re.sub(r"[^a-zA-ZÀ-ỹ0-9 ]", "", name).split()
    initials = "".join(w[0].upper() for w in words if w)[:6]
    year = str(_time.localtime().tm_year)
    company_id = f"{initials}{year}"

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        cur.execute("SELECT id FROM companies WHERE id = %s", (company_id,))
        if cur.fetchone():
            company_id = company_id[:8] + str(int(_time.time()))[-6:]

        if tax:
            cur.execute("SELECT id FROM companies WHERE tax = %s LIMIT 1", (tax.strip(),))
            if cur.fetchone():
                return False, "Mã số thuế đã tồn tại trong hệ thống.", ""

        cur.execute(
            """
            INSERT INTO companies
              (id, name, tax, city, industry, phone, email,
               status, company_type, owner_user_id, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', 'client', %s, NOW())
            """,
            (
                company_id, name, tax or None, city or None,
                industry or None, phone or None, email or None,
                owner_user_id,
            ),
        )
        cur.execute(
            "INSERT IGNORE INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (owner_user_id, company_id),
        )
        conn.commit()

        try:
            from tenant_workspace import ensure_company_workspace
            ensure_company_workspace(company_id)
        except Exception:
            pass

        return True, f"Đã tạo công ty khách hàng '{name}' ({company_id}).", company_id
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e), ""
    finally:
        if conn:
            conn.close()


_STATUS_LABEL = {
    "active":   ("✅ Hoạt động",  "#0d9373", "#d1fae5"),
    "pending":  ("⏳ Chờ duyệt",  "#92400e", "#fef3c7"),
    "inactive": ("⏸ Tạm dừng",   "#475569", "#f1f5f9"),
    "rejected": ("❌ Từ chối",    "#b91c1c", "#fee2e2"),
}


def render():
    co = st.session_state.get("company", {})
    co_type = co.get("company_type", "client") if isinstance(co, dict) else "client"
    user_id = st.session_state.get("user_id")

    # Guard: only owner can access this page
    if co_type != "owner":
        st.warning(
            "⛔ Trang này chỉ dành cho Workspace nội bộ. "
            "Bạn đang ở workspace khách hàng."
        )
        return

    st.markdown("""
    <div style="margin-bottom:8px;">
        <div style="font-size:22px;font-weight:900;color:#0f172a;">🏢 Công ty khách hàng</div>
        <div style="font-size:13px;color:#64748b;margin-top:4px;">
            Đây là danh sách doanh nghiệp khách hàng được quản lý bởi workspace nội bộ của bạn.
            Mỗi khách hàng có môi trường dữ liệu, pipeline và dashboard riêng biệt.
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── CREATE FORM ───────────────────────────────────────────
    with st.expander("➕ Thêm công ty khách hàng mới", expanded=False):
        st.markdown(
            '<div style="font-size:12px;color:#64748b;margin-bottom:12px;">'
            'Công ty được tạo sẽ tự động có <b>company_type = client</b> '
            'và gắn với workspace nội bộ của bạn.</div>',
            unsafe_allow_html=True,
        )
        c1, c2 = st.columns(2)
        with c1:
            f_name     = st.text_input("Tên công ty *", placeholder="VD: Công ty TNHH Thương Mại XYZ")
            f_tax      = st.text_input("Mã số thuế",    placeholder="0123456789")
            f_city     = st.text_input("Tỉnh / Thành phố")
        with c2:
            f_industry = st.text_input("Ngành nghề",    placeholder="VD: Thương mại, Sản xuất...")
            f_phone    = st.text_input("Điện thoại")
            f_email    = st.text_input("Email liên hệ")

        if st.button("✅ Tạo công ty khách hàng", type="primary", use_container_width=True):
            ok, msg, new_id = _create_client_company(
                owner_user_id=int(user_id),
                name=f_name, tax=f_tax, city=f_city,
                industry=f_industry, phone=f_phone, email=f_email,
            )
            if ok:
                st.success(msg)
                st.cache_data.clear()
                st.rerun()
            else:
                st.error(msg)

    st.markdown("---")

    # ── CLIENT LIST ───────────────────────────────────────────
    owner_company_id = co.get("id", "")
    clients = _get_client_companies(int(user_id), owner_company_id)

    if not clients:
        st.markdown("""
        <div style="text-align:center;padding:48px 24px;
             background:#f8fafc;border-radius:14px;border:1px dashed #cbd5e1;">
            <div style="font-size:40px;margin-bottom:12px;">🏢</div>
            <div style="font-size:16px;font-weight:800;color:#0f172a;">Chưa có công ty khách hàng</div>
            <div style="font-size:13px;color:#64748b;margin-top:6px;">
                Bấm <b>Thêm công ty khách hàng mới</b> ở trên để bắt đầu.
            </div>
        </div>
        """, unsafe_allow_html=True)
        return

    st.markdown(
        f'<div style="font-size:12px;color:#64748b;margin-bottom:12px;">'
        f'{len(clients)} công ty khách hàng</div>',
        unsafe_allow_html=True,
    )

    for co in clients:
        st_label, st_color, st_bg = _STATUS_LABEL.get(
            co.get("status", "active"), ("● Không xác định", "#64748b", "#f1f5f9")
        )
        created = co["created_at"].strftime("%d/%m/%Y") if co.get("created_at") else "—"
        members = co.get("member_count", 0)

        st.markdown(f"""
        <div style="background:white;border:1px solid #e2e8f0;border-radius:12px;
             padding:16px 20px;margin-bottom:10px;
             display:flex;align-items:center;gap:16px;
             box-shadow:0 1px 3px rgba(15,23,42,0.05);">
            <div style="width:40px;height:40px;border-radius:10px;
                 background:#ede9fe;display:flex;align-items:center;
                 justify-content:center;font-size:18px;flex-shrink:0;">🏢</div>
            <div style="flex:1;min-width:0;">
                <div style="font-size:14px;font-weight:800;color:#0f172a;">{co['name']}</div>
                <div style="font-size:11px;color:#64748b;margin-top:2px;">
                    #{co['id']}
                    {f" · {co['tax']}" if co.get('tax') else ""}
                    {f" · {co['city']}" if co.get('city') else ""}
                    {f" · {co['industry']}" if co.get('industry') else ""}
                    · {members} thành viên · Tạo {created}
                </div>
            </div>
            <span style="background:{st_bg};color:{st_color};font-size:11px;
                font-weight:700;padding:3px 10px;border-radius:999px;
                white-space:nowrap;">{st_label}</span>
        </div>
        """, unsafe_allow_html=True)

"""Legacy Streamlit auth/UI module — not imported by Flask API runtime."""
import logging
import mysql.connector
from mysql.connector import Error
import re as _re_auth
from services.db_service import get_env
from services.security_service import hash_password, verify_password

logger = logging.getLogger(__name__)


# Helper: strip leading whitespace để Markdown không hiểu là code block
def _md_clean(html):
    return _re_auth.sub(r'^[ \t]+', '', html, flags=_re_auth.MULTILINE)


# ── CẤU HÌNH KẾT NỐI MySQL ──────────────────────────────────
DB_CONFIG = {
    "host":     get_env("DB_HOST", "db"),
    "port":     int(get_env("DB_PORT", "3306")),
    "user":     get_env("DB_USER", "root"),
    "password": get_env("DB_PASSWORD", ""),
    "database": get_env("DB_NAME", "fiam_db"),
}

# ── MÀU SẮC TEAL — đồng bộ landing page ────────────────────
TEAL       = "#0bbf8a"
TEAL2      = "#09a878"
TEAL3      = "#078a63"
TEAL_DARK  = "#0a2218"
TEAL_DARK2 = "#0d2d20"

_FRONTEND_BASE = str(get_env("FRONTEND_URL") or get_env("APP_URL") or "http://localhost:5173").rstrip("/")
LOGIN_URL    = f"{_FRONTEND_BASE}/login"
REGISTER_URL = f"{_FRONTEND_BASE}/register"


# ══════════════════════════════════════════════════════════════
# MENU STRUCTURE — theo nhóm cho từng role
# ══════════════════════════════════════════════════════════════
SUPERADMIN_SECTIONS = [
    ("",            ["Tổng quan"]),
    ("HỆ THỐNG",    ["Yêu cầu đăng ký", "Công ty", "Người dùng", "Phân quyền"]),
    ("PHÂN TÍCH",   ["AI & Insight", "Benchmark"]),
    ("VẬN HÀNH",    ["Cảnh báo", "Audit Log"]),
    ("CẤU HÌNH",    ["Cấu hình hệ thống", "Sao lưu dữ liệu"]),
    ("CÁ NHÂN",     ["Hồ sơ"]),
]

COMPANY_ADMIN_SECTIONS = [
    ("",           ["Tổng quan"]),
    ("DỮ LIỆU",   ["Upload dữ liệu", "Trạng thái xử lý"]),
    ("NGHIỆP VỤ", ["Công nợ", "Rủi ro khách hàng", "Dự báo doanh thu"]),
    ("AI",         ["AI Insights"]),
    ("BÁO CÁO",   ["Báo cáo"]),
    ("QUẢN TRỊ",  ["Nhân viên", "Cấu hình công ty"]),
    ("CÁ NHÂN",   ["Thông tin cá nhân"]),
]

# Flat list cho routing validation — CompanyAdmin (owner) gets extra page
ROLE_PAGES = {
    "SuperAdmin": [p for _, pages in SUPERADMIN_SECTIONS for p in pages],
    "CompanyAdmin": [p for _, pages in COMPANY_ADMIN_SECTIONS for p in pages] + ["Công ty khách hàng"],
    "Accountant": [
        "Tổng quan",
        "Công nợ",
        "Rủi ro khách hàng",
        "Dự báo doanh thu",
        "Thông tin cá nhân",
    ],
    "Manager": [
        "Tổng quan",
        "Công nợ",
        "Rủi ro khách hàng",
        "Dự báo doanh thu",
        "AI Insights",
        "Báo cáo",
        "Thông tin cá nhân",
    ],
}

PAGE_ICONS = {
    # ── ROLE HEADERS ──
    "Quản trị hệ thống":   "🌐",
    "Quản trị công ty":    "🏢",

    # ── MỤC ĐƠN ──
    "Tổng quan":           "🏠",

    # ── HỆ THỐNG ──
    "Yêu cầu đăng ký":     "📥",
    "Công ty":             "🏢",
    "Người dùng":          "👥",
    "Phân quyền":          "🔐",

    # ── PHÂN TÍCH ──
    "AI & Insight":        "🤖",
    "Benchmark":           "📈",

    # ── VẬN HÀNH ──
    "Cảnh báo":            "🚨",
    "Audit Log":           "📋",

    # ── CẤU HÌNH ──
    "Cấu hình hệ thống":   "⚙️",
    "Sao lưu dữ liệu":     "💾",

    # ── CÁ NHÂN ──
    "Hồ sơ":               "👤",
    "Thông tin cá nhân":   "👤",

    # ── COMPANY ROLES (giữ lại để dùng cho CompanyAdmin/Manager/Accountant) ──
    "Phân tích doanh thu": "📈",
    "Rủi ro khách hàng":   "⚠️",
    "Ưu tiên thu hồi":     "🎯",
    "Giải thích SHAP":     "🔍",
    "Phân khúc KH":        "👥",
    "Benchmark Spark":     "⚡",

    # ── COMPANY ADMIN WORKSPACE ──
    "Upload dữ liệu":        "📤",
    "Trạng thái xử lý":     "⚙️",
    "Công nợ":               "📋",
    "Dự báo doanh thu":      "📈",
    "AI Insights":           "🤖",
    "Báo cáo":               "📄",
    "Nhân viên":             "👥",
    "Cấu hình công ty":      "⚙️",
    "Công ty khách hàng":    "🏢",  # Owner-only: manage client tenants
}

ROLE_LABELS = {
    "SuperAdmin":   "Quản trị hệ thống",
    "CompanyAdmin": "Quản trị viên Workspace",
    "Accountant":   "Kế toán",
    "Manager":      "Quản lý",
}


# ══════════════════════════════════════════════════════════════
# DATABASE FUNCTIONS
# ══════════════════════════════════════════════════════════════
def get_connection():
    try:
        return mysql.connector.connect(**DB_CONFIG)
    except Error as e:
        logger.error("Lỗi kết nối MySQL: %s", e)
        return None


def get_user(username):
    conn = get_connection()
    if not conn:
        return None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM users WHERE username = %s AND status = 'active'",
            (username,)
        )
        return cursor.fetchone()
    finally:
        conn.close()


def get_user_by_email(email):
    conn = get_connection()
    if not conn:
        return None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        return cursor.fetchone()
    finally:
        conn.close()


_CO_COLS = """
    c.id, c.name, c.tax, c.city, c.industry, c.email, c.phone,
    c.status, c.owner_user_id, c.created_at,
    COALESCE(c.company_type, 'client') AS company_type
"""


def log_action(username, action, detail=""):
    conn = get_connection()
    if not conn:
        return
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO audit_log (username, action, detail) VALUES (%s,%s,%s)",
            (username, action, detail)
        )
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()


import streamlit as st  # noqa: E402 — legacy Streamlit UI below; not used by Flask API


def _commit_company_to_session(
    selected: dict,
    all_companies: list,
    username: str = "",
    action: str = "SELECT_COMPANY",
):
    """
    Set session_state for company context — always call this instead of
    setting st.session_state['company'] directly, so company_type and
    owner_company_name are always consistent.
    """
    st.session_state["step"]       = "dashboard"
    st.session_state["company"]    = selected
    st.session_state["company_id"] = selected.get("id")

    if selected.get("company_type") == "client":
        owner = next(
            (c for c in all_companies if c.get("company_type") == "owner"),
            None,
        )
        st.session_state["owner_company_name"] = owner["name"] if owner else ""
    else:
        st.session_state["owner_company_name"] = ""

    if username:
        log_action(username, action, selected["name"])

def get_companies_by_user(user_id):
    conn = get_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT role FROM users WHERE id = %s", (user_id,))
        user = cursor.fetchone()
        if not user:
            return []

        if user["role"] == "SuperAdmin":
            cursor.execute(
                f"SELECT {_CO_COLS} FROM companies c "
                f"WHERE c.status = 'active' "
                f"ORDER BY c.company_type DESC, c.name"
            )
        else:
            cursor.execute(
                f"""
                SELECT {_CO_COLS}
                FROM companies c
                JOIN user_companies uc ON c.id = uc.company_id
                WHERE uc.user_id = %s AND c.status = 'active'
                ORDER BY c.company_type DESC, c.name
                """,
                (user_id,),
            )
        return cursor.fetchall()
    except Exception:
        return []
    finally:
        conn.close()


def register_user(username, password, full_name, email, role, initials):
    """Đăng ký user thông thường (không kèm công ty) — giữ lại để Google OAuth dùng."""
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối database!"
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (username, password, full_name, email, role, initials, status) "
            "VALUES (%s,%s,%s,%s,%s,%s,'pending')",
            (username, hash_password(password), full_name, email, role, initials)
        )
        conn.commit()
        return True, "Đăng ký thành công!"
    except Error as e:
        if "Duplicate entry" in str(e):
            return False, "Tên đăng nhập hoặc email đã tồn tại!"
        return False, f"Lỗi: {e}"
    finally:
        conn.close()


# ══════════════════════════════════════════════════════════════
# ⭐ ĐĂNG KÝ DOANH NGHIỆP DÙNG THỬ — Tạo company + admin + link
# ══════════════════════════════════════════════════════════════
def _gen_company_code(cursor, company_name, year=None):
    """
    Sinh mã công ty thông minh từ tên + năm dữ liệu.

    Quy tắc:
      - Bỏ các tiền tố thường gặp: "Công ty", "TNHH", "Cổ phần", "CP", "CTY"...
      - Lấy chữ cái ĐẦU của mỗi từ còn lại (viết hoa, không dấu)
      - Nối với năm
      - Nếu trùng → thêm hậu tố A, B, C...

    Ví dụ:
      "Công ty TNHH Sang Phát"        → SP2025
      "Công ty Cổ phần MK Solutions"  → MS2025
      "Sang Phát" (đã có SP2025)      → SP2025A

    Note: Mặc định year=2025 vì dữ liệu phân tích đang là 2025.
          Nếu sau này chuyển sang dữ liệu 2026, đổi lại default year ở đây.
    """
    import unicodedata

    if year is None:
        year = 2025  # Đồng bộ với năm dữ liệu phân tích

    # ── Bước 1: Bỏ dấu tiếng Việt ──
    nfkd = unicodedata.normalize('NFKD', company_name)
    no_accent = ''.join(c for c in nfkd if not unicodedata.combining(c))
    no_accent = no_accent.replace('đ', 'd').replace('Đ', 'D')

    # ── Bước 2: Bỏ các tiền tố loại hình DN ──
    prefixes_to_strip = [
        'cong ty tnhh mtv', 'cong ty tnhh', 'cong ty co phan', 'cong ty cp',
        'cong ty', 'cty tnhh', 'cty cp', 'cty',
        'doanh nghiep tu nhan', 'dntn',
        'ho kinh doanh', 'hkd',
        'tnhh', 'co phan', 'cp',
    ]
    text_lower = no_accent.lower().strip()
    for pfx in prefixes_to_strip:
        if text_lower.startswith(pfx + ' '):
            text_lower = text_lower[len(pfx):].strip()
            break

    # ── Bước 3: Lấy chữ cái đầu của mỗi từ ──
    words = [w for w in text_lower.split() if w]
    if not words:
        # Fallback nếu tên rỗng sau khi strip
        initials = "CTY"
    else:
        initials = ''.join(w[0].upper() for w in words if w[0].isalpha())
        if not initials:
            initials = "CTY"
        # Giới hạn 4 ký tự để tránh code quá dài
        initials = initials[:4]

    base_code = f"{initials}{year}"

    # ── Bước 4: Check trùng, thêm hậu tố nếu cần ──
    cursor.execute(
        "SELECT id FROM companies WHERE id LIKE %s",
        (f"{base_code}%",)
    )
    existing = {row[0] if isinstance(row, tuple) else row.get("id")
                for row in cursor.fetchall()}

    if base_code not in existing:
        return base_code

    # Trùng → thêm A, B, C...
    for suffix_char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        candidate = f"{base_code}{suffix_char}"
        if candidate not in existing:
            return candidate

    # Cực hiếm: trùng quá 26 lần → thêm timestamp
    import time
    return f"{base_code}{int(time.time()) % 1000}"


def register_company_admin(
    username, password, full_name, email, phone, initials,
    company_name, tax, business_type, industry, city
):
    """
    Đăng ký doanh nghiệp dùng thử FIAM.
    Tạo đồng thời 3 record trong 1 transaction:
      1. companies      (status='pending')
      2. users          (role='CompanyAdmin', status='pending')
      3. user_companies (link user ↔ company)
    Nếu bất kỳ bước nào lỗi → rollback toàn bộ.

    Returns: (success: bool, message: str)
    """
    conn = get_connection()
    if not conn:
        return False, "Lỗi kết nối database!"

    try:
        conn.start_transaction()
        cursor = conn.cursor()

        # ── BƯỚC 1: Check trùng lặp trước khi insert ──────────
        cursor.execute(
            "SELECT id FROM users WHERE username = %s OR email = %s",
            (username, email)
        )
        if cursor.fetchone():
            conn.rollback()
            return False, "Tên đăng nhập hoặc email đã được sử dụng!"

        cursor.execute("SELECT id FROM companies WHERE tax = %s", (tax,))
        if cursor.fetchone():
            conn.rollback()
            return False, f"Mã số thuế {tax} đã được đăng ký!"

        # ── BƯỚC 2: Sinh mã công ty thông minh ──────────────────
        # companies.id = varchar(20)  → tự sinh code dạng SP2026, MKS2026
        # users.id     = int auto_increment → để DB tự cấp
        new_company_id = _gen_company_code(cursor, company_name)

        # ── BƯỚC 3: INSERT companies (status='pending') ───────
        # Ghép business_type vào industry để giữ thông tin loại hình DN.
        # (Vì bảng companies không có cột business_type riêng.)
        industry_full = f"{business_type} | {industry}" if business_type else industry
        cursor.execute(
            """INSERT INTO companies
               (id, name, tax, city, phone, email, industry, customers, status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 'pending')""",
            (new_company_id, company_name, tax, city, phone, email, industry_full)
        )

        # ── BƯỚC 4: INSERT users (role='CompanyAdmin', status='pending') ──
        # users.id là int auto_increment → KHÔNG truyền id, để DB tự cấp
        # users.phone đã có sẵn (varchar(20)) → insert thẳng
        cursor.execute(
            """INSERT INTO users
               (username, password, full_name, email, phone, role, initials, status)
               VALUES (%s, %s, %s, %s, %s, 'CompanyAdmin', %s, 'pending')""",
            (username, hash_password(password), full_name, email, phone, initials)
        )
        new_user_id = cursor.lastrowid  # lấy id vừa tạo

        # ── BƯỚC 5: INSERT user_companies (link) ──────────────
        cursor.execute(
            "INSERT INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (new_user_id, new_company_id)
        )

        conn.commit()
        return True, (
            f"Đăng ký thành công! Yêu cầu của bạn đã được gửi đến SuperAdmin. "
            f"FIAM sẽ gửi email tới {email} khi tài khoản được duyệt."
        )

    except Error as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if "Duplicate entry" in str(e):
            return False, "Thông tin trùng lặp — vui lòng kiểm tra lại tên đăng nhập, email hoặc mã số thuế!"
        return False, f"Lỗi đăng ký: {e}"
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return False, f"Lỗi không xác định: {e}"
    finally:
        try:
            conn.close()
        except Exception:
            pass


def create_google_user(email, full_name):
    conn = get_connection()
    if not conn:
        return None
    try:
        parts    = full_name.split()
        initials = (parts[0][0] + parts[-1][0]).upper() if len(parts) >= 2 else full_name[:2].upper()
        username = email.split("@")[0]
        cursor   = conn.cursor()
        cursor.execute(
            "INSERT IGNORE INTO users (username, password, full_name, email, role, initials, status) "
            "VALUES (%s,%s,%s,%s,%s,%s,'pending')",
            (username, hash_password("google_oauth_account"), full_name, email, "Manager", initials)
        )
        conn.commit()
        return {
            "username": username, "full_name": full_name,
            "email": email, "role": "Manager",
            "initials": initials, "status": "pending"
        }
    except Error as e:
        logger.error("Lỗi tạo user Google: %s", e)
        return None
    finally:
        conn.close()


def _set_session(user, username):
    st.session_state["logged_in"] = True
    st.session_state["username"]  = username
    st.session_state["user_id"]   = user["id"]
    st.session_state["role"]      = user["role"]
    st.session_state["name"]      = user["full_name"]
    st.session_state["initials"]  = user["initials"]
    st.session_state["customers"] = None
    if user["role"] == "SuperAdmin":
        st.session_state["step"]               = "dashboard"
        st.session_state["owner_company_name"] = ""
        st.session_state["company"] = {
            "id": "ALL", "name": "Tất cả công ty",
            "company_type": "owner",
            "tax": "", "city": "", "customers": 0,
        }
    else:
        st.session_state["step"] = "choose_company"


# ══════════════════════════════════════════════════════════════
# CSS BASE — dùng CHỈ cho login / company select (không có sidebar)
# ══════════════════════════════════════════════════════════════
BASE_STYLE = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@300;400;500;600;700;800;900&display=swap');
* {{ font-family: 'Be Vietnam Pro', sans-serif !important; }}
.stApp {{ background: #f2fbf7 !important; }}
[data-testid="stAppViewContainer"] {{ background: #f2fbf7 !important; }}
[data-testid="stHeader"] {{ display: none !important; }}
section[data-testid="stSidebar"] {{ display: none !important; }}
.block-container {{ padding: 0 !important; }}
div[data-testid="stForm"] {{
    background: transparent !important;
    border: none !important;
    padding: 0 !important;
    box-shadow: none !important;
}}
.stTextInput input {{
    height: 42px !important;
    border-radius: 8px !important;
    border: 1.5px solid #d4ece4 !important;
    font-size: 13px !important;
    padding: 0 12px !important;
    background: #f2fbf7 !important;
}}
.stTextInput input:focus {{
    border-color: {TEAL} !important;
    box-shadow: 0 0 0 3px rgba(11,191,138,0.1) !important;
    background: white !important;
}}
div[data-testid="stForm"] button[kind="primaryFormSubmit"] {{
    width: 100% !important;
    height: 44px !important;
    background: linear-gradient(135deg, {TEAL3}, {TEAL}) !important;
    color: white !important;
    border: none !important;
    border-radius: 8px !important;
    font-size: 14px !important;
    font-weight: 700 !important;
}}
</style>
"""


STACK_SVG = """<svg viewBox="0 0 24 24" width="22" height="22" fill="none" xmlns="http://www.w3.org/2000/svg">
  <path d="M12 2L2 7l10 5 10-5-10-5z" fill="white"/>
  <path d="M2 12l10 5 10-5" stroke="white" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M2 17l10 5 10-5" stroke="white" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""


def _logo_header(subtitle="Financial Analytics Platform"):
    return f"""
    <div style="background:linear-gradient(135deg,{TEAL3},{TEAL});
         border-radius:14px 14px 0 0;padding:24px 32px;text-align:center;">
        <div style="display:inline-flex;align-items:center;gap:10px;margin-bottom:6px;">
            <div style="width:38px;height:38px;background:rgba(255,255,255,0.2);border-radius:10px;
                 display:flex;align-items:center;justify-content:center;
                 border:1.5px solid rgba(255,255,255,0.3);">
                {STACK_SVG}
            </div>
            <span style="color:white;font-size:20px;font-weight:800;">FIAM</span>
        </div>
        <div style="color:rgba(255,255,255,0.75);font-size:12px;">{subtitle}</div>
    </div>
    """


def _card_footer():
    return """
    <div style="background:white;border-radius:0 0 14px 14px;padding:14px 32px;
         border:1px solid #d4ece4;border-top:1px solid #e6f9f3;text-align:center;">
        <span style="font-size:11px;color:#8bbfaa;">© 2025 FIAM · Financial Analytics Platform</span>
    </div>
    """


# ══════════════════════════════════════════════════════════════
# TRANG ĐĂNG NHẬP
# ══════════════════════════════════════════════════════════════
def show_login_page():
    st.markdown(BASE_STYLE, unsafe_allow_html=True)
    params = st.query_params

    # 1. Login từ HTML form
    if params.get("username") and params.get("password") and not params.get("action"):
        username = params.get("username", "").strip()
        password = params.get("password", "").strip()
        st.query_params.clear()
        user = get_user(username)
        if user and verify_password(password, user.get("password")):
            _set_session(user, username)
            log_action(username, "LOGIN", f"Đăng nhập thành công — role: {user['role']}")
            st.rerun()
        else:
            st.markdown(
                f'<meta http-equiv="refresh" content="0;url={LOGIN_URL}?error=wrong_password">',
                unsafe_allow_html=True
            )
            st.stop()
        return

    # 2. ⭐ ĐĂNG KÝ DOANH NGHIỆP DÙNG THỬ từ register.html
    if params.get("action") == "register_company":
        # ── Lấy thông tin công ty ──
        company_name  = params.get("company_name", "").strip()
        tax           = params.get("tax", "").strip()
        business_type = params.get("business_type", "").strip()
        industry      = params.get("industry", "").strip()
        city          = params.get("city", "").strip()

        # ── Lấy thông tin người quản trị đầu tiên ──
        ho_dem    = params.get("ho_dem", "").strip()
        ten       = params.get("ten", "").strip()
        email     = params.get("email", "").strip()
        phone     = params.get("phone", "").strip()
        username  = params.get("username", "").strip()
        password  = params.get("password", "")

        # ── Tính full_name + initials ──
        full_name = f"{ho_dem} {ten}".strip()
        parts     = full_name.split()
        if len(parts) >= 2:
            initials = (parts[0][0] + parts[-1][0]).upper()
        else:
            initials = full_name[:2].upper() if full_name else "??"

        st.query_params.clear()

        # ── Validate cơ bản (chống request rỗng) ──
        if not all([company_name, tax, username, password, email, full_name]):
            _, col, _ = st.columns([1, 1.1, 1])
            with col:
                st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
                st.markdown(_logo_header("Đăng ký doanh nghiệp"), unsafe_allow_html=True)
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;border-radius:0 0 14px 14px;">
                    <div style="font-size:48px;margin-bottom:16px;">⚠️</div>
                    <div style="font-size:18px;font-weight:700;color:#dc2626;margin-bottom:8px;">Thiếu thông tin bắt buộc</div>
                    <div style="font-size:14px;color:#4d6b5e;margin-bottom:24px;">Vui lòng quay lại trang đăng ký và điền đầy đủ.</div>
                    <a href="{REGISTER_URL}" style="display:inline-block;padding:12px 32px;
                       background:linear-gradient(135deg,{TEAL3},{TEAL});color:white;
                       border-radius:8px;font-size:14px;font-weight:600;text-decoration:none;">
                        Quay lại đăng ký →
                    </a>
                </div>
                """, unsafe_allow_html=True)
            st.stop()
            return

        # ── Gọi function đăng ký doanh nghiệp ──
        success, msg = register_company_admin(
            username=username,
            password=password,
            full_name=full_name,
            email=email,
            phone=phone,
            initials=initials,
            company_name=company_name,
            tax=tax,
            business_type=business_type,
            industry=industry,
            city=city,
        )

        # ── Hiển thị kết quả ──
        _, col, _ = st.columns([1, 1.1, 1])
        with col:
            st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
            st.markdown(_logo_header("Đăng ký doanh nghiệp"), unsafe_allow_html=True)

            if success:
                log_action(
                    username, "REGISTER_COMPANY",
                    f"Công ty: {company_name} (MST: {tax}) — Admin: {email}"
                )
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;border-radius:0 0 14px 14px;">
                    <div style="width:80px;height:80px;margin:0 auto 20px;background:#e6f9f3;
                         border-radius:50%;display:flex;align-items:center;justify-content:center;
                         border:3px solid {TEAL};font-size:40px;color:{TEAL3};">✓</div>
                    <div style="font-size:22px;font-weight:700;color:{TEAL3};margin-bottom:12px;">
                        Đăng ký thành công!
                    </div>
                    <div style="font-size:14px;color:#4d6b5e;line-height:1.7;margin-bottom:20px;">
                        Yêu cầu của bạn đã được gửi đến <b>SuperAdmin</b>.<br>
                        FIAM sẽ gửi email khi tài khoản được duyệt.
                    </div>
                    <div style="background:#e6f9f3;border:1px solid #d4ece4;border-radius:10px;
                         padding:14px 18px;text-align:left;font-size:13px;color:#4d6b5e;
                         line-height:1.8;margin-bottom:20px;">
                        <b style="color:{TEAL3};">📧 Email xác nhận</b> đã gửi tới <b>{email}</b><br>
                        <b style="color:{TEAL3};">🏢 Workspace</b>: <b>{company_name}</b><br>
                        <b style="color:{TEAL3};">⏱ Thời gian duyệt</b>: thông thường 1–2 ngày làm việc
                    </div>
                    <a href="{LOGIN_URL}" style="display:inline-block;padding:12px 32px;
                       background:linear-gradient(135deg,{TEAL3},{TEAL});color:white;
                       border-radius:8px;font-size:14px;font-weight:600;text-decoration:none;">
                        ← Về trang đăng nhập
                    </a>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;border-radius:0 0 14px 14px;">
                    <div style="font-size:48px;margin-bottom:16px;">❌</div>
                    <div style="font-size:18px;font-weight:700;color:#dc2626;margin-bottom:8px;">
                        Đăng ký thất bại
                    </div>
                    <div style="font-size:14px;color:#4d6b5e;margin-bottom:24px;">{msg}</div>
                    <a href="{REGISTER_URL}" style="display:inline-block;padding:12px 32px;
                       background:linear-gradient(135deg,{TEAL3},{TEAL});color:white;
                       border-radius:8px;font-size:14px;font-weight:600;text-decoration:none;">
                        Thử lại →
                    </a>
                </div>
                """, unsafe_allow_html=True)
        st.stop()
        return

    # 2b. (Backward compat) Đăng ký user đơn giản — giữ lại nếu link cũ còn dùng
    if params.get("action") == "register":
        ho_dem    = params.get("ho_dem", "").strip()
        ten       = params.get("ten", "").strip()
        email     = params.get("email", "").strip()
        username  = params.get("username", "").strip()
        password  = params.get("password", "")
        full_name = f"{ho_dem} {ten}".strip()
        parts     = full_name.split()
        initials  = (parts[0][0] + parts[-1][0]).upper() if len(parts) >= 2 else full_name[:2].upper()
        st.query_params.clear()
        success, msg = register_user(username, password, full_name, email, "Manager", initials)
        _, col, _ = st.columns([1, 1.1, 1])
        with col:
            st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
            st.markdown(_logo_header("Tạo tài khoản"), unsafe_allow_html=True)
            if success:
                log_action(username, "REGISTER", f"Đăng ký thành công: {email}")
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;">
                    <div style="font-size:48px;margin-bottom:16px;">✅</div>
                    <div style="font-size:18px;font-weight:700;color:#0a1f14;margin-bottom:8px;">Đăng ký thành công!</div>
                    <div style="font-size:14px;color:#4d6b5e;line-height:1.7;margin-bottom:24px;">
                        Tài khoản <b>{username}</b> đã được tạo.<br>
                        Vui lòng chờ Admin xét duyệt trước khi đăng nhập.
                    </div>
                    <a href="{LOGIN_URL}" style="display:inline-block;padding:12px 32px;
                       background:linear-gradient(135deg,{TEAL3},{TEAL});color:white;
                       border-radius:8px;font-size:14px;font-weight:600;text-decoration:none;">
                        Về trang đăng nhập →
                    </a>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;">
                    <div style="font-size:48px;margin-bottom:16px;">❌</div>
                    <div style="font-size:18px;font-weight:700;color:#dc2626;margin-bottom:8px;">Đăng ký thất bại</div>
                    <div style="font-size:14px;color:#4d6b5e;margin-bottom:24px;">{msg}</div>
                    <a href="{REGISTER_URL}" style="display:inline-block;padding:12px 32px;
                       background:linear-gradient(135deg,{TEAL3},{TEAL});color:white;
                       border-radius:8px;font-size:14px;font-weight:600;text-decoration:none;">
                        Thử lại →
                    </a>
                </div>
                """, unsafe_allow_html=True)
            st.markdown(_card_footer(), unsafe_allow_html=True)
        st.stop()
        return

    # 3. Google OAuth callback
    if params.get("google_login") == "1":
        email = params.get("email", "")
        name  = params.get("name", "")
        user  = get_user_by_email(email)
        st.query_params.clear()
        if user and user["status"] == "active":
            _set_session(user, user["username"])
            st.rerun()
        elif user and user["status"] == "pending":
            _, col, _ = st.columns([1, 1.1, 1])
            with col:
                st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
                st.markdown(_logo_header(), unsafe_allow_html=True)
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;">
                    <div style="font-size:48px;margin-bottom:16px;">⏳</div>
                    <div style="font-size:16px;font-weight:700;color:#0a1f14;margin-bottom:8px;">Tài khoản đang chờ duyệt</div>
                    <div style="font-size:14px;color:#4d6b5e;margin-bottom:24px;">Vui lòng chờ Admin xét duyệt.</div>
                    <a href="{LOGIN_URL}" style="color:{TEAL};font-weight:600;text-decoration:none;">← Về trang đăng nhập</a>
                </div>
                """, unsafe_allow_html=True)
                st.markdown(_card_footer(), unsafe_allow_html=True)
        else:
            create_google_user(email, name)
            _, col, _ = st.columns([1, 1.1, 1])
            with col:
                st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
                st.markdown(_logo_header(), unsafe_allow_html=True)
                st.markdown(f"""
                <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;">
                    <div style="font-size:48px;margin-bottom:16px;">✅</div>
                    <div style="font-size:16px;font-weight:700;color:#0a1f14;margin-bottom:8px;">Tài khoản Google đã được tạo!</div>
                    <div style="font-size:14px;color:#4d6b5e;margin-bottom:24px;">Vui lòng chờ Admin xét duyệt.</div>
                    <a href="{LOGIN_URL}" style="color:{TEAL};font-weight:600;text-decoration:none;">← Về trang đăng nhập</a>
                </div>
                """, unsafe_allow_html=True)
                st.markdown(_card_footer(), unsafe_allow_html=True)
        st.stop()
        return

    # 4. Form Streamlit trực tiếp (fallback)
    _, col, _ = st.columns([1, 1.1, 1])
    with col:
        st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
        st.markdown(_logo_header("Dành cho SuperAdmin"), unsafe_allow_html=True)
        st.markdown(f"""
        <div style="background:white;padding:20px 32px 8px;
             border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;text-align:center;">
            <div style="font-size:13px;color:#4d6b5e;margin-bottom:8px;">Cổng quản trị nội bộ</div>
            <a href="{LOGIN_URL}" style="display:inline-block;padding:10px 24px;
               background:linear-gradient(135deg,{TEAL3},{TEAL});color:white;border-radius:8px;
               font-size:13px;font-weight:600;text-decoration:none;margin-bottom:16px;">
                → Vào trang đăng nhập chính thức
            </a>
        </div>
        <div style="background:white;padding:8px 32px;
             border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;">
            <div style="font-size:12px;color:#8bbfaa;text-align:center;padding:8px 0 4px;">
                Hoặc đăng nhập trực tiếp
            </div>
        </div>
        """, unsafe_allow_html=True)
        with st.form("login_form"):
            st.markdown('<div style="background:white;padding:0 32px 24px;border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;">', unsafe_allow_html=True)
            st.markdown('<p style="font-size:12px;color:#4d6b5e;margin-bottom:4px;font-weight:500;">Tên đăng nhập</p>', unsafe_allow_html=True)
            username = st.text_input("user", placeholder="Nhập tên đăng nhập", label_visibility="collapsed")
            st.markdown('<p style="font-size:12px;color:#4d6b5e;margin-bottom:4px;font-weight:500;margin-top:12px;">Mật khẩu</p>', unsafe_allow_html=True)
            password = st.text_input("pass", type="password", placeholder="Nhập mật khẩu", label_visibility="collapsed")
            st.markdown('<div style="height:8px"></div>', unsafe_allow_html=True)
            submitted = st.form_submit_button("ĐĂNG NHẬP", use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
            if submitted:
                user = get_user(username)
                if user and verify_password(password, user.get("password")):
                    _set_session(user, username)
                    log_action(username, "LOGIN", f"Đăng nhập trực tiếp — role: {user['role']}")
                    st.rerun()
                else:
                    st.error("❌ Tên đăng nhập hoặc mật khẩu không đúng!")
        st.markdown(f"""
        <div style="background:white;padding:0 32px 20px;
             border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;
             text-align:center;font-size:13px;color:#4d6b5e;">
            Chưa có tài khoản?
            <a href="{REGISTER_URL}" style="color:{TEAL};font-weight:600;text-decoration:none;">
                Đăng ký ngay →
            </a>
        </div>
        """, unsafe_allow_html=True)
        st.markdown(_card_footer(), unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════
# TRANG CHỌN CÔNG TY
# ══════════════════════════════════════════════════════════════
def show_company_select():
    st.markdown(BASE_STYLE, unsafe_allow_html=True)
    name     = st.session_state.get("name", "")
    initials = st.session_state.get("initials", "??")
    role     = st.session_state.get("role", "")
    user_id  = st.session_state.get("user_id")
    username = st.session_state.get("username", "")

    companies = get_companies_by_user(user_id) if user_id else []

    if len(companies) == 1:
        _commit_company_to_session(companies[0], companies, username)
        st.rerun()
        return

    if len(companies) == 0:
        _, col, _ = st.columns([1, 1.1, 1])
        with col:
            st.markdown("<div style='height:48px'></div>", unsafe_allow_html=True)
            st.markdown(_logo_header(), unsafe_allow_html=True)
            st.markdown(f"""
            <div style="background:white;padding:32px;border:1px solid #d4ece4;border-top:none;text-align:center;">
                <div style="font-size:48px;margin-bottom:16px;">⚠️</div>
                <div style="font-size:16px;font-weight:700;color:#0a1f14;margin-bottom:8px;">Chưa được gán công ty</div>
                <div style="font-size:14px;color:#4d6b5e;margin-bottom:24px;">
                    Tài khoản của bạn chưa được gán vào công ty nào.<br>
                    Vui lòng liên hệ Admin để được hỗ trợ.
                </div>
            </div>
            """, unsafe_allow_html=True)
            if st.button("Đăng xuất", use_container_width=True):
                st.session_state.clear()
                st.rerun()
            st.markdown(_card_footer(), unsafe_allow_html=True)
        return

    _, col, _ = st.columns([1, 1.3, 1])
    with col:
        st.markdown("<div style='height:40px'></div>", unsafe_allow_html=True)
        role_label = ROLE_LABELS.get(role, role)
        st.markdown(f"""
        <div style="background:linear-gradient(135deg,{TEAL3},{TEAL});
             border-radius:14px 14px 0 0;padding:16px 24px;
             display:flex;align-items:center;gap:12px;">
            <div style="width:40px;height:40px;background:rgba(255,255,255,0.2);
                 border-radius:50%;display:flex;align-items:center;justify-content:center;
                 color:white;font-size:14px;font-weight:700;">{initials}</div>
            <div>
                <div style="color:white;font-size:14px;font-weight:600;">Xin chào, {name}!</div>
                <div style="color:rgba(255,255,255,0.75);font-size:11px;">
                    {role_label} · Chọn công ty để tiếp tục
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("""
        <div style="background:white;padding:16px 24px 4px;
             border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;">
            <div style="font-size:11px;color:#8bbfaa;font-weight:600;
                 text-transform:uppercase;letter-spacing:0.5px;margin-bottom:8px;">
                Danh sách công ty
            </div>
        </div>
        """, unsafe_allow_html=True)

        with st.container():
            st.markdown('<div style="background:white;padding:0 24px;border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;">', unsafe_allow_html=True)
            company_names = [c["name"] for c in companies]
            choice = st.radio("Chọn công ty", company_names, label_visibility="collapsed")
            selected_company = companies[company_names.index(choice)]
            st.markdown('</div>', unsafe_allow_html=True)

        st.markdown("""
        <div style="background:white;padding:8px 24px 16px;
             border-left:1px solid #d4ece4;border-right:1px solid #d4ece4;">
        </div>
        """, unsafe_allow_html=True)

        if st.button("VÀO HỆ THỐNG →", use_container_width=True, type="primary"):
            _commit_company_to_session(selected_company, companies, username)
            st.rerun()

        if st.button("Đăng xuất", use_container_width=True):
            st.session_state.clear()
            st.rerun()

        st.markdown(_card_footer(), unsafe_allow_html=True)


# SIDEBAR — Linear/Notion style với active bar trái + dark theme
# ══════════════════════════════════════════════════════════════
def show_sidebar_user():
    """
    Sidebar dark theme giống Linear/Notion:
    - Brand FIAM ở trên cùng với logo teal
    - Mục đơn (Tổng quan) — active có bar xanh teal trái + bg subtle
    - Group header (HỆ THỐNG, AI & ANALYTICS...) collapsible với chevron
    - Mục con — indent vừa phải, hover sáng nhẹ
    - User card + Logout ở footer
    """
    role = st.session_state.get("role", "")
    name = st.session_state.get("name", "")
    initials = st.session_state.get("initials", "??")
    role_label = ROLE_LABELS.get(role, role)

    # ── FIAM BRAND HEADER ──
    st.sidebar.markdown(_md_clean(f"""
    <div class="sb-brand">
        <div class="sb-brand-logo">{STACK_SVG}</div>
        <div class="sb-brand-text">
            <div class="sb-brand-name">FIAM</div>
            <div class="sb-brand-tag">Risk Intelligence</div>
        </div>
    </div>
    """), unsafe_allow_html=True)

    # ── COMPANY CONTEXT BADGE (non-SuperAdmin) ──
    if role != "SuperAdmin":
        co = st.session_state.get("company", {})
        co_name  = co.get("name", "")         if isinstance(co, dict) else ""
        co_type  = co.get("company_type", "client") if isinstance(co, dict) else "client"
        # owner_company_name is stored in session when user switches to a client workspace
        owner_name = str(st.session_state.get("owner_company_name", "")).strip()
        if co_name:
            if co_type == "owner":
                badge_html   = '<span style="background:#0d9373;color:#fff;font-size:9px;font-weight:800;padding:1px 6px;border-radius:4px;letter-spacing:.06em;">🏠 NỘI BỘ</span>'
                border_color = "rgba(13,147,115,0.45)"
                managed_line = ""
            else:
                badge_html   = '<span style="background:#6366f1;color:#fff;font-size:9px;font-weight:800;padding:1px 6px;border-radius:4px;letter-spacing:.06em;">🏢 KHÁCH HÀNG</span>'
                border_color = "rgba(99,102,241,0.45)"
                managed_line = (
                    f'<div class="sb-ctx-managed">Quản lý bởi: {owner_name}</div>'
                    if owner_name else ""
                )
            st.sidebar.markdown(_md_clean(f"""
            <style>
            .sb-company-ctx {{
                margin: 0 12px 10px;
                padding: 8px 12px;
                background: rgba(255,255,255,0.06);
                border-radius: 8px;
                border-left: 3px solid {border_color};
                border-top: 1px solid rgba(255,255,255,0.07);
                border-right: 1px solid rgba(255,255,255,0.07);
                border-bottom: 1px solid rgba(255,255,255,0.07);
            }}
            .sb-ctx-label {{
                font-size: 9px;
                font-weight: 800;
                color: rgba(255,255,255,0.38);
                text-transform: uppercase;
                letter-spacing: 0.12em;
                margin-bottom: 4px;
                display: flex;
                align-items: center;
                gap: 6px;
            }}
            .sb-ctx-name {{
                font-size: 12px;
                font-weight: 700;
                color: rgba(255,255,255,0.88);
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
                margin-bottom: 2px;
            }}
            .sb-ctx-managed {{
                font-size: 10px;
                color: rgba(255,255,255,0.42);
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }}
            </style>
            <div class="sb-company-ctx">
                <div class="sb-ctx-label">{badge_html}</div>
                <div class="sb-ctx-name">{co_name}</div>
                {managed_line}
            </div>
            """), unsafe_allow_html=True)

    # ── DETERMINE SECTIONS theo role ──
    if role == "SuperAdmin":
        sections = SUPERADMIN_SECTIONS
        state_key = "sa_page"
        default_page = "Tổng quan"
    else:
        if role == "CompanyAdmin":
            co_type_nav = (
                st.session_state.get("company", {}).get("company_type", "client")
                if isinstance(st.session_state.get("company"), dict) else "client"
            )
            if co_type_nav == "owner":
                # Owner gets an extra "Công ty khách hàng" entry under QUẢN TRỊ
                sections = [
                    ("",           ["Tổng quan"]),
                    ("DỮ LIỆU",   ["Upload dữ liệu", "Trạng thái xử lý"]),
                    ("NGHIỆP VỤ", ["Công nợ", "Rủi ro khách hàng", "Dự báo doanh thu"]),
                    ("AI",         ["AI Insights"]),
                    ("BÁO CÁO",   ["Báo cáo"]),
                    ("QUẢN TRỊ",  ["Công ty khách hàng", "Nhân viên", "Cấu hình công ty"]),
                    ("CÁ NHÂN",   ["Thông tin cá nhân"]),
                ]
            else:
                sections = COMPANY_ADMIN_SECTIONS
            default_page = "Tổng quan"
        else:
            pages = ROLE_PAGES.get(role, ["Tổng quan"])
            business_pages = [p for p in pages
                              if p not in ["Tổng quan", "Thông tin cá nhân"]]
            personal_pages = ["Thông tin cá nhân"] if "Thông tin cá nhân" in pages else []
            sections = [("", ["Tổng quan"])]
            if business_pages:
                sections.append(("NGHIỆP VỤ", business_pages))
            if personal_pages:
                sections.append(("CÁ NHÂN", personal_pages))
            default_page = pages[0] if pages else "Tổng quan"
        state_key = f"{role}_page"

    all_pages = [p for _, ps in sections for p in ps]

    # ── STATE INIT ──
    if state_key not in st.session_state:
        st.session_state[state_key] = default_page
    if st.session_state[state_key] not in all_pages:
        st.session_state[state_key] = default_page

    current = st.session_state[state_key]

    # ── RENDER MENU ──
    for idx, (section_name, pages) in enumerate(sections):
        if not pages:
            continue

        if section_name == "":
            # Mục đơn (vd: Tổng quan) — không có group header
            for page in pages:
                icon = PAGE_ICONS.get(page, "•")
                active = (current == page)
                btn_type = "primary" if active else "secondary"
                if st.sidebar.button(
                    f"{icon}   {page}",
                    key=f"nav_{state_key}_{idx}_{page}",
                    use_container_width=True,
                    type=btn_type,
                ):
                    st.session_state[state_key] = page
                    st.rerun()
        else:
            # Group có thể mở/đóng
            open_key = f"open_{state_key}_{idx}"
            if open_key not in st.session_state:
                # Mặc định: mở nhóm chứa trang active, đóng các nhóm khác
                st.session_state[open_key] = current in pages

            is_open = st.session_state[open_key]
            chevron = "▾" if is_open else "▸"

            # Group header — render với key đặc biệt sb_group_ để CSS bắt
            if st.sidebar.button(
                f"{section_name}    {chevron}",
                key=f"sb_group_{state_key}_{idx}",
                use_container_width=True,
            ):
                st.session_state[open_key] = not is_open
                st.rerun()

            # Mục con khi group mở
            if is_open:
                for page in pages:
                    icon = PAGE_ICONS.get(page, "•")
                    active = (current == page)
                    btn_type = "primary" if active else "secondary"
                    if st.sidebar.button(
                        f"{icon}   {page}",
                        key=f"nav_{state_key}_{idx}_{page}",
                        use_container_width=True,
                        type=btn_type,
                    ):
                        st.session_state[state_key] = page
                        st.rerun()

    # ── FOOTER: divider + user card + logout ──
    st.sidebar.markdown('<div class="sb-divider"></div>', unsafe_allow_html=True)

    st.sidebar.markdown(_md_clean(f"""
    <div class="sb-user">
        <div class="sb-user-avatar">{initials}</div>
        <div class="sb-user-info">
            <div class="sb-user-name">{name}</div>
            <div class="sb-user-role">{role_label}</div>
        </div>
    </div>
    """), unsafe_allow_html=True)

    if st.sidebar.button("←   Đăng xuất", use_container_width=True, key="logout_main"):
        log_action(st.session_state.get("username", ""), "LOGOUT", "Đăng xuất")
        st.session_state.clear()
        st.rerun()

    return st.session_state[state_key]


# ══════════════════════════════════════════════════════════════
# UTILITIES
# ══════════════════════════════════════════════════════════════
def filter_by_role(df):
    customers = st.session_state.get("customers")
    if customers is not None:
        return df[df["customer_id"].isin(customers)]
    return df


def is_logged_in():
    return st.session_state.get("logged_in", False)


def get_step():
    return st.session_state.get("step", "login")
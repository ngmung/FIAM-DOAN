import sys
import json
import logging
import traceback
import time as _time_mod
from pathlib import Path
import re

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from flask import Flask, request, jsonify
from flask_cors import CORS
import uuid
from datetime import datetime, timedelta

from services.db_service import (
    get_company_tax_code,
    get_db_connection,
    get_env,
    validate_required_env,
)
from services.workspace_company_resolve import (
    fetch_user_company_memberships,
    pick_workspace_company_id,
    repair_session_company_id,
)
from company_paths import set_tenant_tax_for_request
from tenant_workspace import ensure_company_workspace, get_tenant_api_payload
from services.invitation_service import (
    create_invitation_flow,
    list_invitations_for_company,
    get_invitation_preview_public,
    accept_invitation as accept_invitation_service,
    patch_invitation,
    resend_invitation,
    cancel_invitation,
    delete_invitation,
    list_company_employees,
    recent_accepted_invitations,
    set_company_employee_status,
    remove_company_employee,
)
from services.permission_matrix_service import (
    FIAM_PERMISSION_KEYS,
    get_permission_matrix,
    save_permission_matrix,
)
from services.company_admin_service import get_company_profile, patch_company_profile
from services.security_service import hash_password, is_password_hashed, verify_password
from email_service import (
    send_company_approved_email,
    send_company_rejected_email,
)
from services.system_admin_service import (
    append_audit_event,
    bootstrap_company_with_admin,
    get_backup_dashboard_payload,
    get_platform_control_panel_snapshot,
    get_platform_dashboard_payload,
    get_public_config_snapshot,
    get_superadmin_overview,
    list_audit_log_superadmin,
    list_company_admins_for_superadmin,
    list_companies_superadmin,
    list_tenant_pipeline_jobs,
    list_tenants_directory,
    list_usage_snapshot,
    list_users_superadmin,
    patch_company_status_superadmin,
)


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=True)

# ── Brute-force protection constants ─────────────────────────────────────────
_MAX_LOGIN_FAILS    = 5   # số lần sai tối đa trong cửa sổ thời gian
_LOCKOUT_MINUTES    = 15  # cửa sổ đếm (phút)

# ── Session cleanup (piggyback on login, at most once per hour) ──────────────
_SESSION_CLEANUP_INTERVAL = 3600.0
_last_session_cleanup: float = 0.0


def _cleanup_expired_sessions() -> None:
    """Delete login_sessions rows expired > 24 h ago — runs at most once per hour."""
    global _last_session_cleanup
    now = _time_mod.time()
    if now - _last_session_cleanup < _SESSION_CLEANUP_INTERVAL:
        return
    _last_session_cleanup = now
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM login_sessions WHERE expires_at < NOW() - INTERVAL 1 DAY"
        )
        deleted = cur.rowcount
        conn.commit()
        if deleted:
            print(f"[session_cleanup] Removed {deleted} stale session(s)", flush=True)
    except Exception as exc:
        print(f"[session_cleanup] Error: {exc}", flush=True)
    finally:
        if conn:
            conn.close()
from api.dashboard_api import dashboard_bp
from api.upload_api import data_bp
from api.enrichment_api import enrichment_bp

app.register_blueprint(dashboard_bp)
app.register_blueprint(data_bp)
app.register_blueprint(enrichment_bp)


@app.teardown_request
def _fiam_clear_tenant_tax_scope(_exc):
    try:
        from company_paths import clear_tenant_tax_for_request

        clear_tenant_tax_for_request()
    except Exception:
        pass


@app.errorhandler(413)
def _payload_too_large(_e):
    return jsonify({"ok": False, "message": "Dung lượng gửi lên vượt giới hạn (32 MB)."}), 413


@app.route("/healthz", methods=["GET"])
def healthz():
    return jsonify({"ok": True, "service": "auth_api", "time": datetime.now().isoformat()}), 200


@app.route("/api/debug/smtp", methods=["GET"])
def debug_smtp():
    """
    Returns current SMTP configuration status (no email sent).
    Requires SuperAdmin token so it's not publicly accessible.
    GET /api/debug/smtp  Authorization: Bearer <token>
    """
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor or actor.get("role") != "SuperAdmin":
        return jsonify({"ok": False, "message": "Chỉ SuperAdmin được truy cập."}), 403
    from email_service import smtp_config_status
    status = smtp_config_status()
    return jsonify({"ok": True, "smtp": status})


@app.route("/readyz", methods=["GET"])
def readyz():
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        return jsonify({"ok": True, "service": "auth_api", "db": "up"}), 200
    except Exception as ex:
        return jsonify({"ok": False, "service": "auth_api", "db": "down", "message": str(ex)}), 503
    finally:
        if conn:
            conn.close()

FRONTEND_URL = str(get_env("FRONTEND_URL") or get_env("APP_URL") or "http://localhost:5173").rstrip("/")


def _post_login_redirect_url(role: str | None) -> str:
    """React post-login route (matches fiam-frontend/src/lib/postLoginRedirect.ts)."""
    role_key = str(role or "").strip()
    if role_key == "SuperAdmin":
        path = "/platform/overview"
    elif role_key == "Accountant":
        path = "/admin/accounting"
    else:
        path = "/admin"
    return f"{FRONTEND_URL}{path}"


def _rehash_legacy_password_if_needed(cursor, user_id: int, stored_password: str, plain_password: str) -> None:
    """
    Tự migrate mật khẩu legacy dạng plaintext -> bcrypt ngay khi đăng nhập thành công.
    """
    if is_password_hashed(stored_password):
        return
    new_hash = hash_password(plain_password)
    cursor.execute("UPDATE users SET password = %s WHERE id = %s", (new_hash, user_id))


# ═══════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════
def _build_initials(full_name: str, fallback: str = "U") -> str:
    if not full_name:
        return fallback
    parts = full_name.strip().split()
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _normalize_tenant_code(raw: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]", "", str(raw or "").upper())
    return s[:20]


def _generate_company_id(company_name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9]", "", str(company_name or "").upper())[:6] or "TENANT"
    suffix = datetime.now().strftime("%y%m%d%H%M%S")[-6:]
    return _normalize_tenant_code(f"{base}{suffix}")


# Map role enum trong DB → format dùng cho React
ROLE_LABEL_MAP = {
    "SuperAdmin":   "Quản trị hệ thống",
    "CompanyAdmin": "Quản trị viên Workspace",
    "Accountant":   "Kế toán",
    "Manager":      "Quản lý",
}


def _serialize_user(
    user_row: dict,
    company_id=None,
    company_name: str = None,
    company_status=None,
    company_ids: list | None = None,
) -> dict:
    """Convert user dict từ DB sang format React/Streamlit."""
    full_name = user_row.get("full_name") or user_row.get("username") or ""
    initials  = user_row.get("initials") or _build_initials(full_name)
    role      = user_row.get("role", "Manager")

    out = {
        "id":         user_row["id"],
        "username":   user_row["username"],
        "name":       full_name,
        "initials":   initials,
        "role":       role,
        "roleLabel":  ROLE_LABEL_MAP.get(role, role),
        "company_id": company_id,
        "company":    company_name,
        "company_ids": company_ids if company_ids is not None else (
            [str(company_id)] if company_id else []
        ),
        # Workspace type — allows frontend/Streamlit to render correct chrome
        "company_type":       user_row.get("company_type", "client"),
        "owner_company_id":   user_row.get("owner_company_id"),
        "owner_company_name": user_row.get("owner_company_name"),
    }
    cs = company_status
    if cs is None:
        cs = user_row.get("company_status")
    if cs is not None and str(cs).strip() != "":
        out["company_status"] = str(cs).strip()
    email = user_row.get("email")
    if email:
        out["email"] = email
    phone = user_row.get("phone")
    if phone:
        out["phone"] = phone
    ca = user_row.get("created_at")
    if ca is not None:
        out["created_at"] = ca.isoformat() if hasattr(ca, "isoformat") else str(ca)
    return out


def _count_recent_login_fails(conn, username: str) -> int:
    """Đếm số lần login sai của username trong _LOCKOUT_MINUTES phút gần nhất.
    Dùng audit_log table — shared across tất cả Gunicorn workers.
    Trả 0 nếu DB lỗi (fail-open: không chặn oan khi DB có vấn đề).
    """
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT COUNT(*) FROM audit_log
            WHERE username = %s
              AND action   = 'login_fail'
              AND created_at > NOW() - INTERVAL %s MINUTE
            """,
            (username[:50], _LOCKOUT_MINUTES),
        )
        row = cur.fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return 0


def _record_login_event(username: str, action: str, detail: str) -> None:
    """Ghi login_fail / login_success vào audit_log (non-blocking, best-effort)."""
    try:
        append_audit_event(username, action, detail)
    except Exception:
        pass


def _verify_token(token: str):
    """Verify token, trả về user dict nếu hợp lệ"""
    if not token:
        return None

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT 
                ls.user_id, ls.username, ls.role, ls.company_id, ls.expires_at,
                u.full_name, u.email, u.initials, u.status, u.phone, u.created_at,
                c.name AS company_name,
                c.status AS company_status
            FROM login_sessions ls
            JOIN users u ON ls.user_id = u.id
            LEFT JOIN companies c
              ON (ls.company_id COLLATE utf8mb4_unicode_ci) = (c.id COLLATE utf8mb4_unicode_ci)
            WHERE ls.token = %s
            LIMIT 1
        """, (token,))
        row = cursor.fetchone()

        if not row:
            return None

        if row["expires_at"] and row["expires_at"] < datetime.now():
            return None

        if not _user_status_is_active(row.get("status")):
            return None

        return {
            "id": row["user_id"],
            "username": row["username"],
            "full_name": row["full_name"],
            "email": row["email"],
            "initials": row["initials"],
            "role": row["role"],
            "status": row["status"],
            "company_id": row["company_id"],
            "company_name": row["company_name"],
            "company_status": row.get("company_status"),
            "phone": row.get("phone"),
            "created_at": row.get("created_at"),
        }
    except Exception as e:
        print(f"[verify_token] Error: {e}")
        return None
    finally:
        if conn:
            conn.close()


def _user_status_is_active(status) -> bool:
    """users.status trong DB là ENUM; chuẩn hóa để tránh lệch hoa/thường hoặc khoảng trắng."""
    return str(status or "").strip().lower() == "active"


# ═══════════════════════════════════════════════════════════
# ENDPOINTS
# ═══════════════════════════════════════════════════════════
@app.route("/api/login", methods=["POST"])
def login():
    _cleanup_expired_sessions()  # M4: piggyback cleanup, at most once per hour
    # Hỗ trợ cả form-data (cũ) và JSON (cho React)
    if request.is_json:
        data = request.get_json() or {}
        username = (data.get("username") or "").strip()
        password = (data.get("password") or "").strip()
    else:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

    if not username or not password:
        return jsonify({
            "ok": False,
            "message": "Vui lòng nhập đầy đủ tài khoản và mật khẩu."
        }), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # ── Brute-force check (shared across workers qua audit_log) ──────────
        fail_count = _count_recent_login_fails(conn, username)
        if fail_count >= _MAX_LOGIN_FAILS:
            _record_login_event(
                username, "login_blocked",
                f"Bị chặn sau {fail_count} lần sai trong {_LOCKOUT_MINUTES} phút",
            )
            return jsonify({
                "ok": False,
                "message": (
                    f"Tài khoản tạm khóa {_LOCKOUT_MINUTES} phút "
                    f"do đăng nhập sai quá {_MAX_LOGIN_FAILS} lần. "
                    "Vui lòng thử lại sau."
                ),
            }), 429

        cursor.execute("""
            SELECT
                u.id, u.username, u.password, u.full_name, u.email, u.phone,
                u.initials, u.role, u.status, u.created_at
            FROM users u
            WHERE u.username = %s OR u.email = %s
            LIMIT 1
        """, (username, username))

        user = cursor.fetchone()

        # [DEBUG] Log lookup result — không log password
        _is_email = "@" in username
        print(
            f"[AUTH DEBUG] input={'email' if _is_email else 'username'} "
            f"value='{username}' "
            f"user_found={'yes id=' + str(user['id']) + ' role=' + str(user.get('role')) if user else 'NO'}",
            flush=True,
        )

        if not user:
            _record_login_event(username, "login_fail", "Tài khoản không tồn tại")
            _msg = (
                f"Không tìm thấy tài khoản với email '{username}'. "
                "Kiểm tra lại email hoặc liên hệ Admin để được cấp tài khoản."
                if _is_email else
                f"Không tìm thấy username '{username}'. "
                "Kiểm tra lại tên đăng nhập hoặc dùng email thay thế."
            )
            return jsonify({"ok": False, "message": _msg}), 401

        if not _user_status_is_active(user.get("status")):
            print(
                f"[AUTH DEBUG] user id={user['id']} status={user.get('status')} → blocked",
                flush=True,
            )
            return jsonify({
                "ok": False,
                "message": "Tài khoản chưa được kích hoạt hoặc đã bị khóa."
            }), 403

        if not verify_password(password, user.get("password")):
            _record_login_event(username, "login_fail", "Mật khẩu sai")
            print(
                f"[AUTH DEBUG] user id={user['id']} password_check=FAIL",
                flush=True,
            )
            return jsonify({
                "ok": False,
                "message": "Mật khẩu không đúng."
            }), 401

        print(
            f"[AUTH DEBUG] user id={user['id']} password_check=OK → proceeding",
            flush=True,
        )
        _rehash_legacy_password_if_needed(cursor, int(user["id"]), str(user.get("password") or ""), password)

        role = str(user.get("role") or "").strip()
        session_company_id = None
        session_company_name = None
        if role == "SuperAdmin":
            session_company_id = None
            session_company_name = None
        else:
            memberships = fetch_user_company_memberships(cursor, user["id"])
            if not memberships:
                return jsonify({
                    "ok": False,
                    "message": (
                        "Tài khoản chưa được gán vào doanh nghiệp (thiếu bản ghi user_companies), "
                        "nên chưa thể đăng nhập workspace. Nhờ Admin công ty kiểm tra mục Nhân viên — "
                        "nếu đã thấy tên trong danh sách mà vẫn báo lỗi này, hãy đăng xuất Admin rồi "
                        "đăng nhập lại hoặc khởi động lại API; nếu vừa gỡ nhân viên, cần mời và kích hoạt lại."
                    ),
                }), 403
            session_company_id, session_company_name = pick_workspace_company_id(memberships, None)

        session_company_status = None
        if session_company_id:
            cursor.execute(
                "SELECT status FROM companies WHERE id = %s",
                (session_company_id,),
            )
            cr = cursor.fetchone()
            if cr:
                session_company_status = cr.get("status")

        # Tạo token
        token = str(uuid.uuid4())
        expires_at = datetime.now() + timedelta(hours=8)

        cursor.execute("""
            INSERT INTO login_sessions
            (token, user_id, username, role, company_id, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            token, user["id"], user["username"], user["role"],
            session_company_id, expires_at,
        ))
        conn.commit()

        _record_login_event(username, "login_success", f"role={role}")
        return jsonify({
            "ok": True,
            "token": token,
            "user": _serialize_user(
                user,
                company_id=session_company_id,
                company_name=session_company_name,
                company_status=session_company_status,
            ),
            "redirect_url": _post_login_redirect_url(user.get("role")),
        })

    except Exception as e:
        return jsonify({
            "ok": False,
            "message": f"Lỗi server login: {type(e).__name__}: {e}"
        }), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/register-company", methods=["POST"])
def register_company():
    """
    Public endpoint: đăng ký doanh nghiệp + tài khoản admin đầu tiên.
    Kết quả tạo ở trạng thái pending, KHÔNG auto-login.
    """
    data = request.get_json() or {}

    company_name = str(data.get("company_name") or "").strip()
    tax = str(data.get("tax") or "").strip()
    business_type = str(data.get("business_type") or "").strip()
    industry = str(data.get("industry") or "").strip()
    city = str(data.get("city") or "").strip()

    ho_dem = str(data.get("ho_dem") or "").strip()
    ten = str(data.get("ten") or "").strip()
    full_name = f"{ho_dem} {ten}".strip()
    email = str(data.get("email") or "").strip().lower()
    phone = str(data.get("phone") or "").strip()
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    company_id_raw = str(data.get("company_id") or "").strip()

    if not company_name:
        return jsonify({"ok": False, "message": "Tên công ty là bắt buộc."}), 400
    if not ho_dem or not ten:
        return jsonify({"ok": False, "message": "Vui lòng nhập đầy đủ họ tên quản trị."}), 400
    if not email or "@" not in email:
        return jsonify({"ok": False, "message": "Email không hợp lệ."}), 400
    if not username or len(username) < 4:
        return jsonify({"ok": False, "message": "Tên đăng nhập tối thiểu 4 ký tự."}), 400
    if len(password) < 8:
        return jsonify({"ok": False, "message": "Mật khẩu tối thiểu 8 ký tự."}), 400

    company_id = _normalize_tenant_code(company_id_raw) if company_id_raw else _generate_company_id(company_name)

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        # Unique checks
        cur.execute("SELECT id FROM companies WHERE id = %s LIMIT 1", (company_id,))
        if cur.fetchone():
            company_id = _generate_company_id(company_name)
            cur.execute("SELECT id FROM companies WHERE id = %s LIMIT 1", (company_id,))
            if cur.fetchone():
                return jsonify({"ok": False, "message": "Không tạo được mã công ty, vui lòng thử lại."}), 500

        cur.execute("SELECT id FROM companies WHERE tax = %s LIMIT 1", (tax,))
        if tax and cur.fetchone():
            return jsonify({"ok": False, "message": "Mã số thuế đã tồn tại trong hệ thống."}), 400

        cur.execute("SELECT id FROM users WHERE username = %s OR email = %s LIMIT 1", (username, email))
        if cur.fetchone():
            return jsonify({"ok": False, "message": "Tên đăng nhập hoặc email đã tồn tại."}), 400

        # Create pending company — company_type='owner' vì đây là đăng ký lần đầu
        extra = {"business_type": business_type}
        try:
            cur.execute(
                """
                INSERT INTO companies
                  (id, name, tax, city, industry, status, company_type, owner_user_id, email, phone, extra_settings)
                VALUES (%s, %s, %s, %s, %s, 'pending', 'owner', NULL, %s, %s, %s)
                """,
                (
                    company_id,
                    company_name,
                    tax or None,
                    city or None,
                    industry or None,
                    email,
                    phone or None,
                    json.dumps(extra, ensure_ascii=False),
                ),
            )
        except Exception as ex_insert:
            err_txt = str(ex_insert).lower()
            if "extra_settings" in err_txt or "1054" in err_txt:
                # Fallback: schema cũ không có extra_settings — vẫn set company_type
                try:
                    cur.execute(
                        """
                        INSERT INTO companies
                          (id, name, tax, city, industry, status, company_type, owner_user_id, email, phone)
                        VALUES (%s, %s, %s, %s, %s, 'pending', 'owner', NULL, %s, %s)
                        """,
                        (
                            company_id, company_name, tax or None,
                            city or None, industry or None, email, phone or None,
                        ),
                    )
                except Exception:
                    # Last resort: schema chưa có company_type column (trước migration)
                    cur.execute(
                        """
                        INSERT INTO companies (id, name, tax, city, industry, status, owner_user_id, email, phone)
                        VALUES (%s, %s, %s, %s, %s, 'pending', NULL, %s, %s)
                        """,
                        (
                            company_id, company_name, tax or None,
                            city or None, industry or None, email, phone or None,
                        ),
                    )
            else:
                raise

        # Create pending CompanyAdmin user
        cur.execute(
            """
            INSERT INTO users (username, password, full_name, email, phone, role, status, initials)
            VALUES (%s, %s, %s, %s, %s, 'CompanyAdmin', 'pending', %s)
            """,
            (
                username,
                hash_password(password),
                full_name,
                email,
                phone or None,
                _build_initials(full_name, "AD"),
            ),
        )
        user_id = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (user_id, company_id),
        )
        cur.execute("UPDATE companies SET owner_user_id = %s WHERE id = %s", (user_id, company_id))
        conn.commit()

        try:
            append_audit_event(
                username,
                "register_company_request",
                json.dumps(
                    {"company_id": company_id, "company_name": company_name, "email": email},
                    ensure_ascii=False,
                ),
            )
        except Exception:
            pass

        return jsonify(
            {
                "ok": True,
                "message": "Đăng ký thành công, yêu cầu đã gửi SuperAdmin duyệt.",
                "data": {
                    "email": email,
                    "company_id": company_id,
                    "company_name": company_name,
                    "status": "pending",
                },
            }
        )
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"ok": False, "message": f"Lỗi server đăng ký: {e}"}), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/me", methods=["GET"])
def get_me():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()

    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401

    user_data = _verify_token(token)

    if not user_data:
        return jsonify({"ok": False, "message": "Token không hợp lệ hoặc đã hết hạn"}), 401

    conn_repair = None
    try:
        conn_repair = get_db_connection()
        cur_repair = conn_repair.cursor(dictionary=True)
        new_cid, new_cname = repair_session_company_id(
            cur_repair,
            token,
            int(user_data["id"]),
            str(user_data.get("role") or ""),
            user_data.get("company_id"),
        )
        conn_repair.commit()
        if new_cid is not None:
            user_data["company_id"] = new_cid
        if new_cname:
            user_data["company_name"] = new_cname
    except Exception as ex:
        if conn_repair:
            conn_repair.rollback()
        print(f"[me/repair_scope] {ex}")
    finally:
        if conn_repair:
            conn_repair.close()

    cid = user_data.get("company_id")
    user_data["company_status"] = None
    if cid:
        conn_co = None
        try:
            conn_co = get_db_connection()
            cur_co = conn_co.cursor(dictionary=True)
            cur_co.execute(
                """
                SELECT c.status,
                       COALESCE(c.company_type, 'client') AS company_type,
                       c.owner_user_id,
                       owner_co.id   AS owner_company_id,
                       owner_co.name AS owner_company_name
                FROM companies c
                LEFT JOIN companies owner_co
                    ON owner_co.company_type = 'owner'
                    AND owner_co.owner_user_id = c.owner_user_id
                    AND owner_co.id <> c.id
                WHERE c.id = %s
                LIMIT 1
                """,
                (str(cid).strip(),),
            )
            co_row = cur_co.fetchone()
            if co_row:
                user_data["company_status"]      = co_row.get("status")
                user_data["company_type"]        = co_row.get("company_type", "client")
                user_data["owner_company_id"]    = co_row.get("owner_company_id")
                user_data["owner_company_name"]  = co_row.get("owner_company_name")
        except Exception as ex:
            print(f"[me/company_status] {ex}")
        finally:
            if conn_co:
                conn_co.close()

    tenant = None
    if cid:
        set_tenant_tax_for_request(get_company_tax_code(str(cid)))
        try:
            ensure_company_workspace(str(cid))
            tenant = get_tenant_api_payload(str(cid))
        except Exception as ex:
            print(f"[me/tenant] {ex}")

    # Lấy tất cả công ty user thuộc về (multi-company copilot)
    all_company_ids: list[str] = []
    if str(user_data.get("role") or "").strip() != "SuperAdmin":
        conn_mb = None
        try:
            conn_mb = get_db_connection()
            cur_mb = conn_mb.cursor(dictionary=True)
            memberships = fetch_user_company_memberships(cur_mb, int(user_data["id"]))
            all_company_ids = [
                str(m["company_id"]).strip()
                for m in memberships
                if m.get("company_id")
            ]
            cur_mb.close()
        except Exception as ex:
            print(f"[me/company_ids] {ex}")
        finally:
            if conn_mb:
                conn_mb.close()
    if not all_company_ids and cid:
        all_company_ids = [str(cid)]

    return jsonify({
        "ok": True,
        "user": _serialize_user(
            user_data,
            company_id=user_data.get("company_id"),
            company_name=user_data.get("company_name"),
            company_ids=all_company_ids,
        ),
        "tenant":  tenant,
        # Workspace context — shortcut cho React frontend
        "workspace": {
            "company_type":       user_data.get("company_type", "client"),
            "owner_company_id":   user_data.get("owner_company_id"),
            "owner_company_name": user_data.get("owner_company_name"),
        },
    })


@app.route("/api/me/sessions", methods=["GET"])
def list_my_sessions():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401

    user_data = _verify_token(token)
    if not user_data:
        return jsonify({"ok": False, "message": "Token không hợp lệ hoặc đã hết hạn"}), 401

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT token, expires_at
            FROM login_sessions
            WHERE user_id = %s AND expires_at > NOW()
            ORDER BY expires_at DESC
            LIMIT 20
            """,
            (user_data["id"],),
        )
        rows = cursor.fetchall() or []
        sessions = []
        for row in rows:
            exp = row.get("expires_at")
            sessions.append({
                "is_current": row.get("token") == token,
                "expires_at": exp.isoformat() if exp is not None and hasattr(exp, "isoformat") else None,
            })
        return jsonify({"ok": True, "sessions": sessions})
    except Exception as e:
        return jsonify({
            "ok": False,
            "message": f"Lỗi: {type(e).__name__}: {e}",
        }), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/logout-others", methods=["POST"])
def logout_other_sessions():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401

    user_data = _verify_token(token)
    if not user_data:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM login_sessions WHERE user_id = %s AND token != %s",
            (user_data["id"], token),
        )
        deleted = cursor.rowcount
        conn.commit()
        return jsonify({"ok": True, "removed": deleted})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/logout", methods=["POST"])
def logout():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()

    if not token:
        token = request.form.get("token", "").strip()

    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 400

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM login_sessions WHERE token = %s", (token,))
        conn.commit()
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


def _serialize_invitation_row(row):
    if not row:
        return None
    d = dict(row)
    for k in ("sent_at", "accepted_at", "expires_at", "created_at", "updated_at"):
        v = d.get(k)
        if v is not None and hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    return d


@app.route("/api/invite", methods=["POST"])
def invite_user():
    """Tạo bản ghi invitations + gửi email (accept sau mới tạo users)."""
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401

    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ hoặc đã hết hạn"}), 401

    actor_role = actor.get("role")
    if actor_role not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({
            "ok": False,
            "message": "Chỉ Admin công ty hoặc SuperAdmin được gửi lời mời.",
        }), 403

    # Giống GET /api/me: reconcile company_id trong login_sessions vs user_companies
    if str(actor_role or "").strip() != "SuperAdmin":
        conn_repair = None
        try:
            conn_repair = get_db_connection()
            cur_repair = conn_repair.cursor(dictionary=True)
            new_cid, new_cname = repair_session_company_id(
                cur_repair,
                token,
                int(actor["id"]),
                str(actor_role or ""),
                actor.get("company_id"),
            )
            conn_repair.commit()
            if new_cid:
                actor["company_id"] = new_cid
            if new_cname:
                actor["company_name"] = new_cname
        except Exception as ex:
            if conn_repair:
                conn_repair.rollback()
            print(f"[invite/repair_scope] {ex}")
        finally:
            if conn_repair:
                conn_repair.close()

    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    full_name = (data.get("full_name") or data.get("fullName") or "").strip()
    invite_role = (data.get("role") or "Manager").strip()

    if not email:
        return jsonify({"ok": False, "message": "Thiếu email."}), 400
    if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", email):
        return jsonify({"ok": False, "message": "Email không hợp lệ."}), 400

    if actor_role == "CompanyAdmin":
        company_id = actor.get("company_id")
        if not company_id:
            return jsonify({"ok": False, "message": "Tài khoản chưa gán công ty."}), 400
        company_id = str(company_id).strip()
        allowed_roles = {"Accountant", "Manager"}
        if invite_role not in allowed_roles:
            return jsonify({
                "ok": False,
                "message": "Vai trò mời phải là Kế toán (Accountant) hoặc Quản lý (Manager).",
            }), 400
        verify_membership = True
    else:
        raw_cid = data.get("company_id", data.get("companyId"))
        if raw_cid is None or str(raw_cid).strip() == "":
            return jsonify({
                "ok": False,
                "message": "SuperAdmin cần gửi company_id (ID công ty, ví dụ PB2025).",
            }), 400
        company_id = str(raw_cid).strip()
        allowed_roles = {"CompanyAdmin", "Accountant", "Manager"}
        if invite_role not in allowed_roles:
            return jsonify({
                "ok": False,
                "message": "Vai trò mời không hợp lệ.",
            }), 400
        verify_membership = False

    if not full_name:
        full_name = email.split("@")[0].replace(".", " ").replace("_", " ").title()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, name, status FROM companies WHERE id = %s",
            (company_id,),
        )
        co = cursor.fetchone()
        if not co:
            return jsonify({
                "ok": False,
                "message": "Không tìm thấy công ty trong hệ thống. Liên hệ quản trị.",
            }), 400
        co_status = str(co.get("status") or "").strip().lower()
        if co_status != "active":
            return jsonify({
                "ok": False,
                "message": (
                    "Công ty chưa được kích hoạt hoặc đang tạm ngưng, "
                    "nên chưa gửi được lời mời. Vui lòng chờ quản trị duyệt "
                    "hoặc kích hoạt lại doanh nghiệp."
                ),
            }), 400
        company_name = co["name"]
    finally:
        if conn:
            conn.close()

    try:
        ok, msg, inv_id = create_invitation_flow(
            company_id=company_id,
            company_name=company_name,
            email=email,
            full_name=full_name,
            role=invite_role,
            sent_by_username=actor.get("username") or "",
            actor_id=actor["id"],
            verify_membership=verify_membership,
        )
    except Exception as e:
        err = str(e)
        if "invitations" in err.lower() and ("1146" in err or "doesn't exist" in err.lower()):
            return jsonify({
                "ok": False,
                "message": "Chưa có bảng invitations. Chạy sql/fiam_invitations_migration.sql trên MySQL.",
            }), 503
        return jsonify({"ok": False, "message": f"Lỗi server: {type(e).__name__}: {e}"}), 500

    if not ok:
        code = 502 if "SMTP" in msg or "email" in msg.lower() else 400
        return jsonify({"ok": False, "message": msg, "id": inv_id}), code

    return jsonify({"ok": True, "message": msg, "id": inv_id})


def _company_scope(actor):
    """company_id string cho admin; superadmin cần ?company_id="""
    role = actor.get("role")
    if role == "SuperAdmin":
        raw = request.args.get("company_id") or request.args.get("companyId")
        if not raw:
            return None, (jsonify({"ok": False, "message": "SuperAdmin cần ?company_id="}), 400)
        return str(raw).strip(), None
    cid = actor.get("company_id")
    if not cid:
        return None, (jsonify({"ok": False, "message": "Tài khoản chưa gán công ty."}), 400)
    return str(cid).strip(), None


def _require_superadmin():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return None, (jsonify({"ok": False, "message": "Thiếu token"}), 401)
    actor = _verify_token(token)
    if not actor:
        return None, (jsonify({"ok": False, "message": "Token không hợp lệ"}), 401)
    if actor.get("role") != "SuperAdmin":
        return None, (jsonify({"ok": False, "message": "Chỉ SuperAdmin"}), 403)
    return actor, None


@app.route("/api/system/overview", methods=["GET"])
def api_system_overview():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        data = get_superadmin_overview()
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/companies", methods=["GET"])
def api_system_companies():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        status = (request.args.get("status") or "").strip() or None
        limit = int(request.args.get("limit") or 100)
        offset = int(request.args.get("offset") or 0)
        rows = list_companies_superadmin(status=status, limit=limit, offset=offset)
        return jsonify({"ok": True, "data": rows})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/users", methods=["GET"])
def api_system_users():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        limit = int(request.args.get("limit") or 200)
        offset = int(request.args.get("offset") or 0)
        rows = list_users_superadmin(limit=limit, offset=offset)
        return jsonify({"ok": True, "data": rows})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/companies/<company_id>", methods=["PATCH"])
def api_system_patch_company(company_id):
    actor, err = _require_superadmin()
    if err:
        return err
    body = request.get_json() or {}
    st = (body.get("status") or "").strip().lower()
    if not st:
        return jsonify({"ok": False, "message": "Cần field status."}), 400
    rejected_reason = body.get("rejected_reason")
    rr = None
    if rejected_reason is not None and str(rejected_reason).strip():
        rr = str(rejected_reason).strip()
    ok, msg = patch_company_status_superadmin(
        company_id,
        st,
        str(actor.get("username") or ""),
        rejected_reason=rr,
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400

    # Đồng bộ trạng thái user owner + gửi email thông báo duyệt/từ chối
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT c.id, c.name, c.status, c.rejected_reason,
                   u.id AS owner_user_id, u.full_name, u.email
            FROM companies c
            LEFT JOIN users u ON u.id = c.owner_user_id
            WHERE c.id = %s
            LIMIT 1
            """,
            (company_id,),
        )
        row = cur.fetchone() or {}
        owner_id = row.get("owner_user_id")
        owner_email = str(row.get("email") or "").strip()
        owner_name = str(row.get("full_name") or "").strip()
        company_name = str(row.get("name") or company_id)

        if owner_id:
            # Duyệt -> active, từ chối -> pending (có thể đăng ký lại)
            user_st = "active" if st == "active" else ("pending" if st == "rejected" else "inactive")
            cur.execute("UPDATE users SET status = %s WHERE id = %s", (user_st, owner_id))
            conn.commit()

        if owner_email:
            if st == "active":
                send_company_approved_email(owner_email, owner_name, company_name)
            elif st == "rejected":
                send_company_rejected_email(
                    owner_email,
                    owner_name,
                    company_name,
                    rejected_reason=rr or str(row.get("rejected_reason") or ""),
                )
    except Exception as e:
        if conn:
            conn.rollback()
        print(f"[company_status_notify] {e}")
    finally:
        if conn:
            conn.close()

    try:
        append_audit_event(
            str(actor.get("username") or ""),
            "company_status_change",
            f"{company_id} → {st}",
        )
    except Exception:
        pass
    return jsonify({"ok": True, "message": msg})


@app.route("/api/system/audit-log", methods=["GET"])
def api_system_audit_log():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        limit = int(request.args.get("limit") or 100)
        offset = int(request.args.get("offset") or 0)
        rows, hint = list_audit_log_superadmin(limit=limit, offset=offset)
        return jsonify({"ok": True, "data": rows, "hint": hint})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/control-panel", methods=["GET"])
def api_system_control_panel():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        max_mb = int(app.config.get("MAX_CONTENT_LENGTH", 32 * 1024 * 1024) // (1024 * 1024))
        data = get_platform_control_panel_snapshot(max_upload_mb=max_mb)
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/smtp-probe", methods=["POST"])
def api_system_smtp_probe():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        import smtplib

        host = (get_env("SMTP_HOST") or get_env("MAIL_SERVER") or "").strip()
        if not host:
            return jsonify({"ok": False, "message": "Chưa cấu hình SMTP_HOST / MAIL_SERVER"}), 400
        port = int(get_env("SMTP_PORT") or get_env("MAIL_PORT") or 587)
        use_ssl = (get_env("SMTP_SSL") or "").strip().lower() in ("1", "true", "yes")
        timeout = 10
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=timeout) as s:
                s.ehlo()
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as s:
                s.ehlo()
        return jsonify({"ok": True, "message": "Kết nối SMTP + EHLO thành công"})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)[:400]}), 400


ALLOWED_PLATFORM_OPS = frozenset(
    {
        "restart_workers",
        "rebuild_marts",
        "clear_cache",
        "maintenance_enable",
        "maintenance_disable",
    }
)

_PLATFORM_OPS_MESSAGES = {
    "restart_workers": "Đã ghi nhận yêu cầu khởi động lại worker. Cần orchestrator (Celery/RQ/supervisor) để thực thi trên máy chủ.",
    "rebuild_marts": "Đã ghi nhận yêu cầu rebuild mart. Chạy pipeline/mart job trên worker hoặc máy chủ dữ liệu để hoàn tất.",
    "clear_cache": "Đã ghi nhận xóa cache ứng dụng. Khởi động lại Flask hoặc bật Redis cache layer nếu có.",
    "maintenance_enable": "Đã ghi nhận bật chế độ bảo trì. Đặt FIAM_MAINTENANCE_MODE=1 trong .env và khởi động lại API để áp dụng thật.",
    "maintenance_disable": "Đã ghi nhận tắt chế độ bảo trì. Đặt FIAM_MAINTENANCE_MODE=0 và khởi động lại API để áp dụng thật.",
}


@app.route("/api/system/platform-ops", methods=["POST"])
def api_system_platform_ops():
    actor, err = _require_superadmin()
    if err:
        return err
    body = request.get_json() or {}
    action = str(body.get("action") or "").strip()
    if action not in ALLOWED_PLATFORM_OPS:
        return jsonify({"ok": False, "message": "Thao tác không hợp lệ"}), 400
    uname = str(actor.get("username") or "")
    try:
        append_audit_event(
            uname,
            "platform_ops",
            json.dumps({"action": action, "source": "control_panel"}, ensure_ascii=False),
        )
    except Exception:
        pass
    return jsonify(
        {
            "ok": True,
            "message": _PLATFORM_OPS_MESSAGES.get(
                action, "Đã ghi nhận yêu cầu vận hành."
            ),
        }
    )


@app.route("/api/system/public-config", methods=["GET"])
def api_system_public_config():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        data = get_public_config_snapshot()
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/platform-dashboard", methods=["GET"])
def api_system_platform_dashboard():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        data = get_platform_dashboard_payload()
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/backup-dashboard", methods=["GET"])
def api_system_backup_dashboard():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        data = get_backup_dashboard_payload()
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


ALLOWED_BACKUP_OPS = frozenset(
    {
        "create_snapshot",
        "restore_snapshot",
        "download",
        "verify",
        "delete",
        "integrity_check",
        "restore_sandbox",
        "recovery_mode",
        "rebuild_marts",
        "save_schedule",
    }
)

_BACKUP_OPS_MESSAGES = {
    "create_snapshot": "Đã ghi nhận tạo snapshot. Thực thi: kích hoạt job backup trên worker / DBA.",
    "restore_snapshot": "Đã ghi nhận yêu cầu restore. Cần cửa sổ bảo trì & xác nhận hai bước trên production.",
    "download": "Đã ghi nhận yêu cầu tải gói backup (presigned URL / storage gateway).",
    "verify": "Đã ghi nhận verify checksum / toàn vẹn.",
    "delete": "Đã ghi nhận xóa snapshot (vui lòng kiểm tra retention & quyền).",
    "integrity_check": "Đã ghi nhận kiểm tra toàn vẹn toàn cục.",
    "restore_sandbox": "Đã ghi nhận tạo sandbox từ snapshot để thử nghiệm phục hồi.",
    "recovery_mode": "Đã ghi nhận bật/tắt chế độ phục hồi khẩn (xem runbook DR).",
    "rebuild_marts": "Đã ghi nhận rebuild mart sau phục hồi.",
    "save_schedule": "Đã ghi nhận lưu cấu hình lịch — áp dụng thật cần cập nhật .env / scheduler.",
}


@app.route("/api/system/backup-ops", methods=["POST"])
def api_system_backup_ops():
    actor, err = _require_superadmin()
    if err:
        return err
    body = request.get_json() or {}
    action = str(body.get("action") or "").strip()
    if action not in ALLOWED_BACKUP_OPS:
        return jsonify({"ok": False, "message": "Thao tác không hợp lệ"}), 400
    snapshot_id = str(body.get("snapshot_id") or "").strip()
    detail_obj = {"action": action, "snapshot_id": snapshot_id or None, "source": "backup_center"}
    try:
        append_audit_event(
            str(actor.get("username") or ""),
            "backup_ops",
            json.dumps(detail_obj, ensure_ascii=False),
        )
    except Exception:
        pass
    return jsonify(
        {
            "ok": True,
            "message": _BACKUP_OPS_MESSAGES.get(action, "Đã ghi nhận thao tác backup."),
        }
    )


@app.route("/api/system/tenants-directory", methods=["GET"])
def api_system_tenants_directory():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        rows = list_tenants_directory()
        return jsonify({"ok": True, "data": rows})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/company-admins", methods=["GET"])
def api_system_company_admins():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        rows = list_company_admins_for_superadmin()
        return jsonify({"ok": True, "data": rows})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/pipeline-jobs", methods=["GET"])
def api_system_pipeline_jobs():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        # Một dòng / tenant — đồng bộ workspace (tenant record trên disk), không phải bảng job riêng
        rows = list_tenant_pipeline_jobs()
        return jsonify({"ok": True, "data": rows})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/usage-snapshot", methods=["GET"])
def api_system_usage_snapshot():
    _actor, err = _require_superadmin()
    if err:
        return err
    try:
        rows = list_usage_snapshot()
        return jsonify({"ok": True, "data": rows})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/system/bootstrap-tenant", methods=["POST"])
def api_system_bootstrap_tenant():
    actor, err = _require_superadmin()
    if err:
        return err
    body = request.get_json() or {}
    company_id = str(body.get("company_id") or body.get("tenant_id") or "")
    company_name = str(body.get("company_name") or body.get("name") or "")
    tax_code = body.get("tax_code")
    industry = body.get("industry")
    admin_username = str(body.get("admin_username") or "")
    admin_password = str(body.get("admin_password") or "")
    admin_email = str(body.get("admin_email") or "")
    admin_full_name = str(body.get("admin_full_name") or body.get("full_name") or "")
    plan_code = str(body.get("plan_code") or "starter")
    ok, msg, payload = bootstrap_company_with_admin(
        company_id,
        company_name,
        tax_code if tax_code is not None else None,
        industry if industry is not None else None,
        admin_username,
        admin_password,
        admin_email,
        admin_full_name,
        plan_code,
        str(actor.get("username") or ""),
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg, "data": payload})


_EVAL_SUMMARY_PATH = ROOT_DIR.parent / "evaluation" / "results" / "eval_summary_v1.json"
_EVAL_SUMMARY_DEFAULT = {"total_scored": 0, "message": "No evaluation summary available"}


@app.route("/api/system/ai-quality-summary", methods=["GET"])
def api_system_ai_quality_summary():
    _, err = _require_superadmin()
    if err:
        return err
    try:
        if not _EVAL_SUMMARY_PATH.exists():
            return jsonify({"ok": True, "data": _EVAL_SUMMARY_DEFAULT})
        data = json.loads(_EVAL_SUMMARY_PATH.read_text(encoding="utf-8"))
        return jsonify({"ok": True, "data": data})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500


@app.route("/api/invitations", methods=["GET"])
def api_list_invitations():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403

    company_id, err = _company_scope(actor)
    if err:
        return err
    try:
        rows = list_invitations_for_company(company_id)
    except Exception as e:
        err = str(e)
        if "invitations" in err.lower() and ("1146" in err or "doesn't exist" in err.lower()):
            return jsonify({"ok": True, "data": [], "hint": "migration"}), 200
        return jsonify({"ok": False, "message": str(e)}), 500
    return jsonify({"ok": True, "data": [_serialize_invitation_row(r) for r in rows]})


@app.route("/api/invitations/accept-preview", methods=["GET"])
def api_invitation_accept_preview():
    tok = (request.args.get("token") or "").strip()
    if not tok:
        return jsonify({"ok": False, "message": "Thiếu token"}), 400
    try:
        row = get_invitation_preview_public(tok)
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500
    if not row:
        return jsonify({"ok": False, "message": "Token không hợp lệ."}), 404
    if row.get("status") not in ("pending", "email_failed"):
        return jsonify({"ok": False, "message": "Lời mời không còn hiệu lực."}), 410
    if row.get("expires_at") and row["expires_at"] < datetime.now():
        return jsonify({"ok": False, "message": "Lời mời đã hết hạn."}), 410
    return jsonify({
        "ok": True,
        "email": row["email"],
        "full_name": row["full_name"],
        "role": row["role"],
        "company_name": row.get("company_name"),
    })


@app.route("/api/invitations/accept", methods=["POST"])
def api_invitation_accept():
    data = request.get_json() or {}
    tok = (data.get("token") or "").strip()
    password = (data.get("password") or "").strip()
    if not tok:
        return jsonify({"ok": False, "message": "Thiếu token."}), 400
    try:
        ok, msg = accept_invitation_service(token=tok, password=password)
    except Exception as e:
        err = str(e)
        if "invitations" in err.lower() and ("1146" in err or "doesn't exist" in err.lower()):
            return jsonify({"ok": False, "message": "Hệ thống chưa sẵn sàng (migration)."}), 503
        return jsonify({"ok": False, "message": str(e)}), 500
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "username": msg})


@app.route("/api/invitations/<int:inv_id>", methods=["PATCH"])
def api_patch_invitation(inv_id):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor or actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    body = request.get_json() or {}
    ok, msg = patch_invitation(
        inv_id,
        company_id=company_id,
        actor_id=actor["id"],
        actor_role=actor.get("role") or "",
        email=body.get("email"),
        full_name=body.get("full_name") or body.get("fullName"),
        role=body.get("role"),
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg})


@app.route("/api/invitations/<int:inv_id>/resend", methods=["POST"])
def api_resend_invitation(inv_id):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor or actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT name FROM companies WHERE id = %s LIMIT 1",
            (company_id,),
        )
        co = cursor.fetchone()
        if not co:
            return jsonify({"ok": False, "message": "Không tìm thấy công ty."}), 400
        company_name = co["name"]
    finally:
        if conn:
            conn.close()
    ok, msg = resend_invitation(
        inv_id,
        company_id=company_id,
        company_name=company_name,
        actor_id=actor["id"],
        actor_role=actor.get("role") or "",
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg})


@app.route("/api/invitations/<int:inv_id>/cancel", methods=["POST"])
def api_cancel_invitation(inv_id):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor or actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    ok, msg = cancel_invitation(
        inv_id, company_id=company_id, actor_id=actor["id"],
        actor_role=actor.get("role") or "",
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg})


@app.route("/api/invitations/<int:inv_id>", methods=["DELETE"])
def api_delete_invitation(inv_id):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor or actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    ok, msg = delete_invitation(
        inv_id, company_id=company_id, actor_id=actor["id"],
        actor_role=actor.get("role") or "",
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg})


@app.route("/api/company/employees", methods=["GET"])
def api_company_employees():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin", "Manager"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    rows = list_company_employees(company_id)
    out = []
    for r in rows:
        d = dict(r)
        out.append({
            "id": d["id"],
            "username": d["username"],
            "full_name": d.get("full_name"),
            "email": d.get("email"),
            "role": d.get("role"),
            "initials": d.get("initials"),
            "status": d.get("status"),
            "phone": d.get("phone"),
            "joined_at": d["joined_at"].isoformat()
            if d.get("joined_at") and hasattr(d["joined_at"], "isoformat")
            else (str(d["joined_at"]) if d.get("joined_at") else None),
        })
    return jsonify({"ok": True, "data": out})


@app.route("/api/company/employees/<int:user_id>", methods=["PATCH"])
def api_patch_company_employee(user_id):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    body = request.get_json() or {}
    raw = (body.get("status") or "").strip().lower()
    if raw in ("locked", "inactive", "khóa"):
        new_status = "inactive"
    elif raw in ("active", "hoạt động"):
        new_status = "active"
    else:
        return jsonify({"ok": False, "message": "Cần status: active hoặc inactive."}), 400
    ok, msg = set_company_employee_status(
        company_id=company_id,
        target_user_id=user_id,
        new_status=new_status,
        actor_id=actor["id"],
        actor_role=actor.get("role") or "",
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg})


@app.route("/api/company/employees/<int:user_id>", methods=["DELETE"])
def api_delete_company_employee(user_id):
    """Gỡ nhân viên khỏi công ty (và xóa user nếu không còn tenant nào) — để mời lại từ đầu."""
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    ok, msg = remove_company_employee(
        company_id=company_id,
        target_user_id=user_id,
        actor_id=actor["id"],
        actor_role=actor.get("role") or "",
    )
    if not ok:
        return jsonify({"ok": False, "message": msg}), 400
    return jsonify({"ok": True, "message": msg})


@app.route("/api/company/permissions", methods=["GET"])
def api_get_company_permissions():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    users, grants, perr = get_permission_matrix(company_id)
    if perr and "Chưa có bảng" in perr:
        return jsonify({"ok": False, "message": perr}), 503
    if perr:
        return jsonify({"ok": False, "message": perr}), 500
    return jsonify({
        "ok": True,
        "users": users,
        "grants": grants,
        "keys": list(FIAM_PERMISSION_KEYS),
    })


@app.route("/api/company/permissions", methods=["PUT"])
def api_put_company_permissions():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    body = request.get_json() or {}
    raw_grants = body.get("grants") or {}
    grants_norm = {}
    for uid, pmap in raw_grants.items():
        if not isinstance(pmap, dict):
            continue
        uid_s = str(uid).strip()
        inner = {}
        for k, v in pmap.items():
            if k not in FIAM_PERMISSION_KEYS:
                continue
            inner[k] = bool(v)
        grants_norm[uid_s] = inner
    ok, msg = save_permission_matrix(company_id, grants_norm)
    if not ok:
        code = 503 if "Chưa có bảng" in msg else 400
        return jsonify({"ok": False, "message": msg}), code
    return jsonify({"ok": True, "message": msg})


@app.route("/api/company/profile", methods=["GET"])
def api_get_company_profile():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    try:
        row = get_company_profile(company_id)
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500
    if row is None:
        return jsonify({"ok": False, "message": "Không tìm thấy công ty."}), 404
    extra = row.pop("extra_settings_parsed", {}) or {}
    return jsonify({"ok": True, "company": row, "extra": extra})


@app.route("/api/company/profile", methods=["PATCH"])
def api_patch_company_profile():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 401
    actor = _verify_token(token)
    if not actor:
        return jsonify({"ok": False, "message": "Token không hợp lệ"}), 401
    if actor.get("role") not in ("SuperAdmin", "CompanyAdmin"):
        return jsonify({"ok": False, "message": "Forbidden"}), 403
    company_id, err = _company_scope(actor)
    if err:
        return err
    data = request.get_json() or {}
    patch = {}
    if "name" in data:
        patch["name"] = data.get("name")
    for a, b in (
        ("tax", "tax"),
        ("industry", "industry"),
        ("phone", "phone"),
        ("email", "email"),
        ("city", "city"),
    ):
        if b in data:
            patch[a] = data.get(b)
    if "extra_settings" in data and isinstance(data["extra_settings"], dict):
        patch["extra_settings"] = data["extra_settings"]
    ok, msg = patch_company_profile(company_id, patch)
    if not ok:
        code = 503 if "extra_settings" in msg and "Chưa có cột" in msg else 400
        return jsonify({"ok": False, "message": msg}), code
    return jsonify({"ok": True, "message": msg})


# ═══════════════════════════════════════════════════════════════════
# MULTI-COMPANY MANAGEMENT (công ty kế toán quản lý nhiều công ty khách)
# ═══════════════════════════════════════════════════════════════════

def _require_actor_any():
    """Xác thực token, trả về (actor, None) hoặc (None, error_response) — mọi role."""
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return None, (jsonify({"ok": False, "message": "Thiếu token"}), 401)
    actor = _verify_token(token)
    if not actor:
        return None, (jsonify({"ok": False, "message": "Token không hợp lệ hoặc đã hết hạn"}), 401)
    return actor, None


@app.route("/api/companies", methods=["GET"])
def api_list_companies():
    """
    Danh sách công ty khách hàng (company_type='client') user có quyền truy cập.
    - CompanyAdmin / Accountant / Manager: công ty trong user_companies
    - SuperAdmin: tất cả (limit 500)
    """
    actor, err = _require_actor_any()
    if err:
        return err

    role = actor.get("role")
    user_id = int(actor["id"])
    user_email = actor.get("email", "?")

    logger.info("[companies] GET user_id=%s email=%s role=%s", user_id, user_email, role)

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        if role == "SuperAdmin":
            cur.execute("""
                SELECT c.id, c.name, c.tax, c.city, c.industry, c.phone, c.email,
                       c.status, c.created_at, c.company_type,
                       (SELECT COUNT(*) FROM user_companies uc2 WHERE uc2.company_id = c.id) AS member_count
                FROM companies c
                WHERE c.company_type = 'client'
                ORDER BY c.created_at DESC
                LIMIT 500
            """)
        else:
            cur.execute("""
                SELECT c.id, c.name, c.tax, c.city, c.industry, c.phone, c.email,
                       c.status, c.created_at, c.company_type,
                       (SELECT COUNT(*) FROM user_companies uc2 WHERE uc2.company_id = c.id) AS member_count
                FROM companies c
                JOIN user_companies uc ON uc.company_id = c.id
                WHERE uc.user_id = %s
                  AND c.company_type = 'client'
                ORDER BY c.created_at DESC
            """, (user_id,))

        rows = cur.fetchall() or []
        for r in rows:
            if r.get("created_at") and hasattr(r["created_at"], "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
        cur.close()

        logger.info("[companies] GET user_id=%s → %d companies", user_id, len(rows))
        return jsonify({"ok": True, "companies": rows, "total": len(rows)})

    except Exception as e:
        logger.error("[companies] GET user_id=%s EXCEPTION: %s\n%s",
                     user_id, str(e), traceback.format_exc())
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/companies", methods=["POST"])
def api_create_company():
    """
    Tạo công ty khách hàng mới.
    Chỉ CompanyAdmin và SuperAdmin.
    Body: {name (required), tax?, industry?, phone?, city?, email?}
    """
    actor, err = _require_actor_any()
    if err:
        return err

    role = actor.get("role")
    if role not in ("CompanyAdmin", "SuperAdmin"):
        return jsonify({"ok": False, "message": "Chỉ Admin công ty hoặc SuperAdmin mới được tạo công ty."}), 403

    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "message": "Tên công ty không được để trống."}), 400

    tax      = (data.get("tax")      or "").strip() or None
    industry = (data.get("industry") or "").strip() or None
    phone    = (data.get("phone")    or "").strip() or None
    city     = (data.get("city")     or "").strip() or None
    email    = (data.get("email")    or "").strip() or None

    company_id = _generate_company_id(name)
    user_id = int(actor["id"])

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        # Giải quyết xung đột ID (rất hiếm)
        cur.execute("SELECT id FROM companies WHERE id = %s", (company_id,))
        if cur.fetchone():
            import time as _time
            company_id = company_id[:8] + str(int(_time.time()))[-6:]

        cur.execute(
            """INSERT INTO companies
               (id, name, tax, city, industry, phone, email, status, company_type, owner_user_id, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', 'client', %s, NOW())""",
            (company_id, name, tax, city, industry, phone, email, user_id),
        )
        # Tự động gán admin tạo công ty vào user_companies
        cur.execute(
            "INSERT IGNORE INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (user_id, company_id),
        )
        conn.commit()

        # Tạo workspace thư mục (non-blocking)
        try:
            from tenant_workspace import ensure_company_workspace
            ensure_company_workspace(company_id)
        except Exception:
            pass

        append_audit_event(
            actor.get("username", "?"),
            "create_client_company",
            f"Tạo công ty khách hàng: {name} ({company_id})",
        )
        cur.close()
        return jsonify({
            "ok": True,
            "message": f"Đã tạo công ty '{name}' ({company_id})",
            "company_id": company_id,
        })

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/companies/<string:company_id>/members", methods=["GET"])
def api_get_company_members(company_id: str):
    """Danh sách thành viên (user) của một công ty cụ thể."""
    actor, err = _require_actor_any()
    if err:
        return err

    role = actor.get("role")
    actor_id = int(actor["id"])

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        # Kiểm tra quyền: phải là thành viên hoặc SuperAdmin
        if role != "SuperAdmin":
            cur.execute(
                "SELECT 1 FROM user_companies WHERE user_id=%s AND company_id=%s",
                (actor_id, company_id),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "message": "Không có quyền xem công ty này."}), 403

        cur.execute("""
            SELECT u.id AS user_id, u.username, u.full_name, u.role, u.email,
                   u.status, uc.created_at AS joined_at
            FROM user_companies uc
            JOIN users u ON uc.user_id = u.id
            WHERE uc.company_id = %s
            ORDER BY uc.created_at ASC
        """, (company_id,))
        members = cur.fetchall() or []
        for m in members:
            if m.get("joined_at") and hasattr(m["joined_at"], "isoformat"):
                m["joined_at"] = m["joined_at"].isoformat()

        cur.close()
        return jsonify({"ok": True, "members": members, "total": len(members)})

    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/companies/<string:company_id>/members", methods=["POST"])
def api_add_company_member(company_id: str):
    """
    Gán một user vào công ty.
    Body: {user_id: int}
    Chỉ CompanyAdmin (của công ty đó) hoặc SuperAdmin.
    """
    actor, err = _require_actor_any()
    if err:
        return err

    role = actor.get("role")
    actor_id = int(actor["id"])

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        if role not in ("SuperAdmin", "CompanyAdmin"):
            return jsonify({"ok": False, "message": "Chỉ Admin công ty hoặc SuperAdmin mới được gán thành viên."}), 403

        if role == "CompanyAdmin":
            cur.execute(
                "SELECT 1 FROM user_companies WHERE user_id=%s AND company_id=%s",
                (actor_id, company_id),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "message": "Không có quyền quản lý công ty này."}), 403

        data = request.get_json() or {}
        raw_uid = data.get("user_id")
        if not raw_uid:
            return jsonify({"ok": False, "message": "Thiếu user_id."}), 400
        target_uid = int(raw_uid)

        cur.execute(
            "SELECT id, username, full_name FROM users WHERE id=%s AND status='active'",
            (target_uid,),
        )
        target = cur.fetchone()
        if not target:
            return jsonify({"ok": False, "message": "Không tìm thấy user hoặc user chưa active."}), 404

        cur.execute(
            "INSERT IGNORE INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (target_uid, company_id),
        )
        conn.commit()
        cur.close()
        return jsonify({"ok": True, "message": f"Đã gán {target['full_name']} vào công ty."})

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/companies/<string:company_id>/members/<int:target_user_id>", methods=["DELETE"])
def api_remove_company_member(company_id: str, target_user_id: int):
    """Gỡ một user khỏi công ty."""
    actor, err = _require_actor_any()
    if err:
        return err

    role = actor.get("role")
    actor_id = int(actor["id"])

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        if role not in ("SuperAdmin", "CompanyAdmin"):
            return jsonify({"ok": False, "message": "Chỉ Admin công ty hoặc SuperAdmin mới được gỡ thành viên."}), 403

        if role == "CompanyAdmin":
            cur.execute(
                "SELECT 1 FROM user_companies WHERE user_id=%s AND company_id=%s",
                (actor_id, company_id),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "message": "Không có quyền quản lý công ty này."}), 403
            if target_user_id == actor_id:
                return jsonify({"ok": False, "message": "Không thể gỡ chính mình khỏi công ty."}), 400

        cur.execute(
            "DELETE FROM user_companies WHERE user_id=%s AND company_id=%s",
            (target_user_id, company_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"ok": False, "message": "Không tìm thấy bản ghi để xóa."}), 404

        cur.close()
        return jsonify({"ok": True, "message": "Đã gỡ thành viên khỏi công ty."})

    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"ok": False, "message": str(e)}), 500
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    required_keys = ["DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME", "JWT_SECRET", "SESSION_SECRET"]
    ok, missing = validate_required_env(required_keys)
    if not ok:
        raise RuntimeError(f"Missing required env vars: {', '.join(missing)}")
    host = str(get_env("API_HOST", "0.0.0.0"))
    port = int(get_env("API_PORT", "5000"))
    debug = str(get_env("API_DEBUG", "false")).lower() in ("1", "true", "yes")
    app.run(host=host, port=port, debug=debug)
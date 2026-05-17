"""
Luồng lời mời SaaS: bảng invitations, accept tạo user (không tạo user lúc gửi mail).
"""
from datetime import datetime, timedelta

from services.db_service import get_db_connection
from email_service import generate_invite_token, send_invite_email
from services.security_service import hash_password


def _ensure_invitations_table(conn) -> None:
    """Idempotent: create the invitations table if it doesn't exist yet."""
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS invitations (
            id           INT AUTO_INCREMENT PRIMARY KEY,
            company_id   VARCHAR(20)  NOT NULL,
            email        VARCHAR(100) NOT NULL,
            full_name    VARCHAR(100) NOT NULL,
            role         ENUM('CompanyAdmin','Accountant','Manager') NOT NULL,
            status       ENUM('pending','accepted','expired','cancelled','email_failed')
                         NOT NULL DEFAULT 'pending',
            token        VARCHAR(128) NOT NULL,
            sent_by      VARCHAR(50)  NULL,
            sent_at      TIMESTAMP    NULL,
            accepted_at  TIMESTAMP    NULL,
            expires_at   TIMESTAMP    NOT NULL,
            created_at   TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
            updated_at   TIMESTAMP    DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uq_invitations_token (token),
            KEY idx_inv_company (company_id),
            KEY idx_inv_email   (email),
            KEY idx_inv_status  (status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
    )
    cur.close()


def ensure_invitations_table() -> None:
    """Public one-shot helper — call once at app startup to guarantee the table exists."""
    conn = None
    try:
        conn = get_db_connection()
        _ensure_invitations_table(conn)
    finally:
        if conn:
            conn.close()


def mark_invitations_expired(conn) -> None:
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE invitations
        SET status = 'expired'
        WHERE status = 'pending' AND expires_at < NOW()
        """
    )


def _ensure_users_joined_at_column(cursor) -> None:
    """DB cũ có thể chưa chạy migration users.joined_at — thêm cột nếu thiếu."""
    cursor.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'users'
          AND COLUMN_NAME = 'joined_at'
        """
    )
    row = cursor.fetchone()
    cnt = int((row.get("cnt") if isinstance(row, dict) else row[0]) or 0)
    if cnt == 0:
        cursor.execute(
            "ALTER TABLE users ADD COLUMN joined_at TIMESTAMP NULL AFTER invited_at"
        )


def _actor_can_manage_company(cursor, actor_id: int, company_id: str, actor_role: str) -> bool:
    if actor_role == "SuperAdmin":
        return True
    cursor.execute(
        """
        SELECT 1 FROM user_companies WHERE user_id = %s AND company_id = %s LIMIT 1
        """,
        (actor_id, company_id),
    )
    return bool(cursor.fetchone())


def create_invitation_flow(
    *,
    company_id: str,
    company_name: str,
    email: str,
    full_name: str,
    role: str,
    sent_by_username: str,
    actor_id: int,
    verify_membership: bool,
) -> tuple[bool, str, int | None]:
    """
    INSERT invitation, gửi email. Không tạo users.
    Trả (ok, message, invitation_id).
    """
    email = email.strip().lower()
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        _ensure_invitations_table(conn)
        mark_invitations_expired(conn)

        cursor.execute(
            "SELECT id, status FROM users WHERE email = %s LIMIT 1",
            (email,),
        )
        ex_user = cursor.fetchone()
        if ex_user and ex_user.get("status") == "active":
            return False, f"Email {email} đã có tài khoản hoạt động.", None

        cursor.execute(
            """
            SELECT id FROM invitations
            WHERE company_id = %s AND email = %s AND status = 'pending' AND expires_at > NOW()
            LIMIT 1
            """,
            (company_id, email),
        )
        if cursor.fetchone():
            return False, "Đã có lời mời đang chờ cho email này.", None

        token = generate_invite_token()
        if len(token) > 120:
            token = token[:120]
        expires_at = datetime.now() + timedelta(days=7)

        if verify_membership:
            cursor.execute(
                """
                SELECT 1 FROM user_companies uc
                WHERE uc.user_id = %s AND uc.company_id = %s LIMIT 1
                """,
                (actor_id, company_id),
            )
            if not cursor.fetchone():
                return False, "Bạn không thuộc công ty này.", None

        cursor.execute(
            """
            INSERT INTO invitations
                (company_id, email, full_name, role, status, token, sent_by, sent_at, expires_at)
            VALUES (%s, %s, %s, %s, 'pending', %s, %s, NOW(), %s)
            """,
            (company_id, email, full_name, role, token, sent_by_username, expires_at),
        )
        inv_id = cursor.lastrowid
        conn.commit()

        sent = send_invite_email(
            email,
            token,
            full_name=full_name,
            company_name=company_name,
            role=role,
        )
        if not sent:
            cursor.execute(
                "UPDATE invitations SET status = 'email_failed' WHERE id = %s",
                (inv_id,),
            )
            conn.commit()
            try:
                from email_service import smtp_config_status
                cfg = smtp_config_status()
                hint = "; ".join(cfg["issues"]) if cfg["issues"] else "xem docker logs fiam_api | grep SMTP"
            except Exception as _diag_exc:
                hint = f"(diagnostic không khả dụng: {type(_diag_exc).__name__})"
            return (
                False,
                f"Lời mời đã lưu (id={inv_id}) nhưng không gửi được email. "
                f"Kiểm tra cấu hình SMTP: {hint}",
                inv_id,
            )

        return True, f"Đã gửi lời mời tới {email}.", inv_id
    except Exception as e:
        if conn:
            conn.rollback()
        return False, f"Lỗi: {type(e).__name__}: {e}", None
    finally:
        if conn:
            conn.close()


def list_invitations_for_company(company_id: str) -> list[dict]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        _ensure_invitations_table(conn)
        mark_invitations_expired(conn)
        conn.commit()
        cursor.execute(
            """
            SELECT id, company_id, email, full_name, role, status, sent_by, sent_at, accepted_at, expires_at
            FROM invitations
            WHERE company_id = %s
            ORDER BY COALESCE(sent_at, created_at) DESC
            LIMIT 200
            """,
            (company_id,),
        )
        return cursor.fetchall() or []
    finally:
        if conn:
            conn.close()


def get_invitation_preview_public(token: str) -> dict | None:
    if not token or not str(token).strip():
        return None
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        _ensure_invitations_table(conn)
        mark_invitations_expired(conn)
        conn.commit()
        cursor.execute(
            """
            SELECT i.*, c.name AS company_name
            FROM invitations i
            JOIN companies c
              ON (c.id COLLATE utf8mb4_unicode_ci) = (i.company_id COLLATE utf8mb4_unicode_ci)
            WHERE i.token = %s
            LIMIT 1
            """,
            (token.strip(),),
        )
        row = cursor.fetchone()
        return row
    finally:
        if conn:
            conn.close()


def accept_invitation(*, token: str, password: str) -> tuple[bool, str]:
    token = (token or "").strip()
    password = (password or "").strip()
    if len(password) < 8:
        return False, "Mật khẩu ít nhất 8 ký tự."
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        _ensure_invitations_table(conn)
        _ensure_users_joined_at_column(cursor)
        mark_invitations_expired(conn)
        conn.commit()
        cursor.execute(
            """
            SELECT * FROM invitations
            WHERE token = %s AND status IN ('pending', 'email_failed') LIMIT 1
            """,
            (token,),
        )
        inv = cursor.fetchone()
        if not inv:
            return False, "Token không hợp lệ hoặc lời mời đã xử lý."
        if inv["expires_at"] and inv["expires_at"] < datetime.now():
            cursor.execute(
                "UPDATE invitations SET status = 'expired' WHERE id = %s",
                (inv["id"],),
            )
            conn.commit()
            return False, "Lời mời đã hết hạn."

        email = inv["email"].strip().lower()
        company_id = inv["company_id"]
        full_name = inv["full_name"]
        role = inv["role"]

        cursor.execute("SELECT id, status, username FROM users WHERE email = %s LIMIT 1", (email,))
        exists = cursor.fetchone()
        if exists and exists.get("status") == "active":
            uid = int(exists["id"])
            cursor.execute(
                "SELECT 1 FROM user_companies WHERE user_id = %s AND company_id = %s LIMIT 1",
                (uid, company_id),
            )
            if cursor.fetchone():
                cursor.execute(
                    "UPDATE invitations SET status = 'accepted', accepted_at = NOW() WHERE id = %s",
                    (inv["id"],),
                )
                conn.commit()
                return True, str(exists.get("username") or "")
            cursor.execute(
                "INSERT INTO user_companies (user_id, company_id) VALUES (%s, %s)",
                (uid, company_id),
            )
            cursor.execute(
                """
                UPDATE invitations
                SET status = 'accepted', accepted_at = NOW()
                WHERE id = %s
                """,
                (inv["id"],),
            )
            conn.commit()
            return True, str(exists.get("username") or "")

        username_base = email.split("@")[0].lower().replace(".", "_")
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
            initials = (full_name[:2] or "?").upper()

        cursor.execute(
            """
            INSERT INTO users
                (username, password, full_name, email, role, initials, status,
                 invited_by, invited_at, joined_at)
            VALUES (%s, %s, %s, %s, %s, %s, 'active', %s, NOW(), NOW())
            """,
            (
                username,
                hash_password(password),
                full_name,
                email,
                role,
                initials,
                inv.get("sent_by") or "",
            ),
        )
        uid = cursor.lastrowid
        cursor.execute(
            "INSERT INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (uid, company_id),
        )
        cursor.execute(
            """
            UPDATE invitations
            SET status = 'accepted', accepted_at = NOW()
            WHERE id = %s
            """,
            (inv["id"],),
        )
        conn.commit()
        return True, username
    except Exception as e:
        if conn:
            conn.rollback()
        return False, f"Lỗi: {type(e).__name__}: {e}"
    finally:
        if conn:
            conn.close()


def patch_invitation(
    inv_id: int,
    *,
    company_id: str,
    actor_id: int,
    actor_role: str,
    email: str | None = None,
    full_name: str | None = None,
    role: str | None = None,
) -> tuple[bool, str]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM invitations WHERE id = %s AND company_id = %s",
            (inv_id, company_id),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy lời mời."
        if row["status"] not in ("pending", "email_failed"):
            return False, "Chỉ sửa được lời mời đang chờ / lỗi gửi mail."
        if not _actor_can_manage_company(cursor, actor_id, company_id, actor_role):
            return False, "Không có quyền."

        sets = []
        params = []
        if email is not None and email.strip():
            sets.append("email = %s")
            params.append(email.strip().lower())
        if full_name is not None and full_name.strip():
            sets.append("full_name = %s")
            params.append(full_name.strip())
        if role is not None and role.strip():
            sets.append("role = %s")
            params.append(role.strip())
        if not sets:
            return False, "Không có trường cập nhật."
        params.append(inv_id)
        cursor.execute(
            f"UPDATE invitations SET {', '.join(sets)} WHERE id = %s",
            tuple(params),
        )
        conn.commit()
        return True, "Đã cập nhật."
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()


def resend_invitation(
    inv_id: int,
    *,
    company_id: str,
    company_name: str,
    actor_id: int,
    actor_role: str,
) -> tuple[bool, str]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM invitations WHERE id = %s AND company_id = %s",
            (inv_id, company_id),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy."
        if row["status"] not in ("pending", "email_failed", "expired"):
            return False, "Không gửi lại được trạng thái hiện tại."
        if not _actor_can_manage_company(cursor, actor_id, company_id, actor_role):
            return False, "Không có quyền."

        token = generate_invite_token()
        if len(token) > 120:
            token = token[:120]
        expires_at = datetime.now() + timedelta(days=7)
        cursor.execute(
            """
            UPDATE invitations
            SET token = %s, status = 'pending', expires_at = %s, sent_at = NOW()
            WHERE id = %s
            """,
            (token, expires_at, inv_id),
        )
        conn.commit()

        ok = send_invite_email(
            row["email"],
            token,
            full_name=row["full_name"],
            company_name=company_name,
            role=row["role"],
        )
        if not ok:
            cursor.execute(
                "UPDATE invitations SET status = 'email_failed' WHERE id = %s",
                (inv_id,),
            )
            conn.commit()
            return False, "Gửi email thất bại (SMTP)."
        return True, "Đã gửi lại email."
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()


def cancel_invitation(
    inv_id: int, *, company_id: str, actor_id: int, actor_role: str
) -> tuple[bool, str]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT status FROM invitations WHERE id = %s AND company_id = %s",
            (inv_id, company_id),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy."
        if row["status"] not in ("pending", "email_failed", "expired"):
            return False, "Chỉ huỷ được lời mời chưa được chấp nhận."
        if not _actor_can_manage_company(cursor, actor_id, company_id, actor_role):
            return False, "Không có quyền."
        cursor.execute(
            "UPDATE invitations SET status = 'cancelled' WHERE id = %s",
            (inv_id,),
        )
        conn.commit()
        return True, "Đã huỷ lời mời."
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()


def delete_invitation(
    inv_id: int, *, company_id: str, actor_id: int, actor_role: str
) -> tuple[bool, str]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT status FROM invitations WHERE id = %s AND company_id = %s",
            (inv_id, company_id),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy."
        if row["status"] == "accepted":
            return False, "Không xoá lời mời đã chấp nhận."
        if not _actor_can_manage_company(cursor, actor_id, company_id, actor_role):
            return False, "Không có quyền."
        cursor.execute(
            "DELETE FROM invitations WHERE id = %s",
            (inv_id,),
        )
        conn.commit()
        return True, "Đã xoá."
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()




def set_company_employee_status(
    *,
    company_id: str,
    target_user_id: int,
    new_status: str,
    actor_id: int,
    actor_role: str,
) -> tuple[bool, str]:
    """Khóa = inactive, mở khóa = active (khớp Streamlit SuperAdmin)."""
    if new_status not in ("active", "inactive"):
        return False, "Trạng thái không hợp lệ."
    if actor_role not in ("SuperAdmin", "CompanyAdmin"):
        return False, "Chỉ Admin công ty hoặc SuperAdmin được thao tác."
    if actor_id == target_user_id and new_status == "inactive":
        return False, "Không thể tự khóa tài khoản của chính mình."

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        if not _actor_can_manage_company(cursor, actor_id, company_id, actor_role):
            return False, "Không có quyền quản lý công ty này."
        cursor.execute(
            """
            SELECT u.id, u.role, u.status
            FROM users u
            INNER JOIN user_companies uc ON uc.user_id = u.id AND uc.company_id = %s
            WHERE u.id = %s
            LIMIT 1
            """,
            (company_id, target_user_id),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy nhân viên trong công ty."
        if row.get("role") == "SuperAdmin" and actor_role != "SuperAdmin":
            return False, "Không thể thay đổi trạng thái SuperAdmin."

        cur = (row.get("status") or "").strip().lower()
        if new_status == "inactive" and cur != "active":
            return False, "Chỉ có thể khóa tài khoản đang hoạt động."
        if new_status == "active" and cur != "inactive":
            return False, "Chỉ có thể mở khóa tài khoản đang ở trạng thái khóa."

        cursor.execute(
            "UPDATE users SET status = %s WHERE id = %s",
            (new_status, target_user_id),
        )
        conn.commit()
        return True, "Đã cập nhật trạng thái."
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()


def remove_company_employee(
    *,
    company_id: str,
    target_user_id: int,
    actor_id: int,
    actor_role: str,
) -> tuple[bool, str]:
    """
    Gỡ nhân viên khỏi tenant: xóa user_companies, phiên đăng nhập;
    nếu user không còn công ty nào → xóa luôn bản ghi users (để mời lại cùng email).
    """
    if actor_id == target_user_id:
        return False, "Không thể gỡ chính mình khỏi công ty."
    if actor_role not in ("SuperAdmin", "CompanyAdmin"):
        return False, "Chỉ Admin công ty hoặc SuperAdmin được thao tác."

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        if not _actor_can_manage_company(cursor, actor_id, company_id, actor_role):
            return False, "Không có quyền quản lý công ty này."

        cursor.execute(
            """
            SELECT u.id, u.role
            FROM users u
            INNER JOIN user_companies uc ON uc.user_id = u.id AND uc.company_id = %s
            WHERE u.id = %s
            LIMIT 1
            """,
            (company_id, target_user_id),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy nhân viên trong công ty."
        tgt_role = str(row.get("role") or "").strip()
        if tgt_role == "SuperAdmin":
            return False, "Không thể xóa SuperAdmin."
        if tgt_role == "CompanyAdmin" and actor_role != "SuperAdmin":
            return False, "Chỉ SuperAdmin mới gỡ được Admin công ty khỏi tenant."

        try:
            cursor.execute(
                "DELETE FROM login_sessions WHERE user_id = %s",
                (target_user_id,),
            )
        except Exception:
            pass

        cursor.execute(
            "DELETE FROM user_companies WHERE user_id = %s AND company_id = %s",
            (target_user_id, company_id),
        )

        cursor.execute(
            "SELECT COUNT(*) AS c FROM user_companies WHERE user_id = %s",
            (target_user_id,),
        )
        cnt_row = cursor.fetchone() or {}
        remaining = int(cnt_row.get("c") or 0)
        if remaining == 0:
            cursor.execute("DELETE FROM users WHERE id = %s", (target_user_id,))

        conn.commit()
        return (
            True,
            "Đã gỡ nhân viên. Nếu tài khoản bị xóa hẳn, bạn có thể mời lại bằng cùng email.",
        )
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()


def list_company_employees(company_id: str) -> list[dict]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        _ensure_users_joined_at_column(cursor)
        cursor.execute(
            """
            SELECT u.id, u.username, u.full_name, u.email, u.role, u.initials, u.status,
                   u.phone,
                   COALESCE(u.joined_at, u.created_at) AS joined_at
            FROM users u
            INNER JOIN user_companies uc ON uc.user_id = u.id
            WHERE (uc.company_id COLLATE utf8mb4_unicode_ci) = (%s COLLATE utf8mb4_unicode_ci)
            ORDER BY u.full_name
            """,
            (company_id,),
        )
        return cursor.fetchall() or []
    finally:
        if conn:
            conn.close()


def recent_accepted_invitations(company_id: str, limit: int = 5) -> list[dict]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT full_name, email, accepted_at
            FROM invitations
            WHERE company_id = %s AND status = 'accepted' AND accepted_at IS NOT NULL
            ORDER BY accepted_at DESC
            LIMIT %s
            """,
            (company_id, limit),
        )
        return cursor.fetchall() or []
    finally:
        if conn:
            conn.close()

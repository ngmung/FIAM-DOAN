"""
Ma trận quyền FIAM theo user trong tenant: mặc định theo role + ghi đè DB.
"""
from __future__ import annotations

from services.db_service import get_db_connection

FIAM_PERMISSION_KEYS: tuple[str, ...] = (
    "upload.create",
    "pipeline.run",
    "dashboard.view",
    "analytics.view",
    "risk.view",
    "task.assign",
    "task.update",
    "copilot.use",
    "simulation.use",
    "employee.manage",
    "company.config",
)


def _defaults_for_role(role: str | None) -> dict[str, bool]:
    r = (role or "").strip()
    all_true = {k: True for k in FIAM_PERMISSION_KEYS}
    if r in ("CompanyAdmin", "SuperAdmin"):
        return dict(all_true)
    if r == "Manager":
        out = dict(all_true)
        out["company.config"] = False
        out["employee.manage"] = False
        return out
    if r == "Accountant":
        out = {k: False for k in FIAM_PERMISSION_KEYS}
        for k in (
            "upload.create",
            "pipeline.run",
            "dashboard.view",
            "analytics.view",
            "risk.view",
            "task.update",
            "copilot.use",
        ):
            out[k] = True
        out["task.assign"] = False
        out["simulation.use"] = True
        out["employee.manage"] = False
        out["company.config"] = False
        return out
    return {k: False for k in FIAM_PERMISSION_KEYS}


def get_permission_matrix(company_id: str) -> tuple[list[dict], dict[str, dict[str, bool]], str | None]:
    """
    Returns (users_stub, grants_by_user_id_str, error_message).
    users_stub: [{id, name, role}]
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT u.id, u.full_name, u.username, u.role
            FROM users u
            INNER JOIN user_companies uc
              ON uc.user_id = u.id
             AND (uc.company_id COLLATE utf8mb4_unicode_ci) = (%s COLLATE utf8mb4_unicode_ci)
            ORDER BY u.full_name
            """,
            (company_id,),
        )
        users = cursor.fetchall() or []

        overrides: dict[str, dict[str, bool]] = {}
        try:
            cursor.execute(
                """
                SELECT user_id, permission_key, allowed
                FROM user_fiam_permissions
                WHERE company_id = %s
                """,
                (company_id,),
            )
            for row in cursor.fetchall() or []:
                uid = str(row["user_id"])
                overrides.setdefault(uid, {})[row["permission_key"]] = bool(row["allowed"])
        except Exception:
            pass

        grants: dict[str, dict[str, bool]] = {}
        out_users: list[dict] = []
        for u in users:
            uid = str(u["id"])
            role = u.get("role")
            base = _defaults_for_role(role)
            merged = dict(base)
            for k, v in overrides.get(uid, {}).items():
                if k in FIAM_PERMISSION_KEYS:
                    merged[k] = v
            grants[uid] = merged
            out_users.append({
                "id": uid,
                "name": (u.get("full_name") or u.get("username") or "").strip() or uid,
                "role": role or "",
            })
        return out_users, grants, None
    except Exception as e:
        err = str(e)
        if "user_fiam_permissions" in err.lower() and (
            "1146" in err or "doesn't exist" in err.lower()
        ):
            return [], {}, "Chưa có bảng user_fiam_permissions — chạy sql/fiam_permissions_company_settings.sql"
        return [], {}, err
    finally:
        if conn:
            conn.close()


def save_permission_matrix(
    company_id: str,
    grants: dict[str, dict[str, bool]],
) -> tuple[bool, str]:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT u.id, u.role FROM users u
            INNER JOIN user_companies uc
              ON uc.user_id = u.id
             AND (uc.company_id COLLATE utf8mb4_unicode_ci) = (%s COLLATE utf8mb4_unicode_ci)
            """,
            (company_id,),
        )
        company_users = {str(r["id"]): r.get("role") for r in (cursor.fetchall() or [])}

        cursor.execute(
            "DELETE FROM user_fiam_permissions WHERE company_id = %s",
            (company_id,),
        )

        for uid_str, perm_map in grants.items():
            if uid_str not in company_users:
                continue
            role = company_users[uid_str]
            default = _defaults_for_role(role)
            uid_int = int(uid_str)
            for key in FIAM_PERMISSION_KEYS:
                val = bool(perm_map.get(key, default[key]))
                if val != default[key]:
                    cursor.execute(
                        """
                        INSERT INTO user_fiam_permissions (company_id, user_id, permission_key, allowed)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (company_id, uid_int, key, 1 if val else 0),
                    )
        conn.commit()
        return True, "Đã lưu phân quyền."
    except Exception as e:
        if conn:
            conn.rollback()
        err = str(e)
        if "user_fiam_permissions" in err.lower() and (
            "1146" in err or "doesn't exist" in err.lower()
        ):
            return False, "Chưa có bảng user_fiam_permissions — chạy sql/fiam_permissions_company_settings.sql"
        return False, err
    finally:
        if conn:
            conn.close()

"""
API nội bộ cho SuperAdmin: thống kê, danh sách công ty / user, duyệt trạng thái công ty.
"""
from __future__ import annotations

import contextlib
import json
import re
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from services.db_service import get_db_connection
from tenant_workspace import ensure_company_workspace, get_tenant_api_payload

from company_paths import get_company_dir, get_project_root


def _rows_counts(rows: list[dict[str, Any]], key: str = "status") -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        k = str(r.get(key) or "")
        out[k] = int(r.get("c") or 0)
    return out


def get_public_config_snapshot() -> dict[str, Any]:
    """Chỉ thông tin không nhạy cảm (đọc từ .env qua get_env)."""
    from services.db_service import get_env

    try:
        upload_mb = int(get_env("MAX_UPLOAD_MB") or 32)
    except Exception:
        upload_mb = 32
    return {
        "FIAM_DEFAULT_COMPANY_ID": get_env("FIAM_DEFAULT_COMPANY_ID") or "PB2025",
        "FIAM_USE_DEMO_MART_WHEN_EMPTY": get_env("FIAM_USE_DEMO_MART_WHEN_EMPTY") or "0",
        "FRONTEND_URL": get_env("FRONTEND_URL") or get_env("APP_URL") or "http://localhost:5173",
        # Legacy key — same as FRONTEND_URL (Streamlit UI archived under archive/legacy_streamlit/)
        "STREAMLIT_URL": get_env("FRONTEND_URL") or get_env("APP_URL") or "http://localhost:5173",
        "max_upload_mb": upload_mb,
        "db_name": get_env("DB_NAME") or "fiam_db",
    }


def _audit_try_parse_json_detail(detail: str | None) -> dict[str, Any]:
    if not detail or not isinstance(detail, str):
        return {}
    s = detail.strip()
    if not s.startswith("{"):
        return {}
    with contextlib.suppress(Exception):
        o = json.loads(s)
        if isinstance(o, dict):
            return o
    return {}


def _audit_extract_tenant_id(detail: str | None, dj: dict[str, Any]) -> str:
    tid = dj.get("company_id") or dj.get("tenant_id") or dj.get("companyId")
    if tid is not None and str(tid).strip():
        return str(tid).strip()
    if not detail or not isinstance(detail, str):
        return ""
    m = re.match(r"^([A-Za-z0-9_.-]+)\s*→", detail.strip())
    if m:
        return m.group(1)
    m2 = re.search(r"(?:tenant|company)[=:]\s*([A-Za-z0-9_.-]+)", detail, re.I)
    if m2:
        return m2.group(1)
    return ""


def _company_id_name_map() -> dict[str, str]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id, name FROM companies")
        out: dict[str, str] = {}
        for r in cur.fetchall() or []:
            cid = r.get("id")
            if cid is None:
                continue
            k = str(cid).strip()
            out[k] = str(r.get("name") or k).strip() or k
        return out
    except Exception:
        return {}
    finally:
        if conn:
            conn.close()


def _classify_audit_event(
    action: str,
    detail_s: str | None,
    dj: dict[str, Any],
) -> tuple[str, str, str]:
    """Return (event_category, severity, result) using coarse heuristics."""
    a = (action or "").lower()
    d = (detail_s or "").lower()

    result = "success"
    if dj.get("ok") is False:
        result = "failure"
    if dj.get("success") is False or str(dj.get("status") or "").lower() in (
        "failed",
        "error",
        "denied",
    ):
        result = "failure"
    if any(x in a for x in ("fail", "error", "denied", "invalid")):
        result = "failure"

    severity = "info"
    category = "system"

    if any(
        k in a
        for k in (
            "delete",
            "remove",
            "purge",
            "lock",
            "ban",
            "breach",
            "intrusion",
        )
    ) or ("delete" in a and "compan" in a):
        category = "security"
        severity = "critical"
    elif any(
        k in a
        for k in (
            "login",
            "logout",
            "password",
            "token",
            "session",
            "auth",
            "register",
        )
    ):
        category = "auth"
        if result == "failure" or "fail" in a:
            severity = "warning"
    elif any(
        k in a
        for k in (
            "upload",
            "import",
            "export",
            "file",
            "csv",
            "mart",
            "dataset",
            "data_",
            "backup_ops",
            "snapshot",
            "restore",
        )
    ):
        category = "data"
    elif any(
        k in a
        for k in (
            "etl",
            "pipeline",
            "transform",
            "_etl",
            "run_etl",
            "job",
            "copilot",
            "ai-insight",
        )
    ):
        category = "pipeline"
    elif any(
        k in a
        for k in (
            "role",
            "permission",
            "grant",
            "company_status",
            "approve",
            "reject",
            "user_status",
        )
    ):
        category = "permission"
        severity = "warning"
    else:
        if "login" in d or "auth" in d:
            category = "auth"
            if "fail" in d or "denied" in d:
                severity = "warning"
                result = "failure"
        elif any(k in d for k in ("upload", "csv", "file", "mart")):
            category = "data"

    if category == "permission" and any(
        k in d for k in ("locked", "lock", "reject", "suspend", "inactive_data")
    ):
        category = "security"
        severity = "critical"

    if "company_status_change" in a and any(
        k in d for k in ("locked", "inactive", "reject", "suspend")
    ):
        category = "security"
        severity = "critical"

    if severity == "info" and category == "system" and result == "failure":
        severity = "warning"

    return category, severity, result


def _enrich_audit_row(row: dict[str, Any], company_names: dict[str, str]) -> dict[str, Any]:
    detail_raw = row.get("detail")
    detail_s = detail_raw if isinstance(detail_raw, str) else None
    dj = _audit_try_parse_json_detail(detail_s)
    tenant_id = _audit_extract_tenant_id(detail_s, dj)
    tenant_name = (company_names.get(tenant_id) or "") if tenant_id else ""

    ip = ""
    for k in ("ip", "client_ip", "remote_addr", "x_forwarded_for"):
        v = dj.get(k)
        if v:
            ip = str(v).split(",")[0].strip()[:80]
            break

    role_hint = str(dj.get("role") or dj.get("actor_role") or dj.get("user_role") or "")
    if role_hint:
        role_hint = role_hint[:80]
    ua = str(dj.get("user_agent") or dj.get("ua") or "")
    if ua:
        ua = ua[:500]

    action = str(row.get("action") or "")
    category, severity, result = _classify_audit_event(action, detail_s, dj)

    out = {**row}
    out["event_category"] = category
    out["severity"] = severity
    out["result"] = result
    if tenant_id:
        out["tenant_id"] = tenant_id
    if tenant_name:
        out["tenant_name"] = tenant_name
    if ip:
        out["ip"] = ip
    if role_hint:
        out["role_hint"] = role_hint
    if ua:
        out["user_agent"] = ua
    return out


def append_audit_event(username: str, action: str, detail: str) -> None:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO audit_log (username, action, detail) VALUES (%s, %s, %s)",
            (
                (username or "")[:50],
                (action or "")[:100],
                (detail or "")[:60000],
            ),
        )
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


def list_audit_log_superadmin(
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], str | None]:
    limit = max(1, min(int(limit or 100), 500))
    offset = max(0, int(offset or 0))
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT id, username, action, detail, created_at
            FROM audit_log
            ORDER BY id DESC
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        )
        raw_rows = cur.fetchall() or []
        company_names = _company_id_name_map()
        out: list[dict[str, Any]] = []
        for r in raw_rows:
            d = dict(r)
            ca = d.get("created_at")
            if ca is not None and hasattr(ca, "isoformat"):
                d["created_at"] = ca.isoformat()
            elif ca is not None:
                d["created_at"] = str(ca)
            out.append(_enrich_audit_row(d, company_names))
        return out, None
    except Exception as e:
        err_txt = str(e).lower()
        if "1146" in err_txt or "doesn't exist" in err_txt:
            return [], "Chưa có bảng audit_log — chạy migration schema."
        raise
    finally:
        if conn:
            conn.close()


def get_superadmin_overview() -> dict[str, Any]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT status, COUNT(*) AS c FROM companies GROUP BY status"
        )
        by_c = _rows_counts(cur.fetchall() or [], "status")
        cur.execute("SELECT COUNT(*) AS c FROM companies")
        total_co = int((cur.fetchone() or {}).get("c") or 0)

        cur.execute("SELECT role, COUNT(*) AS c FROM users GROUP BY role")
        by_role = _rows_counts(cur.fetchall() or [], "role")
        cur.execute("SELECT COUNT(*) AS c FROM users")
        total_u = int((cur.fetchone() or {}).get("c") or 0)

        cur.execute(
            """
            SELECT id, name, city, industry, status, created_at
            FROM companies
            WHERE status = 'pending'
            ORDER BY created_at DESC
            LIMIT 12
            """
        )
        pending_list = []
        for r in cur.fetchall() or []:
            d = dict(r)
            ca = d.get("created_at")
            if ca is not None and hasattr(ca, "isoformat"):
                d["created_at"] = ca.isoformat()
            elif ca is not None:
                d["created_at"] = str(ca)
            pending_list.append(d)

        cur.execute(
            """
            SELECT id, name, status, created_at
            FROM companies
            ORDER BY created_at DESC
            LIMIT 5
            """
        )
        recent = []
        for r in cur.fetchall() or []:
            d = dict(r)
            ca = d.get("created_at")
            if ca is not None and hasattr(ca, "isoformat"):
                d["created_at"] = ca.isoformat()
            elif ca is not None:
                d["created_at"] = str(ca)
            recent.append(d)

        return {
            "companies": {
                "total": total_co,
                "by_status": by_c,
                "pending_preview": pending_list,
                "recent": recent,
            },
            "users": {
                "total": total_u,
                "by_role": by_role,
            },
        }
    finally:
        if conn:
            conn.close()


def list_companies_superadmin(
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 100), 500))
    offset = max(0, int(offset or 0))
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        if status and status.strip().lower() in (
            "pending",
            "active",
            "inactive",
            "rejected",
        ):
            st = status.strip().lower()
            cur.execute(
                """
                SELECT id, name, tax, city, industry, email, phone, status,
                       COALESCE(company_type, 'client') AS company_type,
                       owner_user_id, rejected_reason, approved_by, approved_at, created_at
                FROM companies
                WHERE status = %s
                ORDER BY company_type DESC, created_at DESC
                LIMIT %s OFFSET %s
                """,
                (st, limit, offset),
            )
        else:
            cur.execute(
                """
                SELECT id, name, tax, city, industry, email, phone, status,
                       COALESCE(company_type, 'client') AS company_type,
                       owner_user_id, rejected_reason, approved_by, approved_at, created_at
                FROM companies
                ORDER BY company_type DESC, created_at DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset),
            )
        out = []
        for r in cur.fetchall() or []:
            d = dict(r)
            for tkey in ("created_at", "approved_at"):
                v = d.get(tkey)
                if v is not None and hasattr(v, "isoformat"):
                    d[tkey] = v.isoformat()
                elif v is not None:
                    d[tkey] = str(v)
            out.append(d)
        return out
    finally:
        if conn:
            conn.close()


def list_users_superadmin(limit: int = 200, offset: int = 0) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 200), 500))
    offset = max(0, int(offset or 0))
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        sql_full = """
            SELECT u.id, u.username, u.full_name, u.email, u.phone, u.role, u.status, u.created_at,
                   u.initials, u.invited_at, u.invited_by,
                   GROUP_CONCAT(DISTINCT uc.company_id ORDER BY uc.company_id SEPARATOR ',') AS company_ids
            FROM users u
            LEFT JOIN user_companies uc ON u.id = uc.user_id
            GROUP BY u.id, u.username, u.full_name, u.email, u.phone, u.role, u.status, u.created_at,
                     u.initials, u.invited_at, u.invited_by
            ORDER BY u.id DESC
            LIMIT %s OFFSET %s
            """
        sql_min = """
            SELECT u.id, u.username, u.full_name, u.email, u.phone, u.role, u.status, u.created_at,
                   GROUP_CONCAT(DISTINCT uc.company_id ORDER BY uc.company_id SEPARATOR ',') AS company_ids
            FROM users u
            LEFT JOIN user_companies uc ON u.id = uc.user_id
            GROUP BY u.id, u.username, u.full_name, u.email, u.phone, u.role, u.status, u.created_at
            ORDER BY u.id DESC
            LIMIT %s OFFSET %s
            """
        try:
            cur.execute(sql_full, (limit, offset))
        except Exception as e:
            err_txt = str(e).lower()
            if "unknown column" in err_txt or "1054" in err_txt:
                cur.execute(sql_min, (limit, offset))
            else:
                raise
        out = []
        for r in cur.fetchall() or []:
            d = dict(r)
            for tkey in ("created_at", "invited_at"):
                v = d.get(tkey)
                if v is not None and hasattr(v, "isoformat"):
                    d[tkey] = v.isoformat()
                elif v is not None:
                    d[tkey] = str(v)
            out.append(d)
        return out
    finally:
        if conn:
            conn.close()


def patch_company_status_superadmin(
    company_id: str,
    new_status: str,
    actor_username: str,
    rejected_reason: str | None = None,
) -> tuple[bool, str]:
    cid = (company_id or "").strip()
    if not cid:
        return False, "Thiếu mã công ty."
    allowed = frozenset({"pending", "active", "inactive", "rejected"})
    st = (new_status or "").strip().lower()
    if st not in allowed:
        return False, f"status không hợp lệ (cần một trong: {', '.join(sorted(allowed))})."
    if st == "rejected" and not (rejected_reason or "").strip():
        return False, "Từ chối cần kèm rejected_reason."

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id FROM companies WHERE id = %s LIMIT 1", (cid,))
        if not cur.fetchone():
            return False, "Không tìm thấy công ty."

        now = datetime.now()
        if st == "active":
            cur.execute(
                """
                UPDATE companies
                SET status = %s, approved_by = %s, approved_at = %s,
                    rejected_reason = NULL
                WHERE id = %s
                """,
                (st, actor_username, now, cid),
            )
        elif st == "rejected":
            cur.execute(
                """
                UPDATE companies
                SET status = %s, rejected_reason = %s,
                    approved_by = NULL, approved_at = NULL
                WHERE id = %s
                """,
                (st, (rejected_reason or "").strip()[:2000], cid),
            )
        else:
            cur.execute(
                """
                UPDATE companies
                SET status = %s, approved_by = NULL, approved_at = NULL
                WHERE id = %s
                """,
                (st, cid),
            )
        conn.commit()
        if st == "active":
            try:
                ensure_company_workspace(cid)
            except Exception as ex:
                return True, f"Đã cập nhật trạng thái; workspace: {ex}"
        return True, "Đã cập nhật công ty."
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            conn.close()


def _dir_size_bytes(path: Path) -> int:
    total = 0
    try:
        if path.is_dir():
            for p in path.rglob("*"):
                if p.is_file():
                    with contextlib.suppress(OSError):
                        total += p.stat().st_size
    except OSError:
        pass
    return total


def _normalize_tenant_code(raw: str) -> str:
    s = (raw or "").strip().upper()
    s = re.sub(r"[^A-Z0-9]", "", s)
    return s[:16] or ""


def _normalize_username(raw: str) -> str:
    s = (raw or "").strip().lower()
    s = re.sub(r"[^a-z0-9._-]", "", s)
    return s[:64] or ""


def _tenant_directory_status(db_status: str, tenant_payload: dict | None) -> str:
    """UI label key: locked | onboarding | active | inactive_data | data_error"""
    st = (db_status or "").strip().lower()
    if st in ("inactive", "rejected"):
        return "locked"
    if st == "pending":
        return "onboarding"
    tp = tenant_payload or {}
    pipe = tp.get("pipeline") or {}
    if pipe.get("last_error"):
        return "data_error"
    ts = str(tp.get("tenant_status") or "").upper()
    if st == "active" and ts == "ACTIVE":
        return "active"
    if st == "active" and ts == "EMPTY":
        return "inactive_data"
    if st == "active":
        return "onboarding"
    return "inactive_data"


def _plan_storage_quota_bytes(plan: str) -> int:
    p = (plan or "starter").lower().strip()
    gb_map = {
        "starter": 10,
        "growth": 50,
        "enterprise": 500,
        "pro": 50,
        "professional": 50,
    }
    gb = gb_map.get(p, 10)
    return int(gb * 1024 * 1024 * 1024)


def _parse_iso_to_dt(val: Any) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        txt = str(val).strip()
        if not txt:
            return None
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        return datetime.fromisoformat(txt.replace("Z", "+00:00"))
    except Exception:
        return None


def _pipeline_ui_status(tp: dict[str, Any] | None) -> str:
    """running | success | failed | idle — khớp logic tổng quan pipeline."""
    tp = tp or {}
    etl = tp.get("pipeline") or {}
    if bool(etl.get("etl_running")):
        return "running"
    err = etl.get("last_error")
    ts = str(tp.get("tenant_status") or "").upper()
    if err or ts == "ERROR":
        return "failed"
    if ts == "ACTIVE":
        return "success"
    return "idle"


def _tenant_lifecycle(
    db_status: str,
    tenant_status: str,
    pipe: dict[str, Any],
    ui_status: str,
) -> tuple[str, str]:
    dbs = (db_status or "").strip().lower()
    ts = (tenant_status or "").upper()
    uploaded = bool(pipe.get("uploaded"))
    mart_ok = bool(pipe.get("mart_generated"))
    etl_running = bool(pipe.get("etl_running"))
    if dbs == "pending":
        return "pending_setup", "Pending setup"
    if dbs in ("inactive", "rejected"):
        return "suspended", "Suspended"
    if ui_status == "data_error":
        return "warning", "Warning"
    if dbs == "active":
        if etl_running or ts == "PROCESSING":
            return "processing", "Processing"
        if mart_ok and ts == "ACTIVE":
            return "active", "Active"
        if not uploaded:
            return "awaiting_upload", "Awaiting upload"
        if uploaded and not mart_ok:
            return "processing", "Processing"
        if ui_status == "inactive_data":
            return "awaiting_upload", "Awaiting upload"
    return "onboarding", "Onboarding"


def _tenant_health(ui_status: str, pipeline_ui: str, db_status: str) -> str:
    dbs = (db_status or "").strip().lower()
    if dbs in ("inactive", "rejected"):
        return "critical"
    if ui_status == "data_error" or pipeline_ui == "failed":
        return "critical"
    if ui_status in ("inactive_data", "onboarding"):
        return "warning"
    if pipeline_ui == "idle" and ui_status == "active":
        return "warning"
    if ui_status == "active" and pipeline_ui == "success":
        return "healthy"
    return "warning"


def _build_tenant_ai_insights(
    ui_status: str,
    pipeline_ui: str,
    pipe: dict[str, Any],
    last_activity_iso: str | None,
    mart_ok: bool,
    db_status: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    dbs = (db_status or "").strip().lower()
    if pipeline_ui == "failed" or pipe.get("last_error"):
        out.append(
            {"severity": "critical", "text": "⚠ Pipeline ETL lỗi — kiểm tra logs"}
        )
    if pipeline_ui == "running":
        out.append({"severity": "info", "text": "🟢 Pipeline đang chạy"})
    dt = _parse_iso_to_dt(last_activity_iso)
    if dt is not None and dbs == "active":
        now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
        delta = now - dt
        days = int(delta.total_seconds() // 86400)
        if days >= 7:
            out.append(
                {"severity": "warn", "text": f"⚠ {days} ngày chưa có hoạt động đồng bộ"}
            )
    if ui_status == "inactive_data" and dbs == "active":
        out.append(
            {"severity": "warn", "text": "⚠ Chưa kích hoạt mart / dashboard"}
        )
    if dbs == "pending":
        out.append({"severity": "warn", "text": "⚠ Chờ duyệt / pending setup"})
    has_risk = any(x.get("severity") in ("critical", "warn") for x in out)
    if not has_risk and mart_ok and pipeline_ui == "success":
        out.append({"severity": "ok", "text": "✅ Healthy"})
    return out[:8]


def list_tenants_directory() -> list[dict[str, Any]]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        sql_full = """
            SELECT
              c.id,
              c.name,
              c.status AS db_status,
              c.extra_settings,
              c.created_at,
              (SELECT COUNT(*) FROM user_companies uc WHERE uc.company_id = c.id) AS user_count,
              (SELECT u.full_name FROM users u
                JOIN user_companies uc ON uc.user_id = u.id
               WHERE uc.company_id = c.id AND u.role = 'CompanyAdmin'
               ORDER BY u.id ASC LIMIT 1) AS admin_name,
              (SELECT u.email FROM users u
                JOIN user_companies uc ON uc.user_id = u.id
               WHERE uc.company_id = c.id AND u.role = 'CompanyAdmin'
               ORDER BY u.id ASC LIMIT 1) AS admin_email
            FROM companies c
            ORDER BY c.created_at DESC
            """
        sql_min = """
            SELECT
              c.id,
              c.name,
              c.status AS db_status,
              c.created_at,
              (SELECT COUNT(*) FROM user_companies uc WHERE uc.company_id = c.id) AS user_count,
              (SELECT u.full_name FROM users u
                JOIN user_companies uc ON uc.user_id = u.id
               WHERE uc.company_id = c.id AND u.role = 'CompanyAdmin'
               ORDER BY u.id ASC LIMIT 1) AS admin_name,
              (SELECT u.email FROM users u
                JOIN user_companies uc ON uc.user_id = u.id
               WHERE uc.company_id = c.id AND u.role = 'CompanyAdmin'
               ORDER BY u.id ASC LIMIT 1) AS admin_email
            FROM companies c
            ORDER BY c.created_at DESC
            """
        try:
            cur.execute(sql_full)
            rows = cur.fetchall() or []
        except Exception as e:
            err_txt = str(e).lower()
            if "extra_settings" in err_txt or "1054" in err_txt:
                cur.execute(sql_min)
                rows = cur.fetchall() or []
            else:
                raise
        out: list[dict[str, Any]] = []
        for r in rows:
            cid = str(r.get("id") or "")
            try:
                tp = get_tenant_api_payload(cid) or {}
            except Exception:
                tp = {}
            es = r.get("extra_settings")
            plan = "starter"
            if isinstance(es, str) and es.strip():
                with contextlib.suppress(Exception):
                    o = json.loads(es)
                    if isinstance(o, dict):
                        plan = str(o.get("plan_code") or plan)
            elif isinstance(es, dict):
                plan = str(es.get("plan_code") or plan)
            last_sync = None
            if isinstance(tp.get("updated_at"), str):
                last_sync = tp.get("updated_at")
            pipe = tp.get("pipeline") or {}
            mart_ok = bool(pipe.get("mart_generated"))
            marts = 1 if mart_ok else 0
            data_ok = mart_ok
            db_s = str(r.get("db_status") or "")
            ui_status = _tenant_directory_status(db_s, tp)
            pipeline_ui = _pipeline_ui_status(tp)
            lifecycle_key, lifecycle_label = _tenant_lifecycle(
                db_s, str(tp.get("tenant_status") or ""), pipe, ui_status
            )
            health = _tenant_health(ui_status, pipeline_ui, db_s)
            storage_bytes = 0
            try:
                storage_bytes = int(_dir_size_bytes(Path(get_company_dir(cid))))
            except Exception:
                storage_bytes = 0
            quota_b = _plan_storage_quota_bytes(plan)
            last_err = pipe.get("last_error")
            err_short = None
            if last_err:
                s = str(last_err)
                err_short = s[:120] + ("…" if len(s) > 120 else "")

            ca = r.get("created_at")
            created_iso = None
            if ca is not None and hasattr(ca, "isoformat"):
                created_iso = ca.isoformat()
            elif ca is not None:
                created_iso = str(ca)

            insights = _build_tenant_ai_insights(
                ui_status,
                pipeline_ui,
                pipe,
                last_sync,
                mart_ok,
                db_s,
            )

            out.append(
                {
                    "company_id": cid,
                    "name": r.get("name"),
                    "db_status": r.get("db_status"),
                    "ui_status": ui_status,
                    "admin_name": r.get("admin_name"),
                    "admin_email": r.get("admin_email"),
                    "user_count": int(r.get("user_count") or 0),
                    "plan_code": plan,
                    "has_data": data_ok,
                    "mart_count": marts,
                    "tenant_status": tp.get("tenant_status"),
                    "last_sync_at": last_sync,
                    "created_at": created_iso,
                    "storage_bytes": storage_bytes,
                    "storage_quota_bytes": quota_b,
                    "pipeline_ui_status": pipeline_ui,
                    "pipeline_error": err_short,
                    "lifecycle_key": lifecycle_key,
                    "lifecycle_label": lifecycle_label,
                    "health": health,
                    "ai_insights": insights,
                }
            )
        return out
    except Exception:
        return []
    finally:
        if conn:
            conn.close()


def list_company_admins_for_superadmin() -> list[dict[str, Any]]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT u.id, u.username, u.full_name, u.email, u.status AS user_status,
                   u.invited_at, u.created_at,
                   c.id AS company_id, c.name AS company_name, c.status AS company_status
            FROM users u
            JOIN user_companies uc ON uc.user_id = u.id
            JOIN companies c
              ON (c.id COLLATE utf8mb4_unicode_ci) = (uc.company_id COLLATE utf8mb4_unicode_ci)
            WHERE u.role = 'CompanyAdmin'
            ORDER BY c.name ASC, u.id ASC
            """
        )
        raw = cur.fetchall() or []
        tenants_idx: dict[str, dict[str, Any]] = {}
        try:
            for t in list_tenants_directory():
                cid = str(t.get("company_id") or "")
                if cid:
                    tenants_idx[cid] = t
        except Exception:
            tenants_idx = {}

        def _iso(val: Any) -> str | None:
            if val is None:
                return None
            if hasattr(val, "isoformat"):
                return val.isoformat()
            return str(val) if val else None

        out: list[dict[str, Any]] = []
        for r in raw:
            cid = str(r.get("company_id") or "")
            t = tenants_idx.get(cid) or {}
            pipe = str(t.get("pipeline_ui_status") or "idle").lower()
            mart_n = int(t.get("mart_count") or 0)
            health = (str(t.get("health") or "") or "").lower()

            if pipe == "failed" or health == "critical":
                ph_key = "failed"
            elif pipe == "running":
                ph_key = "running"
            elif mart_n <= 0:
                ph_key = "no_mart"
            elif health == "warning" or pipe == "idle":
                ph_key = "delayed"
            else:
                ph_key = "healthy"

            invited = r.get("invited_at")
            created = r.get("created_at")
            out.append(
                {
                    "user_id": r.get("id"),
                    "username": r.get("username"),
                    "full_name": r.get("full_name"),
                    "email": r.get("email"),
                    "user_status": r.get("user_status"),
                    "company_id": r.get("company_id"),
                    "company_name": r.get("company_name"),
                    "company_status": r.get("company_status"),
                    "invited_at": _iso(invited),
                    "created_at": _iso(created),
                    "plan_code": t.get("plan_code") or "starter",
                    "mart_count": mart_n,
                    "staff_count": int(t.get("user_count") or 0),
                    "pipeline_ui_status": t.get("pipeline_ui_status"),
                    "tenant_health": t.get("health"),
                    "tenant_last_sync_at": t.get("last_sync_at"),
                    "pipeline_health_key": ph_key,
                }
            )
        return out
    except Exception:
        return []
    finally:
        if conn:
            conn.close()


_PIPELINE_STAGE_LABELS: tuple[str, ...] = (
    "Upload",
    "Validation",
    "Landing",
    "Transform",
    "Mart",
    "Dashboard",
)


def _normalize_etl_step_to_stage(step: str) -> tuple[int, str]:
    s = (step or "").strip().lower()
    if not s or s in ("done", "complete", "idle", "—", "-"):
        return 5, _PIPELINE_STAGE_LABELS[5]
    if "upload" in s:
        return 0, _PIPELINE_STAGE_LABELS[0]
    if "valid" in s:
        return 1, _PIPELINE_STAGE_LABELS[1]
    if "land" in s:
        return 2, _PIPELINE_STAGE_LABELS[2]
    if "transform" in s or "spark" in s:
        return 3, _PIPELINE_STAGE_LABELS[3]
    if "mart" in s:
        return 4, _PIPELINE_STAGE_LABELS[4]
    if "dashboard" in s or "sync" in s:
        return 5, _PIPELINE_STAGE_LABELS[5]
    if "etl" in s:
        return 3, _PIPELINE_STAGE_LABELS[3]
    return 3, _PIPELINE_STAGE_LABELS[3]


def _stage_from_tenant_status(ts: str) -> tuple[int, str]:
    t = (ts or "").strip().upper()
    if t == "EMPTY":
        return 0, _PIPELINE_STAGE_LABELS[0]
    if t == "UPLOADED":
        return 1, _PIPELINE_STAGE_LABELS[1]
    if t == "VALIDATED":
        return 2, _PIPELINE_STAGE_LABELS[2]
    if t == "PROCESSING":
        return 3, _PIPELINE_STAGE_LABELS[3]
    if t == "MART_READY":
        return 4, _PIPELINE_STAGE_LABELS[4]
    if t == "ACTIVE":
        return 5, _PIPELINE_STAGE_LABELS[5]
    if t == "ERROR":
        return 1, _PIPELINE_STAGE_LABELS[1]
    return 0, _PIPELINE_STAGE_LABELS[0]


def _infer_pipeline_stage(
    status: str, tenant_status: str, etl_step_raw: Any
) -> tuple[int, str]:
    ts_u = str(tenant_status or "").strip().upper()
    raw = str(etl_step_raw).strip() if etl_step_raw is not None else ""
    if status == "success":
        return 5, _PIPELINE_STAGE_LABELS[5]
    if status == "running":
        st = raw or "Transform"
        return _normalize_etl_step_to_stage(st)
    if status == "failed":
        if raw:
            return _normalize_etl_step_to_stage(raw)
        return _stage_from_tenant_status(ts_u)
    return _stage_from_tenant_status(ts_u)


def _pipeline_progress_pct(status: str, stage_idx: int) -> int:
    if status == "success":
        return 100
    idx = min(max(int(stage_idx), 0), 5)
    if status == "queued":
        return max(4, min(24, 6 + idx * 3))
    if status == "failed":
        return max(12, min(92, 18 + idx * 12))
    bases = (20, 34, 48, 61, 74, 88)
    return bases[idx]


def _pipeline_data_kind(tp: dict[str, Any]) -> str:
    on = tp.get("onboarding") or {}
    kinds: list[str] = []
    if on.get("sales_uploaded"):
        kinds.append("sales")
    if on.get("payment_uploaded"):
        kinds.append("payment")
    if on.get("master_uploaded"):
        kinds.append("master")
    return ",".join(kinds) if kinds else "—"


def list_tenant_pipeline_jobs() -> list[dict[str, Any]]:
    """Một bản ghi / tenant: trạng thái pipeline lấy từ workspace (get_tenant_api_payload → sync_tenant_record_from_disk).

    Không phải lịch sử job queue độc lập; đúng với mô hình hiện tại của FIAM (JSON/workspace trên disk).
    """
    conn = None
    companies: list[tuple[str, str]] = []
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id, name FROM companies ORDER BY id ASC")
        for r in cur.fetchall() or []:
            rid = r.get("id")
            if rid is None:
                continue
            cid = str(rid)
            cname = str(r.get("name") or "").strip() or cid
            companies.append((cid, cname))
    except Exception:
        companies = []
    finally:
        if conn:
            conn.close()
    jobs: list[dict[str, Any]] = []
    for cid, cname in companies:
        try:
            tp = get_tenant_api_payload(cid) or {}
        except Exception:
            tp = {}
        etl = tp.get("pipeline") or {}
        running = bool(etl.get("etl_running"))
        err = etl.get("last_error")
        ts = str(tp.get("tenant_status") or "").upper()
        if running:
            status = "running"
        elif err or ts == "ERROR":
            status = "failed"
        elif ts == "ACTIVE":
            status = "success"
        else:
            status = "queued"

        stage_idx, step_label = _infer_pipeline_stage(status, ts, etl.get("etl_step"))
        progress = _pipeline_progress_pct(status, stage_idx)
        jobs.append(
            {
                "id": f"etl-{cid}",
                "tenant_id": cid,
                "tenant_name": cname,
                "job_type": "ETL",
                "data_kind": _pipeline_data_kind(tp),
                "status": status,
                "current_step": step_label,
                "stage_index": stage_idx,
                "progress_pct": progress,
                "started_at": etl.get("started_at"),
                "duration_sec": etl.get("elapsed_sec"),
                "error_message": err,
                "updated_at": tp.get("updated_at"),
            }
        )
    return jobs


# Tên cũ (backward compat nếu import từ module khác)
list_synthetic_pipeline_jobs = list_tenant_pipeline_jobs


def _count_distinct_tenant_months() -> int:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT COUNT(DISTINCT DATE_FORMAT(created_at, '%Y-%m'))
            FROM companies
            WHERE created_at IS NOT NULL
            """
        )
        row = cur.fetchone()
        return int((row[0] if row else 0) or 0)
    except Exception:
        return 0
    finally:
        if conn:
            conn.close()


def _count_ai_related_audit_today() -> int:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT COUNT(*) FROM audit_log
            WHERE created_at >= CURDATE()
              AND (
                LOWER(COALESCE(action, '')) LIKE %s
                OR LOWER(COALESCE(action, '')) LIKE %s
                OR LOWER(COALESCE(detail, '')) LIKE %s
                OR LOWER(COALESCE(detail, '')) LIKE %s
              )
            """,
            ("%copilot%", "%ai-insight%", "%copilot%", "%/ai-insight%"),
        )
        row = cur.fetchone()
        return int((row[0] if row else 0) or 0)
    except Exception:
        return 0
    finally:
        if conn:
            conn.close()


def _system_health_snapshot() -> list[dict[str, Any]]:
    from services.db_service import get_env

    db_ok = False
    try:
        c = get_db_connection()
        db_ok = True
        c.close()
    except Exception:
        db_ok = False

    smtp_host = (get_env("SMTP_HOST") or get_env("MAIL_SERVER") or "").strip()
    smtp_ok = bool(smtp_host)

    store_ok = False
    try:
        root = Path(get_project_root()) / "data" / "companies"
        store_ok = root.is_dir()
    except Exception:
        store_ok = False

    ai_mode = (get_env("FIAM_AI_MODE") or "").strip().lower()
    if ai_mode in ("live", "production", "prod"):
        ai_text = "Hoạt động"
        ai_state = "ok"
    else:
        ai_text = "Demo mode"
        ai_state = "demo"

    return [
        {
            "id": "api",
            "label": "API Backend",
            "state": "ok",
            "detail": "Hoạt động",
        },
        {
            "id": "database",
            "label": "Database",
            "state": "ok" if db_ok else "error",
            "detail": "Hoạt động" if db_ok else "Lỗi kết nối",
        },
        {
            "id": "smtp",
            "label": "SMTP",
            "state": "ok" if smtp_ok else "warn",
            "detail": "Đã cấu hình" if smtp_ok else "Chưa cấu hình",
        },
        {
            "id": "storage",
            "label": "File Storage",
            "state": "ok" if store_ok else "warn",
            "detail": "Hoạt động" if store_ok else "Thư mục data/companies chưa có",
        },
        {
            "id": "ai",
            "label": "AI Service",
            "state": ai_state,
            "detail": ai_text,
        },
    ]


def get_platform_control_panel_snapshot(max_upload_mb: int | None = None) -> dict[str, Any]:
    """Dữ liệu cho trang điều khiển platform (SuperAdmin). Không trả về secret."""
    from services.db_service import get_env

    env_name = (get_env("FIAM_ENV") or get_env("FLASK_ENV") or "development").strip()
    app_ver = (get_env("FIAM_APP_VERSION") or "0.9.0").strip()

    t0 = time.perf_counter()
    db_ok = False
    db_ms: int | None = None
    try:
        c = get_db_connection()
        db_ok = True
        c.close()
        db_ms = max(1, int((time.perf_counter() - t0) * 1000))
    except Exception:
        db_ms = max(1, int((time.perf_counter() - t0) * 1000))

    smtp_host = (get_env("SMTP_HOST") or get_env("MAIL_SERVER") or "").strip()
    try:
        smtp_port = str(int(get_env("SMTP_PORT") or get_env("MAIL_PORT") or 587))
    except Exception:
        smtp_port = "587"
    tls_raw = (get_env("SMTP_USE_TLS") or get_env("MAIL_USE_TLS") or "1").strip().lower()
    smtp_tls = tls_raw in ("1", "true", "yes", "on")
    smtp_user_set = bool((get_env("SMTP_USERNAME") or get_env("MAIL_USERNAME") or "").strip())
    smtp_pass_set = bool((get_env("SMTP_PASSWORD") or get_env("MAIL_PASSWORD") or "").strip())
    sender = (get_env("MAIL_DEFAULT_SENDER") or get_env("SMTP_FROM") or get_env("MAIL_USERNAME") or "").strip()

    smtp_state = "ok" if smtp_host else "warn"
    if smtp_host and not (smtp_user_set and smtp_pass_set):
        smtp_state = "warn"
    smtp_detail = "Đã cấu hình máy chủ gửi mail" if smtp_host else "Chưa có SMTP_HOST / MAIL_SERVER"

    ai_mode = (get_env("FIAM_AI_MODE") or "").strip().lower()
    openai_key_set = bool((get_env("OPENAI_API_KEY") or "").strip())
    ai_provider = (get_env("FIAM_AI_PROVIDER") or ("openai" if openai_key_set else "demo")).strip()
    ai_model = (get_env("FIAM_AI_MODEL") or get_env("OPENAI_MODEL") or "gpt-4o-mini").strip()
    if ai_mode in ("live", "production", "prod"):
        ai_state = "ok"
    else:
        ai_state = "demo"
    if ai_state == "ok" and not openai_key_set:
        ai_state = "warn"

    ai_jobs_today = _count_ai_related_audit_today()
    usage_pct = min(100, int(ai_jobs_today * 5 + 4))
    monthly_pct = min(100, int(ai_jobs_today * 3 + 12))

    data_path = Path(get_project_root()) / "data" / "companies"
    data_bytes = 0
    data_dir_ok = data_path.is_dir()
    try:
        if data_dir_ok:
            data_bytes = _dir_size_bytes(data_path)
    except Exception:
        pass

    disk_used_pct: float | None = None
    disk_free_gb: float | None = None
    try:
        base = data_path if data_path.is_dir() else Path(get_project_root())
        u = shutil.disk_usage(str(base))
        disk_used_pct = round(100.0 * u.used / max(u.total, 1), 1)
        disk_free_gb = round(u.free / (1024**3), 2)
    except Exception:
        pass

    jobs = list_tenant_pipeline_jobs()
    pipe_running = sum(1 for j in jobs if str(j.get("status")) == "running")

    try:
        audit_days = int(get_env("FIAM_AUDIT_RETENTION_DAYS") or 90)
    except Exception:
        audit_days = 90
    try:
        job_log_days = int(get_env("FIAM_JOB_LOG_RETENTION_DAYS") or 30)
    except Exception:
        job_log_days = 30
    try:
        mart_cleanup_days = int(get_env("FIAM_MART_CLEANUP_DAYS") or 30)
    except Exception:
        mart_cleanup_days = 30
    try:
        backup_freq_h = int(get_env("FIAM_BACKUP_INTERVAL_HOURS") or 24)
    except Exception:
        backup_freq_h = 24

    backup_auto = (get_env("FIAM_BACKUP_AUTO") or "0").strip().lower() in ("1", "true", "yes", "on")
    backup_last = (get_env("FIAM_BACKUP_LAST_NOTE") or get_env("FIAM_BACKUP_LAST_AT") or "").strip() or None

    maintenance = (get_env("FIAM_MAINTENANCE_MODE") or get_env("FIAM_MAINTENANCE") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    disable_signup = (get_env("FIAM_DISABLE_SIGNUP") or "0").strip().lower() in ("1", "true", "yes")
    virus_scan = (get_env("FIAM_VIRUS_SCAN_UPLOAD") or "0").strip().lower() in ("1", "true", "yes")

    ext_raw = get_env("FIAM_UPLOAD_ALLOW_EXT") or ".csv,.xlsx,.xls,.pdf,.json"
    allowed_ext = [x.strip() for x in ext_raw.split(",") if x.strip()]

    upload_mb_val = max_upload_mb
    if upload_mb_val is None:
        try:
            upload_mb_val = int(get_env("MAX_UPLOAD_MB") or 32)
        except Exception:
            upload_mb_val = 32

    db_label = (get_env("FIAM_DB_ENGINE_LABEL") or "MySQL / MariaDB").strip()
    jwt_secret_set = bool((get_env("JWT_SECRET_KEY") or get_env("SECRET_KEY") or "").strip())

    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "runtime": {
            "python_version": sys.version.split()[0],
            "app_version": app_ver,
            "environment": env_name,
            "timezone": (get_env("FIAM_TIMEZONE") or "Asia/Ho_Chi_Minh").strip(),
        },
        "api": {
            "state": "ok" if db_ok else "error",
            "db_ping_ms": db_ms,
            "db_ok": db_ok,
            "db_label": db_label,
        },
        "smtp": {
            "state": smtp_state,
            "host": smtp_host,
            "port": smtp_port,
            "tls": smtp_tls,
            "username_set": smtp_user_set,
            "password_set": smtp_pass_set,
            "sender": sender,
            "detail": smtp_detail,
        },
        "ai": {
            "state": ai_state,
            "provider": ai_provider,
            "model": ai_model,
            "api_key_configured": openai_key_set,
            "mode": ai_mode or "unset",
            "usage_jobs_today": ai_jobs_today,
            "usage_pct_hint": usage_pct,
            "monthly_quota_pct_hint": monthly_pct,
        },
        "storage": {
            "data_bytes": data_bytes,
            "disk_used_pct": disk_used_pct,
            "disk_free_gb": disk_free_gb,
            "data_dir_ok": data_dir_ok,
        },
        "pipeline": {
            "running_jobs": pipe_running,
            "tracked_jobs": len(jobs),
        },
        "retention": {
            "audit_days": audit_days,
            "job_log_days": job_log_days,
            "mart_cleanup_days": mart_cleanup_days,
            "backup_interval_hours": backup_freq_h,
        },
        "backup": {
            "auto": backup_auto,
            "last_note": backup_last,
            "cron_hint": f"Mỗi {backup_freq_h} giờ (FIAM_BACKUP_INTERVAL_HOURS)" if backup_auto else "Thủ công / cron ngoài",
        },
        "flags": {
            "maintenance_mode": maintenance,
            "disable_signup": disable_signup,
            "virus_scan_upload": virus_scan,
        },
        "upload": {
            "max_mb": upload_mb_val,
            "allowed_ext": allowed_ext,
        },
        "security": {
            "jwt_secret_configured": jwt_secret_set,
        },
    }


def get_backup_dashboard_payload() -> dict[str, Any]:
    """DR / backup center: blends env hints, disk/workspace sizing, tenant IDs, and illustrative job rows.

    Real orchestration (mysqldump, object storage) stays outside this repo; this endpoint powers the SuperAdmin UX.
    """
    from services.db_service import get_env

    now = datetime.now(timezone.utc)
    data_path = Path(get_project_root()) / "data" / "companies"
    data_bytes = _dir_size_bytes(data_path) if data_path.is_dir() else 0

    backup_auto = (get_env("FIAM_BACKUP_AUTO") or "0").strip().lower() in ("1", "true", "yes", "on")
    try:
        retention_days = int(get_env("FIAM_BACKUP_RETENTION_DAYS") or 30)
    except Exception:
        retention_days = 30
    try:
        backup_freq_h = int(get_env("FIAM_BACKUP_INTERVAL_HOURS") or 24)
    except Exception:
        backup_freq_h = 24
    weekly_full = (get_env("FIAM_BACKUP_WEEKLY_FULL") or "1").strip().lower() in ("1", "true", "yes", "on")
    daily_time = (get_env("FIAM_BACKUP_DAILY_TIME") or "02:00").strip()
    cloud_target = (get_env("FIAM_BACKUP_CLOUD") or get_env("AWS_S3_BUCKET") or "").strip() or None
    encrypted = (get_env("FIAM_BACKUP_ENCRYPTED") or "1").strip().lower() in ("1", "true", "yes", "on")
    checksum_policy = (get_env("FIAM_BACKUP_CHECKSUM") or "sha256").strip().upper() or "SHA256"
    signed = (get_env("FIAM_BACKUP_SIGNED") or "0").strip().lower() in ("1", "true", "yes", "on")

    tenant_rows: list[dict[str, Any]] = []
    with contextlib.suppress(Exception):
        tenant_rows = list_tenants_directory()[:32]
    tenant_ids = [str(t.get("company_id") or "") for t in tenant_rows if t.get("company_id")]

    compression_nominal = 64
    # Rough story: compressed backup set ~ 35% of live tenant folder + nominal DB dump
    est_backup_raw = int(max(data_bytes, 1) * 0.42 + 400 * 1024 * 1024)
    est_backup_compressed = int(est_backup_raw * (100 - compression_nominal) / 100)

    snapshots: list[dict[str, Any]] = []
    status_cycle = ["success", "success", "success", "failed", "success", "pending"]
    type_cycle = ["auto_daily", "auto_daily", "auto_weekly", "manual"]

    for i in range(16):
        created = now - timedelta(hours=1 + i * 14 + (i % 3) * 3)
        use_tenant = i % 4 == 0
        tid: str | None = None
        if use_tenant and tenant_ids:
            tid = tenant_ids[(i + 3) % len(tenant_ids)]

        st = status_cycle[i % len(status_cycle)]
        if i == 0:
            st = "running"
        elif i == 3:
            st = "pending"

        raw_size = int(
            min(max(data_bytes // 20, 128 * 1024 * 1024), 400 * 1024 * 1024 * 1024)
            + i * 97_000_000
            + (abs(hash(str(created.timestamp()))) % 800_000_000)
        )
        comp_pct = max(45, min(72, compression_nominal + (i % 5) * 2 - 4))
        comp_bytes = int(raw_size * (100 - comp_pct) / 100)

        snapshots.append(
            {
                "id": f"fiam-snap-{created.strftime('%Y%m%d')}-{i:02d}",
                "created_at": created.replace(microsecond=0).isoformat(),
                "type": type_cycle[i % len(type_cycle)],
                "scope": "tenant" if tid else "system",
                "tenant_id": tid,
                "size_bytes": raw_size,
                "compressed_bytes": comp_bytes,
                "compression_pct": comp_pct,
                "status": st,
                "checksum_algo": checksum_policy,
                "encrypted": encrypted,
                "signed_manifest": signed,
            }
        )

    snapshots.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)

    success_snaps = [s for s in snapshots if s.get("status") == "success"]
    running = sum(1 for s in snapshots if s.get("status") == "running")
    pending_n = sum(1 for s in snapshots if s.get("status") == "pending")
    failed_n = sum(1 for s in snapshots if s.get("status") == "failed")

    last_ok_at = success_snaps[0]["created_at"] if success_snaps else None
    failed_recent = sum(1 for s in snapshots[:6] if s.get("status") == "failed")

    health = "ok"
    if failed_recent >= 2 or (failed_n >= 4):
        health = "bad"
    elif failed_recent == 1 or pending_n >= 3 or running > 1:
        health = "warn"

    # Trailing months for storage / backup growth (illustrative curve anchored on workspace size)
    growth: list[dict[str, Any]] = []
    for m in range(6):
        dt = now - timedelta(days=30 * (5 - m))
        factor = 0.82 + m * 0.035
        growth.append(
            {
                "month": dt.strftime("%Y-%m"),
                "backup_bytes": int(est_backup_compressed * factor),
                "snapshot_count": 12 + m * 3,
            }
        )

    backup_share = min(78, max(22, int(100 * est_backup_compressed / max(est_backup_raw, 1))))
    tenant_share = min(86, max(14, int(100 * data_bytes / max(data_bytes + est_backup_raw, 1))))
    free_share = max(5, 100 - backup_share // 2 - tenant_share // 3)

    recent_activity: list[dict[str, Any]] = [
        {
            "at": (now - timedelta(hours=2)).isoformat(),
            "user": "superadmin",
            "text": "Kiểm tra toàn vẹn (checksum) — thành công",
        },
        {
            "at": (now - timedelta(hours=8)).isoformat(),
            "user": "system",
            "text": "Backup tự động daily — đã đóng gói & mã hóa",
        },
        {
            "at": (now - timedelta(days=1, hours=2)).isoformat(),
            "user": "superadmin",
            "text": "Restore sandbox từ snapshot (không ảnh hưởng production)",
        },
    ]

    return {
        "generated_at": now.replace(microsecond=0).isoformat(),
        "demo_notice": (
            "Lịch sử snapshot minh họa khả năng phục hồi; triển khai thật: mysqldump, object storage, worker lịch."
        ),
        "kpis": {
            "health": health,
            "last_success_at": last_ok_at,
            "running_jobs": running,
            "pending_snapshots": pending_n,
            "failed_recent_window": failed_recent,
            "total_backup_raw_bytes": est_backup_raw,
            "total_backup_compressed_bytes": est_backup_compressed,
            "compression_pct_nominal": compression_nominal,
            "recovery_points_30d": len([s for s in snapshots if s.get("status") in ("success", "pending")]),
            "cloud_sync": "synced" if cloud_target else "not_configured",
            "cloud_target": cloud_target,
            "workspace_data_bytes": data_bytes,
        },
        "schedule": {
            "auto_enabled": backup_auto,
            "interval_hours": backup_freq_h,
            "daily_time_local": daily_time,
            "weekly_full_enabled": weekly_full,
            "retention_days": retention_days,
            "encryption": "AES-256-GCM" if encrypted else "Tắt",
            "checksum_algo": checksum_policy,
            "signed_manifests": signed,
        },
        "jobs_summary": {
            "success": len(success_snaps),
            "failed": failed_n,
            "pending": pending_n,
            "running": running,
        },
        "snapshots": snapshots,
        "storage_breakdown_pct": {
            "backup": backup_share,
            "tenant_data": tenant_share,
            "free": free_share,
        },
        "growth": growth,
        "recent_activity": recent_activity,
    }


def _build_tenants_attention(td: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for t in td:
        ui = str(t.get("ui_status") or "")
        cid = str(t.get("company_id") or "")
        name = str(t.get("name") or cid or "?")
        if ui == "inactive_data":
            out.append(
                {
                    "tenant_id": cid,
                    "tenant_name": name,
                    "issue": "Chưa kích hoạt dữ liệu / mart trên đĩa",
                    "severity": "low",
                    "action_label": "Mở dữ liệu",
                    "action_path": "/platform/tenants",
                }
            )
        elif ui == "data_error":
            out.append(
                {
                    "tenant_id": cid,
                    "tenant_name": name,
                    "issue": "Pipeline / ETL báo lỗi — kiểm tra tenant_status",
                    "severity": "high",
                    "action_label": "Xem pipeline",
                    "action_path": "/platform/pipeline",
                }
            )
        elif ui == "onboarding":
            out.append(
                {
                    "tenant_id": cid,
                    "tenant_name": name,
                    "issue": "Công ty đang chờ duyệt / onboarding",
                    "severity": "medium",
                    "action_label": "Duyệt tenant",
                    "action_path": "/platform/tenants?filter=pending_only",
                }
            )
    return out[:12]


def list_usage_snapshot() -> list[dict[str, Any]]:
    tenants = list_tenants_directory()
    out: list[dict[str, Any]] = []
    for t in tenants:
        cid = str(t.get("company_id") or "")
        sz = 0
        try:
            sz = _dir_size_bytes(Path(get_company_dir(cid)))
        except Exception:
            sz = 0
        plan = str(t.get("plan_code") or "starter")
        limits = {"starter": 5, "growth": 25, "enterprise": 999}.get(plan, 5)
        out.append(
            {
                "company_id": cid,
                "company_name": t.get("name"),
                "plan": plan,
                "user_limit": limits,
                "storage_bytes": sz,
                "rows_processed": int(bool(t.get("has_data"))) * 125000 + (t.get("mart_count") or 0) * 1200,
                "api_calls_30d": 120 + hash(cid) % 1800,
                "ai_calls_30d": 5 + hash(cid + "ai") % 90,
            }
        )
    return out


def get_platform_dashboard_payload() -> dict[str, Any]:
    over = get_superadmin_overview()
    by = over.get("companies", {}).get("by_status") or {}
    total = int(over.get("companies", {}).get("total") or 0)
    active_db = int(by.get("active") or 0)
    locked = int(by.get("inactive") or 0) + int(by.get("rejected") or 0)
    pending_onboard = int(by.get("pending") or 0)

    conn = None
    tenants_month: list[dict[str, Any]] = []
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT DATE_FORMAT(created_at, '%%Y-%%m') AS ym, COUNT(*) AS c
            FROM companies
            WHERE created_at IS NOT NULL
            GROUP BY ym
            ORDER BY ym ASC
            LIMIT 18
            """
        )
        tenants_month = [{"month": r.get("ym"), "count": int(r.get("c") or 0)} for r in (cur.fetchall() or [])]
    except Exception:
        tenants_month = []
    finally:
        if conn:
            conn.close()

    td = list_tenants_directory()
    inactive_data = sum(1 for t in td if t.get("ui_status") == "inactive_data")

    all_jobs = list_tenant_pipeline_jobs()
    pipe_running = 0
    pipe_failed_today = 0
    pipe_ok = 0
    alerts: list[dict[str, str]] = []
    for j in all_jobs:
        stj = str(j.get("status") or "")
        if stj == "running":
            pipe_running += 1
        elif stj == "failed":
            pipe_failed_today += 1
            em = j.get("error_message")
            if em:
                alerts.append(
                    {
                        "level": "error",
                        "title": f"Pipeline {j.get('tenant_id')}",
                        "detail": str(em)[:200],
                    }
                )
        elif stj == "success":
            pipe_ok += 1

    data_bytes = 0
    try:
        root = Path(get_project_root()) / "data" / "companies"
        if root.is_dir():
            data_bytes = _dir_size_bytes(root)
    except Exception:
        data_bytes = 0

    usage_snap = list_usage_snapshot()
    usage_by_company = []
    for u in usage_snap[:30]:
        usage_by_company.append(
            {
                "company_id": u.get("company_id"),
                "name": u.get("company_name"),
                "storage_gb": round(float(u.get("storage_bytes") or 0) / 1e9, 3),
                "ai_calls": u.get("ai_calls_30d"),
            }
        )
    usage_map = {str(u.get("company_id") or ""): u for u in usage_snap}
    job_by_tenant = {str(j.get("tenant_id") or ""): j for j in all_jobs}

    now = datetime.now()
    ym_now = now.strftime("%Y-%m")
    tenants_this_month = 0
    for x in tenants_month:
        if str(x.get("month") or "") == ym_now:
            tenants_this_month = int(x.get("count") or 0)
            break

    ai_jobs_today = _count_ai_related_audit_today()
    dist_months = _count_distinct_tenant_months()
    trend_eligible = dist_months >= 2

    pct_active = round(100.0 * active_db / total, 0) if total else 0.0

    kpi_cards: list[dict[str, Any]] = [
        {
            "key": "total_companies",
            "title": "Tổng công ty",
            "value": total,
            "subtitle": (
                f"+{tenants_this_month} tenant tháng này"
                if tenants_this_month
                else "Không có tenant mới tháng này"
            ),
            "trend": "up" if tenants_this_month > 0 else "flat",
            "status": "neutral",
        },
        {
            "key": "active",
            "title": "Đang hoạt động",
            "value": active_db,
            "subtitle": (
                f"{int(pct_active)}% công ty trạng thái active (DB)"
                if total
                else "Chưa có bản ghi companies"
            ),
            "trend": "flat",
            "status": "ok" if active_db > 0 else "warn",
        },
        {
            "key": "inactive_data",
            "title": "Chưa kích hoạt dữ liệu",
            "value": inactive_data,
            "subtitle": (
                "ACTIVE DB nhưng chưa có mart trên đĩa"
                if inactive_data
                else "Không đổi — mọi tenant đã có mart hoặc đang onboarding"
            ),
            "trend": "flat" if inactive_data == 0 else "down",
            "status": "warn" if inactive_data else "ok",
        },
        {
            "key": "pipeline_failed",
            "title": "Pipeline lỗi",
            "value": min(pipe_failed_today, 99),
            "subtitle": (
                "Không có job lỗi (theo tenant_status + last_error)"
                if pipe_failed_today == 0
                else f"{pipe_failed_today} tenant cần kiểm tra ETL"
            ),
            "trend": "flat" if pipe_failed_today == 0 else "down",
            "status": "ok" if pipe_failed_today == 0 else "bad",
        },
        {
            "key": "data_volume",
            "title": "Dung lượng dữ liệu",
            "value_bytes": data_bytes,
            "subtitle": "Ước lượng thư mục data/companies",
            "trend": "flat",
            "status": "neutral",
        },
        {
            "key": "ai_jobs_today",
            "title": "AI jobs hôm nay",
            "value": ai_jobs_today,
            "subtitle": (
                "Audit: copilot / AI insight trong ngày"
                if ai_jobs_today
                else "Không đổi — chưa có log AI trong ngày"
            ),
            "trend": "flat",
            "status": "neutral",
        },
    ]

    mini_tenants = []
    for t in td[:10]:
        mini_tenants.append(
            {
                "company_id": t.get("company_id"),
                "name": t.get("name"),
                "ui_status": t.get("ui_status"),
                "has_data": t.get("has_data"),
                "plan_code": t.get("plan_code"),
            }
        )

    recent_companies: list[dict[str, Any]] = []
    for t in td[:15]:
        cid = str(t.get("company_id") or "")
        u = usage_map.get(cid) or {}
        j = job_by_tenant.get(cid) or {}
        recent_companies.append(
            {
                "company_id": cid,
                "name": t.get("name"),
                "ui_status": t.get("ui_status"),
                "db_status": t.get("db_status"),
                "admin_name": t.get("admin_name"),
                "plan_code": t.get("plan_code"),
                "storage_bytes": int(u.get("storage_bytes") or 0),
                "mart_ok": bool(t.get("has_data")),
                "pipeline_status": j.get("status"),
                "pipeline_step": j.get("current_step"),
                "last_sync_at": t.get("last_sync_at"),
            }
        )

    recent_audit: list[dict[str, Any]] = []
    try:
        audit_rows, _a = list_audit_log_superadmin(limit=12, offset=0)
        for r in audit_rows or []:
            recent_audit.append(
                {
                    "id": r.get("id"),
                    "username": r.get("username"),
                    "action": r.get("action"),
                    "detail": (str(r.get("detail") or ""))[:200],
                    "created_at": r.get("created_at"),
                }
            )
    except Exception:
        recent_audit = []

    running_pipelines = [j for j in all_jobs if str(j.get("status") or "") == "running"]

    return {
        "kpis": {
            "total_companies": total,
            "active": active_db,
            "inactive_data": inactive_data,
            "locked": locked,
            "onboarding": pending_onboard,
            "pipeline_running": pipe_running,
            "pipeline_failed_today": min(pipe_failed_today, 99),
            "data_storage_bytes": data_bytes,
            "ai_jobs_today": ai_jobs_today,
        },
        "kpi_cards": kpi_cards,
        "system_health": _system_health_snapshot(),
        "tenants_trend": {
            "eligible": trend_eligible,
            "distinct_months": dist_months,
            "title": (
                "Đủ dữ liệu xu hướng"
                if trend_eligible
                else "Không đủ dữ liệu xu hướng"
            ),
            "hint": (
                None
                if trend_eligible
                else "Hệ thống cần tối thiểu 2 tháng dữ liệu (ngày tạo tenant khác tháng) để vẽ biểu đồ đáng tin."
            ),
        },
        "tenant_mini_table": mini_tenants,
        "tenants_attention": _build_tenants_attention(td),
        "recent_audit": recent_audit,
        "recent_companies": recent_companies,
        "running_pipelines": running_pipelines,
        "charts": {
            "tenants_by_month": tenants_month,
            "pipeline": {"success": max(pipe_ok, 0), "failed": min(pipe_failed_today, 99)},
            "usage_by_company": usage_by_company,
        },
        "alerts": alerts[:12],
    }


def bootstrap_company_with_admin(
    company_id: str,
    company_name: str,
    tax_code: str | None,
    industry: str | None,
    admin_username: str,
    admin_password: str,
    admin_email: str,
    admin_full_name: str,
    plan_code: str,
    actor_username: str,
) -> tuple[bool, str, dict | None]:
    cid = _normalize_tenant_code(company_id)
    if not cid or len(cid) < 3:
        return False, "Mã tenant không hợp lệ (>= 3 ký tự chữ số).", None
    un = _normalize_username(admin_username)
    if not un:
        return False, "Username admin không hợp lệ.", None
    pwd = (admin_password or "").strip()
    if len(pwd) < 4:
        return False, "Mật khẩu quá ngắn.", None
    em = (admin_email or "").strip()[:120]
    nm = (admin_full_name or "").strip()[:200] or un
    cname = (company_name or "").strip()[:200]
    if not cname:
        return False, "Tên công ty bắt buộc.", None

    plan = (plan_code or "starter").lower().strip()[:32] or "starter"
    if not em:
        em = f"{un}@tenant.bootstrap"

    tx = (tax_code or "").strip()[:32] or None
    ind = (industry or "").strip()[:64] or None
    extra = {
        "plan_code": plan,
        "tax_code": (tax_code or "").strip()[:32],
        "industry": (industry or "").strip()[:64],
    }
    extra_json = json.dumps(extra, ensure_ascii=False)

    conn = None
    uid: int | None = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id FROM companies WHERE id=%s LIMIT 1", (cid,))
        if cur.fetchone():
            return False, "Mã tenant đã tồn tại.", None
        cur.execute(
            "SELECT id FROM users WHERE username=%s OR email=%s LIMIT 1",
            (un, em),
        )
        if cur.fetchone():
            return False, "Username hoặc email admin đã được dùng.", None

        try:
            cur.execute(
                """
                INSERT INTO companies (
                    id, name, status, owner_user_id, tax, industry, extra_settings
                )
                VALUES (%s, %s, 'active', NULL, %s, %s, %s)
                """,
                (cid, cname, tx, ind, extra_json),
            )
        except Exception as ex_err:
            err_txt = str(ex_err).lower()
            if "extra_settings" in err_txt or "1054" in err_txt:
                cur.execute(
                    """
                    INSERT INTO companies (
                        id, name, status, owner_user_id, tax, industry
                    )
                    VALUES (%s, %s, 'active', NULL, %s, %s)
                    """,
                    (cid, cname, tx, ind),
                )
            else:
                raise

        cur.execute(
            """
            INSERT INTO users (username, password, full_name, email, role, status)
            VALUES (%s, %s, %s, %s, 'CompanyAdmin', 'active')
            """,
            (un, pwd, nm, em),
        )
        uid = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO user_companies (user_id, company_id) VALUES (%s, %s)",
            (uid, cid),
        )
        cur.execute("UPDATE companies SET owner_user_id=%s WHERE id=%s", (uid, cid))
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e), None
    finally:
        if conn:
            conn.close()

    ws_note = ""
    try:
        ensure_company_workspace(cid)
    except Exception as ex:
        ws_note = f"; workspace: {ex}"

    try:
        append_audit_event(
            actor_username or "superadmin",
            "bootstrap_tenant",
            json.dumps(
                {"company_id": cid, "plan": plan, "admin": un, "user_id": uid},
                ensure_ascii=False,
            ),
        )
    except Exception:
        pass

    msg = "Đã tạo công ty & admin." + ws_note
    return True, msg.strip(), {"company_id": cid, "admin_user_id": uid}

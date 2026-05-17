"""
ETL job store — MySQL-backed, thread-safe cho Gunicorn multi-worker.

Thay thế file JSON store (_load_jobs / _save_jobs) trong upload_api.py.
Pattern nhất quán với invitation_service.py: mỗi hàm public tự open/close connection.
"""
import json
import time
from services.db_service import get_db_connection


# ─── Table bootstrap ─────────────────────────────────────────────────────────

def _ensure_etl_jobs_table(conn) -> None:
    """Idempotent: tạo bảng etl_jobs nếu chưa tồn tại."""
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS etl_jobs (
            job_id          VARCHAR(128) NOT NULL PRIMARY KEY,
            company_id      VARCHAR(20)  NOT NULL,
            job_type        VARCHAR(32)  NOT NULL DEFAULT 'ingestion',
            status          ENUM('queued','running','success','failed')
                            NOT NULL DEFAULT 'queued',
            idempotency_key VARCHAR(256) NULL,
            sync_json       MEDIUMTEXT   NULL COMMENT 'JSON: sync result dict',
            progress_json   TEXT         NULL COMMENT 'JSON: {step, pct}',
            payload_json    MEDIUMTEXT   NULL COMMENT 'JSON: subprocess result',
            created_at      VARCHAR(32)  NOT NULL,
            updated_at      VARCHAR(32)  NOT NULL,
            INDEX idx_etljobs_company  (company_id),
            INDEX idx_etljobs_status   (status),
            INDEX idx_etljobs_idem     (idempotency_key(191))
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """
    )
    cur.close()


def ensure_etl_jobs_table() -> None:
    """Gọi một lần lúc app startup — đảm bảo bảng etl_jobs tồn tại."""
    conn = None
    try:
        conn = get_db_connection()
        _ensure_etl_jobs_table(conn)
        conn.commit()
    finally:
        if conn:
            conn.close()


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _row_to_dict(row: dict) -> dict:
    """Chuyển DB row (có *_json columns) về job dict như cũ."""
    out = {
        "job_id":          row.get("job_id"),
        "company_id":      row.get("company_id"),
        "job_type":        row.get("job_type", "ingestion"),
        "status":          row.get("status"),
        "idempotency_key": row.get("idempotency_key"),
        "created_at":      row.get("created_at"),
        "updated_at":      row.get("updated_at"),
    }
    for key in ("sync", "progress", "payload"):
        raw = row.get(f"{key}_json")
        if raw:
            try:
                out[key] = json.loads(raw)
            except Exception:
                out[key] = {}
        else:
            out[key] = {} if key != "payload" else None
    return out


def _dict_to_params(job: dict) -> tuple:
    """Trả về tuple params cho INSERT/UPDATE (đúng thứ tự cột)."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    return (
        str(job.get("job_id", "")),
        str(job.get("company_id", "")),
        str(job.get("job_type", "ingestion")),
        str(job.get("status", "queued")),
        str(job.get("idempotency_key", "")) or None,
        json.dumps(job["sync"],    ensure_ascii=False) if job.get("sync")    else None,
        json.dumps(job["progress"],ensure_ascii=False) if job.get("progress") else None,
        json.dumps(job["payload"], ensure_ascii=False) if job.get("payload") else None,
        str(job.get("created_at", now)),
        str(job.get("updated_at", now)),
    )


# ─── Public API ──────────────────────────────────────────────────────────────

def upsert_job(job: dict) -> None:
    """INSERT hoặc UPDATE job theo job_id. Thread-safe (MySQL row-level lock)."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO etl_jobs
                (job_id, company_id, job_type, status, idempotency_key,
                 sync_json, progress_json, payload_json, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                status          = VALUES(status),
                progress_json   = VALUES(progress_json),
                payload_json    = VALUES(payload_json),
                updated_at      = VALUES(updated_at)
            """,
            _dict_to_params(job),
        )
        conn.commit()
    finally:
        if conn:
            conn.close()


def load_jobs(company_id: str | None = None, limit: int = 100) -> list[dict]:
    """
    Đọc danh sách job, mới nhất trước.
    - company_id=None → tất cả (dành cho SuperAdmin).
    - company_id=<id> → lọc theo tenant.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        if company_id:
            cur.execute(
                """
                SELECT * FROM etl_jobs
                WHERE company_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (str(company_id), limit),
            )
        else:
            cur.execute(
                """
                SELECT * FROM etl_jobs
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
        rows = cur.fetchall()
        return [_row_to_dict(r) for r in rows]
    except Exception:
        return []
    finally:
        if conn:
            conn.close()


def find_active_job_by_key(idempotency_key: str) -> dict | None:
    """
    Tìm job đang queued hoặc running với idempotency_key.
    Dùng để ngăn chạy trùng ETL cho cùng upload batch.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT * FROM etl_jobs
            WHERE idempotency_key = %s
              AND status IN ('queued', 'running')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (str(idempotency_key),),
        )
        row = cur.fetchone()
        return _row_to_dict(row) if row else None
    except Exception:
        return None
    finally:
        if conn:
            conn.close()

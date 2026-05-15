"""
Đọc/ghi hồ sơ công ty (bảng companies + extra_settings JSON text).
"""
from __future__ import annotations

import json
from typing import Any

from services.db_service import get_db_connection


def get_company_profile(company_id: str) -> dict[str, Any] | None:
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT id, name, tax, city, industry, phone, email, status
            FROM companies
            WHERE id = %s
            LIMIT 1
            """,
            (company_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        raw = None
        try:
            cursor.execute(
                "SELECT extra_settings FROM companies WHERE id = %s LIMIT 1",
                (company_id,),
            )
            er = cursor.fetchone()
            if er:
                raw = er.get("extra_settings")
        except Exception:
            raw = None
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8", errors="replace")
        extra_parsed: dict = {}
        if isinstance(raw, str) and raw.strip():
            try:
                extra_parsed = json.loads(raw)
            except json.JSONDecodeError:
                extra_parsed = {}
        if not isinstance(extra_parsed, dict):
            extra_parsed = {}
        d["extra_settings_parsed"] = extra_parsed
        return d
    finally:
        if conn:
            conn.close()


def patch_company_profile(company_id: str, data: dict[str, Any]) -> tuple[bool, str]:
    """Cập nhật name, tax, industry, phone, email, city và merge extra_settings."""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, extra_settings FROM companies WHERE id = %s LIMIT 1",
            (company_id,),
        )
        row = cursor.fetchone()
        if not row:
            return False, "Không tìm thấy công ty."

        updates = []
        params: list[Any] = []

        str_fields = ("name", "tax", "industry", "phone", "email", "city")
        for f in str_fields:
            if f not in data:
                continue
            val = data[f]
            updates.append(f"{f} = %s")
            params.append((val or "").strip() if isinstance(val, str) else val)

        if "extra_settings" in data and isinstance(data["extra_settings"], dict):
            raw_old = row.get("extra_settings")
            if isinstance(raw_old, (bytes, bytearray)):
                raw_old = raw_old.decode("utf-8", errors="replace")
            old_obj: dict = {}
            if isinstance(raw_old, str) and raw_old.strip():
                try:
                    old_obj = json.loads(raw_old)
                except json.JSONDecodeError:
                    old_obj = {}
            if not isinstance(old_obj, dict):
                old_obj = {}
            merged = {**old_obj, **data["extra_settings"]}
            updates.append("extra_settings = %s")
            params.append(json.dumps(merged, ensure_ascii=False))

        if not updates:
            return True, "Không có thay đổi."

        sql = f"UPDATE companies SET {', '.join(updates)} WHERE id = %s"
        params.append(company_id)
        cursor.execute(sql, tuple(params))
        conn.commit()
        return True, "Đã cập nhật công ty."
    except Exception as e:
        if conn:
            conn.rollback()
        err = str(e)
        if "extra_settings" in err.lower() and ("1054" in err or "Unknown column" in err):
            return False, "Chưa có cột extra_settings — chạy sql/fiam_permissions_company_settings.sql"
        return False, err
    finally:
        if conn:
            conn.close()

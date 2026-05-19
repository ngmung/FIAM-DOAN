"""
Per-tenant alert status persistence.
Stores resolved/processing status keyed by alert_id in alert_statuses.json per company.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout

_LOCK_TIMEOUT = 5


def _statuses_path(company_id: str) -> Path:
    from company_paths import get_company_dir
    return get_company_dir(str(company_id).strip()) / "alert_statuses.json"


def load_alert_statuses(company_id: str) -> dict[str, Any]:
    """Đọc toàn bộ status map {alert_id: {status, resolved_at, updated_at}}."""
    path = _statuses_path(company_id)
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def save_alert_status(
    company_id: str,
    alert_id: str,
    status: str,
    resolved_at: str | None = None,
) -> dict[str, Any]:
    """Ghi atomic status cho một alert. Trả về record đã lưu."""
    cid = str(company_id).strip()
    path = _statuses_path(cid)
    lock = FileLock(str(path.with_suffix(".lock")), timeout=_LOCK_TIMEOUT)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    record: dict[str, Any] = {
        "status": status,
        "resolved_at": resolved_at if resolved_at else (now if status == "done" else None),
        "updated_at": now,
    }
    try:
        with lock:
            try:
                data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            except Exception:
                data = {}
            data[alert_id] = record
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
    except Timeout:
        print(f"[alert_status] lock timeout save {cid}/{alert_id}")
    return record

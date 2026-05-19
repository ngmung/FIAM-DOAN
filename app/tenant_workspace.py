"""
Workspace đa thuê bao: cây thư mục + tenant_status.json (lifecycle EMPTY → ACTIVE).
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout
from company_paths import get_company_dir, get_marts_dir

TENANT_STATUS_FILE = "tenant_status.json"

VALID_TENANT_STATUSES = frozenset({
    "EMPTY",
    "UPLOADED",
    "VALIDATED",
    "PROCESSING",
    "MART_READY",
    "ACTIVE",
})

_LOCK_TIMEOUT = 10  # giây — đủ dài cho I/O chậm, không block mãi mãi


def _status_lock_path(company_id: str) -> Path:
    """Đường dẫn lock file riêng cho mỗi tenant (không dùng chung với enrichment.lock)."""
    return get_company_dir(str(company_id).strip()) / "tenant_status.lock"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_tenant_record(company_id: str) -> dict[str, Any]:
    return {
        "tenant_status": "EMPTY",
        "company_id": str(company_id),
        "updated_at": _utc_now_iso(),
        "pipeline": {
            "uploaded": False,
            "validated": False,
            "mapped": False,
            "etl_running": False,
            "mart_generated": False,
            "dashboard_active": False,
        },
        "onboarding": {
            "sales_uploaded": False,
            "payment_uploaded": False,
            "master_uploaded": False,
            "data_verified": False,
            "mart_created": False,
            "dashboard_on": False,
        },
    }


def _merge_defaults(rec: dict[str, Any], company_id: str) -> dict[str, Any]:
    base = default_tenant_record(company_id)
    out = {**base, **rec}
    out["pipeline"] = {**base["pipeline"], **(rec.get("pipeline") or {})}
    on_def = base["onboarding"]
    on_old = rec.get("onboarding") or {}
    out["onboarding"] = {**on_def, **on_old}
    return out


def ensure_company_workspace(company_id: str) -> Path:
    """Tạo data/companies/{id}/... và tenant_status.json mặc định nếu chưa có."""
    cid = str(company_id).strip()
    root = get_company_dir(cid)
    root.mkdir(parents=True, exist_ok=True)
    for cat in ("sales", "payment", "master", "aging"):
        (root / "uploads" / cat).mkdir(parents=True, exist_ok=True)
    (root / "landing").mkdir(parents=True, exist_ok=True)
    (root / "raw").mkdir(parents=True, exist_ok=True)
    (root / "marts").mkdir(parents=True, exist_ok=True)
    (root / "logs").mkdir(parents=True, exist_ok=True)

    status_path = root / TENANT_STATUS_FILE
    if not status_path.is_file():
        rec = default_tenant_record(cid)
        with open(status_path, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
    return root


def read_tenant_record(company_id: str) -> dict[str, Any]:
    ensure_company_workspace(company_id)
    path = get_company_dir(str(company_id).strip()) / TENANT_STATUS_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            return _merge_defaults(raw, str(company_id).strip())
    except Exception:
        pass
    return default_tenant_record(str(company_id).strip())


def _write_without_lock(company_id: str, data: dict[str, Any]) -> None:
    """Atomic write — caller must already hold the FileLock for this tenant."""
    cid = str(company_id).strip()
    path = get_company_dir(cid) / TENANT_STATUS_FILE
    data["updated_at"] = _utc_now_iso()
    if str(data.get("tenant_status") or "") not in VALID_TENANT_STATUSES:
        data["tenant_status"] = "EMPTY"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def write_tenant_record(company_id: str, data: dict[str, Any]) -> None:
    """Ghi tenant_status.json theo kiểu atomic: viết vào .tmp rồi os.replace().

    os.replace() là atomic trên cả Linux (rename syscall) và Windows (MoveFileExW),
    nên reader không bao giờ đọc được file đang viết dở.
    """
    cid = str(company_id).strip()
    ensure_company_workspace(cid)
    lock = FileLock(str(_status_lock_path(cid)), timeout=_LOCK_TIMEOUT)
    with lock:
        _write_without_lock(cid, data)


def _has_files(dir_path: Path) -> bool:
    try:
        return dir_path.is_dir() and any(dir_path.iterdir())
    except OSError:
        return False


def _has_mart(company_id: str) -> bool:
    m = get_marts_dir(company_id)
    if not m.is_dir():
        return False
    for name in ("risk_dashboard_table.csv", "main_dashboard_table.csv", "risk_dashboard_table_v2.csv"):
        p = m / name
        if p.is_file() and p.stat().st_size > 80:
            return True
    return False


def company_has_mart_on_disk(company_id: str, tax_code: str | None = None) -> bool:
    """Public: mart CSV có tồn tại (sau map folder + optional MST)."""
    cid = str(company_id or "").strip()
    if not cid:
        return False
    from company_paths import BASE_DIR, resolve_disk_folder

    folder = resolve_disk_folder(cid, tax_code)
    m = BASE_DIR / folder / "marts"
    if not m.is_dir():
        return False
    for name in ("risk_dashboard_table.csv", "main_dashboard_table.csv", "risk_dashboard_table_v2.csv"):
        p = m / name
        if p.is_file() and p.stat().st_size > 80:
            return True
    return False


def _apply_disk_state(cid: str, rec: dict[str, Any]) -> dict[str, Any]:
    """Pure logic: update rec in-place from disk state, return it. No locking."""
    root = get_company_dir(cid)
    on = rec.setdefault("onboarding", {})
    pipe = rec.setdefault("pipeline", {})

    on["sales_uploaded"] = _has_files(root / "uploads" / "sales")
    on["payment_uploaded"] = _has_files(root / "uploads" / "payment")
    on["master_uploaded"] = _has_files(root / "uploads" / "master")
    on["aging_uploaded"] = _has_files(root / "uploads" / "aging")
    pipe["uploaded"] = bool(
        on["sales_uploaded"] or on["payment_uploaded"]
        or on["master_uploaded"] or on["aging_uploaded"]
    )

    mart_ok = _has_mart(cid)
    pipe["mart_generated"] = mart_ok
    on["mart_created"] = mart_ok

    if mart_ok:
        rec["tenant_status"] = "ACTIVE"
        pipe["dashboard_active"] = True
        on["dashboard_on"] = True
        pipe["validated"] = True
        pipe["mapped"] = True
    elif pipe["uploaded"]:
        pipe["dashboard_active"] = False
        on["dashboard_on"] = False
        # ETL đã dừng mà chưa có mart => quay về UPLOADED, tránh treo PROCESSING vô hạn.
        if not bool(pipe.get("etl_running")):
            rec["tenant_status"] = "UPLOADED"
        elif str(rec.get("tenant_status") or "") not in ("PROCESSING", "VALIDATED", "MART_READY"):
            rec["tenant_status"] = "UPLOADED"
    else:
        rec["tenant_status"] = "EMPTY"
        pipe["dashboard_active"] = False
        on["dashboard_on"] = False

    return rec


def sync_tenant_record_from_disk(company_id: str) -> dict[str, Any]:
    """Đọc JSON, cập nhật pipeline + onboarding từ disk, suy ra tenant_status.

    Toàn bộ read-modify-write được bọc trong một FileLock duy nhất.
    Không gọi write_tenant_record() bên trong để tránh nested lock deadlock.
    """
    cid = str(company_id).strip()
    ensure_company_workspace(cid)
    lock = FileLock(str(_status_lock_path(cid)), timeout=_LOCK_TIMEOUT)
    try:
        with lock:
            rec = read_tenant_record(cid)
            rec = _apply_disk_state(cid, rec)
            _write_without_lock(cid, rec)
            if rec.get("tenant_status") == "ACTIVE":
                print(f"[tenant_status] active derived from mart — {cid}")
    except Timeout:
        print(f"[tenant_status] lock timeout fallback — {cid}")
        rec = read_tenant_record(cid)
        rec = _apply_disk_state(cid, rec)  # trả status đúng dù không ghi được
    return rec


def bump_after_upload(company_id: str) -> dict[str, Any]:
    """Transition EMPTY → UPLOADED sau khi upload file.

    Bọc FileLock quanh toàn bộ sync + conditional write để tránh TOCTOU.
    Dùng _apply_disk_state + _write_without_lock để tránh nested lock deadlock.
    """
    cid = str(company_id).strip()
    ensure_company_workspace(cid)
    lock = FileLock(str(_status_lock_path(cid)), timeout=_LOCK_TIMEOUT)
    try:
        with lock:
            rec = read_tenant_record(cid)
            rec = _apply_disk_state(cid, rec)
            if rec.get("tenant_status") == "EMPTY" and rec.get("pipeline", {}).get("uploaded"):
                rec["tenant_status"] = "UPLOADED"
            _write_without_lock(cid, rec)
    except Timeout:
        print(f"[tenant_status] lock timeout fallback bump_after_upload — {cid}")
        rec = read_tenant_record(cid)
        rec = _apply_disk_state(cid, rec)
    return rec


def get_safe_tenant_payload(company_id: str) -> dict[str, Any]:
    """Luôn trả payload an toàn — không bao giờ raise, dùng cho endpoint tenant/status."""
    cid = str(company_id).strip()
    try:
        return get_tenant_api_payload(cid)
    except Exception as exc:
        print(f"[tenant_status] get_safe_tenant_payload fallback — {cid} — {exc}")
    # derive trực tiếp từ disk, bypass JSON lock hoàn toàn
    try:
        rec = read_tenant_record(cid)
        rec = _apply_disk_state(cid, rec)
        if rec.get("tenant_status") == "ACTIVE":
            print(f"[ai_command_center] mart available — {cid}")
        return {
            "tenant_status": rec.get("tenant_status", "EMPTY"),
            "pipeline": rec.get("pipeline", default_tenant_record("")["pipeline"]),
            "onboarding": rec.get("onboarding", default_tenant_record("")["onboarding"]),
            "updated_at": rec.get("updated_at"),
            "company_id": cid,
        }
    except Exception as exc2:
        print(f"[tenant_status] full fallback default — {cid} — {exc2}")
        return {
            "tenant_status": "EMPTY",
            "pipeline": default_tenant_record("")["pipeline"],
            "onboarding": default_tenant_record("")["onboarding"],
            "updated_at": None,
            "company_id": cid,
        }


def get_tenant_api_payload(company_id: str) -> dict[str, Any]:
    rec = sync_tenant_record_from_disk(company_id)
    return {
        "tenant_status": rec.get("tenant_status", "EMPTY"),
        "pipeline": rec.get("pipeline", default_tenant_record("")["pipeline"]),
        "onboarding": rec.get("onboarding", default_tenant_record("")["onboarding"]),
        "updated_at": rec.get("updated_at"),
        "company_id": str(company_id).strip(),
    }

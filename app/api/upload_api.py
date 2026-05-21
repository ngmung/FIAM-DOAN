"""
Nhập liệu đa thuê bao: lưu tệp theo công ty, tùy chọn áp mart CSV cho dashboard,
đồng bộ lên data/landing và chạy excel_to_raw (pandas).
"""
import logging
import os
import shutil
import subprocess
import sys
import time
import traceback
import json
from pathlib import Path

def _jobs_file() -> Path:
    return Path(os.getenv("ETL_JOBS_FILE", "data/etl_jobs.json"))


def _upsert_job(job: dict) -> None:
    jf = _jobs_file()
    jf.parent.mkdir(parents=True, exist_ok=True)
    try:
        jobs = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else []
    except Exception:
        jobs = []
    jobs = [j for j in jobs if j.get("job_id") != job.get("job_id")]
    jobs.append(job)
    jf.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")


def _load_jobs(company_id=None) -> list:
    jf = _jobs_file()
    try:
        jobs = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else []
    except Exception:
        jobs = []
    if company_id:
        jobs = [j for j in jobs if j.get("company_id") == company_id]
    return jobs


def _find_active_job_by_key(idempotency_key: str) -> dict | None:
    for job in reversed(_load_jobs()):
        if job.get("idempotency_key") == idempotency_key and job.get("status") in ("queued", "running"):
            return job
    return None

import pandas as pd
from flask import Blueprint, jsonify, request
from werkzeug.utils import secure_filename

logger = logging.getLogger(__name__)

from api.dashboard_api import _normalize_mart_dataframe, _require_auth, clear_dashboard_cache
from company_paths import get_company_dir, get_landing_dir, get_marts_dir, get_project_root, get_raw_dir
from tenant_workspace import (
    bump_after_upload,
    read_tenant_record,
    sync_tenant_record_from_disk,
    write_tenant_record,
    _write_without_lock,
    _status_lock_path,
)
from filelock import FileLock

data_bp = Blueprint("data", __name__, url_prefix="/api/data")

ALLOWED_EXT = {".csv", ".xlsx", ".xls"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
CATEGORY_FOLDER = frozenset({"sales", "payment", "master", "aging"})
JOB_STATUSES = frozenset({"queued", "running", "success", "failed"})

# Magic bytes cho từng định dạng (không cần thư viện ngoài)
_MAGIC_XLSX = b"PK\x03\x04"        # xlsx/xlsm là ZIP (OOXML)
_MAGIC_XLS  = b"\xd0\xcf\x11\xe0"  # xls là OLE2 Compound Document

SYNC_LANDING_NAMES = {
    "sales": ["Ban_hang.xlsx"],
    "payment": ["Thu_tien_gui.xlsx", "Thu_tien_mat.xlsx"],
    "master": ["Danh_sach_khach_hang.xlsx"],
    # aging supports two MISA formats; each gets its own canonical landing name
    # so excel_to_raw can apply the correct skiprows per format.
    "aging": ["Cong_no_tuoi_no.xlsx", "Chi_tiet_cong_no_phai_thu_khach_hang.xlsx"],
}

MART_OUTPUT_COLS = [
    "customer_id",
    "customer_name",
    "customer_name_std",
    "month",
    "snapshot_date",
    "total_sales",
    "total_payment",
    "collection_gap",
    "months_no_payment_3m",
    "payment_ratio_3m_avg",
    "risk_probability",
    "risk_score_100",
    "risk_level",
    "is_risky",
    "priority_score",
    "action_suggestion",
    "risk_signal_rule_based",
    "risk_hint_rule_based",
]


def _safe_category(value: str):
    v = (value or "").strip().lower()
    return v if v in CATEGORY_FOLDER else None


def _ext_ok(name: str) -> bool:
    return Path(name).suffix.lower() in ALLOWED_EXT


def _mime_ok(filename: str, file_bytes: bytes) -> tuple[bool, str]:
    """Kiểm tra nội dung file khớp với extension — dùng magic bytes (pure Python).

    Trả về (True, "") nếu hợp lệ, hoặc (False, reason) nếu không hợp lệ.
    Chỉ kiểm tra 8 bytes đầu — đủ nhanh và không load toàn bộ file vào memory.
    """
    ext    = Path(filename).suffix.lower()
    header = file_bytes[:8]

    if ext == ".xlsx":
        if not header.startswith(_MAGIC_XLSX):
            return False, (
                f"'{filename}': extension .xlsx nhưng nội dung không phải ZIP/OOXML "
                f"(magic={header[:4].hex()}). File có thể bị đổi tên hoặc bị hỏng."
            )
    elif ext == ".xls":
        # OLE2: 4 bytes đầu = D0 CF 11 E0
        if not header.startswith(_MAGIC_XLS):
            # Một số .xls mới thực ra là xlsx đổi tên — kiểm tra thêm ZIP magic
            if not header.startswith(_MAGIC_XLSX):
                return False, (
                    f"'{filename}': extension .xls nhưng nội dung không phải OLE2 hoặc ZIP. "
                    f"Hãy lưu lại file từ Excel và upload lại."
                )
    elif ext == ".csv":
        # CSV thuần text: không được có null byte trong 4 KB đầu
        if b"\x00" in file_bytes[:4096]:
            return False, (
                f"'{filename}': file .csv chứa null bytes — "
                "có thể là file binary được đổi tên thành .csv."
            )

    return True, ""


def _apply_mart_from_csv(csv_path: Path, company_id) -> tuple[bool, str]:
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        return False, f"Không đọc được CSV: {e}"
    if df is None or df.empty:
        return False, "File CSV rỗng"

    df = _normalize_mart_dataframe(df)
    need = {"customer_id", "month"}
    if not need.issubset(set(df.columns)):
        return False, f"CSV thiếu cột bắt buộc (sau chuẩn hóa): {sorted(need - set(df.columns))}"

    defaults = {
        "customer_name": "",
        "customer_name_std": "",
        "snapshot_date": "",
        "total_sales": 0.0,
        "total_payment": 0.0,
        "collection_gap": 0.0,
        "months_no_payment_3m": 0,
        "payment_ratio_3m_avg": 0.0,
        "risk_probability": 0.0,
        "risk_score_100": 0.0,
        "risk_level": "LOW",
        "is_risky": 0,
        "priority_score": 0.0,
        "action_suggestion": "",
        "risk_signal_rule_based": 0.0,
        "risk_hint_rule_based": 0.0,
    }
    for k, v in defaults.items():
        if k not in df.columns:
            df[k] = v

    marts = get_marts_dir(company_id)
    marts.mkdir(parents=True, exist_ok=True)
    out = marts / "risk_dashboard_table.csv"
    if out.is_file():
        bak = marts / f"risk_dashboard_table.bak.{int(time.time())}.csv"
        shutil.copy2(out, bak)

    df = df[[c for c in MART_OUTPUT_COLS]]
    df.to_csv(out, index=False, encoding="utf-8-sig")
    clear_dashboard_cache()
    return True, str(out)


def _build_mart_quality_report(df: pd.DataFrame, *, source_name: str) -> dict:
    total_rows = int(len(df)) if df is not None else 0
    if total_rows <= 0:
        return {
            "ok": False,
            "score": 0,
            "rows": 0,
            "source": source_name,
            "issues": [{"code": "empty", "message": "Mart rỗng"}],
            "metrics": {},
        }
    issues = []
    metrics = {}
    req = ["customer_id", "month", "total_sales", "collection_gap", "risk_score_100"]
    miss = [c for c in req if c not in df.columns]
    if miss:
        issues.append({"code": "missing_columns", "message": f"Thiếu cột: {miss}"})
    dup = int(df.duplicated(subset=["customer_id", "month"]).sum()) if all(c in df.columns for c in ("customer_id", "month")) else 0
    if dup > 0:
        issues.append({"code": "duplicate_customer_month", "message": f"Trùng khóa customer_id+month: {dup}"})
    metrics["duplicate_customer_month"] = dup

    for col in ("total_sales", "total_payment", "collection_gap", "risk_score_100", "risk_probability"):
        if col in df.columns:
            s = pd.to_numeric(df[col], errors="coerce")
            null_rate = float(s.isna().mean() * 100)
            metrics[f"{col}_null_rate_pct"] = round(null_rate, 2)
            if null_rate > 5:
                issues.append({"code": "high_null_rate", "message": f"{col} null cao: {null_rate:.1f}%"})
    if "risk_score_100" in df.columns:
        rs = pd.to_numeric(df["risk_score_100"], errors="coerce").fillna(0)
        out_range = int(((rs < 0) | (rs > 100)).sum())
        metrics["risk_score_out_of_range"] = out_range
        if out_range > 0:
            issues.append({"code": "risk_score_range", "message": f"risk_score_100 ngoài [0,100]: {out_range}"})
    if "risk_probability" in df.columns:
        rp = pd.to_numeric(df["risk_probability"], errors="coerce").fillna(0)
        out_prob = int(((rp < 0) | (rp > 1)).sum())
        metrics["risk_probability_out_of_range"] = out_prob
        if out_prob > 0:
            issues.append({"code": "risk_probability_range", "message": f"risk_probability ngoài [0,1]: {out_prob}"})

    score = 100
    score -= min(40, len(issues) * 8)
    score -= min(20, int(dup / max(1, total_rows) * 100))
    score = max(0, score)
    return {
        "ok": len(issues) == 0,
        "score": int(score),
        "rows": total_rows,
        "source": source_name,
        "issues": issues,
        "metrics": metrics,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def _mart_quality_report_path(company_id) -> Path:
    return get_company_dir(company_id) / "workspace" / "mart_quality_report.json"


def _save_mart_quality_report(company_id, report: dict):
    p = _mart_quality_report_path(company_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_mart_quality_report(company_id):
    p = _mart_quality_report_path(company_id)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _sync_uploads_to_landing(company_id) -> dict:
    def _norm_name(p: Path) -> str:
        return p.name.lower().replace(" ", "_")

    def _pick_file(files: list[Path], target_name: str) -> Path | None:
        if not files:
            return None
        tn = target_name.lower()
        # Ưu tiên đúng loại file thay vì lấy theo index để tránh map nhầm.
        if tn == "ban_hang.xlsx":
            preferred = [f for f in files if "ban_hang" in _norm_name(f)]
            fallback = [f for f in files if "hoa_don" in _norm_name(f)]
            pool = preferred or fallback
            return pool[0] if pool else files[0]
        if tn == "thu_tien_gui.xlsx":
            pool = [
                f
                for f in files
                if "thu_tien_gui" in _norm_name(f)
                and "phan_tich_cong_no" not in _norm_name(f)
                and "tuoi_no" not in _norm_name(f)
            ]
            return pool[0] if pool else files[0]
        if tn == "cong_no_tuoi_no.xlsx":
            # Tuổi nợ (aging pivot) files only — exclude chi_tiet variant
            pool = [
                f for f in files
                if any(k in _norm_name(f) for k in ("tuoi_no", "phan_tich"))
                or ("cong_no" in _norm_name(f) and "chi_tiet" not in _norm_name(f))
            ]
            return pool[0] if pool else None
        if tn == "chi_tiet_cong_no_phai_thu_khach_hang.xlsx":
            pool = [f for f in files if "chi_tiet" in _norm_name(f)]
            return pool[0] if pool else None
        if tn == "thu_tien_mat.xlsx":
            pool = [
                f for f in files
                if "thu_tien_mat" in _norm_name(f)
                and not any(k in _norm_name(f) for k in ("cong_no", "tuoi_no", "phan_tich", "chi_tiet"))
            ]
            return pool[0] if pool else files[0]
        if tn == "danh_sach_khach_hang.xlsx":
            pool = [f for f in files if "danh_sach_khach_hang" in _norm_name(f)]
            return pool[0] if pool else files[0]
        return files[0]

    landing = get_landing_dir(company_id)
    landing.mkdir(parents=True, exist_ok=True)
    company_root = get_company_dir(company_id)
    copied = []
    for cat, names in SYNC_LANDING_NAMES.items():
        up_dir = company_root / "uploads" / cat
        if not up_dir.is_dir():
            continue
        excel_files = sorted(
            [p for p in up_dir.iterdir() if p.is_file() and p.suffix.lower() in (".xlsx", ".xls")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        used: set[Path] = set()
        for target_name in names:
            candidates = [f for f in excel_files if f not in used]
            chosen = _pick_file(candidates, target_name)
            if chosen is None:
                continue
            dst = landing / target_name
            shutil.copy2(chosen, dst)
            used.add(chosen)
            copied.append({"category": cat, "from": str(chosen), "to": str(dst)})
    return {"landing_dir": str(landing), "copied": copied}


def _mark_etl_running(company_id: str, running: bool) -> None:
    """Update tenant pipeline running flag — dùng FileLock để tránh race với dashboard refresh."""
    try:
        lock = FileLock(str(_status_lock_path(company_id)), timeout=10)
        with lock:
            rec = read_tenant_record(company_id)
            pipe = rec.setdefault("pipeline", {})
            pipe["etl_running"] = bool(running)
            if running:
                rec["tenant_status"] = "PROCESSING"
                pipe["uploaded"] = True
                pipe["validated"] = True
                pipe["mapped"] = True
            _write_without_lock(company_id, rec)  # không re-acquire lock
    except Exception as ex:
        print(f"[upload/tenant/etl_running] {ex}")


# Job store functions được import từ services.etl_jobs_service
# (_find_active_job_by_key, _load_jobs, _upsert_job)


@data_bp.route("/upload", methods=["POST"])
def upload_files():
    user, err = _require_auth()
    if err:
        return err
    company_id = user.get("company_id")
    if not company_id:
        return jsonify({"ok": False, "message": "Không xác định công ty"}), 403

    cat = _safe_category(request.form.get("category", ""))
    if not cat:
        return jsonify({"ok": False, "message": "category phải là sales | payment | master | aging"}), 400

    apply_mart = request.form.get("apply_mart", "").lower() in ("1", "true", "yes")
    uploads = request.files.getlist("files")
    if not uploads:
        return jsonify({"ok": False, "message": "Không có tệp (multipart field: files)"}), 400

    company_root = get_company_dir(company_id)
    dest_dir = company_root / "uploads" / cat
    dest_dir.mkdir(parents=True, exist_ok=True)

    ts = time.strftime("%Y%m%d_%H%M%S")
    saved = []

    for i, f in enumerate(uploads):
        if not f or not f.filename:
            continue
        orig = f.filename
        name = secure_filename(orig)
        if not name or not _ext_ok(name):
            return jsonify({"ok": False, "message": f"Định dạng không hỗ trợ: {orig}"}), 400
        data = f.read()
        sz = len(data)
        if sz > MAX_UPLOAD_BYTES:
            return jsonify(
                {"ok": False, "message": f"Tệp vượt {MAX_UPLOAD_BYTES // 1024 // 1024} MB: {name}"}
            ), 400

        mime_valid, mime_reason = _mime_ok(name, data)
        if not mime_valid:
            return jsonify({"ok": False, "message": mime_reason}), 400

        final_name = f"{ts}_{i}_{name}"
        abs_path = dest_dir / final_name
        abs_path.write_bytes(data)
        saved.append({"name": name, "stored_as": final_name, "path": str(abs_path), "bytes": int(sz)})

    if not saved:
        return jsonify({"ok": False, "message": "Không lưu được tệp nào"}), 400

    try:
        bump_after_upload(company_id)
    except Exception as ex:
        print(f"[upload/tenant] {ex}")

    mart_result = None
    if apply_mart:
        if len(saved) != 1 or not saved[0]["name"].lower().endswith(".csv"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "message": "apply_mart chỉ dùng khi gửi đúng một tệp .csv",
                        "saved": saved,
                    }
                ),
                400,
            )
        ok, msg = _apply_mart_from_csv(Path(saved[0]["path"]), company_id)
        mart_result = {"ok": ok, "message": msg}
        try:
            src_df = pd.read_csv(Path(saved[0]["path"]))
            normalized = _normalize_mart_dataframe(src_df)
            q_report = _build_mart_quality_report(normalized, source_name=saved[0]["stored_as"])
            _save_mart_quality_report(company_id, q_report)
            mart_result["quality_report"] = q_report
        except Exception as ex:
            mart_result["quality_report"] = {
                "ok": False,
                "score": 0,
                "issues": [{"code": "quality_eval_error", "message": str(ex)[:300]}],
            }
        if ok:
            try:
                sync_tenant_record_from_disk(company_id)
            except Exception as ex:
                print(f"[upload/tenant/mart] {ex}")

    return jsonify(
        {
            "ok": True,
            "saved": saved,
            "category": cat,
            "apply_mart": mart_result,
        }
    )


@data_bp.route("/mart-quality", methods=["GET"])
def get_mart_quality():
    user, err = _require_auth()
    if err:
        return err
    cid = user.get("company_id")
    if not cid:
        return jsonify({"ok": False, "message": "Không xác định công ty"}), 403
    report = _load_mart_quality_report(cid)
    if report:
        return jsonify({"ok": True, "data": report})
    marts = get_marts_dir(cid)
    p = marts / "risk_dashboard_table.csv"
    if not p.is_file():
        return jsonify({"ok": True, "data": {
            "ok": False,
            "score": 0,
            "rows": 0,
            "source": None,
            "issues": [{"code": "mart_not_found", "message": "Chưa có mart để đánh giá"}],
            "metrics": {},
        }})
    try:
        df = pd.read_csv(p)
        report = _build_mart_quality_report(_normalize_mart_dataframe(df), source_name=p.name)
        _save_mart_quality_report(cid, report)
        return jsonify({"ok": True, "data": report})
    except Exception as ex:
        return jsonify({"ok": False, "message": f"Không đọc được mart: {ex}"}), 500


@data_bp.route("/run-ingestion", methods=["POST"])
def run_ingestion():
    user, err = _require_auth()
    if err:
        return err
    role = str(user.get("role") or "")
    if role not in ("CompanyAdmin", "SuperAdmin"):
        return (
            jsonify({"ok": False, "message": "Chỉ quản trị công ty mới chạy bước ingestion Excel → raw"}),
            403,
        )

    company_id = str(user.get("company_id") or "").strip()
    if role == "SuperAdmin":
        raw = (request.args.get("company_id") or request.args.get("companyId") or "").strip()
        if raw:
            company_id = raw
    if not company_id:
        return jsonify({"ok": False, "message": "Không xác định công ty"}), 403

    root = get_project_root()

    # ── DIAGNOSTIC: paths & landing files ──
    logger.info("[run-ingestion] START  company_id=%s  role=%s  cwd=%s", company_id, role, root)
    logger.debug("[run-ingestion] Python executable: %s", sys.executable)

    script = root / "src" / "ingestion" / "excel_to_raw.py"
    mart_script = root / "src" / "marts" / "export_tenant_mart_from_excel_raw.py"
    logger.debug("[run-ingestion] script exists=%s  path=%s", script.is_file(), script)
    logger.debug("[run-ingestion] mart_script exists=%s  path=%s", mart_script.is_file(), mart_script)

    landing_dir = get_landing_dir(company_id)
    raw_dir = get_raw_dir(company_id)
    company_dir = root / "data" / "companies"
    logger.debug(
        "[run-ingestion] landing_dir exists=%s  raw_dir exists=%s  company_dir exists=%s",
        landing_dir.is_dir(), raw_dir.is_dir(), company_dir.is_dir(),
    )

    try:
        landing_files = sorted(str(p.name) for p in landing_dir.iterdir()) if landing_dir.is_dir() else []
    except Exception:
        landing_files = ["<cannot list>"]
    logger.info("[run-ingestion] landing files before sync: %s", landing_files)

    sync = _sync_uploads_to_landing(company_id)
    logger.info(
        "[run-ingestion] sync_uploads_to_landing: %d file(s) copied",
        len(sync.get("copied", [])),
    )
    for item in sync.get("copied", []):
        logger.debug("[run-ingestion] synced: %s → %s", item.get("from"), item.get("to"))

    try:
        landing_files_after = sorted(str(p.name) for p in landing_dir.iterdir()) if landing_dir.is_dir() else []
    except Exception:
        landing_files_after = ["<cannot list>"]
    logger.info("[run-ingestion] landing files after sync: %s", landing_files_after)

    upload_batch_id = str(request.args.get("upload_batch_id") or request.args.get("uploadBatchId") or "").strip()
    if not upload_batch_id:
        _first_copy_from = str(sync.get("copied", [{}])[0].get("from", "") or "")
        upload_batch_id = Path(_first_copy_from).name if _first_copy_from else "manual"
    idempotency_key = f"{company_id}:{upload_batch_id}"
    active_job = _find_active_job_by_key(idempotency_key)
    if active_job:
        logger.info("[run-ingestion] duplicate job detected: %s", idempotency_key)
        return jsonify({"ok": True, "job": active_job, "duplicate": True}), 202

    job_id = f"etl_{int(time.time())}_{company_id}"
    job = {
        "job_id": job_id,
        "company_id": company_id,
        "idempotency_key": idempotency_key,
        "status": "queued",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sync": sync,
        "progress": {"step": "queued", "pct": 0},
    }
    _upsert_job(job)

    if not script.is_file():
        logger.error("[run-ingestion] MISSING script: %s", script)
        return jsonify({"ok": False, "message": "Không tìm thấy src/ingestion/excel_to_raw.py", "sync": sync}), 500
    if not mart_script.is_file():
        logger.error("[run-ingestion] MISSING mart_script: %s", mart_script)
        return jsonify({"ok": False, "message": "Không tìm thấy src/marts/export_tenant_mart_from_excel_raw.py", "sync": sync}), 500

    env = {**os.environ, "PYTHONPATH": str(root)}
    _mark_etl_running(company_id, True)
    try:
        job["status"] = "running"
        job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        job["progress"] = {"step": "excel_to_raw", "pct": 30}
        _upsert_job(job)

        # ── Step 1: excel → raw parquet ──
        logger.info("[run-ingestion] STEP 1 start: excel_to_raw  script=%s", script)
        try:
            proc = subprocess.run(
                [sys.executable, str(script), "--company-id", company_id],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                env=env,
            )
        except subprocess.TimeoutExpired:
            logger.error("[run-ingestion] STEP 1 TIMEOUT after 600s")
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            job["progress"] = {"step": "excel_to_raw", "pct": 35}
            _upsert_job(job)
            return jsonify({"ok": False, "job_id": job_id, "message": "excel_to_raw timeout (>600s)", "sync": sync}), 500
        except Exception as exc:
            logger.exception("[run-ingestion] STEP 1 EXCEPTION launching subprocess: %s", exc)
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            _upsert_job(job)
            return jsonify({"ok": False, "job_id": job_id, "message": f"Lỗi khởi động excel_to_raw: {exc}", "traceback": traceback.format_exc()[-3000:], "sync": sync}), 500

        logger.info("[run-ingestion] STEP 1 returncode=%d", proc.returncode)
        if proc.stdout:
            logger.debug("[run-ingestion] STEP 1 STDOUT:\n%s", (proc.stdout or "")[-4000:])
        if proc.stderr:
            logger.warning("[run-ingestion] STEP 1 STDERR:\n%s", (proc.stderr or "")[-4000:])

        payload = {
            "ok": proc.returncode == 0,
            "job_id": job_id,
            "sync": sync,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-6000:],
            "stderr": (proc.stderr or "")[-6000:],
        }
        if proc.returncode != 0:
            stderr_tail = (proc.stderr or "").strip()[-400:]
            step1_msg = (
                f"Excel → raw thất bại (mã {proc.returncode}): {stderr_tail}"
                if stderr_tail
                else f"Excel → raw thất bại (mã {proc.returncode}). Kiểm tra docker logs fiam_api."
            )
            payload["message"] = step1_msg
            logger.error(
                "[run-ingestion] STEP 1 FAILED  rc=%d\n--- STDOUT ---\n%s\n--- STDERR ---\n%s",
                proc.returncode,
                (proc.stdout or "(empty)")[-4000:],
                (proc.stderr or "(empty)")[-4000:],
            )
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            job["progress"] = {"step": "excel_to_raw", "pct": 35}
            job["payload"] = payload
            _upsert_job(job)
            return jsonify(payload), 500

        logger.info("[run-ingestion] STEP 1 OK — proceeding to mart build")

        # Kiểm tra ban_hang.parquet trong tenant raw dir trước khi chạy step 2
        sales_parquet = get_raw_dir(company_id) / "ban_hang.parquet"
        if not sales_parquet.is_file():
            msg = (
                "Cần có dữ liệu bán hàng để tạo mart. "
                "Hãy upload file bán hàng (Ban_hang.xlsx / Hoa_don.xlsx) vào loại «Bán hàng & Doanh thu» rồi chạy lại pipeline."
            )
            logger.warning("[run-ingestion] ban_hang.parquet not found — cannot build mart")
            payload["message"] = msg
            payload["mart"] = {"ok": False, "returncode": -1, "stdout": "", "stderr": msg}
            payload["ok"] = False
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            job["progress"] = {"step": "build_mart", "pct": 40}
            job["payload"] = payload
            _upsert_job(job)
            return jsonify(payload), 422

        # ── Step 2: raw → mart CSV ──
        job["progress"] = {"step": "build_mart", "pct": 70}
        _upsert_job(job)
        logger.info("[run-ingestion] STEP 2 start: build_mart  company_id=%s  script=%s", company_id, mart_script)

        try:
            mart_proc = subprocess.run(
                [sys.executable, str(mart_script), "--company-id", company_id],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                env=env,
            )
        except subprocess.TimeoutExpired:
            logger.error("[run-ingestion] STEP 2 TIMEOUT after 600s")
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            job["progress"] = {"step": "build_mart", "pct": 75}
            _upsert_job(job)
            return jsonify({"ok": False, "job_id": job_id, "message": "build_mart timeout (>600s)", "sync": sync}), 500
        except Exception as exc:
            logger.exception("[run-ingestion] STEP 2 EXCEPTION launching subprocess: %s", exc)
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            _upsert_job(job)
            return jsonify({"ok": False, "job_id": job_id, "message": f"Lỗi khởi động build_mart: {exc}", "traceback": traceback.format_exc()[-3000:], "sync": sync}), 500

        logger.info("[run-ingestion] STEP 2 returncode=%d", mart_proc.returncode)
        if mart_proc.stdout:
            logger.debug("[run-ingestion] STEP 2 STDOUT:\n%s", (mart_proc.stdout or "")[-4000:])
        if mart_proc.stderr:
            logger.warning("[run-ingestion] STEP 2 STDERR:\n%s", (mart_proc.stderr or "")[-4000:])

        payload["mart"] = {
            "ok": mart_proc.returncode == 0,
            "returncode": mart_proc.returncode,
            "stdout": (mart_proc.stdout or "")[-6000:],
            "stderr": (mart_proc.stderr or "")[-6000:],
        }
        payload["ok"] = bool(payload["ok"] and payload["mart"]["ok"])
        if mart_proc.returncode != 0:
            stderr_tail = (mart_proc.stderr or "").strip()[-400:]
            step2_msg = (
                f"Tạo mart thất bại (mã {mart_proc.returncode}): {stderr_tail}"
                if stderr_tail
                else f"Tạo mart thất bại (mã {mart_proc.returncode}). Kiểm tra docker logs fiam_api."
            )
            payload["message"] = step2_msg
            logger.error(
                "[run-ingestion] STEP 2 FAILED  rc=%d\n--- STDOUT ---\n%s\n--- STDERR ---\n%s",
                mart_proc.returncode,
                (mart_proc.stdout or "(empty)")[-4000:],
                (mart_proc.stderr or "(empty)")[-4000:],
            )
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            job["progress"] = {"step": "build_mart", "pct": 75}
            job["payload"] = payload
            _upsert_job(job)
            return jsonify(payload), 500

        logger.info("[run-ingestion] STEP 2 OK — mart built successfully")

        try:
            clear_dashboard_cache()
        except Exception as ex:
            payload["cache_warn"] = str(ex)
            logger.warning("[run-ingestion] clear_dashboard_cache warning: %s", ex)
        try:
            sync_tenant_record_from_disk(company_id)
        except Exception as ex:
            payload["tenant_sync_warn"] = str(ex)
            logger.warning("[run-ingestion] sync_tenant_record warning: %s", ex)

        job["status"] = "success" if payload["ok"] else "failed"
        job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        job["progress"] = {"step": "done", "pct": 100 if payload["ok"] else 90}
        job["payload"] = payload
        _upsert_job(job)
        logger.info("[run-ingestion] DONE  ok=%s  company_id=%s", payload["ok"], company_id)
        return jsonify(payload), (200 if payload["ok"] else 500)

    except Exception as top_exc:
        # Bắt tất cả exception Python không được xử lý ở trên
        tb_str = traceback.format_exc()
        logger.exception("[run-ingestion] UNHANDLED EXCEPTION: %s\n%s", top_exc, tb_str)
        try:
            job["status"] = "failed"
            job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            job["progress"]["step"] = "error"
            _upsert_job(job)
        except Exception:
            pass
        return jsonify({
            "ok": False,
            "job_id": job_id,
            "message": f"Lỗi nội bộ không xác định: {type(top_exc).__name__}: {top_exc}",
            "traceback": tb_str[-3000:],
        }), 500

    finally:
        _mark_etl_running(company_id, False)


@data_bp.route("/jobs", methods=["GET"])
def list_ingestion_jobs():
    user, err = _require_auth()
    if err:
        return err
    company_id = str(user.get("company_id") or "").strip()
    role = str(user.get("role") or "")
    # SuperAdmin thấy tất cả jobs; các role khác chỉ thấy của tenant mình
    filter_cid = None if role == "SuperAdmin" else company_id
    rows = _load_jobs(company_id=filter_cid, limit=100)
    return jsonify({"ok": True, "data": rows})

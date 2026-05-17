"""
Enrichment API — Phase 5 orchestration.

Endpoint: POST /api/data/run-enrichment

Runs the optional Bronze→Silver→Gold→Mart_v2 pipeline for a tenant.
Must be called AFTER /run-ingestion has produced raw/ and mart_v1.

Design decisions:
- Synchronous (no Celery/threading) — caller blocks until all steps finish.
- Non-critical step failures (abort_on_fail=False) are tolerated; downstream
  scripts' own preflight checks handle cascade skipping naturally.
- Lock file per tenant prevents concurrent enrichment runs.
- mart_v1 (dashboard_v1) is never touched — this only produces mart_v2.
"""
import json
import os
import sys
import subprocess
import time
from pathlib import Path

from flask import Blueprint, jsonify, request

from api.dashboard_api import _require_auth
from company_paths import get_company_dir, get_project_root

enrichment_bp = Blueprint("enrichment", __name__, url_prefix="/api/data")

# ─── Timeouts ─────────────────────────────────────────────────────────────────

TIMEOUT_BY_ENGINE: dict[str, int] = {
    "spark": 300,   # JVM startup ~30s + processing; 600s is too generous per script
    "pandas": 120,
}

# ─── DAG definition ───────────────────────────────────────────────────────────
#
# abort_on_fail=True  → step failure stops the enrichment chain immediately.
#                        All remaining steps are marked skipped.
# abort_on_fail=False → step failure is recorded as a soft failure; the chain
#                        continues. Downstream scripts have preflight checks that
#                        will naturally skip if their inputs are missing.

ENRICHMENT_STEPS: list[dict] = [
    # ── Bronze layer ──────────────────────────────────────────────────────────
    {
        "name": "bronze_ban_hang",
        "script": "src/bronze/bronze_ban_hang.py",
        "engine": "spark",
        "abort_on_fail": True,   # silver_sales depends on this; no point continuing
    },
    {
        "name": "bronze_khach_hang",
        "script": "src/bronze/bronze_khach_hang.py",
        "engine": "spark",
        "abort_on_fail": True,   # silver_customers depends on this
    },
    {
        "name": "bronze_thu_tien",
        "script": "src/bronze/bronze_thu_tien.py",
        "engine": "spark",
        "abort_on_fail": False,  # may fail if thu_tien_mat had wrong schema at upload;
                                 # silver_payments will skip at its own preflight
    },
    # ── Silver layer ──────────────────────────────────────────────────────────
    {
        "name": "silver_customers",
        "script": "src/silver/silver_customers.py",
        "engine": "spark",
        "abort_on_fail": True,   # silver_sales, grid, base all require this
    },
    {
        "name": "silver_sales",
        "script": "src/silver/silver_sales.py",
        "engine": "spark",
        "abort_on_fail": True,   # silver_customer_monthly_base requires this
    },
    {
        "name": "silver_payments",
        "script": "src/silver/silver_payments.py",
        "engine": "spark",
        "abort_on_fail": False,  # silver_base can still run; preflight will note missing
    },
    {
        "name": "silver_customer_month_grid",
        "script": "src/silver/silver_customer_month_grid.py",
        "engine": "spark",
        "abort_on_fail": False,  # silver_base preflight will catch if this is missing
    },
    {
        "name": "silver_customer_monthly_base",
        "script": "src/silver/silver_customer_monthly_base.py",
        "engine": "spark",
        "abort_on_fail": True,   # all three gold scripts require this
    },
    # ── Gold layer ────────────────────────────────────────────────────────────
    {
        "name": "gold_customer_features_v1",
        "script": "src/gold/gold_customer_features_v1.py",
        "engine": "spark",
        "abort_on_fail": True,
    },
    {
        "name": "gold_customer_features_v2",
        "script": "src/gold/gold_customer_features_v2.py",
        "engine": "spark",
        "abort_on_fail": True,
    },
    {
        "name": "gold_customer_features_v3",
        "script": "src/gold/gold_customer_features_v3.py",
        "engine": "spark",
        "abort_on_fail": True,
    },
    # ── Gold aging (separate chain — bronze_cong_no has no upload path yet) ──
    {
        "name": "gold_aging_features",
        "script": "src/gold/gold_aging_features.py",
        "engine": "pandas",
        "abort_on_fail": False,  # expected to skip if bronze_cong_no is missing
    },
    # ── Mart v2 ───────────────────────────────────────────────────────────────
    {
        "name": "build_hybrid_risk_score",
        "script": "src/marts/build_hybrid_risk_score.py",
        "engine": "pandas",
        "abort_on_fail": False,  # expected to skip if gold_v3 or aging missing
    },
]

# ─── Lock helpers ─────────────────────────────────────────────────────────────

# Tổng timeout tất cả steps: 12 spark × 300s + 2 pandas × 120s = 3840s (~64 min).
# Đặt MAX_LOCK_AGE_SECONDS = 5400 (90 min) để có biên an toàn.
# Nếu lock cũ hơn ngưỡng này → process chủ đã chết (SIGKILL/OOM) → tự giải phóng.
MAX_LOCK_AGE_SECONDS = 5400


def _lock_path(company_id: str) -> Path:
    return get_company_dir(company_id) / "enrichment.lock"


def _read_lock_meta(company_id: str) -> dict:
    """Đọc metadata từ lock file (PID, started_at). Trả {} nếu không đọc được."""
    try:
        raw = _lock_path(company_id).read_text(encoding="utf-8")
        return json.loads(raw)
    except Exception:
        return {}


def _try_create_lock(p: Path) -> bool:
    """Tạo lock file theo kiểu atomic (O_EXCL).
    Sau khi tạo thành công, ghi metadata PID + started_at vào nội dung.
    Trả True nếu acquire được, False nếu file đã tồn tại.
    """
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.open("x").close()   # O_EXCL: raises FileExistsError nếu đã có
        # Ghi metadata — best-effort, không ảnh hưởng mutual exclusion
        try:
            p.write_text(
                json.dumps({
                    "pid":        os.getpid(),
                    "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                }),
                encoding="utf-8",
            )
        except Exception:
            pass
        return True
    except FileExistsError:
        return False
    except Exception:
        return False


def _acquire_lock(company_id: str) -> bool:
    """Acquire enrichment lock cho tenant. Trả True nếu thành công, False nếu bận.

    Nếu lock file tồn tại nhưng cũ hơn MAX_LOCK_AGE_SECONDS (process chủ đã chết
    do SIGKILL/OOM/Docker restart), tự động giải phóng và thử acquire lại 1 lần.
    """
    p = _lock_path(company_id)
    if _try_create_lock(p):
        return True

    # Lock đã tồn tại — kiểm tra có phải stale không
    try:
        age_s = time.time() - p.stat().st_mtime
        if age_s > MAX_LOCK_AGE_SECONDS:
            meta = _read_lock_meta(company_id)
            print(
                f"[enrichment] Stale lock detected for {company_id} "
                f"(age={age_s:.0f}s, pid={meta.get('pid')}, "
                f"started_at={meta.get('started_at')}). Auto-releasing.",
                flush=True,
            )
            p.unlink(missing_ok=True)
            return _try_create_lock(p)   # một lần retry — nếu thua thì thật sự bận
    except Exception:
        pass
    return False


def _release_lock(company_id: str) -> None:
    try:
        _lock_path(company_id).unlink(missing_ok=True)
    except Exception:
        pass


def _get_lock_status(company_id: str) -> dict:
    """Trả thông tin lock hiện tại cho endpoint /lock-status."""
    p = _lock_path(company_id)
    if not p.exists():
        return {"locked": False}
    try:
        age_s = round(time.time() - p.stat().st_mtime, 1)
        meta  = _read_lock_meta(company_id)
        return {
            "locked":     True,
            "age_s":      age_s,
            "is_stale":   age_s > MAX_LOCK_AGE_SECONDS,
            "pid":        meta.get("pid"),
            "started_at": meta.get("started_at"),
        }
    except Exception:
        return {"locked": True, "age_s": None, "is_stale": False}


# ─── Step runner ──────────────────────────────────────────────────────────────

def _extract_skip_reason(stderr: str) -> str:
    """Return the first ERROR: line from stderr, or a generic fallback."""
    for line in (stderr or "").splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("ERROR:"):
            return stripped
    non_empty = [l.strip() for l in (stderr or "").splitlines() if l.strip()]
    return non_empty[0] if non_empty else "Prerequisite chưa sẵn sàng"


def _run_one_step(step: dict, company_id: str, root: Path, env: dict) -> dict:
    """Run a single enrichment step as a subprocess.

    Result keys:
        name, ok, skipped, skip_reason, returncode, duration_s,
        stdout_tail, stderr_tail
    """
    name = step["name"]
    script = root / step["script"]
    timeout = TIMEOUT_BY_ENGINE.get(step["engine"], 300)

    result: dict = {
        "name": name,
        "ok": False,
        "skipped": False,
        "skip_reason": None,
        "returncode": None,
        "duration_s": 0.0,
        "stdout_tail": "",
        "stderr_tail": "",
    }

    if not script.is_file():
        result["skipped"] = True
        result["skip_reason"] = f"Script không tồn tại: {step['script']}"
        return result

    t0 = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--company-id", company_id],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
        result["returncode"] = proc.returncode
        result["ok"] = proc.returncode == 0
        result["stdout_tail"] = (proc.stdout or "")[-2000:]
        result["stderr_tail"] = (proc.stderr or "")[-2000:]
    except subprocess.TimeoutExpired:
        result["returncode"] = -9
        result["stderr_tail"] = f"TIMEOUT: step exceeded {timeout}s limit"
    except Exception as exc:
        result["returncode"] = -1
        result["stderr_tail"] = f"Exception launching subprocess: {exc}"

    result["duration_s"] = round(time.time() - t0, 1)
    return result


# ─── Admin / diagnostic endpoints ────────────────────────────────────────────

@enrichment_bp.route("/lock-status", methods=["GET"])
def lock_status():
    """GET /api/data/lock-status

    Trả trạng thái enrichment lock cho tenant hiện tại.
    Hữu ích khi dashboard hiện 409 mà không rõ pipeline còn chạy không.
    """
    user, err = _require_auth()
    if err:
        return err

    company_id = str(user.get("company_id") or "").strip()
    role = str(user.get("role") or "").strip()
    if role == "SuperAdmin":
        q_cid = (request.args.get("company_id") or "").strip()
        if q_cid:
            company_id = q_cid
    if not company_id:
        return jsonify({"ok": False, "message": "Không xác định công ty"}), 403

    status = _get_lock_status(company_id)
    return jsonify({"ok": True, "company_id": company_id, "lock": status}), 200


@enrichment_bp.route("/force-release-lock", methods=["POST"])
def force_release_lock():
    """POST /api/data/force-release-lock

    Giải phóng enrichment lock bị kẹt (orphaned sau SIGKILL / Docker restart).
    Chỉ CompanyAdmin và SuperAdmin mới được dùng.

    Không cần body. Trả {ok, was_locked, lock_meta} để audit.
    """
    user, err = _require_auth()
    if err:
        return err

    role = str(user.get("role") or "").strip()
    if role not in ("CompanyAdmin", "SuperAdmin"):
        return jsonify({
            "ok": False,
            "message": "Chỉ quản trị công ty mới được giải phóng lock.",
        }), 403

    company_id = str(user.get("company_id") or "").strip()
    if role == "SuperAdmin":
        q_cid = (request.args.get("company_id") or "").strip()
        if q_cid:
            company_id = q_cid
    if not company_id:
        return jsonify({"ok": False, "message": "Không xác định công ty"}), 403

    p = _lock_path(company_id)
    was_locked = p.exists()
    lock_meta  = _read_lock_meta(company_id) if was_locked else {}
    _release_lock(company_id)

    return jsonify({
        "ok":        True,
        "company_id": company_id,
        "was_locked": was_locked,
        "lock_meta":  lock_meta,
        "message":    "Lock đã được giải phóng." if was_locked else "Không có lock nào để giải phóng.",
    }), 200


# ─── Enrichment endpoint ──────────────────────────────────────────────────────

@enrichment_bp.route("/run-enrichment", methods=["POST"])
def run_enrichment():
    """
    POST /api/data/run-enrichment

    Runs Bronze→Silver→Gold→Mart_v2 enrichment for the authenticated tenant.

    Prerequisites:
    - /run-ingestion must have succeeded (raw/ and mart_v1 must exist).
    - CompanyAdmin or SuperAdmin role required.

    Returns 409 if enrichment is already running for this company.
    Returns 207 if enrichment aborted after a critical step failure.
    Returns 200 if enrichment completed (fully ok or with expected skips).
    """
    user, err = _require_auth()
    if err:
        return err

    role = str(user.get("role") or "").strip()
    if role not in ("CompanyAdmin", "SuperAdmin"):
        return jsonify({
            "ok": False,
            "message": "Chỉ quản trị công ty mới chạy enrichment pipeline",
        }), 403

    company_id = str(user.get("company_id") or "").strip()
    if role == "SuperAdmin":
        q_cid = (
            request.args.get("company_id") or request.args.get("companyId") or ""
        ).strip()
        if q_cid:
            company_id = q_cid
    if not company_id:
        return jsonify({"ok": False, "message": "Không xác định công ty"}), 403

    # ── Lock: reject concurrent runs for the same tenant ──────────────────────
    if not _acquire_lock(company_id):
        return jsonify({
            "ok": False,
            "message": (
                f"Enrichment đang chạy cho company {company_id}. "
                "Vui lòng chờ job hiện tại hoàn thành."
            ),
            "company_id": company_id,
        }), 409

    root = get_project_root()
    env = {**os.environ, "PYTHONPATH": str(root)}
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    t_start = time.time()

    steps_results: list[dict] = []
    aborted = False
    abort_reason: str | None = None

    try:
        for step in ENRICHMENT_STEPS:
            # ── Once aborted: append placeholder, skip execution ───────────────
            if aborted:
                steps_results.append({
                    "name": step["name"],
                    "ok": False,
                    "skipped": True,
                    "skip_reason": f"Aborted — upstream step failed: {abort_reason}",
                    "returncode": None,
                    "duration_s": 0.0,
                    "stdout_tail": "",
                    "stderr_tail": "",
                })
                continue

            step_result = _run_one_step(step, company_id, root, env)
            steps_results.append(step_result)

            if not step_result["ok"] and not step_result["skipped"]:
                if step["abort_on_fail"]:
                    aborted = True
                    abort_reason = (
                        f"{step['name']} "
                        f"(returncode={step_result['returncode']})"
                    )
                # abort_on_fail=False: soft failure — chain continues;
                # downstream scripts' preflights will skip naturally

    finally:
        _release_lock(company_id)

    finished_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    total_duration_s = round(time.time() - t_start, 1)

    # dashboard_v2 is available only when the mart step succeeded
    mart_result = next(
        (r for r in steps_results if r["name"] == "build_hybrid_risk_score"),
        None,
    )
    dashboard_v2_available = bool(mart_result and mart_result["ok"])

    # overall ok: not aborted AND every non-skipped step succeeded
    overall_ok = not aborted and all(
        r["ok"] or r["skipped"] for r in steps_results
    )

    n_ok = sum(1 for r in steps_results if r["ok"])
    n_skipped = sum(1 for r in steps_results if r["skipped"])
    n_failed = sum(1 for r in steps_results if not r["ok"] and not r["skipped"])

    payload = {
        "ok": overall_ok,
        "company_id": company_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "total_duration_s": total_duration_s,
        "dashboard_v2_available": dashboard_v2_available,
        "aborted": aborted,
        "abort_reason": abort_reason,
        "summary": {
            "total": len(steps_results),
            "ok": n_ok,
            "skipped": n_skipped,
            "failed": n_failed,
        },
        "steps": steps_results,
    }

    # 200 = completed (ok or expected skips only)
    # 207 = aborted after a critical failure (partial result)
    http_status = 200 if overall_ok else 207
    return jsonify(payload), http_status

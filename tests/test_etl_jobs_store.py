import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from api import upload_api


def test_jobs_store_roundtrip(tmp_path):
    jobs_file = tmp_path / "etl_jobs.json"
    os.environ["ETL_JOBS_FILE"] = str(jobs_file)

    job = {
        "job_id": "etl_1",
        "company_id": "C1",
        "idempotency_key": "C1:B1",
        "status": "queued",
    }
    upload_api._upsert_job(job)

    rows = upload_api._load_jobs()
    assert len(rows) == 1
    assert rows[0]["job_id"] == "etl_1"
    assert upload_api._find_active_job_by_key("C1:B1") is not None


def test_upsert_replaces_existing_job(tmp_path):
    jobs_file = tmp_path / "etl_jobs.json"
    os.environ["ETL_JOBS_FILE"] = str(jobs_file)

    upload_api._upsert_job(
        {"job_id": "etl_same", "company_id": "C1", "idempotency_key": "C1:B1", "status": "queued"}
    )
    upload_api._upsert_job(
        {"job_id": "etl_same", "company_id": "C1", "idempotency_key": "C1:B1", "status": "running"}
    )

    rows = upload_api._load_jobs()
    assert len(rows) == 1
    assert rows[0]["status"] == "running"
    assert Path(os.environ["ETL_JOBS_FILE"]).exists()

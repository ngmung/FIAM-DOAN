import os
from pathlib import Path
import mysql.connector
from dotenv import load_dotenv


def load_env() -> dict:
    app_env_path = Path(__file__).resolve().parent.parent / ".env"
    root_env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    load_dotenv(root_env_path, override=False)
    load_dotenv(app_env_path, override=False)
    return dict(os.environ)


ENV = load_env()


def get_db_connection():
    return mysql.connector.connect(
        host=get_required_env("DB_HOST"),
        user=get_required_env("DB_USER"),
        password=get_required_env("DB_PASSWORD"),
        database=get_required_env("DB_NAME"),
        port=int(get_env("DB_PORT", "3306")),
    )


def get_env(key, default=None):
    return os.getenv(key, ENV.get(key, default))


def get_required_env(key: str) -> str:
    val = str(get_env(key, "")).strip()
    if not val:
        raise RuntimeError(f"Missing required environment variable: {key}")
    return val


def validate_required_env(keys: list[str]) -> tuple[bool, list[str]]:
    missing = [k for k in keys if not str(get_env(k, "")).strip()]
    return (len(missing) == 0, missing)


def get_company_tax_code(company_id: str | None) -> str | None:
    """Mã số thuế (cột tax) để map workspace disk khi company_id chưa có trong COMPANY_FOLDER_MAP."""
    cid = str(company_id or "").strip()
    if not cid:
        return None
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT tax FROM companies WHERE id = %s LIMIT 1", (cid,))
        row = cur.fetchone()
        if not row:
            return None
        t = row.get("tax")
        s = str(t).strip() if t is not None else ""
        return s or None
    except Exception:
        return None
    finally:
        if conn:
            conn.close()
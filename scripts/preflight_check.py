import socket
import sys

from app.services.db_service import get_db_connection, get_env, validate_required_env


def _check_smtp(host: str, port: int) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=5):
            return True, f"SMTP reachable: {host}:{port}"
    except Exception as ex:
        return False, f"SMTP unreachable: {host}:{port} ({ex})"


def _check_db() -> tuple[bool, str]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchone()
        return True, "DB connection ok"
    except Exception as ex:
        return False, f"DB connection failed ({ex})"
    finally:
        if conn:
            conn.close()


def main() -> int:
    required = [
        "DB_HOST",
        "DB_USER",
        "DB_PASSWORD",
        "DB_NAME",
        "JWT_SECRET",
        "SESSION_SECRET",
        "SMTP_HOST",
        "SMTP_USER",
        "SMTP_PASSWORD",
    ]
    ok, missing = validate_required_env(required)
    if not ok:
        print(f"[FAIL] Missing env: {', '.join(missing)}")
        return 1

    db_ok, db_msg = _check_db()
    print(f"[{'OK' if db_ok else 'FAIL'}] {db_msg}")
    if not db_ok:
        return 1

    smtp_host = str(get_env("SMTP_HOST", "")).strip()
    smtp_port = int(get_env("SMTP_PORT", "587"))
    smtp_ok, smtp_msg = _check_smtp(smtp_host, smtp_port)
    print(f"[{'OK' if smtp_ok else 'FAIL'}] {smtp_msg}")
    if not smtp_ok:
        return 1

    print("[OK] Preflight checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

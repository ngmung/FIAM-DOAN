from api.auth_api import app
from services.db_service import get_env, validate_required_env
from services.invitation_service import ensure_invitations_table


def _boot_check() -> None:
    required_keys = [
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
    ok, missing = validate_required_env(required_keys)
    if not ok:
        raise RuntimeError(f"Missing required env vars: {', '.join(missing)}")


def _runtime_guard() -> None:
    env_name = str(get_env("FIAM_ENV", "development")).strip().lower()
    debug = str(get_env("API_DEBUG", "false")).lower() in ("1", "true", "yes")
    if env_name in ("prod", "production") and debug:
        raise RuntimeError("API_DEBUG must be false in production")


def _run_migrations() -> None:
    """Ensure all required tables exist. Idempotent — safe to run every startup."""
    try:
        ensure_invitations_table()
        print("[FIAM boot] DB migrations OK (invitations table ready)", flush=True)
    except Exception as exc:
        # Non-fatal: log and continue — the table will auto-create on first request
        print(f"[FIAM boot] Migration warning (will retry on first use): {exc}", flush=True)


_boot_check()
_runtime_guard()
_run_migrations()


if __name__ == "__main__":
    host = str(get_env("API_HOST", "0.0.0.0"))
    port = int(get_env("API_PORT", "5000"))
    debug = str(get_env("API_DEBUG", "false")).lower() in ("1", "true", "yes")
    app.run(host=host, port=port, debug=debug)

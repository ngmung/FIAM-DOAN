import argparse
from typing import Any

import requests

from app.services.db_service import get_env


def _get_json(url: str, headers: dict[str, str] | None = None) -> tuple[bool, dict[str, Any] | str]:
    try:
        resp = requests.get(url, headers=headers or {}, timeout=10)
        if resp.status_code >= 400:
            return False, f"HTTP {resp.status_code}: {resp.text[:300]}"
        return True, resp.json()
    except Exception as ex:
        return False, str(ex)


def _post_json(url: str, payload: dict[str, Any]) -> tuple[bool, dict[str, Any] | str]:
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.status_code >= 400:
            return False, f"HTTP {resp.status_code}: {resp.text[:300]}"
        return True, resp.json()
    except Exception as ex:
        return False, str(ex)


def _require_env(key: str) -> str:
    val = str(get_env(key, "")).strip()
    if not val:
        raise RuntimeError(f"Missing required env for smoke check: {key}")
    return val


def _strict_checks(api_base: str, token: str, login_data: dict[str, Any]) -> tuple[bool, str]:
    headers = {"Authorization": f"Bearer {token}"}

    ok, me_data = _get_json(f"{api_base}/me", headers=headers)
    if not ok:
        return False, f"/api/me failed: {me_data}"

    role = str((login_data.get("user") or {}).get("role") or "").strip()
    if role in ("SuperAdmin", "CompanyAdmin"):
        ok, inv_data = _get_json(f"{api_base}/invitations", headers=headers)
        if not ok:
            return False, f"/api/invitations failed for role {role}: {inv_data}"
        # Ensure payload shape is sane
        if not isinstance(inv_data, dict) or "ok" not in inv_data:
            return False, "/api/invitations returned unexpected payload"

    return True, "strict checks passed"


def main() -> int:
    parser = argparse.ArgumentParser(description="FIAM post-deploy smoke checks")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Run additional authenticated business checks",
    )
    args = parser.parse_args()

    base_url = str(get_env("SMOKE_BASE_URL", "http://localhost")).rstrip("/")
    api_base = f"{base_url}/api"

    # 1) Health and readiness
    ok, data = _get_json(f"{base_url}/healthz")
    print(f"[{'OK' if ok else 'FAIL'}] healthz: {data}")
    if not ok:
        return 1

    ok, data = _get_json(f"{base_url}/readyz")
    print(f"[{'OK' if ok else 'FAIL'}] readyz: {data}")
    if not ok:
        return 1

    # 2) Login
    username = _require_env("SMOKE_USERNAME")
    password = _require_env("SMOKE_PASSWORD")
    ok, login_data = _post_json(
        f"{api_base}/login",
        {"username": username, "password": password},
    )
    print(f"[{'OK' if ok else 'FAIL'}] login")
    if not ok:
        print(login_data)
        return 1

    token = str((login_data or {}).get("token") or "").strip() if isinstance(login_data, dict) else ""
    if not token:
        print("[FAIL] login returned no token")
        return 1

    # 3) Jobs endpoint
    ok, jobs_data = _get_json(
        f"{api_base}/data/jobs",
        headers={"Authorization": f"Bearer {token}"},
    )
    print(f"[{'OK' if ok else 'FAIL'}] /api/data/jobs")
    if not ok:
        print(jobs_data)
        return 1

    if args.strict:
        ok, msg = _strict_checks(api_base, token, login_data if isinstance(login_data, dict) else {})
        print(f"[{'OK' if ok else 'FAIL'}] strict checks")
        if not ok:
            print(msg)
            return 1

    print("[OK] Post-deploy smoke checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

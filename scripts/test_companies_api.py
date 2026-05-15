"""
scripts/test_companies_api.py
Test các endpoint quản lý công ty khách hàng (multi-company module).

Cách dùng:
  # Local (Flask đang chạy ở cổng 5000):
  cd DOAN
  python scripts/test_companies_api.py

  # Hoặc chỉ định base URL và credentials:
  BASE_URL=http://localhost:5000 USERNAME=admin_pb PASSWORD=123456 python scripts/test_companies_api.py

Endpoints được test:
  GET  /api/companies                         — liệt kê công ty
  POST /api/companies                         — tạo công ty mới
  GET  /api/companies/<id>/members            — xem thành viên
  POST /api/companies/<id>/members            — thêm thành viên
  DELETE /api/companies/<id>/members/<uid>    — gỡ thành viên
"""

import os
import sys
import json
import time
import urllib.request
import urllib.error
import urllib.parse

BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000").rstrip("/")
USERNAME = os.environ.get("USERNAME", "admin_pb")
PASSWORD = os.environ.get("PASSWORD", "123456")

PASS = "\033[32m✓\033[0m"
FAIL = "\033[31m✗\033[0m"
WARN = "\033[33m⚠\033[0m"


# ─── helpers ─────────────────────────────────────────────────────────────────

def _request(method: str, path: str, body=None, token: str | None = None) -> tuple[int, dict]:
    url = BASE_URL + path
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, {"ok": False, "message": str(e)}
    except urllib.error.URLError as e:
        print(f"\n[ERROR] Không kết nối được {BASE_URL}: {e.reason}")
        print("  Hãy chắc chắn Flask đang chạy (python app/api/auth_api.py)")
        sys.exit(1)


def login(username: str, password: str) -> str | None:
    status, data = _request("POST", "/api/auth/login", {"username": username, "password": password})
    if status == 200 and data.get("ok"):
        return data.get("token") or data.get("access_token")
    print(f"{FAIL} Đăng nhập thất bại ({status}): {data.get('message', data)}")
    return None


def check(label: str, condition: bool, detail: str = ""):
    icon = PASS if condition else FAIL
    suffix = f"  [{detail}]" if detail else ""
    print(f"  {icon} {label}{suffix}")
    return condition


# ─── main test flow ───────────────────────────────────────────────────────────

def main():
    print("=" * 65)
    print("FIAM — Test: Quản lý công ty khách hàng")
    print(f"Server : {BASE_URL}")
    print(f"User   : {USERNAME}")
    print("=" * 65)

    # ── Đăng nhập ────────────────────────────────────────────────
    print(f"\n[1/5] Đăng nhập {USERNAME!r}...")
    token = login(USERNAME, PASSWORD)
    if not token:
        sys.exit(1)
    print(f"  {PASS} Token nhận được: {token[:20]}...")

    # ── GET /api/companies ────────────────────────────────────────
    print("\n[2/5] GET /api/companies — liệt kê công ty hiện có")
    status, data = _request("GET", "/api/companies", token=token)
    ok_list = check("Status 200", status == 200, f"HTTP {status}")
    check("ok = true", data.get("ok") is True, str(data.get("ok")))
    companies_before: list = data.get("companies", [])
    check(f"Trả về danh sách ({len(companies_before)} công ty)", isinstance(companies_before, list))

    # ── POST /api/companies ───────────────────────────────────────
    ts = int(time.time())
    new_id_hint = f"TEST{ts}"
    print(f"\n[3/5] POST /api/companies — tạo công ty mới (ts={ts})")
    payload = {
        "name":     f"Công ty Test {ts}",
        "tax":      f"TAX{ts}",
        "city":     "Hà Nội",
        "industry": "Phần mềm",
        "phone":    "0900000000",
        "email":    f"test{ts}@example.com",
    }
    status, data = _request("POST", "/api/companies", body=payload, token=token)
    ok_create = check("Status 200 hoặc 201", status in (200, 201), f"HTTP {status}")
    check("ok = true", data.get("ok") is True, str(data.get("message", "")))
    created_id: str | None = data.get("company_id")
    check(f"company_id trả về ({created_id})", bool(created_id))

    if not created_id:
        print(f"  {WARN} Không có company_id — bỏ qua các bước members.")
        _summary(ok_list, ok_create, False, False, False)
        return

    # ── GET /api/companies/<id>/members ───────────────────────────
    print(f"\n[4/5] GET /api/companies/{created_id}/members — xem thành viên")
    status, data = _request("GET", f"/api/companies/{created_id}/members", token=token)
    ok_members = check("Status 200", status == 200, f"HTTP {status}")
    check("ok = true", data.get("ok") is True)
    members: list = data.get("members", [])
    check(f"Creator đã có trong danh sách ({len(members)} thành viên)", len(members) >= 1)
    if members:
        print(f"       Thành viên: {[m.get('username') for m in members]}")

    # ── POST + DELETE /api/companies/<id>/members ─────────────────
    print(f"\n[5/5] Thêm & gỡ thành viên (cần user_id hợp lệ trong DB)")
    # Tìm user id của chính mình từ /api/me để test thêm (sẽ conflict -> ok msg)
    _, me_data = _request("GET", "/api/me", token=token)
    my_user_id: int | None = me_data.get("user", {}).get("id") or me_data.get("id")

    ok_add = ok_remove = False
    if my_user_id:
        status, data = _request(
            "POST",
            f"/api/companies/{created_id}/members",
            body={"user_id": my_user_id},
            token=token,
        )
        # Creator đã là thành viên → có thể 400 "đã là thành viên" hoặc 200
        ok_add = check(
            "POST /members (creator already member → 200 or 400 ok)",
            status in (200, 400),
            f"HTTP {status}: {data.get('message', '')}",
        )

        # Thử gỡ chính mình: CompanyAdmin tự gỡ bị từ chối → 403
        status, data = _request(
            "DELETE",
            f"/api/companies/{created_id}/members/{my_user_id}",
            token=token,
        )
        ok_remove = check(
            "DELETE /members/self → 403 (không tự gỡ mình)",
            status == 403,
            f"HTTP {status}: {data.get('message', '')}",
        )
    else:
        print(f"  {WARN} Không lấy được user_id từ /api/me — bỏ qua add/remove.")

    # ── Kết quả tổng ─────────────────────────────────────────────
    _summary(ok_list, ok_create, ok_members, ok_add, ok_remove)


def _summary(ok_list, ok_create, ok_members, ok_add, ok_remove):
    results = [ok_list, ok_create, ok_members, ok_add, ok_remove]
    passed = sum(1 for r in results if r)
    total = len(results)
    print("\n" + "=" * 65)
    print(f"Kết quả: {passed}/{total} nhóm test thành công")
    if passed == total:
        print(f"{PASS} Tất cả endpoint hoạt động đúng.")
    else:
        print(f"{WARN} Một số endpoint cần kiểm tra thêm (xem chi tiết ở trên).")
    print("=" * 65)


if __name__ == "__main__":
    main()

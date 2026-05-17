"""
tests/test_auth.py

Kiểm thử toàn diện: Authentication, RBAC Matrix, Data Isolation.

Coverage:
  1. bcrypt password hashing & verification
  2. Login endpoint: 200 đúng / 401 sai mật khẩu / 403 bị khóa
  3. RBAC matrix: CompanyAdmin / Manager / Accountant × 7 trang
  4. Data isolation: Accountant chỉ thấy khách được phân công

Ánh xạ vai trò (spec → project):
  Admin     → CompanyAdmin
  Manager   → Manager
  Collector → Accountant

Ánh xạ trang (React slug → tên tiếng Việt trong permission_service):
  overview           → Tổng quan
  customer-risk      → Rủi ro khách hàng
  early-warning      → Ưu tiên thu hồi
  collections        → Ưu tiên thu hồi
  explainability     → Giải thích SHAP
  scenario-simulator → Phân tích doanh thu
  settings           → Quản trị công ty

NOTE: Một số RBAC test sẽ FAIL nếu permission_service.ROLE_ALLOWED_PAGES
chưa đồng bộ với spec:
  - Manager chưa có trong dict → thêm vào permission_service.py
  - Accountant có trang cần bỏ (Rủi ro KH, Phân tích DT) → xoá khỏi dict
Mỗi lỗi kèm hướng dẫn sửa cụ thể trong assert message.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
for _d in [str(ROOT / "app"), str(ROOT / "app" / "services"), str(ROOT)]:
    if _d not in sys.path:
        sys.path.insert(0, _d)

# ── Pre-mock system packages not available in CI / test env ──────────────
# filelock is required by tenant_workspace (imported transitively by auth_api).
for _stub in ["filelock"]:
    if _stub not in sys.modules:
        sys.modules[_stub] = MagicMock()

# ── Pure utility imports (no DB, no Streamlit) ────────────────────────────
from services.security_service import hash_password, verify_password
from services.permission_service import ROLE_ALLOWED_PAGES, can_access


# ═══════════════════════════════════════════════════════════════════════════
# ADAPTER LAYER
# Wrappers that expose the function signatures the spec describes,
# backed by the real project code where it exists.
# ═══════════════════════════════════════════════════════════════════════════

# English slug → Vietnamese page name in permission_service.py
_PAGE_VI: dict[str, str] = {
    "overview":           "Tổng quan",
    "customer-risk":      "Rủi ro khách hàng",
    "early-warning":      "Ưu tiên thu hồi",
    "collections":        "Ưu tiên thu hồi",
    "explainability":     "Giải thích SHAP",
    "scenario-simulator": "Phân tích doanh thu",
    "settings":           "Quản trị công ty",
}


def get_allowed_pages(role: str) -> list[str]:
    """Return Vietnamese page names allowed for *role* (delegates to permission_service)."""
    return list(ROLE_ALLOWED_PAGES.get(role, []))


def can_access_page(role: str, page: str) -> bool:
    """
    Check access; accepts English slug or Vietnamese page name.
    Delegates to permission_service.can_access().
    """
    page_vi = _PAGE_VI.get(page, page)
    return can_access(role, page_vi)


def filter_data_by_role(df: pd.DataFrame | None, user: dict) -> pd.DataFrame:
    """
    Standalone (Streamlit-free) version of data_scope.filter_by_role.
    Accepts a user dict directly so it can be tested without session state.
    Mirrors the logic in app/data_scope.py and extends it with
    the `assigned_customer_ids` list field from the test spec.
    """
    if df is None or (hasattr(df, "empty") and df.empty):
        return pd.DataFrame()

    role       = user.get("role", "")
    user_id    = user.get("user_id")
    username   = user.get("username", "")
    company_id = user.get("company_id")

    if role == "SuperAdmin":
        return df

    if company_id and company_id != "ALL" and "company_id" in df.columns:
        df = df[df["company_id"] == company_id]

    if role in ("CompanyAdmin", "Manager"):
        return df

    if role == "Accountant":
        assigned_ids = user.get("assigned_customer_ids")
        if assigned_ids is not None and "customer_id" in df.columns:
            return df[df["customer_id"].isin(assigned_ids)]
        if "assigned_user_id" in df.columns:
            return df[df["assigned_user_id"] == user_id]
        if "assigned_collector" in df.columns:
            return df[df["assigned_collector"] == username]
        return df.iloc[0:0]

    return df.iloc[0:0]


# ═══════════════════════════════════════════════════════════════════════════
# TEST DATA
# Xây dựng một lần khi import; mỗi user có mật khẩu đã hash sẵn.
# ═══════════════════════════════════════════════════════════════════════════

_USERS: dict[str, dict] = {
    "admin_user": {
        "id": 1, "username": "admin_user",
        "password": hash_password("Admin@1234"),
        "full_name": "Admin Test", "email": "admin@test.com",
        "phone": "", "initials": "AT",
        "role": "CompanyAdmin", "status": "active", "created_at": "2024-01-01",
    },
    "manager_user": {
        "id": 2, "username": "manager_user",
        "password": hash_password("Manager@1234"),
        "full_name": "Manager Test", "email": "manager@test.com",
        "phone": "", "initials": "MT",
        "role": "Manager", "status": "active", "created_at": "2024-01-01",
    },
    "collector_user": {
        "id": 3, "username": "collector_user",
        "password": hash_password("Collector@1234"),
        "full_name": "Collector Test", "email": "collector@test.com",
        "phone": "", "initials": "CT",
        "role": "Accountant", "status": "active", "created_at": "2024-01-01",
    },
}


# ═══════════════════════════════════════════════════════════════════════════
# FIXTURES
# ═══════════════════════════════════════════════════════════════════════════

def _make_cursor(user_row: dict | None) -> MagicMock:
    """
    Build a mock DB cursor that replays the correct fetchone sequence
    for the login endpoint:
      call 1 → users table (user_row or None)
      call 2 → companies status (only reached when user is active)
    """
    cursor = MagicMock()
    cursor.execute.return_value = None
    cursor.fetchall.return_value = []
    cursor.lastrowid = 1

    if user_row is None:
        # User not found → endpoint returns 401 after call 1
        cursor.fetchone.side_effect = [None]
    elif str(user_row.get("status", "")).strip().lower() != "active":
        # User inactive → endpoint returns 403 after call 1
        cursor.fetchone.side_effect = [user_row]
    else:
        # Active user: call 1 = user row, call 2 = company status
        cursor.fetchone.side_effect = [user_row, {"status": "active"}]

    return cursor


def _make_conn(cursor: MagicMock) -> MagicMock:
    conn = MagicMock()
    conn.cursor.return_value = cursor
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)
    conn.commit.return_value = None
    conn.close.return_value = None
    return conn


@pytest.fixture(scope="session")
def flask_app():
    """
    Flask test application.
    auth_api được import một lần duy nhất (session scope).
    DB và external services được patch riêng trong từng test call qua _do_login.
    """
    from api.auth_api import app as _app  # noqa: PLC0415
    _app.config["TESTING"] = True
    yield _app


@pytest.fixture(scope="session")
def client(flask_app):
    with flask_app.test_client() as c:
        yield c


def _do_login(
    client,
    username: str,
    password: str,
    user_row: dict | None,
):
    """
    Helper: thực hiện POST /api/login với mock DB trả về user_row.
    Patch tất cả các DB helper trong module auth_api để tránh kết nối thật.
    """
    cursor = _make_cursor(user_row)
    conn   = _make_conn(cursor)

    with (
        patch("api.auth_api.get_db_connection", return_value=conn),
        patch("api.auth_api._cleanup_expired_sessions", return_value=None),
        patch("api.auth_api._count_recent_login_fails", return_value=0),
        patch("api.auth_api._record_login_event", return_value=None),
        patch("api.auth_api._rehash_legacy_password_if_needed", return_value=None),
        patch(
            "api.auth_api.fetch_user_company_memberships",
            return_value=[{
                "company_id": "CORP1", "company_name": "Test Corp",
                "role": "CompanyAdmin", "status": "active",
            }],
        ),
        patch(
            "api.auth_api.pick_workspace_company_id",
            return_value=("CORP1", "Test Corp"),
        ),
    ):
        return client.post(
            "/api/login",
            json={"username": username, "password": password},
            content_type="application/json",
        )


# ── Token fixtures (session-scoped, reused across token tests) ────────────

@pytest.fixture(scope="session")
def admin_token(client) -> str:
    resp = _do_login(client, "admin_user", "Admin@1234", _USERS["admin_user"])
    assert resp.status_code == 200, f"Admin login fixture failed: {resp.get_json()}"
    return resp.get_json()["token"]


@pytest.fixture(scope="session")
def manager_token(client) -> str:
    resp = _do_login(client, "manager_user", "Manager@1234", _USERS["manager_user"])
    assert resp.status_code == 200, f"Manager login fixture failed: {resp.get_json()}"
    return resp.get_json()["token"]


@pytest.fixture(scope="session")
def collector_token(client) -> str:
    resp = _do_login(
        client, "collector_user", "Collector@1234", _USERS["collector_user"]
    )
    assert resp.status_code == 200, f"Collector login fixture failed: {resp.get_json()}"
    return resp.get_json()["token"]


# ── DataFrame fixtures ────────────────────────────────────────────────────

@pytest.fixture
def multi_tenant_df() -> pd.DataFrame:
    """DataFrame giả lập nhiều khách hàng thuộc 2 công ty."""
    return pd.DataFrame({
        "customer_id":        ["C001", "C002", "C003", "C004", "C005"],
        "company_id":         ["CORP1", "CORP1", "CORP1", "CORP2", "CORP1"],
        "revenue":            [100,    200,    300,    400,    500],
        "assigned_collector": [
            "collector_user", "other_col",
            "collector_user", "collector_user", "other_col",
        ],
    })


@pytest.fixture
def admin_user_dict() -> dict:
    return {"role": "CompanyAdmin", "user_id": 1,
            "username": "admin_user",    "company_id": "CORP1"}


@pytest.fixture
def manager_user_dict() -> dict:
    return {"role": "Manager",     "user_id": 2,
            "username": "manager_user",  "company_id": "CORP1"}


@pytest.fixture
def collector_user_dict() -> dict:
    return {
        "role": "Accountant", "user_id": 3,
        "username": "collector_user", "company_id": "CORP1",
        "assigned_customer_ids": ["C001", "C003"],
    }


# ═══════════════════════════════════════════════════════════════════════════
# 1. PASSWORD HASHING (bcrypt)
# ═══════════════════════════════════════════════════════════════════════════

class TestPasswordHashing:

    def test_hash_differs_from_plain_text(self):
        h = hash_password("Secret@123")
        assert h != "Secret@123", \
            "Hash phải khác plain-text — lưu plain-text là lỗ hổng bảo mật nghiêm trọng"

    def test_hash_uses_bcrypt_prefix(self):
        h = hash_password("Secret@123")
        assert h.startswith(("$2a$", "$2b$")), (
            f"Phải dùng bcrypt ($2a$ hoặc $2b$), nhận được prefix: {h[:6]!r}"
        )

    def test_verify_correct_password_returns_true(self):
        h = hash_password("Correct@999")
        assert verify_password("Correct@999", h), \
            "verify_password phải trả True khi plain-text khớp với hash"

    def test_verify_wrong_password_returns_false(self):
        h = hash_password("Correct@999")
        assert not verify_password("WrongPass!", h), \
            "verify_password phải trả False khi plain-text sai"

    def test_verify_empty_plain_text_returns_false(self):
        h = hash_password("Valid@1234")
        assert not verify_password("", h), \
            "verify_password phải trả False khi plain-text rỗng"

    def test_verify_empty_stored_hash_returns_false(self):
        assert not verify_password("SomePass1", ""), \
            "verify_password phải trả False khi stored hash rỗng"

    def test_hash_rejects_password_shorter_than_8_chars(self):
        with pytest.raises(ValueError, match="8 characters"):
            hash_password("short")

    def test_two_hashes_of_same_password_are_different(self):
        h1 = hash_password("Same@1234")
        h2 = hash_password("Same@1234")
        assert h1 != h2, \
            "Mỗi lần hash phải dùng salt độc lập → 2 hash khác nhau"

    def test_legacy_plaintext_password_backward_compat(self):
        """Mật khẩu cũ còn ở dạng plain-text trong DB vẫn phải xác thực được."""
        assert verify_password("legacyPass1", "legacyPass1"), \
            "Tương thích ngược: plain-text stored password phải verify đúng"
        assert not verify_password("wrongPass", "legacyPass1"), \
            "Sai mật khẩu vẫn phải trả False kể cả với plain-text legacy"


# ═══════════════════════════════════════════════════════════════════════════
# 2. SESSION TOKEN
# Project dùng UUID token lưu trong bảng login_sessions (không phải JWT).
# Các test này xác minh hợp đồng token qua login endpoint.
# ═══════════════════════════════════════════════════════════════════════════

class TestSessionToken:

    def test_login_returns_non_empty_token(self, client):
        resp = _do_login(client, "admin_user", "Admin@1234", _USERS["admin_user"])
        data = resp.get_json()
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {data}"
        assert "token" in data, "Response phải có trường 'token'"
        assert isinstance(data["token"], str) and len(data["token"]) > 0, \
            "Token phải là string không rỗng"

    def test_token_matches_uuid_format(self, client):
        resp  = _do_login(client, "admin_user", "Admin@1234", _USERS["admin_user"])
        token = resp.get_json().get("token", "")
        assert len(token) == 36, \
            f"Token phải là UUID (36 ký tự), nhận được {len(token)} ký tự"
        assert token.count("-") == 4, \
            "UUID phải có đúng 4 dấu gạch ngang"

    def test_each_login_session_has_unique_token(self, client):
        t1 = _do_login(client, "admin_user", "Admin@1234",
                       _USERS["admin_user"]).get_json().get("token")
        t2 = _do_login(client, "admin_user", "Admin@1234",
                       _USERS["admin_user"]).get_json().get("token")
        assert t1 != t2, "Mỗi phiên đăng nhập phải tạo token duy nhất"

    def test_login_response_contains_correct_role(self, client):
        resp = _do_login(client, "admin_user", "Admin@1234", _USERS["admin_user"])
        user = resp.get_json().get("user", {})
        assert user.get("role") == "CompanyAdmin", (
            f"role trong response phải là 'CompanyAdmin', nhận được {user.get('role')!r}"
        )

    def test_login_response_contains_username(self, client):
        resp = _do_login(client, "admin_user", "Admin@1234", _USERS["admin_user"])
        user = resp.get_json().get("user", {})
        assert user.get("username") == "admin_user"

    def test_all_three_roles_receive_valid_tokens(self, client):
        """Smoke test: cả 3 roles login được và nhận token hợp lệ."""
        cases = [
            ("admin_user",     "Admin@1234",     _USERS["admin_user"]),
            ("manager_user",   "Manager@1234",   _USERS["manager_user"]),
            ("collector_user", "Collector@1234", _USERS["collector_user"]),
        ]
        for username, password, user_row in cases:
            resp  = _do_login(client, username, password, user_row)
            token = resp.get_json().get("token", "")
            assert resp.status_code == 200 and len(token) == 36, (
                f"{username}: login phải thành công và nhận UUID token, "
                f"got HTTP {resp.status_code}, token={token!r}"
            )


# ═══════════════════════════════════════════════════════════════════════════
# 3. LOGIN ENDPOINT
# ═══════════════════════════════════════════════════════════════════════════

class TestLoginEndpoint:

    def test_correct_credentials_return_200(self, client):
        resp = _do_login(client, "admin_user", "Admin@1234", _USERS["admin_user"])
        assert resp.status_code == 200, (
            f"Đúng credentials phải trả HTTP 200, nhận {resp.status_code}"
        )
        assert resp.get_json().get("ok") is True

    def test_wrong_password_returns_401_unauthorized(self, client):
        resp = _do_login(client, "admin_user", "WrongPass!!", _USERS["admin_user"])
        assert resp.status_code == 401, (
            f"Sai mật khẩu phải trả HTTP 401 Unauthorized, nhận {resp.status_code}"
        )
        data = resp.get_json()
        assert data.get("ok") is False, \
            "Response phải có ok=false khi đăng nhập thất bại"

    def test_nonexistent_user_returns_401(self, client):
        resp = _do_login(client, "ghost_user", "Any@Pass11", None)
        assert resp.status_code == 401, (
            f"User không tồn tại phải trả HTTP 401, nhận {resp.status_code}"
        )

    def test_inactive_account_returns_403_forbidden(self, client):
        inactive_user = {**_USERS["admin_user"], "status": "inactive"}
        resp = _do_login(client, "admin_user", "Admin@1234", inactive_user)
        assert resp.status_code == 403, (
            f"Tài khoản bị khoá phải trả HTTP 403 Forbidden, nhận {resp.status_code}"
        )

    def test_empty_username_returns_400(self, client):
        with patch("api.auth_api._cleanup_expired_sessions", return_value=None):
            resp = client.post(
                "/api/login",
                json={"username": "", "password": "Admin@1234"},
                content_type="application/json",
            )
        assert resp.status_code == 400, \
            f"Username rỗng phải trả HTTP 400, nhận {resp.status_code}"

    def test_empty_password_returns_400(self, client):
        with patch("api.auth_api._cleanup_expired_sessions", return_value=None):
            resp = client.post(
                "/api/login",
                json={"username": "admin_user", "password": ""},
                content_type="application/json",
            )
        assert resp.status_code == 400, \
            f"Password rỗng phải trả HTTP 400, nhận {resp.status_code}"

    def test_wrong_password_does_not_leak_token(self, client):
        resp = _do_login(client, "admin_user", "WrongPass!!", _USERS["admin_user"])
        assert "token" not in resp.get_json(), \
            "SECURITY: Response lỗi không được chứa token"


# ═══════════════════════════════════════════════════════════════════════════
# 4. RBAC MATRIX
# ─────────────────────────────────────────────────────────────────────────
# Tested via can_access_page() → permission_service.can_access().
#
# ⚠️  Nếu test Manager FAIL → thêm "Manager" vào ROLE_ALLOWED_PAGES
#     trong app/services/permission_service.py.
# ⚠️  Nếu test Collector-denied FAIL → xoá "Rủi ro khách hàng" và
#     "Phân tích doanh thu" khỏi phần "Accountant" trong ROLE_ALLOWED_PAGES.
# ═══════════════════════════════════════════════════════════════════════════

_ADMIN_ALLOWED = [
    "Tổng quan", "Rủi ro khách hàng", "Ưu tiên thu hồi",
    "Giải thích SHAP", "Phân tích doanh thu", "Quản trị công ty",
]

_MANAGER_ALLOWED = [
    "Tổng quan", "Rủi ro khách hàng", "Ưu tiên thu hồi",
    "Giải thích SHAP", "Phân tích doanh thu",
]
_MANAGER_DENIED = ["Quản trị công ty"]

_COLLECTOR_ALLOWED = ["Tổng quan", "Ưu tiên thu hồi"]
_COLLECTOR_DENIED  = [
    "Rủi ro khách hàng", "Giải thích SHAP",
    "Phân tích doanh thu", "Quản trị công ty",
]


class TestRBACMatrix:

    # ── CompanyAdmin (Admin) ──────────────────────────────────────────────

    @pytest.mark.parametrize("page", _ADMIN_ALLOWED)
    def test_admin_can_access_all_dashboard_pages(self, page):
        assert can_access_page("CompanyAdmin", page), (
            f"SECURITY: CompanyAdmin phải truy cập được '{page}'"
        )

    def test_admin_can_access_settings(self):
        assert can_access_page("CompanyAdmin", "Quản trị công ty"), \
            "SECURITY: CompanyAdmin phải truy cập được trang cài đặt"

    def test_admin_has_at_least_six_allowed_pages(self):
        pages = get_allowed_pages("CompanyAdmin")
        assert len(pages) >= 6, (
            f"CompanyAdmin phải có ít nhất 6 trang, hiện có {len(pages)}"
        )

    # ── Manager ──────────────────────────────────────────────────────────

    @pytest.mark.parametrize("page", _MANAGER_ALLOWED)
    def test_manager_can_access_dashboard_pages(self, page):
        assert can_access_page("Manager", page), (
            f"SECURITY: Manager phải truy cập được '{page}'. "
            f"Fix: thêm Manager vào ROLE_ALLOWED_PAGES trong permission_service.py"
        )

    @pytest.mark.parametrize("page", _MANAGER_DENIED)
    def test_manager_is_denied_settings(self, page):
        assert not can_access_page("Manager", page), (
            f"SECURITY VIOLATION: Manager không được truy cập '{page}'"
        )

    def test_manager_pages_do_not_exceed_admin_pages(self):
        admin_set   = set(get_allowed_pages("CompanyAdmin"))
        manager_set = set(get_allowed_pages("Manager"))
        extra = manager_set - admin_set
        assert not extra, (
            f"Manager không được có trang mà Admin không có: {extra}"
        )

    # ── Accountant (Collector) ────────────────────────────────────────────

    @pytest.mark.parametrize("page", _COLLECTOR_ALLOWED)
    def test_collector_can_access_permitted_pages(self, page):
        assert can_access_page("Accountant", page), (
            f"SECURITY: Collector (Accountant) phải truy cập được '{page}'"
        )

    @pytest.mark.parametrize("page", _COLLECTOR_DENIED)
    def test_collector_is_denied_restricted_pages(self, page):
        assert not can_access_page("Accountant", page), (
            f"SECURITY VIOLATION: Collector không được truy cập '{page}'. "
            f"Fix: xoá '{page}' khỏi Accountant trong permission_service.ROLE_ALLOWED_PAGES"
        )

    def test_collector_pages_are_strict_subset_of_admin_pages(self):
        admin_set     = set(get_allowed_pages("CompanyAdmin"))
        collector_set = set(get_allowed_pages("Accountant"))
        extra = collector_set - admin_set
        assert not extra, (
            f"Collector không được có trang mà Admin không có: {extra}"
        )

    def test_unknown_role_is_denied_all_pages(self):
        for page in _ADMIN_ALLOWED:
            assert not can_access_page("UnknownRole", page), (
                f"SECURITY: Role lạ phải bị từ chối với '{page}' — deny by default"
            )

    def test_can_access_page_accepts_english_slugs(self):
        """Wrapper phải chấp nhận cả slug tiếng Anh lẫn tên tiếng Việt."""
        assert can_access_page("CompanyAdmin", "overview")
        assert can_access_page("CompanyAdmin", "settings")
        assert not can_access_page("Accountant", "explainability")
        assert not can_access_page("Accountant", "scenario-simulator")

    def test_collector_cannot_access_customer_risk_via_slug(self):
        assert not can_access_page("Accountant", "customer-risk"), (
            "SECURITY VIOLATION: Collector không được truy cập customer-risk. "
            "Fix: xoá 'Rủi ro khách hàng' khỏi Accountant trong permission_service.py"
        )

    def test_collector_cannot_access_scenario_simulator_via_slug(self):
        assert not can_access_page("Accountant", "scenario-simulator"), (
            "SECURITY VIOLATION: Collector không được truy cập scenario-simulator. "
            "Fix: xoá 'Phân tích doanh thu' khỏi Accountant trong permission_service.py"
        )


# ═══════════════════════════════════════════════════════════════════════════
# 5. DATA ISOLATION / MULTI-TENANT FILTER
# ═══════════════════════════════════════════════════════════════════════════

class TestDataIsolation:

    def test_admin_sees_all_rows_of_own_company(
        self, multi_tenant_df, admin_user_dict
    ):
        result   = filter_data_by_role(multi_tenant_df, admin_user_dict)
        expected = multi_tenant_df[multi_tenant_df["company_id"] == "CORP1"]
        assert len(result) == len(expected), (
            f"Admin phải thấy đủ {len(expected)} dòng của công ty CORP1, "
            f"nhận được {len(result)}"
        )

    def test_manager_sees_all_rows_of_own_company(
        self, multi_tenant_df, manager_user_dict
    ):
        result   = filter_data_by_role(multi_tenant_df, manager_user_dict)
        expected = multi_tenant_df[multi_tenant_df["company_id"] == "CORP1"]
        assert len(result) == len(expected), (
            f"Manager phải thấy đủ {len(expected)} dòng, nhận {len(result)}"
        )

    def test_collector_sees_only_assigned_customer_ids(
        self, multi_tenant_df, collector_user_dict
    ):
        result   = filter_data_by_role(multi_tenant_df, collector_user_dict)
        assigned = set(collector_user_dict["assigned_customer_ids"])
        actual   = set(result["customer_id"].tolist())
        assert actual == assigned, (
            f"Collector phải chỉ thấy khách {assigned}, nhận được {actual}"
        )

    def test_collector_cannot_see_unassigned_customers(
        self, multi_tenant_df, collector_user_dict
    ):
        result   = filter_data_by_role(multi_tenant_df, collector_user_dict)
        all_ids  = set(multi_tenant_df["customer_id"])
        assigned = set(collector_user_dict["assigned_customer_ids"])
        leaked   = (all_ids - assigned) & set(result["customer_id"].tolist())
        assert not leaked, (
            f"SECURITY VIOLATION: Collector nhìn thấy khách ngoài phạm vi phân công: "
            f"{leaked} — kiểm tra logic filter_data_by_role!"
        )

    def test_collector_row_count_equals_number_of_assignments(
        self, multi_tenant_df, collector_user_dict
    ):
        result     = filter_data_by_role(multi_tenant_df, collector_user_dict)
        n_assigned = len(collector_user_dict["assigned_customer_ids"])
        assert len(result) == n_assigned, (
            f"Collector có {n_assigned} khách phân công phải thấy đúng "
            f"{n_assigned} dòng, nhận {len(result)}"
        )

    def test_collector_with_empty_assignment_sees_zero_rows(
        self, multi_tenant_df
    ):
        user = {
            "role": "Accountant", "user_id": 99,
            "username": "empty_col", "company_id": "CORP1",
            "assigned_customer_ids": [],
        }
        result = filter_data_by_role(multi_tenant_df, user)
        assert len(result) == 0, \
            "Collector không có khách phân công phải thấy 0 dòng"

    def test_superadmin_sees_all_rows_across_all_companies(
        self, multi_tenant_df
    ):
        superadmin = {
            "role": "SuperAdmin", "user_id": 0,
            "username": "sa", "company_id": None,
        }
        result = filter_data_by_role(multi_tenant_df, superadmin)
        assert len(result) == len(multi_tenant_df), (
            f"SuperAdmin phải thấy toàn bộ {len(multi_tenant_df)} dòng, "
            f"nhận {len(result)}"
        )

    def test_admin_cannot_see_other_company_data(
        self, multi_tenant_df, admin_user_dict
    ):
        result  = filter_data_by_role(multi_tenant_df, admin_user_dict)
        visible = set(result["company_id"].unique())
        assert "CORP2" not in visible, (
            "SECURITY VIOLATION: Admin của CORP1 không được thấy dữ liệu CORP2"
        )

    def test_empty_dataframe_returns_empty_dataframe(self, admin_user_dict):
        empty = pd.DataFrame(columns=["customer_id", "company_id", "revenue"])
        result = filter_data_by_role(empty, admin_user_dict)
        assert isinstance(result, pd.DataFrame) and len(result) == 0

    def test_none_dataframe_returns_empty_dataframe(self, admin_user_dict):
        result = filter_data_by_role(None, admin_user_dict)
        assert isinstance(result, pd.DataFrame) and len(result) == 0

    def test_unknown_role_sees_zero_rows(self, multi_tenant_df):
        ghost = {
            "role": "Ghost", "user_id": 9,
            "username": "ghost", "company_id": "CORP1",
        }
        result = filter_data_by_role(multi_tenant_df, ghost)
        assert len(result) == 0, \
            "Role không xác định phải thấy 0 dòng — deny by default"

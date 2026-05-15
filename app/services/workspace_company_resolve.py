"""
Gỡ lỗi scope tenant: session/login có thể gán nhầm company_id khi user có nhiều dòng
user_companies hoặc LIMIT 1 không deterministic.
"""
from __future__ import annotations

from typing import Any

def fetch_user_company_memberships(cursor: Any, user_id: int) -> list[dict]:
    cursor.execute(
        """
        SELECT uc.company_id AS company_id, c.name AS company_name, c.status AS company_status,
               c.tax AS company_tax
        FROM user_companies uc
        LEFT JOIN companies c
          ON (c.id COLLATE utf8mb4_unicode_ci) = (uc.company_id COLLATE utf8mb4_unicode_ci)
        WHERE uc.user_id = %s
        ORDER BY
            CASE WHEN COALESCE(c.status, '') = 'active' THEN 0 ELSE 1 END,
            uc.company_id ASC
        """,
        (user_id,),
    )
    return cursor.fetchall() or []


def _membership_tax(row: dict) -> str | None:
    t = row.get("company_tax")
    if t is None:
        return None
    s = str(t).strip()
    return s or None


def pick_workspace_company_id(
    memberships: list[dict],
    session_company_id: str | None,
) -> tuple[str | None, str | None]:
    """
    Chọn company_id để đọc workspace (tenant_status / marts).

    1) Nếu company_id trong session thuộc membership → giữ nguyên.
    2) Nếu không có/không hợp lệ → chọn membership đầu tiên theo ORDER SQL.

    NOTE:
    Không ưu tiên "membership có mart" để tránh nhảy nhầm workspace giữa các công ty
    khi cùng user có nhiều membership.
    """
    cids_order: list[tuple[str, str | None, str | None]] = []
    saw: set[str] = set()
    for r in memberships or []:
        raw = r.get("company_id")
        if raw is None or str(raw).strip() == "":
            continue
        cid = str(raw).strip()
        if cid in saw:
            continue
        saw.add(cid)
        nm = r.get("company_name")
        cids_order.append(
            (cid, str(nm) if nm is not None else None, _membership_tax(r)),
        )

    if not cids_order:
        return None, None

    sess = str(session_company_id).strip() if session_company_id else ""
    sess_in = bool(sess) and any(cid == sess for cid, _, _ in cids_order)

    if sess_in:
        for cid, name, _ in cids_order:
            if cid == sess:
                return cid, name

    first = cids_order[0]
    return first[0], first[1]


def repair_session_company_id(
    cursor: Any,
    token: str,
    user_id: int,
    role: str,
    session_company_id: str | None,
) -> tuple[str | None, str | None]:
    """
    Trả về (company_id, company_name) sau khi reconcile membership + mart.
    Nếu khác session hiện tại, UPDATE login_sessions (caller commit).
    """
    if str(role or "").strip() == "SuperAdmin":
        sid = str(session_company_id).strip() if session_company_id else None
        return (sid or None), None

    memberships = fetch_user_company_memberships(cursor, user_id)
    if not memberships:
        sid = str(session_company_id).strip() if session_company_id else None
        return (sid or None), None

    chosen_id, chosen_name = pick_workspace_company_id(memberships, session_company_id)
    if not chosen_id:
        sid = str(session_company_id).strip() if session_company_id else None
        return (sid or None), None

    sess_norm = str(session_company_id).strip() if session_company_id else ""
    chosen_norm = str(chosen_id).strip()
    if token and chosen_norm != sess_norm:
        cursor.execute(
            "UPDATE login_sessions SET company_id = %s WHERE token = %s",
            (chosen_norm, token),
        )

    return chosen_norm, chosen_name

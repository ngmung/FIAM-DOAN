"""
Dashboard API endpoints — đọc data từ Parquet/CSV của từng công ty.
Tất cả endpoint đều yêu cầu Bearer token.

✅ FIXED v2:
1. Trend % tính động từ data (không hardcode)
2. Tỷ lệ nợ chưa thu = outstanding / TỔNG doanh thu tích lũy (không phải tháng cuối)
3. overdue_debt không cho âm
4. Top risk: filter customer thật sự có hoạt động (cumulative_sales > 0)
5. customer name handle null an toàn
6. KPI Doanh thu = tổng tích lũy toàn thời gian
"""
import sys
import json
import uuid
import csv
import io
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pandas as pd
from flask import Blueprint, request, jsonify, Response
from datetime import datetime, timedelta, time, date
import hashlib
import math
import re as _re_cal
import unicodedata

from services.db_service import get_db_connection, get_env, get_company_tax_code
from services.risk_ml_inference import enrich_dashboard_df_with_ml
from services.risk_score_calibration import calibrate_portfolio_dataframe, _BAND_TO_RISK_LEVEL
from services.workspace_company_resolve import (
    repair_session_company_id,
    fetch_user_company_memberships,
)
from services.customer_scope_validator import validate_customer_scope_metrics, INVALID_DISPLAY
from services.receivable_metrics import (
    compute_customer_receivable_metrics,
    OverdueStatus,
    DataQualityStatus,
    UNKNOWN_OVERDUE_DISPLAY,
)
from services.industry_intelligence import build_industry_debt_groups, keyword_bucket_vn
from company_paths import get_company_path, get_project_root, set_tenant_tax_for_request
from tenant_workspace import ensure_company_workspace, get_tenant_api_payload, get_safe_tenant_payload

try:
    from services.ml_model_service import (
        score_customers_with_model,
        get_risk_explanation,
        is_model_available,
    )

    ML_AVAILABLE = True
except Exception:

    ML_AVAILABLE = False

    def score_customers_with_model():
        return pd.DataFrame()

try:
    from services.copilot_llm_service import (
        ask_copilot_llm,
        parse_forecast_period,
        build_revenue_forecast,
        _get_monthly_revenue_series,
        detect_intent,
    )
    LLM_AVAILABLE = True
except Exception as _llm_import_err:
    import traceback as _tb
    print(f"[copilot_import] LLM service unavailable: {_llm_import_err}", flush=True)
    _tb.print_exc()
    LLM_AVAILABLE = False

try:
    from services.conversation_memory_service import (
        create_conversation,
        list_conversations,
        get_conversation,
        get_messages as get_conv_messages,
        add_message,
        delete_conversation,
        update_conversation_title,
        get_context_window,
        extract_carried_entities,
        build_history_prompt,
        is_followup_question,
        auto_title,
    )
    MEMORY_AVAILABLE = True
except Exception as _mem_import_err:
    print(f"[copilot_import] Conversation memory unavailable: {_mem_import_err}", flush=True)
    MEMORY_AVAILABLE = False
    ask_copilot_llm = None
    parse_forecast_period = None
    build_revenue_forecast = None
    _get_monthly_revenue_series = None

    def get_risk_explanation(customer_id):
        del customer_id
        return {}

    def is_model_available():
        return False

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/dashboard")


# ═══════════════════════════════════════════════════════════
# AUTH HELPER
# ═══════════════════════════════════════════════════════════
def _get_user_from_token(raw_token: str | None = None):
    token = (raw_token or "").strip()
    if not token:
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.replace("Bearer ", "").strip()
    if not token:
        return None

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT user_id, username, role, company_id, expires_at
            FROM login_sessions
            WHERE token = %s
            LIMIT 1
        """, (token,))
        row = cursor.fetchone()
        if not row:
            return None
        if row["expires_at"] and row["expires_at"] < datetime.now():
            return None
        return row
    except Exception as e:
        print(f"[auth] {e}")
        return None
    finally:
        if conn:
            conn.close()


def _require_auth():
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.replace("Bearer ", "").strip()
    user = _get_user_from_token(token)
    if not user:
        return None, (jsonify({"ok": False, "message": "Unauthorized"}), 401)

    user = dict(user)
    cid = user.get("company_id")
    if cid is not None and cid != "":
        user["company_id"] = str(cid).strip()
    cid = user.get("company_id")
    role = str(user.get("role") or "").strip()

    # SuperAdmin: ưu tiên ?company_id= khi đang "vào workspace tenant"; không thì mart mặc định demo
    if role == "SuperAdmin":
        try:
            from flask import request as _req

            q_cid = (str(_req.args.get("company_id") or _req.args.get("companyId") or "")).strip()
        except Exception:
            q_cid = ""
        if q_cid:
            user["company_id"] = q_cid
            set_tenant_tax_for_request(get_company_tax_code(q_cid))
            return user, None
        if cid:
            user["company_id"] = str(cid).strip()
            set_tenant_tax_for_request(get_company_tax_code(user["company_id"]))
            return user, None
        default_cid = str(get_env("FIAM_DEFAULT_COMPANY_ID", "PB2025") or "PB2025").strip()
        user["company_id"] = default_cid
        set_tenant_tax_for_request(get_company_tax_code(default_cid))
        return user, None

    # Non-SuperAdmin: honour ?company_id= if the user is a member of that company.
    # This is the mechanism that lets multi-company admins switch tenants on the fly.
    try:
        q_cid = str(request.args.get("company_id") or request.args.get("companyId") or "").strip()
    except Exception:
        q_cid = ""

    if q_cid:
        _conn_scope = None
        try:
            _conn_scope = get_db_connection()
            _cur_scope = _conn_scope.cursor()
            _cur_scope.execute(
                "SELECT 1 FROM user_companies WHERE user_id=%s AND company_id=%s LIMIT 1",
                (int(user["user_id"]), q_cid),
            )
            if _cur_scope.fetchone():
                user["company_id"] = q_cid
                set_tenant_tax_for_request(get_company_tax_code(q_cid))
                return user, None
            # q_cid not in user_companies → fall through to repair (ignore invalid scope)
        except Exception as _e:
            print(f"[dashboard/auth/company_scope] {_e}")
        finally:
            if _conn_scope:
                _conn_scope.close()

    conn_rep = None
    try:
        conn_rep = get_db_connection()
        cursor = conn_rep.cursor(dictionary=True)
        new_cid, _ = repair_session_company_id(
            cursor,
            token,
            int(user["user_id"]),
            role,
            cid,
        )
        conn_rep.commit()
        if new_cid is not None:
            user["company_id"] = str(new_cid).strip()
    except Exception as e:
        if conn_rep:
            conn_rep.rollback()
        print(f"[dashboard/auth/repair_scope] {e}")
    finally:
        if conn_rep:
            conn_rep.close()

    cid = user.get("company_id")
    if not cid:
        set_tenant_tax_for_request(None)
        return None, (jsonify({"ok": False, "message": "User không thuộc công ty nào"}), 403)
    set_tenant_tax_for_request(get_company_tax_code(str(cid)))
    return user, None


def _assert_role(user: dict, *allowed: str):
    role = str(user.get("role") or "")
    if role == "SuperAdmin" or role in allowed:
        return None
    allowed_str = " / ".join(allowed)
    return jsonify({"ok": False, "message": f"Forbidden — cần quyền: {allowed_str}"}), 403


def _safe_int(value, default=0):
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _calc_trend(current, previous):
    """Tính % thay đổi so với kỳ trước."""
    try:
        c = float(current)
        p = float(previous)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(c) or math.isnan(p) or math.isinf(c) or math.isinf(p):
        return 0.0
    if p == 0:
        return 0.0
    try:
        r = round((c - p) / abs(p) * 100, 1)
        return 0.0 if math.isnan(r) or math.isinf(r) else r
    except (ZeroDivisionError, TypeError):
        return 0.0


def _finite_num(v, default=0.0):
    """Số JSON-an toàn: Flask jsonify mặc định in NaN thành token không hợp lệ → axios JSON.parse lỗi."""
    try:
        x = float(v)
        if math.isnan(x) or math.isinf(x):
            return default
        return x
    except (TypeError, ValueError):
        return default


def _safe_sorted_months_list(df: pd.DataFrame) -> list:
    """Danh sách tháng từ mart, sắp xếp ổn định — tránh TypeError khi unique() lẫn kiểu / NaN."""
    if df.empty or "month" not in df.columns:
        return []
    seen = set()
    out = []
    for x in df["month"].unique().tolist():
        if x is None:
            continue
        try:
            if isinstance(x, float) and pd.isna(x):
                continue
        except Exception:
            pass
        s = str(x).strip()
        if not s or s.lower() == "nan":
            continue
        if s not in seen:
            seen.add(s)
            out.append(s)
    try:
        return sorted(out)
    except TypeError:
        return sorted(out, key=lambda z: str(z))


def _detect_dataset_granularity(df: pd.DataFrame) -> dict:
    """
    Phát hiện loại dữ liệu mart và quyết định có thể so sánh kỳ trước không.

    period_type values:
      "unknown"              — không có dữ liệu tháng
      "monthly_snapshot"     — chỉ 1 tháng duy nhất (chưa đủ để so sánh)
      "intra_year_timeseries"— >= 2 tháng phân biệt trong cùng 1 năm (time series tháng thực sự)
      "multi_period"         — tháng trải qua nhiều năm (YoY)
      "annual_snapshot"      — KHÔNG tự động gán; chỉ khi dữ liệu không có chronology tháng thực

    Quy tắc:
      0 tháng           → unknown,              can_compare=False
      1 tháng           → monthly_snapshot,     can_compare=False
      >= 2 tháng, 1 năm → intra_year_timeseries, can_compare=True  (so tháng[-1] vs tháng[-2])
      >= 2 tháng, >1 năm → multi_period,        can_compare=True
    """
    months = _safe_sorted_months_list(df)
    n = len(months)

    if n == 0:
        return {
            "period_type": "unknown",
            "distinct_months": 0,
            "year": None,
            "latest_month": None,
            "prev_month": None,
            "can_compare": False,
            "insufficient_data": True,
        }

    def _year(m: str) -> int | None:
        try:
            return int(str(m)[:4])
        except Exception:
            return None

    if n == 1:
        return {
            "period_type": "monthly_snapshot",
            "distinct_months": 1,
            "year": _year(months[0]),
            "latest_month": months[0],
            "prev_month": None,
            "can_compare": False,
            "insufficient_data": True,
        }

    # n >= 2 — luôn có prev_month hợp lệ
    years: set[int] = {y for m in months if (y := _year(m)) is not None}

    if len(years) == 1:
        # Nhiều tháng trong cùng 1 năm → time series tháng nội năm
        year_val = list(years)[0]
        return {
            "period_type": "intra_year_timeseries",
            "distinct_months": n,
            "year": year_val,
            "latest_month": months[-1],
            "prev_month": months[-2],
            "can_compare": True,
            "insufficient_data": False,
        }

    # Trải nhiều năm → multi_period (YoY)
    return {
        "period_type": "multi_period",
        "distinct_months": n,
        "year": None,
        "latest_month": months[-1],
        "prev_month": months[-2],
        "can_compare": True,
        "insufficient_data": False,
    }


# ═══════════════════════════════════════════════════════════
# DATA LOADER
# ═══════════════════════════════════════════════════════════
_cache = {}


def clear_dashboard_cache():
    """Xóa cache DataFrame mart sau khi thay file CSV mới."""
    _cache.clear()


# Ưu tiên mart đúng schema API (customer_id, total_sales, …). File *_v2.csv từ pipeline mới có cột khác —
# nếu để v2 trước, toàn bộ KPI=0 và nhiều endpoint KeyError → 500.
MART_CSV_CANDIDATES = (
    "risk_dashboard_table.csv",
    "main_dashboard_table.csv",
    "main_dashboard_table_v2.csv",
    "risk_dashboard_table_v2.csv",
)


def _normalize_mart_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Ánh xạ schema risk_dashboard_table_v2 / biến thể sang cột mà dashboard_api dùng."""
    if df is None or df.empty:
        return df
    out = df.copy()

    if "customer_id" not in out.columns and "customer_code" in out.columns:
        out["customer_id"] = out["customer_code"].astype(str)

    if "customer_name" not in out.columns and "customer_name_std" in out.columns:
        out["customer_name"] = out["customer_name_std"].astype(str)

    if "collection_gap" not in out.columns and "aging_total_debt" in out.columns:
        out["collection_gap"] = pd.to_numeric(out["aging_total_debt"], errors="coerce").fillna(0)

    if "total_sales" not in out.columns:
        if "monthly_avg_revenue" in out.columns:
            out["total_sales"] = pd.to_numeric(out["monthly_avg_revenue"], errors="coerce").fillna(0)
        else:
            out["total_sales"] = 0.0

    if "total_payment" not in out.columns:
        out["total_payment"] = 0.0

    if "risk_score_100" not in out.columns and "final_risk_score" in out.columns:
        rs = pd.to_numeric(out["final_risk_score"], errors="coerce").fillna(0)
        out["risk_score_100"] = rs.apply(lambda x: float(x) * 100.0 if float(x) <= 1.2 else float(x))
        out["risk_score_100"] = out["risk_score_100"].clip(0, 100)

    if "risk_probability" not in out.columns and "final_risk_score" in out.columns:
        out["risk_probability"] = pd.to_numeric(out["final_risk_score"], errors="coerce").fillna(0).clip(0, 1)

    if "risk_level" not in out.columns and "final_risk_band" in out.columns:
        out["risk_level"] = out["final_risk_band"].astype(str).str.upper().str.strip()

    # Sanity cap: aging_days_since_last_payment >= 9999 (sentinel) hoặc > 3650 (10 năm) → NaN
    # Sentinel 9999 = KH không có lịch sử thanh toán trong gold_aging_features.py
    if "aging_days_since_last_payment" in out.columns:
        days_col = pd.to_numeric(out["aging_days_since_last_payment"], errors="coerce")
        invalid_mask = (days_col >= 9999) | (days_col > 3650)
        days_col = days_col.where(~invalid_mask, other=pd.NA)
        out["aging_days_since_last_payment"] = days_col

    if "month" not in out.columns:
        out["month"] = ""
    out["month"] = out["month"].astype(str).str.strip()
    if "snapshot_date" in out.columns:
        snap_m = pd.to_datetime(out["snapshot_date"], errors="coerce").dt.strftime("%Y-%m")
        bad = out["month"].eq("") | out["month"].str.lower().eq("nan")
        out.loc[bad, "month"] = snap_m.loc[bad]
    out["month"] = out["month"].replace({"": "1900-01", "nan": "1900-01"})

    return out


def _first_mart_csv_in_dir(marts_dir: Path):
    if not marts_dir.is_dir():
        return None
    for name in MART_CSV_CANDIDATES:
        p = marts_dir / name
        if p.is_file():
            return p
    return None


def _resolve_mart_csv_path(company_id, user_role=None):
    """
    Mart CSV trong thư mục công ty.
    Fallback mart mẫu chỉ khi user_role == SuperAdmin và bật FIAM_USE_DEMO_MART_WHEN_EMPTY.
    User công ty không có mart riêng → không đọc demo (empty state / onboarding).
    """
    cid = str(company_id).strip() if company_id is not None else ""
    primary_marts = get_company_path(cid, "marts")
    p = _first_mart_csv_in_dir(primary_marts)
    if p:
        return p, False
    role = str(user_role or "").strip()
    allow_demo = str(get_env("FIAM_USE_DEMO_MART_WHEN_EMPTY", "1")).lower() in ("1", "true", "yes")
    if role != "SuperAdmin" or not allow_demo:
        return None, False
    demo_marts = get_project_root() / "data" / "companies" / "company_1_phuong_bac" / "marts"
    p2 = _first_mart_csv_in_dir(demo_marts)
    if p2:
        print(
            f"[dashboard] mart fallback SuperAdmin company_id={cid!r} primary={primary_marts} using={p2}",
            flush=True,
        )
        return p2, True
    return None, False


def load_dashboard_csv(company_id, user_role=None):
    """Đọc mart: thư mục công ty; SuperAdmin có thể dùng mart mẫu (env)."""
    csv_path, _demo = _resolve_mart_csv_path(company_id, user_role=user_role)
    cache_key = (
        str(csv_path.resolve())
        if csv_path
        else f"dashboard_empty_{company_id!s}_{user_role or ''}"
    )
    if cache_key in _cache:
        return _cache[cache_key]

    if not csv_path:
        return pd.DataFrame()

    try:
        df = pd.read_csv(csv_path)
        df = _normalize_mart_dataframe(df)
        numeric_cols = [
            "total_sales", "total_payment", "collection_gap",
            "risk_probability", "risk_score_100", "is_risky",
            "priority_score",
            "risk_hint_rule_based", "risk_signal_rule_based",
            "months_no_payment_3m", "payment_ratio_3m_avg",
        ]
        for c in numeric_cols:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

        if "month" in df.columns:
            df["month"] = df["month"].astype(str)

        # Mô hình XGBoost (train_risk_model) + gold_features_invoices → risk_probability / risk_score_100
        df = enrich_dashboard_df_with_ml(df, str(company_id))
        if "risk_probability" not in df.columns:
            df["risk_probability"] = 0.0
        if "risk_score_100" not in df.columns:
            df["risk_score_100"] = 0.0
        df = _apply_collection_entries(df, company_id)

        _cache[cache_key] = df
        return df
    except Exception as e:
        print(f"[load_dashboard_csv] {e}")
        return pd.DataFrame()


# ═══════════════════════════════════════════════════════════
# TASK STORE (JSON — theo công ty, thật không demo)
# ═══════════════════════════════════════════════════════════
_TASK_ALLOWED_STATUS = frozenset({
    "Chờ xử lý",
    "Đang xử lý",
    "Đã giao",
    "Đang liên hệ",
    "Chờ phản hồi",  # legacy
    "Chờ phản hồi KH",
    "Đã gửi email",
    "Đã gọi điện",
    "Cam kết thanh toán",
    "Leo thang (Escalated)",
    "Tranh chấp (Disputed)",
    "Hoàn tất",
    "Hoàn thành",
    "Thất bại",
})

# Trạng thái xử lý công nợ (kế toán — lưu receivable_overrides trong task store)
_RECEIVABLE_ALLOWED_STATUS = frozenset({
    "Chờ xử lý",
    "Đã liên hệ",
    "Đã gửi nhắc nợ",
    "Cam kết thanh toán",
    "Escalated",
    "Đã thu",
})


def _task_store_path(company_id):
    return get_company_path(company_id, "workspace/dashboard_task_store.json")


def _default_task_store():
    return {
        "version": 1,
        "overrides": {},
        "custom_tasks": [],
        "receivable_overrides": {},
        "collection_entries": [],
        "ai_action_audit": [],
    }


def _load_task_store(company_id):
    path = _task_store_path(company_id)
    if not path.exists():
        return _default_task_store()
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return _default_task_store()
        out = _default_task_store()
        ov = raw.get("overrides")
        out["overrides"] = ov if isinstance(ov, dict) else {}
        ct = raw.get("custom_tasks")
        out["custom_tasks"] = ct if isinstance(ct, list) else []
        ro = raw.get("receivable_overrides")
        out["receivable_overrides"] = ro if isinstance(ro, dict) else {}
        ce = raw.get("collection_entries")
        out["collection_entries"] = ce if isinstance(ce, list) else []
        return out
    except Exception as e:
        print(f"[task_store] load error: {e}")
        return _default_task_store()


def _save_task_store(company_id, store):
    path = _task_store_path(company_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=2)


def _sum_outstanding_by_customer(df: pd.DataFrame) -> dict[str, float]:
    if df is None or df.empty or "customer_id" not in df.columns:
        return {}
    work = df.copy()
    work["customer_id"] = work["customer_id"].astype(str).str.strip()
    if "total_sales" not in work.columns:
        work["total_sales"] = 0.0
    if "total_payment" not in work.columns:
        work["total_payment"] = 0.0
    grp = work.groupby("customer_id", as_index=False).agg(
        total_sales=("total_sales", "sum"),
        total_payment=("total_payment", "sum"),
    )
    grp["outstanding"] = (grp["total_sales"] - grp["total_payment"]).clip(lower=0)
    out: dict[str, float] = {}
    for _, r in grp.iterrows():
        cid = str(r.get("customer_id") or "").strip()
        if not cid:
            continue
        out[cid] = float(r.get("outstanding") or 0.0)
    return out


def _resolve_customer_id_in_df(
    df: pd.DataFrame,
    customer_id: str | None = None,
    customer_name: str | None = None,
) -> str:
    if df is None or df.empty or "customer_id" not in df.columns:
        return ""
    cid = str(customer_id or "").strip()
    if cid:
        hit = df[df["customer_id"].astype(str).str.strip() == cid]
        if not hit.empty:
            return cid
    name = str(customer_name or "").strip()
    if not name or "customer_name" not in df.columns:
        return ""
    target = _norm_vn_name(name)
    latest = get_latest_per_customer(df)
    if latest.empty:
        latest = df.copy()
    latest = latest.copy()
    latest["_name_key"] = latest.get("customer_name", "").apply(_norm_vn_name)
    exact = latest[latest["_name_key"] == target]
    if not exact.empty:
        return str(exact.iloc[0].get("customer_id") or "").strip()
    partial = latest[latest["_name_key"].str.contains(target, regex=False, na=False)]
    if not partial.empty:
        return str(partial.iloc[0].get("customer_id") or "").strip()
    return ""


def _apply_collection_entries(df: pd.DataFrame, company_id) -> pd.DataFrame:
    """
    Áp dụng các khoản thu đã xác nhận (collection_entries) vào mart in-memory.
    Không ghi đè CSV gốc; mọi KPI/API dashboard sẽ phản ánh theo số thu mới ngay sau khi xác nhận.
    """
    if df is None or df.empty:
        return df
    if "customer_id" not in df.columns:
        return df
    store = _load_task_store(company_id)
    entries = store.get("collection_entries") or []
    if not isinstance(entries, list) or not entries:
        return df

    out = df.copy()
    out["customer_id"] = out["customer_id"].astype(str).str.strip()
    if "total_payment" not in out.columns:
        out["total_payment"] = 0.0
    out["total_payment"] = pd.to_numeric(out["total_payment"], errors="coerce").fillna(0.0)
    if "collection_gap" in out.columns:
        out["collection_gap"] = pd.to_numeric(out["collection_gap"], errors="coerce").fillna(0.0)

    agg: dict[str, float] = {}
    for e in entries:
        if not isinstance(e, dict):
            continue
        cid = str(e.get("customer_id") or "").strip()
        applied = float(pd.to_numeric(e.get("amount_applied"), errors="coerce") or 0.0)
        if not cid or applied <= 0:
            continue
        agg[cid] = agg.get(cid, 0.0) + applied
    if not agg:
        return out

    for cid, add_vnd in agg.items():
        mask = out["customer_id"] == cid
        if not mask.any():
            continue
        idxs = out.index[mask]
        if len(idxs) == 0:
            continue
        if "month" in out.columns:
            target_idx = out.loc[idxs].sort_values("month").index[-1]
        else:
            target_idx = idxs[-1]
        out.loc[target_idx, "total_payment"] = float(out.loc[target_idx, "total_payment"]) + float(add_vnd)
        if "collection_gap" in out.columns:
            old_gap = float(out.loc[target_idx, "collection_gap"] or 0.0)
            out.loc[target_idx, "collection_gap"] = max(0.0, old_gap - float(add_vnd))
    return out


def _append_ai_action_audit(company_id, actor, action, target="", detail=None):
    """Lưu trail cho các action AI (create task/email/assign/...) theo tenant."""
    store = _load_task_store(company_id)
    rows = store.setdefault("ai_action_audit", [])
    if not isinstance(rows, list):
        rows = []
        store["ai_action_audit"] = rows
    rec = {
        "id": f"aia_{uuid.uuid4().hex[:12]}",
        "at": datetime.now().isoformat(timespec="seconds"),
        "actor": str(actor or "").strip() or "unknown",
        "action": str(action or "").strip()[:80] or "unknown",
        "target": str(target or "").strip()[:120] or "",
        "detail": detail if isinstance(detail, dict) else {},
    }
    rows.insert(0, rec)
    if len(rows) > 400:
        del rows[400:]
    store["ai_action_audit"] = rows
    _save_task_store(company_id, store)
    return rec


def _risk_dashboard_v2_enrichment_by_customer(company_id) -> dict:
    """
    Đọc marts/risk_dashboard_table_v2.csv nếu có (pipeline Phương Bắc / aging).
    Mart chính vẫn là risk_dashboard_table.csv — bản v2 chỉ bổ sung aging & gợi ý pipeline.
    """
    cid = str(company_id or "").strip()
    if not cid:
        return {}
    p = get_company_path(cid, "marts/risk_dashboard_table_v2.csv")
    if not p.is_file():
        return {}
    try:
        raw_df = pd.read_csv(p)
        df = _normalize_mart_dataframe(raw_df)
    except Exception as e:
        print(f"[v2_enrich] read fail: {e}", flush=True)
        return {}
    if df.empty or "customer_id" not in df.columns:
        return {}
    if "snapshot_date" in df.columns:
        df = df.copy()
        df["_sd"] = pd.to_datetime(df["snapshot_date"], errors="coerce")
        df = df.sort_values("_sd", na_position="last").groupby("customer_id").last().reset_index()
    else:
        df = df.groupby("customer_id").last().reset_index()
    out = {}
    for _, row in df.iterrows():
        k = str(row.get("customer_id", "")).strip()
        if not k:
            continue
        aging_days = None
        # Ưu tiên aging_days_since_last_payment (từ gold aging pipeline).
        # Fallback: avg_delay_days (từ pipeline cũ/khác). Đều là số ngày, không phải tiền.
        for _days_col in ("aging_days_since_last_payment", "avg_delay_days"):
            if _days_col in df.columns:
                try:
                    ad = float(row.get(_days_col) or 0)
                    # Sanity: 0 < ad < 9999 (sentinel) và <= 3650 (10 năm)
                    if 0 < ad < 9999 and ad <= 3650:
                        aging_days = int(ad)
                        break
                except (TypeError, ValueError):
                    pass
        lpd = row.get("last_payment_date")
        if lpd is None or (isinstance(lpd, float) and pd.isna(lpd)):
            lpd_s = None
        else:
            lpd_s = str(lpd).strip()
            if not lpd_s or lpd_s.lower() == "nan":
                lpd_s = None
        sug = ""
        if "suggested_action" in df.columns and row.get("suggested_action") is not None:
            sug = str(row.get("suggested_action") or "").strip()
        src = ""
        if "risk_source" in df.columns and row.get("risk_source") is not None:
            src = str(row.get("risk_source") or "").strip()
        bits = [x for x in [src, sug] if x]
        out[k] = {
            "aging_days_since_last_payment": aging_days,
            "last_payment_date": lpd_s,
            "pipeline_hint": " | ".join(bits) if bits else None,
        }
    return out


def _compute_top_risk_records(df, limit):
    """Cùng logic GET /top-risk — trả list dict cho export & batch việc."""
    if df.empty:
        return []
    if "customer_id" in df.columns:
        cum_per_customer = df.groupby("customer_id").agg(
            cumulative_sales=("total_sales", "sum"),
            cumulative_payment=("total_payment", "sum"),
        ).reset_index()
        cum_per_customer["cumulative_outstanding"] = (
            cum_per_customer["cumulative_sales"] - cum_per_customer["cumulative_payment"]
        ).clip(lower=0)
    else:
        cum_per_customer = pd.DataFrame()

    latest = get_latest_per_customer(df)
    if latest.empty or "risk_score_100" not in latest.columns:
        return []

    if not cum_per_customer.empty:
        latest = latest.merge(cum_per_customer, on="customer_id", how="left")

    latest = latest.copy()
    latest["risk_score_100"] = pd.to_numeric(
        latest["risk_score_100"], errors="coerce"
    ).fillna(0)

    if "cumulative_sales" in latest.columns:
        latest = latest[latest["cumulative_sales"] > 0]

    if latest.empty:
        return []

    # Portfolio-level total outstanding — used for scope validation below.
    portfolio_outstanding = float(
        pd.to_numeric(latest.get("cumulative_outstanding", pd.Series(dtype=float)), errors="coerce")
        .fillna(0).sum()
    )

    print(
        f"[TRACE_CUSTOMER_SCOPE] rows_before_agg={len(df)}, "
        f"rows_after_latest={len(latest)}, "
        f"portfolio_outstanding_total={portfolio_outstanding:.0f}, "
        f"source_cols={list(latest.columns)}"
    )

    if "cumulative_outstanding" in latest.columns:
        max_outstanding = float(latest["cumulative_outstanding"].max())
        if max_outstanding > 0:
            latest["composite_score"] = (
                latest["risk_score_100"] / 100 * 0.5 +
                latest["cumulative_outstanding"] / max_outstanding * 0.5
            )
        else:
            latest["composite_score"] = latest["risk_score_100"] / 100
    else:
        latest["composite_score"] = latest["risk_score_100"] / 100

    # ── Zero-debt hard rule: customers with no current exposure cannot be top risk ─
    # Extract overdue_days for each customer to apply the zero-debt test.
    def _overdue_days_tmp(row) -> int:
        for col in ("aging_days_since_last_payment", "avg_delay_days"):
            v = getattr(row, col, None)
            if v is not None and not (isinstance(v, float) and pd.isna(v)):
                try:
                    vi = int(v)
                    if 0 < vi < 9999:
                        return vi
                except (TypeError, ValueError):
                    pass
        return 0

    latest["_odtmp"] = latest.apply(_overdue_days_tmp, axis=1)
    _outstanding_col = "cumulative_outstanding" if "cumulative_outstanding" in latest.columns else "outstanding"
    zero_debt_mask = (
        (pd.to_numeric(latest.get(_outstanding_col, pd.Series(0, index=latest.index)), errors="coerce").fillna(0) <= 0)
        & (latest["_odtmp"] <= 0)
    )
    if zero_debt_mask.any():
        n_zero = int(zero_debt_mask.sum())
        print(
            f"[TRACE_RISK_SEMANTIC_SPLIT] _compute_top_risk_records: capping "
            f"{n_zero} zero-debt customers (outstanding=0 AND overdue_days=0) "
            f"from top-collection-risk ranking",
            flush=True,
        )
        latest.loc[zero_debt_mask, "composite_score"] = latest.loc[
            zero_debt_mask, "composite_score"
        ].clip(upper=0.25)
    latest.drop(columns=["_odtmp"], inplace=True, errors="ignore")

    # ── Portfolio-aware display score calibration ────────────────────────────
    # Calibrate BEFORE sorting so display_risk_score_100 is ready for the response.
    # Sorting / ranking still uses raw risk_score_100 via composite_score.
    if "cumulative_outstanding" in latest.columns and "outstanding" not in latest.columns:
        latest["outstanding"] = latest["cumulative_outstanding"]
    latest = calibrate_portfolio_dataframe(latest)

    top = latest.nlargest(limit, "composite_score")

    result = []
    for idx, row in enumerate(top.itertuples(index=False), start=1):
        # Use cumulative_outstanding (actual unpaid balance = sales − payments),
        # NEVER cumulative_sales (all-time invoicing — revenue, not receivable).
        outstanding_raw = getattr(row, "cumulative_outstanding", 0)
        try:
            customer_outstanding = float(outstanding_raw or 0)
        except (ValueError, TypeError):
            customer_outstanding = 0.0
        customer_outstanding = max(customer_outstanding, 0.0)

        cid = getattr(row, "customer_id", "")
        raw_name = getattr(row, "customer_name", None)
        if raw_name is None or (isinstance(raw_name, float) and pd.isna(raw_name)):
            name = f"KH-{cid}"
        else:
            name = str(raw_name).strip() or f"KH-{cid}"

        # Use calibrated display score (never raw risk_score_100 for display)
        ai_score = float(getattr(row, "display_risk_score_100", None) or getattr(row, "risk_score_100", 0) or 0)

        print(
            f"[TRACE_CUSTOMER_SCOPE] customer_id={cid}, customer_name={name!r}, "
            f"cumulative_sales={getattr(row, 'cumulative_sales', 0):.0f}, "
            f"cumulative_outstanding={customer_outstanding:.0f}"
        )

        # ── Compute overdue via shared metric contract ────────────────────────
        row_dict = row._asdict() if hasattr(row, "_asdict") else {}
        metrics = compute_customer_receivable_metrics(
            row_dict,
            customer_id=str(cid),
            customer_name=name,
            customer_outstanding=customer_outstanding,
            portfolio_total=portfolio_outstanding,
            ai_warning_score=ai_score,
            collection_priority=0.0,
            source_function="_compute_top_risk_records",
        )

        print(
            f"[TRACE_METRIC_CONTRACT] customer_id={cid}, "
            f"overdue_status={metrics.overdue_status.value}, "
            f"overdue_amount={metrics.overdue_amount}, "
            f"dq_status={metrics.data_quality_status.value}"
        )

        if metrics.data_quality_status == DataQualityStatus.INVALID:
            # Suppress the record — do not show invalid money amounts to the user.
            continue

        # ── Determine overdue_debt for API response ───────────────────────────
        # NEVER set overdue_debt = total_debt unless every unpaid invoice is
        # confirmed past due.  Use None (unknown) when per-invoice data unavailable.
        if metrics.overdue_status == OverdueStatus.UNKNOWN:
            overdue_debt_out: int | None = None   # UI shows UNKNOWN_OVERDUE_DISPLAY
        elif metrics.overdue_status == OverdueStatus.KNOWN_ZERO:
            overdue_debt_out = 0
        else:
            # ESTIMATED: use outstanding as conservative upper-bound
            overdue_debt_out = int(customer_outstanding)

        # Legacy scope validation for backward-compat warnings
        scope = validate_customer_scope_metrics(
            customer_id=str(cid),
            customer_name=name,
            customer_outstanding=customer_outstanding,
            customer_overdue=float(metrics.overdue_amount or 0),
            portfolio_total_outstanding=portfolio_outstanding,
            risky_portfolio_debt=0.0,
            source_function="_compute_top_risk_records",
            source_columns=["cumulative_outstanding"],
        )

        result.append({
            "rank": idx,
            "customer_id": str(cid),
            "name": name,
            # total_debt = outstanding balance (sales − payments) for this customer only.
            "total_debt": int(customer_outstanding),
            # overdue_debt = None when due-date data is unavailable; 0 when no overdue confirmed;
            # int(outstanding) as conservative estimate when aging days > 0.
            "overdue_debt": overdue_debt_out,
            "overdue_status": metrics.overdue_status.value,
            "risk_score": int(ai_score),
            "data_quality_status": metrics.data_quality_status.value,
            "data_quality_warning": scope.warning_message,
            "data_quality_message": metrics.data_quality_message or None,
        })

    # Re-assign contiguous ranks after any suppressed records.
    for i, rec in enumerate(result, start=1):
        rec["rank"] = i

    return result


def _append_task_activity(target_dict, message: str):
    """Ghi nhận timeline ngắn cho task (JSON store hoặc override)."""
    msg = (message or "").strip()[:400]
    if not msg:
        return
    log = target_dict.setdefault("activity_log", [])
    if not isinstance(log, list):
        log = []
        target_dict["activity_log"] = log
    log.append({
        "at": datetime.now().isoformat(timespec="seconds"),
        "text": msg,
    })


def _ai_rationale_customer_row(row, outstanding: float):
    rs = int(float(row.get("risk_score_100", 0) or 0))
    bullets = [f"AI phát hiện: risk score {rs}/100 trên mart"]
    if outstanding >= 1_000_000_000:
        bullets.append("Dư nợ > 1 tỷ — ưu tiên thu hồi ngay")
    elif outstanding >= 200_000_000:
        bullets.append("Dư nợ đáng kể — cần xác nhận lịch thanh toán")
    if rs >= 90:
        bullets.append("Rủi ro rất cao — xem xét tạm khóa bán chịu / chặn giao")
    if rs >= 70:
        bullets.append("Thanh toán & gap cần theo dõi sát (rule mart)")
    return bullets


def _build_synthetic_tasks(df):
    """Việc gợi ý từ mart (chưa gộp custom / override)."""
    if df.empty:
        return []

    tasks = []

    cum_per_customer = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum_per_customer["outstanding"] = (
        cum_per_customer["cumulative_sales"] - cum_per_customer["cumulative_payment"]
    ).clip(lower=0)

    latest = get_latest_per_customer(df)
    if latest.empty:
        return []

    latest = latest.merge(
        cum_per_customer[["customer_id", "outstanding"]],
        on="customer_id",
        how="left",
    )

    def _safe_name(row):
        name = row.get("customer_name")
        if name is None or (isinstance(name, float) and pd.isna(name)):
            return f"KH-{row['customer_id']}"
        s = str(name).strip()
        return s if s else f"KH-{row['customer_id']}"

    def _fmt_amount(value):
        v = float(value)
        if v >= 1e9:
            return f"{v / 1e9:.2f} tỷ"
        if v >= 1e6:
            return f"{v / 1e6:.0f} triệu"
        return f"{v:,.0f}"

    big_debt = latest[latest["outstanding"] > 1_000_000_000].nlargest(2, "outstanding")
    for _, row in big_debt.iterrows():
        name = _safe_name(row)
        short_name = name[:30] + ("..." if len(name) > 30 else "")
        customer_id = str(row.get("customer_id") or "").strip() or None
        tasks.append({
            "id": f"t1_{row['customer_id']}",
            "icon": "alert-circle",
            "title": f"Xử lý công nợ của {short_name}",
            "description": f"Outstanding cao - rủi ro {int(row.get('risk_score_100', 0))}/100",
            "amount": _fmt_amount(row["outstanding"]),
            "priority": "Cao",
            "customer_id": customer_id,
            "customer_name": short_name,
            "reason": f"Công nợ phải thu lớn, risk score {int(row.get('risk_score_100', 0))}/100 — cần xử lý sớm.",
            "due_at": "Trong ngày làm việc",
            "assignee": "Chưa gán",
            "status": "Chờ xử lý",
            "ai_rationale": _ai_rationale_customer_row(row, float(row["outstanding"])),
        })

    medium_debt = latest[
        (latest["outstanding"] >= 200_000_000) &
        (latest["outstanding"] <= 1_000_000_000) &
        (latest["risk_score_100"] >= 70)
    ].nlargest(2, "outstanding")
    for _, row in medium_debt.iterrows():
        name = _safe_name(row)
        short_name = name[:30] + ("..." if len(name) > 30 else "")
        customer_id = str(row.get("customer_id") or "").strip() or None
        tasks.append({
            "id": f"t2_{row['customer_id']}",
            "icon": "mail",
            "title": f"Gửi email nhắc nợ cho {short_name}",
            "description": "Cần liên hệ khẩn",
            "amount": _fmt_amount(row["outstanding"]),
            "priority": "Cao",
            "customer_id": customer_id,
            "customer_name": short_name,
            "reason": "Nợ đáng kể và risk score cao — đề xuất email nhắc thanh toán có biên bản.",
            "due_at": "Trong ngày làm việc",
            "assignee": "Chưa gán",
            "status": "Chờ xử lý",
            "ai_rationale": _ai_rationale_customer_row(row, float(row["outstanding"])),
        })

    # Không sinh task vận hành nội bộ ở queue Việc cần làm.
    # Queue này chỉ chứa task thu hồi công nợ theo khách hàng (t1_*, t2_*).

    priority_order = {"Cao": 0, "Trung bình": 1, "Thấp": 2}
    tasks.sort(key=lambda t: priority_order.get(t["priority"], 99))
    return tasks


def _merge_tasks_for_response(company_id, base_tasks, limit):
    store = _load_task_store(company_id)
    overrides = store.get("overrides") or {}

    patched_base = []
    for t in base_tasks:
        tid = t["id"]
        cp = dict(t)
        o = overrides.get(tid)
        if isinstance(o, dict):
            if o.get("status"):
                cp["status"] = o["status"]
            if "assignee" in o and o.get("assignee"):
                cp["assignee"] = o["assignee"]
            if o.get("due_at"):
                cp["due_at"] = o["due_at"]
            if o.get("manager_note"):
                cp["manager_note"] = o["manager_note"]
            if o.get("activity_log") and isinstance(o["activity_log"], list):
                cp["activity_log"] = o["activity_log"]
        patched_base.append(cp)

    custom = []
    for c in store.get("custom_tasks") or []:
        if isinstance(c, dict) and c.get("id"):
            custom.append(c)

    priority_order = {"Cao": 0, "Trung bình": 1, "Thấp": 2}
    combined = custom + patched_base
    combined.sort(key=lambda t: priority_order.get(t.get("priority", "Thấp"), 99))
    return combined[:limit]


def get_latest_per_customer(df):
    if df.empty or "customer_id" not in df.columns or "month" not in df.columns:
        return pd.DataFrame()
    return df.sort_values("month").groupby("customer_id").last().reset_index()


def fmt_vnd_short(value):
    try:
        v = float(value)
        if abs(v) >= 1e9:
            return f"{v/1e9:.2f} tỷ"
        elif abs(v) >= 1e6:
            return f"{v/1e6:.0f} triệu"
        else:
            return f"{v:,.0f}"
    except Exception:
        return "—"


def _norm_vn_name(s):
    if s is None:
        return ""
    t = unicodedata.normalize("NFD", str(s).strip())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(t.lower().split())


def _risk_grade_letter(score: int) -> str:
    if score >= 85:
        return "A"
    if score >= 70:
        return "B"
    if score >= 50:
        return "C"
    return "D"


def _aging_distribution_pct(aging_days):
    """
    Phần trăm cho donut — một số tuổi nợ duy nhất từ mart v2; gom vào đúng bucket.
    """
    if aging_days is None:
        return {"b0_30": 25.0, "b31_60": 25.0, "b61_90": 25.0, "b91": 25.0}
    try:
        d = float(aging_days)
    except (TypeError, ValueError):
        d = 0
    if d >= 5000:
        d = 120
    out = {"b0_30": 0.0, "b31_60": 0.0, "b61_90": 0.0, "b91": 0.0}
    if d <= 30:
        out["b0_30"] = 100.0
    elif d <= 60:
        out["b31_60"] = 100.0
    elif d <= 90:
        out["b61_90"] = 100.0
    else:
        out["b91"] = 100.0
    return out


def _ar_industry_bucket_vn(customer_name) -> str:
    """Delegate to shared industry_intelligence service."""
    return keyword_bucket_vn(customer_name or "")


def _ar_aging_days_for_row(row, customer_id: str, aging_by_cid: dict, use_enrich: bool) -> float:
    cid = str(customer_id or "").strip()
    if use_enrich and cid and aging_by_cid:
        raw = aging_by_cid.get(cid)
        if raw is not None:
            try:
                ad = float(raw)
                if 0 < ad < 5000:
                    return ad
            except (TypeError, ValueError):
                pass
    mnp = pd.to_numeric(row.get("months_no_payment_3m"), errors="coerce")
    mnp_f = 0.0 if pd.isna(mnp) else float(mnp)
    return max(0.0, mnp_f * 30.0)


def _ar_days_to_bucket_code(d: float) -> str:
    if d <= 30:
        return "b0_30"
    if d <= 60:
        return "b31_60"
    if d <= 90:
        return "b61_90"
    return "b91"


def _ar_build_aging_stack_monthly(df: pd.DataFrame, aging_by_cid: dict, months_limit: int = 12):
    """Xếp chồng tuổi nợ theo tháng từ mart (gap tháng + tháng cuối ưu tiên aging v2)."""
    if df.empty or "month" not in df.columns:
        return []
    months = _safe_sorted_months_list(df)
    if len(months) > int(months_limit):
        months = months[-int(months_limit) :]
    if not months:
        return []
    last_m = months[-1]
    out = []
    for m in months:
        use_e = m == last_m
        sub = df[df["month"] == m]
        b = {"b0_30": 0.0, "b31_60": 0.0, "b61_90": 0.0, "b91": 0.0}
        for _, row in sub.iterrows():
            gap_raw = pd.to_numeric(row.get("collection_gap"), errors="coerce")
            gap = 0.0 if pd.isna(gap_raw) else max(0.0, float(gap_raw))
            if gap <= 0:
                continue
            cid = str(row.get("customer_id") or "").strip()
            d = _ar_aging_days_for_row(row, cid, aging_by_cid or {}, use_enrich=use_e)
            bk = _ar_days_to_bucket_code(d)
            b[bk] += gap / 1e9
        out.append(
            {
                "month": str(m),
                "b0_30": round(_finite_num(b["b0_30"], 0.0), 2),
                "b31_60": round(_finite_num(b["b31_60"], 0.0), 2),
                "b61_90": round(_finite_num(b["b61_90"], 0.0), 2),
                "b91": round(_finite_num(b["b91"], 0.0), 2),
            }
        )
    return out


def _ar_recoverability_from_latest(latest: pd.DataFrame, merged_cum, total_outstanding: float):
    """Khả năng thu hồi theo nhóm risk_level — xác suất suy ra từ điểm rủi ro trung bình nhóm."""
    if latest.empty or total_outstanding <= 0 or "risk_level" not in latest.columns:
        return []
    if "outstanding" in latest.columns:
        work = latest.copy()
    else:
        work = latest.merge(merged_cum[["customer_id", "outstanding"]], on="customer_id", how="left")
    work = work[work["outstanding"] > 0].copy()
    if work.empty:
        return []
    work["risk_level"] = work["risk_level"].astype(str).str.upper().str.strip()
    work["risk_score_100"] = pd.to_numeric(work["risk_score_100"], errors="coerce").fillna(0)
    label_map = {
        "LOW": ("Cao (nhóm A)", "#22c55e"),
        "MEDIUM": ("Trung bình (nhóm B)", "#eab308"),
        "HIGH": ("Thấp (nhóm C)", "#ef4444"),
    }
    order = ["LOW", "MEDIUM", "HIGH"]
    segs = []
    for lv in order:
        chunk = work[work["risk_level"] == lv]
        if chunk.empty:
            continue
        amt = _finite_num(float(chunk["outstanding"].sum()), 0.0)
        mean_rs = _finite_num(float(chunk["risk_score_100"].mean()), 0.0)
        prob = int(round(max(12, min(94, 100 - mean_rs * 0.82))))
        name, color = label_map[lv]
        segs.append(
            {
                "code": lv,
                "label": name,
                "probability": prob,
                "billion": round(_finite_num(amt / 1e9, 0.0), 2),
                "color": color,
            }
        )
    return segs


def _ar_industry_breakdown_latest(latest: pd.DataFrame, merged_cum, top_n: int = 8):
    if latest.empty:
        return []
    if "outstanding" in latest.columns:
        work = latest
    else:
        work = latest.merge(merged_cum[["customer_id", "outstanding"]], on="customer_id", how="left")
    result = build_industry_debt_groups(work)
    return [
        {
            "label":   g["industry_name"],
            "billion": round(_finite_num(g["total_outstanding"] / 1e9, 0.0), 2),
            "percent": g["percentage_of_portfolio"],
        }
        for g in result["groups"][:top_n]
    ]


def _ar_forecast_billion_and_confidence(df: pd.DataFrame):
    """Giống GET /cashflow-forecast — tổng 30 ngày (≈ 1 tháng) và confidence."""
    if df.empty or "month" not in df.columns or "total_payment" not in df.columns:
        return 0.0, 0
    monthly_payment = df.groupby("month")["total_payment"].sum().sort_index()
    if len(monthly_payment) < 2:
        return 0.0, 0
    recent_n = min(3, len(monthly_payment))
    recent_months = monthly_payment.tail(recent_n)
    avg_monthly_payment = _finite_num(float(recent_months.mean()), 0.0)
    total_b = round(_finite_num(avg_monthly_payment / 1e9, 0.0), 2)
    if len(monthly_payment) >= 3:
        last_3 = monthly_payment.tail(3)
        mean_val = _finite_num(float(last_3.mean()), 0.0)
        std_val = _finite_num(float(last_3.std()), 0.0)
        if mean_val > 0:
            cv = std_val / mean_val
            cv = _finite_num(cv, 0.0)
            confidence = int(max(60, min(95, 95 - cv * 70)))
        else:
            confidence = 60
    else:
        confidence = 70
    return total_b, confidence


def _ar_aging_insight_vn(stack: list) -> str:
    if len(stack) < 2:
        return "Theo dõi phân bổ tuổi nợ trên mart theo từng tháng."
    last = stack[-1]
    prev = stack[-2]
    b91_now = float(last.get("b91") or 0)
    b91_prev = float(prev.get("b91") or 0)
    if b91_prev > 1e-6:
        ch = (b91_now - b91_prev) / b91_prev * 100
        if ch > 5:
            return (
                f"Nợ trên 90 ngày tăng khoảng {ch:.0f}% so với tháng liền trước — ưu tiên xử lý nhóm rủi ro cao."
            )
        if ch < -5:
            return f"Nợ trên 90 ngày giảm ~{abs(ch):.0f}% so với tháng trước — tiếp tục duy trì nhịp thu."
    if b91_now >= max(0.5, 0.55 * sum(float(last.get(k) or 0) for k in ("b0_30", "b31_60", "b61_90", "b91"))):
        return "Tỷ trọng nợ >90 ngày đang cao — rà soát cam kết thanh toán và leo thang nhóm C."
    return "Phân bổ tuổi nợ ổn định tương đối — tập trung khách có xu hướng risk tăng trong 7 kỳ."


def _risk_score_series_7(df: pd.DataFrame, customer_id: str):
    """7 điểm risk theo lịch sử tháng mart (đoạn cuối)."""
    if df.empty or "customer_id" not in df.columns or "month" not in df.columns:
        return []
    sub = df[df["customer_id"].astype(str) == str(customer_id)].sort_values("month")
    if sub.empty or "risk_score_100" not in sub.columns:
        return []
    vals = pd.to_numeric(sub["risk_score_100"], errors="coerce").fillna(0).astype(int).tolist()
    if not vals:
        return []
    if len(vals) >= 7:
        return [int(x) for x in vals[-7:]]
    pad_n = 7 - len(vals)
    padded = [int(vals[0])] * pad_n + [int(x) for x in vals]
    return padded[-7:]


def _customer_sla_days_from_tasks(merged_tasks, customer_full_name: str):
    cn = _norm_vn_name(customer_full_name)
    best = 0
    for t in merged_tasks:
        raw = t.get("customer_name")
        if not raw:
            continue
        tn = _norm_vn_name(str(raw))
        if not tn:
            continue
        if not (cn.startswith(tn) or tn.startswith(cn[: min(len(cn), max(8, len(tn)))]) or tn in cn):
            continue
        od = _sla_days_overdue_py(t.get("due_at"))
        if od is not None:
            best = max(best, od)
    return int(best) if best > 0 else None


def _count_customers_with_gap(df: pd.DataFrame, month_val) -> int:
    sub = df[df["month"] == month_val]
    if sub.empty or "collection_gap" not in sub.columns:
        return 0
    cg = pd.to_numeric(sub["collection_gap"], errors="coerce").fillna(0)
    return int((cg > 0).sum())


def _recovery_week_metrics(df: pd.DataFrame):
    """Ước thu tuần = 7/30 × chênh lệch thanh toán tích lũy tháng gần nhất so với tháng trước."""
    if df.empty or "month" not in df.columns or "customer_id" not in df.columns:
        return 0, 0.0, 0.0, None, None
    if "total_payment" not in df.columns:
        return 0, 0.0, 0.0, None, None
    months = sorted(df["month"].unique())
    if len(months) < 2:
        return 0, 0.0, 0.0, None, None
    m_last = months[-1]
    m_prev = months[-2]
    last = df[df["month"] == m_last].drop_duplicates("customer_id").set_index("customer_id")["total_payment"]
    prev_s = df[df["month"] == m_prev].drop_duplicates("customer_id").set_index("customer_id")["total_payment"]
    prev = prev_s.reindex(last.index).fillna(0)
    delta = (pd.to_numeric(last, errors="coerce").fillna(0) - pd.to_numeric(prev, errors="coerce").fillna(0)).clip(lower=0)
    recovery_month = float(delta.sum())
    week_now = recovery_month * (7.0 / 30.0)
    week_prev = 0.0
    if len(months) >= 3:
        m_prev2 = months[-3]
        mid = df[df["month"] == m_prev].drop_duplicates("customer_id").set_index("customer_id")["total_payment"]
        old = df[df["month"] == m_prev2].drop_duplicates("customer_id").set_index("customer_id")["total_payment"]
        old = old.reindex(mid.index).fillna(0)
        d2 = (pd.to_numeric(mid, errors="coerce").fillna(0) - pd.to_numeric(old, errors="coerce").fillna(0)).clip(lower=0)
        week_prev = float(d2.sum()) * (7.0 / 30.0)
    pct = 0.0
    if week_prev > 1e-6:
        pct = round((week_now - week_prev) / week_prev * 100, 1)
    return recovery_month, week_now, week_prev, pct, m_last


def _sync_age_seconds(mtime: datetime) -> int:
    return max(0, int((datetime.now() - mtime).total_seconds()))


def _vn_relative_past(seconds: int) -> str:
    if seconds < 45:
        return "vừa xong"
    if seconds < 3600:
        m = max(1, seconds // 60)
        return f"cách đây {m} phút"
    if seconds < 86400:
        h = max(1, seconds // 3600)
        return f"cách đây {h} giờ"
    d = max(1, seconds // 86400)
    return f"cách đây {d} ngày"


def _risk_explain_global_drivers(df: pd.DataFrame):
    latest = get_latest_per_customer(df)
    if latest.empty or "risk_score_100" not in latest.columns:
        return []
    rs = pd.to_numeric(latest["risk_score_100"], errors="coerce").fillna(0)
    high = latest.loc[rs >= 70]
    low = latest.loc[rs < 40]
    if high.empty:
        high = latest.nlargest(max(3, len(latest) // 4), "risk_score_100")
    if low.empty:
        low = latest
    drivers = []
    specs = [
        ("collection_gap", "Dư nợ / khoảng thu (gap)", True),
        ("months_no_payment_3m", "Tháng không thanh toán (3M)", True),
        ("payment_ratio_3m_avg", "Tỷ lệ thanh toán TB (3M)", False),
        ("risk_probability", "Xác suất rủi ro mô hình", True),
    ]
    for col, title, higher_worse in specs:
        if col not in latest.columns:
            continue
        mh = pd.to_numeric(high[col], errors="coerce").mean()
        ml = pd.to_numeric(low[col], errors="coerce").mean()
        if pd.isna(mh) or pd.isna(ml):
            continue
        gap = float(mh - ml)
        denom = abs(float(ml)) + 1e-6
        rel = abs(gap) / denom if denom > 1e-6 else abs(gap)
        impact = min(100, 35 + min(65, rel * 25))
        worse_phrase = "cao hơn" if gap > 0 else "thấp hơn"
        if col == "collection_gap":
            diff_s = fmt_vnd_short(abs(gap))
        else:
            diff_s = f"{abs(gap):.4f}"
        drivers.append({
            "factor": title,
            "impact_score": round(impact, 0),
            "summary": (
                f"Nhóm rủi ro cao có «{title}» {worse_phrase} nhóm an toàn "
                f"(chênh lệch TB ~{diff_s})."
            ),
        })
    drivers.sort(key=lambda x: -x["impact_score"])
    return drivers[:5]


def _risk_explain_customer(df: pd.DataFrame, customer_id: str):
    latest = get_latest_per_customer(df)
    if latest.empty:
        return None
    latest = latest[latest["customer_id"].astype(str) == str(customer_id)]
    if latest.empty:
        return None
    row = latest.iloc[0]
    pop = get_latest_per_customer(df)
    factors = []
    specs = [
        ("collection_gap", "Áp lực nợ (gap)", True, True),
        ("months_no_payment_3m", "Tháng chưa thanh toán (3M)", True, False),
        ("payment_ratio_3m_avg", "Tỷ lệ thanh toán 3M", False, False),
        ("risk_probability", "Xác suất ML", True, False),
    ]
    for col, label, higher_worse, use_vnd in specs:
        if col not in pop.columns:
            continue
        ser = pd.to_numeric(pop[col], errors="coerce").fillna(0)
        p75 = float(ser.quantile(0.75))
        v = float(pd.to_numeric(row.get(col), errors="coerce") or 0)
        if higher_worse:
            bar = min(100, max(8, int(40 + (v / (p75 + 1e-6)) * 45))) if p75 > 0 else min(100, max(8, int(v / 1e8)))
        else:
            bar = min(100, max(8, int((1 - min(v, 1.2)) * 100)))
        hint = fmt_vnd_short(v) if use_vnd else f"{v:.3f}"
        factors.append({"label": label, "bar": bar, "value_hint": hint})
    factors.sort(key=lambda x: -x["bar"])
    name = row.get("customer_name")
    if name is None or (isinstance(name, float) and pd.isna(name)):
        name = f"KH-{customer_id}"
    return {
        "customer_id": str(customer_id),
        "name": str(name).strip(),
        "risk_score": int(pd.to_numeric(row.get("risk_score_100"), errors="coerce") or 0),
        "factors": factors[:6],
        "caption": (
            f"Điểm risk {int(pd.to_numeric(row.get('risk_score_100'), errors='coerce') or 0)} "
            "phản ánh mức nợ, hành vi thanh toán và xác suất mô hình trên mart."
        ),
    }


@dashboard_bp.route("/mart-meta", methods=["GET"])
def get_mart_meta():
    """Metadata mart CSV — freshness cho Command Center."""
    user, err = _require_auth()
    if err:
        return err

    cid = user["company_id"]
    p, using_demo = _resolve_mart_csv_path(cid, user.get("role"))

    if not p:
        return jsonify({
            "ok": True,
            "data": {
                "filename": None,
                "last_updated_at": None,
                "last_updated_label": None,
                "age_seconds": None,
                "relative_sync_label": None,
                "server_time_iso": datetime.now().isoformat(),
                "status": "Chưa có mart",
                "using_demo_mart": False,
            },
        })

    try:
        mtime = datetime.fromtimestamp(p.stat().st_mtime)
    except OSError:
        mtime = None
    label = mtime.strftime("%d/%m/%Y %H:%M") if mtime else None
    status_txt = "Hợp lệ (đang dùng mart mẫu trong repo)" if using_demo else "Hợp lệ"
    age_s = _sync_age_seconds(mtime) if mtime else None
    rel = _vn_relative_past(age_s) if age_s is not None else None
    return jsonify({
        "ok": True,
        "data": {
            "filename": p.name,
            "last_updated_at": mtime.isoformat() if mtime else None,
            "last_updated_label": label,
            "age_seconds": age_s,
            "relative_sync_label": rel,
            "server_time_iso": datetime.now().isoformat(),
            "status": status_txt,
            "using_demo_mart": using_demo,
        },
    })


@dashboard_bp.route("/tenant/status", methods=["GET"])
def get_tenant_status():
    """Trạng thái lifecycle tenant + onboarding (đồng bộ từ disk)."""
    user, err = _require_auth()
    if err:
        return err

    cid = user.get("company_id")
    if not cid:
        return jsonify({"ok": False, "message": "User không thuộc công ty"}), 403

    try:
        ensure_company_workspace(str(cid))
    except Exception:
        pass

    payload = get_safe_tenant_payload(str(cid))
    if payload.get("tenant_status") == "ACTIVE":
        print(f"[ai_command_center] mart available — {cid}")
    return jsonify({"ok": True, "data": payload})


@dashboard_bp.route("/kpi", methods=["GET"])
def get_kpi():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({
            "ok": True,
            "data": {
                "revenue": {"value": "0", "trend": 0, "sparkline": []},
                "debt": {"value": "0", "trend": 0, "sparkline": []},
                "overdue_rate": {"value": "0%", "trend": 0, "sparkline": []},
                "high_risk_count": {"value": 0, "trend": 0, "sparkline": []},
                "expected_loss": {"value": "0", "trend": 0, "sparkline": []},
            },
            "message": "Chưa có dữ liệu",
        })

    latest = get_latest_per_customer(df)

    # ✅ Doanh thu = TỔNG TÍCH LŨY tất cả tháng
    total_cumulative_sales = float(df["total_sales"].sum()) if "total_sales" in df else 0

    # ✅ Công nợ phải thu = collection_gap của tháng cuối (đã là cumulative outstanding)
    outstanding_debt_raw = latest["collection_gap"].sum() if "collection_gap" in latest else 0
    outstanding_debt = max(float(outstanding_debt_raw), 0)

    high_risk = int((latest["risk_score_100"] > 70).sum()) if "risk_score_100" in latest else 0

    # ✅ Tỷ lệ nợ chưa thu = outstanding / cumulative_sales (đúng nghiệp vụ)
    if total_cumulative_sales > 0:
        overdue_rate = (outstanding_debt / total_cumulative_sales) * 100
    else:
        overdue_rate = 0
    overdue_rate = min(max(overdue_rate, 0), 100)

    expected_loss = 0
    if "risk_probability" in latest and "collection_gap" in latest:
        positive_gap = latest["collection_gap"].clip(lower=0)
        expected_loss = float((positive_gap * latest["risk_probability"]).sum())

    monthly_sales = []
    monthly_debt = []
    monthly_overdue_rate = []
    monthly_high_risk = []
    monthly_expected_loss = []

    trend_revenue = 0.0
    trend_debt = 0.0
    trend_overdue = 0.0
    trend_high_risk = 0.0
    trend_loss = 0.0

    gran = _detect_dataset_granularity(df)
    can_compare = gran["can_compare"]  # False với annual_snapshot / monthly_snapshot
    m_last_kpi = gran["latest_month"]
    m_prev_kpi = gran["prev_month"]

    if "month" in df.columns:
        if "total_sales" in df.columns:
            ms = df.groupby("month")["total_sales"].sum().sort_index().tail(7)
            monthly_sales = [round(float(v) / 1e9, 2) for v in ms.values]
            if can_compare and len(ms) >= 2:
                trend_revenue = _calc_trend(float(ms.iloc[-1]), float(ms.iloc[-2]))

        if "collection_gap" in df.columns:
            md = df.groupby("month")["collection_gap"].apply(
                lambda x: max(x.sum(), 0)
            ).sort_index().tail(7)
            monthly_debt = [round(float(v) / 1e9, 2) for v in md.values]
            if can_compare and len(md) >= 2:
                trend_debt = _calc_trend(float(md.iloc[-1]), float(md.iloc[-2]))

        if "total_sales" in df.columns and "collection_gap" in df.columns:
            tmp = df.groupby("month").agg(
                ts=("total_sales", "sum"),
                cg=("collection_gap", "sum"),
            ).sort_index().tail(7)
            tmp["cum_ts"] = tmp["ts"].cumsum()
            tmp["cg_pos"] = tmp["cg"].clip(lower=0)
            tmp["rate"] = (tmp["cg_pos"] / tmp["cum_ts"].replace(0, 1) * 100).clip(lower=0, upper=100)
            monthly_overdue_rate = [round(float(v), 1) for v in tmp["rate"].values]
            if can_compare and len(tmp) >= 2:
                trend_overdue = round(
                    float(tmp["rate"].iloc[-1]) - float(tmp["rate"].iloc[-2]), 1
                )

        if "risk_score_100" in df.columns:
            mhr = df[df["risk_score_100"] > 70].groupby("month").size().sort_index().tail(7)
            monthly_high_risk = [int(v) for v in mhr.values]
            if can_compare and len(mhr) >= 2:
                trend_high_risk = _calc_trend(float(mhr.iloc[-1]), float(mhr.iloc[-2]))

        if "risk_probability" in df.columns and "collection_gap" in df.columns:
            df_tmp = df.copy()
            df_tmp["loss"] = df_tmp["collection_gap"].clip(lower=0) * df_tmp["risk_probability"]
            mel = df_tmp.groupby("month")["loss"].sum().sort_index().tail(7)
            monthly_expected_loss = [round(float(v) / 1e6, 0) for v in mel.values]
            if can_compare and len(mel) >= 2:
                trend_loss = _calc_trend(float(mel.iloc[-1]), float(mel.iloc[-2]))

    return jsonify({
        "ok": True,
        "data": {
            "revenue": {
                "value": fmt_vnd_short(total_cumulative_sales),
                "trend": trend_revenue,
                "sparkline": monthly_sales,
            },
            "debt": {
                "value": fmt_vnd_short(outstanding_debt),
                "trend": trend_debt,
                "sparkline": monthly_debt,
            },
            "overdue_rate": {
                "value": f"{overdue_rate:.1f}%",
                "trend": trend_overdue,
                "sparkline": monthly_overdue_rate,
            },
            "high_risk_count": {
                "value": high_risk,
                "trend": trend_high_risk,
                "sparkline": monthly_high_risk,
            },
            "expected_loss": {
                "value": fmt_vnd_short(expected_loss),
                "trend": trend_loss,
                "sparkline": monthly_expected_loss,
            },
        },
        "meta": {
            "latest_month": m_last_kpi,
            "prev_month": m_prev_kpi,
            "period_type": gran["period_type"],
            "year": gran["year"],
            "can_compare": can_compare,
            "insufficient_data": gran["insufficient_data"],
        },
    })


# ═══════════════════════════════════════════════════════════
# ENDPOINT 2: Debt Trend (FIXED - tháng riêng / tháng riêng)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/debt-trend", methods=["GET"])
def get_debt_trend():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty or "month" not in df.columns:
        return jsonify({"ok": True, "data": []})

    months = _safe_int(request.args.get("months", "12"), 12)

    # Aggregate theo tháng (cộng dồn từ tất cả customer trong tháng đó)
    monthly = df.groupby("month").agg(
        sales=("total_sales", "sum"),
        cum_gap=("collection_gap", "sum"),
    ).reset_index().sort_values("month")

    # ✅ Tách "gap riêng tháng" từ cumulative gap (lấy diff)
    # Vì collection_gap trong CSV là cumulative, lấy diff để được gap riêng từng tháng
    monthly["gap_this_month"] = monthly["cum_gap"].diff()
    # Tháng đầu tiên không có diff → dùng giá trị gốc
    monthly.loc[monthly.index[0], "gap_this_month"] = monthly.loc[monthly.index[0], "cum_gap"]

    # ✅ Overdue rate = gap riêng tháng / sales riêng tháng
    monthly["overdue_rate"] = (
        monthly["gap_this_month"].clip(lower=0) / monthly["sales"].replace(0, 1) * 100
    ).clip(lower=0, upper=100).round(1)

    # Lấy N tháng cuối
    monthly = monthly.tail(months)

    # Convert sang đơn vị tỷ
    result = []
    for _, row in monthly.iterrows():
        result.append({
            "month": str(row["month"]),
            "total_debt": round(float(row["sales"]) / 1e9, 2),                          # Doanh thu tháng
            "overdue_debt": round(float(max(row["gap_this_month"], 0)) / 1e9, 2),       # Phát sinh nợ tháng
            "overdue_rate": float(row["overdue_rate"]),
        })

    return jsonify({"ok": True, "data": result})


# ═══════════════════════════════════════════════════════════
# ENDPOINT 3: Top 5 KH (FIXED v3 - Composite Score)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/top-risk", methods=["GET"])
def get_top_risk():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    limit = _safe_int(request.args.get("limit", "5"), 5)
    result = _compute_top_risk_records(df, limit)
    return jsonify({"ok": True, "data": result})
# ═══════════════════════════════════════════════════════════
# ENDPOINT 4: Debt Distribution by Risk Level (donut chart)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/debt-distribution", methods=["GET"])
def get_debt_distribution():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({"ok": True, "total_billion": 0, "data": []})

    # Outstanding tích lũy mỗi customer
    cum_per_customer = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum_per_customer["outstanding"] = (
        cum_per_customer["cumulative_sales"] - cum_per_customer["cumulative_payment"]
    ).clip(lower=0)

    # Lấy risk_level mới nhất của mỗi customer
    latest = get_latest_per_customer(df)
    if latest.empty:
        return jsonify({"ok": True, "total_billion": 0, "data": []})

    # Apply calibrated display scores → derive calibrated risk level for donut
    if "outstanding" not in latest.columns:
        latest = latest.copy()
        latest["outstanding"] = 0.0
    latest = calibrate_portfolio_dataframe(latest)

    # Map calibrated band → uppercase risk level (LOW/MEDIUM/HIGH)
    latest["_calibrated_risk_level"] = latest["display_risk_band"].map(_BAND_TO_RISK_LEVEL).fillna("LOW")

    # Fall back to raw risk_level when calibration column is absent
    if "risk_level" not in latest.columns:
        latest["risk_level"] = latest["_calibrated_risk_level"]

    merged = latest[["customer_id", "_calibrated_risk_level"]].rename(
        columns={"_calibrated_risk_level": "risk_level"}
    ).merge(
        cum_per_customer[["customer_id", "outstanding"]],
        on="customer_id",
        how="left"
    )

    # Group theo calibrated risk_level
    grouped = merged.groupby("risk_level")["outstanding"].sum()
    total = _finite_num(float(grouped.sum()), 0.0)

    # Map risk_level → label hiển thị (UPPERCASE keys)
    label_map = {
        "LOW": ("Nhóm A", "Tốt", "#10b981"),
        "MEDIUM": ("Nhóm B", "Trung bình", "#f59e0b"),
        "HIGH": ("Nhóm C", "Rủi ro cao", "#f43f5e"),
    }

    # Đảm bảo thứ tự A → B → C dù data có thiếu nhóm nào
    order = ["LOW", "MEDIUM", "HIGH"]
    result = []
    for level in order:
        amount = _finite_num(float(grouped.get(level, 0)), 0.0)
        name, desc, color = label_map[level]
        pct = round(_finite_num(amount / total * 100, 0.0), 1) if total > 0 else 0.0
        result.append({
            "name": name,
            "description": desc,
            "color": color,
            "value_billion": round(_finite_num(amount / 1e9, 0.0), 2),
            "percent": pct,
        })

    return jsonify({
        "ok": True,
        "total_billion": round(_finite_num(total / 1e9, 0.0), 2),
        "data": result,
    })


@dashboard_bp.route("/receivables-overview", methods=["GET"])
def get_receivables_overview():
    """
    Dashboard 'Công nợ phải thu' — KPI + aging stack + ngành + khả năng thu hồi từ mart công ty.
    """
    user, err = _require_auth()
    if err:
        return err

    months_arg = _safe_int(request.args.get("months", "12"), 12)
    months_limit = max(3, min(24, months_arg))

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({
            "ok": True,
            "data": {
                "kpis": {
                    "total_ar_billion": 0,
                    "total_ar_trend_pct": 0.0,
                    "overdue_90_plus_billion": 0,
                    "overdue_90_trend_pct": 0.0,
                    "recovery_week_billion": 0,
                    "recovery_week_trend_pct": 0.0,
                    "ai_high_risk_count": 0,
                    "ai_high_risk_delta": 0,
                    "sla_debt_billion": 0,
                    "sla_customers": 0,
                    "forecast_30d_billion": 0,
                    "forecast_confidence": 0,
                },
                "aging_stack": [],
                "recoverability": [],
                "industry_breakdown": [],
                "aging_insight": "Chưa có dữ liệu mart.",
                "meta": {"latest_month": None, "prev_month": None, "customer_count": 0, "handler_version": "receivables-overview-20260207"},
            },
        })

    enrich = _risk_dashboard_v2_enrichment_by_customer(user["company_id"])
    aging_by_cid = {}
    for cid_k, ex in (enrich or {}).items():
        raw = ex.get("aging_days_since_last_payment")
        if raw is not None:
            try:
                rf = float(raw)
                if not math.isnan(rf) and not math.isinf(rf):
                    aging_by_cid[str(cid_k)] = rf
            except (TypeError, ValueError):
                pass

    latest = get_latest_per_customer(df)
    cum = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum["outstanding"] = (
        cum["cumulative_sales"] - cum["cumulative_payment"]
    ).clip(lower=0)
    latest = latest.merge(cum, on="customer_id", how="left")
    latest = latest[latest["cumulative_sales"] > 0]
    latest["risk_score_100"] = pd.to_numeric(
        latest["risk_score_100"], errors="coerce"
    ).fillna(0)

    total_ar_vnd = _finite_num(
        float(pd.to_numeric(latest["outstanding"], errors="coerce").fillna(0).sum()),
        0.0,
    )
    overdue_90_vnd = 0.0
    for _, row in latest.iterrows():
        cid = str(row.get("customer_id") or "").strip()
        outst = _finite_num(row.get("outstanding"), 0.0)
        if outst <= 0:
            continue
        d = _ar_aging_days_for_row(row, cid, aging_by_cid, use_enrich=True)
        if d >= 90:
            overdue_90_vnd += outst

    merged_tasks = []
    try:
        base_t = _build_synthetic_tasks(df)
        merged_tasks = _merge_tasks_for_response(user["company_id"], base_t, 400)
    except Exception:
        merged_tasks = []

    sla_debt_vnd = 0.0
    sla_n = 0
    for _, row in latest.iterrows():
        outst = _finite_num(row.get("outstanding"), 0.0)
        if outst <= 0:
            continue
        nm = str(row.get("customer_name") or "")
        od = _customer_sla_days_from_tasks(merged_tasks, nm)
        if od is not None and od > 0:
            sla_n += 1
            sla_debt_vnd += outst

    gran_ar = _detect_dataset_granularity(df)
    can_compare_ar = gran_ar["can_compare"]
    m_last = gran_ar["latest_month"]
    m_prev = gran_ar["prev_month"]  # None khi annual_snapshot

    ar_trend = 0.0
    if can_compare_ar and "collection_gap" in df.columns and m_last is not None and m_prev is not None:
        g_last = _finite_num(
            float(pd.to_numeric(df[df["month"] == m_last]["collection_gap"], errors="coerce").sum()),
            0.0,
        )
        g_prev = _finite_num(
            float(pd.to_numeric(df[df["month"] == m_prev]["collection_gap"], errors="coerce").sum()),
            0.0,
        )
        ar_trend = _calc_trend(max(g_last, 0), max(g_prev, 0))

    over90_prev_vnd = 0.0
    if can_compare_ar and m_prev is not None:
        subp = df[df["month"] == m_prev].copy()
        for _, row in subp.iterrows():
            gap_raw = pd.to_numeric(row.get("collection_gap"), errors="coerce")
            gap = 0.0 if pd.isna(gap_raw) else max(0.0, float(gap_raw))
            if gap <= 0:
                continue
            cid = str(row.get("customer_id") or "").strip()
            d = _ar_aging_days_for_row(row, cid, {}, use_enrich=False)
            if d > 90:
                over90_prev_vnd += gap
    over90_trend = _calc_trend(overdue_90_vnd, over90_prev_vnd) if (can_compare_ar and over90_prev_vnd > 0) else 0.0

    _, week_now, _, rec_pct, _ = _recovery_week_metrics(df)
    week_now = _finite_num(week_now, 0.0)
    rec_pct = _finite_num(rec_pct, 0.0)
    forecast_b, forecast_conf = _ar_forecast_billion_and_confidence(df)
    forecast_b = _finite_num(forecast_b, 0.0)
    forecast_conf = int(_finite_num(forecast_conf, 0))

    high_now = int((latest["risk_score_100"] > 70).sum())
    high_prev = 0
    if can_compare_ar and m_prev is not None and "risk_score_100" in df.columns:
        subp = df[df["month"] == m_prev].drop_duplicates("customer_id", keep="last")
        high_prev = int((pd.to_numeric(subp["risk_score_100"], errors="coerce").fillna(0) > 70).sum())
    high_delta = int(high_now - high_prev) if can_compare_ar else 0

    aging_stack = _ar_build_aging_stack_monthly(df, aging_by_cid, months_limit=months_limit)
    aging_insight = _ar_aging_insight_vn(aging_stack)

    recoverability = _ar_recoverability_from_latest(latest, cum, total_ar_vnd)
    industry = _ar_industry_breakdown_latest(latest, cum, top_n=8)

    cust_n = int(len(latest))

    return jsonify({
        "ok": True,
        "data": {
            "kpis": {
                "total_ar_billion": round(_finite_num(total_ar_vnd / 1e9, 0.0), 2),
                "total_ar_trend_pct": _finite_num(ar_trend, 0.0),
                "overdue_90_plus_billion": round(_finite_num(overdue_90_vnd / 1e9, 0.0), 2),
                "overdue_90_trend_pct": round(_finite_num(over90_trend, 0.0), 1),
                "recovery_week_billion": round(_finite_num(max(week_now, 0) / 1e9, 0.0), 2),
                "recovery_week_trend_pct": _finite_num(rec_pct, 0.0),
                "ai_high_risk_count": high_now,
                "ai_high_risk_delta": high_delta,
                "sla_debt_billion": round(_finite_num(sla_debt_vnd / 1e9, 0.0), 2),
                "sla_customers": sla_n,
                "forecast_30d_billion": round(forecast_b, 2),
                "forecast_confidence": forecast_conf,
            },
            "aging_stack": aging_stack,
            "recoverability": recoverability,
            "industry_breakdown": industry,
            "aging_insight": aging_insight,
            "meta": {
                "latest_month": str(m_last) if m_last is not None else None,
                "prev_month": str(m_prev) if m_prev is not None else None,
                "period_type": gran_ar["period_type"],
                "year": gran_ar["year"],
                "can_compare": can_compare_ar,
                "customer_count": cust_n,
                "handler_version": "receivables-overview-20260207",
            },
        },
    })


# ENDPOINT 5: Alert History
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/alerts", methods=["GET"])
def get_alerts():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({"ok": True, "data": []})

    limit = _safe_int(request.args.get("limit", "10"), 10)

    alerts = []

    # Tính outstanding tích lũy mỗi customer
    cum_per_customer = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum_per_customer["outstanding"] = (
        cum_per_customer["cumulative_sales"] - cum_per_customer["cumulative_payment"]
    ).clip(lower=0)

    latest = get_latest_per_customer(df)
    if latest.empty:
        return jsonify({"ok": True, "data": []})

    latest = latest.merge(
        cum_per_customer[["customer_id", "outstanding", "cumulative_sales"]],
        on="customer_id",
        how="left"
    )

    latest_month = str(df["month"].max()) if "month" in df.columns else "2026-04"

    # RULE 1: KH outstanding > 1 tỷ + risk >= 90 → CAO
    rule1 = latest[
        (latest["outstanding"] > 1_000_000_000) &
        (latest["risk_score_100"] >= 90)
    ].nlargest(3, "outstanding")

    for _, row in rule1.iterrows():
        name = str(row.get("customer_name") or f"KH-{row['customer_id']}")
        if pd.isna(row.get("customer_name")):
            name = f"KH-{row['customer_id']}"
        out_billion = row["outstanding"] / 1e9
        alerts.append({
            "id": f"r1_{row['customer_id']}",
            "icon": "alert-circle",
            "title": f"{name[:40]}{'...' if len(name) > 40 else ''} nợ {out_billion:.2f} tỷ",
            "time": f"{latest_month} - Rủi ro cao",
            "level": "Cao",
        })

    # RULE 2: KH có overdue rate > 80%
    high_overdue = latest.copy()
    high_overdue["overdue_pct"] = (
        high_overdue["outstanding"] / high_overdue["cumulative_sales"].replace(0, 1) * 100
    )
    rule2 = high_overdue[
        (high_overdue["overdue_pct"] > 80) &
        (high_overdue["outstanding"] > 100_000_000)
    ].nlargest(2, "outstanding")

    for _, row in rule2.iterrows():
        name = str(row.get("customer_name") or f"KH-{row['customer_id']}")
        if pd.isna(row.get("customer_name")):
            name = f"KH-{row['customer_id']}"
        alerts.append({
            "id": f"r2_{row['customer_id']}",
            "icon": "alert-triangle",
            "title": f"{name[:40]}{'...' if len(name) > 40 else ''} chưa thu được {row['overdue_pct']:.0f}% công nợ",
            "time": f"{latest_month} - Cần xử lý",
            "level": "Cao",
        })

    # RULE 3: Doanh thu tháng cuối giảm
    if "month" in df.columns:
        monthly_sales = df.groupby("month")["total_sales"].sum().sort_index()
        if len(monthly_sales) >= 4:
            recent_month = float(monthly_sales.iloc[-1])
            avg_prev_3 = float(monthly_sales.iloc[-4:-1].mean())
            if avg_prev_3 > 0:
                pct_change = (recent_month - avg_prev_3) / avg_prev_3 * 100
                if pct_change < -15:
                    alerts.append({
                        "id": "r3_revenue_drop",
                        "icon": "trending-down",
                        "title": f"Doanh thu tháng giảm {abs(pct_change):.1f}% so với trung bình 3 tháng",
                        "time": f"{latest_month} - Cần theo dõi",
                        "level": "Trung bình",
                    })

    # RULE 4: Số KH rủi ro cao tăng
    if "month" in df.columns and "risk_score_100" in df.columns:
        sorted_months = sorted(df["month"].unique())
        if len(sorted_months) >= 2:
            last_month = sorted_months[-1]
            prev_month = sorted_months[-2]
            high_risk_now = ((df["month"] == last_month) & (df["risk_score_100"] > 70)).sum()
            high_risk_prev = ((df["month"] == prev_month) & (df["risk_score_100"] > 70)).sum()
            if high_risk_prev > 0:
                pct_increase = (high_risk_now - high_risk_prev) / high_risk_prev * 100
                if pct_increase > 10:
                    alerts.append({
                        "id": "r4_risk_increase",
                        "icon": "alert-triangle",
                        "title": f"Số KH rủi ro cao tăng {pct_increase:.0f}% so với tháng trước",
                        "time": f"{latest_month} - Phân tích thêm",
                        "level": "Trung bình",
                    })

    # RULE 5: Summary
    total_active = int((cum_per_customer["cumulative_sales"] > 0).sum())
    total_with_debt = int((cum_per_customer["outstanding"] > 0).sum())
    alerts.append({
        "id": "r5_summary",
        "icon": "check-circle",
        "title": f"Hệ thống đang theo dõi {total_active} KH, {total_with_debt} đang có công nợ",
        "time": f"{latest_month} - Cập nhật",
        "level": "Thấp",
    })

    # Sort: Cao trước, Trung bình giữa, Thấp cuối
    level_order = {"Cao": 0, "Trung bình": 1, "Thấp": 2}
    alerts.sort(key=lambda a: level_order.get(a["level"], 99))

    # Merge backend-persisted statuses
    try:
        from services.alert_status_service import load_alert_statuses
        statuses = load_alert_statuses(user["company_id"])
        for a in alerts:
            s = statuses.get(a["id"], {})
            a["status"] = s.get("status", "pending")
            a["resolved_at"] = s.get("resolved_at")
    except Exception as exc:
        print(f"[alerts] load_alert_statuses error: {exc}")
        for a in alerts:
            a.setdefault("status", "pending")
            a.setdefault("resolved_at", None)

    return jsonify({"ok": True, "data": alerts[:limit]})
@dashboard_bp.route("/alerts/<alert_id>/status", methods=["PATCH"])
def patch_alert_status(alert_id: str):
    """Cập nhật trạng thái xử lý của một alert và đồng bộ sang activity-timeline."""
    user, err = _require_auth()
    if err:
        return err
    cid = user.get("company_id")
    if not cid:
        return jsonify({"ok": False, "message": "User không thuộc công ty"}), 403

    body = request.get_json(force=True, silent=True) or {}
    status = str(body.get("status", "done")).strip()
    if status not in ("pending", "processing", "done"):
        return jsonify({"ok": False, "message": "status phải là pending|processing|done"}), 400

    resolved_at = body.get("resolved_at")
    try:
        from services.alert_status_service import save_alert_status
        rec = save_alert_status(str(cid), alert_id, status, resolved_at)
        print(f"[alert_status] {cid}/{alert_id} → {status}")
    except Exception as exc:
        print(f"[alert_status] save error: {exc}")
        from datetime import timezone
        rec = {
            "status": status,
            "resolved_at": resolved_at,
            "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        }

    return jsonify({"ok": True, "data": {"alert_id": alert_id, **rec}})


@dashboard_bp.route("/risk-customers", methods=["GET"])
def get_risk_customers():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({"ok": True, "data": []})

    latest = get_latest_per_customer(df)

    cum = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()

    cum["outstanding"] = (
        cum["cumulative_sales"] - cum["cumulative_payment"]
    ).clip(lower=0)
    # ── Kết nối ML model thật (bổ sung risk_score / level theo Gold + pickle) ──
    if ML_AVAILABLE and is_model_available():
        ml_scores = score_customers_with_model()
        if not ml_scores.empty:
            cum = cum.merge(
                ml_scores[
                    ["customer_id", "risk_probability", "risk_score", "risk_level"]
                ],
                on="customer_id",
                how="left",
            )
            cum["risk_probability"] = cum["risk_probability"].fillna(0.0)
            cum["risk_score"] = cum["risk_score"].fillna(0).astype(int)
            cum["risk_level"] = cum["risk_level"].fillna("Thấp")

    latest = latest.merge(cum, on="customer_id", how="left")
    latest = latest[latest["cumulative_sales"] > 0]

    latest["risk_score_100"] = pd.to_numeric(
        latest["risk_score_100"], errors="coerce"
    ).fillna(0)

    latest = latest.sort_values(
        ["risk_score_100", "outstanding"],
        ascending=[False, False]
    )

    enrich = _risk_dashboard_v2_enrichment_by_customer(user["company_id"])
    store_rc = _load_task_store(user["company_id"])
    recv_ov = store_rc.get("receivable_overrides")
    if not isinstance(recv_ov, dict):
        recv_ov = {}

    result = []
    for idx, row in enumerate(latest.itertuples(index=False), start=1):
        cid_str = str(getattr(row, "customer_id", ""))
        ex = enrich.get(cid_str) or {}
        raw_ro = recv_ov.get(cid_str)
        ro = dict(raw_ro) if isinstance(raw_ro, dict) else {}
        base_hint = str(getattr(row, "risk_hint_rule_based", ""))
        ph = ex.get("pipeline_hint")
        hint_out = base_hint
        if ph:
            if not hint_out:
                hint_out = ph
            elif str(ph) not in hint_out:
                hint_out = f"{hint_out} · {ph}"

        result.append({
            "rank": idx,
            "customer_id": cid_str,
            "name": str(getattr(row, "customer_name", "")),
            "total_sales": int(getattr(row, "cumulative_sales", 0) or 0),
            "total_payment": int(getattr(row, "cumulative_payment", 0) or 0),
            "outstanding": int(getattr(row, "outstanding", 0) or 0),
            "risk_score": int(getattr(row, "risk_score_100", 0) or 0),
            "risk_level": str(getattr(row, "risk_level", "")),
            "suggestion": str(getattr(row, "action_suggestion", "")),
            "hint": hint_out,
            "aging_days_since_last_payment": ex.get("aging_days_since_last_payment"),
            "last_payment_date": ex.get("last_payment_date"),
            "pipeline_hint": ph,
            "collection_status": str(ro.get("status") or "Chờ xử lý"),
            "assignee": str(ro.get("assignee") or ""),
        })
    return jsonify({"ok": True, "data": result})


@dashboard_bp.route("/customer-directory", methods=["GET"])
def get_customer_directory():
    """
    Danh sách KH / công nợ cho UI đầy đủ: KPI (mart), top 5 xử lý ngay, bảng + trường cho drawer.
    Đồng bộ logic với GET /risk-customers; KPI tính từ cùng bảng mart snapshot theo tháng.
    """
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({
            "ok": True,
            "data": {
                "kpis": {
                    "overdue_customers": {"count": 0, "delta_vs_prev_month": 0},
                    "total_debt": {"vnd": 0, "label": "0", "delta_vnd": 0, "delta_label": "+0"},
                    "ai_high_risk": {"count": 0, "pct_of_tracked": 0.0},
                    "over_sla": {"count": 0, "pct_of_tracked": 0.0},
                    "recovery_week": {"vnd": 0, "label": "0", "delta_pct": 0.0},
                },
                "urgent_customers": [],
                "customers": [],
                "meta": {"latest_month": None, "prev_month": None},
            },
        })

    latest = get_latest_per_customer(df)
    cum = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum["outstanding"] = (
        cum["cumulative_sales"] - cum["cumulative_payment"]
    ).clip(lower=0)
    latest = latest.merge(cum, on="customer_id", how="left")
    latest = latest[latest["cumulative_sales"] > 0]

    latest["risk_score_100"] = pd.to_numeric(
        latest["risk_score_100"], errors="coerce"
    ).fillna(0)

    latest = latest.sort_values(
        ["risk_score_100", "outstanding"],
        ascending=[False, False]
    )

    enrich = _risk_dashboard_v2_enrichment_by_customer(user["company_id"])
    store_rc = _load_task_store(user["company_id"])
    recv_ov = store_rc.get("receivable_overrides")
    if not isinstance(recv_ov, dict):
        recv_ov = {}

    merged_tasks = []
    try:
        base_t = _build_synthetic_tasks(df)
        merged_tasks = _merge_tasks_for_response(user["company_id"], base_t, 400)
    except Exception:
        merged_tasks = []

    months_sorted = sorted(df["month"].unique()) if "month" in df.columns else []
    m_last = months_sorted[-1] if months_sorted else None
    m_prev = months_sorted[-2] if len(months_sorted) > 1 else None

    overdue_now = int((pd.to_numeric(latest["outstanding"], errors="coerce").fillna(0) > 0).sum())
    overdue_prev_m = _count_customers_with_gap(df, m_prev) if m_prev is not None else overdue_now
    delta_overdue = int(overdue_now - overdue_prev_m)

    total_debt_vnd = float(pd.to_numeric(latest["outstanding"], errors="coerce").fillna(0).clip(lower=0).sum())
    debt_prev = 0.0
    if m_prev is not None and "collection_gap" in df.columns:
        subp = df[df["month"] == m_prev].groupby("customer_id").last().reset_index()
        debt_prev = float(pd.to_numeric(subp["collection_gap"], errors="coerce").fillna(0).clip(lower=0).sum())
    delta_debt = total_debt_vnd - debt_prev

    tracked = int(len(latest))
    high_rs = latest["risk_score_100"] >= 70
    ai_high = int(high_rs.sum())
    high_pct = round((ai_high / tracked) * 100, 1) if tracked else 0.0

    _, week_now, _, rec_pct, _mrec = _recovery_week_metrics(df)

    customers_out = []
    for idx, row in enumerate(latest.itertuples(index=False), start=1):
        cid_str = str(getattr(row, "customer_id", ""))
        nm = str(getattr(row, "customer_name", "") or "").strip()
        ex = enrich.get(cid_str) or {}
        raw_ro = recv_ov.get(cid_str)
        ro = dict(raw_ro) if isinstance(raw_ro, dict) else {}
        base_hint = str(getattr(row, "risk_hint_rule_based", ""))
        ph = ex.get("pipeline_hint")
        hint_out = base_hint
        if ph:
            if not hint_out:
                hint_out = ph
            elif str(ph) not in hint_out:
                hint_out = f"{hint_out} · {ph}"

        outst = int(getattr(row, "outstanding", 0) or 0)
        rscore = int(getattr(row, "risk_score_100", 0) or 0)
        aging_v2 = ex.get("aging_days_since_last_payment")
        mnp = getattr(row, "months_no_payment_3m", None)
        try:
            mnp_i = int(pd.to_numeric(mnp, errors="coerce") or 0)
        except Exception:
            mnp_i = 0

        aging_display = None
        if aging_v2 is not None and isinstance(aging_v2, (int, float)) and 0 < aging_v2 < 5000:
            aging_display = int(aging_v2)
        elif mnp_i > 0:
            aging_display = mnp_i * 30

        sla_d = _customer_sla_days_from_tasks(merged_tasks, nm)
        rp = float(pd.to_numeric(getattr(row, "risk_probability", 0), errors="coerce") or 0)
        ai_conf = int(min(98, max(55, round(rp * 100))))

        cust_obj = {
            "rank": idx,
            "customer_id": cid_str,
            "name": nm,
            "tax_id": "",
            "total_sales": int(getattr(row, "cumulative_sales", 0) or 0),
            "total_payment": int(getattr(row, "cumulative_payment", 0) or 0),
            "outstanding": outst,
            "risk_score": rscore,
            "risk_level": str(getattr(row, "risk_level", "")),
            "risk_grade": _risk_grade_letter(rscore),
            "suggestion": str(getattr(row, "action_suggestion", "")),
            "hint": hint_out,
            "aging_days_since_last_payment": aging_v2,
            "aging_display_days": aging_display,
            "last_payment_date": ex.get("last_payment_date"),
            "pipeline_hint": ph,
            "collection_status": str(ro.get("status") or "Chờ xử lý"),
            "assignee": str(ro.get("assignee") or ""),
            "months_no_payment_3m": mnp_i,
            "sla_days_overdue": sla_d,
            "risk_trend_7": _risk_score_series_7(df, cid_str),
            "aging_buckets_pct": _aging_distribution_pct(aging_display if aging_display is not None else aging_v2),
            "ai_confidence_pct": ai_conf,
            "risk_probability": round(min(1.0, max(0.0, rp)), 4),
            "ai_detection_bullets": [x for x in [
                f"Xác suất rủi ro mô hình ~{rp * 100:.1f}%" if rp else None,
                hint_out[:120] + ("…" if len(str(hint_out)) > 120 else "") if hint_out else None,
                str(getattr(row, "action_suggestion", "") or "")[:120] or None,
            ] if x],
        }
        customers_out.append(cust_obj)

    over_sla_n = sum(1 for c in customers_out if (c.get("sla_days_overdue") or 0) > 0)
    over_sla_pct = round((over_sla_n / tracked) * 100, 1) if tracked else 0.0

    def _prio_key(c):
        s = float(c["risk_score"])
        if str(c.get("risk_level", "")).upper() == "HIGH":
            s += 40
        if str(c.get("risk_level", "")).upper() == "MEDIUM":
            s += 15
        ad = c.get("aging_days_since_last_payment")
        if ad is not None and float(ad) > 90:
            s += 20
        if (c.get("sla_days_overdue") or 0) > 0:
            s += 25
        return s

    urgent_src = sorted(customers_out, key=_prio_key, reverse=True)[:5]
    urgent_customers = []
    for c in urgent_src:
        sla_txt = None
        if c.get("sla_days_overdue"):
            sla_txt = f"Quá SLA {c['sla_days_overdue']} ngày"
        elif c.get("aging_display_days"):
            sla_txt = f"Quá hạn ~{c['aging_display_days']} ngày"
        urgent_customers.append({
            "customer_id": c["customer_id"],
            "name": c["name"],
            "outstanding_label": fmt_vnd_short(c["outstanding"]),
            "risk_score": c["risk_score"],
            "sla_caption": sla_txt or "Ưu tiên xử lý",
        })

    delta_debt_label = f"+{fmt_vnd_short(abs(delta_debt))}" if delta_debt >= 0 else f"-{fmt_vnd_short(abs(delta_debt))}"

    payload = {
        "kpis": {
            "overdue_customers": {"count": overdue_now, "delta_vs_prev_month": delta_overdue},
            "total_debt": {
                "vnd": int(round(total_debt_vnd)),
                "label": fmt_vnd_short(total_debt_vnd),
                "delta_vnd": int(round(delta_debt)),
                "delta_label": delta_debt_label,
            },
            "ai_high_risk": {"count": ai_high, "pct_of_tracked": high_pct},
            "over_sla": {"count": over_sla_n, "pct_of_tracked": over_sla_pct},
            "recovery_week": {
                "vnd": int(round(week_now)),
                "label": fmt_vnd_short(week_now),
                "delta_pct": rec_pct,
            },
        },
        "urgent_customers": urgent_customers,
        "customers": customers_out,
        "meta": {"latest_month": str(m_last) if m_last is not None else None, "prev_month": str(m_prev) if m_prev is not None else None},
    }
    return jsonify({"ok": True, "data": payload})


@dashboard_bp.route("/receivables/state", methods=["PATCH"])
def patch_receivable_state():
    """Cập nhật trạng thái xử lý công nợ / assignee — workspace/dashboard_task_store.json"""
    user, err = _require_auth()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    cust = (body.get("customer_id") or "").strip()
    if not cust:
        return jsonify({"ok": False, "message": "Thiếu customer_id"}), 400

    status_in = body.get("status")
    assignee_in = body.get("assignee")

    if status_in is not None:
        st = str(status_in).strip()
        if st and st not in _RECEIVABLE_ALLOWED_STATUS:
            return jsonify({"ok": False, "message": "status không hợp lệ"}), 400

    cid = user["company_id"]
    uname = str(user.get("username") or "").strip()
    store = _load_task_store(cid)
    ro = store.setdefault("receivable_overrides", {})
    if not isinstance(ro, dict):
        ro = {}
        store["receivable_overrides"] = ro
    cur = dict(ro.get(cust) or {})
    if status_in is not None:
        st = str(status_in).strip()
        if st:
            cur["status"] = st
    if assignee_in is not None:
        cur["assignee"] = str(assignee_in).strip()
    cur["updated_at"] = datetime.now().isoformat(timespec="seconds")
    if uname:
        cur["updated_by"] = uname
    ro[cust] = cur
    _save_task_store(cid, store)
    return jsonify({
        "ok": True,
        "data": {
            "customer_id": cust,
            "collection_status": cur.get("status") or "Chờ xử lý",
            "assignee": cur.get("assignee") or "",
            "updated_at": cur.get("updated_at"),
            "updated_by": cur.get("updated_by"),
        },
    })


@dashboard_bp.route("/receivables/collect", methods=["POST"])
def post_receivable_collect():
    """
    Ghi nhận thu tiền công nợ theo khách hàng.
    - Lưu collection_entries trong task store (tenant-scoped)
    - Tự động phản ánh vào mart in-memory (load_dashboard_csv)
    - Có thể auto-close task nếu truyền task_id
    """
    user, err = _require_auth()
    if err:
        return err
    body = request.get_json(silent=True) or {}

    amt_raw = body.get("amount_vnd")
    amount_vnd = float(pd.to_numeric(amt_raw, errors="coerce") or 0.0)
    if amount_vnd <= 0:
        return jsonify({"ok": False, "message": "amount_vnd phải > 0"}), 400

    cid = user["company_id"]
    role = user.get("role")
    task_id = str(body.get("task_id") or "").strip()
    customer_id_in = str(body.get("customer_id") or "").strip()
    customer_name_in = str(body.get("customer_name") or "").strip()
    note = str(body.get("note") or "").strip()[:500]
    actor = str(user.get("username") or "").strip() or "unknown"
    paid_at = str(body.get("paid_at") or "").strip()[:40] or datetime.now().isoformat(timespec="seconds")

    clear_dashboard_cache()
    df = load_dashboard_csv(cid, role)
    if df.empty:
        return jsonify({"ok": False, "message": "Chưa có mart để ghi nhận thu tiền"}), 400

    resolved_customer_id = _resolve_customer_id_in_df(df, customer_id_in, customer_name_in)
    if not resolved_customer_id:
        return jsonify({"ok": False, "message": "Không tìm thấy khách hàng tương ứng để ghi nhận thu tiền"}), 404

    latest = get_latest_per_customer(df)
    latest_row = latest[latest["customer_id"].astype(str).str.strip() == resolved_customer_id]
    customer_name = customer_name_in
    if not latest_row.empty:
        customer_name = str(latest_row.iloc[0].get("customer_name") or customer_name_in or "").strip()
    if not customer_name:
        customer_name = resolved_customer_id

    outstanding_map = _sum_outstanding_by_customer(df)
    before = float(outstanding_map.get(resolved_customer_id) or 0.0)
    if before <= 0:
        return jsonify({"ok": False, "message": "Khách hàng này không còn dư nợ để thu"}), 400

    applied = min(before, amount_vnd)
    remaining = max(0.0, before - applied)

    store = _load_task_store(cid)
    entries = store.setdefault("collection_entries", [])
    if not isinstance(entries, list):
        entries = []
        store["collection_entries"] = entries
    rec = {
        "id": f"col_{uuid.uuid4().hex[:12]}",
        "task_id": task_id or None,
        "customer_id": resolved_customer_id,
        "customer_name": customer_name,
        "paid_at": paid_at,
        "amount_requested": int(round(amount_vnd)),
        "amount_applied": int(round(applied)),
        "amount_clipped": int(round(max(0.0, amount_vnd - applied))),
        "outstanding_before": int(round(before)),
        "outstanding_after": int(round(remaining)),
        "note": note,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "created_by": actor,
    }
    entries.insert(0, rec)
    if len(entries) > 1000:
        del entries[1000:]

    # Đồng bộ trạng thái receivable theo nghiệp vụ
    ro = store.setdefault("receivable_overrides", {})
    if not isinstance(ro, dict):
        ro = {}
        store["receivable_overrides"] = ro
    ro_cur = dict(ro.get(resolved_customer_id) or {})
    ro_cur["status"] = "Đã thu" if remaining <= 0 else "Đã liên hệ"
    ro_cur["updated_at"] = datetime.now().isoformat(timespec="seconds")
    ro_cur["updated_by"] = actor
    ro[resolved_customer_id] = ro_cur

    auto_closed_task = False
    if task_id:
        ov = store.setdefault("overrides", {})
        if not isinstance(ov, dict):
            ov = {}
            store["overrides"] = ov
        tcur = dict(ov.get(task_id) or {})
        tcur["status"] = "Hoàn thành" if remaining <= 0 else "Đang xử lý"
        _append_task_activity(
            tcur,
            (
                f"Ghi nhận thu tiền {fmt_vnd_short(applied)} cho {customer_name} · "
                f"dư nợ còn lại {fmt_vnd_short(remaining)}"
            ),
        )
        ov[task_id] = tcur
        auto_closed_task = remaining <= 0

        custom = store.get("custom_tasks") or []
        if isinstance(custom, list):
            for i, t in enumerate(custom):
                if not isinstance(t, dict) or str(t.get("id") or "").strip() != task_id:
                    continue
                t["status"] = "Hoàn thành" if remaining <= 0 else (t.get("status") or "Đang xử lý")
                _append_task_activity(
                    t,
                    (
                        f"Ghi nhận thu tiền {fmt_vnd_short(applied)} cho {customer_name} · "
                        f"dư nợ còn lại {fmt_vnd_short(remaining)}"
                    ),
                )
                custom[i] = t
                break
            store["custom_tasks"] = custom

    _save_task_store(cid, store)
    clear_dashboard_cache()
    _append_ai_action_audit(
        cid,
        actor,
        "collect_receivable",
        target=resolved_customer_id,
        detail={
            "task_id": task_id or None,
            "customer_name": customer_name,
            "amount_requested": int(round(amount_vnd)),
            "amount_applied": int(round(applied)),
            "outstanding_after": int(round(remaining)),
        },
    )
    return jsonify({
        "ok": True,
        "data": {
            "entry_id": rec["id"],
            "task_id": task_id or None,
            "customer_id": resolved_customer_id,
            "customer_name": customer_name,
            "amount_requested": int(round(amount_vnd)),
            "amount_applied": int(round(applied)),
            "amount_clipped": int(round(max(0.0, amount_vnd - applied))),
            "outstanding_before": int(round(before)),
            "outstanding_after": int(round(remaining)),
            "status_after": ro_cur["status"],
            "auto_closed_task": auto_closed_task,
            "updated_at": rec["created_at"],
        },
    })


@dashboard_bp.route("/customers/<customer_id>/payments", methods=["GET"])
def get_customer_payment_history(customer_id):
    """Lịch sử theo tháng từ mart (total_sales, total_payment, collection_gap) — đúng customer_id."""
    user, err = _require_auth()
    if err:
        return err
    cust = (customer_id or "").strip()
    if not cust:
        return jsonify({"ok": False, "message": "Thiếu customer_id"}), 400
    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty or "customer_id" not in df.columns:
        return jsonify({"ok": True, "data": []})
    sub = df[df["customer_id"].astype(str) == cust].copy()
    if sub.empty:
        return jsonify({"ok": True, "data": []})
    if "month" not in sub.columns:
        return jsonify({"ok": True, "data": []})
    sub = sub.sort_values("month")
    rows = []
    for _, r in sub.iterrows():
        gap = pd.to_numeric(r.get("collection_gap"), errors="coerce")
        if gap is None or (isinstance(gap, float) and pd.isna(gap)):
            gap_n = 0
        else:
            gap_n = max(0, int(round(float(gap))))
        rows.append({
            "month": str(r.get("month", "") or "").strip(),
            "total_sales": int(pd.to_numeric(r.get("total_sales"), errors="coerce") or 0),
            "total_payment": int(pd.to_numeric(r.get("total_payment"), errors="coerce") or 0),
            "collection_gap": gap_n,
        })
    return jsonify({"ok": True, "data": rows})

# ═══════════════════════════════════════════════════════════
# ENDPOINT 6: Tasks (Việc cần làm hôm nay)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/tasks", methods=["GET"])
def get_tasks():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    limit = _safe_int(request.args.get("limit", "5"), 5)

    if df.empty:
        store = _load_task_store(user["company_id"])
        custom = [t for t in store.get("custom_tasks") or [] if isinstance(t, dict) and t.get("id")]
        priority_order = {"Cao": 0, "Trung bình": 1, "Thấp": 2}
        custom.sort(key=lambda t: priority_order.get(t.get("priority", "Thấp"), 99))
        return jsonify({"ok": True, "data": custom[:limit]})

    base = _build_synthetic_tasks(df)
    merged = _merge_tasks_for_response(user["company_id"], base, limit)
    return jsonify({"ok": True, "data": merged})


@dashboard_bp.route("/tasks/state", methods=["PATCH"])
def patch_task_state():
    """Cập nhật trạng thái / người phụ trách — ghi vào workspace/dashboard_task_store.json"""
    user, err = _require_auth()
    if err:
        return err

    body = request.get_json(force=True, silent=True) or {}
    task_id = (body.get("task_id") or "").strip()
    if not task_id:
        return jsonify({"ok": False, "message": "Thiếu task_id"}), 400

    new_status = body.get("status")
    if new_status:
        new_status = str(new_status).strip()
        if new_status not in _TASK_ALLOWED_STATUS:
            return jsonify({"ok": False, "message": "status không hợp lệ"}), 400

    assignee_in = body.get("assignee")
    due_in = body.get("due_at")
    note_in = body.get("note")
    activity_append = body.get("activity_append")
    cid = user["company_id"]
    uname = user.get("username") or ""

    store = _load_task_store(cid)
    custom_list = store.get("custom_tasks") or []

    for i, t in enumerate(custom_list):
        if not isinstance(t, dict) or t.get("id") != task_id:
            continue
        if new_status:
            t["status"] = new_status
        if new_status == "Đã giao" and not (str(assignee_in or "").strip()):
            t["assignee"] = uname or "Kế toán"
        elif assignee_in is not None:
            t["assignee"] = (str(assignee_in).strip() or t.get("assignee") or "Chưa gán")
        if due_in is not None:
            d = str(due_in).strip()[:120]
            if d:
                t["due_at"] = d
        if note_in is not None:
            n = str(note_in).strip()[:800]
            if n:
                prev = (t.get("manager_note") or "").strip()
                t["manager_note"] = f"{prev}\n{n}".strip() if prev else n
        if activity_append:
            _append_task_activity(t, str(activity_append))
        custom_list[i] = t
        store["custom_tasks"] = custom_list
        _save_task_store(cid, store)
        return jsonify({"ok": True, "data": t})

    ov = store.setdefault("overrides", {})
    cur = dict(ov.get(task_id) or {})
    if new_status:
        cur["status"] = new_status
    if new_status == "Đã giao" and not (str(assignee_in or "").strip()):
        cur["assignee"] = uname or "Kế toán"
    elif assignee_in is not None:
        cur["assignee"] = str(assignee_in).strip()
    if due_in is not None:
        d = str(due_in).strip()[:120]
        if d:
            cur["due_at"] = d
    if note_in is not None:
        n = str(note_in).strip()[:800]
        if n:
            prev = (cur.get("manager_note") or "").strip()
            cur["manager_note"] = f"{prev}\n{n}".strip() if prev else n
    if activity_append:
        _append_task_activity(cur, str(activity_append))
    ov[task_id] = cur
    _save_task_store(cid, store)
    return jsonify({"ok": True, "data": {"task_id": task_id, **cur}})


@dashboard_bp.route("/tasks/custom", methods=["POST"])
def post_task_custom():
    user, err = _require_auth()
    if err:
        return err
    if role_err := _assert_role(user, "CompanyAdmin", "Manager"):
        return role_err

    body = request.get_json(force=True, silent=True) or {}
    title = (body.get("title") or "").strip()
    if not title or len(title) > 300:
        return jsonify({"ok": False, "message": "title không hợp lệ (1–300 ký tự)"}), 400

    icon = body.get("icon") or "alert-circle"
    if icon not in ("alert-circle", "mail", "phone", "file-text", "clock"):
        icon = "alert-circle"

    pr = body.get("priority") or "Cao"
    if pr not in ("Cao", "Trung bình", "Thấp"):
        pr = "Cao"

    st = body.get("status") or "Chờ xử lý"
    if st not in _TASK_ALLOWED_STATUS:
        st = "Chờ xử lý"

    tid = f"custom_{uuid.uuid4().hex[:12]}"
    task = {
        "id": tid,
        "icon": icon,
        "title": title,
        "description": ((body.get("description") or "")[:500] or title[:200]),
        "amount": body.get("amount"),
        "priority": pr,
        "customer_id": (str(body.get("customer_id") or "").strip() or None),
        "customer_name": body.get("customer_name"),
        "reason": (body.get("reason") or "")[:500] or None,
        "due_at": body.get("due_at") or "Trong ngày làm việc",
        "assignee": body.get("assignee") or "Chưa gán",
        "status": st,
    }

    store = _load_task_store(user["company_id"])
    store.setdefault("custom_tasks", []).insert(0, task)
    _save_task_store(user["company_id"], store)
    _append_ai_action_audit(
        user["company_id"],
        user.get("username"),
        "create_custom_task",
        target=task.get("id"),
        detail={
            "title": task.get("title"),
            "priority": task.get("priority"),
            "source": (body.get("source") or "manual"),
        },
    )
    return jsonify({"ok": True, "data": task})


@dashboard_bp.route("/tasks/recovery-batch", methods=["POST"])
def post_tasks_recovery_batch():
    """Tạo N việc thu hồi từ top risk (Copilot / Command Center)."""
    user, err = _require_auth()
    if err:
        return err
    if role_err := _assert_role(user, "CompanyAdmin", "Manager"):
        return role_err

    body = request.get_json(force=True, silent=True) or {}
    n = _safe_int(body.get("limit", 3), 3)
    n = min(max(n, 1), 10)

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    rows = _compute_top_risk_records(df, n)
    if not rows:
        return jsonify({"ok": False, "message": "Không có khách rủi ro để tạo việc"}), 400

    store = _load_task_store(user["company_id"])
    ct = store.setdefault("custom_tasks", [])
    created = []
    for r in rows:
        tid = f"custom_{uuid.uuid4().hex[:12]}"
        od = r.get("overdue_debt") or 0
        td = r.get("total_debt") or 0
        amt = fmt_vnd_short(od) if od else fmt_vnd_short(td)
        task = {
            "id": tid,
            "icon": "alert-circle",
            "title": f"Thu hồi ưu tiên — {r['name'][:80]}",
            "description": f"Risk score {r['risk_score']} — batch từ mart",
            "amount": amt,
            "priority": "Cao",
            "customer_id": str(r.get("customer_id") or "").strip() or None,
            "customer_name": r["name"][:120],
            "reason": (
                f"Công nợ ưu tiên ~{amt}, risk {r['risk_score']}/100 — giao kế toán xử lý thu hồi."
            ),
            "due_at": "Trong ngày làm việc",
            "assignee": "Chưa gán",
            "status": "Chờ xử lý",
            "ai_rationale": [
                f"AI phát hiện: risk score {r['risk_score']}/100",
                f"Dư nợ ưu tiên ~{amt}" + (
                    f" (quá hạn ~{fmt_vnd_short(od)})" if od else ""
                ),
                "Thu hồi cần liên hệ sớm — tránh lệch dòng tiền",
            ],
        }
        ct.insert(0, task)
        created.append(task)
    _save_task_store(user["company_id"], store)
    _append_ai_action_audit(
        user["company_id"],
        user.get("username"),
        "create_recovery_batch",
        target=f"count:{len(created)}",
        detail={
            "limit": n,
            "created_ids": [t.get("id") for t in created],
            "source": (body.get("source") or "ai"),
        },
    )
    return jsonify({"ok": True, "data": {"created": created, "count": len(created)}})


@dashboard_bp.route("/ai-actions/log", methods=["POST"])
def post_ai_action_log():
    """Audit trail cho action AI từ frontend (email/assign/navigation...)."""
    user, err = _require_auth()
    if err:
        return err
    body = request.get_json(force=True, silent=True) or {}
    action = str(body.get("action") or "").strip()
    if not action:
        return jsonify({"ok": False, "message": "Thiếu action"}), 400
    target = str(body.get("target") or "").strip()[:120]
    detail = body.get("detail") if isinstance(body.get("detail"), dict) else {}
    rec = _append_ai_action_audit(
        user["company_id"],
        user.get("username"),
        action,
        target=target,
        detail=detail,
    )
    return jsonify({"ok": True, "data": rec})


@dashboard_bp.route("/ai-actions/audit", methods=["GET"])
def get_ai_action_audit():
    user, err = _require_auth()
    if err:
        return err
    limit = min(max(_safe_int(request.args.get("limit", 100), 100), 1), 400)
    store = _load_task_store(user["company_id"])
    rows = store.get("ai_action_audit") if isinstance(store.get("ai_action_audit"), list) else []
    return jsonify({"ok": True, "data": rows[:limit]})


@dashboard_bp.route("/export/summary", methods=["GET"])
def export_dashboard_summary():
    """CSV/JSON tóm tắt KPI + top rủi ro — dữ liệu thật từ mart."""
    user, err = _require_auth()
    if err:
        return err
    if role_err := _assert_role(user, "CompanyAdmin", "Accountant", "Manager"):
        return role_err

    cid = user["company_id"]
    role = str(user.get("role") or "")
    df = load_dashboard_csv(cid, user.get("role"))
    fmt = (request.args.get("format") or "csv").lower()
    view = (request.args.get("view") or "role").lower()  # role | full

    if df.empty:
        if fmt == "json":
            return jsonify({
                "ok": True,
                "data": {"company_id": str(cid), "role": role, "kpi": {}, "top_risk": [], "role_section": {}},
            })
        return Response(
            "\ufeffcompany_id,{0}\nmessage,Chưa có mart\n".format(cid),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="fiam_summary_{cid}.csv"',
            },
        )

    latest = get_latest_per_customer(df)
    total_cumulative_sales = float(df["total_sales"].sum()) if "total_sales" in df else 0
    outstanding_debt_raw = latest["collection_gap"].sum() if "collection_gap" in latest else 0
    outstanding_debt = max(float(outstanding_debt_raw), 0)
    high_risk = int((latest["risk_score_100"] > 70).sum()) if "risk_score_100" in latest else 0
    if total_cumulative_sales > 0:
        overdue_rate = (outstanding_debt / total_cumulative_sales) * 100
    else:
        overdue_rate = 0
    overdue_rate = min(max(overdue_rate, 0), 100)

    top = _compute_top_risk_records(df, 15)
    tasks = _merge_tasks_for_response(cid, _build_synthetic_tasks(df), 200)
    open_tasks = [t for t in tasks if str(t.get("status") or "") not in ("Hoàn tất", "Hoàn thành", "Thất bại")]
    role_sections = {
        "CompanyAdmin": {
            "data_upload_status": "Theo dõi ở /admin/data/status",
            "open_tasks": len(open_tasks),
            "high_priority_tasks": sum(1 for t in open_tasks if t.get("priority") == "Cao"),
        },
        "Accountant": {
            "work_items": len(open_tasks),
            "today_focus_customer": top[0]["name"] if top else None,
            "receivables_followup_needed": sum(1 for r in top if (r.get("risk_score") or 0) >= 70),
        },
        "Manager": {
            "portfolio_high_risk": high_risk,
            "open_tasks": len(open_tasks),
            "expected_collection_focus": top[0]["name"] if top else None,
        },
        "SuperAdmin": {
            "tenant_company_id": str(cid),
            "using_demo_mart": bool(_resolve_mart_csv_path(cid, role)[1]),
            "sample_size": int(len(df)),
        },
    }
    section = role_sections.get(role, role_sections["CompanyAdmin"])

    if fmt == "json":
        payload = {
            "company_id": str(cid),
            "role": role,
            "kpi": {
                "revenue": fmt_vnd_short(total_cumulative_sales),
                "outstanding": fmt_vnd_short(outstanding_debt),
                "overdue_rate_pct": round(overdue_rate, 1),
                "high_risk_count": high_risk,
            },
            "top_risk": top,
            "role_section": section,
        }
        if view == "full":
            payload["tasks"] = tasks
        return jsonify({
            "ok": True,
            "data": payload,
        })

    date_str = datetime.now().strftime("%Y%m%d")

    if fmt == "xlsx":
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
        except ImportError:
            return jsonify({"ok": False, "message": "openpyxl chưa cài (pip install openpyxl)"}), 500

        wb = openpyxl.Workbook()
        _hfont = Font(bold=True, color="FFFFFF")
        _hfill = PatternFill("solid", fgColor="4F46E5")

        def _hrow(sheet, cols):
            sheet.append(cols)
            r = sheet.max_row
            for ci in range(1, len(cols) + 1):
                cell = sheet.cell(r, ci)
                cell.font = _hfont
                cell.fill = _hfill
                cell.alignment = Alignment(horizontal="center")

        ws1 = wb.active
        ws1.title = "KPI"
        _hrow(ws1, ["FIAM — Báo cáo tóm tắt"])
        ws1.append(["company_id", str(cid)])
        ws1.append(["role", role])
        ws1.append(["Xuất lúc", datetime.now().strftime("%d/%m/%Y %H:%M")])
        ws1.append([])
        _hrow(ws1, ["Chỉ số KPI", "Giá trị"])
        ws1.append(["Doanh thu (tích lũy)", fmt_vnd_short(total_cumulative_sales)])
        ws1.append(["Công nợ phải thu", fmt_vnd_short(outstanding_debt)])
        ws1.append(["Tỷ lệ nợ chưa thu / DT (%)", f"{overdue_rate:.1f}%"])
        ws1.append(["Số KH risk score > 70", high_risk])
        ws1.append([])
        _hrow(ws1, ["Thông tin vai trò", "Giá trị"])
        for k, v in section.items():
            ws1.append([k, str(v)])
        ws1.column_dimensions["A"].width = 36
        ws1.column_dimensions["B"].width = 24

        ws2 = wb.create_sheet("Top Rủi Ro")
        _hrow(ws2, ["#", "customer_id", "Tên khách hàng", "Doanh thu (VNĐ)", "Nợ tồn (VNĐ)", "Risk Score"])
        for r in top:
            ws2.append([r["rank"], r["customer_id"], r["name"],
                        r["total_debt"], r["overdue_debt"], r["risk_score"]])
        for col, w_px in zip("ABCDEF", [6, 18, 32, 18, 18, 12]):
            ws2.column_dimensions[col].width = w_px

        if view == "full":
            ws3 = wb.create_sheet("Nhiệm vụ")
            _hrow(ws3, ["Tiêu đề", "Ưu tiên", "Trạng thái", "Người phụ trách"])
            for t in tasks[:200]:
                ws3.append([t.get("title"), t.get("priority"),
                             t.get("status"), t.get("assignee")])
            for col, w_px in zip("ABCD", [40, 14, 18, 22]):
                ws3.column_dimensions[col].width = w_px

        buf_xlsx = io.BytesIO()
        wb.save(buf_xlsx)
        buf_xlsx.seek(0)
        return Response(
            buf_xlsx.getvalue(),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="fiam_summary_{cid}_{date_str}.xlsx"',
            },
        )

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["FIAM Command Center — báo cáo tóm tắt"])
    w.writerow(["company_id", str(cid)])
    w.writerow(["role", role])
    w.writerow(["view", view])
    w.writerow(["exported_at", datetime.now().isoformat(timespec="seconds")])
    w.writerow([])
    w.writerow(["KPI", "Giá trị"])
    w.writerow(["Doanh thu (tích lũy)", fmt_vnd_short(total_cumulative_sales)])
    w.writerow(["Công nợ phải thu (collection_gap)", fmt_vnd_short(outstanding_debt)])
    w.writerow(["Tỷ lệ nợ chưa thu / DT tích lũy (%)", f"{overdue_rate:.1f}"])
    w.writerow(["Số KH risk score > 70", high_risk])
    w.writerow([])
    w.writerow(["Thu_tu", "customer_id", "name", "total_sales_vnd", "outstanding_vnd", "risk_score"])
    for r in top:
        w.writerow([
            r["rank"],
            r["customer_id"],
            r["name"],
            r["total_debt"],
            r["overdue_debt"],
            r["risk_score"],
        ])
    w.writerow([])
    w.writerow(["Role section", "Giá trị"])
    for k, v in section.items():
        w.writerow([k, v])
    if view == "full":
        w.writerow([])
        w.writerow(["task_title", "priority", "status", "assignee"])
        for t in tasks[:80]:
            w.writerow([t.get("title"), t.get("priority"), t.get("status"), t.get("assignee")])
    payload = "\ufeff" + buf.getvalue()
    return Response(
        payload.encode("utf-8"),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="fiam_summary_{cid}_{date_str}.csv"',
        },
    )


def _insight_row_name(row: pd.Series) -> str:
    val = row.get("customer_name") if row is not None else None
    if val is None or (isinstance(val, float) and pd.isna(val)):
        cid = row.get("customer_id")
        return f"KH-{cid}" if cid is not None else "—"
    s = str(val).strip()
    return s or f"KH-{row.get('customer_id', '')}"


def _assessment_accounts_with_delta_bn(df: pd.DataFrame, latest: pd.DataFrame, limit: int = 5) -> list:
    """KH đóng góp tăng collection_gap tháng mới vs tháng trước; fallback dư nợ snapshot."""
    out: list = []
    seen: set = set()
    if latest is None or latest.empty:
        return out
    if "month" in df.columns and "collection_gap" in df.columns:
        months = _safe_sorted_months_list(df)
        if len(months) >= 2:
            last_m, prev_m = str(months[-1]), str(months[-2])
            sub_l = df[df["month"].astype(str).str.strip() == last_m]
            sub_p = df[df["month"].astype(str).str.strip() == prev_m]
            gl = sub_l.groupby(sub_l["customer_id"].astype(str))["collection_gap"].sum()
            gp = sub_p.groupby(sub_p["customer_id"].astype(str))["collection_gap"].sum()
            ids = set(gl.index.astype(str)) | set(gp.index.astype(str))
            deltas = []
            for cid in ids:
                v = _finite_num(gl.get(cid, 0), 0.0) - _finite_num(gp.get(cid, 0), 0.0)
                if v > 0:
                    deltas.append((cid, v))
            deltas.sort(key=lambda x: -x[1])
            for cid, dv in deltas:
                if len(out) >= limit:
                    break
                sub = latest[latest["customer_id"].astype(str) == cid]
                if sub.empty:
                    nm = str(cid)
                else:
                    nm = _insight_row_name(sub.iloc[0])
                bn = _finite_num(dv / 1e9, 0.0)
                out.append({
                    "customer_id": str(cid),
                    "name": nm,
                    "delta_bn": round(bn, 2),
                    "display": f"+{bn:.2f} tỷ",
                })
                seen.add(cid)
    if len(out) < limit:
        col = "outstanding" if "outstanding" in latest.columns else None
        if col:
            tops = latest.nlargest(limit + 5, col)
            for _, row in tops.iterrows():
                if len(out) >= limit:
                    break
                cid = str(row.get("customer_id", "")).strip()
                if not cid or cid in seen:
                    continue
                bn = _finite_num(row.get(col), 0.0) / 1e9
                seen.add(cid)
                out.append({
                    "customer_id": cid,
                    "name": _insight_row_name(row),
                    "delta_bn": round(bn, 2),
                    "display": f"~{bn:.2f} tỷ",
                })
    return out[:limit]


def _forecast_debt_curve_14d(total_out_bn: float) -> list:
    """3 điểm (0–14 ngày): baseline dư nợ & kịch bản xấu hơn nhẹ (UI sparkline)."""
    base = max(0.01, _finite_num(total_out_bn, 0.0))
    pts = []
    for i, day_offset in enumerate((0, 7, 14)):
        d = date.today() + timedelta(days=int(day_offset))
        cur = base * (1.0 + 0.012 * i)
        fc = base * (1.0 + 0.028 * i)
        pts.append({
            "date": d.isoformat(),
            "label": d.strftime("%d/%m"),
            "current_bn": round(cur, 2),
            "forecast_bn": round(fc, 2),
        })
    return pts


def _priority_code_from_severity(sev: str) -> str:
    if sev == "Cao":
        return "CAO"
    if sev == "Trung bình":
        return "TB"
    return "THAP"


def _ai_confidence_pct(sev: str, n_rows: int) -> int:
    base = 91 if sev == "Cao" else 78 if sev == "Trung bình" else 66
    bump = min(5, int(n_rows / 400))
    return min(97, base + bump)


def _build_influence_factors(
    df: pd.DataFrame,
    latest: pd.DataFrame,
    insight_title: str,
    insight_score: float,
) -> list:
    factors = []
    sc = _finite_num(insight_score, 0.0)
    if insight_title == "Công nợ tăng đột biến" and sc > 0:
        factors.append({
            "key": "spike",
            "title": f"Tăng công nợ ~{sc:.1f}%",
            "subtitle": "So với tháng trước (mart)",
        })
    elif insight_title == "Khách hàng rủi ro cao tăng" and sc > 0:
        factors.append({
            "key": "high_risk",
            "title": f"KH risk cao +{sc:.0f}%",
            "subtitle": "Tháng mới vs tháng trước",
        })
    elif insight_title == "Tập trung rủi ro" and sc > 0:
        factors.append({
            "key": "concentration",
            "title": f"{sc:.0f}% nợ nhóm risk cao",
            "subtitle": "Tập trung danh mục",
        })
    elif insight_title == "Tỷ lệ thu hồi giảm" and sc > 0:
        factors.append({
            "key": "recovery",
            "title": f"Thu hồi -{sc:.1f} điểm %",
            "subtitle": "So với tháng trước",
        })
    else:
        factors.append({
            "key": "stable",
            "title": "Biến động thấp",
            "subtitle": "Mart chưa báo spike mạnh",
        })

    high_90ish = 0
    if latest is not None and not latest.empty and "risk_score_100" in latest.columns:
        rs = pd.to_numeric(latest["risk_score_100"], errors="coerce").fillna(0)
        high_90ish = int((rs >= 85).sum())
    factors.append({
        "key": "over90",
        "title": f"{high_90ish} KH điểm risk ≥85",
        "subtitle": "Ưu tiên follow-up sát",
    })

    pr_avg = None
    if "payment_ratio_3m_avg" in latest.columns and not latest.empty:
        pr_avg = float(pd.to_numeric(latest["payment_ratio_3m_avg"], errors="coerce").mean() or 0)
    if pr_avg is not None and not math.isnan(pr_avg):
        pct = int(max(0, min(100, round((1.0 - min(1.0, pr_avg)) * 100))))
        factors.append({
            "key": "response",
            "title": f"Tỷ lệ phản hồi thấp ~{pct}%",
            "subtitle": "Ước từ payment_ratio_3m_avg mart",
        })
    else:
        factors.append({
            "key": "response",
            "title": "Theo dõi thanh toán",
            "subtitle": "Rà soát cam kết & nhắc nợ",
        })

    ind = "Xây dựng / vật liệu"
    if latest is not None and not latest.empty and "customer_name" in latest.columns:
        topn = latest.nlargest(1, "outstanding") if "outstanding" in latest.columns else latest.head(1)
        if not topn.empty:
            ind = _ar_industry_bucket_vn(topn.iloc[0].get("customer_name"))
    factors.append({
        "key": "industry",
        "title": f"Nhóm ngành: {ind}",
        "subtitle": "Heuristic từ tên KH trên mart",
    })

    pay_trend = "Ổn định"
    if "month" in df.columns and "total_payment" in df.columns:
        mp = df.groupby("month")["total_payment"].sum().sort_index()
        if len(mp) >= 2:
            a, b = float(mp.iloc[-2]), float(mp.iloc[-1])
            if a > 0:
                ch = (b - a) / a * 100
                if ch < -5:
                    pay_trend = f"Giảm ~{abs(ch):.0f}%"
                elif ch > 5:
                    pay_trend = f"Tăng ~{ch:.0f}%"
    factors.append({
        "key": "commitment",
        "title": f"Thanh toán vào: {pay_trend}",
        "subtitle": "Theo tổng total_payment theo tháng",
    })
    return factors[:5]


def _priority_studio_empty_mart(user: dict) -> dict:
    """Mart trống / chưa tải — trả cấu trúc UI đầy đủ, số liệu rỗng."""
    csv_path, _ = _resolve_mart_csv_path(user.get("company_id"), user.get("role"))
    fname = csv_path.name if csv_path else None
    return {
        "meta": {
            "mart_filename": fname,
            "cycle_days": 30,
            "engine_label": "AI Insight Engine · Live",
            "server_time_iso": datetime.now().isoformat(timespec="seconds"),
        },
        "status_strip": {
            "ai_confidence_pct": 58,
            "priority_level": "THAP",
            "expected_impact_bn": 0.0,
            "expected_impact_label": "—",
        },
        "insight_title": "Chưa đủ dữ liệu để phân tích",
        "detection_bullets": [],
        "assessment_bullets": [],
        "assessment_accounts": [],
        "forecast_14d": [],
        "priority_actions": [],
        "influence_factors": [],
        "sidebar": {
            "today_focus": [
                "Upload / đồng bộ mart công ty để AI phân tích đầy đủ",
            ],
            "impact_metrics": [],
            "top_accounts": [],
            "summary_checklist": [],
        },
        "root_cause": "",
    }


def _build_ai_semantic_metrics(df: pd.DataFrame, latest: pd.DataFrame) -> dict:
    """
    Metric AI thống nhất ngữ nghĩa toàn hệ:
    - confidence_pct: độ tin cậy dựa trên độ đầy dữ liệu.
    - risk_hot_rate_pct: tỷ lệ KH risk_score_100 >= 70.
    - overdue_ratio_pct: tỷ lệ dư nợ / doanh thu tích lũy.
    - expected_loss_bn: gap * risk_probability (ước tính).
    """
    if df is None or df.empty or latest is None or latest.empty:
        return {
            "confidence_pct": 58,
            "risk_hot_rate_pct": 0.0,
            "overdue_ratio_pct": 0.0,
            "expected_loss_bn": 0.0,
            "sample_size": 0,
        }

    sample_size = int(len(df))
    cols = set(df.columns)
    richness = sum(
        1 for c in (
            "risk_probability",
            "risk_score_100",
            "collection_gap",
            "total_sales",
            "total_payment",
            "month",
        ) if c in cols
    )
    confidence = min(97, max(60, 58 + int(min(25, sample_size / 150)) + richness * 2))

    rs = pd.to_numeric(latest.get("risk_score_100"), errors="coerce").fillna(0)
    risk_hot = float((rs >= 70).sum())
    total_cust = float(max(len(latest), 1))
    risk_hot_rate = _finite_num(risk_hot / total_cust * 100, 0.0)

    total_sales = _finite_num(pd.to_numeric(df.get("total_sales"), errors="coerce").fillna(0).sum(), 0.0)
    outstanding = _finite_num(pd.to_numeric(latest.get("outstanding"), errors="coerce").fillna(0).sum(), 0.0)
    overdue_ratio = _finite_num((outstanding / total_sales * 100) if total_sales > 0 else 0.0, 0.0)

    expected_loss = 0.0
    if "collection_gap" in latest.columns and "risk_probability" in latest.columns:
        g = pd.to_numeric(latest["collection_gap"], errors="coerce").fillna(0).clip(lower=0)
        p = pd.to_numeric(latest["risk_probability"], errors="coerce").fillna(0).clip(lower=0, upper=1)
        expected_loss = _finite_num(float((g * p).sum()) / 1e9, 0.0)

    return {
        "confidence_pct": int(confidence),
        "risk_hot_rate_pct": round(risk_hot_rate, 1),
        "overdue_ratio_pct": round(overdue_ratio, 1),
        "expected_loss_bn": round(expected_loss, 2),
        "sample_size": sample_size,
    }


def _priority_action_cards_vn(
    insight_title: str,
    assessment_accounts: list,
    offenders_summary: str,
    exp_bn: float,
    high_risk_share_hint: str,
) -> list:
    if insight_title == "Tình hình ổn định":
        return [
            {
                "rank": 1,
                "theme": "success",
                "title": "Duy trì rà soát top KH theo tuần",
                "body_lines": [
                    offenders_summary[:160] if offenders_summary else "Theo dõi danh mục trên mart đồng bộ.",
                    "Giữ nhịp follow-up & cập nhật trạng thái thu nợ.",
                ],
                "impact": "Ổn định",
                "action_key": "create_tasks",
                "action_label": "TẠO TASK",
            },
            {
                "rank": 2,
                "theme": "info",
                "title": "Chuẩn hóa nhắc nợ định kỳ",
                "body_lines": [
                    "Template email / lịch nhắc theo nhóm tuổi nợ.",
                ],
                "impact": "Phòng ngừa",
                "action_key": "batch_email",
                "action_label": "GỬI EMAIL (BATCH)",
            },
            {
                "rank": 3,
                "theme": "warning",
                "title": "Cập nhật dữ liệu mới nhất",
                "body_lines": [
                    "Upload mart sau mỗi kỳ để AI phát hiện sớm biến động.",
                ],
                "impact": "Độ chính xác AI",
                "action_key": "view_risk",
                "action_label": "XEM RỦI RO",
            },
            {
                "rank": 4,
                "theme": "info",
                "title": "Training quy trình thu hồi",
                "body_lines": [
                    "Đồng bộ team kế toán & bán hàng về SLA nội bộ.",
                ],
                "impact": "Vận hành",
                "action_key": "assign_accountant",
                "action_label": "GIAO KẾ TOÁN",
            },
        ]

    names_line = ", ".join(a.get("name", "") for a in assessment_accounts[:3]) or offenders_summary[:80]
    exp_lbl = f"+{exp_bn:.2f} tỷ"
    return [
        {
            "rank": 1,
            "theme": "danger",
            "title": "Ưu tiên thu hồi 3 khách hàng lớn",
            "body_lines": [
                names_line,
                "Tập trung chốt lịch thanh toán / cam kết trong 7 ngày.",
            ],
            "impact": exp_lbl,
            "action_key": "create_tasks",
            "action_label": "TẠO TASK",
        },
        {
            "rank": 2,
            "theme": "warning",
            "title": "Rà soát chính sách bán chịu",
            "body_lines": [
                f"Kiểm tra hạn mức nhóm rủi ro — {high_risk_share_hint}.",
                "Điều chỉnh điều khoản thanh toán cho KH mới / gia hạn.",
            ],
            "impact": "Giảm rủi ro ~18%",
            "action_key": "assign_accountant",
            "action_label": "GIAO KẾ TOÁN",
        },
        {
            "rank": 3,
            "theme": "success",
            "title": "Tăng tần suất nhắc nợ tự động",
            "body_lines": [
                "Email / Zalo template theo nhóm tuổi nợ.",
                "Ưu tiên KH có biến động gap dương tháng mới.",
            ],
            "impact": "+320 triệu (ước tính)",
            "action_key": "batch_email",
            "action_label": "GỬI EMAIL (BATCH)",
        },
        {
            "rank": 4,
            "theme": "info",
            "title": "Escalate các tài khoản rủi ro cao",
            "body_lines": [
                "Nhóm C / score cao — quy trình legal partner nếu vượt SLA nội bộ.",
            ],
            "impact": "Giảm rủi ro thanh toán ~24%",
            "action_key": "view_risk",
            "action_label": "CHUYỂN NHÓM",
        },
    ]


def _today_focus_lines_from_mart(latest: pd.DataFrame, open_task_n: int) -> list:
    lines = []
    if open_task_n > 0:
        lines.append(f"{open_task_n} việc đang mở trong workspace — xử lý trong hôm nay")
    if latest is not None and not latest.empty and "risk_score_100" in latest.columns:
        rs = pd.to_numeric(latest["risk_score_100"], errors="coerce").fillna(0)
        hi = int((rs >= 80).sum())
        if hi > 0:
            lines.append(f"{hi} tài khoản risk ≥80 — ưu tiên chạm trong 48h")
    if not lines:
        lines.append("Duy trì follow-up tuần theo mart đồng bộ")
    return lines[:4]


def _build_priority_suggestions_studio(
    user: dict,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    cum_per_customer: pd.DataFrame,
    *,
    insight_title: str,
    severity: str,
    insight_score: float,
    detection_bullets: list,
    assessment_bullets: list,
    suggestions: list,
    root_cause: str,
    top_offenders: pd.DataFrame,
) -> dict:
    cid = user.get("company_id")
    csv_path, _demo = _resolve_mart_csv_path(cid, user.get("role"))
    fname = csv_path.name if csv_path else None

    n_rows = int(len(df)) if df is not None and not df.empty else 0
    total_out_bn = 0.0
    if latest is not None and not latest.empty and "outstanding" in latest.columns:
        total_out_bn = _finite_num(pd.to_numeric(latest["outstanding"], errors="coerce").fillna(0).sum() / 1e9, 0.0)

    assessment_accounts = _assessment_accounts_with_delta_bn(df, latest, limit=5) if not df.empty else []
    top3_sum = sum(_finite_num(a.get("delta_bn"), 0.0) for a in assessment_accounts[:3])
    if severity == "Cao":
        exp_bn = round(max(0.25, top3_sum * 0.55, total_out_bn * 0.035), 2)
    elif severity == "Trung bình":
        exp_bn = round(max(0.12, top3_sum * 0.38, total_out_bn * 0.02), 2)
    else:
        exp_bn = round(max(0.05, total_out_bn * 0.01), 2)

    store = _load_task_store(cid) if cid else _default_task_store()
    custom = [t for t in (store.get("custom_tasks") or []) if isinstance(t, dict)]
    open_status = {"Chờ xử lý", "Đang xử lý", "Đã giao", "Đang liên hệ", "Chờ phản hồi KH", "Chờ phản hồi"}
    open_ct = sum(1 for t in custom if str(t.get("status") or "") in open_status)

    high_share_txt = "rủi ro tập trung"
    if latest is not None and not latest.empty and "risk_level" in latest.columns and "outstanding" in latest.columns:
        l2 = latest.copy()
        l2["risk_level"] = l2["risk_level"].astype(str).str.upper().str.strip()
        tot = float(pd.to_numeric(l2["outstanding"], errors="coerce").fillna(0).sum())
        hi = float(pd.to_numeric(l2.loc[l2["risk_level"] == "HIGH", "outstanding"], errors="coerce").fillna(0).sum())
        if tot > 0:
            high_share_txt = f"{hi / tot * 100:.0f}% dư nợ nhóm HIGH"

    top_accounts = []
    if latest is not None and not latest.empty:
        rs_col = "risk_score_100" if "risk_score_100" in latest.columns else None
        sort_col = rs_col if rs_col else ("outstanding" if "outstanding" in latest.columns else None)
        if sort_col:
            sub = latest.nlargest(3, sort_col)
            for _, row in sub.iterrows():
                rs = int(round(_finite_num(row.get("risk_score_100"), 0)))
                ob = _finite_num(row.get("outstanding"), 0) / 1e9
                rl = str(row.get("risk_level") or "").upper().strip()
                if rl == "HIGH":
                    grp = "C"
                elif rl in ("MEDIUM", "MID", "TRUNG BÌNH"):
                    grp = "B"
                elif rl == "LOW":
                    grp = "A"
                else:
                    grp = "C" if rs >= 70 else "B" if rs >= 40 else "A"
                top_accounts.append({
                    "name": _insight_row_name(row),
                    "customer_id": str(row.get("customer_id", "")),
                    "risk_score": rs,
                    "outstanding_bn": round(ob, 2),
                    "group": grp,
                })

    offenders_txt = root_cause or ""
    if top_offenders is not None and not top_offenders.empty:
        offenders_txt = ", ".join(_insight_row_name(r) for _, r in top_offenders.iterrows())

    return {
        "meta": {
            "mart_filename": fname,
            "cycle_days": 30,
            "engine_label": "AI Insight Engine · Live",
            "server_time_iso": datetime.now().isoformat(timespec="seconds"),
        },
        "status_strip": {
            "ai_confidence_pct": _ai_confidence_pct(severity, n_rows),
            "priority_level": _priority_code_from_severity(severity),
            "expected_impact_bn": exp_bn,
            "expected_impact_label": f"+{exp_bn:.2f} tỷ",
        },
        "insight_title": insight_title,
        "detection_bullets": list(detection_bullets or []),
        "assessment_bullets": list(assessment_bullets or []),
        "assessment_accounts": assessment_accounts[:3],
        "forecast_14d": _forecast_debt_curve_14d(total_out_bn),
        "priority_actions": _priority_action_cards_vn(
            insight_title,
            assessment_accounts,
            offenders_txt,
            exp_bn,
            high_share_txt,
        ),
        "influence_factors": _build_influence_factors(df, latest, insight_title, insight_score),
        "sidebar": {
            "today_focus": _today_focus_lines_from_mart(latest, open_ct),
            "impact_metrics": [
                {"label": "Thu hồi thêm (ước tính)", "value": f"+{exp_bn:.2f} tỷ", "hint": f"+{min(18, int(6 + exp_bn * 4))}%"},
                {"label": "Giảm rủi ro thanh toán", "value": "~18%", "hint": "+6% vs baseline"},
                {"label": "Cải thiện DSO", "value": "-6.2 ngày", "hint": "-1.8 ngày"},
            ],
            "top_accounts": top_accounts,
            "summary_checklist": list(suggestions or [])[:6],
        },
        "root_cause": root_cause,
    }


# ═══════════════════════════════════════════════════════════
# ENDPOINT 7: AI Insight (auto-generated from data)
# Thêm vào CUỐI file app/api/dashboard_api.py (sau /tasks)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/ai-insight", methods=["GET"])
def get_ai_insight():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({
            "ok": True,
            "data": {
                "severity": "Thấp",
                "title": "Chưa đủ dữ liệu để phân tích",
                "main_message": "Cần thêm dữ liệu để hệ thống AI có thể đưa ra nhận định.",
                "root_cause": "",
                "suggestions": [],
                "detection_bullets": [],
                "assessment_bullets": [],
                "ai_metrics": _build_ai_semantic_metrics(pd.DataFrame(), pd.DataFrame()),
                "priority_studio": _priority_studio_empty_mart(user),
            }
        })

    # ─── Tính các metric cần thiết ───
    cum_per_customer = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum_per_customer["outstanding"] = (
        cum_per_customer["cumulative_sales"] - cum_per_customer["cumulative_payment"]
    ).clip(lower=0)

    latest = get_latest_per_customer(df)
    latest = latest.merge(
        cum_per_customer[["customer_id", "outstanding", "cumulative_sales"]],
        on="customer_id",
        how="left"
    )

    # ─── Phân tích các candidate insights ───
    insights = []

    # ── Insight A: Outstanding tháng cuối tăng so với tháng trước ──
    if "month" in df.columns and "collection_gap" in df.columns:
        monthly_gap = df.groupby("month")["collection_gap"].sum().sort_index()
        if len(monthly_gap) >= 2:
            last = float(monthly_gap.iloc[-1])
            prev = float(monthly_gap.iloc[-2])
            if prev > 0:
                pct = (last - prev) / abs(prev) * 100
                if pct > 15:
                    severity = "Cao" if pct > 30 else "Trung bình"
                    insights.append({
                        "score": pct,
                        "severity": severity,
                        "title": "Công nợ tăng đột biến",
                        "main_message_html": (
                            f"Tổng công nợ chưa thu đã tăng "
                            f"<strong class='font-semibold text-rose-600'>{pct:.1f}%</strong> "
                            f"so với tháng trước."
                        ),
                    })

    # ── Insight B: Số KH rủi ro cao tăng ──
    if "month" in df.columns and "risk_score_100" in df.columns:
        sorted_months = sorted(df["month"].unique())
        if len(sorted_months) >= 2:
            last_m, prev_m = sorted_months[-1], sorted_months[-2]
            high_now = ((df["month"] == last_m) & (df["risk_score_100"] > 70)).sum()
            high_prev = ((df["month"] == prev_m) & (df["risk_score_100"] > 70)).sum()
            if high_prev > 0:
                pct = (high_now - high_prev) / high_prev * 100
                if pct > 10:
                    severity = "Cao" if pct > 25 else "Trung bình"
                    insights.append({
                        "score": pct,
                        "severity": severity,
                        "title": "Khách hàng rủi ro cao tăng",
                        "main_message_html": (
                            f"Số lượng khách hàng có điểm rủi ro <strong class='font-semibold'>≥ 70</strong> "
                            f"đã tăng <strong class='font-semibold text-rose-600'>{pct:.0f}%</strong> "
                            f"so với tháng trước "
                            f"(<strong>{int(high_now)}</strong> khách hàng)."
                        ),
                    })

    # ── Insight C: Tập trung outstanding vào nhóm HIGH risk ──
    if "risk_level" in latest.columns:
        latest_norm = latest.copy()
        latest_norm["risk_level"] = latest_norm["risk_level"].astype(str).str.upper().str.strip()
        total_out = float(latest_norm["outstanding"].sum())
        high_out = float(
            latest_norm.loc[latest_norm["risk_level"] == "HIGH", "outstanding"].sum()
        )
        if total_out > 0:
            high_share = high_out / total_out * 100
            if high_share > 40:
                severity = "Cao" if high_share > 60 else "Trung bình"
                insights.append({
                    "score": high_share,
                    "severity": severity,
                    "title": "Tập trung rủi ro",
                    "main_message_html": (
                        f"<strong class='font-semibold text-rose-600'>{high_share:.1f}%</strong> "
                        f"tổng công nợ đang nằm ở nhóm khách hàng "
                        f"<strong class='font-semibold'>rủi ro cao</strong>."
                    ),
                })

    # ── Insight D: Tỷ lệ thu hồi giảm ──
    if "month" in df.columns:
        monthly = df.groupby("month").agg(
            sales=("total_sales", "sum"),
            payment=("total_payment", "sum"),
        ).sort_index()
        if len(monthly) >= 2:
            last = monthly.iloc[-1]
            prev = monthly.iloc[-2]
            if last["sales"] > 0 and prev["sales"] > 0:
                rate_now = last["payment"] / last["sales"] * 100
                rate_prev = prev["payment"] / prev["sales"] * 100
                drop = rate_prev - rate_now
                if drop > 10:
                    severity = "Cao" if drop > 20 else "Trung bình"
                    insights.append({
                        "score": drop,
                        "severity": severity,
                        "title": "Tỷ lệ thu hồi giảm",
                        "main_message_html": (
                            f"Tỷ lệ thu hồi tháng này giảm "
                            f"<strong class='font-semibold text-rose-600'>{drop:.1f} điểm %</strong> "
                            f"so với tháng trước (còn <strong>{rate_now:.1f}%</strong>)."
                        ),
                    })

    # ─── Chọn insight nguy hiểm nhất ───
    if not insights:
        # Không có vấn đề lớn → tin tốt
        total_active = int((cum_per_customer["cumulative_sales"] > 0).sum())
        sug = [
            "Theo dõi định kỳ hàng tuần",
            "Cập nhật dữ liệu hóa đơn đầy đủ",
            "Phân tích sâu các khách hàng top",
        ]
        detect = ["Chưa có spike công nợ / rủi ro đột biến trên mart hiện tại"]
        assess = ["Duy trì rà soát top KH theo tuần"]
        root_ok = "Tiếp tục duy trì các hoạt động thu hồi hiện tại."
        top_safe = latest.nlargest(3, "outstanding") if not latest.empty else pd.DataFrame()
        studio = _build_priority_suggestions_studio(
            user, df, latest, cum_per_customer,
            insight_title="Tình hình ổn định",
            severity="Thấp",
            insight_score=0.0,
            detection_bullets=detect,
            assessment_bullets=assess,
            suggestions=sug,
            root_cause=root_ok,
            top_offenders=top_safe,
        )
        return jsonify({
            "ok": True,
            "data": {
                "severity": "Thấp",
                "title": "Tình hình ổn định",
                "main_message": (
                    f"Hệ thống đang theo dõi {total_active} khách hàng. "
                    f"Chưa phát hiện trend bất thường đáng chú ý trong 30 ngày qua."
                ),
                "root_cause": root_ok,
                "suggestions": sug,
                "detection_bullets": detect,
                "assessment_bullets": assess,
                "ai_metrics": _build_ai_semantic_metrics(df, latest),
                "priority_studio": studio,
            }
        })

    # Severity ranking: Cao > Trung bình > Thấp
    severity_rank = {"Cao": 0, "Trung bình": 1, "Thấp": 2}
    insights.sort(key=lambda x: (severity_rank.get(x["severity"], 99), -x["score"]))
    top = insights[0]

    # ─── Tìm 3 KH gây ra vấn đề ───
    top_offenders = latest.nlargest(3, "outstanding")
    offender_names = []
    for _, row in top_offenders.iterrows():
        name = row.get("customer_name")
        if name is None or (isinstance(name, float) and pd.isna(name)):
            name = f"KH-{row['customer_id']}"
        else:
            name = str(name).strip() or f"KH-{row['customer_id']}"
        offender_names.append(name[:25] + ("..." if len(name) > 25 else ""))

    if offender_names:
        root_cause = (
            f"{len(offender_names)} khách hàng lớn đóng góp chính: "
            + ", ".join(offender_names)
        )
    else:
        root_cause = "Cần phân tích chi tiết để xác định nguyên nhân."

    # ─── Gợi ý AI dựa trên loại insight ───
    suggestion_map = {
        "Công nợ tăng đột biến": [
            "Ưu tiên thu hồi từ top 3 khách hàng nợ lớn nhất",
            "Rà soát chính sách bán chịu cho khách hàng mới",
            "Tăng tần suất nhắc nợ tự động",
        ],
        "Khách hàng rủi ro cao tăng": [
            "Xem xét điều chỉnh hạn mức tín dụng cho nhóm rủi ro",
            "Yêu cầu thanh toán trước với KH risk score ≥ 80",
            "Phân tích nguyên nhân rủi ro tăng",
        ],
        "Tập trung rủi ro": [
            "Đa dạng hóa danh mục khách hàng",
            "Giảm tỷ trọng khách hàng nhóm rủi ro cao",
            "Áp dụng chính sách thu hồi nghiêm hơn cho nhóm C",
        ],
        "Tỷ lệ thu hồi giảm": [
            "Tăng cường nhân sự team thu hồi công nợ",
            "Áp dụng chiết khấu cho khách thanh toán sớm",
            "Đánh giá lại quy trình thu nợ hiện tại",
        ],
    }
    suggestions = suggestion_map.get(top["title"], [
        "Phân tích chi tiết dữ liệu khách hàng",
        "Theo dõi xu hướng hàng tuần",
        "Cập nhật hệ thống cảnh báo sớm",
    ])

    assessment_bullets = [
        "Xác suất trễ hạn tăng nếu không can thiệp trong 7–14 ngày",
        "Risk escalation: ưu tiên top KH + đối soát hạn mức",
    ]
    tit = top["title"]
    sc = float(top.get("score") or 0)
    if tit == "Công nợ tăng đột biến":
        detection_bullets = [
            f"Tăng ~{sc:.1f}% công nợ chưa thu so với tháng trước",
            f"Tập trung ở {len(offender_names)} khách nợ lớn" if offender_names else "Cần xem top outstanding",
            "Nhiều KH có thể thuộc nhóm ngành biến động (xây dựng / vật liệu)",
        ]
    elif tit == "Khách hàng rủi ro cao tăng":
        detection_bullets = [
            f"Số KH risk ≥70 tăng ~{sc:.0f}% so với tháng trước",
            "Danh mục đang nóng — cần giám sát tần suất follow-up",
        ]
    elif tit == "Tập trung rủi ro":
        detection_bullets = [
            f"~{sc:.1f}% tổng dư nợ tập trung ở nhóm rủi ro cao",
            "Mất cân đối danh mục — dễ sốc dòng tiền nếu 1–2 KH đứt gãy",
        ]
    elif tit == "Tỷ lệ thu hồi giảm":
        detection_bullets = [
            f"Thu hồi giảm ~{sc:.1f} điểm % so với tháng trước",
            "Dòng tiền vào chậm — ưu tiên chốt cam kết thanh toán",
        ]
    else:
        detection_bullets = ["Biến động bất thường trên mart — xem chi tiết KPI"]

    studio = _build_priority_suggestions_studio(
        user, df, latest, cum_per_customer,
        insight_title=tit,
        severity=top["severity"],
        insight_score=float(sc),
        detection_bullets=detection_bullets,
        assessment_bullets=assessment_bullets,
        suggestions=suggestions,
        root_cause=root_cause,
        top_offenders=top_offenders,
    )
    return jsonify({
        "ok": True,
        "data": {
            "severity": top["severity"],
            "title": top["title"],
            "main_message_html": top["main_message_html"],
            "root_cause": root_cause,
            "suggestions": suggestions,
            "detection_bullets": detection_bullets,
            "assessment_bullets": assessment_bullets,
            "ai_metrics": _build_ai_semantic_metrics(df, latest),
            "priority_studio": studio,
        }
    })
# ═══════════════════════════════════════════════════════════
# ENDPOINT 8: Cashflow Forecast (30 ngày tới)
# Thêm vào CUỐI file app/api/dashboard_api.py (sau /ai-insight)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/cashflow-forecast", methods=["GET"])
def get_cashflow_forecast():
    user, err = _require_auth()
    if err:
        return err

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty or "month" not in df.columns or "total_payment" not in df.columns:
        return jsonify({
            "ok": True,
            "data": {
                "total_billion": 0,
                "confidence": 0,
                "points": [],
                "historical_points": [],
                "baseline_monthly_billion": 0,
                "baseline_daily_billion": 0,
                "message": "Chưa đủ dữ liệu để dự báo",
            }
        })

    # ─── Lấy dữ liệu thanh toán 3 tháng gần nhất ───
    monthly_payment = df.groupby("month")["total_payment"].sum().sort_index()

    if len(monthly_payment) < 2:
        return jsonify({
            "ok": True,
            "data": {
                "total_billion": 0,
                "confidence": 0,
                "points": [],
                "historical_points": [],
                "baseline_monthly_billion": 0,
                "baseline_daily_billion": 0,
                "message": "Cần ít nhất 2 tháng dữ liệu để dự báo",
            }
        })

    # Lấy 3 tháng gần nhất (hoặc tất cả nếu < 3)
    recent_n = min(3, len(monthly_payment))
    recent_months = monthly_payment.tail(recent_n)
    avg_monthly_payment = float(recent_months.mean())

    # Daily inflow trung bình (giả định 30 ngày/tháng)
    daily_inflow = avg_monthly_payment / 30

    # Total predicted cho 30 ngày = average tháng (vì 30 ngày = 1 tháng)
    total_predicted = avg_monthly_payment

    # ─── Tính confidence dựa trên độ ổn định ───
    # CV (coefficient of variation) = std / mean
    if len(monthly_payment) >= 3:
        last_3 = monthly_payment.tail(3)
        mean_val = float(last_3.mean())
        std_val = float(last_3.std())
        if mean_val > 0:
            cv = std_val / mean_val
            # CV thấp → ổn định → confidence cao
            # CV = 0 → 95%, CV = 0.5 → 60%
            confidence = max(60, min(95, 95 - cv * 70))
        else:
            confidence = 60
    else:
        # Chỉ có 2 tháng → confidence thấp hơn
        confidence = 70

    # ─── Chu kỳ trước: ước lượng “thực tế” 30 ngày (cộng dồn thanh toán tháng liền trước) ───
    days = [1, 5, 10, 15, 20, 25, 30]
    prev_total = float(monthly_payment.iloc[-2]) if len(monthly_payment) >= 2 else float(avg_monthly_payment)
    prev_daily_inflow = prev_total / 30 if prev_total else daily_inflow
    historical_points = []
    for d in days:
        c = prev_daily_inflow * d
        if d >= 20:
            c *= 1.01
        historical_points.append({
            "day": f"Thực tế · ngày {d}",
            "segment": "actual",
            "day_index": d,
            "value_billion": round(c / 1e9, 2),
        })

    # ─── Generate 7 data points forecast (Day 1, 5, …) + dải tin cậy ───
    band_pct = max(0.06, min(0.28, (100.0 - float(confidence)) / 100.0 * 0.35))
    points = []
    for d in days:
        cumulative = daily_inflow * d
        if d >= 20:
            cumulative *= 1.02
        v_b = round(cumulative / 1e9, 2)
        points.append({
            "day": f"Dự báo · ngày {d}",
            "segment": "forecast",
            "day_index": d,
            "value_billion": v_b,
            "upper_billion": round(v_b * (1 + band_pct), 2),
            "lower_billion": round(max(0.0, v_b * (1 - band_pct)), 2),
        })

    baseline_monthly_b = round(avg_monthly_payment / 1e9, 2)
    baseline_daily_b = round(daily_inflow / 1e9, 4)

    data_range_cf = (
        f"{monthly_payment.index[0]} → {monthly_payment.index[-1]}"
        if len(monthly_payment) > 0 else ""
    )
    cv_label = f"CV={round(std_val / mean_val, 2)}" if len(monthly_payment) >= 3 and mean_val > 0 else "ít dữ liệu"
    conf_rationale_cf = (
        f"Hệ số biến thiên {cv_label} — "
        + ("ổn định cao" if confidence >= 85 else "ổn định trung bình" if confidence >= 70 else "biến động lớn")
    )

    return jsonify({
        "ok": True,
        "data": {
            "total_billion": round(total_predicted / 1e9, 2),
            "confidence": round(confidence, 0),
            "points": points,
            "historical_points": historical_points,
            "baseline_monthly_billion": baseline_monthly_b,
            "baseline_daily_billion": baseline_daily_b,
            "message": f"Dự báo dựa trên trung bình {recent_n} tháng gần nhất; "
                       f"đường thực tế ước lượng từ thanh toán tháng liền trước.",
            "basis_details": {
                "data_range":          data_range_cf,
                "n_months":            len(monthly_payment),
                "rolling_n":           recent_n,
                "rolling_avg_billion": baseline_monthly_b,
                "method":              f"Trung bình động {recent_n} tháng gần nhất",
                "confidence_rationale": conf_rationale_cf,
                "limitations": [
                    "Không tính biến động thị trường bên ngoài",
                    "Ước tính từ dữ liệu lịch sử — sai lệch thực tế là bình thường",
                    "Độ tin cậy là heuristic dựa trên CV, không đảm bảo chính xác",
                ],
            },
        }
    })


# ═══════════════════════════════════════════════════════════
# ENDPOINT 8b: Revenue Forecast  GET /revenue-forecast
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/revenue-forecast", methods=["GET"])
def get_revenue_forecast():
    """Dự báo doanh thu 30 ngày — fallback qua nhiều cột doanh thu."""
    user, err = _require_auth()
    if err:
        return err

    _SALES_CANDIDATE_COLS = [
        "total_sales", "total_payment", "revenue",
        "sales", "total_revenue", "amount",
    ]

    def _make_empty(msg: str = "Chưa đủ dữ liệu doanh thu để dự báo.") -> dict:
        return {
            "total_billion": 0,
            "projected_revenue_30d": 0,
            "confidence": None,
            "delta_pct": 0.0,
            "points": [],
            "historical_points": [],
            "baseline_monthly_billion": 0,
            "baseline_daily_billion": 0,
            "message": msg,
            "summary": msg,
            "comparison_period_label": None,
            "period_type": "unknown",
            "can_compare": False,
        }

    try:
        df = load_dashboard_csv(user["company_id"], user.get("role"))

        if df.empty or "month" not in df.columns:
            return jsonify({"ok": True, "data": _make_empty()})

        sales_col = next(
            (c for c in _SALES_CANDIDATE_COLS if c in df.columns),
            None,
        )
        if not sales_col:
            return jsonify({"ok": True, "data": _make_empty(
                f"Không tìm thấy cột doanh thu. Các cột hiện có: {list(df.columns)[:10]}"
            )})

        monthly_sales = df.groupby("month")[sales_col].sum().sort_index()
        gran_fc = _detect_dataset_granularity(df)

        if len(monthly_sales) < 2:
            return jsonify({
                "ok": True,
                "data": {
                    **_make_empty("Cần ít nhất 2 tháng dữ liệu để dự báo doanh thu."),
                    "period_type": gran_fc["period_type"],
                    "can_compare": gran_fc["can_compare"],
                },
            })

        recent_n = min(3, len(monthly_sales))
        avg_monthly = float(monthly_sales.tail(recent_n).mean())
        daily_inflow = avg_monthly / 30

        if len(monthly_sales) >= 3:
            last_3 = monthly_sales.tail(3)
            mean_v = float(last_3.mean())
            std_v = float(last_3.std())
            cv = std_v / mean_v if mean_v > 0 else 0
            confidence = max(60, min(95, 95 - cv * 70))
        else:
            confidence = 70.0

        delta_pct = 0.0
        comparison_period_label = None
        if gran_fc["can_compare"]:
            prev_window = monthly_sales.iloc[:-1].tail(recent_n)
            prev_avg = float(prev_window.mean()) if len(prev_window) > 0 else avg_monthly
            delta_pct = round((avg_monthly - prev_avg) / prev_avg * 100, 1) if prev_avg > 0 else 0.0
            cur_months = list(monthly_sales.tail(recent_n).index)
            prev_months = list(prev_window.index)
            if cur_months and prev_months:
                comparison_period_label = (
                    f"trung bình {recent_n} tháng "
                    f"{prev_months[0]} → {prev_months[-1]}"
                )

        # Historical: one point per actual month (YYYY-MM label)
        historical_points = [
            {
                "day": str(month_key)[:7],
                "segment": "actual",
                "value_billion": round(float(val) / 1e9, 2),
            }
            for month_key, val in monthly_sales.items()
        ]

        # Determine the next-month label for the single forecast point
        _last_m_str = str(monthly_sales.index[-1])[:7]
        try:
            _lm = datetime.strptime(_last_m_str, "%Y-%m")
            _nm = (_lm.replace(day=28) + timedelta(days=4)).replace(day=1)
            next_month_label = _nm.strftime("%Y-%m")
        except Exception:
            next_month_label = "forecast"

        band_pct = max(0.06, min(0.28, (100.0 - confidence) / 100.0 * 0.35))
        v_b = round(avg_monthly / 1e9, 2)
        points = [{
            "day": next_month_label,
            "segment": "forecast",
            "value_billion": v_b,
            "upper_billion": round(v_b * (1 + band_pct), 2),
            "lower_billion": round(max(0.0, v_b * (1 - band_pct)), 2),
        }]

        col_label = "doanh thu" if sales_col == "total_sales" else "thanh toán"
        period_type_fc = gran_fc["period_type"]
        year_fc = gran_fc["year"]

        if period_type_fc in ("monthly_snapshot", "unknown"):
            forecast_msg = (
                f"Chưa đủ chuỗi thời gian {col_label} để dự báo chính xác "
                f"({gran_fc['distinct_months']} tháng phát hiện)."
            )
        elif period_type_fc == "intra_year_timeseries" and year_fc:
            forecast_msg = (
                f"Dự báo dựa trên chuỗi {col_label} {gran_fc['distinct_months']} tháng "
                f"trong năm {year_fc} · so sánh rolling {recent_n} tháng."
            )
        else:
            forecast_msg = (
                f"Dự báo dựa trên trung bình {recent_n} tháng gần nhất từ dữ liệu {col_label}; "
                f"đường thực tế ước lượng từ tháng liền trước."
            )

        total_b = round(avg_monthly / 1e9, 2)
        data_range_rf = (
            f"{monthly_sales.index[0]} → {monthly_sales.index[-1]}"
            if len(monthly_sales) > 0 else ""
        )
        if len(monthly_sales) >= 3:
            rf_mean = float(monthly_sales.tail(3).mean())
            rf_std  = float(monthly_sales.tail(3).std())
            rf_cv   = rf_std / rf_mean if rf_mean > 0 else 0
            rf_cv_label = f"CV={round(rf_cv, 2)}"
            rf_conf_rationale = (
                f"Hệ số biến thiên {rf_cv_label} — "
                + ("ổn định cao" if confidence >= 85 else "ổn định trung bình" if confidence >= 70 else "biến động lớn")
            )
        else:
            rf_conf_rationale = "Ít dữ liệu (< 3 tháng) — độ tin cậy thấp"

        return jsonify({
            "ok": True,
            "data": {
                "total_billion": total_b,
                "projected_revenue_30d": total_b,
                "confidence": round(confidence, 0),
                "delta_pct": delta_pct,
                "comparison_period_label": comparison_period_label,
                "period_type": period_type_fc,
                "can_compare": gran_fc["can_compare"],
                "points": points,
                "historical_points": historical_points,
                "baseline_monthly_billion": total_b,
                "baseline_daily_billion": round(daily_inflow / 1e9, 4),
                "message": forecast_msg,
                "summary": forecast_msg,
                "basis_details": {
                    "data_range":           data_range_rf,
                    "n_months":             len(monthly_sales),
                    "rolling_n":            recent_n,
                    "rolling_avg_billion":  total_b,
                    "col_used":             col_label,
                    "method":               f"Trung bình động {recent_n} tháng ({col_label})",
                    "confidence_rationale": rf_conf_rationale,
                    "limitations": [
                        "Không tính biến động thị trường bên ngoài",
                        "Không phân tích mùa vụ đa năm",
                        "Ước tính từ dữ liệu lịch sử — sai lệch thực tế là bình thường",
                        "Độ tin cậy là heuristic dựa trên CV, không đảm bảo chính xác",
                    ],
                },
            },
        })

    except Exception as exc:
        import traceback as _tb
        print(f"[revenue-forecast] EXCEPTION company={user.get('company_id')}: {exc}")
        _tb.print_exc()
        return jsonify({"ok": True, "data": _make_empty("Lỗi tải dữ liệu dự báo — xem log server.")})


# ═══════════════════════════════════════════════════════════
# ENDPOINT 9: AI Copilot (Rule-based Q&A)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/copilot/ask", methods=["POST"])
def copilot_ask():
    user, err = _require_auth()
    if err:
        return err

    data = request.get_json() or {}
    question = (data.get("question") or "").strip().lower()

    if not question:
        return jsonify({"ok": False, "message": "Vui lòng nhập câu hỏi"}), 400

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({
            "ok": True,
            "data": {
                "answer": "Hiện tại chưa có dữ liệu để phân tích. Vui lòng cập nhật dữ liệu công nợ và thanh toán.",
                "items": [],
                "has_action": False,
            }
        })

    # ─── helpers ────────────────────────────────────────────────────────────
    def _resolve_display_year(frame, req_year):
        if req_year is not None:
            try:
                return int(req_year)
            except (TypeError, ValueError):
                pass
        if frame is not None and not frame.empty and "month" in frame.columns:
            m = str(frame["month"].max())
            if len(m) >= 4 and str(m[:4]).isdigit():
                return int(m[:4])
        return 2025

    display_year = _resolve_display_year(df, data.get("dashboard_year"))
    ctx_prefix = f"Dựa trên dữ liệu năm {display_year}, "

    req_hr = data.get("high_risk_count")
    try:
        req_hr = int(req_hr) if req_hr is not None else None
    except (TypeError, ValueError):
        req_hr = None
    try:
        req_debt_tr = float(data.get("debt_trend_pct")) if data.get("debt_trend_pct") is not None else None
    except (TypeError, ValueError):
        req_debt_tr = None

    cum_per_customer = df.groupby("customer_id").agg(
        cumulative_sales=("total_sales", "sum"),
        cumulative_payment=("total_payment", "sum"),
    ).reset_index()
    cum_per_customer["outstanding"] = (
        cum_per_customer["cumulative_sales"] - cum_per_customer["cumulative_payment"]
    ).clip(lower=0)

    latest = get_latest_per_customer(df)
    latest = latest.merge(
        cum_per_customer[["customer_id", "outstanding", "cumulative_sales"]],
        on="customer_id",
        how="left",
    )

    def _safe_name(row):
        name = row.get("customer_name")
        if name is None or (isinstance(name, float) and pd.isna(name)):
            return f"KH-{row['customer_id']}"
        s = str(name).strip()
        return s if s else f"KH-{row['customer_id']}"

    def _fmt_billion(value):
        v = float(value)
        if v >= 1e9:
            return f"{v/1e9:.2f} tỷ"
        elif v >= 1e6:
            return f"{v/1e6:.0f} triệu"
        else:
            return f"{v:,.0f} đ"

    def _q(*keywords):
        """Return True if any keyword is found in the question string."""
        return any(kw in question for kw in keywords)

    def _ok(answer, items, has_action=False):
        return jsonify({"ok": True, "data": {"answer": answer, "items": items, "has_action": has_action}})

    # ─── precompute shared aggregates ────────────────────────────────────────
    total_outstanding = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_with_debt = int((latest["outstanding"] > 0).sum()) if "outstanding" in latest.columns else 0
    total_customers = len(latest)
    high_risk_count = int((latest["risk_score_100"] >= 70).sum()) if "risk_score_100" in latest.columns else 0
    critical_risk_count = int((latest["risk_score_100"] >= 85).sum()) if "risk_score_100" in latest.columns else 0

    monthly_gap_series = (
        df.groupby("month")["collection_gap"].sum().sort_index()
        if "collection_gap" in df.columns
        else pd.Series(dtype=float)
    )
    if len(monthly_gap_series) >= 2:
        _last_gap = float(monthly_gap_series.iloc[-1])
        _prev_gap = float(monthly_gap_series.iloc[-2])
        trend_pct = ((_last_gap - _prev_gap) / abs(_prev_gap) * 100) if _prev_gap > 0 else 0.0
    else:
        trend_pct = req_debt_tr or 0.0
    is_increasing = trend_pct > 1.0

    # ─── helper: find customer by name in question ──────────────────────────
    def _find_customer_in_question():
        if "customer_name" not in latest.columns:
            return None
        for _, row in latest.iterrows():
            cname = str(_safe_name(row)).lower()
            if len(cname) > 3 and cname in question:
                return row
        return None

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 1 — Tổng quan / tình hình hiện tại
    # ════════════════════════════════════════════════════════════════════════
    if _q("tổng quan", "tình hình", "overview", "tóm tắt", "báo cáo tổng",
          "thế nào rồi", "hiện tại như thế nào", "tổng thể", "cái nhìn tổng",
          "tình trạng", "báo cáo nhanh"):
        top3 = latest.nlargest(3, "outstanding")
        items = []
        for _, row in top3.iterrows():
            name = _safe_name(row)
            items.append({
                "label": name[:40] + ("..." if len(name) > 40 else ""),
                "value": _fmt_billion(row["outstanding"]),
            })
        trend_txt = f"tăng {abs(trend_pct):.1f}%" if is_increasing else f"giảm {abs(trend_pct):.1f}%"
        items += [
            {"label": "Tổng công nợ chưa thu", "value": _fmt_billion(total_outstanding)},
            {"label": "KH rủi ro cao (score ≥ 70)", "value": f"{high_risk_count} KH"},
            {"label": "Xu hướng tháng này", "value": trend_txt},
        ]
        action_line = (
            f"\n\n🎯 Hành động ưu tiên: Liên hệ {min(critical_risk_count, 3)} KH có risk ≥ 85 "
            f"và {int((latest['outstanding'] > 1e9).sum()) if 'outstanding' in latest.columns else 0} "
            f"KH nợ trên 1 tỷ ngay hôm nay."
        )
        answer = (
            ctx_prefix
            + f"📊 Tổng quan công nợ:\n\n"
            f"• Tổng chưa thu: {_fmt_billion(total_outstanding)}\n"
            f"• Xu hướng tháng này: {trend_txt} so với tháng trước\n"
            f"• KH rủi ro cao (≥70 điểm): {high_risk_count}/{total_customers} KH\n"
            f"• KH nguy kịch (≥85 điểm): {critical_risk_count} KH"
            + action_line
        )
        return _ok(answer, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 2 — Hành động tiếp theo / nên làm gì
    # ════════════════════════════════════════════════════════════════════════
    if _q("tiếp theo", "làm gì", "nên làm", "phải làm", "hành động tiếp",
          "bước tiếp", "tiếp theo nên", "bây giờ nên", "ưu tiên làm",
          "hôm nay nên", "tôi nên", "cần làm gì", "bây giờ", "làm thế nào",
          "bắt đầu từ đâu", "bắt đầu như thế nào"):
        top1 = latest.nlargest(1, "outstanding")
        top1_name = _safe_name(top1.iloc[0]) if len(top1) > 0 else "khách hàng"
        top1_debt = float(top1.iloc[0]["outstanding"]) if len(top1) > 0 else 0.0
        items = [
            {"label": "1️⃣ Gọi điện nhắc nợ", "value": f"{top1_name[:28]} — {_fmt_billion(top1_debt)}"},
            {"label": "2️⃣ Gửi email/SMS hàng loạt", "value": f"{high_risk_count} KH risk ≥ 70"},
            {"label": "3️⃣ Tạo task theo dõi", "value": f"{critical_risk_count} KH nguy kịch"},
            {"label": "4️⃣ Rà soát cam kết hiện có", "value": "Kiểm tra lịch trả nợ"},
            {"label": "5️⃣ Báo cáo kế toán trưởng", "value": f"Xu hướng {'tăng' if is_increasing else 'giảm'} {abs(trend_pct):.1f}%"},
        ]
        answer = (
            ctx_prefix
            + f"🎯 5 hành động ưu tiên ngay hôm nay:\n\n"
            f"Dựa trên {total_customers} KH trong mart, "
            f"tổng công nợ {_fmt_billion(total_outstanding)}, "
            f"xu hướng tháng này {'TĂNG' if is_increasing else 'giảm'} {abs(trend_pct):.1f}%."
        )
        return _ok(answer, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 3 — Khách hàng quá hạn / chưa thanh toán / trễ hạn
    # ════════════════════════════════════════════════════════════════════════
    if _q("quá hạn", "trễ hạn", "chưa thanh toán", "nhiều ngày", "ngày quá hạn",
          "đã quá hạn", "không trả", "chây ì", "trễ nợ", "hạn trả"):
        if "collection_gap" in latest.columns:
            overdue_df = latest[latest["collection_gap"] > 0].sort_values(
                "collection_gap", ascending=False
            )
            n_overdue = len(overdue_df)
            total_overdue_amt = float(overdue_df["collection_gap"].sum()) if n_overdue > 0 else 0.0
            top5_ov = overdue_df.head(5)
            items = []
            for _, row in top5_ov.iterrows():
                name = _safe_name(row)
                items.append({
                    "label": name[:40] + ("..." if len(name) > 40 else ""),
                    "value": _fmt_billion(float(row["collection_gap"])),
                })
            items.append({"label": "Tổng KH có quá hạn", "value": f"{n_overdue} KH"})
            items.append({"label": "Tổng giá trị quá hạn", "value": _fmt_billion(total_overdue_amt)})
            answer = (
                ctx_prefix
                + f"⏰ Có {n_overdue} khách hàng với công nợ quá hạn, "
                f"tổng: {_fmt_billion(total_overdue_amt)}.\n\n"
                f"Top 5 quá hạn nhiều nhất được liệt kê bên dưới.\n"
                f"Khuyến nghị: Liên hệ ngay top 3 và yêu cầu xác nhận lịch thanh toán."
            )
        else:
            items = [{"label": "Ghi chú", "value": "Dữ liệu collection_gap chưa có trong mart"}]
            answer = ctx_prefix + "⚠️ Chưa có dữ liệu chi tiết về ngày quá hạn trong mart hiện tại."
        return _ok(answer, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 4 — Khách hàng X có rủi ro không?
    # ════════════════════════════════════════════════════════════════════════
    if _q("có rủi ro không", "rủi ro không", "nguy hiểm không",
          "có đáng lo không", "có lo ngại không", "có vấn đề không",
          "có nên lo", "an toàn không", "đáng tin không"):
        customer_row = _find_customer_in_question()
        if customer_row is not None:
            name = _safe_name(customer_row)
            score = int(customer_row.get("risk_score_100", 0))
            debt = float(customer_row.get("outstanding", 0))
            level = customer_row.get("risk_level", "—")
            risk_label = (
                "NGUY KỊCH" if score >= 85
                else "RỦI RO CAO" if score >= 70
                else "TRUNG BÌNH" if score >= 40
                else "THẤP"
            )
            action_rec = (
                "Cần theo dõi sát và liên hệ ngay trong hôm nay."
                if score >= 70
                else "Theo dõi định kỳ và nhắc nhở khi gần đến hạn."
            )
            items = [
                {"label": "Risk score", "value": f"{score}/100"},
                {"label": "Mức độ rủi ro", "value": risk_label},
                {"label": "Công nợ outstanding", "value": _fmt_billion(debt)},
                {"label": "Risk level (mart)", "value": str(level)},
            ]
            answer = (
                ctx_prefix
                + f"🔍 Phân tích rủi ro cho {name}:\n\n"
                f"Risk score: {score}/100 → {risk_label}\n"
                f"Công nợ outstanding: {_fmt_billion(debt)}\n\n"
                f"Đánh giá: {action_rec}"
            )
        else:
            items = [
                {"label": "KH risk ≥ 85 (nguy kịch)", "value": f"{critical_risk_count} KH"},
                {"label": "KH risk ≥ 70 (cao)", "value": f"{high_risk_count} KH"},
                {"label": "Tổng KH theo dõi", "value": f"{total_customers} KH"},
            ]
            answer = (
                ctx_prefix
                + f"🔍 Hiện có {high_risk_count}/{total_customers} KH rủi ro cao (score ≥ 70), "
                f"trong đó {critical_risk_count} nguy kịch (≥ 85).\n\n"
                f"Để kiểm tra KH cụ thể, hỏi: 'Khách hàng [tên] có rủi ro không?'"
            )
        return _ok(answer, items, has_action=False)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 5 — Vì sao KH X rủi ro cao / risk score cao
    # ════════════════════════════════════════════════════════════════════════
    if (_q("vì sao", "tại sao", "lý do", "nguyên nhân") and
            _q("rủi ro", "risk score", "điểm rủi ro", "risk cao", "điểm cao")):
        customer_row = _find_customer_in_question()
        if customer_row is not None:
            name = _safe_name(customer_row)
            score = int(customer_row.get("risk_score_100", 0))
            debt = float(customer_row.get("outstanding", 0))
            cg = customer_row.get("collection_gap", 0)
            try:
                overdue_amt = float(cg) if cg is not None and not pd.isna(cg) else 0.0
            except (TypeError, ValueError):
                overdue_amt = 0.0
            reasons = []
            if score >= 85:
                reasons.append(f"Điểm rủi ro rất cao ({score}/100) — thuộc nhóm nguy kịch")
            if debt > 2e9:
                reasons.append(f"Công nợ tích lũy lớn: {_fmt_billion(debt)}")
            if overdue_amt > 0:
                reasons.append(f"Có nợ quá hạn (collection_gap): {_fmt_billion(overdue_amt)}")
            if not reasons:
                reasons.append(f"Model ML tổng hợp tín hiệu thanh toán cho score {score}/100")
            items = [
                {"label": "Risk score", "value": f"{score}/100"},
                {"label": "Outstanding debt", "value": _fmt_billion(debt)},
                {"label": "Nợ quá hạn (collection_gap)", "value": _fmt_billion(overdue_amt) if overdue_amt > 0 else "—"},
            ]
            answer = (
                ctx_prefix
                + f"🔎 Lý do {name} có risk score cao ({score}/100):\n\n"
                + "\n".join(f"• {r}" for r in reasons)
                + f"\n\nHành động: "
                + ("Liên hệ ngay và yêu cầu thanh toán." if score >= 85
                   else "Tăng tần suất nhắc nợ và theo dõi sát.")
            )
        else:
            # Only consider customers with actual debt for collection risk ranking.
            _risk_pool = (
                latest[latest["outstanding"].fillna(0) > 0]
                if "outstanding" in latest.columns
                else latest
            )
            if _risk_pool.empty:
                _risk_pool = latest
            top1 = _risk_pool.nlargest(1, "risk_score_100")
            if len(top1) > 0:
                t = top1.iloc[0]
                t_name = _safe_name(t)
                t_score = int(t.get("risk_score_100", 0))
                t_debt = float(t.get("outstanding", 0))
            else:
                t_name, t_score, t_debt = "N/A", 0, 0.0
            items = [
                {"label": "KH rủi ro thu hồi cao nhất", "value": t_name[:35]},
                {"label": "Rủi ro thu hồi", "value": f"{t_score}/100"},
                {"label": "Dư nợ", "value": _fmt_billion(t_debt)},
            ]
            answer = (
                ctx_prefix
                + f"🔎 Để giải thích rủi ro thu hồi của KH cụ thể, hỏi: 'Vì sao [tên KH] rủi ro cao?'\n\n"
                f"KH rủi ro thu hồi cao nhất hiện tại: {t_name} (score {t_score}/100), "
                f"nợ {_fmt_billion(t_debt)}.\n\n"
                f"Rủi ro thu hồi tính từ: tỷ lệ quá hạn, số ngày trễ, quy mô công nợ và tín hiệu hành vi."
            )
        return _ok(answer, items, has_action=False)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 6 — Giao việc kế toán hôm nay
    # ════════════════════════════════════════════════════════════════════════
    if _q("kế toán", "giao việc", "việc hôm nay", "task cho", "assign", "phân công",
          "giao cho kế", "kế toán nên", "kế toán làm"):
        top_risk_n = int((latest["risk_score_100"] >= 70).sum()) if "risk_score_100" in latest.columns else 0
        items = [
            {"label": "Đối chiếu & nhắc nợ", "value": f"{min(top_risk_n, 5)} KH rủi ro cao"},
            {"label": "Bảng hạn thanh toán tuần", "value": "Cập nhật 1 lần/ngày"},
            {"label": "Ghi nhận cam kết", "value": "Partial payment nếu có"},
        ]
        answer = (
            "FIAM đề xuất giao kế toán hôm nay:\n"
            "(1) Rà soát số dư và liên hệ nhóm risk score cao,\n"
            "(2) Chuẩn bị danh sách hạn thanh toán,\n"
            "(3) Cập nhật sổ thu theo cam kết khách hàng."
        )
        return _ok(ctx_prefix + answer, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 7 — Thu hồi ưu tiên / khách nào cần liên hệ trước
    # ════════════════════════════════════════════════════════════════════════
    _thu_hoi_kw = _q(
        "thu hồi trước", "cần thu", "xử lý trước", "ưu tiên thu",
        "thu trước", "thu hồi ngay", "gấp nhất", "cần ưu tiên", "liên hệ trước",
    )
    _kh_nao_thu = (
        _q("khách hàng nào", "khach hang nao", "ai cần", "cần liên hệ", "liên hệ ai")
        and _q("thu", "ưu tiên", "hoàn", "nhắc", "gọi", "liên hệ")
    )
    if _thu_hoi_kw or _kh_nao_thu:
        top3 = latest.nlargest(3, "outstanding")
        lines = ["Nên ưu tiên thu hồi 3 khách hàng sau:", ""]
        items = []
        for i, (_, row) in enumerate(top3.iterrows(), 1):
            name = _safe_name(row)
            debt = float(row["outstanding"])
            risk = int(row.get("risk_score_100", 0))
            cg = row.get("collection_gap")
            try:
                od = max(0.0, float(cg) if cg is not None and not pd.isna(cg) else 0.0)
            except (TypeError, ValueError):
                od = 0.0
            short = name[:55] + ("…" if len(name) > 55 else "")
            act = (
                "gọi nhắc nợ trong hôm nay và yêu cầu xác nhận lịch thanh toán" if i == 1
                else "gửi email nhắc nợ kèm đề xuất thanh toán từng phần" if i == 2
                else "chuyển kế toán phụ trách theo dõi trong 24 giờ"
            )
            lines.append(
                f"{i}. {short}\n"
                f"   Công nợ: {_fmt_billion(debt)}, quá hạn: {_fmt_billion(od)}, risk: {risk}.\n"
                f"   Hành động: {act}."
            )
            items.append({"label": f"{i}. {short}", "value": f"{_fmt_billion(debt)} · Risk {risk}"})
        tail = ""
        if req_hr is not None:
            tail += f"\n\nCommand Center: {req_hr} KH rủi ro cao — xử lý song song."
        if req_debt_tr is not None and req_debt_tr > 0:
            tail += f"\nKPI công nợ biến động ~{req_debt_tr:+.1f}% so với tháng trước."
        return _ok(ctx_prefix + "\n".join(lines) + tail, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 8 — Vì sao công nợ tăng/giảm
    # ════════════════════════════════════════════════════════════════════════
    if (_q("vì sao", "tại sao", "lý do", "nguyên nhân", "giải thích") and
            _q("công nợ", "nợ tăng", "nợ giảm", "debt", "tổng nợ", "outstanding")):
        if len(monthly_gap_series) >= 2:
            _last = float(monthly_gap_series.iloc[-1])
            _prev = float(monthly_gap_series.iloc[-2])
            pct = ((_last - _prev) / abs(_prev) * 100) if _prev > 0 else 0.0
            top3 = latest.nlargest(3, "outstanding")
            items = []
            for _, row in top3.iterrows():
                name = _safe_name(row)
                items.append({
                    "label": name[:40] + ("..." if len(name) > 40 else ""),
                    "value": _fmt_billion(row["outstanding"]),
                })
            items.append({"label": "Biến động so với tháng trước", "value": f"{pct:+.1f}%"})
            answer = (
                ctx_prefix
                + f"📊 Tổng công nợ tháng này {'tăng' if pct > 0 else 'giảm'} {abs(pct):.1f}% "
                f"so với tháng trước.\n\n"
                f"Nguyên nhân chính: 3 khách hàng lớn dưới đây đóng góp phần lớn vào outstanding.\n"
                f"Hành động: {'Tăng tốc thu hồi ngay.' if pct > 5 else 'Duy trì nhịp theo dõi hiện tại.'}"
            )
            return _ok(answer, items, has_action=pct > 5)
        else:
            return _ok(ctx_prefix + "Chưa đủ dữ liệu nhiều tháng để phân tích xu hướng.", [], False)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 9 — Nhóm khách hàng rủi ro cao nhất
    # ════════════════════════════════════════════════════════════════════════
    if _q("rủi ro cao", "khách hàng rủi ro", "kh rủi ro", "ai rủi ro",
          "cao nhất", "top rủi ro", "nhóm rủi ro", "danh sách rủi ro",
          "rủi ro nhất", "nguy hiểm nhất"):
        # Zero-debt customers must NOT appear in collection risk ranking.
        _coll_pool = (
            latest[latest["outstanding"].fillna(0) > 0]
            if "outstanding" in latest.columns
            else latest
        )
        if _coll_pool.empty:
            _coll_pool = latest
        top5 = _coll_pool.nlargest(5, "risk_score_100")
        print(
            f"[TRACE_RISK_SEMANTIC_SPLIT] INTENT9: collection_pool={len(_coll_pool)} "
            f"(excluded {len(latest) - len(_coll_pool)} zero-debt)",
            flush=True,
        )
        items = []
        for _, row in top5.iterrows():
            name = _safe_name(row)
            items.append({
                "label": f"{name[:35]}{'...' if len(name) > 35 else ''} (Rủi ro thu hồi {int(row['risk_score_100'])}/100)",
                "value": _fmt_billion(row.get("outstanding", 0)),
            })
        answer = (
            ctx_prefix
            + f"🔴 Top 5 khách hàng có rủi ro thu hồi cao nhất (/{total_customers} KH):\n\n"
            f"Xếp hạng theo rủi ro thu hồi hiện tại — ưu tiên khách hàng có công nợ chưa thu."
        )
        return _ok(answer, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 10a — Dòng tiền (cashflow) — hệ thống chưa hỗ trợ
    # ════════════════════════════════════════════════════════════════════════
    if _q("dòng tiền", "cashflow", "cash flow"):
        return _ok(
            ctx_prefix + "Hiện hệ thống tập trung vào rủi ro công nợ và dự báo doanh thu; chưa có mô hình dự báo dòng tiền riêng.",
            [],
        )

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 10 — forecast_revenue: Dự báo doanh thu với temporal parsing
    # ════════════════════════════════════════════════════════════════════════
    _orig_question = (data.get("question") or "").strip()  # preserve casing for temporal parse
    if _q("dự báo", "tháng tới", "30 ngày", "tương lai",
          "revenue forecast", "forecast revenue", "dự kiến thu", "kỳ tới",
          "tháng sau", "tuần tới", "doanh thu tháng",
          "forecast", "next month", "predict", "dự kiến doanh",
          "năm tới", "quý tới", "next year", "next quarter",
          "2025", "2026", "2027"):

        print(
            f"[copilot_v1] intent=revenue_forecast question={_orig_question!r} "
            f"handler=v1/INTENT10",
            flush=True,
        )

        total_sales_all   = float(df["total_sales"].sum())   if "total_sales"   in df.columns else 0.0
        total_payment_all = float(df["total_payment"].sum()) if "total_payment" in df.columns else 0.0
        payment_rate = (total_payment_all / total_sales_all * 100) if total_sales_all > 0 else 0.0

        # ── Use new deterministic engine when available ───────────────────────
        if (
            parse_forecast_period is not None
            and build_revenue_forecast is not None
            and _get_monthly_revenue_series is not None
        ):
            monthly_series = _get_monthly_revenue_series(df)
            print(
                f"[copilot_v1] monthly_series_len={len(monthly_series)} "
                f"last_period={monthly_series.index[-1] if len(monthly_series) > 0 else 'N/A'}",
                flush=True,
            )
            if len(monthly_series) >= 3:
                last_period_ts = pd.Period(str(monthly_series.index[-1]), "M").to_timestamp()
                target_period = parse_forecast_period(_orig_question, reference_date=last_period_ts)
                fr = build_revenue_forecast(monthly_series, target_period)
                print(
                    f"[copilot_v1] target_period={target_period} "
                    f"forecast_insufficient={fr.get('insufficient', False)} "
                    f"predicted={fr.get('predicted_fmt', 'N/A')}",
                    flush=True,
                )
                if fr.get("insufficient"):
                    return _ok("Chưa đủ dữ liệu lịch sử để dự báo đáng tin cậy.", [])

                period_label = target_period.get("label", "kỳ tới")
                predicted_fmt = fr["predicted_fmt"]
                confidence = fr["confidence"]
                basis = fr["basis"]
                trend_note = fr.get("trend_note", "")
                months_used = fr["months_used"]
                months_ahead = fr["months_ahead"]

                answer_lines = [
                    f"📈 Dự báo doanh thu {period_label}: ~{predicted_fmt}",
                    "",
                    f"Cơ sở: {basis}",
                ]
                if trend_note:
                    answer_lines.append(f"Xu hướng: {trend_note}")
                answer_lines += [
                    f"Tỷ lệ thu tiền / doanh số: {payment_rate:.1f}%",
                    "",
                    f"Độ tin cậy: {confidence}",
                    "",
                    "Giới hạn dự báo:",
                    f"- Dựa trên {months_used} tháng lịch sử — không tính biến động thị trường.",
                ]
                if months_ahead > 6:
                    answer_lines.append(f"- Dự báo {months_ahead} tháng xa — độ không chắc chắn tăng theo thời gian.")
                answer_lines.append("- Kết quả thực tế có thể chênh lệch nếu có thay đổi đột ngột.")
                if payment_rate < 70:
                    answer_lines.append(f"\n⚠ Tỷ lệ thu tiền {payment_rate:.0f}% còn thấp — đẩy mạnh thu hồi.")

                items = [
                    {"label": f"Dự báo {period_label}", "value": predicted_fmt},
                    {"label": "Tỷ lệ thu tiền",         "value": f"{payment_rate:.1f}%"},
                    {"label": "Độ tin cậy",              "value": confidence},
                    {"label": "Kỳ dự báo",               "value": period_label},
                    {"label": "Số tháng phân tích",      "value": f"{months_used} tháng"},
                ]
                return _ok("\n".join(answer_lines), items)

        # ── Legacy fallback (engine unavailable or < 3 months data) ──────────
        if "total_sales" in df.columns:
            monthly_revenue = df.groupby("month")["total_sales"].sum().sort_index()
        elif "total_payment" in df.columns:
            monthly_revenue = df.groupby("month")["total_payment"].sum().sort_index()
        else:
            monthly_revenue = pd.Series(dtype=float)

        if len(monthly_revenue) < 2:
            return _ok("Chưa đủ dữ liệu lịch sử để dự báo đáng tin cậy.", [])

        recent_n = min(3, len(monthly_revenue))
        avg = float(monthly_revenue.tail(recent_n).mean())
        last_month = str(monthly_revenue.index[-1]) if len(monthly_revenue) > 0 else "gần nhất"
        nxt = pd.Period(last_month, "M") + 1
        nxt_label = f"Tháng {nxt.month}/{nxt.year}"
        answer_lines = [
            f"📈 Dự báo doanh thu {nxt_label}: ~{_fmt_billion(avg)}",
            "",
            f"Cơ sở dự báo: Trung bình {recent_n} tháng gần nhất (đến {last_month})",
            f"Tỷ lệ thu tiền / doanh số: {payment_rate:.1f}%",
        ]
        items = [
            {"label": f"Dự báo {nxt_label}", "value": _fmt_billion(avg)},
            {"label": "Số tháng phân tích",  "value": f"{recent_n} tháng"},
            {"label": "Tỷ lệ thu tiền",      "value": f"{payment_rate:.1f}%"},
        ]
        return _ok("\n".join(answer_lines), items)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 11 — Gợi ý / chiến lược giảm nợ
    # ════════════════════════════════════════════════════════════════════════
    if _q("giảm nợ", "thu hồi", "gợi ý", "khuyến nghị", "làm sao",
          "cách nào", "chiến lược", "phương án", "cải thiện", "tăng thu hồi",
          "giải pháp", "cách thu"):
        big_debtors = int((latest["outstanding"] > 1_000_000_000).sum()) if "outstanding" in latest.columns else 0
        high_risk = int((latest["risk_score_100"] >= 80).sum()) if "risk_score_100" in latest.columns else 0
        items = [
            {"label": "1️⃣ Ưu tiên thu hồi", "value": f"{big_debtors} KH nợ > 1 tỷ"},
            {"label": "2️⃣ Tăng tần suất nhắc nợ", "value": f"{high_risk} KH risk ≥ 80"},
            {"label": "3️⃣ Áp dụng chiết khấu", "value": "5-10% cho thanh toán sớm"},
            {"label": "4️⃣ Yêu cầu cọc trước", "value": "KH risk ≥ 90"},
            {"label": "5️⃣ Tự động hóa email nhắc", "value": "Quá hạn 7/15/30 ngày"},
        ]
        answer = (
            ctx_prefix
            + "💡 5 chiến lược AI đề xuất để giảm nợ quá hạn:\n\n"
            "Dựa trên phân tích dữ liệu lịch sử và pattern thanh toán của từng khách hàng."
        )
        return _ok(answer, items, has_action=True)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 12 — revenue_summary: Tổng kết doanh thu (không phải dự báo)
    # ════════════════════════════════════════════════════════════════════════
    if _q("doanh thu", "revenue", "bán hàng", "tổng bán", "doanh số") and not _q(
        "dự báo", "tháng tới", "tháng sau", "forecast", "next month",
        "kỳ tới", "predict", "dự kiến doanh",
    ):
        total_sales = float(df["total_sales"].sum()) if "total_sales" in df.columns else 0.0
        n_months = df["month"].nunique() if "month" in df.columns else 1
        avg_monthly = total_sales / n_months if n_months > 0 else 0.0
        items = [
            {"label": "Tổng doanh thu", "value": _fmt_billion(total_sales)},
            {"label": "Trung bình/tháng", "value": _fmt_billion(avg_monthly)},
            {"label": "Số tháng theo dõi", "value": f"{n_months} tháng"},
        ]
        answer = ctx_prefix + f"📈 Tổng doanh thu tích lũy: {_fmt_billion(total_sales)}"
        return _ok(answer, items)

    # ════════════════════════════════════════════════════════════════════════
    # INTENT 13 — Công nợ tổng quát
    # ════════════════════════════════════════════════════════════════════════
    if _q("công nợ", "nợ", "debt", "outstanding", "tổng nợ", "bao nhiêu nợ"):
        total_active = int((cum_per_customer["cumulative_sales"] > 0).sum())
        items = [
            {"label": "Tổng công nợ chưa thu", "value": _fmt_billion(total_outstanding)},
            {"label": "Số KH còn nợ", "value": f"{n_with_debt} / {total_active} KH"},
            {"label": "Tỷ lệ KH có nợ", "value": f"{n_with_debt/total_active*100:.1f}%" if total_active else "0%"},
        ]
        answer = ctx_prefix + f"💼 Tổng công nợ chưa thu: {_fmt_billion(total_outstanding)}"
        return _ok(answer, items)

    # ════════════════════════════════════════════════════════════════════════
    # FALLBACK — không khớp intent, nhưng vẫn trả dữ liệu thực
    # ════════════════════════════════════════════════════════════════════════
    top1_row = latest.nlargest(1, "outstanding").iloc[0] if len(latest) > 0 else None
    top1_name = _safe_name(top1_row) if top1_row is not None else "N/A"
    top1_debt = float(top1_row["outstanding"]) if top1_row is not None else 0.0
    trend_txt_fb = f"tăng {abs(trend_pct):.1f}%" if is_increasing else f"giảm {abs(trend_pct):.1f}%"
    items = [
        {"label": "Tổng công nợ chưa thu", "value": _fmt_billion(total_outstanding)},
        {"label": "KH nợ nhiều nhất", "value": f"{top1_name[:28]} — {_fmt_billion(top1_debt)}"},
        {"label": "KH rủi ro cao (≥70)", "value": f"{high_risk_count} KH"},
        {"label": "Xu hướng tháng này", "value": trend_txt_fb},
    ]
    answer = (
        ctx_prefix
        + f"🤔 Tôi chưa chắc ý bạn là gì, nhưng dựa trên dữ liệu hiện tại:\n\n"
        f"• Tổng công nợ chưa thu: {_fmt_billion(total_outstanding)}\n"
        f"• KH nợ nhiều nhất: {top1_name} ({_fmt_billion(top1_debt)})\n"
        f"• KH rủi ro cao: {high_risk_count} KH\n"
        f"• Xu hướng tháng này: {trend_txt_fb}\n\n"
        f"🎯 Hành động ưu tiên: Liên hệ ngay {min(critical_risk_count, 3)} KH có risk ≥ 85.\n\n"
        f"Bạn có thể hỏi về: công nợ · rủi ro · dự báo · quá hạn · hành động · [tên KH cụ thể]"
    )
    return _ok(answer, items, has_action=True)


# ═══════════════════════════════════════════════════════════
# ENDPOINT 9b: AI Copilot v2 — LLM-powered (natural language)
# ═══════════════════════════════════════════════════════════
@dashboard_bp.route("/copilot/ask-v2", methods=["POST"])
def copilot_ask_v2():
    """
    LLM-powered endpoint — hỗ trợ multi-company admin.
    Body: {question, dashboard_year?, high_risk_count?, debt_trend_pct?, role?, company_ids?}

    Nếu gửi company_ids (list), backend merge dữ liệu mart của tất cả công ty được phép.
    Nếu không gửi, tự động lấy tất cả công ty user thuộc về.
    """
    user, err = _require_auth()
    if err:
        return err

    if not LLM_AVAILABLE:
        return jsonify({
            "ok": True,
            "data": {
                "answer": (
                    "⚠ LLM service chưa khởi tạo được. Kiểm tra COPILOT_MODE, "
                    "OPENAI_API_KEY (openai) hoặc ANTHROPIC_API_KEY (claude) trong file .env, "
                    "và đảm bảo đã chạy: pip install openai anthropic"
                ),
                "items": [],
                "has_action": False,
                "suggested_questions": [
                    "Tổng quan công nợ toàn công ty?",
                    "Khách hàng rủi ro cao nhất?",
                    "Cảnh báo nào cần xử lý gấp?",
                ],
                "source": "unavailable",
            },
        })

    data = request.get_json() or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"ok": False, "message": "Vui lòng nhập câu hỏi"}), 400

    role = (data.get("role") or user.get("role") or "accountant").lower()
    user_role = str(user.get("role") or "").strip()

    # ─── xác định danh sách company_id được phép truy cập ────────────────────
    requested_ids: list[str] = []
    raw_ids = data.get("company_ids")
    if raw_ids and isinstance(raw_ids, list):
        requested_ids = [str(c).strip() for c in raw_ids if c and str(c).strip()]

    if user_role == "SuperAdmin":
        # SuperAdmin không bị giới hạn bởi user_companies — dùng danh sách được gửi hoặc company hiện tại
        if not requested_ids:
            cid = str(user.get("company_id") or "").strip()
            if cid:
                requested_ids = [cid]
    else:
        # Non-SuperAdmin: validate danh sách công ty dựa trên user_companies trong DB
        allowed_ids: list[str] = []
        conn_m = None
        try:
            conn_m = get_db_connection()
            if conn_m:
                cur_m = conn_m.cursor(dictionary=True)
                memberships = fetch_user_company_memberships(cur_m, int(user["user_id"]))
                allowed_ids = [
                    str(m["company_id"]).strip()
                    for m in memberships
                    if m.get("company_id")
                ]
                cur_m.close()
        except Exception:
            allowed_ids = []
        finally:
            if conn_m:
                conn_m.close()

        if not allowed_ids:
            # Fallback: dùng company_id trong session nếu DB query lỗi
            cid = str(user.get("company_id") or "").strip()
            if cid:
                allowed_ids = [cid]

        if requested_ids:
            # Lọc: chỉ giữ những company_id nằm trong danh sách được phép
            requested_ids = [c for c in requested_ids if c in allowed_ids]
        else:
            # Không truyền company_ids → dùng tất cả công ty user thuộc về
            requested_ids = allowed_ids

    if not requested_ids:
        return jsonify({
            "ok": True,
            "data": {
                "answer": "Chưa có dữ liệu mart. Vui lòng cập nhật dữ liệu công nợ.",
                "items": [],
                "has_action": False,
                "suggested_questions": [],
                "source": "empty",
            }
        })

    # ─── load và merge DataFrames từ nhiều công ty ───────────────────────────
    dfs: list = []
    companies_loaded: list[dict] = []
    for cid in requested_ids:
        cdf = load_dashboard_csv(cid, user_role)
        if not cdf.empty:
            cdf = cdf.copy()
            cdf["_company_id"] = cid  # tag để phân biệt nguồn
            dfs.append(cdf)
            companies_loaded.append({"company_id": cid})

    if not dfs:
        return jsonify({
            "ok": True,
            "data": {
                "answer": "Chưa có dữ liệu mart. Vui lòng cập nhật dữ liệu công nợ.",
                "items": [],
                "has_action": False,
                "suggested_questions": [],
                "source": "empty",
            }
        })

    df = pd.concat(dfs, ignore_index=True) if len(dfs) > 1 else dfs[0]

    # ─── precompute ───────────────────────────────────────────────────────────
    def _resolve_year(frame, req_year):
        if req_year is not None:
            try:
                return int(req_year)
            except (TypeError, ValueError):
                pass
        if frame is not None and not frame.empty and "month" in frame.columns:
            m = str(frame["month"].max())
            if len(m) >= 4 and str(m[:4]).isdigit():
                return int(m[:4])
        return 2025

    display_year = _resolve_year(df, data.get("dashboard_year"))

    cum = df.groupby("customer_id").agg(
        cum_sales=("total_sales", "sum"),
        cum_payment=("total_payment", "sum"),
    ).reset_index()
    cum["outstanding"] = (cum["cum_sales"] - cum["cum_payment"]).clip(lower=0)

    latest = get_latest_per_customer(df)
    latest = latest.merge(
        cum[["customer_id", "outstanding", "cum_sales"]],
        on="customer_id",
        how="left",
    )

    # ─── Enrich latest với aging_days_since_last_payment từ v2 mart (nếu có) ──
    # Mart chính (risk_dashboard_table.csv) chỉ có collection_gap (số tiền),
    # v2 mart mới có aging_days_since_last_payment hoặc avg_delay_days (số ngày thực).
    if "aging_days_since_last_payment" not in latest.columns:
        aging_map: dict = {}
        for _cid in requested_ids:
            v2 = _risk_dashboard_v2_enrichment_by_customer(_cid)
            for cust_id, v2_info in v2.items():
                ad = v2_info.get("aging_days_since_last_payment")
                if ad is not None and isinstance(ad, (int, float)) and 0 < int(ad) <= 3650:
                    aging_map[str(cust_id)] = int(ad)
        if aging_map and "customer_id" in latest.columns:
            latest = latest.copy()
            latest["aging_days_since_last_payment"] = (
                latest["customer_id"].astype(str).map(aging_map)
            )
            n_enriched = latest["aging_days_since_last_payment"].notna().sum()
            print(
                f"[copilot_ask_v2] enriched aging_days_since_last_payment "
                f"for {n_enriched}/{len(latest)} customers from v2 mart",
                flush=True,
            )

    # ─── alerts + tasks từ tất cả công ty ────────────────────────────────────
    alerts_list: list = []
    tasks_list: list = []
    try:
        conn = get_db_connection()
        if conn:
            cur = conn.cursor(dictionary=True)
            placeholders = ",".join(["%s"] * len(requested_ids))
            cur.execute(
                f"SELECT title, message, status FROM dashboard_alerts "
                f"WHERE company_id IN ({placeholders}) AND status!='resolved' "
                f"ORDER BY created_at DESC LIMIT 10",
                tuple(requested_ids),
            )
            alerts_list = cur.fetchall() or []
            cur.execute(
                f"SELECT title, priority, state FROM dashboard_tasks "
                f"WHERE company_id IN ({placeholders}) AND state IN ('todo','in_progress') "
                f"ORDER BY created_at DESC LIMIT 10",
                tuple(requested_ids),
            )
            tasks_list = cur.fetchall() or []
            cur.close()
            conn.close()
    except Exception:
        pass

    # ─── debug: log request context ──────────────────────────────────────────
    print(
        f"[copilot_v2] question={question!r} "
        f"role={role} display_year={display_year} "
        f"companies={[c['company_id'] for c in companies_loaded]} "
        f"df_shape={df.shape} df_cols={list(df.columns[:10])}",
        flush=True,
    )

    # ─── call LLM service ────────────────────────────────────────────────────
    try:
        result = ask_copilot_llm(
            question=question,
            df=df,
            latest=latest,
            role=role,
            display_year=display_year,
            alerts=alerts_list,
            tasks=tasks_list,
            companies=companies_loaded,
        )
    except Exception as exc:
        import traceback
        traceback.print_exc()
        result = {
            "answer": f"⚠ LLM gặp lỗi không mong đợi ({type(exc).__name__}). Vui lòng thử lại.",
            "items": [],
            "has_action": False,
            "suggested_questions": [
                "Tổng quan công nợ toàn công ty?",
                "Khách hàng rủi ro cao nhất?",
            ],
            "source": f"error:{type(exc).__name__}",
        }

    print(
        f"[copilot_v2_done] intent={result.get('intent','?')} "
        f"source={result.get('source','?')} "
        f"answer_preview={result.get('answer','')[:120]!r}",
        flush=True,
    )
    return jsonify({"ok": True, "data": result})


# ═══════════════════════════════════════════════════════════
# COPILOT CONVERSATION MEMORY
# ═══════════════════════════════════════════════════════════

@dashboard_bp.route("/copilot/conversations", methods=["POST"])
def create_copilot_conversation():
    """Create a new conversation session.
    Body: {title?}  — title is optional; if omitted a default is used.
    """
    user, err = _require_auth()
    if err:
        return err
    if not MEMORY_AVAILABLE:
        return jsonify({"ok": False, "message": "Conversation memory unavailable"}), 503

    workspace_id = str(user.get("company_id") or "").strip()
    if not workspace_id:
        return jsonify({"ok": False, "message": "Workspace không xác định"}), 400

    data = request.get_json() or {}
    title = (data.get("title") or "Cuộc hội thoại mới").strip()[:255]
    user_id = int(user["user_id"])

    conv_id = create_conversation(workspace_id, user_id, title)
    if conv_id is None:
        return jsonify({"ok": False, "message": "Không tạo được cuộc hội thoại"}), 500

    return jsonify({
        "ok": True,
        "data": {"id": conv_id, "title": title, "workspace_id": workspace_id, "message_count": 0},
    }), 201


@dashboard_bp.route("/copilot/conversations", methods=["GET"])
def list_copilot_conversations():
    """List recent conversations for the current user (workspace-scoped)."""
    user, err = _require_auth()
    if err:
        return err
    if not MEMORY_AVAILABLE:
        return jsonify({"ok": True, "data": []})

    workspace_id = str(user.get("company_id") or "").strip()
    if not workspace_id:
        return jsonify({"ok": True, "data": []})

    user_id = int(user["user_id"])
    convs = list_conversations(workspace_id, user_id)
    return jsonify({"ok": True, "data": convs})


@dashboard_bp.route("/copilot/conversations/<int:conv_id>/messages", methods=["GET"])
def get_copilot_messages(conv_id: int):
    """Get all messages for a conversation.  Workspace-isolation enforced."""
    user, err = _require_auth()
    if err:
        return err
    if not MEMORY_AVAILABLE:
        return jsonify({"ok": True, "data": []})

    workspace_id = str(user.get("company_id") or "").strip()
    msgs = get_conv_messages(conv_id, workspace_id)
    return jsonify({"ok": True, "data": msgs})


@dashboard_bp.route("/copilot/conversations/<int:conv_id>/message", methods=["POST"])
def send_copilot_message(conv_id: int):
    """
    Send a user message to an existing conversation and get an AI response.
    Loads last 10 messages as context; carries over entity references.

    Body: {question, dashboard_year?, role?, company_ids?}
    [TRACE_COPILOT_MEMORY] [TRACE_CONVERSATION_CONTEXT] [TRACE_ENTITY_CARRY_FORWARD]
    """
    user, err = _require_auth()
    if err:
        return err

    if not MEMORY_AVAILABLE:
        return jsonify({"ok": False, "message": "Conversation memory unavailable"}), 503

    workspace_id = str(user.get("company_id") or "").strip()
    if not workspace_id:
        return jsonify({"ok": False, "message": "Workspace không xác định"}), 400

    # Verify conversation ownership (workspace isolation)
    conv = get_conversation(conv_id, workspace_id)
    if not conv:
        return jsonify({"ok": False, "message": "Cuộc hội thoại không tồn tại hoặc không có quyền truy cập"}), 404

    data = request.get_json() or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"ok": False, "message": "Vui lòng nhập câu hỏi"}), 400

    role = (data.get("role") or user.get("role") or "accountant").lower()
    user_role = str(user.get("role") or "").strip()
    _req_year = data.get("dashboard_year")
    display_year = int(_req_year) if _req_year else 2025

    # ── Resolve company scope (same logic as /ask-v2) ────────────────────────
    requested_ids: list = []
    raw_ids = data.get("company_ids")
    if raw_ids and isinstance(raw_ids, list):
        requested_ids = [str(c).strip() for c in raw_ids if c and str(c).strip()]

    if user_role == "SuperAdmin":
        if not requested_ids:
            cid = str(user.get("company_id") or "").strip()
            if cid:
                requested_ids = [cid]
    else:
        allowed_ids: list = []
        conn_m = None
        try:
            conn_m = get_db_connection()
            if conn_m:
                cur_m = conn_m.cursor(dictionary=True)
                memberships = fetch_user_company_memberships(cur_m, int(user["user_id"]))
                allowed_ids = [str(m["company_id"]).strip() for m in memberships if m.get("company_id")]
                cur_m.close()
        except Exception:
            allowed_ids = []
        finally:
            if conn_m:
                conn_m.close()
        if not allowed_ids:
            cid = str(user.get("company_id") or "").strip()
            if cid:
                allowed_ids = [cid]
        if requested_ids:
            requested_ids = [c for c in requested_ids if c in allowed_ids]
        else:
            requested_ids = allowed_ids

    if not requested_ids:
        requested_ids = [workspace_id]

    # ── Load mart data ────────────────────────────────────────────────────────
    dfs = []
    companies_loaded = []
    for cid in requested_ids:
        cdf = load_dashboard_csv(cid, user_role)
        if not cdf.empty:
            cdf = cdf.copy()
            cdf["_company_id"] = cid
            dfs.append(cdf)
            companies_loaded.append({"company_id": cid})

    if not dfs:
        no_data_reply = (
            "Chưa có dữ liệu mart. Vui lòng cập nhật dữ liệu công nợ."
        )
        add_message(conv_id, "user", question)
        add_message(conv_id, "assistant", no_data_reply)
        return jsonify({"ok": True, "data": {
            "answer": no_data_reply, "items": [], "has_action": False,
            "suggested_questions": [], "source": "empty",
        }})

    df = pd.concat(dfs, ignore_index=True) if len(dfs) > 1 else dfs[0]

    # Resolve display year from mart data when not explicitly requested
    if not _req_year and not df.empty and "month" in df.columns:
        _m = str(df["month"].max())
        if len(_m) >= 4 and _m[:4].isdigit():
            display_year = int(_m[:4])

    # Latest per-customer view — with cumulative outstanding (same contract as copilot_ask_v2)
    # The mart CSV has no `outstanding` column; compute it as cumulative sales − payments
    # so that get_top_risk_customer / get_high_risk_customer_list can filter collection exposure.
    cum_m = df.groupby("customer_id").agg(
        cum_sales=("total_sales", "sum"),
        cum_payment=("total_payment", "sum"),
    ).reset_index()
    cum_m["outstanding"] = (cum_m["cum_sales"] - cum_m["cum_payment"]).clip(lower=0)
    latest = get_latest_per_customer(df)
    latest = latest.merge(cum_m[["customer_id", "outstanding", "cum_sales"]], on="customer_id", how="left")

    # Alerts + tasks across companies
    alerts: list = []
    tasks_list: list = []
    conn_at = None
    try:
        conn_at = get_db_connection()
        if conn_at:
            cur_at = conn_at.cursor(dictionary=True)
            for cid in requested_ids:
                cur_at.execute(
                    "SELECT title, message, status FROM dashboard_alerts WHERE company_id=%s AND status='active' LIMIT 20",
                    (cid,),
                )
                alerts.extend(cur_at.fetchall() or [])
                cur_at.execute(
                    "SELECT title, priority, state FROM dashboard_tasks WHERE company_id=%s AND state!='done' LIMIT 20",
                    (cid,),
                )
                tasks_list.extend(cur_at.fetchall() or [])
            cur_at.close()
    except Exception:
        pass
    finally:
        if conn_at:
            conn_at.close()

    # ── Build context window for multi-turn memory ────────────────────────────
    context_window = get_context_window(conv_id, workspace_id, n=10)
    carried_entities = extract_carried_entities(context_window)
    history_prefix = build_history_prompt(context_window)

    # ── Follow-up gating: classify raw question intent FIRST ─────────────────
    # CRITICAL: detect_intent must run on the raw question alone, never on the
    # history-enriched string. Prepending history before intent detection causes
    # prior conversation keywords (e.g. "rủi ro" from Q1) to contaminate routing
    # for an independent Q2 (e.g. "Doanh thu tháng tới?").
    _raw_intent = detect_intent(question) if LLM_AVAILABLE else "general"
    _is_followup = is_followup_question(question, _raw_intent)

    # Only inject history when the question genuinely needs prior context.
    # Standalone questions (revenue_forecast, industry_risk, risk_customer, …)
    # must be routed from their own words, not contaminated by history.
    history_injected = False
    enriched_question = question
    if history_prefix and _is_followup:
        enriched_question = history_prefix + f"Câu hỏi mới: {question}"
        if carried_entities.get("customer_name"):
            enriched_question += f"\n[Khách hàng đang được đề cập: {carried_entities['customer_name']}]"
        history_injected = True

    print(
        f"[TRACE_COPILOT_MEMORY] conv={conv_id} history_turns={len(context_window)} "
        f"carried_entities={list(carried_entities.keys())} question={question[:80]!r}",
        flush=True,
    )
    _final_preview = enriched_question[:120] if history_injected else question[:120]
    print(
        f"[TRACE_MEMORY_CONTEXT_DECISION]\n"
        f"  raw_question={question[:80]!r}\n"
        f"  raw_intent={_raw_intent}\n"
        f"  is_followup={_is_followup}\n"
        f"  history_injected={history_injected}\n"
        f"  final_question_preview={_final_preview!r}",
        flush=True,
    )

    # ── Call LLM engine ───────────────────────────────────────────────────────
    result: dict = {}
    try:
        if LLM_AVAILABLE:
            result = ask_copilot_llm(
                question=enriched_question,
                raw_question=question,
                df=df,
                latest=latest,
                role=role,
                display_year=display_year,
                alerts=alerts or None,
                tasks=tasks_list or None,
                companies=companies_loaded or None,
            )
        else:
            result = {
                "answer": "LLM service chưa khả dụng. Kiểm tra cấu hình COPILOT_MODE.",
                "items": [],
                "has_action": False,
                "suggested_questions": [],
                "source": "unavailable",
            }
    except Exception as exc:
        import traceback as _tb2
        _tb2.print_exc()
        result = {
            "answer": f"Đã xảy ra lỗi khi xử lý: {type(exc).__name__}",
            "items": [],
            "has_action": False,
            "suggested_questions": [],
            "source": f"error:{type(exc).__name__}",
        }

    # ── Persist messages ──────────────────────────────────────────────────────
    # Build entities payload from result for carry-forward
    result_entities = {
        "intent": result.get("intent"),
        **carried_entities,
    }
    # Try to extract customer from result facts
    facts = result.get("facts") or {}
    if facts.get("customer_name"):
        result_entities["customer_name"] = str(facts["customer_name"])
    if facts.get("customer_id"):
        result_entities["customer_id"] = str(facts["customer_id"])
    if facts.get("industry"):
        result_entities["industry"] = str(facts["industry"])
    if facts.get("risk_level"):
        result_entities["risk_level"] = str(facts["risk_level"])

    # Reconstruct assistant response payload for storage (items, suggested_questions)
    assistant_payload = {
        "items": result.get("items", []),
        "suggested_questions": result.get("suggested_questions", []),
        "intent": result.get("intent"),
        "source": result.get("source"),
        "llm_used": result.get("llm_used"),
        "has_action": result.get("has_action"),
        "facts": {k: v for k, v in (facts or {}).items() if k in (
            "top_risk_customer", "top_risk_score", "top_overdue_bn", "total_outstanding_bn",
            "customer_name", "customer_id", "industry", "risk_level",
        )},
        # workflow_help fields — required for WorkflowHelpCard to re-render after reload
        "type": result.get("type"),
        "title": result.get("title"),
        "description": result.get("description"),
        "steps": result.get("steps"),
        "actions": result.get("actions"),
        "related_questions": result.get("related_questions"),
    }
    print(
        f"[TRACE_WORKFLOW_HELP_PAYLOAD] intent={result.get('intent')} "
        f"type={result.get('type')} title={result.get('title')!r}",
        flush=True,
    )

    add_message(conv_id, "user", question, intent=result.get("intent"), entities_json=result_entities)
    add_message(
        conv_id, "assistant", result.get("answer", ""),
        intent=result.get("intent"),
        entities_json=assistant_payload,
        facts_json={k: v for k, v in (facts or {}).items() if not isinstance(v, (list, dict)) or k in ("items",)},
    )

    # Auto-title conversation on first message
    if not context_window and conv.get("title") in ("Cuộc hội thoại mới", ""):
        new_title = auto_title(question)
        update_conversation_title(conv_id, workspace_id, new_title)
        result["conversation_title"] = new_title

    result["conversation_id"] = conv_id
    return jsonify({"ok": True, "data": result})


@dashboard_bp.route("/copilot/conversations/<int:conv_id>", methods=["DELETE"])
def delete_copilot_conversation(conv_id: int):
    """Delete a conversation and all its messages."""
    user, err = _require_auth()
    if err:
        return err
    if not MEMORY_AVAILABLE:
        return jsonify({"ok": False, "message": "Conversation memory unavailable"}), 503

    workspace_id = str(user.get("company_id") or "").strip()
    deleted = delete_conversation(conv_id, workspace_id)
    if not deleted:
        return jsonify({"ok": False, "message": "Không tìm thấy cuộc hội thoại hoặc không có quyền xóa"}), 404
    return jsonify({"ok": True, "data": {"deleted_id": conv_id}})


@dashboard_bp.route("/copilot/conversations/<int:conv_id>/title", methods=["PATCH"])
def rename_copilot_conversation(conv_id: int):
    """Rename a conversation."""
    user, err = _require_auth()
    if err:
        return err
    if not MEMORY_AVAILABLE:
        return jsonify({"ok": False, "message": "Conversation memory unavailable"}), 503

    data = request.get_json() or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"ok": False, "message": "Tiêu đề không được để trống"}), 400

    workspace_id = str(user.get("company_id") or "").strip()
    updated = update_conversation_title(conv_id, workspace_id, title)
    if not updated:
        return jsonify({"ok": False, "message": "Không tìm thấy cuộc hội thoại hoặc không có quyền"}), 404
    return jsonify({"ok": True, "data": {"id": conv_id, "title": title}})


# ═══════════════════════════════════════════════════════════
# RISK EXPLAIN / SIMULATION / TIMELINE / NOTIFICATIONS (MVP)
# ═══════════════════════════════════════════════════════════


@dashboard_bp.route("/risk-explain", methods=["GET"])
def get_risk_explain():
    user, err = _require_auth()
    if err:
        return err

    explain_type = (request.args.get("type") or "").strip().lower()

    if explain_type in ("global", "beeswarm", "dependence"):
        from services.shap_service import (
            get_global_bar_data,
            get_beeswarm_data,
            get_dependence_data,
        )
        cid = user["company_id"]
        if explain_type == "global":
            return jsonify({"ok": True, "data": get_global_bar_data(cid)})
        if explain_type == "beeswarm":
            return jsonify({"ok": True, "data": get_beeswarm_data(cid)})
        # dependence
        feature = (request.args.get("feature") or "").strip()
        if not feature:
            return jsonify({"ok": False, "message": "feature param required"}), 400
        return jsonify({"ok": True, "data": get_dependence_data(cid, feature)})

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({
            "ok": True,
            "data": {"drivers_global": [], "customer": None},
            "message": "Chưa có mart",
        })
    cust = (request.args.get("customer_id") or "").strip()
    out = {"drivers_global": _risk_explain_global_drivers(df), "customer": None}
    if cust:
        if ML_AVAILABLE and is_model_available():
            ml_explain = get_risk_explanation(cust)
            # Chi dung ML khi payload co source hop le (float numpy da duoc ép trong ml_model_service)
            if isinstance(ml_explain, dict) and ml_explain.get(
                "source"
            ) in ("feature_importance", "shap"):
                out["customer"] = ml_explain
            else:
                out["customer"] = _risk_explain_customer(df, cust)
        else:
            out["customer"] = _risk_explain_customer(df, cust)

    return jsonify({"ok": True, "data": out})


try:
    from services.early_warning_model_service import (
        get_explainability_for_customer as _ew_explain_customer,
        is_early_warning_model_available as _ew_model_available,
    )
    _EW_EXPLAIN_AVAILABLE = True
except Exception:
    _EW_EXPLAIN_AVAILABLE = False

    def _ew_explain_customer(df, customer_id, n_top=5):  # type: ignore[misc]
        return {"error": "Mô hình chưa sẵn sàng", "customer_id": customer_id}

    def _ew_model_available():  # type: ignore[misc]
        return False


try:
    from services.collection_recommendation_engine import generate_collection_recommendations as _gen_collection_rec
    _COLLECTION_REC_AVAILABLE = True
except Exception:
    _COLLECTION_REC_AVAILABLE = False

    def _gen_collection_rec(facts: dict) -> dict:  # type: ignore[misc]
        return {
            "priority_level": "LOW", "urgency": "Theo dõi định kỳ",
            "recommended_actions": [], "escalation_needed": False,
            "freeze_credit_recommended": False, "followup_window_hours": 168,
            "rationale": "Engine chưa sẵn sàng",
        }


@dashboard_bp.route("/early-warning/explain", methods=["GET"])
def get_early_warning_explain():
    """
    GET /api/dashboard/early-warning/explain?customer_id=<id>

    Returns SHAP/importance explainability for a specific customer's 30-day
    overdue risk prediction.

    [TRACE_EARLY_WARNING_EXPLAIN_API] emitted on every call.
    """
    user, err = _require_auth()
    if err:
        return err

    customer_id = (request.args.get("customer_id") or "").strip()
    if not customer_id:
        return jsonify({"ok": False, "message": "customer_id param required"}), 400

    print(
        f"[TRACE_EARLY_WARNING_EXPLAIN_API] user={user.get('username')} "
        f"customer_id={customer_id}",
        flush=True,
    )

    if not _EW_EXPLAIN_AVAILABLE or not _ew_model_available():
        return jsonify({
            "ok": False,
            "message": "Mô hình cảnh báo sớm chưa sẵn sàng.",
        }), 503

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({"ok": False, "message": "Chưa có dữ liệu mart"}), 404

    try:
        n_top = min(int(request.args.get("n_top") or 5), 10)
    except (TypeError, ValueError):
        n_top = 5

    result = _ew_explain_customer(df, customer_id, n_top=n_top)

    if "error" in result:
        return jsonify({"ok": False, "message": result["error"]}), 404

    return jsonify({"ok": True, "data": result})


@dashboard_bp.route("/collection-recommendation", methods=["GET"])
def get_collection_recommendation():
    """
    GET /api/dashboard/collection-recommendation?customer_id=<id>

    Returns deterministic collection action recommendation for a specific customer.
    Shared engine — same result as embedded in early-warning/explain and copilot.

    [TRACE_COLLECTION_RECOMMENDATION] emitted by the engine.
    [TRACE_COLLECTION_PRIORITY] emitted when priority >= HIGH.
    """
    user, err = _require_auth()
    if err:
        return err

    customer_id = (request.args.get("customer_id") or "").strip()
    if not customer_id:
        return jsonify({"ok": False, "message": "customer_id param required"}), 400

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    if df.empty:
        return jsonify({"ok": False, "message": "Chưa có dữ liệu mart"}), 404

    latest = get_latest_per_customer(df)
    if latest.empty or "customer_id" not in latest.columns:
        return jsonify({"ok": False, "message": "Không tìm thấy dữ liệu khách hàng"}), 404

    row_df = latest[latest["customer_id"].astype(str).str.strip() == customer_id]
    if row_df.empty:
        return jsonify({"ok": False, "message": "Không tìm thấy khách hàng"}), 404

    row = row_df.iloc[0]

    # Build customer facts from mart row
    risk_col = "display_risk_score_100" if "display_risk_score_100" in latest.columns else "risk_score_100"
    display_score = int(float(row.get(risk_col, 0) or 0))
    overdue_days = 0
    for _col in ("aging_days_since_last_payment", "avg_delay_days"):
        if _col in latest.columns:
            try:
                v = float(row.get(_col) or 0)
                if 0 < v < 9999:
                    overdue_days = int(v)
                    break
            except (TypeError, ValueError):
                pass

    outstanding = float(row.get("cumulative_outstanding", 0) or row.get("outstanding", 0) or 0)
    cname = str(row.get("customer_name", customer_id) or customer_id)
    overdue_status = "estimated" if overdue_days > 0 else "known_zero"

    customer_type = "enterprise"
    try:
        from services.risk_score_calibration import _classify_customer_type as _cr_ctype_api
        customer_type = _cr_ctype_api(cname)
    except Exception:
        pass

    payment_deterioration = False
    if "payment_ratio_3m_avg" in latest.columns:
        try:
            pr = float(row.get("payment_ratio_3m_avg") or 0)
            payment_deterioration = pr < 0.4
        except (TypeError, ValueError):
            pass

    facts = {
        "display_score": display_score,
        "overdue_days": overdue_days,
        "overdue_amount": outstanding if overdue_days > 0 else 0.0,
        "outstanding": outstanding,
        "customer_type": customer_type,
        "overdue_status": overdue_status,
        "trend_severity": "high" if display_score >= 85 else ("medium" if display_score >= 70 else "low"),
        "payment_deterioration": payment_deterioration,
    }

    rec = _gen_collection_rec(facts)
    rec["customer_id"] = customer_id
    rec["customer_name"] = cname
    rec["display_score"] = display_score
    rec["overdue_days"] = overdue_days

    return jsonify({"ok": True, "data": rec})


_SIMULATION_PRESETS: dict[str, dict] = {
    "conservative": {"overdue_relief_pct": 10.0, "collection_boost_pct":  5.0, "delay_improve_days":  5.0},
    "moderate":     {"overdue_relief_pct": 20.0, "collection_boost_pct": 15.0, "delay_improve_days": 15.0},
    "aggressive":   {"overdue_relief_pct": 40.0, "collection_boost_pct": 30.0, "delay_improve_days": 30.0},
}


def _compute_scenario_result(
    base_cf_b: float,
    total_gap: float,
    overdue_relief_pct: float,
    collection_boost_pct: float,
    delay_improve_days: float,
) -> dict:
    recovery_b = round((total_gap * (overdue_relief_pct / 100) * 0.22) / 1e9, 4)
    cf_mult_boost = 1.0 + collection_boost_pct / 100
    cf_mult_delay = 1.0 + min(0.2, delay_improve_days / 120)
    scenario_cf_b = round(max(0.0, base_cf_b * cf_mult_boost * cf_mult_delay + recovery_b * 0.6), 4)
    delta_cf = round(scenario_cf_b - base_cf_b, 4)

    boost_val   = round(base_cf_b * (collection_boost_pct / 100), 4)
    delay_val   = round(base_cf_b * cf_mult_boost * min(0.2, delay_improve_days / 120), 4)
    overdue_val = round(recovery_b * 0.6, 4)

    c1 = base_cf_b
    c2 = round(c1 + boost_val, 4)
    c3 = round(c2 + delay_val, 4)

    waterfall = [
        {"name": "Cơ sở",             "start": 0.0, "value": base_cf_b,    "end": c1,             "type": "baseline"},
        {"name": "Tăng thu hồi",       "start": c1,  "value": boost_val,   "end": c2,             "type": "positive" if boost_val   >= 0 else "negative"},
        {"name": "Cải thiện trễ hạn",  "start": c2,  "value": delay_val,   "end": c3,             "type": "positive" if delay_val   >= 0 else "negative"},
        {"name": "Thu hồi nợ QH",      "start": c3,  "value": overdue_val, "end": round(c3 + overdue_val, 4), "type": "positive" if overdue_val >= 0 else "negative"},
        {"name": "Kịch bản",           "start": 0.0, "value": scenario_cf_b, "end": scenario_cf_b, "type": "total"},
    ]

    return {
        "cashflow_30d_billion":     scenario_cf_b,
        "delta_cashflow_billion":   delta_cf,
        "implied_recovery_billion": recovery_b,
        "waterfall":                waterfall,
    }


@dashboard_bp.route("/simulation", methods=["POST"])
def post_simulation():
    user, err = _require_auth()
    if err:
        return err
    body = request.get_json() or {}
    overdue_relief_pct   = max(-50.0, min(50.0,  float(body.get("overdue_relief_pct",   0))))
    collection_boost_pct = max(-30.0, min(40.0,  float(body.get("collection_boost_pct", 0))))
    delay_improve_days   = max(  0.0, min(45.0,  float(body.get("delay_improve_days",   0))))

    df = load_dashboard_csv(user["company_id"], user.get("role"))
    latest = get_latest_per_customer(df) if not df.empty else pd.DataFrame()

    total_gap = 0.0
    if not latest.empty and "collection_gap" in latest.columns:
        total_gap = float(pd.to_numeric(latest["collection_gap"], errors="coerce").fillna(0).clip(lower=0).sum())

    base_cf_b = 0.0
    base_confidence = 60.0
    if not df.empty and "month" in df.columns and "total_payment" in df.columns:
        monthly_payment = df.groupby("month")["total_payment"].sum().sort_index()
        if len(monthly_payment) >= 2:
            recent_n = min(3, len(monthly_payment))
            base_cf_b = round(float(monthly_payment.tail(recent_n).mean()) / 1e9, 4)
            if len(monthly_payment) >= 3:
                last_3 = monthly_payment.tail(3)
                mean_val = float(last_3.mean())
                std_val = float(last_3.std())
                if mean_val > 0:
                    cv = std_val / mean_val
                    base_confidence = float(max(60, min(95, 95 - cv * 70)))

    baseline = {
        "cashflow_30d_billion": base_cf_b,
        "confidence": round(base_confidence, 0),
        "total_gap_billion": round(total_gap / 1e9, 4),
    }

    presets = {
        name: {"inputs": inp, **_compute_scenario_result(base_cf_b, total_gap, **inp)}
        for name, inp in _SIMULATION_PRESETS.items()
    }

    custom_result = _compute_scenario_result(
        base_cf_b, total_gap, overdue_relief_pct, collection_boost_pct, delay_improve_days
    )
    custom_inputs = {
        "overdue_relief_pct":   overdue_relief_pct,
        "collection_boost_pct": collection_boost_pct,
        "delay_improve_days":   delay_improve_days,
    }

    return jsonify({
        "ok": True,
        "data": {
            "baseline": baseline,
            "presets":  presets,
            "custom":   {"inputs": custom_inputs, **custom_result},
            # legacy fields kept for backward compatibility
            "inputs":   custom_inputs,
            "scenario": {
                "cashflow_30d_billion":     custom_result["cashflow_30d_billion"],
                "delta_cashflow_billion":   custom_result["delta_cashflow_billion"],
                "implied_recovery_billion": custom_result["implied_recovery_billion"],
            },
            "assumptions": [
                "Mô hình đơn giản cho demo: thu từ giảm nợ quá hạn ~22% × % giảm overdue.",
                "Dòng tiền 30 ngày scale theo tỷ lệ thu và cải thiện độ trễ thanh toán.",
            ],
        },
    })


def _vn_tzinfo():
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("Asia/Ho_Chi_Minh")
    except Exception:
        return None


def _task_done_py(st):
    x = (st or "").strip()
    return x in ("Hoàn tất", "Hoàn thành")


def _parse_due_date_only(due_at):
    """Trả về date hoặc None — khớp logic SLA frontend (ISO / dd/mm/yyyy)."""
    if not due_at:
        return None
    s = str(due_at).strip()
    if not s:
        return None
    try:
        dtp = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dtp.date()
    except Exception:
        pass
    m = _re_cal.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return None


def _sla_days_overdue_py(due_at):
    d = _parse_due_date_only(due_at)
    if not d:
        return None
    tz = _vn_tzinfo()
    today = datetime.now(tz).date() if tz else datetime.now().date()
    if d >= today:
        return None
    return (today - d).days


def _infer_calendar_kind(task):
    st = (task.get("status") or "").strip().lower()
    title = (task.get("title") or "").strip().lower()
    icon = str(task.get("icon") or "")
    if "cam kết" in st or "cam kết thanh toán" in st:
        return "commitment"
    if "leo thang" in st or "escalat" in st:
        return "escalate"
    if "tranh chấp" in st or "disput" in st:
        return "other"
    if icon == "mail" or "đã gửi email" in st or "email" in title:
        return "email"
    if icon == "phone" or "đã gọi" in st or "gọi" in title or "liên hệ" in title:
        return "call"
    if "họp" in title:
        return "meeting"
    if "hẹn" in title and "thanh toán" in title:
        return "payment_meeting"
    if "mail" in title or "nhắc nợ" in title:
        return "email"
    return "other"


def _parse_due_hint_datetime(due_at, tz, now_dt):
    """Ưu tiên ngày thật; chuỗi mơ hồ → gợi ý giờ trong ngày làm việc (VN)."""
    if not due_at:
        return None
    s = str(due_at).strip()
    d_only = _parse_due_date_only(due_at)
    if d_only:
        h = int(hashlib.md5(s.encode("utf-8")).hexdigest()[:6], 16) % 9
        tm = time(9 + h, (int(hashlib.md5((s + "m").encode()).hexdigest()[:4], 16) % 4) * 15)
        if tz:
            return datetime.combine(d_only, tm, tzinfo=tz)
        return datetime.combine(d_only, tm)

    low = s.lower()
    if "trong ngày" in low or "trong ngày làm việc" in low:
        h = int(hashlib.md5(s.encode()).hexdigest()[:5], 16) % 8
        tm = time(8 + h, 30)
        d = now_dt.date()
        if tz:
            return datetime.combine(d, tm, tzinfo=tz)
        return datetime.combine(d, tm)
    if "48 giờ" in s or "48h" in low:
        return now_dt + timedelta(hours=36)
    if "cuối tuần" in low:
        wd = now_dt.weekday()
        days_ahead = (4 - wd) % 7
        d = (now_dt + timedelta(days=days_ahead)).date()
        if tz:
            return datetime.combine(d, time(14, 0), tzinfo=tz)
        return datetime.combine(d, time(14, 0))
    if "thứ 2" in low:
        wd = now_dt.weekday()
        days_ahead = (7 - wd) % 7
        if days_ahead == 0:
            days_ahead = 7
        d = (now_dt + timedelta(days=days_ahead)).date()
        if tz:
            return datetime.combine(d, time(9, 0), tzinfo=tz)
        return datetime.combine(d, time(9, 0))
    return None


def _schedule_fallback_datetime(task_id, week_start: date, tz):
    h = int(hashlib.md5(task_id.encode("utf-8")).hexdigest(), 16)
    day_off = h % 7
    hour = 8 + (h // 7) % 9
    minute = (h // 63) % 4 * 15
    d = week_start + timedelta(days=day_off)
    if tz:
        return datetime.combine(d, time(hour, minute), tzinfo=tz)
    return datetime.combine(d, time(hour, minute))


def _task_to_calendar_event(task, schedule_anchor_week: date, tz, now_dt, seq: int):
    tid = task.get("id") or f"unk-{seq}"
    kind = _infer_calendar_kind(task)
    starts = _parse_due_hint_datetime(task.get("due_at"), tz, now_dt)
    if starts is None:
        starts = _schedule_fallback_datetime(tid, schedule_anchor_week, tz)
    ends = starts + timedelta(minutes=30)
    overdue_days = _sla_days_overdue_py(task.get("due_at"))
    return {
        "id": f"cal-{tid}",
        "task_id": tid,
        "kind": kind,
        "starts_at": starts.isoformat(),
        "ends_at": ends.isoformat(),
        "title": task.get("title") or "",
        "customer_name": task.get("customer_name"),
        "amount": task.get("amount"),
        "status": task.get("status"),
        "assignee": task.get("assignee"),
        "priority": task.get("priority"),
        "overdue_days": overdue_days,
        "icon": task.get("icon"),
    }


def _parse_iso_date_cal(iso_s):
    if not iso_s:
        return None
    try:
        return datetime.fromisoformat(iso_s.replace("Z", "+00:00")).date()
    except Exception:
        return None


@dashboard_bp.route("/reminder-calendar", methods=["GET"])
def get_reminder_calendar():
    """
    Lịch nhắc việc — KPI + sự kiện suy ra từ cùng nguồn `/dashboard/tasks`
    (mart + task store), có lịch giờ gợi ý khi due_at không ISO đầy đủ.
    """
    user, err = _require_auth()
    if err:
        return err
    cid = user["company_id"]
    tz = _vn_tzinfo()
    now_dt = datetime.now(tz) if tz else datetime.now()

    qs_week = (request.args.get("week_start") or "").strip()
    if qs_week:
        try:
            y, m, d = [int(x) for x in qs_week.split("-")]
            week_start = date(y, m, d)
            if week_start.weekday() != 0:
                week_start = week_start - timedelta(days=week_start.weekday())
        except Exception:
            week_start = now_dt.date() - timedelta(days=now_dt.weekday())
    else:
        week_start = now_dt.date() - timedelta(days=now_dt.weekday())

    week_end = week_start + timedelta(days=6)

    df = load_dashboard_csv(cid, user.get("role"))
    base = _build_synthetic_tasks(df)
    merged = _merge_tasks_for_response(cid, base, 400)

    today_d = now_dt.date()
    schedule_anchor = today_d - timedelta(days=today_d.weekday())

    all_events = []
    for i, t in enumerate(merged):
        if not isinstance(t, dict):
            continue
        ev = _task_to_calendar_event(t, schedule_anchor, tz, now_dt, i)
        all_events.append(ev)

    events = []
    for ev in all_events:
        try:
            ev_start = datetime.fromisoformat(ev["starts_at"].replace("Z", "+00:00"))
        except Exception:
            continue
        if tz and ev_start.tzinfo is None:
            ev_start = ev_start.replace(tzinfo=tz)
        if ev_start.date() < week_start or ev_start.date() > week_end:
            continue
        events.append(ev)

    events.sort(key=lambda x: x.get("starts_at") or "")

    overdue_ct = 0
    for t in merged:
        if not isinstance(t, dict):
            continue
        st = (t.get("status") or "").strip()
        if _task_done_py(st) or st == "Thất bại":
            continue
        if _sla_days_overdue_py(t.get("due_at")) is not None:
            overdue_ct += 1

    today_ct = sum(
        1 for e in all_events if _parse_iso_date_cal(e.get("starts_at")) == today_d
    )

    horizon = now_dt + timedelta(hours=24)
    upcoming_ct = 0
    for e in all_events:
        try:
            s = datetime.fromisoformat(e["starts_at"].replace("Z", "+00:00"))
            if tz and s.tzinfo is None:
                s = s.replace(tzinfo=tz)
            if now_dt < s <= horizon:
                upcoming_ct += 1
        except Exception:
            pass

    commitment_today = 0
    for e in all_events:
        if _parse_iso_date_cal(e.get("starts_at")) != today_d:
            continue
        k = e.get("kind")
        st = (e.get("status") or "").lower()
        if k == "commitment" or "cam kết" in st:
            commitment_today += 1

    month_label = f"{today_d.month:02d}"
    month_total = 0
    for e in all_events:
        d = _parse_iso_date_cal(e.get("starts_at"))
        if d and d.month == today_d.month and d.year == today_d.year:
            month_total += 1

    today_events = sorted(
        [e for e in all_events if _parse_iso_date_cal(e.get("starts_at")) == today_d],
        key=lambda x: x.get("starts_at") or "",
    )[:40]

    return jsonify({
        "ok": True,
        "data": {
            "server_time_iso": now_dt.isoformat(),
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "kpis": {
                "today": {"count": today_ct, "sub": "Lịch hẹn"},
                "overdue": {"count": overdue_ct, "sub": "Cần xử lý gấp"},
                "upcoming_24h": {"count": upcoming_ct, "sub": "Trong 24 giờ tới"},
                "commitment_today": {"count": commitment_today, "sub": "Hôm nay"},
                "month_total": {"count": month_total, "sub": "Sự kiện", "month": month_label},
            },
            "events": events,
            "today_events": today_events,
            "tasks_considered": len(merged),
        },
    })


@dashboard_bp.route("/activity-timeline", methods=["GET"])
def get_activity_timeline():
    user, err = _require_auth()
    if err:
        return err
    cid = user["company_id"]
    events = []
    p, _ = _resolve_mart_csv_path(cid, user.get("role"))
    if p and p.is_file():
        try:
            mt = datetime.fromtimestamp(p.stat().st_mtime)
            sec = _sync_age_seconds(mt)
            events.append({
                "id": "mart-sync",
                "at": mt.isoformat(),
                "relative": _vn_relative_past(sec),
                "kind": "sync",
                "title": "Đồng bộ mart phân tích",
                "detail": f"Tệp {p.name}",
                "is_resolved": True,
                "status": "active",
            })
        except OSError:
            pass

    df = load_dashboard_csv(cid, user.get("role"))
    if not df.empty and "month" in df.columns:
        mx = str(df["month"].max())
        ref = events[0]["at"] if events else datetime.now().isoformat()
        events.append({
            "id": "data-scope",
            "at": ref,
            "relative": "",
            "kind": "analysis",
            "title": f"Chỉ báo & AI Insight phản ánh tới {mx}",
            "detail": "Command Center dùng bản mart mới nhất.",
            "is_resolved": True,
            "status": "active",
        })

    if not df.empty and "risk_score_100" in df.columns:
        latest = get_latest_per_customer(df)
        n_high = int((pd.to_numeric(latest["risk_score_100"], errors="coerce").fillna(0) > 70).sum())
        events.append({
            "id": "risk-scan",
            "at": events[0]["at"] if events else datetime.now().isoformat(),
            "relative": "",
            "kind": "risk",
            "title": f"Quét rủi ro: {n_high} khách điểm cao (>70)",
            "detail": "Tính trên bản ghi mới nhất theo khách.",
            "is_resolved": False,
            "status": "unresolved",
        })

    # Thêm alert events từ backend status store
    try:
        from services.alert_status_service import load_alert_statuses
        statuses = load_alert_statuses(cid)
        for alert_id, s in statuses.items():
            resolved_at_str = s.get("resolved_at")
            is_done = s.get("status") == "done"
            try:
                if resolved_at_str:
                    resolved_dt = datetime.fromisoformat(resolved_at_str.replace("Z", "+00:00"))
                    sec_ago = _sync_age_seconds(resolved_dt.replace(tzinfo=None))
                    rel = _vn_relative_past(sec_ago)
                    at_str = resolved_at_str
                else:
                    at_str = s.get("updated_at") or datetime.now().isoformat()
                    rel = ""
                events.append({
                    "id": f"alert-resolved-{alert_id}",
                    "at": at_str,
                    "relative": rel,
                    "kind": "alert",
                    "title": "Cảnh báo đã xử lý" if is_done else "Cảnh báo đang xử lý",
                    "detail": f"Alert {alert_id} — {s.get('status', 'pending')}",
                    "is_resolved": is_done,
                    "status": "resolved" if is_done else "processing",
                    "alert_id": alert_id,
                })
            except Exception:
                pass
    except Exception as exc:
        print(f"[activity-timeline] alert_statuses error: {exc}")

    # Sort mới nhất trước, gán relative cho event không có
    events.sort(key=lambda e: e.get("at", ""), reverse=True)
    for e in events:
        if not e.get("relative"):
            try:
                dt = datetime.fromisoformat(e["at"].replace("Z", "+00:00"))
                e["relative"] = _vn_relative_past(_sync_age_seconds(dt.replace(tzinfo=None)))
            except Exception:
                pass

    limit = _safe_int(request.args.get("limit", "12"), 12)
    return jsonify({"ok": True, "data": events[:limit]})


@dashboard_bp.route("/notifications", methods=["GET"])
def get_notifications():
    user, err = _require_auth()
    if err:
        return err
    cid = user["company_id"]
    items = []
    p, using_demo = _resolve_mart_csv_path(cid, user.get("role"))
    if p and p.is_file():
        try:
            mt = datetime.fromtimestamp(p.stat().st_mtime)
            items.append({
                "id": "ntf-mart",
                "title": "Dữ liệu mart",
                "body": f"{p.name} · {_vn_relative_past(_sync_age_seconds(mt))}",
                "at": mt.isoformat(),
                "level": "info",
            })
        except OSError:
            pass
    elif not p:
        items.append({
            "id": "ntf-empty",
            "title": "Chưa có mart",
            "body": "Upload hoặc cấu hình thư mục công ty.",
            "at": datetime.now().isoformat(),
            "level": "warning",
        })

    df = load_dashboard_csv(cid, user.get("role"))
    if not df.empty and "risk_score_100" in df.columns:
        latest = get_latest_per_customer(df)
        n_high = int((pd.to_numeric(latest["risk_score_100"], errors="coerce").fillna(0) > 70).sum())
        if n_high >= 5:
            items.append({
                "id": "ntf-risk",
                "title": "Tập trung rủi ro",
                "body": f"{n_high} khách có điểm rủi ro > 70 — xem Top risk.",
                "at": datetime.now().isoformat(),
                "level": "warning",
            })

    mth = None
    if not df.empty and "month" in df.columns:
        mth = str(df["month"].max())
        items.append({
            "id": "ntf-scope",
            "title": "Phạm vi dữ liệu",
            "body": f"Số liệu mới nhất theo kỳ {mth}.",
            "at": datetime.now().isoformat(),
            "level": "info",
        })

    if using_demo:
        items.append({
            "id": "ntf-demo",
            "title": "Mart mẫu",
            "body": "Đang dùng mart demo / fallback — thay bằng dữ liệu công ty khi sẵn sàng.",
            "at": datetime.now().isoformat(),
            "level": "info",
        })

    # Lời mời được chấp nhận (SaaS) — từ bảng invitations
    conn_ntf = None
    try:
        conn_ntf = get_db_connection()
        cur_ntf = conn_ntf.cursor(dictionary=True)
        cur_ntf.execute(
            """
            SELECT full_name, email, accepted_at
            FROM invitations
            WHERE company_id = %s AND status = 'accepted' AND accepted_at IS NOT NULL
            ORDER BY accepted_at DESC
            LIMIT 5
            """,
            (cid,),
        )
        for row in cur_ntf.fetchall() or []:
            at = row["accepted_at"]
            at_s = at.isoformat() if at is not None and hasattr(at, "isoformat") else datetime.now().isoformat()
            items.insert(0, {
                "id": f"inv-accept-{row['email']}-{at_s}",
                "title": "Nhân sự mới",
                "body": f"{row.get('full_name') or row['email']} đã tham gia công ty",
                "at": at_s,
                "level": "info",
            })
    except Exception:
        pass
    finally:
        if conn_ntf:
            try:
                conn_ntf.close()
            except Exception:
                pass

    return jsonify({"ok": True, "data": items[:12]})

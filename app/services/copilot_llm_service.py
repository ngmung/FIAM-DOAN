"""
app/services/copilot_llm_service.py

AI Financial Risk Analyst Copilot — context pipeline:

  User question
  → build_financial_context()       collect & summarize real mart data
  → _compact_context()              trim to 3B model window
  → _ask_ollama() / _ask_*()        send to LLM
  → _parse_llm_response()           extract structured JSON
  → {answer, items, has_action, suggested_questions, source}

COPILOT_MODE: ollama | openai | claude | local
"""
import json
import logging
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "app"))

logger = logging.getLogger(__name__)

try:
    from services.industry_intelligence import build_industry_debt_groups as _build_industry_groups
    _INDUSTRY_INTELLIGENCE_AVAILABLE = True
except ImportError:  # pragma: no cover
    _INDUSTRY_INTELLIGENCE_AVAILABLE = False

    def _build_industry_groups(df):  # type: ignore[misc]
        return {"source": "none", "industry_col": None, "groups": []}

try:
    from services.early_warning_model_service import (
        is_early_warning_model_available as _ew_model_available,
        predict_early_warning as _ew_predict,
        get_explainability_for_customer as _ew_explain_customer,
    )
    _EW_ML_AVAILABLE = True
except ImportError:  # pragma: no cover
    _EW_ML_AVAILABLE = False

    def _ew_model_available() -> bool:  # type: ignore[misc]
        return False

    def _ew_predict(df) -> list:  # type: ignore[misc]
        return []

    def _ew_explain_customer(df, customer_id, n_top=5) -> dict:  # type: ignore[misc]
        return {}

try:
    from services.risk_score_calibration import (
        calibrate_display_risk_score as _calibrate_score,
        _classify_customer_type as _classify_ctype,
    )
    _CALIBRATION_AVAILABLE = True
except ImportError:  # pragma: no cover
    _CALIBRATION_AVAILABLE = False

    def _calibrate_score(*args, **kwargs) -> dict:  # type: ignore[misc]
        return {"display_score_100": 84, "display_band": "high", "display_label_vi": "Cao",
                "score_explanation": "", "is_extreme_case": False, "cap_reason": None,
                "raw_probability": 0.0, "raw_score": 0.0}

    def _classify_ctype(name: str) -> str:  # type: ignore[misc]
        return "enterprise"

try:
    from services.customer_scope_validator import validate_customer_scope_metrics, INVALID_DISPLAY
    from services.receivable_metrics import (
        compute_overdue_from_mart_row,
        compute_customer_receivable_metrics,
        OverdueStatus,
        DataQualityStatus,
        UNKNOWN_OVERDUE_DISPLAY,
        ZERO_DEBT_COLLECTION_RISK_CAP,
        is_zero_debt_for_collection as _is_zero_debt,
        collection_priority_score as _calc_priority_score,
        materiality_tier as _calc_materiality_tier,
        financial_exposure_label as _calc_exposure_label,
        priority_label as _calc_priority_label,
    )
    _RECEIVABLE_METRICS_AVAILABLE = True
except ImportError:  # pragma: no cover
    # Fallback when running outside the app context (e.g., unit tests that import directly).
    _RECEIVABLE_METRICS_AVAILABLE = False
    INVALID_DISPLAY = "Chưa xác minh được số liệu khách hàng"
    UNKNOWN_OVERDUE_DISPLAY = "Chưa đủ dữ liệu kỳ hạn thanh toán"
    ZERO_DEBT_COLLECTION_RISK_CAP = 25

    def _is_zero_debt(outstanding, overdue_amount, overdue_days) -> bool:  # type: ignore[misc]
        return outstanding <= 0 and (overdue_amount is None or overdue_amount <= 0) and overdue_days <= 0

    class OverdueStatus:  # type: ignore[misc]
        KNOWN_ZERO = "known_zero"
        ESTIMATED  = "estimated"
        UNKNOWN    = "unknown"

    class DataQualityStatus:  # type: ignore[misc]
        VALID   = "valid"
        WARNING = "warning"
        INVALID = "invalid"

    def validate_customer_scope_metrics(  # type: ignore[misc]
        customer_id, customer_name, customer_outstanding, customer_overdue,
        portfolio_total_outstanding, risky_portfolio_debt, source_function, source_columns,
    ):
        from dataclasses import dataclass, field as _field

        @dataclass
        class _R:
            is_valid: bool = True
            violations: list = _field(default_factory=list)
            warning_message: str | None = None

        return _R()

    def compute_overdue_from_mart_row(row, customer_outstanding):  # type: ignore[misc]
        return None, OverdueStatus.UNKNOWN, 0

    def compute_customer_receivable_metrics(row, *, customer_id, customer_name,  # type: ignore[misc]
            customer_outstanding, portfolio_total, ai_warning_score,
            collection_priority, source_function=""):
        from dataclasses import dataclass as _dc, field as _f

        @_dc
        class _M:
            overdue_amount = None
            overdue_status = OverdueStatus.UNKNOWN
            overdue_days = 0
            overdue_ratio = None
            data_quality_status = DataQualityStatus.VALID
            data_quality_message = ""
            violations: list = _f(default_factory=list)

        return _M()

    def _calc_priority_score(score, overdue, debt, portfolio_debt):  # type: ignore[misc]
        return 0.0

    def _calc_materiality_tier(debt):  # type: ignore[misc]
        return "trivial"

    def _calc_exposure_label(debt):  # type: ignore[misc]
        return "Không đáng kể"

    def _calc_priority_label(p):  # type: ignore[misc]
        return "Theo dõi định kỳ"

# ─── Semantic risk-score field compatibility ──────────────────────────────────
#
# After the semantic split, the mart may carry:
#   collection_risk_score    — score calibrated for collection / debt-recovery use
#   behavioral_warning_score — score calibrated for early-warning / behavioral use
#   risk_score_100           — legacy unified score (still present in older CSVs)
#
# All helpers that need a risk score column use _resolve_risk_score_col() so
# the copilot continues to work when either the old or the new field names are
# present.

_RISK_COL_PRIORITY_GENERAL    = ("risk_score_100", "collection_risk_score", "behavioral_warning_score", "composite_risk", "risk_score")
_RISK_COL_PRIORITY_COLLECTION = ("collection_risk_score", "risk_score_100", "behavioral_warning_score", "composite_risk", "risk_score")
_RISK_COL_PRIORITY_EARLYWARNING = ("behavioral_warning_score", "risk_score_100", "collection_risk_score", "composite_risk", "risk_score")

# Graceful fallback message when no risk data is available at all.
_NO_RISK_DATA_MSG = "Không đủ dữ liệu đánh giá rủi ro hiện tại."


def _resolve_risk_score_col(df: "pd.DataFrame", context: str = "general") -> "Optional[str]":
    """
    Resolve the risk-score column from a mart DataFrame with compatibility for the
    semantic split (collection_risk_score / behavioral_warning_score / risk_score_100).

    context:
      "general"      — prefer risk_score_100 (or any available)
      "collection"   — prefer collection_risk_score
      "early_warning"— prefer behavioral_warning_score

    Emits [TRACE_RISK_FIELD_MAPPING] when a non-legacy column is used so the
    migration can be monitored in production logs.
    """
    if df is None or not hasattr(df, "columns"):
        return None
    cols = df.columns

    if context == "collection":
        priority = _RISK_COL_PRIORITY_COLLECTION
    elif context == "early_warning":
        priority = _RISK_COL_PRIORITY_EARLYWARNING
    else:
        priority = _RISK_COL_PRIORITY_GENERAL

    for col in priority:
        if col in cols:
            if col != "risk_score_100":
                print(
                    f"[TRACE_RISK_FIELD_MAPPING] context={context} "
                    f"resolved_col={col} (risk_score_100 absent or non-primary)",
                    flush=True,
                )
                logger.info(
                    "[TRACE_RISK_FIELD_MAPPING] context=%s resolved_col=%s",
                    context, col,
                )
            return col
    return None


def _safe_risk_score_from_dict(d: dict, context: str = "general") -> int:
    """
    Safe extraction of a risk score from a facts/customer dict.

    Checks the new semantic fields first (based on context), then falls back to
    legacy field names.  Never raises KeyError.

    Emits [TRACE_RISK_FIELD_MAPPING] when a non-primary field is used.
    """
    if context == "collection":
        field_priority = ("collection_risk_score", "risk_score", "risk_score_100",
                          "score_display", "score", "behavioral_warning_score")
    elif context == "early_warning":
        field_priority = ("behavioral_warning_score", "risk_score", "risk_score_100",
                          "score_display", "score", "collection_risk_score")
    else:
        field_priority = ("risk_score", "risk_score_100", "score_display", "score",
                          "collection_risk_score", "behavioral_warning_score")

    for field in field_priority:
        val = d.get(field)
        if val is not None:
            try:
                result = int(val)
                if field not in ("risk_score", "risk_score_100"):
                    print(
                        f"[TRACE_RISK_FIELD_MAPPING] dict_field={field} "
                        f"context={context} value={result}",
                        flush=True,
                    )
                return result
            except (TypeError, ValueError):
                continue
    return 0


# ─── config từ .env ──────────────────────────────────────────────────────────

COPILOT_MODE = os.getenv("COPILOT_MODE", "ollama")  # ollama | openai | claude | local

# Ollama — local LLM, offline, không cần cloud
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL    = os.getenv("OLLAMA_MODEL",    "qwen2.5-coder:3b")
OLLAMA_TIMEOUT  = int(os.getenv("OLLAMA_TIMEOUT", "180"))

# OpenAI (legacy)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL   = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")

# Anthropic Claude
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL      = os.getenv("COPILOT_CLAUDE_MODEL", "claude-haiku-4-5-20251001")

# Local fine-tuned model
COPILOT_MODEL_DIR = os.getenv("COPILOT_MODEL_DIR", str(ROOT / "models" / "copilot_finetuned"))

# ─── prompt engineering ──────────────────────────────────────────────────────

SYSTEM_PROMPT = (
    "Bạn là chuyên gia phân tích rủi ro tài chính (Financial Risk Analyst) "
    "và chiến lược thu hồi công nợ doanh nghiệp Việt Nam, làm việc với hệ thống FIAM. "
    "Nhiệm vụ: phân tích dữ liệu thực, đưa ra nhận định chính xác và hành động cụ thể. "
    "Quy tắc: "
    "(1) Luôn trích dẫn tên KH, điểm rủi ro, số tiền, số ngày cụ thể từ dữ liệu. "
    "(2) Không trả lời chung chung — nếu đã có dữ liệu thì phải dùng. "
    "(3) Không hỏi ngược người dùng nếu dữ liệu đã có trong context. "
    "(4) Đề xuất hành động ưu tiên theo mức độ rủi ro thực tế. "
    "(5) Trả lời bằng tiếng Việt, súc tích."
)

JSON_INSTRUCTION = (
    "Trả lời ĐÚNG định dạng JSON sau (không thêm text ngoài JSON):\n"
    "{\n"
    '  "answer": "3-6 câu, PHẢI nêu tên KH và số liệu cụ thể từ dữ liệu",\n'
    '  "items": [{"label": "Tên chỉ số", "value": "Giá trị cụ thể"}],\n'
    '  "has_action": true,\n'
    '  "suggested_questions": ["Câu hỏi follow-up 1", "Câu hỏi 2", "Câu hỏi 3"]\n'
    "}\n"
    "Quy tắc: items tối đa 5 phần tử. has_action=true khi gợi ý tạo task/liên hệ KH cụ thể."
)

# Compact instruction dành cho model nhỏ (3B)
# Không dùng ```json — Qwen-coder sẽ bao output bằng backtick và gây lỗi parse
_JSON_COMPACT = (
    'Trả về JSON thuần (KHÔNG dùng markdown, KHÔNG có text ngoài JSON):\n'
    '{"answer":"3-5 câu CÓ tên KH và số cụ thể","items":[{"label":"Tên","value":"Giá trị"}],'
    '"has_action":true,"suggested_questions":["câu1","câu2","câu3"]}'
)

# Fragments cho thấy Qwen đang echo instruction thay vì sinh nội dung thật
_INSTRUCTION_ECHOES: frozenset[str] = frozenset([
    "3-5 câu CÓ tên KH",
    "câu CÓ tên KH và số cụ thể",
    "Tên chỉ số", "Giá trị cụ thể",
    "câu1", "câu2", "câu3",
    "Câu trả lời bằng tiếng Việt",
    "Câu hỏi tiếp",
    "[Điền", "Điền câu trả lời",
    "Trả lời trực tiếp bằng tiếng Việt",
])

# Focused system prompt cho intent-routed responses — ngắn hơn SYSTEM_PROMPT, không bias risk
_INTENT_SYSTEM_PROMPT = (
    "Bạn là trợ lý phân tích tài chính FIAM. "
    "Chỉ trả lời đúng câu hỏi của người dùng dựa trên context được cung cấp. "
    "Không tự mở rộng sang khách hàng rủi ro nếu câu hỏi không hỏi về rủi ro/khách hàng. "
    "Nếu thiếu dữ liệu, nói rõ chưa đủ dữ liệu. "
    "Trả lời ngắn gọn bằng tiếng Việt, ưu tiên số liệu cụ thể."
)

# System prompt cho explanation-only mode — LLM KHÔNG được tự chọn/xếp hạng
_EXPLANATION_SYSTEM_PROMPT = (
    "Bạn là trợ lý tài chính FIAM. "
    "Backend hệ thống đã xác định và xếp hạng khách hàng rủi ro bằng thuật toán cố định. "
    "Nhiệm vụ của bạn: diễn giải dữ liệu đã tính sẵn thành câu giải thích rõ ràng bằng tiếng Việt. "
    "TUYỆT ĐỐI không được tự phân tích lại, thay đổi xếp hạng, hoặc đề cập khách hàng khác. "
    "Chỉ giải thích lý do dựa trên các số liệu trong phần FACTS bên dưới. "
    "Nếu không có đủ dữ liệu trong FACTS, nói rõ thiếu dữ liệu — không hallucinate tên khách hàng."
)

# --- trace / eval logging

def _log_copilot_trace(event_name: str, **fields) -> None:
    parts = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
    logger.info("[%s] %s", event_name, parts)
    print(f"[{event_name}] {parts}", flush=True)


# ─── formatting helpers ───────────────────────────────────────────────────────

def _fmt_bn(v: float) -> str:
    """Format số tiền VND thành chuỗi ngắn gọn."""
    if v >= 1e9:
        return f"{v / 1e9:.2f} tỷ"
    if v >= 1e6:
        return f"{v / 1e6:.0f} triệu"
    return f"{v:,.0f} đ"


def _safe_name(row: Any) -> str:
    """Lấy tên KH an toàn — accepts customer_name / name / company_name aliases."""
    for field in ("customer_name", "name", "company_name"):
        n = row.get(field, None)
        if n is not None and not (isinstance(n, float) and pd.isna(n)):
            s = str(n).strip()
            if s:
                return s
    return f"KH-{row.get('customer_id', '?')}"


def _safe_outstanding_from_row(row: Any) -> float:
    """Extract outstanding from a row, accepting field name aliases and collection_gap fallback.

    Priority: outstanding > current_outstanding > outstanding_amount > total_debt > collection_gap
    collection_gap is the per-period VND balance stored in the mart CSV.
    """
    for field in ("outstanding", "current_outstanding", "outstanding_amount", "total_debt"):
        val = row.get(field, None)
        if val is not None:
            try:
                f = float(val)
                if not (f != f):  # not NaN
                    return max(0.0, f)
            except (TypeError, ValueError):
                continue
    # Fallback: collection_gap is a VND balance in the mart (not days)
    gap = row.get("collection_gap", None)
    if gap is not None:
        try:
            g = float(gap)
            if not (g != g):
                return max(0.0, g)
        except (TypeError, ValueError):
            pass
    return 0.0


def _safe_str(val: Any, maxlen: int = 60) -> str:
    """Lấy giá trị string an toàn từ DataFrame cell."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).strip()
    return s[:maxlen] if len(s) > maxlen else s


def _pct_change(new: float, old: float) -> str:
    """Tính % thay đổi dạng '↑12.3%' hoặc '↓5.1%'."""
    if old == 0:
        return ""
    pct = (new - old) / abs(old) * 100
    arrow = "↑" if pct >= 0 else "↓"
    return f"{arrow}{abs(pct):.1f}%"


# ─── DETERMINISTIC BACKEND HELPERS ───────────────────────────────────────────
# Các hàm này tính toán kết quả trực tiếp từ mart data — không để LLM tự suy luận.

def _factor_level(score: int) -> str:
    """Chuyển score 0-100 thành nhãn Cao/Trung bình/Thấp."""
    if score >= 70:
        return "Cao"
    if score >= 40:
        return "Trung bình"
    return "Thấp"


def _build_risk_factor_breakdown(
    top: "pd.Series",
    overdue: int,
    prob: float,
) -> dict:
    """
    Tính 4 yếu tố rủi ro từ dữ liệu thực có trong row mart.
    Không bịa đặt — mỗi yếu tố chỉ tính khi có column tương ứng.
    Không dùng từ 'xác suất' trong bất kỳ chuỗi trả về nào.

    Returns:
      factors     — list[{key, label, score 0-100, level, detail}]
      main_drivers— list bullet strings dùng trong "Lý do cảnh báo"
      overdue_note— chuỗi trạng thái quá hạn
    """
    # ── 1. Quá hạn ───────────────────────────────────────────────────────────
    if overdue >= 90:
        overdue_score  = min(100, 50 + int(overdue / 365 * 50))
        overdue_detail = f"Quá hạn {overdue} ngày — nghiêm trọng (>90 ngày)"
    elif overdue > 0:
        overdue_score  = max(10, int(overdue / 90 * 50))
        overdue_detail = f"Quá hạn {overdue} ngày kể từ lần thanh toán cuối"
    else:
        overdue_score  = 0
        overdue_detail = "Hiện chưa ghi nhận khoản quá hạn"

    overdue_note = (
        "Hiện chưa ghi nhận khoản quá hạn."
        if overdue == 0
        else f"Quá hạn {overdue} ngày kể từ lần thanh toán cuối."
    )

    # ── 2. Hành vi thanh toán ─────────────────────────────────────────────────
    pay_score  = 0
    pay_detail = "Không đủ dữ liệu lịch sử thanh toán"

    paid_ratio: Optional[float] = None
    for _pc in ("aging_lifetime_payment_ratio", "payment_ratio_3m_avg"):
        if _pc in top.index:
            _v = top.get(_pc, None)
            if _v is not None and not pd.isna(_v):
                paid_ratio = float(_v)
                break

    months_no_pay: Optional[int] = None
    if "months_no_payment_3m" in top.index:
        _v = top.get("months_no_payment_3m", None)
        if _v is not None and not pd.isna(_v):
            months_no_pay = int(_v)

    if paid_ratio is not None:
        unpaid     = max(0.0, min(1.0, 1.0 - paid_ratio))
        pay_score  = int(unpaid * 100)
        pct        = paid_ratio * 100
        if unpaid >= 0.7:
            pay_detail = f"Tỷ lệ thu hồi thấp — mới thu được {pct:.0f}% doanh số"
        elif unpaid >= 0.4:
            pay_detail = f"Tỷ lệ thu hồi trung bình — đã thu {pct:.0f}% doanh số"
        else:
            pay_detail = f"Tỷ lệ thu hồi khá — đã thu {pct:.0f}% doanh số"
    elif months_no_pay is not None and months_no_pay > 0:
        pay_score  = min(100, months_no_pay * 34)
        pay_detail = f"{months_no_pay} tháng gần đây chưa có thanh toán"
    else:
        pay_score  = int(prob * 75)
        pay_detail = "Tần suất thanh toán chưa ổn định"

    # ── 3. Tập trung nợ ───────────────────────────────────────────────────────
    debt_score  = 0
    debt_detail = "Không đủ dữ liệu doanh thu để đánh giá"

    dtr: Optional[float] = None
    if "aging_debt_to_revenue_ratio" in top.index:
        _v = top.get("aging_debt_to_revenue_ratio", None)
        if _v is not None and not pd.isna(_v):
            dtr = float(_v)

    if dtr is not None:
        debt_score = int(min(1.0, dtr / 6.0) * 100)
        if dtr >= 3.0:
            debt_detail = f"Dư nợ tập trung cao — tương đương {dtr:.1f}× doanh thu tháng"
        elif dtr >= 1.5:
            debt_detail = f"Dư nợ vừa phải — tương đương {dtr:.1f}× doanh thu tháng"
        else:
            debt_detail = f"Dư nợ thấp so với doanh thu — {dtr:.1f}× doanh thu tháng"
    else:
        debt_score  = int(prob * 55)
        debt_detail = "Dư nợ tập trung đáng chú ý so với doanh thu"

    # ── 4. Xu hướng thu hồi ───────────────────────────────────────────────────
    trend_score  = int(prob * 100)
    trend_detail = "Mô hình AI phát hiện tín hiệu cần theo dõi"

    aging_rs: Optional[float] = None
    if "aging_risk_score" in top.index:
        _v = top.get("aging_risk_score", None)
        if _v is not None and not pd.isna(_v):
            aging_rs = float(_v)

    if aging_rs is not None:
        trend_score = int(aging_rs * 100)
        if aging_rs >= 0.7:
            trend_detail = "Xu hướng thu hồi yếu — chuỗi thanh toán không ổn định"
        elif aging_rs >= 0.4:
            trend_detail = "Xu hướng thu hồi trung bình — cần theo dõi sát"
        else:
            trend_detail = "Xu hướng thu hồi khá — lịch sử thanh toán tương đối tốt"
    elif prob >= 0.75:
        trend_detail = "Mô hình AI phát hiện tín hiệu cảnh báo đáng chú ý"

    # ── Lý do cảnh báo (bullet list cho phần "Lý do cảnh báo") ───────────────
    drivers: list[str] = []
    if overdue_score >= 50:
        drivers.append("Khoản quá hạn kéo dài")
    if pay_score >= 60:
        drivers.append("Tần suất thanh toán chưa ổn định")
    if debt_score >= 60:
        drivers.append("Dư nợ tập trung cao")
    if trend_score >= 60:
        drivers.append("Xu hướng thu hồi cần theo dõi")

    if not drivers:
        drivers.append("Tổng hợp nhiều tín hiệu cảnh báo vừa phải từ mô hình AI")

    return {
        "factors": [
            {"key": "overdue",            "label": "Quá hạn",            "score": overdue_score, "level": _factor_level(overdue_score),  "detail": overdue_detail},
            {"key": "payment_behavior",   "label": "Hành vi thanh toán", "score": pay_score,     "level": _factor_level(pay_score),      "detail": pay_detail},
            {"key": "debt_concentration", "label": "Tập trung nợ",       "score": debt_score,    "level": _factor_level(debt_score),     "detail": debt_detail},
            {"key": "collection_trend",   "label": "Xu hướng thu hồi",   "score": trend_score,   "level": _factor_level(trend_score),    "detail": trend_detail},
        ],
        "main_drivers": drivers,
        "overdue_note": overdue_note,
    }


def _risk_label(score_display: int, overdue: int) -> str:
    """
    Nhãn mức độ rủi ro — dựa trên score_display (đã được cap nếu cần).
    "nguy kịch" chỉ khi score_display >= 85 VÀ overdue > 90 (bằng chứng thực).
    Khi overdue = 0 thì score_display <= 84 nên "nguy kịch" không bao giờ xuất hiện.
    """
    if score_display >= 85 and overdue > 90:
        return "nguy kịch"
    if score_display >= 70:
        return "cao"
    if score_display >= 40:
        return "trung bình"
    return "thấp"


def _ai_signal_level(prob: float, score: int) -> str:
    """
    Mức tín hiệu AI — thay thế hoàn toàn cho 'xác suất rủi ro thanh toán X%'.
    Không bao giờ dùng chuỗi phần trăm hay từ 'xác suất'.
    """
    if prob >= 0.75 or score >= 85:
        return "Cao"
    if prob >= 0.45 or score >= 60:
        return "Trung bình"
    return "Thấp"


def get_top_risk_customer(latest: pd.DataFrame) -> Optional[dict]:
    """
    Xác định KH rủi ro thu hồi cao nhất cho collection context.

    Hard rule: zero-debt customers (outstanding=0 AND overdue=0) are excluded
    from collection ranking — they cannot be "khách hàng rủi ro thu hồi cao nhất".
    Use behavioral_warning_score / early_warning_30d for those customers instead.

    Quy tắc hiển thị:
    - score_display <= 25 khi outstanding=0 AND overdue=0 (zero-debt hard cap)
    - score_display <= 84 khi overdue_days=0 nhưng có outstanding
    - Không dùng từ 'xác suất' trong bất kỳ chuỗi trả về nào

    [TRACE_COLLECTION_RISK_SCORE] emitted with ranking decision.
    [TRACE_RISK_SEMANTIC_SPLIT] emitted when zero-debt exclusion applies.

    Returns dict với structured facts, hoặc None nếu không đủ dữ liệu.
    """
    _AGING_SENTINEL      = 9999   # sentinel từ gold_aging_features: không có lịch sử
    _MAX_VALID_OVERDUE   = 3650   # > 10 năm = lỗi dữ liệu
    _MAX_DISPLAY_NO_OVD  = 84     # cap score khi chưa có overdue xác nhận

    risk_col = _resolve_risk_score_col(latest, context="collection")
    if not risk_col or len(latest) == 0:
        return None

    # ── Zero-debt exclusion for collection ranking ────────────────────────────
    # Customers with outstanding=0 AND overdue=0 must NOT appear as top
    # collection risk — their behavioral_warning_score may still be high but
    # they have no current receivable exposure to collect.
    def _has_collection_exposure(row: "pd.Series") -> bool:
        # Accept outstanding OR any known alias; fall back to collection_gap (VND per-period).
        out = _safe_outstanding_from_row(row)
        ovd = _row_overdue(row)
        return out > 0 or ovd > 0

    collection_pool = latest[latest.apply(_has_collection_exposure, axis=1)]

    zero_debt_count = len(latest) - len(collection_pool)
    if zero_debt_count > 0:
        logger.info(
            "[TRACE_RISK_SEMANTIC_SPLIT] get_top_risk_customer: excluded %d zero-debt "
            "customers from collection ranking (outstanding=0 AND overdue_days=0)",
            zero_debt_count,
        )
        print(
            f"[TRACE_RISK_SEMANTIC_SPLIT] get_top_risk_customer: excluded "
            f"{zero_debt_count} zero-debt customers from collection pool",
            flush=True,
        )

    if collection_pool.empty:
        # All customers have zero debt — no collection risk customer to return.
        logger.info(
            "[TRACE_RISK_SEMANTIC_SPLIT] get_top_risk_customer: all %d customers "
            "have zero debt — no collection risk customer",
            len(latest),
        )
        return None

    sort_cols = [risk_col]
    ascending = [False]
    if "outstanding" in collection_pool.columns:
        sort_cols.append("outstanding")
        ascending.append(False)

    top = collection_pool.sort_values(sort_cols, ascending=ascending).iloc[0]

    score = int(top.get(risk_col, 0))
    debt  = _safe_outstanding_from_row(top)
    prob  = float(top["risk_probability"]) if "risk_probability" in top.index and not pd.isna(top.get("risk_probability")) else 0.0

    # ── overdue_days: đọc aging_days_since_last_payment hoặc avg_delay_days.
    # collection_gap là số tiền (VND) — KHÔNG phải số ngày.
    raw_overdue = None
    for _col in ("aging_days_since_last_payment", "avg_delay_days"):
        if _col in top.index:
            _v = top.get(_col, None)
            if _v is not None and not pd.isna(_v):
                raw_overdue = _v
                break

    aging_days_invalid = False
    overdue = 0
    if raw_overdue is not None and not pd.isna(raw_overdue):
        raw_int = int(raw_overdue)
        if raw_int >= _AGING_SENTINEL:
            aging_days_invalid = True
            logger.debug("[get_top_risk] sentinel=%d %s — no payment history", raw_int, _safe_name(top))
        elif raw_int > _MAX_VALID_OVERDUE:
            aging_days_invalid = True
            logger.warning("[get_top_risk] invalid aging_days name=%s raw=%d", _safe_name(top), raw_int)
        elif raw_int > 0:
            overdue = raw_int

    # Cross-check với dataset range
    if overdue > 0 and "snapshot_date" in latest.columns:
        snap_dates = pd.to_datetime(latest["snapshot_date"], errors="coerce").dropna()
        if len(snap_dates) >= 2:
            max_valid = max(int((snap_dates.max() - snap_dates.min()).days), 30) + 90
            if overdue > max_valid:
                logger.warning("[get_top_risk] overdue=%d > range+90=%d for %s — reset", overdue, max_valid, _safe_name(top))
                aging_days_invalid = True
                overdue = 0

    # ── score_display: calibrated via shared module ───────────────────────────
    score_display = _calibrated_score_display(
        score=score,
        overdue_days=overdue,
        customer_name=_safe_name(top),
        outstanding=debt,
        raw_prob=prob,
    )

    # ── Các nhãn phái sinh ────────────────────────────────────────────────────
    label    = _risk_label(score_display, overdue)
    ai_signal = _ai_signal_level(prob, score)
    breakdown = _build_risk_factor_breakdown(top, overdue, prob)

    action = _safe_str(top.get("action_suggestion", ""), 80)

    portfolio_outstanding = float(
        pd.to_numeric(latest["outstanding"], errors="coerce").fillna(0).sum()
    ) if "outstanding" in latest.columns else 0.0

    cid_val = str(top.get("customer_id", "")) if "customer_id" in top.index else ""

    # Compute overdue_amount via shared contract — never pass total debt as overdue.
    metrics = compute_customer_receivable_metrics(
        top,
        customer_id=cid_val,
        customer_name=_safe_name(top),
        customer_outstanding=debt,
        portfolio_total=portfolio_outstanding,
        ai_warning_score=float(score),
        collection_priority=0.0,
        source_function="get_top_risk_customer",
    )

    scope = validate_customer_scope_metrics(
        customer_id=cid_val,
        customer_name=_safe_name(top),
        customer_outstanding=debt,
        customer_overdue=float(metrics.overdue_amount or 0),
        portfolio_total_outstanding=portfolio_outstanding,
        risky_portfolio_debt=0.0,
        source_function="get_top_risk_customer",
        source_columns=["outstanding"],
    )

    debt_fmt_out = _fmt_bn(debt) if scope.is_valid else INVALID_DISPLAY

    _ovd_status_val = metrics.overdue_status.value if hasattr(metrics.overdue_status, "value") else str(metrics.overdue_status)
    logger.info(
        "[TRACE_COLLECTION_RISK_SCORE] [TRACE_COPILOT_FACTS] get_top_risk "
        "name=%s score=%d score_display=%d label=%s overdue_days=%d "
        "outstanding=%.0f overdue_status=%s ai_signal=%s scope_ok=%s dq_status=%s drivers=%s",
        _safe_name(top), score, score_display, label, overdue,
        debt, _ovd_status_val, ai_signal, scope.is_valid,
        metrics.data_quality_status.value if hasattr(metrics.data_quality_status, "value") else metrics.data_quality_status,
        breakdown["main_drivers"],
    )
    print(
        f"[TRACE_COLLECTION_RISK_SCORE] top_collection_risk={_safe_name(top)!r} "
        f"score_display={score_display} outstanding={debt:.0f} overdue_days={overdue}",
        flush=True,
    )

    collection_recommendation = None
    try:
        from services.collection_recommendation_engine import generate_collection_recommendations as _gen_crec
        collection_recommendation = _gen_crec({
            "display_score": score_display,
            "overdue_days": overdue,
            "overdue_amount": float(metrics.overdue_amount or 0.0),
            "outstanding": debt,
            "customer_type": _classify_ctype(_safe_name(top)) if _CALIBRATION_AVAILABLE else "enterprise",
            "overdue_status": _ovd_status_val,
            "trend_severity": "high" if score >= 85 else ("medium" if score >= 70 else "low"),
            "payment_deterioration": any(
                d in breakdown.get("main_drivers", [])
                for d in ["Tần suất thanh toán chưa ổn định", "Xu hướng thu hồi cần theo dõi"]
            ),
        })
    except Exception as _crec_exc:
        logger.debug("[TRACE_COLLECTION_RECOMMENDATION] copilot skip: %s", _crec_exc)

    return {
        "customer_name":             _safe_name(top),
        "risk_score":                score,
        "score_display":             score_display,
        "risk_label":                label,
        "overdue_days":              overdue,
        "total_debt":                debt if scope.is_valid else 0.0,
        "total_debt_fmt":            debt_fmt_out,
        "ai_signal_level":           ai_signal,
        "risk_factors":              breakdown,
        "action_suggestion":         action if action and action.lower() not in ("nan", "none", "") else "",
        "data_quality_warning":      scope.warning_message,
        "collection_recommendation": collection_recommendation,
    }


# ─── High-risk customer list helpers ─────────────────────────────────────────

_AGING_SENTINEL    = 9999
_MAX_DISPLAY_NO_OVD = 84  # kept for legacy; use _calibrated_score_display() for new code


def _calibrated_score_display(
    score: int,
    overdue_days: int,
    customer_name: str = "",
    outstanding: float = 0.0,
    ovd_amount: float = 0.0,
    raw_prob: float = 0.0,
) -> int:
    # Hard business rule: zero current collection exposure → cap at 25.
    # This customer may still have high behavioral_warning_score but must NOT
    # appear as collection-risk critical/high.
    if outstanding <= 0 and overdue_days <= 0:
        capped = min(score, ZERO_DEBT_COLLECTION_RISK_CAP)
        if capped < score:
            logger.debug(
                "[TRACE_COLLECTION_RISK_SCORE] [TRACE_RISK_SEMANTIC_SPLIT] "
                "_calibrated_score_display zero_debt cap: name=%r score=%d → %d",
                customer_name, score, capped,
            )
        return capped
    if overdue_days > 0:
        return score
    return min(score, _MAX_DISPLAY_NO_OVD)


# Financial materiality thresholds (VND) — small debts must not drive critical alerts
_DEBT_TRIVIAL_MAX   =    10_000_000   # < 10 triệu: không đáng kể
_DEBT_SMALL_MAX     =    50_000_000   # < 50 triệu: nhỏ — mức độ bị giới hạn
_DEBT_MATERIAL_MIN  =   500_000_000   # ≥ 500 triệu: trọng yếu tài chính
_DEBT_LARGE_MIN     = 1_000_000_000   # ≥ 1 tỷ: rủi ro tập trung cao


def _row_overdue(row: "pd.Series") -> int:
    """Extract verified overdue days from a DataFrame row. Returns 0 for sentinel/invalid.

    Accepts aliases: aging_days_since_last_payment, avg_delay_days, overdue_days,
    max_overdue_days.
    NOTE: collection_gap is a VND amount (outstanding balance), NOT days — never use it here.
    """
    for col in ("aging_days_since_last_payment", "avg_delay_days", "overdue_days", "max_overdue_days"):
        val = row.get(col, None)
        if val is not None and not pd.isna(val):
            try:
                v = int(val)
                if 0 < v < _AGING_SENTINEL:
                    return v
            except (TypeError, ValueError):
                continue
    return 0


def _row_main_signal(score: int, overdue: int, debt: float, all_debt: float) -> str:
    """One-line business signal for a customer card."""
    if overdue > 90:
        return f"quá hạn {overdue} ngày — ưu tiên cao"
    if overdue > 30:
        return f"quá hạn {overdue} ngày"
    if overdue > 0:
        return f"bắt đầu quá hạn {overdue} ngày"
    if score >= 85:
        return "tín hiệu AI cao — chưa quá hạn xác nhận"
    if all_debt > 0 and debt / all_debt > 0.10:
        return "dư nợ tập trung cao"
    return "tín hiệu thanh toán chưa ổn định"


# Delegates to receivable_metrics — single source of truth for these calculations.
def _materiality_tier(debt: float) -> str:
    return _calc_materiality_tier(debt)


def _financial_exposure_label(debt: float) -> str:
    return _calc_exposure_label(debt)


def _collection_priority_score(
    score: int, overdue: int, debt: float, portfolio_debt: float
) -> float:
    return _calc_priority_score(score, overdue, debt, portfolio_debt)


def _priority_label(priority: float) -> str:
    return _calc_priority_label(priority)


def get_high_risk_customer_list(latest: "pd.DataFrame", top_n: int = 10) -> list[dict]:
    """
    Return high-risk customers (risk_score_100 >= 70) sorted by collection_priority.

    Sort: composite collection_priority DESC — combines overdue severity (55%),
    AI signal (25%), debt concentration (10%), and base weight (10%), then
    multiplied by a materiality weight so trivial debts (<10M) cannot dominate.

    Each entry includes: customer_name, score, score_display, risk_label,
      overdue_days, debt, debt_fmt, main_signal,
      collection_priority, materiality_tier, financial_exposure, priority_label
    """
    risk_col = _resolve_risk_score_col(latest, context="collection")
    if not risk_col or len(latest) == 0:
        return []

    high = latest[latest[risk_col] >= 70].copy()
    if high.empty:
        return []

    # Sum outstanding using alias-aware helper so collection_gap is used when
    # the mart row has no pre-computed outstanding column.
    if "outstanding" in latest.columns:
        total_debt = float(latest["outstanding"].fillna(0).sum())
    elif "collection_gap" in latest.columns:
        total_debt = float(latest["collection_gap"].fillna(0).sum())
    else:
        total_debt = 0.0

    high["_overdue"]     = high.apply(_row_overdue, axis=1)
    high["_outstanding"] = high.apply(_safe_outstanding_from_row, axis=1)
    high["_priority"]    = high.apply(
        lambda row: _collection_priority_score(
            int(row.get(risk_col, 0)),
            int(row["_overdue"]),
            float(row["_outstanding"]),
            total_debt,
        ),
        axis=1,
    )
    high = high.sort_values("_priority", ascending=False)

    result: list[dict] = []
    for _, row in high.head(top_n * 2).iterrows():  # fetch extra to account for zero-debt exclusions
        score    = int(row.get(risk_col, 0))
        overdue  = int(row["_overdue"])
        debt     = float(row["_outstanding"])
        priority = float(row["_priority"])

        # Hard rule: zero-debt customers must NOT appear in collection risk list.
        if _is_zero_debt(debt, None, overdue):
            logger.debug(
                "[TRACE_RISK_SEMANTIC_SPLIT] get_high_risk_customer_list: "
                "skipping zero-debt customer %r (outstanding=%.0f overdue_days=%d)",
                _safe_name(row), debt, overdue,
            )
            continue

        score_display = _calibrated_score_display(
            score=score,
            overdue_days=overdue,
            customer_name=_safe_name(row),
            outstanding=debt,
        )
        label    = _risk_label(score_display, overdue)

        cid_val = str(row.get("customer_id", "")) if "customer_id" in row.index else ""

        # Use shared metric contract — overdue_amount is derived, not assumed = debt.
        row_metrics = compute_customer_receivable_metrics(
            row,
            customer_id=cid_val,
            customer_name=_safe_name(row),
            customer_outstanding=debt,
            portfolio_total=total_debt,
            ai_warning_score=float(score),
            collection_priority=priority,
            source_function="get_high_risk_customer_list",
        )
        scope = validate_customer_scope_metrics(
            customer_id=cid_val,
            customer_name=_safe_name(row),
            customer_outstanding=debt,
            customer_overdue=float(row_metrics.overdue_amount or 0),
            portfolio_total_outstanding=total_debt,
            risky_portfolio_debt=0.0,
            source_function="get_high_risk_customer_list",
            source_columns=["outstanding", "_outstanding"],
        )
        debt_safe    = debt if scope.is_valid else 0.0
        debt_fmt_out = _fmt_bn(debt) if scope.is_valid else INVALID_DISPLAY

        result.append({
            "customer_name":        _safe_name(row),
            "score":                score,
            "score_display":        score_display,
            "risk_label":           label,
            "overdue_days":         overdue,
            "debt":                 debt_safe,
            "debt_fmt":             debt_fmt_out,
            "main_signal":          _row_main_signal(score, overdue, debt_safe, total_debt),
            "collection_priority":  priority,
            "materiality_tier":     _materiality_tier(debt_safe),
            "financial_exposure":   _financial_exposure_label(debt_safe),
            "priority_label":       _priority_label(priority),
            "data_quality_warning": scope.warning_message,
            "data_quality_status":  row_metrics.data_quality_status.value if hasattr(row_metrics.data_quality_status, "value") else row_metrics.data_quality_status,
        })
        if len(result) >= top_n:
            break
    return result


def get_top_collection_priority_customer(latest: pd.DataFrame) -> Optional[dict]:
    """
    Return the customer with the highest collection priority score.

    Unlike get_top_risk_customer() which sorts by risk_score_100 DESC,
    this function sorts by composite collection_priority DESC — weights:
      overdue severity 55%, AI signal 25%, debt concentration 10%, base 10%,
      multiplied by materiality tier.

    Used by the highest_risky_debt_customer intent so that a customer with
    large confirmed overdue debt outranks one with a slightly higher AI score
    but no verified overdue.

    Returns the same dict shape as get_high_risk_customer_list() entries.
    """
    risk_col = _resolve_risk_score_col(latest, context="collection")
    if not risk_col or len(latest) == 0:
        return None

    # Prefer high-risk customers (score >= 70) since they're most material.
    high_risk = get_high_risk_customer_list(latest, top_n=1)
    if high_risk:
        return high_risk[0]

    # Fallback: compute priority over all customers when no one is above 70.
    if "outstanding" in latest.columns:
        total_debt = float(latest["outstanding"].fillna(0).sum())
    elif "collection_gap" in latest.columns:
        total_debt = float(latest["collection_gap"].fillna(0).sum())
    else:
        total_debt = 0.0
    work = latest.copy()
    work["_overdue"]     = work.apply(_row_overdue, axis=1)
    work["_outstanding"] = work.apply(_safe_outstanding_from_row, axis=1)
    work["_priority"]    = work.apply(
        lambda row: _collection_priority_score(
            int(row.get(risk_col, 0)),
            int(row["_overdue"]),
            float(row["_outstanding"]),
            total_debt,
        ),
        axis=1,
    )
    work = work.sort_values("_priority", ascending=False)
    if work.empty:
        return None

    top_row   = work.iloc[0]
    score     = int(top_row.get(risk_col, 0))
    overdue   = int(top_row["_overdue"])
    debt      = float(top_row["_outstanding"])
    priority  = float(top_row["_priority"])
    score_display = _calibrated_score_display(
        score=score,
        overdue_days=overdue,
        customer_name=_safe_name(top_row),
        outstanding=debt,
    )
    label = _risk_label(score_display, overdue)

    return {
        "customer_name":       _safe_name(top_row),
        "score":               score,
        "score_display":       score_display,
        "risk_label":          label,
        "overdue_days":        overdue,
        "debt":                debt,
        "debt_fmt":            _fmt_bn(debt),
        "main_signal":         _row_main_signal(score, overdue, debt, total_debt),
        "collection_priority": priority,
        "materiality_tier":    _materiality_tier(debt),
        "financial_exposure":  _financial_exposure_label(debt),
        "priority_label":      _priority_label(priority),
    }


def _compute_risk_groups(latest: "pd.DataFrame") -> dict:
    """
    Compute explainable grouping summary for high-risk customers.

    Groups:
      n_overdue        — customers with confirmed overdue > 0
      n_unstable       — high AI signal (≥70) but no confirmed overdue
      n_concentrated   — customers whose debt > 10% of total portfolio
      total_high_risk  — total customers with risk_score_100 >= 70
    """
    risk_col = _resolve_risk_score_col(latest)
    if not risk_col or len(latest) == 0:
        return {"n_overdue": 0, "n_unstable": 0, "n_concentrated": 0, "total_high_risk": 0}

    high = latest[latest[risk_col] >= 70].copy()
    if high.empty:
        return {"n_overdue": 0, "n_unstable": 0, "n_concentrated": 0, "total_high_risk": 0}

    if "outstanding" in latest.columns:
        total_debt = float(latest["outstanding"].fillna(0).sum())
    elif "collection_gap" in latest.columns:
        total_debt = float(latest["collection_gap"].fillna(0).sum())
    else:
        total_debt = 0.0
    high["_overdue"]     = high.apply(_row_overdue, axis=1)
    high["_outstanding"] = high.apply(_safe_outstanding_from_row, axis=1)

    n_overdue      = int((high["_overdue"] > 0).sum())
    n_unstable     = int((high["_overdue"] == 0).sum())
    n_concentrated = int(
        (high["_outstanding"] > total_debt * 0.10).sum()
    ) if total_debt > 0 else 0

    return {
        "n_overdue":       n_overdue,
        "n_unstable":      n_unstable,
        "n_concentrated":  n_concentrated,
        "total_high_risk": len(high),
    }


# ─── Revenue forecast: temporal parsing + deterministic engine ────────────────

_MONTH_NAME_TO_NUM: dict[str, int] = {
    "tháng 1": 1,  "tháng 2": 2,  "tháng 3": 3,  "tháng 4": 4,
    "tháng 5": 5,  "tháng 6": 6,  "tháng 7": 7,  "tháng 8": 8,
    "tháng 9": 9,  "tháng 10": 10, "tháng 11": 11, "tháng 12": 12,
    "january": 1,  "february": 2, "march": 3,   "april": 4,
    "june": 6,     "july": 7,     "august": 8,  "september": 9,
    "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def parse_forecast_period(
    question: str,
    reference_date: Optional[pd.Timestamp] = None,
) -> dict:
    """
    Parse temporal expressions from question and return structured target period.

    Uses reference_date (dataset's last month) so "tháng tới" means one month after
    the last known data point, not one month from today.

    Returns dict with keys:
      type: "month" | "quarter" | "year" | "range"
      label: human-readable Vietnamese label
      months_ahead: how many months from reference_date to target start
      value / quarter / year / months: type-specific
    """
    ref = reference_date if reference_date is not None else pd.Timestamp.now().normalize()
    q = question.lower().strip()

    # ── Absolute year: "2026", "năm 2026" ─────────────────────────────────────
    m_year = re.search(r'\b(202[3-9]|203\d)\b', q)
    year_abs = int(m_year.group(1)) if m_year else None

    # ── Absolute month number: "tháng N" or named month ───────────────────────
    month_num: Optional[int] = None
    for pattern, mn in _MONTH_NAME_TO_NUM.items():
        if pattern in q:
            month_num = mn
            break
    mm = re.search(r'tháng\s+(\d{1,2})', q)
    if mm:
        month_num = int(mm.group(1))

    # ── Quarter absolute/relative: "Q1 2026", "quý 1 2026", "quý tới" ─────────
    qm = re.search(r'(?:q|quý)\s*([1-4])\b(?:[^/\d]*(\d{4}))?', q)
    if qm:
        qn = int(qm.group(1))
        qy = int(qm.group(2)) if qm.group(2) else (year_abs or ref.year)
        start_m = (qn - 1) * 3 + 1
        end_m   = start_m + 2
        months_ahead = (qy - ref.year) * 12 + start_m - ref.month
        return {
            "type": "quarter", "quarter": qn, "year": qy,
            "start_month": f"{qy}-{start_m:02d}",
            "end_month":   f"{qy}-{end_m:02d}",
            "label": f"Q{qn}/{qy}", "months_ahead": months_ahead,
        }

    # ── Relative range: "6 tháng tới", "3 months ahead" ───────────────────────
    rm = re.search(r'(\d+)\s*(?:tháng\s*(?:tới|nữa|sau)|months?\s*(?:ahead|from\s*now))', q)
    if rm:
        n_months = int(rm.group(1))
        end_ts = ref + pd.DateOffset(months=n_months)
        return {
            "type": "range", "months": n_months,
            "label": f"{n_months} tháng tới (đến {end_ts.strftime('%m/%Y')})",
            "months_ahead": n_months,
        }

    # ── Relative: "tháng tới / tháng sau / next month" ────────────────────────
    if any(k in q for k in ("tháng tới", "tháng sau", "next month", "tháng tiếp")):
        nxt = ref + pd.DateOffset(months=1)
        return {
            "type": "month", "value": nxt.strftime("%Y-%m"),
            "label": f"Tháng {nxt.month}/{nxt.year}", "months_ahead": 1,
        }

    # ── Relative: "quý tới / next quarter" ────────────────────────────────────
    if any(k in q for k in ("quý tới", "quý sau", "next quarter", "quý tiếp")):
        cur_q    = (ref.month - 1) // 3 + 1
        next_q   = cur_q % 4 + 1
        next_q_y = ref.year if next_q > cur_q else ref.year + 1
        start_m  = (next_q - 1) * 3 + 1
        end_m    = start_m + 2
        months_ahead = (next_q_y - ref.year) * 12 + start_m - ref.month
        return {
            "type": "quarter", "quarter": next_q, "year": next_q_y,
            "start_month": f"{next_q_y}-{start_m:02d}",
            "end_month":   f"{next_q_y}-{end_m:02d}",
            "label": f"Q{next_q}/{next_q_y}", "months_ahead": months_ahead,
        }

    # ── Relative: "năm tới / next year" ────────────────────────────────────────
    if any(k in q for k in ("năm tới", "năm sau", "next year", "năm tiếp")):
        ny = ref.year + 1
        months_ahead = 12 - ref.month + 1
        return {
            "type": "year", "value": ny,
            "label": f"Năm {ny}", "months_ahead": months_ahead,
        }

    # ── Absolute year only (e.g. "2026") ───────────────────────────────────────
    if year_abs and not month_num:
        months_ahead = (year_abs - ref.year) * 12 - ref.month + 1
        return {
            "type": "year", "value": year_abs,
            "label": f"Năm {year_abs}", "months_ahead": months_ahead,
        }

    # ── Absolute month + year (e.g. "tháng 1 2026", "January 2026") ────────────
    if month_num and year_abs:
        months_ahead = (year_abs - ref.year) * 12 + month_num - ref.month
        return {
            "type": "month", "value": f"{year_abs}-{month_num:02d}",
            "label": f"Tháng {month_num}/{year_abs}", "months_ahead": months_ahead,
        }

    # ── Default: next month ────────────────────────────────────────────────────
    nxt = ref + pd.DateOffset(months=1)
    return {
        "type": "month", "value": nxt.strftime("%Y-%m"),
        "label": f"Tháng {nxt.month}/{nxt.year}", "months_ahead": 1,
        "is_default": True,
    }


def _get_monthly_revenue_series(df: pd.DataFrame) -> pd.Series:
    """Return sorted pd.Series of monthly total_sales keyed by 'YYYY-MM' strings."""
    if "total_sales" not in df.columns or "month" not in df.columns:
        return pd.Series(dtype=float)
    monthly = df.groupby("month")["total_sales"].sum().sort_index()
    monthly.index = monthly.index.astype(str)
    return monthly.astype(float)


def build_revenue_forecast(monthly_series: pd.Series, target_period: dict) -> dict:
    """
    Deterministic forecast engine: rolling average + linear trend slope.

    Returns dict with:
      predicted_value, predicted_fmt, confidence, basis, trend_note,
      months_used, target_label, months_ahead, insufficient (bool)
    """
    MIN_MONTHS = 3
    if len(monthly_series) < MIN_MONTHS:
        return {
            "insufficient": True,
            "message": "Chưa đủ dữ liệu lịch sử để dự báo đáng tin cậy.",
        }

    n_fit     = min(24, len(monthly_series))
    recent    = monthly_series.tail(n_fit)
    vals      = recent.values.astype(float)
    x         = np.arange(n_fit, dtype=float)
    coeffs    = np.polyfit(x, vals, 1)      # [slope, intercept]
    slope     = float(coeffs[0])
    intercept = float(coeffs[1])

    months_ahead = max(1, int(target_period.get("months_ahead", 1)))
    period_type  = target_period.get("type", "month")

    def _predict_single(offset_from_end: int) -> float:
        """Predict value at (n_fit - 1 + offset_from_end) via linear trend."""
        x_pred = float(n_fit - 1 + offset_from_end)
        trend_val = slope * x_pred + intercept
        # Blend: 60% rolling-3-mean + 40% trend (more trust trend for farther horizons)
        roll3 = float(recent.tail(3).mean())
        blend = min(0.4 + 0.1 * (offset_from_end - 1), 0.9)
        return max(0.0, (1.0 - blend) * roll3 + blend * trend_val)

    # ── Compute predicted value based on period type ──────────────────────────
    if period_type == "month":
        predicted_value = _predict_single(months_ahead)
    elif period_type == "quarter":
        start_off = months_ahead
        predicted_value = sum(_predict_single(start_off + i) for i in range(3))
    elif period_type == "year":
        start_off = months_ahead
        predicted_value = sum(_predict_single(start_off + i) for i in range(12))
    elif period_type == "range":
        n_months = int(target_period.get("months", months_ahead))
        predicted_value = sum(_predict_single(months_ahead - n_months + 1 + i) for i in range(n_months))
    else:
        predicted_value = _predict_single(months_ahead)

    # ── Trend note ────────────────────────────────────────────────────────────
    roll3 = float(recent.tail(3).mean())
    trend_note = ""
    if abs(slope) > roll3 * 0.01:  # meaningful slope > 1% of rolling mean
        pct = abs(slope) / roll3 * 100
        direction = "tăng" if slope > 0 else "giảm"
        trend_note = f"Xu hướng {direction} ~{pct:.1f}%/tháng"

    # ── Seasonality adjustment (if ≥ 24 months + single-month target) ─────────
    if len(monthly_series) >= 24 and period_type == "month":
        target_val = target_period.get("value", "")
        try:
            target_m_num = int(str(target_val).split("-")[1])
            same_month = [
                v for k, v in monthly_series.items()
                if int(str(k).split("-")[1]) == target_m_num
            ]
            if len(same_month) >= 2:
                seasonal_avg = float(np.mean(same_month[-2:]))
                overall_avg  = float(recent.mean())
                if overall_avg > 0:
                    seasonal_factor = seasonal_avg / overall_avg
                    seasonal_factor = max(0.5, min(2.0, seasonal_factor))
                    predicted_value = predicted_value * seasonal_factor
                    trend_note = (trend_note + f" | Điều chỉnh mùa vụ ×{seasonal_factor:.2f}").lstrip(" | ")
        except (IndexError, ValueError, ZeroDivisionError):
            pass

    # ── Confidence ────────────────────────────────────────────────────────────
    if n_fit >= 12 and months_ahead <= 3:
        confidence = "Cao"
        confidence_rationale = (
            f"Đủ dữ liệu lịch sử ({n_fit} tháng) và dự phóng ngắn hạn ({months_ahead} tháng) "
            f"— ít biến động bất ngờ."
        )
    elif n_fit >= 6 and months_ahead <= 12:
        confidence = "Trung bình"
        confidence_rationale = (
            f"Dữ liệu {n_fit} tháng, dự phóng {months_ahead} tháng "
            f"— heuristic dựa trên chuỗi thời gian ngắn."
        )
    else:
        confidence = "Thấp"
        confidence_rationale = (
            f"Dữ liệu {n_fit} tháng, dự phóng xa {months_ahead} tháng "
            f"— độ không chắc chắn cao."
        )

    # ── Explainability fields ─────────────────────────────────────────────────
    roll3_avg = float(recent.tail(3).mean())
    trend_pct = abs(slope) / roll3_avg * 100 if roll3_avg > 0 else 0.0
    trend_direction = "up" if slope > 0 and trend_pct > 1 else ("down" if slope < 0 and trend_pct > 1 else "stable")
    data_range = f"{recent.index[0]} → {recent.index[-1]}" if len(recent) > 0 else ""

    seasonality_applied = False
    if len(monthly_series) >= 24 and period_type == "month":
        target_val = target_period.get("value", "")
        try:
            target_m_num = int(str(target_val).split("-")[1])
            same_month = [v for k, v in monthly_series.items()
                          if int(str(k).split("-")[1]) == target_m_num]
            if len(same_month) >= 2:
                seasonality_applied = True
        except (IndexError, ValueError):
            pass

    limitations = [
        "Không phân tích mùa vụ đa năm (cần ≥ 24 tháng dữ liệu)",
        "Không tính yếu tố thị trường bên ngoài (chính sách, cạnh tranh...)",
        "Chỉ mang tính ước tính thống kê — sai lệch thực tế là bình thường",
    ]
    if months_ahead > 6:
        limitations.insert(0, f"Dự phóng {months_ahead} tháng xa — sai số tăng theo thời gian")

    basis = (
        f"Trung bình động {min(3, n_fit)} tháng + hồi quy tuyến tính "
        f"({n_fit} tháng lịch sử, dự phóng {months_ahead} tháng)"
    )

    return {
        "insufficient":         False,
        "predicted_value":      predicted_value,
        "predicted_fmt":        _fmt_bn(predicted_value),
        "confidence":           confidence,
        "confidence_rationale": confidence_rationale,
        "basis":                basis,
        "trend_note":           trend_note,
        "months_used":          n_fit,
        "months_ahead":         months_ahead,
        "target_label":         target_period.get("label", ""),
        # ── Explainability ──────────────────────────────────────────────────
        "data_range":           data_range,
        "rolling3_avg":         roll3_avg,
        "rolling3_avg_fmt":     _fmt_bn(roll3_avg),
        "trend_pct_per_month":  round(trend_pct, 1),
        "trend_direction":      trend_direction,
        "method":               "Trung bình động + hồi quy tuyến tính",
        "seasonality_applied":  seasonality_applied,
        "limitations":          limitations,
    }


def get_forecast_summary(df: pd.DataFrame, latest: pd.DataFrame) -> dict:
    """Tóm tắt doanh thu / thanh toán — thêm trend direction, payment_rate, confidence."""
    total_sales   = float(df["total_sales"].sum())     if "total_sales"   in df.columns     else 0.0
    total_payment = float(df["total_payment"].sum())   if "total_payment" in df.columns     else 0.0
    total_out     = float(latest["outstanding"].sum()) if "outstanding"   in latest.columns else 0.0

    trend: dict           = {}
    months_with_data: int = 0
    trend_direction       = "stable"   # "up" | "down" | "stable"

    if "total_sales" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_sales"].sum().sort_index()
        tail3   = monthly.tail(3)
        months_with_data = len(tail3)
        trend["monthly_sales"] = {str(m): float(v) for m, v in tail3.items()}
        if len(tail3) >= 2:
            chg = _pct_change(float(tail3.iloc[-1]), float(tail3.iloc[-2]))
            trend["change"] = chg
            try:
                pct_val = float(chg.replace("↑", "").replace("↓", "").replace("%", ""))
                if "↑" in chg and pct_val > 5:
                    trend_direction = "up"
                elif "↓" in chg and pct_val > 5:
                    trend_direction = "down"
            except (ValueError, AttributeError):
                pass

    payment_trend: dict = {}
    if "total_payment" in df.columns and "month" in df.columns:
        monthly_p = df.groupby("month")["total_payment"].sum().sort_index()
        tail3_p   = monthly_p.tail(3)
        if len(tail3_p) >= 2:
            chg_p = _pct_change(float(tail3_p.iloc[-1]), float(tail3_p.iloc[-2]))
            payment_trend["change"] = chg_p
            payment_trend["values"] = {str(m): float(v) for m, v in tail3_p.items()}

    payment_rate_pct = round(total_payment / total_sales * 100, 1) if total_sales > 0 else 0.0

    if months_with_data >= 3 and payment_rate_pct >= 70 and trend_direction != "down":
        confidence = "Cao"
    elif months_with_data >= 2 and payment_rate_pct >= 40:
        confidence = "Trung bình"
    else:
        confidence = "Thấp"

    # Predicted next-month value = average of last min(3, n) months
    predicted_next_month = 0.0
    predicted_next_month_fmt = "N/A"
    prediction_basis = ""
    last_month_label = ""
    if "total_sales" in df.columns and "month" in df.columns:
        monthly_all = df.groupby("month")["total_sales"].sum().sort_index()
        recent_n = min(3, len(monthly_all))
        if recent_n >= 2:
            predicted_next_month = float(monthly_all.tail(recent_n).mean())
            predicted_next_month_fmt = _fmt_bn(predicted_next_month)
            last_month_label = str(monthly_all.index[-1])
            prediction_basis = f"Trung bình doanh thu {recent_n} tháng gần nhất (đến {last_month_label})"

    return {
        "total_sales":               total_sales,
        "total_sales_fmt":           _fmt_bn(total_sales),
        "total_payment":             total_payment,
        "total_payment_fmt":         _fmt_bn(total_payment),
        "total_outstanding":         total_out,
        "total_outstanding_fmt":     _fmt_bn(total_out),
        "payment_rate_pct":          payment_rate_pct,
        "months_with_data":          months_with_data,
        "trend":                     trend,
        "payment_trend":             payment_trend,
        "trend_direction":           trend_direction,
        "confidence":                confidence,
        "predicted_next_month":      predicted_next_month,
        "predicted_next_month_fmt":  predicted_next_month_fmt,
        "prediction_basis":          prediction_basis,
        "last_month_label":          last_month_label,
    }


def get_debt_summary(latest: pd.DataFrame) -> dict:
    """Tổng hợp dư nợ và aging quá hạn — thêm overdue_pct, biggest_bucket.

    [TRACE_COPILOT_FACTS] emitted with computed overdue metrics.

    IMPORTANT: collection_gap is a VND outstanding balance — NOT a day count.
    Aging bucket counts are derived from aging_days_since_last_payment only.
    """
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_kh      = len(latest)

    aging: dict      = {}
    overdue_pct      = 0.0
    biggest_bucket   = ""
    biggest_bucket_n = 0

    # Use aging_days_since_last_payment (time metric) for bucket classification,
    # NOT collection_gap (which is a VND amount, not days).
    days_col = None
    for col in ("aging_days_since_last_payment", "avg_delay_days"):
        if col in latest.columns:
            days_col = col
            break

    if days_col is not None and n_kh > 0:
        days_series = pd.to_numeric(latest[days_col], errors="coerce").fillna(0)
        # Mask out sentinel (9999) and invalid (> 3650) values
        valid_days = days_series.where(
            (days_series > 0) & (days_series < _AGING_SENTINEL) & (days_series <= 3650),
            other=0,
        )
        has_overdue = valid_days > 0
        ov_rows = latest[has_overdue].copy()

        if not ov_rows.empty:
            od = valid_days[has_overdue]
            le_30  = int((od <= 30).sum())
            b31_60 = int(((od > 30) & (od <= 60)).sum())
            b61_90 = int(((od > 60) & (od <= 90)).sum())
            gt_90  = int((od > 90).sum())

            # Overdue amount: sum of outstanding for customers with confirmed overdue days.
            # This is an ESTIMATE (per-invoice due-date amounts not available in mart).
            ov_amt = float(ov_rows["outstanding"].sum()) if "outstanding" in ov_rows.columns else 0.0

            aging = {
                "le_30":          le_30,
                "31_60":          b31_60,
                "61_90":          b61_90,
                "gt_90":          gt_90,
                "overdue_amount": ov_amt,
                "overdue_amount_basis": "estimated_from_aging_days",
            }
            overdue_pct = round(ov_amt / total_out * 100, 1) if total_out > 0 else 0.0

            buckets = {">90 ngày": gt_90, "61–90 ngày": b61_90, "31–60 ngày": b31_60, "≤30 ngày": le_30}
            biggest_bucket, biggest_bucket_n = max(buckets.items(), key=lambda x: x[1])

    logger.debug(
        "[TRACE_COPILOT_FACTS] get_debt_summary total_outstanding=%.0f n_customers=%d "
        "overdue_pct=%.1f biggest_bucket=%r days_col=%r",
        total_out, n_kh, overdue_pct, biggest_bucket, days_col,
    )

    return {
        "total_outstanding":     total_out,
        "total_outstanding_fmt": _fmt_bn(total_out),
        "n_customers":           n_kh,
        "aging":                 aging,
        "overdue_pct":           overdue_pct,
        "biggest_bucket":        biggest_bucket,
        "biggest_bucket_n":      biggest_bucket_n,
    }


def get_critical_alerts(alerts: Optional[list]) -> list:
    """Trả danh sách alert đang mở — deterministic."""
    if not alerts:
        return []
    return [a for a in alerts if a.get("status") != "resolved"][:5]


def get_low_risk_customer(latest: pd.DataFrame, n: int = 5) -> Optional[dict]:
    """
    Top N KH rủi ro THẤP nhất — sort ASC theo risk_score_100.
    Deterministic: cùng data => cùng kết quả.
    """
    risk_col = _resolve_risk_score_col(latest)
    if not risk_col or len(latest) == 0:
        return None

    top_n = latest.nsmallest(min(n, len(latest)), risk_col)
    rows: list[dict] = []
    for _, row in top_n.iterrows():
        debt = float(row.get("outstanding", 0)) if not pd.isna(row.get("outstanding", None)) else 0.0
        rows.append({
            "customer_name": _safe_name(row),
            "risk_score":    int(row.get(risk_col, 0)),
            "total_debt":    debt,
            "total_debt_fmt": _fmt_bn(debt),
        })

    logger.debug("[get_low_risk] top1=%s score=%d n=%d", rows[0]["customer_name"], rows[0]["risk_score"], len(rows))
    return {
        "top_low_risk":  rows,
        "count":         len(rows),
        "lowest_score":  rows[0]["risk_score"] if rows else 0,
        "lowest_name":   rows[0]["customer_name"] if rows else "",
    }


def get_alert_summary(alerts: Optional[list]) -> dict:
    """Tổng hợp cảnh báo đang mở — deterministic."""
    if not alerts:
        return {"open_count": 0, "alerts": [], "has_critical": False}

    open_al = [a for a in alerts if a.get("status") != "resolved"]
    top5 = [
        {
            "title":    _safe_str(a.get("message") or a.get("title", ""), 80),
            "status":   a.get("status", ""),
            "severity": str(a.get("severity", a.get("level", ""))),
        }
        for a in open_al[:5]
    ]
    has_critical = any(
        str(a.get("severity", a.get("level", ""))).lower() in ("critical", "high", "cao", "nguy kịch")
        for a in open_al
    )
    logger.debug("[get_alert_summary] open=%d has_critical=%s", len(open_al), has_critical)
    return {"open_count": len(open_al), "alerts": top5, "has_critical": has_critical}


def get_task_summary(tasks: Optional[list]) -> dict:
    """Tổng hợp task đang chờ xử lý — deterministic."""
    if not tasks:
        return {"pending_count": 0, "tasks": []}

    pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
    top5 = [
        {
            "title":    _safe_str(t.get("title", ""), 60),
            "priority": t.get("priority", ""),
            "state":    t.get("state", ""),
        }
        for t in pending[:5]
    ]
    logger.debug("[get_task_summary] pending=%d", len(pending))
    return {"pending_count": len(pending), "tasks": top5}


def get_expected_loss_summary(latest: pd.DataFrame) -> dict:
    """Expected loss = Σ(risk_probability × outstanding) — deterministic."""
    exp_loss = 0.0
    if "risk_probability" in latest.columns and "outstanding" in latest.columns:
        exp_loss = float(
            (latest["risk_probability"].fillna(0) * latest["outstanding"].fillna(0)).sum()
        )

    risk_col = _resolve_risk_score_col(latest)
    critical = int((latest[risk_col] >= 85).sum()) if risk_col else 0
    high     = int((latest[risk_col] >= 70).sum()) if risk_col else 0

    logger.debug("[get_expected_loss] exp_loss=%s critical=%d high=%d", _fmt_bn(exp_loss), critical, high)
    return {
        "expected_loss":      exp_loss,
        "expected_loss_fmt":  _fmt_bn(exp_loss),
        "critical_count":     critical,
        "high_risk_count":    high,
    }


def get_risk_distribution(latest: pd.DataFrame) -> dict:
    """Phân phối risk score theo 4 bucket — deterministic."""
    risk_col = _resolve_risk_score_col(latest)
    n = len(latest)
    if not risk_col or n == 0:
        return {"n_customers": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}

    critical = int((latest[risk_col] >= 85).sum())
    high     = int(((latest[risk_col] >= 70) & (latest[risk_col] < 85)).sum())
    medium   = int(((latest[risk_col] >= 40) & (latest[risk_col] < 70)).sum())
    low      = int((latest[risk_col] < 40).sum())

    logger.debug("[get_risk_dist] n=%d crit=%d high=%d med=%d low=%d", n, critical, high, medium, low)
    return {"n_customers": n, "critical": critical, "high": high, "medium": medium, "low": low}


# ─── REAL DATA CONTEXT PIPELINE ──────────────────────────────────────────────

def build_financial_context(
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
    alerts: Optional[list] = None,
    tasks: Optional[list] = None,
    companies: Optional[list] = None,
) -> str:
    """
    Xây dựng context tài chính đầy đủ từ mart data thực để inject vào LLM.

    Pipeline:
      KPI summary → risk distribution → top 10 risk customers →
      aging buckets → payment trends → mart action suggestions →
      alerts → tasks → role context

    Data sources (từ DataFrame mart):
      latest: risk_score_100, risk_probability, outstanding, collection_gap,
              action_suggestion, customer_name, customer_id
      df:     total_payment, total_sales, month (history)
    """
    n_companies = len(companies) if companies else 1
    scope = f"TỔNG HỢP {n_companies} CT" if n_companies > 1 else "DOANH NGHIỆP"
    sections: list[str] = [
        f"=== FIAM Risk Intelligence — {scope} (Năm {display_year}) ==="
    ]

    if companies and n_companies > 1:
        ids = ", ".join(c.get("company_id", "?") for c in companies[:5])
        sections.append(f"Phạm vi: {n_companies} công ty [{ids}]")

    n_kh = len(latest)

    # ── KPI Summary ───────────────────────────────────────────────────────────
    total_out   = float(latest["outstanding"].sum())  if "outstanding"  in latest.columns else 0.0
    total_sales = float(df["total_sales"].sum())       if "total_sales"  in df.columns    else 0.0
    risk_col    = _resolve_risk_score_col(latest)

    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0
    critical  = int((latest[risk_col] >= 85).sum()) if risk_col else 0

    # Expected loss = Σ(risk_probability × outstanding)
    exp_loss = 0.0
    if "risk_probability" in latest.columns and "outstanding" in latest.columns:
        exp_loss = float(
            (latest["risk_probability"].fillna(0) * latest["outstanding"].fillna(0)).sum()
        )

    kpi_parts = [
        f"Dư nợ: {_fmt_bn(total_out)}",
        f"KH: {n_kh}",
        f"DS tích lũy: {_fmt_bn(total_sales)}",
        f"KH rủi ro cao (≥70): {high_risk}",
        f"Nguy kịch (≥85): {critical}",
    ]
    if exp_loss > 0:
        kpi_parts.append(f"Expected loss: {_fmt_bn(exp_loss)}")
    sections.append("KPI: " + " | ".join(kpi_parts))

    logger.debug(
        "[copilot_kpi] out=%s sales=%s kh=%d high=%d crit=%d exp_loss=%s",
        _fmt_bn(total_out), _fmt_bn(total_sales), n_kh, high_risk, critical, _fmt_bn(exp_loss),
    )

    # ── Risk distribution ─────────────────────────────────────────────────────
    if risk_col and n_kh > 0:
        r_low  = int((latest[risk_col] <  40).sum())
        r_med  = int(((latest[risk_col] >= 40) & (latest[risk_col] < 70)).sum())
        r_high = int(((latest[risk_col] >= 70) & (latest[risk_col] < 85)).sum())
        sections.append(
            f"Phân phối risk — Nguy kịch ≥85: {critical} | Cao 70-84: {r_high} | "
            f"Trung bình 40-69: {r_med} | Thấp <40: {r_low}"
        )
    elif not risk_col:
        sections.append("Dữ liệu điểm rủi ro chưa có trong kỳ này.")

    # ── Top 10 khách hàng rủi ro thu hồi cao ────────────────────────────────
    # Only customers with actual debt are included in collection risk context.
    # Zero-debt customers (outstanding=0) may have high behavioral_warning_score
    # but must NOT be presented as collection risk to the LLM.
    if risk_col and n_kh > 0:
        _coll_latest = (
            latest[latest["outstanding"].fillna(0) > 0]
            if "outstanding" in latest.columns
            else latest
        )
        if _coll_latest.empty:
            _coll_latest = latest
        top_n = min(10, len(_coll_latest))
        top10 = _coll_latest.nlargest(top_n, risk_col)
        risk_lines = ["Top KH rủi ro thu hồi (có công nợ thực tế):"]

        for i, (_, row) in enumerate(top10.iterrows()):
            name  = _safe_name(row)
            score = int(row.get(risk_col, 0))
            out   = _fmt_bn(float(row["outstanding"])) if "outstanding" in row and not pd.isna(row.get("outstanding")) else "N/A"
            gap   = int(row["collection_gap"]) if "collection_gap" in row and not pd.isna(row.get("collection_gap", None)) and row.get("collection_gap", 0) > 0 else 0
            prob  = f"{float(row['risk_probability']) * 100:.0f}%" if "risk_probability" in row and not pd.isna(row.get("risk_probability")) else ""

            overdue_str = f" | QH:{gap}d" if gap > 0 else ""
            prob_str    = f" | P:{prob}" if prob else ""

            # action_suggestion từ mart (súc tích)
            action = _safe_str(row.get("action_suggestion"), 55)
            action_str = f" → {action}" if action and action.lower() not in ("nan", "none", "") else ""

            risk_lines.append(f"  {i+1}. {name}: {score}/100 | Nợ:{out}{prob_str}{overdue_str}{action_str}")

        sections.append("\n".join(risk_lines))
        logger.debug("[copilot_risk] top10 extracted, max_score=%d", int(top10[risk_col].iloc[0]) if len(top10) > 0 else 0)

    # ── Aging / overdue buckets ───────────────────────────────────────────────
    if "collection_gap" in latest.columns and n_kh > 0:
        ov = latest[latest["collection_gap"] > 0]
        if not ov.empty:
            b30  = int((ov["collection_gap"] <= 30).sum())
            b60  = int(((ov["collection_gap"] > 30) & (ov["collection_gap"] <= 60)).sum())
            b90  = int(((ov["collection_gap"] > 60) & (ov["collection_gap"] <= 90)).sum())
            b90p = int((ov["collection_gap"] > 90).sum())
            ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0
            sections.append(
                f"Aging quá hạn — ≤30d:{b30} | 31-60d:{b60} | 61-90d:{b90} | >90d:{b90p} "
                f"| Tổng nợ QH:{_fmt_bn(ov_amt)}"
            )

    # ── Payment trend (3 tháng gần nhất) ─────────────────────────────────────
    if "total_payment" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_payment"].sum().sort_index()
        tail3   = monthly.tail(3)
        if len(tail3) >= 2:
            parts = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3.items()]
            last2 = tail3.iloc[-2:]
            chg   = _pct_change(float(last2.iloc[-1]), float(last2.iloc[-2]))
            sections.append(f"Xu hướng thu tiền (3T): {' → '.join(parts)} ({chg})")

    # ── Revenue trend nếu có ─────────────────────────────────────────────────
    if "total_sales" in df.columns and "month" in df.columns:
        rev_monthly = df.groupby("month")["total_sales"].sum().sort_index()
        rev_tail2   = rev_monthly.tail(2)
        if len(rev_tail2) == 2:
            chg = _pct_change(float(rev_tail2.iloc[-1]), float(rev_tail2.iloc[-2]))
            if chg:
                sections.append(f"Xu hướng doanh thu: {chg} so tháng trước")

    # ── Action suggestions từ mart (top priority từ KH rủi ro cao) ───────────
    _action_risk_col = risk_col or _resolve_risk_score_col(latest)
    if "action_suggestion" in latest.columns and _action_risk_col:
        high_df  = latest[latest[_action_risk_col] >= 70].copy()
        actions  = (
            high_df["action_suggestion"]
            .dropna()
            .apply(lambda x: str(x).strip())
            .pipe(lambda s: s[s.str.len() > 3])
            .pipe(lambda s: s[~s.str.lower().isin(["nan", "none", ""])])
            .unique()[:3]
        )
        if len(actions) > 0:
            act_lines = [f"  • {a[:65]}" for a in actions]
            sections.append("Đề xuất hành động từ mart:\n" + "\n".join(act_lines))

    # ── Alerts đang mở ────────────────────────────────────────────────────────
    if alerts:
        open_al = [a for a in alerts if a.get("status") != "resolved"]
        if open_al:
            al_lines = [
                f"  ⚠ {(_safe_str(a.get('message') or a.get('title', ''), 70))}"
                for a in open_al[:5]
            ]
            sections.append(f"Cảnh báo đang mở ({len(open_al)}):\n" + "\n".join(al_lines))

    # ── Việc chưa xử lý ──────────────────────────────────────────────────────
    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            t_lines = [
                f"  □ {_safe_str(t.get('title', ''), 50)} [{t.get('priority', '')}]"
                for t in pending[:5]
            ]
            sections.append(f"Việc chưa xử lý ({len(pending)}):\n" + "\n".join(t_lines))

    # ── Role context ──────────────────────────────────────────────────────────
    if role == "admin":
        sections.append("[Vai trò: Quản lý — toàn quyền xem, giao việc, phê duyệt chiến lược]")
    else:
        sections.append("[Vai trò: Kế toán — thu hồi nợ, nhắc thanh toán, cập nhật trạng thái]")

    full = "\n".join(sections)
    logger.info(
        "[copilot_context] built context: len=%d sections=%d kh=%d",
        len(full), len(sections), n_kh,
    )
    return full


# Alias để tương thích backward với API endpoint cũ
build_context = build_financial_context


def _compact_context(full_context: str, max_chars: int = 500) -> str:
    """Cắt ngắn context — giới hạn 500 ký tự cho model 3B."""
    if len(full_context) <= max_chars:
        return full_context
    lines = full_context.split("\n")
    result: list[str] = []
    total = 0
    for line in lines:
        needed = len(line) + 1
        if total + needed > max_chars:
            break
        result.append(line)
        total += needed
    return "\n".join(result)


# ─── Intent keywords ─────────────────────────────────────────────────────────
# LOW_RISK_MODIFIERS phải check TRƯỚC _RISK_KW vì "rủi ro thấp nhất" chứa "rủi ro"
_LOW_RISK_MODIFIERS = frozenset([
    # Explicit low-risk framing
    "thấp nhất", "ít nhất", "an toàn nhất", "an toàn",
    "lowest", "ít rủi ro", "risk thấp",
    # Synonyms: trustworthy, on-time payers
    "tốt nhất", "đáng tin", "tin tưởng", "thanh toán đúng hạn",
    "on time", "reliable", "safe", "không lo", "không có vấn đề",
    "bình yên", "ít nguy cơ",
])
_RISK_KW = frozenset({
    "rủi ro", "nguy kịch", "risk", "điểm", "score", "top", "cao nhất",
})
_AGING_KW = frozenset({
    "quá hạn", "aging", "nợ", "overdue", "ngày", "bucket", "thu hồi",
})
_KPI_KW = frozenset({
    "kpi", "tổng", "doanh thu", "outstanding", "expected", "loss", "phân phối",
})
_ACT_KW = frozenset({
    "hành động", "action", "việc", "task", "liên hệ", "ưu tiên", "xử lý",
    "cần gọi", "nhắc nợ", "follow up",
})


def _is_low_risk_intent(q: str) -> bool:
    """
    Trả True khi câu hỏi về KH có rủi ro THẤP / an toàn nhất.
    Phải gọi trước khi check HIGH_RISK vì "rủi ro thấp nhất" cũng khớp _RISK_KW.
    """
    return any(kw in q for kw in _LOW_RISK_MODIFIERS)


# ─── Intent keyword sets cho detect_intent() ─────────────────────────────────

# forecast_revenue — bất kỳ dạng hỏi về doanh thu tương lai, ước tính, dự phóng
_REVENUE_KW = frozenset({
    "doanh thu", "dự báo", "forecast", "tháng tới", "quý tới",
    "tăng trưởng", "revenue", "cashflow", "dòng tiền", "kế hoạch doanh thu",
    "doanh số", "bán hàng",
    # Semantic synonyms (requirement)
    "tháng sau", "sắp tới", "predict", "next month", "expected revenue",
    "ước tính", "dự kiến", "projection", "estimate", "kỳ tới", "dự phóng",
    "kế hoạch thu",
})

# customer_risk — bất kỳ dạng hỏi về KH rủi ro, đáng lo, có vấn đề
_RISK_CUSTOMER_KW = frozenset({
    "rủi ro", "risk", "nợ xấu", "điểm rủi ro", "cao nhất", "nguy hiểm",
    "nguy kịch", "score", "điểm số", "khách hàng rủi ro",
    # Semantic synonyms (requirement)
    "đáng lo", "có vấn đề", "khách hàng nguy cơ", "chậm trả",
    "nguy cơ", "lo ngại", "cần chú ý", "bad debt", "theo dõi sát",
    "khách nào đáng lo", "ai rủi ro", "khách hàng nào rủi ro",
    "khách hàng nào nguy hiểm", "khách hàng nào có vấn đề",
})

# receivable_analysis — bất kỳ dạng hỏi về công nợ, tiền chưa thu, phải thu
_RECEIVABLE_KW = frozenset({
    "dư nợ", "công nợ", "phải thu", "quá hạn", "debt", "aging", "overdue",
    # Semantic synonyms (requirement)
    "tiền chưa thu", "nợ khách hàng", "receivable", "accounts receivable",
    "chưa thanh toán", "chưa thu được", "tồn đọng", "nợ tồn",
    "bao nhiêu nợ", "bao nhiêu chưa thu", "tổng nợ", "tình trạng nợ",
})

# alerts — cảnh báo, tình trạng khẩn, SLA
_ALERT_INTENT_KW = frozenset({
    "cảnh báo", "alert", "xử lý gấp", "ưu tiên", "khẩn cấp",
    "warning", "nguy cấp", "vượt sla", "sla", "hạn chót",
    "deadline", "critical", "urgent",
})

# urgent_alerts — hỏi về cảnh báo/rủi ro cần hành động ngay.
# Phải được check TRƯỚC followup_analysis để tránh "cần xử lý" → followup.
_URGENT_ALERTS_KW = frozenset({
    "cảnh báo nào cần", "cảnh báo cần xử lý", "cảnh báo nào",
    "cần xử lý gấp", "xử lý gấp", "cần xử lý ngay",
    "cần ưu tiên xử lý", "action needed", "việc gấp",
    "rủi ro nghiêm trọng", "cần theo dõi ngay",
    "đang chờ xử lý không", "có việc gấp",
})

# followup_analysis — bất kỳ dạng hỏi về việc cần làm, follow-up, nhắc nợ, gọi điện
_FOLLOWUP_KW = frozenset({
    "tạo việc", "task", "follow-up", "nhắc nhở", "thu hồi",
    # Semantic synonyms (requirement)
    "cần xử lý", "cần gọi", "nhắc nợ", "follow up",
    "ưu tiên xử lý", "cần liên hệ", "gọi điện", "gọi cho",
    "nhắc", "reminder", "collection call", "cần liên lạc",
    "cần theo dõi", "việc cần làm", "ai cần gọi", "gọi ngay",
    "liên hệ khách", "danh sách gọi", "kế hoạch thu hồi",
})

_EXPECTED_LOSS_KW = frozenset({
    "expected loss", "tổn thất kỳ vọng", "tổn thất dự báo",
    "expected", "loss dự kiến", "mất mát dự báo", "el ",
})

# industry_risk — hỏi về nhóm ngành/sector có dư nợ rủi ro cao
# Phải check TRƯỚC risk_customer vì "nhóm ngành rủi ro cao" chứa "rủi ro" → không để bị mis-route
# NOTE: all keywords are NFC-normalised; detect_intent() normalises input to NFC before matching.
_INDUSTRY_RISK_KW = frozenset({
    "nhóm ngành", "ngành nào", "sector", "industry",
    "ngành có dư nợ", "dư nợ rủi ro theo ngành", "ngành rủi ro cao",
    "rủi ro theo ngành", "phân tích theo ngành", "theo nhóm ngành",
    "ngành nào rủi ro", "nhóm ngành rủi ro", "ngành rủi ro nhất",
    "dư nợ theo ngành", "tỷ trọng ngành", "ngành nào nguy hiểm",
})

# risk_debt_amount — user asks HOW MUCH total risky debt exists (amount, not which customers)
# Must be checked BEFORE risk_customer so "dư nợ rủi ro cao hiện tại là bao nhiêu" goes here
_RISK_DEBT_AMOUNT_KW = frozenset({
    "dư nợ rủi ro cao hiện tại là bao nhiêu",
    "dư nợ rủi ro là bao nhiêu",
    "dư nợ rủi ro cao là bao nhiêu",
    "tổng dư nợ rủi ro", "bao nhiêu dư nợ rủi ro",
    "tổng dư nợ cần chú ý", "bao nhiêu dư nợ cần chú ý",
    "dư nợ nhóm rủi ro",
})

# credit_policy — which customer groups to restrict credit sales
# Must be checked BEFORE risk_customer
_CREDIT_POLICY_KW = frozenset({
    "hạn chế bán chịu", "cần hạn chế bán chịu", "nên hạn chế bán chịu",
    "hạn chế tín dụng", "nhóm nào cần hạn chế",
    "nhóm khách hàng nào cần hạn chế",
    "không nên bán chịu", "giảm hạn mức tín dụng",
    "chính sách tín dụng", "hạn mức tín dụng",
    "credit policy", "cần hạn chế cho nợ",
    "tránh bán chịu", "không nên cho nợ",
})

# Keep backward-compat aliases so existing code that references these names still works
_DEBT_INTENT_KW = _RECEIVABLE_KW
_TASK_INTENT_KW = _FOLLOWUP_KW

# single_top_customer — user is asking for THE one highest-risk customer (superlative/singular).
# Must be checked WITHIN risk_customer branch to override list mode.
_SINGLE_TOP_CUSTOMER_KW = frozenset({
    "cao nhất", "rủi ro cao nhất", "điểm rủi ro cao nhất",
    "nguy kịch nhất", "đáng lo nhất", "tệ nhất", "nguy hiểm nhất",
    "cần chú ý nhất", "rủi ro nhất", "nguy cơ cao nhất",
    "highest risk", "worst customer", "top 1 rủi ro",
})

# List-override keywords: when present, force risk_customer_list even if superlative is detected.
_RISK_LIST_KW = frozenset({
    "danh sách", "liệt kê", "tất cả", "bao nhiêu", "toàn bộ",
    "list", "top 10", "top 5", "top 3", "các khách hàng rủi ro",
    "nhóm rủi ro cao",
})

# highest_risky_debt_customer — user asks which customer has riskiest receivable /
# highest collection priority. DISTINCT from single_top_customer (raw risk_score DESC).
# Ranking here uses collection_priority: overdue severity > financial exposure > AI score.
# Must be checked BEFORE single_top_customer so "nợ rủi ro cao nhất" routes here, not to
# the score-only ranking.
_HIGHEST_RISKY_DEBT_KW = frozenset({
    "nợ rủi ro cao nhất", "nợ rủi ro nhất",
    "dư nợ rủi ro nhất", "khách nào có dư nợ rủi ro nhất",
    "công ty nào nợ rủi ro cao nhất",
    "ai cần ưu tiên thu hồi", "cần ưu tiên thu hồi",
    "ưu tiên thu hồi nhất",
    "khách hàng nào cần xử lý công nợ trước", "công ty nào cần xử lý công nợ trước",
    "cần xử lý công nợ trước", "ưu tiên xử lý công nợ",
    # "khách hàng rủi ro cao nhất" family — business priority ranking, NOT raw score
    "khách hàng rủi ro cao nhất",
    "khách hàng rủi ro nhất",
    "khách nào rủi ro cao nhất",
    "ai là khách hàng rủi ro cao nhất",
    "rủi ro cao nhất là ai",
})

# early_warning_30d — user asks which customers are at risk of becoming overdue
# in the next 30 days (predictive/early-warning horizon, not yet confirmed overdue).
# Must be checked BEFORE risk_customer and revenue_forecast to prevent mis-routing
# when trigger phrases like "ước tính" overlap with _REVENUE_KW.
_EARLY_WARNING_KW = frozenset({
    "30 ngày tới",
    "nguy cơ trễ hạn",
    "sắp trễ hạn",
    "sắp quá hạn",
    "early warning",
    "khả năng quá hạn",
    "có khách nào dễ quá hạn",
    "khách nào có nguy cơ quá hạn",
    "dễ quá hạn",
    "có nguy cơ quá hạn",
    "nguy cơ phát sinh quá hạn",
    "cảnh báo sớm 30",
    "early warning khách",
})


# explanation — user asking WHAT a metric means or HOW two metrics differ.
# Must be checked BEFORE risk_customer: "giải thích collection_risk_score khác behavioral_warning_score"
# contains "risk" which is in _RISK_CUSTOMER_KW but the intent is a definition/comparison.
_EXPLANATION_KW = frozenset({
    "giải thích",
    "khác nhau",
    "phân biệt",
    "là gì",
    "so sánh",
    "difference between",
    "what is",
    "khác gì",
})

# workflow_help — user asking HOW to use the system / navigate features
# Detection has two paths:
#   A. Generic onboarding: matches _GENERIC_WORKFLOW_HELP_KW alone (no topic needed)
#   B. Business workflow:  BOTH a help/action keyword AND a topic keyword required.
# Pure business questions have a topic but no help keyword → not workflow_help.

_WORKFLOW_HELP_ACTION_KW = frozenset({
    "làm thế nào", "làm sao", "cách", "hướng dẫn",
    "how to", "how do i", "xem ở đâu", "thao tác", "sử dụng",
    "tôi muốn xem", "bắt đầu từ đâu", "hỗ trợ",
    "guide", "tutorial", "walkthrough",
})

_WORKFLOW_HELP_TOPIC_KW = frozenset({
    "khách hàng rủi ro", "forecast", "doanh thu", "công nợ",
    "follow-up", "follow up", "báo cáo", "export", "xuất",
    "ai timeline", "timeline", "rủi ro", "cảnh báo",
    "early warning", "phải thu", "quá hạn",
})

# Generic onboarding/system-help phrases — match workflow_help without any topic keyword.
_GENERIC_WORKFLOW_HELP_KW = frozenset({
    "sử dụng hệ thống", "dùng để làm gì", "bắt đầu từ đâu",
    "get started", "how to use", "help me use",
    "tính năng gì", "màn hình chính",
    "làm sao để sử dụng", "hướng dẫn sử dụng",
    "hệ thống này dùng", "hệ thống này làm",
})

# Kept for backward-compatibility; no longer used in detect_intent.
_WORKFLOW_HELP_KW = _WORKFLOW_HELP_ACTION_KW | _WORKFLOW_HELP_TOPIC_KW


def _is_early_warning_question(q: str) -> bool:
    """
    True when the user asks about customers at risk of becoming overdue
    in the next 30 days (early-warning / predictive horizon).
    Must be called before revenue_forecast check in detect_intent().
    """
    return any(kw in q for kw in _EARLY_WARNING_KW)


def _is_single_top_customer_question(q: str) -> bool:
    """
    True when the user asks for THE single highest-risk customer (singular/superlative).
    Overridden to False when explicit list keywords are present.
    """
    if any(kw in q for kw in _RISK_LIST_KW):
        return False
    return any(kw in q for kw in _SINGLE_TOP_CUSTOMER_KW)


def _is_highest_risky_debt_question(q: str) -> bool:
    """
    True when the user asks for the customer with highest collection priority
    (riskiest receivable), NOT highest raw risk_score.
    Overridden to False when explicit list keywords are present.
    """
    if any(kw in q for kw in _RISK_LIST_KW):
        return False
    return any(kw in q for kw in _HIGHEST_RISKY_DEBT_KW)


def is_workflow_help_question(question: str) -> bool:
    """
    True when the question asks HOW to use a feature / navigate the system.

    Two paths to workflow_help:
      A. Generic onboarding  — _GENERIC_WORKFLOW_HELP_KW match alone is enough.
         Examples: "hướng dẫn sử dụng hệ thống", "bắt đầu từ đâu?", "how to use"
      B. Business workflow   — BOTH a help/action keyword AND a topic keyword required.
         Examples: "làm sao xem khách hàng rủi ro", "cách export báo cáo"

    Pure business questions (topic only, no help intent) are NOT matched.
    """
    q = unicodedata.normalize("NFC", question).lower()

    # Path A: generic onboarding / system-level help
    matched_generic = next((k for k in _GENERIC_WORKFLOW_HELP_KW if k in q), None)
    if matched_generic:
        print(
            "[TRACE_WORKFLOW_HELP_GENERIC]"
            f" question={ascii(question)}"
            f" matched_generic_keyword={ascii(matched_generic)}"
            " decision=workflow_help",
            flush=True,
        )
        return True

    # Path B: business workflow help — requires BOTH action AND topic
    matched_action = next((k for k in _WORKFLOW_HELP_ACTION_KW if k in q), None)
    if not matched_action:
        return False
    matched_topic = next((k for k in _WORKFLOW_HELP_TOPIC_KW if k in q), None)
    if not matched_topic:
        return False
    print(
        "[TRACE_WORKFLOW_HELP_DETECTION]"
        f" question={ascii(question)}"
        f" matched_help_keyword={ascii(matched_action)}"
        f" matched_topic={ascii(matched_topic)}"
        " decision=workflow_help",
        flush=True,
    )
    return True


def detect_risk_mode(question: str) -> str:
    """
    Classify a risk-related question into a specific risk mode.

    Priority order (A → G, highest first):
      A. industry_risk           — sector/industry aggregation
      B. credit_policy           — which groups to restrict credit
      C. urgent_alerts           — banners/alerts needing action
      D. risk_debt_amount        — HOW MUCH total risky debt (amount only)
      E. highest_risky_debt_customer — #1 by collection priority
      F. highest_risk_score_customer — #1 by raw AI risk score
      G. risk_customer_list      — portfolio list of risky customers

    [TRACE_RISK_MODE] is printed to stdout for every call.
    """
    q = unicodedata.normalize("NFC", question).lower()

    if any(k in q for k in _INDUSTRY_RISK_KW):
        mode = "industry_risk"
    elif any(k in q for k in _CREDIT_POLICY_KW):
        mode = "credit_policy"
    elif any(k in q for k in _URGENT_ALERTS_KW):
        mode = "urgent_alerts"
    elif any(k in q for k in _RISK_DEBT_AMOUNT_KW):
        mode = "risk_debt_amount"
    elif _is_highest_risky_debt_question(q):
        mode = "highest_risky_debt_customer"
    elif _is_single_top_customer_question(q):
        mode = "highest_risk_score_customer"
    else:
        mode = "risk_customer_list"

    print(f"[TRACE_RISK_MODE] mode={mode}", flush=True)
    logger.info("[TRACE_RISK_MODE] mode=%s question=%r", mode, question[:80])
    return mode


def detect_intent(question: str) -> str:
    """
    Classify a question into an intent using semantic synonym patterns.

    Intent meanings (never match a specific wording, match the concept):
      low_risk            — safest / least-risk customers, trustworthy payers
      expected_loss       — expected loss value, tổn thất kỳ vọng
      workflow_help       — user asking HOW to use a feature (navigation/tutorial)
      revenue_forecast    — future revenue, forecast, predict, next period
      industry_risk       — sector/industry-level risky debt aggregation
      single_top_customer — THE one highest-risk customer (singular superlative)
      risk_customer       — list of risky customers, portfolio-level risk view
      urgent_alerts       — dashboard alerts + risk banners needing immediate action
      followup_analysis   — create/manage tasks, who to call, nhắc nợ, follow-up
      receivable_analysis — outstanding debt, công nợ, tiền chưa thu
      alerts              — open system alerts, SLA breaches
      general             — catch-all

    Priority order (highest first):
      low_risk > expected_loss > early_warning_30d > workflow_help
      > revenue_forecast > industry_risk > single_top_customer > risk_customer
      > urgent_alerts > followup_analysis > receivable_analysis > alerts > general

    NOTE: workflow_help MUST be checked before revenue_forecast, risk_customer,
    receivable_analysis, and followup_analysis so "Làm thế nào để xem khách hàng
    rủi ro?" routes to workflow_help and not risk_customer.

    NOTE: industry_risk MUST be checked before risk_customer.
    "Nhóm ngành rủi ro cao?" contains "rủi ro" (_RISK_CUSTOMER_KW)
    but the intent is sector aggregation, not individual-customer risk.

    NOTE: urgent_alerts MUST be checked before followup_analysis.
    "Cảnh báo nào cần xử lý gấp?" contains "cần xử lý" (_FOLLOWUP_KW)
    but the intent is to query risk alerts, not manage tasks.
    """
    # NFC-normalise so Vietnamese text from browsers (NFD) matches NFC keyword literals.
    q = unicodedata.normalize("NFC", question).lower()

    # 1. LOW_RISK must be first — "rủi ro thấp nhất" also matches risk keywords
    if _is_low_risk_intent(q):
        return "low_risk"

    # 2. Expected loss — very specific financial term
    if any(k in q for k in _EXPECTED_LOSS_KW):
        return "expected_loss"

    # 2.5. Early warning (30-day horizon) — MUST come before revenue_forecast.
    #      "ước tính khả năng quá hạn" contains "ước tính" which is in _REVENUE_KW,
    #      but the intent is predictive overdue risk, not revenue projection.
    if _is_early_warning_question(q):
        return "early_warning_30d"

    # 2.6. Workflow help — HOW-TO questions that also contain a business topic.
    #      MUST come before revenue_forecast, risk_customer, receivable_analysis,
    #      and followup_analysis so "Làm thế nào để xem khách hàng rủi ro?" routes
    #      here instead of being absorbed by a domain keyword check.
    if is_workflow_help_question(question):
        return "workflow_help"

    # 3. Revenue / forecast — check before risk so "doanh thu cao nhất" goes here, not risk
    if any(k in q for k in _REVENUE_KW):
        # Disambiguate: "khách hàng rủi ro doanh thu thấp" → still risk
        if "khách hàng" in q and any(k in q for k in ("rủi ro", "nguy kịch", "risk",
                                                        "chậm trả", "đáng lo")):
            return "risk_customer"
        return "revenue_forecast"

    # 4. Industry / sector risk — MUST come before risk_customer.
    #    "nhóm ngành rủi ro cao" contains "rủi ro" but the question asks for
    #    sector-level aggregation, not individual customers.
    if any(k in q for k in _INDUSTRY_RISK_KW):
        return "industry_risk"

    # 4.5. Credit policy — which customer groups to limit credit sales.
    #      Check BEFORE risk_customer so "nhóm khách hàng nào cần hạn chế bán chịu" goes here.
    if any(k in q for k in _CREDIT_POLICY_KW):
        return "credit_policy"

    # 4.6. Explanation / definition — user asking WHAT a metric means or HOW two metrics differ.
    #      Placed AFTER industry_risk and credit_policy (both checked above) so domain questions
    #      like "Nhóm ngành rủi ro cao nhất là gì?" still route to their specific intents.
    #      MUST come before risk_customer: "giải thích collection_risk_score khác behavioral_warning_score"
    #      contains "risk" (_RISK_CUSTOMER_KW) but the intent is a conceptual explanation.
    if any(k in q for k in _EXPLANATION_KW):
        return "explanation"

    # 4b. Highest collection-priority customer — riskiest receivable, NOT raw score.
    #     "Khách hàng nào nợ rủi ro cao nhất?" asks who needs collection action most
    #     urgently; answer ranks by overdue severity + debt + AI signal.
    #     Checked BEFORE risk_customer/single_top_customer so "nợ rủi ro cao nhất"
    #     routes here instead of the score-only single_top_customer branch.
    if _is_highest_risky_debt_question(q):
        return "highest_risky_debt_customer"

    # 4c. Risk debt amount — HOW MUCH total risky debt.
    #     Check BEFORE risk_customer so "dư nợ rủi ro cao hiện tại là bao nhiêu" doesn't
    #     fall through to the customer-list branch.
    if any(k in q for k in _RISK_DEBT_AMOUNT_KW):
        return "risk_debt_amount"

    # 5. Customer risk — riskiest / problematic customers.
    #    Sub-route: "cao nhất" / superlative phrasing → single_top_customer so the
    #    engine always shows the #1 customer deep-dive, not a portfolio list.
    if any(k in q for k in _RISK_CUSTOMER_KW):
        if _is_single_top_customer_question(q):
            return "single_top_customer"
        return "risk_customer"

    # 6. Urgent alerts — dashboard risk banners, high-risk customers needing action.
    #    MUST come before followup_analysis: "cảnh báo nào cần xử lý gấp?" has
    #    "cần xử lý" (_FOLLOWUP_KW) but the intent is alerts, not task management.
    if any(k in q for k in _URGENT_ALERTS_KW):
        return "urgent_alerts"

    # 7. Follow-up / action — who to call, tasks, collection actions
    #    Check before receivable so "cần xử lý nợ" → followup not receivable
    if any(k in q for k in _FOLLOWUP_KW):
        return "followup_analysis"

    # 8. Receivable / debt analysis — outstanding amounts, aging, công nợ
    if any(k in q for k in _RECEIVABLE_KW):
        return "receivable_analysis"

    # 9. Alerts — SLA, warnings, urgent items
    if any(k in q for k in _ALERT_INTENT_KW):
        return "alerts"

    return "general"


def _slim_context(question: str, full_context: str, max_chars: int = 500) -> str:
    """
    Lọc context theo intent của câu hỏi, chỉ giữ các section liên quan.
    LOW_RISK intent: giữ Phân phối risk (không giữ Top KH rủi ro cao — sai dữ liệu).
    HIGH_RISK intent: Top KH rủi ro, tối đa 5 KH.
    """
    intent = detect_intent(question)
    q = question.lower()

    want_low_risk = (intent == "low_risk")
    want_risk = (not want_low_risk) and (
        intent in ("risk_customer", "industry_risk", "single_top_customer",
                   "highest_risky_debt_customer", "highest_risk_score_customer",
                   "risk_debt_amount", "credit_policy")
        or any(k in q for k in _RISK_KW)
    )
    # receivable_analysis and debt both need aging context
    want_aging = intent in ("receivable_analysis", "debt", "industry_risk") or any(k in q for k in _AGING_KW)
    want_kpi   = intent in ("revenue_forecast", "general") or any(k in q for k in _KPI_KW)
    # followup_analysis, urgent_alerts, and tasks both need action/task context
    want_act   = intent in ("followup_analysis", "urgent_alerts", "tasks", "alerts") or any(k in q for k in _ACT_KW)
    if not any([want_low_risk, want_risk, want_aging, want_kpi, want_act]):
        want_kpi = want_risk = True  # mặc định

    keep: list[str] = ["=== FIAM", "Phạm vi:"]
    if want_kpi or want_low_risk:
        keep += ["KPI:", "Xu hướng"]
    if want_low_risk:
        # Chỉ lấy phân phối, không lấy top cao nhất (sẽ bị hiểu ngược)
        keep += ["Phân phối risk"]
    if want_risk:
        keep += ["Phân phối risk", "Top KH rủi ro"]
    if want_aging:
        keep += ["Aging quá hạn"]
    if want_act:
        keep += ["Đề xuất hành động", "Cảnh báo đang mở", "Việc chưa xử lý"]

    lines = full_context.split("\n")
    result: list[str] = []
    in_block = False
    top_count = 0
    total = 0

    for line in lines:
        is_header = any(kw in line for kw in keep)
        is_sub    = line.startswith("  ")

        if is_header:
            in_block  = True
            top_count = 0
        elif is_sub and in_block:
            # HIGH_RISK: chỉ lấy tối đa 5 KH
            if want_risk and "Top KH" in "\n".join(result[-3:]):
                top_count += 1
                if top_count > 5:
                    in_block = False
                    continue
        else:
            in_block = False

        if not (is_header or (is_sub and in_block)):
            continue

        needed = len(line) + 1
        if total + needed > max_chars:
            break
        result.append(line)
        total += needed

    return "\n".join(result) if result else full_context[:max_chars]


# ─── Intent-specific context builders ────────────────────────────────────────
# Mỗi hàm chỉ build context liên quan tới intent, tối đa ~1000-1200 ký tự.
# KHÔNG dump full JSON, KHÔNG đưa top-risk vào revenue context.

def build_revenue_context(df: pd.DataFrame, latest: pd.DataFrame, display_year: int) -> str:
    """Doanh thu, thanh toán, dự báo — KHÔNG có top risk customers."""
    parts = [f"[Doanh thu & Dự báo — Năm {display_year}]"]

    total_sales   = float(df["total_sales"].sum())   if "total_sales"   in df.columns      else 0.0
    total_payment = float(df["total_payment"].sum()) if "total_payment" in df.columns      else 0.0
    outstanding   = float(latest["outstanding"].sum()) if "outstanding" in latest.columns  else 0.0
    parts.append(
        f"DS tích lũy: {_fmt_bn(total_sales)} | Thu tiền: {_fmt_bn(total_payment)} | Dư nợ: {_fmt_bn(outstanding)}"
    )

    if "total_sales" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_sales"].sum().sort_index()
        tail3   = monthly.tail(3)
        if len(tail3) >= 2:
            trend = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3.items()]
            chg   = _pct_change(float(tail3.iloc[-1]), float(tail3.iloc[-2]))
            parts.append(f"DS 3 tháng: {' → '.join(trend)} ({chg})")

    if "total_payment" in df.columns and "month" in df.columns:
        monthly_p = df.groupby("month")["total_payment"].sum().sort_index()
        tail3_p   = monthly_p.tail(3)
        if len(tail3_p) >= 2:
            trend_p = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3_p.items()]
            chg_p   = _pct_change(float(tail3_p.iloc[-1]), float(tail3_p.iloc[-2]))
            parts.append(f"Thu tiền 3 tháng: {' → '.join(trend_p)} ({chg_p})")

    return "\n".join(parts)


def build_risk_context(df: pd.DataFrame, latest: pd.DataFrame, display_year: int) -> str:
    """Top 5 khách hàng rủi ro cao — chỉ dùng khi intent=risk_customer."""
    parts    = [f"[Khách hàng rủi ro — Năm {display_year}]"]
    risk_col = _resolve_risk_score_col(latest)
    n_kh     = len(latest)

    if not risk_col or n_kh == 0:
        return "\n".join(parts + ["Chưa có dữ liệu risk score."])

    critical = int((latest[risk_col] >= 85).sum())
    high     = int(((latest[risk_col] >= 70) & (latest[risk_col] < 85)).sum())
    parts.append(f"Nguy kịch ≥85: {critical} | Cao 70-84: {high}")

    top5 = latest.nlargest(min(5, n_kh), risk_col)
    parts.append("Top KH rủi ro:")
    for i, (_, row) in enumerate(top5.iterrows()):
        score  = int(row.get(risk_col, 0))
        out    = _fmt_bn(float(row["outstanding"])) if "outstanding" in row.index and not pd.isna(row.get("outstanding")) else "N/A"
        gap    = int(row["collection_gap"]) if "collection_gap" in row.index and not pd.isna(row.get("collection_gap", None)) and row.get("collection_gap", 0) > 0 else 0
        action = _safe_str(row.get("action_suggestion"), 50)
        parts.append(
            f"  {i+1}. {_safe_name(row)}: {score}/100 | Nợ:{out}"
            + (f" QH:{gap}d" if gap > 0 else "")
            + (f" → {action}" if action and action.lower() not in ("nan", "none", "") else "")
        )

    return "\n".join(parts)


def build_risk_explanation_context(facts: dict, display_year: int) -> str:
    """
    Context cho LLM để GIẢI THÍCH top risk customer đã được backend xác định.
    LLM không được tự chọn/xếp hạng — chỉ diễn giải facts đã có.
    """
    name     = facts.get("customer_name", "Khách hàng không xác định")
    score    = _safe_risk_score_from_dict(facts)
    overdue  = facts.get("overdue_days", 0)
    debt_fmt = facts.get("total_debt_fmt", "—")
    # "reasons" is the legacy key; new path uses risk_factors.main_drivers
    _rf      = facts.get("risk_factors", {}) or {}
    reasons  = facts.get("reasons", _rf.get("main_drivers", []))
    action   = facts.get("action_suggestion", "")

    lines = [
        f"[FACTS — đã xác định bởi backend, năm {display_year}]",
        f"KHÁCH HÀNG RỦI RO CAO NHẤT: {name}",
        f"ĐIỂM RỦI RO: {score}/100",
        f"QUÁ HẠN: {overdue} ngày" if overdue > 0 else "QUÁ HẠN: 0 ngày (chưa quá hạn)",
        f"DƯ NỢ: {debt_fmt}",
    ]
    if reasons:
        lines.append("LÝ DO BACKEND XẾP HẠNG CAO NHẤT:")
        for r in reasons:
            lines.append(f"  - {r}")
    if action:
        lines.append(f"ĐỀ XUẤT HÀNH ĐỘNG: {action}")

    lines += [
        "",
        "YÊU CẦU: Viết 3-5 câu giải thích tại sao đây là khách hàng rủi ro cao nhất, "
        "trích dẫn đúng tên và số liệu từ FACTS ở trên. "
        "KHÔNG đề cập hay so sánh với khách hàng khác. "
        "KHÔNG thay đổi tên hoặc số liệu đã cho.",
    ]
    return "\n".join(lines)


def _build_deterministic_risk_answer(facts: dict, display_year: int) -> dict:
    """
    Câu trả lời deterministic cho top-1 risk customer.
    Delegates to _format_single_top_customer — single source of truth.
    """
    logger.info(
        "[deterministic_risk] name=%s score_display=%d overdue=%d",
        facts.get("customer_name", "?"),
        facts.get("score_display", facts.get("risk_score", 0)),
        facts.get("overdue_days", 0),
    )
    return _format_single_top_customer(facts, display_year, role="manager",
                                       source_path="deterministic:risk_engine")


def build_debt_context(df: pd.DataFrame, latest: pd.DataFrame, display_year: int) -> str:
    """Dư nợ, aging quá hạn — KHÔNG bias sang risk score."""
    parts    = [f"[Dư nợ & Công nợ — Năm {display_year}]"]
    n_kh     = len(latest)
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    parts.append(f"Tổng dư nợ: {_fmt_bn(total_out)} | KH: {n_kh}")

    if "collection_gap" in latest.columns and n_kh > 0:
        ov = latest[latest["collection_gap"] > 0]
        if not ov.empty:
            b30  = int((ov["collection_gap"] <= 30).sum())
            b60  = int(((ov["collection_gap"] > 30) & (ov["collection_gap"] <= 60)).sum())
            b90  = int(((ov["collection_gap"] > 60) & (ov["collection_gap"] <= 90)).sum())
            b90p = int((ov["collection_gap"] > 90).sum())
            ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0
            parts.append(f"Aging: ≤30d:{b30} | 31-60d:{b60} | 61-90d:{b90} | >90d:{b90p}")
            parts.append(f"Nợ quá hạn tổng: {_fmt_bn(ov_amt)}")

    if "outstanding" in latest.columns and n_kh > 0:
        top3 = latest.nlargest(min(3, n_kh), "outstanding")
        parts.append("Top dư nợ lớn:")
        for i, (_, row) in enumerate(top3.iterrows()):
            gap = int(row.get("collection_gap", 0)) if not pd.isna(row.get("collection_gap", None)) else 0
            parts.append(f"  {i+1}. {_safe_name(row)}: {_fmt_bn(float(row.get('outstanding', 0)))} | QH:{gap}d")

    return "\n".join(parts)


def build_alert_context(alerts: Optional[list], tasks: Optional[list]) -> str:
    """Cảnh báo đang mở và việc ưu tiên."""
    parts = ["[Cảnh báo & Việc cần xử lý]"]

    if alerts:
        open_al = [a for a in alerts if a.get("status") != "resolved"]
        if open_al:
            parts.append(f"Cảnh báo đang mở ({len(open_al)}):")
            for a in open_al[:5]:
                msg = _safe_str(a.get("message") or a.get("title", ""), 80)
                parts.append(f"  ⚠ {msg}")

    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            parts.append(f"Việc chờ xử lý ({len(pending)}):")
            for t in pending[:5]:
                parts.append(f"  □ {_safe_str(t.get('title', ''), 60)} [{t.get('priority', '')}]")

    if len(parts) == 1:
        parts.append("Không có cảnh báo hoặc việc đang chờ.")

    return "\n".join(parts)


def build_task_context(tasks: Optional[list], latest: pd.DataFrame) -> str:
    """Task thu hồi và KH quá hạn cần ưu tiên."""
    parts = ["[Task & Follow-up]"]

    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            parts.append(f"Task chờ ({len(pending)}):")
            for t in pending[:5]:
                parts.append(
                    f"  □ {_safe_str(t.get('title', ''), 60)} | {t.get('priority', '')} | {t.get('state', '')}"
                )

    if "collection_gap" in latest.columns and len(latest) > 0:
        ov = latest[latest["collection_gap"] > 30]
        if not ov.empty:
            top3 = ov.nlargest(min(3, len(ov)), "collection_gap")
            parts.append("KH quá hạn ưu tiên:")
            for _, row in top3.iterrows():
                gap = int(row.get("collection_gap", 0))
                parts.append(f"  • {_safe_name(row)}: QH {gap}d | {_fmt_bn(float(row.get('outstanding', 0)))}")

    if len(parts) == 1:
        parts.append("Không có task đang chờ xử lý.")

    return "\n".join(parts)


def build_general_context(
    df: pd.DataFrame,
    latest: pd.DataFrame,
    display_year: int,
    alerts: Optional[list] = None,
) -> str:
    """KPI tóm tắt ngắn — KHÔNG bias sang top risk customers."""
    parts  = [f"[Tóm tắt FIAM — Năm {display_year}]"]
    n_kh   = len(latest)
    total_out   = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    total_sales = float(df["total_sales"].sum())     if "total_sales"  in df.columns    else 0.0

    risk_col  = _resolve_risk_score_col(latest)
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0

    parts.append(f"KH: {n_kh} | Dư nợ: {_fmt_bn(total_out)} | DS: {_fmt_bn(total_sales)}")
    if risk_col:
        parts.append(f"KH rủi ro cao (≥70): {high_risk}/{n_kh}")

    if "total_payment" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_payment"].sum().sort_index()
        tail2   = monthly.tail(2)
        if len(tail2) == 2:
            chg = _pct_change(float(tail2.iloc[-1]), float(tail2.iloc[-2]))
            if chg:
                parts.append(f"Thu tiền tháng gần nhất: {chg} so tháng trước")

    if alerts:
        open_al = [a for a in alerts if a.get("status") != "resolved"]
        if open_al:
            parts.append(f"Cảnh báo đang mở: {len(open_al)}")

    return "\n".join(parts)


# ─── JSON response parser ─────────────────────────────────────────────────────

def _fix_json_newlines(s: str) -> str:
    """
    Escape literal newline/tab/carriage-return bên trong JSON string value.
    Qwen-coder hay trả câu trả lời nhiều dòng bên trong chuỗi JSON,
    làm json.loads crash vì JSON spec không cho phép ký tự điều khiển literal.
    """
    result: list[str] = []
    in_string = False
    escaped = False
    for ch in s:
        if escaped:
            result.append(ch)
            escaped = False
        elif ch == "\\":
            result.append(ch)
            escaped = True
        elif ch == '"':
            result.append(ch)
            in_string = not in_string
        elif in_string:
            if ch == "\n":
                result.append("\\n")
            elif ch == "\r":
                result.append("\\r")
            elif ch == "\t":
                result.append("\\t")
            else:
                result.append(ch)
        else:
            result.append(ch)
    return "".join(result)


def _extract_json_fields(data: dict, raw_fallback: str) -> dict:
    """Trích answer/items/has_action/suggested_questions từ dict đã parse."""
    items = [
        {"label": str(it.get("label", "")), "value": str(it.get("value", ""))}
        for it in (data.get("items") or [])
        if it.get("label")
    ][:5]
    answer_raw = str(data.get("answer", "")).strip()
    # Nếu answer chính nó là JSON string (double-encoded), thử parse tiếp
    if answer_raw.startswith("{"):
        try:
            inner = json.loads(answer_raw)
            if isinstance(inner, dict) and inner.get("answer"):
                answer_raw = str(inner["answer"]).strip()
                if not items:
                    items = [
                        {"label": str(it.get("label", "")), "value": str(it.get("value", ""))}
                        for it in (inner.get("items") or [])
                        if it.get("label")
                    ][:5]
        except (json.JSONDecodeError, TypeError):
            pass
    return {
        "answer":              answer_raw or raw_fallback[:600],
        "items":               items,
        "has_action":          bool(data.get("has_action", False)),
        "suggested_questions": [str(q) for q in (data.get("suggested_questions") or [])][:3],
    }


def _parse_llm_response(raw: str) -> dict:
    """
    Parse JSON từ LLM output — 2-pass:
      Pass 1: json.loads trực tiếp sau khi strip backtick
      Pass 2: escape literal newlines rồi thử lại
    Fallback về plain-text nếu cả 2 lần đều lỗi.
    """
    # Strip markdown code fences (```json ... ``` hoặc ``` ... ```)
    cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip()
    cleaned = re.sub(r"\s*```\s*$", "", cleaned).strip()

    json_match = re.search(r"\{[\s\S]*\}", cleaned)
    if not json_match:
        logger.warning("[copilot] không tìm thấy JSON trong response | raw=%s", raw[:150])
    else:
        json_str = json_match.group()
        # Pass 1 — parse trực tiếp
        try:
            return _extract_json_fields(json.loads(json_str), raw)
        except (json.JSONDecodeError, TypeError):
            pass
        # Pass 2 — fix literal newlines trong string values rồi thử lại
        try:
            fixed = _fix_json_newlines(json_str)
            data  = json.loads(fixed)
            logger.info("[copilot] JSON parsed after newline-fix")
            return _extract_json_fields(data, raw)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("[copilot] JSON parse failed (2 passes): %s | raw=%s", exc, raw[:200])

    # Fallback: plain text
    action_kw = ["tạo task", "tạo việc", "liên hệ ngay", "gọi ngay", "cần xử lý", "ưu tiên"]
    return {
        "answer":              raw.strip()[:800],
        "items":               [],
        "has_action":          any(kw in raw.lower() for kw in action_kw),
        "suggested_questions": [],
    }


# ─── Ollama prompt builder & response validator ───────────────────────────────

def _is_bad_ollama_response(raw: str) -> bool:
    """
    True nếu Qwen echo instruction thay vì sinh nội dung, hoặc quá ngắn.
    Những trường hợp này cần fallback sang Python template.
    """
    text = raw.strip()
    if len(text) < 20:
        return True
    return any(frag in text for frag in _INSTRUCTION_ECHOES)


def _build_ollama_prompt(question: str, slim: str, role_label: str, intent: str = "general") -> str:
    """
    Prompt cho Qwen 3B — plain Vietnamese text, intent-aware, không JSON.
    Dùng _INTENT_SYSTEM_PROMPT để tránh bias luôn nhắc top-risk.
    """
    data_block = f"Dữ liệu:\n{slim}\n\n" if slim.strip() else ""
    return (
        f"{_INTENT_SYSTEM_PROMPT}\n"
        "Trả lời trực tiếp bằng tiếng Việt. "
        "Không lặp câu hỏi. Không dùng markdown. Không viết JSON.\n\n"
        f"{data_block}"
        f"intent: {intent}\n"
        f"Câu hỏi ({role_label}): {question[:150]}\n\n"
        "Trả lời:"
    )


# ─── Ollama local LLM backend ─────────────────────────────────────────────────

def _ask_ollama(question: str, context: str, role: str, intent: str = "general") -> dict:
    """
    Gọi Ollama /api/generate — context đã được build theo intent, timeout 60s.
    context truyền vào đã là intent-specific (ngắn), không cần _slim_context nữa.
    """
    import time
    import requests

    model   = os.getenv("OLLAMA_MODEL",    "qwen2.5-coder:3b")
    base    = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
    timeout = 60  # 60s — đủ cho 3B, không treo frontend quá lâu

    role_label = "quản lý" if role == "admin" else "kế toán"
    url        = f"{base}/api/generate"

    # context đã ngắn (intent-specific), chỉ trim hard nếu vượt 1200 ký tự
    slim   = context[:1200] if len(context) > 1200 else context
    prompt = _build_ollama_prompt(question, slim, role_label, intent)

    payload = {
        "model":  model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.2,   # hơi cao hơn 0.1 để câu trả lời tự nhiên hơn
            "top_p":       0.8,
            "num_predict": 400,   # đủ token cho câu trả lời hoàn chỉnh
            "num_ctx":     1024,
            "stop":        ["</s>", "<|im_end|>", "\n\n\n"],
        },
    }

    t0 = time.time()
    print(
        f"[ollama_call] url={url} model={model} timeout={timeout} intent={intent} prompt_len={len(prompt)}",
        flush=True,
    )
    logger.info(
        "[ollama_call] model=%s intent=%s prompt_len=%d context_len=%d q=%r",
        model, intent, len(prompt), len(slim), question[:80],
    )

    try:
        resp = requests.post(url, json=payload, timeout=timeout)
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError(
            f"Không kết nối được Ollama tại {base}. "
            f"Chạy: ollama serve | pull: ollama pull {model}"
        ) from exc
    except requests.exceptions.Timeout:
        elapsed = round(time.time() - t0, 1)
        print(f"[ollama_timeout] elapsed={elapsed}s model={model}", flush=True)
        logger.warning("[ollama_timeout] elapsed=%.1fs model=%s — dùng fallback", elapsed, model)
        raise RuntimeError(f"Ollama timeout {timeout}s — fallback rule-based")

    elapsed = round(time.time() - t0, 1)
    print(
        f"[ollama_raw] status={resp.status_code} seconds={elapsed} model={model} "
        f"raw={resp.text[:500]}",
        flush=True,
    )

    if resp.status_code != 200:
        logger.error("[ollama_error] HTTP %d model=%s raw=%s", resp.status_code, model, resp.text[:400])
        raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:200]}")

    data = resp.json()
    raw  = (data.get("response") or "").strip()

    if not raw:
        logger.warning(
            "[ollama_empty] model=%s keys=%s raw_text=%s",
            model, list(data.keys()), resp.text[:300],
        )
        print(
            f"[ollama_empty] model={model} keys={list(data.keys())} raw={resp.text[:300]}",
            flush=True,
        )
        raise RuntimeError(f"[ollama_empty] response rỗng — model={model}")

    print(f"[ollama_done] seconds={elapsed} chars={len(raw)} preview={raw[:200]}", flush=True)
    logger.info("[ollama_done] seconds=%.1f eval_count=%s model=%s", elapsed, data.get("eval_count", "?"), model)

    # Phát hiện instruction echo — Qwen lặp lại prompt thay vì sinh nội dung
    if _is_bad_ollama_response(raw):
        print(f"[ollama_bad] instruction echo hoặc quá ngắn: {raw[:120]}", flush=True)
        logger.warning("[ollama_bad] bad response (echo/short), raising for fallback: %r", raw[:120])
        raise RuntimeError("[ollama_bad] response không hợp lệ — dùng fallback rule-based")

    result = _parse_llm_response(raw)

    # suggested_questions luôn có nội dung
    if not result.get("suggested_questions"):
        result["suggested_questions"] = _default_suggested(role)

    result["source"] = f"ollama:{model}"
    return result


# ─── OpenAI backend ───────────────────────────────────────────────────────────

def _ask_openai(
    question: str,
    context: str,
    role: str,
    system_prompt_override: Optional[str] = None,
) -> dict:
    """Gọi OpenAI ChatCompletion (COPILOT_MODE=openai)."""
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY chưa cấu hình trong .env.")

    from openai import OpenAI

    client       = OpenAI(api_key=OPENAI_API_KEY)
    sys_prompt   = system_prompt_override or SYSTEM_PROMPT
    role_label   = "quản lý" if role == "admin" else "kế toán"
    user_content = f"{context}\n\nCâu hỏi của {role_label}: {question}\n\n{JSON_INSTRUCTION}"

    logger.info("[copilot/openai] model=%s question=%r explanation_mode=%s",
                OPENAI_MODEL, question[:80], system_prompt_override is not None)

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": sys_prompt},
            {"role": "user",   "content": user_content},
        ],
        max_tokens=1024,
        temperature=0.1,
        response_format={"type": "text"},
    )
    raw = response.choices[0].message.content or ""
    logger.info("[copilot/openai] tokens=%s", response.usage.total_tokens if response.usage else "?")

    result = _parse_llm_response(raw)
    result["source"] = f"openai:{OPENAI_MODEL}"
    return result


# ─── Claude (Anthropic) backend ───────────────────────────────────────────────

def _ask_claude(
    question: str,
    context: str,
    role: str,
    system_prompt_override: Optional[str] = None,
) -> dict:
    """Gọi Anthropic Claude (COPILOT_MODE=claude)."""
    if not ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY chưa cấu hình trong .env.")

    import anthropic

    client       = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    sys_prompt   = system_prompt_override or SYSTEM_PROMPT
    role_label   = "quản lý" if role == "admin" else "kế toán"
    user_content = f"{context}\n\nCâu hỏi của {role_label}: {question}\n\n{JSON_INSTRUCTION}"

    logger.info("[copilot/claude] model=%s question=%r explanation_mode=%s",
                CLAUDE_MODEL, question[:80], system_prompt_override is not None)

    msg = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=sys_prompt,
        messages=[{"role": "user", "content": user_content}],
    )
    raw = msg.content[0].text if msg.content else ""
    logger.info("[copilot/claude] stop_reason=%s", msg.stop_reason)

    result = _parse_llm_response(raw)
    result["source"] = f"claude:{CLAUDE_MODEL}"
    return result


# ─── Local fine-tuned model backend ──────────────────────────────────────────

_local_pipe = None


def _load_local_model():
    global _local_pipe
    if _local_pipe is not None:
        return _local_pipe
    model_path = Path(COPILOT_MODEL_DIR)
    if not model_path.exists():
        raise RuntimeError(
            f"Local model không tồn tại tại {COPILOT_MODEL_DIR}. "
            "Chạy scripts/finetune_copilot.py trước."
        )
    import torch
    from transformers import pipeline
    logger.info("[copilot/local] loading model from %s", COPILOT_MODEL_DIR)
    _local_pipe = pipeline(
        "text-generation",
        model=COPILOT_MODEL_DIR,
        tokenizer=COPILOT_MODEL_DIR,
        device_map="auto",
        torch_dtype=torch.bfloat16,
    )
    return _local_pipe


def _ask_local(question: str, context: str, role: str) -> dict:
    """Chạy inference với local Mistral/LLaMA fine-tuned."""
    pipe   = _load_local_model()
    prompt = (
        f"<s>[INST] {SYSTEM_PROMPT}\n\n{context}\n\n"
        f"Câu hỏi: {question}\n\n{JSON_INSTRUCTION} [/INST]"
    )
    logger.info("[copilot/local] prompt_len=%d", len(prompt))
    out = pipe(prompt, max_new_tokens=512, do_sample=False, temperature=1.0)
    raw = out[0]["generated_text"][len(prompt):].strip()
    result = _parse_llm_response(raw)
    result["source"] = "local"
    return result


# ─── Fallback khi LLM không khả dụng ────────────────────────────────────────

def _default_suggested(role: str) -> list[str]:
    if role == "admin":
        return [
            "Khách hàng nào rủi ro cao nhất hiện tại?",
            "Tổng expected loss và phân phối rủi ro?",
            "Cảnh báo nào cần xử lý gấp?",
        ]
    return [
        "Hôm nay tôi nên ưu tiên xử lý KH nào?",
        "Khách hàng nào quá hạn trên 60 ngày?",
        "Cảnh báo nào cần xử lý gấp?",
    ]


def _fallback_answer(
    question: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
    intent: str = "general",
    alerts: Optional[list] = None,
    tasks: Optional[list] = None,
) -> dict:
    """
    Local Risk Engine — phân tích trực tiếp từ mart data khi LLM không khả dụng.
    Route theo intent để tránh luôn trả top-risk bất kể câu hỏi.
    """
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_kh      = len(latest)
    risk_col  = _resolve_risk_score_col(latest)
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0
    critical  = int((latest[risk_col] >= 85).sum()) if risk_col else 0

    q = question.lower()

    # ── LOW_RISK intent: sort ASC, lấy tên cụ thể từ nsmallest() ─────────────
    if intent == "low_risk" or _is_low_risk_intent(q):
        # Guard: cần cột risk_score và ít nhất 1 KH
        if not risk_col or n_kh == 0:
            logger.warning("[local_mart] low_risk: thiếu cột risk_score_100 hoặc không có dữ liệu KH")
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro thấp nhất. Vui lòng cập nhật mart.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:low_risk",
            }

        # Sort ASC — điểm thấp nhất = an toàn nhất
        top5    = latest.nsmallest(min(5, n_kh), risk_col)
        rows    = list(top5.iterrows())
        r1      = rows[0][1]                     # hàng đầu = rủi ro thấp nhất
        name1   = _safe_name(r1)
        score1  = int(r1.get(risk_col, 0))

        has_debt = "outstanding" in r1.index and not pd.isna(r1.get("outstanding"))
        debt1    = _fmt_bn(float(r1["outstanding"])) if has_debt else None

        # Câu trả lời đúng format người dùng yêu cầu
        answer = (
            f"Khách hàng rủi ro thấp nhất là {name1} với risk score {score1}/100. "
            f"Điểm càng thấp càng an toàn."
        )
        if debt1:
            answer += f" Tổng dư nợ: {debt1}."

        # Items: top 5 an toàn nhất
        items = [
            {
                "label": f"#{i + 1} {_safe_name(r)}",
                "value": f"Risk {int(r.get(risk_col, 0))}/100",
            }
            for i, (_, r) in enumerate(rows)
        ]

        logger.info(
            "[local_mart] low_risk: top1=%s score=%d n_rows=%d",
            name1, score1, len(rows),
        )
        print(
            f"[low_risk_fallback] name={name1!r} score={score1} items={len(items)}",
            flush=True,
        )
        return {
            "answer":              answer,
            "items":               items,
            "has_action":          False,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất hiện tại?",
                "Phân phối rủi ro toàn danh mục?",
                "Tổng dư nợ và expected loss?",
            ],
            "source": "Local Risk Engine:low_risk",
        }

    # ── REVENUE_FORECAST ──────────────────────────────────────────────────────
    if intent == "revenue_forecast":
        total_sales   = float(df["total_sales"].sum())   if "total_sales"   in df.columns else 0.0
        total_payment = float(df["total_payment"].sum()) if "total_payment" in df.columns else 0.0

        trend_str = ""
        if "total_sales" in df.columns and "month" in df.columns:
            monthly = df.groupby("month")["total_sales"].sum().sort_index()
            tail3   = monthly.tail(3)
            if len(tail3) >= 2:
                trend_parts = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3.items()]
                chg         = _pct_change(float(tail3.iloc[-1]), float(tail3.iloc[-2]))
                trend_str   = f" Xu hướng: {' → '.join(trend_parts)} ({chg})."

        answer = (
            f"[Năm {display_year}] DS tích lũy: {_fmt_bn(total_sales)}, "
            f"thu tiền: {_fmt_bn(total_payment)}, dư nợ: {_fmt_bn(total_out)}.{trend_str}"
        )
        logger.info("[local_mart] revenue_forecast: sales=%s payment=%s", _fmt_bn(total_sales), _fmt_bn(total_payment))
        return {
            "answer":   answer,
            "items": [
                {"label": "DS tích lũy",    "value": _fmt_bn(total_sales)},
                {"label": "Thu tiền",       "value": _fmt_bn(total_payment)},
                {"label": "Dư nợ hiện tại", "value": _fmt_bn(total_out)},
            ],
            "has_action":          total_out > 0,
            "suggested_questions": [
                "Xu hướng thanh toán tháng gần nhất?",
                "Khách hàng nào dư nợ lớn nhất?",
                "Aging quá hạn hiện tại thế nào?",
            ],
            "source": "Local Risk Engine:revenue",
        }

    # ── DEBT / RECEIVABLE_ANALYSIS ────────────────────────────────────────────
    if intent in ("debt", "receivable_analysis"):
        aging_str = ""
        if "collection_gap" in latest.columns and n_kh > 0:
            ov = latest[latest["collection_gap"] > 0]
            if not ov.empty:
                b90p  = int((ov["collection_gap"] > 90).sum())
                ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0
                aging_str = f" Nợ quá hạn >90d: {b90p} KH, {_fmt_bn(ov_amt)}."

        answer = f"[Năm {display_year}] Tổng dư nợ: {_fmt_bn(total_out)}, {n_kh} KH.{aging_str}"
        logger.info("[local_mart] debt: total_out=%s", _fmt_bn(total_out))
        return {
            "answer":   answer,
            "items": [
                {"label": "Tổng dư nợ",    "value": _fmt_bn(total_out)},
                {"label": "Số khách hàng", "value": str(n_kh)},
            ],
            "has_action":          True,
            "suggested_questions": [
                "Aging quá hạn chi tiết?",
                "Khách hàng nào quá hạn trên 90 ngày?",
                "Cần thu hồi bao nhiêu trong tháng này?",
            ],
            "source": "Local Risk Engine:debt",
        }

    # ── RISK_DEBT_AMOUNT ──────────────────────────────────────────────────────
    if intent == "risk_debt_amount":
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        facts_rda = {
            "risky_debt": risky_debt,
            "risky_debt_fmt": _fmt_bn(risky_debt),
            "high_risk_count": high_risk,
        }
        logger.info("[local_mart] risk_debt_amount: risky_debt=%s", _fmt_bn(risky_debt))
        return format_risk_answer(facts_rda, mode="risk_debt_amount", source_path="Local Risk Engine:risk_debt")

    # ── CREDIT_POLICY ─────────────────────────────────────────────────────────
    if intent == "credit_policy":
        cust_list = get_high_risk_customer_list(latest, top_n=10)
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        facts_cp = {
            "high_risk_count": high_risk,
            "high_risk_list":  cust_list,
            "risky_debt":      risky_debt,
            "risky_debt_fmt":  _fmt_bn(risky_debt),
        }
        logger.info("[local_mart] credit_policy: high_risk=%d", high_risk)
        return format_risk_answer(facts_cp, mode="credit_policy", source_path="Local Risk Engine:credit_policy")

    # ── URGENT_ALERTS — aggregates risk banners + alerts + tasks ─────────────
    if intent == "urgent_alerts":
        open_al   = [a for a in (alerts or []) if a.get("status") != "resolved"]
        pending_t = [t for t in (tasks  or []) if t.get("state") in ("todo", "in_progress")]
        alert_count     = len(open_al)
        task_count      = len(pending_t)
        high_risk_count = int((latest[risk_col] >= 70).sum()) if risk_col else 0
        risky_debt      = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        risky_debt_fmt = _fmt_bn(risky_debt)

        # Materiality-ranked top customers — sorted by collection_priority, not raw score
        ranked = get_high_risk_customer_list(latest, top_n=5)

        logger.info(
            "[TRACE_URGENT_ALERTS_V2_ACTIVE] source=local_mart intent=urgent_alerts "
            "task_count=%d alert_count=%d high_risk_count=%d risky_debt=%s "
            "ranked_count=%d collection_priority_used=True",
            task_count, alert_count, high_risk_count, risky_debt_fmt, len(ranked),
        )
        print(
            f"[TRACE_URGENT_ALERTS_V2_ACTIVE] source=local_mart high_risk_count={high_risk_count} "
            f"ranked_count={len(ranked)} collection_priority_used=True",
            flush=True,
        )

        has_any = alert_count > 0 or high_risk_count > 0 or task_count > 0
        if not has_any:
            return {
                "answer":              "Không có cảnh báo hoặc việc đang chờ xử lý. Hệ thống hoạt động bình thường.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:urgent_alerts",
            }

        lines: list[str] = ["Có 3 nhóm cảnh báo cần theo dõi:", ""]
        items_ua: list[dict] = []

        lines.append(f"1. Dư nợ nhóm cần chú ý: {risky_debt_fmt}")
        items_ua.append({"label": "Dư nợ cần chú ý", "value": risky_debt_fmt})

        lines.append(f"2. {high_risk_count} khách hàng có dấu hiệu cần theo dõi")
        items_ua.append({"label": "KH cần theo dõi", "value": str(high_risk_count)})

        lines.append("3. Top khách hàng ưu tiên thu hồi theo mức độ ảnh hưởng tài chính")
        lines.append("")

        for c in ranked[:5]:
            lines.append(f"- {c['customer_name']}")
            lines.append(f"  Ưu tiên thu hồi: {c['priority_label']}")
            lines.append(f"  Dư nợ: {c['debt_fmt']}")
            lines.append(f"  Rủi ro tài chính: {c['financial_exposure']}")
            lines.append(f"  Lý do: {c['main_signal']}")
            lines.append("")
            items_ua.append({"label": c["customer_name"][:35], "value": c["priority_label"]})

        if alert_count > 0:
            lines.append(f"Ngoài ra: {alert_count} cảnh báo hệ thống đang mở")
            for al in open_al[:3]:
                lines.append(f"   - {_safe_str(al.get('message') or al.get('title', ''), 60)}")
            items_ua.append({"label": "Cảnh báo hệ thống", "value": str(alert_count)})

        if task_count > 0:
            lines.append(f"{task_count} việc đang chờ xử lý")
            for t in pending_t[:3]:
                lines.append(f"   - {_safe_str(t.get('title', ''), 50)}")
            items_ua.append({"label": "Việc chờ xử lý", "value": str(task_count)})

        return {
            "answer":              "\n".join(lines),
            "items":               items_ua[:5],
            "has_action":          True,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất hiện tại?",
                "Dư nợ nhóm rủi ro chi tiết?",
                "Gợi ý hành động thu hồi cho top KH?",
            ],
            "source": "Local Risk Engine:urgent_alerts",
        }

    # ── ALERTS ────────────────────────────────────────────────────────────────
    if intent == "alerts":
        if alerts:
            open_al = [a for a in alerts if a.get("status") != "resolved"]
            if open_al:
                al_summary = "; ".join(
                    _safe_str(a.get("message") or a.get("title", ""), 60) for a in open_al[:3]
                )
                logger.info("[local_mart] alerts: open=%d", len(open_al))
                return {
                    "answer":   f"Có {len(open_al)} cảnh báo đang mở: {al_summary}",
                    "items":    [
                        {"label": f"Cảnh báo {i+1}", "value": _safe_str(a.get("message") or a.get("title", ""), 55)}
                        for i, a in enumerate(open_al[:3])
                    ],
                    "has_action":          True,
                    "suggested_questions": [
                        "Cảnh báo nào nguy cấp nhất?",
                        "Tạo task xử lý cảnh báo?",
                        "Khách hàng nào liên quan đến cảnh báo?",
                    ],
                    "source": "Local Risk Engine:alerts",
                }
        logger.info("[local_mart] alerts: không có cảnh báo mở")
        return {
            "answer":              "Không có cảnh báo nào đang mở.",
            "items":               [],
            "has_action":          False,
            "suggested_questions": _default_suggested(role),
            "source":              "Local Risk Engine:alerts",
        }

    # ── TASKS / FOLLOWUP_ANALYSIS ─────────────────────────────────────────────
    if intent in ("tasks", "followup_analysis"):
        if tasks:
            pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
            if pending:
                task_summary = "; ".join(_safe_str(t.get("title", ""), 50) for t in pending[:3])
                logger.info("[local_mart] tasks: pending=%d", len(pending))
                return {
                    "answer":   f"Có {len(pending)} việc chờ xử lý: {task_summary}",
                    "items":    [
                        {
                            "label": _safe_str(t.get("title", ""), 40),
                            "value": f"{t.get('priority', '')} | {t.get('state', '')}",
                        }
                        for t in pending[:5]
                    ],
                    "has_action":          True,
                    "suggested_questions": [
                        "Việc nào ưu tiên nhất?",
                        "Cần tạo thêm task không?",
                        "KH nào cần follow-up gấp?",
                    ],
                    "source": "Local Risk Engine:tasks",
                }
        logger.info("[local_mart] tasks: không có task pending")
        return {
            "answer":              "Không có việc đang chờ xử lý.",
            "items":               [],
            "has_action":          False,
            "suggested_questions": _default_suggested(role),
            "source":              "Local Risk Engine:tasks",
        }

    # ── SINGLE_TOP_CUSTOMER / HIGHEST_RISK_SCORE_CUSTOMER — always show #1 regardless of portfolio count ──────
    if intent in ("single_top_customer", "highest_risk_score_customer"):
        if not risk_col:
            logger.warning("[local_mart] single_top_customer: thiếu dữ liệu risk_score_100")
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro cao nhất. Vui lòng cập nhật mart.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:no_data",
            }
        top_facts = get_top_risk_customer(latest)
        if top_facts is None:
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro cao nhất.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:no_data",
            }
        mini_facts = {
            "top_customer":    top_facts,
            "high_risk_count": high_risk,
            "high_risk_list":  [],
            "risk_groups":     {},
            "risky_debt_fmt":  "",
        }
        result = format_risk_customer_answer(
            mini_facts, mode="single_top_customer",
            display_year=display_year, role=role,
            intent=intent, source_path="Local Risk Engine:risk",
        )
        logger.info(
            "[local_mart] single_top_customer: name=%s score_display=%d",
            top_facts.get("customer_name", "?"),
            top_facts.get("score_display", _safe_risk_score_from_dict(top_facts)),
        )
        return result

    # ── RISK_CUSTOMER — list when many, single when few ───────────────────────
    if intent == "risk_customer":
        if not risk_col:
            logger.warning("[local_mart] risk_customer: thiếu dữ liệu risk_score_100")
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro cao nhất. Vui lòng cập nhật mart.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:no_data",
            }

        logger.info(
            "[local_mart] risk_customer high_risk=%d critical=%d",
            high_risk, critical,
        )

        top_facts = get_top_risk_customer(latest)
        if top_facts is None:
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro cao nhất.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:no_data",
            }

        cust_list = get_high_risk_customer_list(latest, top_n=10)
        risk_grps = _compute_risk_groups(latest)
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if "outstanding" in latest.columns else 0.0
        )
        mini_facts = {
            "top_customer":    top_facts,
            "high_risk_count": high_risk,
            "high_risk_list":  cust_list,
            "risk_groups":     risk_grps,
            "risky_debt_fmt":  _fmt_bn(risky_debt),
        }
        return format_risk_customer_answer(
            mini_facts, mode="risk_customer_list",
            display_year=display_year, role=role,
            intent=intent, source_path="Local Risk Engine:risk",
        )

    # ── GENERAL — tổng quan ngắn, KHÔNG bias sang top_risk ───────────────────
    answer = (
        f"[Năm {display_year}] Tổng công nợ: {_fmt_bn(total_out)}, {n_kh} KH — "
        f"rủi ro cao (≥70): {high_risk}, nguy kịch (≥85): {critical}."
    )

    logger.info("[local_mart] general fallback: kh=%d high=%d critical=%d", n_kh, high_risk, critical)

    return {
        "answer":              answer,
        "items": [
            {"label": "Tổng dư nợ chưa thu", "value": _fmt_bn(total_out)},
            {"label": "Số khách hàng",        "value": str(n_kh)},
            {"label": "KH rủi ro cao (≥70)",  "value": str(high_risk)},
            {"label": "KH nguy kịch (≥85)",   "value": str(critical)},
        ],
        "has_action":          high_risk > 0,
        "suggested_questions": _default_suggested(role),
        "source":              "Local Risk Engine",
    }


# ─── Analytical question detection ──────────────────────────────────────────
# Chỉ gọi LLM khi câu hỏi cần diễn giải/phân tích/xu hướng/đề xuất.
# Câu factual đơn giản → engine trả deterministic, không gọi Ollama.

_ANALYTICAL_KW = frozenset({
    "tại sao", "vì sao", "lý do", "nguyên nhân",
    "phân tích", "analyze", "why", "reason", "cause",
    "xu hướng", "trend",
    "giải thích", "diễn giải", "explain",
    "đề xuất chiến lược", "chiến lược thu hồi",
    "dự báo chi tiết", "so sánh", "compare",
})


def _is_analytical_question(question: str) -> bool:
    """True khi câu hỏi cần LLM giải thích/phân tích — không phải câu factual đơn giản."""
    q = question.lower()
    return any(kw in q for kw in _ANALYTICAL_KW)


# ─── Engine: compute structured facts ────────────────────────────────────────

def _engine_compute_facts(
    intent: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    alerts: Optional[list],
    tasks: Optional[list],
    display_year: int,
    question: str = "",
) -> dict:
    """
    Tính structured facts từ engine cho intent đã biết.
    Source of truth — cùng data => cùng kết quả.
    LLM KHÔNG được tự tính lại các số liệu này.
    """
    if intent in ("risk_customer", "single_top_customer"):
        risk_col        = _resolve_risk_score_col(latest)
        high_risk_count = int((latest[risk_col] >= 70).sum()) if risk_col else 0
        high_risk_list  = get_high_risk_customer_list(latest, top_n=10)
        risk_groups     = _compute_risk_groups(latest)
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        logger.info(
            "[engine_facts] %s high_risk_count=%d list_len=%d risky_debt=%s",
            intent, high_risk_count, len(high_risk_list), _fmt_bn(risky_debt),
        )
        return {
            "top_customer":      get_top_risk_customer(latest),
            "risk_distribution": get_risk_distribution(latest),
            "expected_loss":     get_expected_loss_summary(latest),
            "high_risk_count":   high_risk_count,
            "high_risk_list":    high_risk_list,
            "risk_groups":       risk_groups,
            "risky_debt":        risky_debt,
            "risky_debt_fmt":    _fmt_bn(risky_debt),
        }
    if intent == "highest_risky_debt_customer":
        top_priority = get_top_collection_priority_customer(latest)
        _tp_name     = top_priority.get("customer_name", "N/A") if top_priority else "N/A"
        _tp_priority = top_priority.get("collection_priority", 0.0) if top_priority else 0.0
        logger.info(
            "[engine_facts] highest_risky_debt_customer top=%s collection_priority=%.4f",
            _tp_name, _tp_priority,
        )
        print(
            f"[TRACE_RISK_MODE] mode=highest_risky_debt_customer top={_tp_name} "
            f"collection_priority={_tp_priority:.4f}",
            flush=True,
        )
        return {"top_priority_customer": top_priority}
    if intent == "early_warning_30d":
        facts = _build_early_warning_facts(latest)
        _ew_name = facts.get("top_warning", {}) or {}
        print(
            f"[TRACE_EARLY_WARNING_30D] mode=early_warning_30d "
            f"top={_ew_name.get('customer_name', 'N/A')} "
            f"band={_ew_name.get('warning_band', 'N/A')} "
            f"score={_ew_name.get('early_warning_score', 0):.1f} "
            f"is_rule_based=True",
            flush=True,
        )
        logger.info(
            "[TRACE_EARLY_WARNING_30D] mode=early_warning_30d top=%s band=%s score=%.1f",
            _ew_name.get("customer_name", "N/A"),
            _ew_name.get("warning_band", "N/A"),
            _ew_name.get("early_warning_score", 0.0),
        )
        return facts
    if intent == "risk_debt_amount":
        risk_col        = _resolve_risk_score_col(latest, context="collection")
        high_risk_count = int((latest[risk_col] >= 70).sum()) if risk_col else 0
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        if not risk_col:
            print("[TRACE_COPILOT_KEYERROR_RECOVERY] risk_debt_amount: no risk col found, "
                  "returning no-data fallback", flush=True)
        print(f"[TRACE_RISK_MODE] mode=risk_debt_amount risky_debt={_fmt_bn(risky_debt)} "
              f"high_risk_count={high_risk_count}", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=risk_debt_amount risky_debt=%s high_risk_count=%d",
                    _fmt_bn(risky_debt), high_risk_count)
        return {
            "risky_debt":      risky_debt,
            "risky_debt_fmt":  _fmt_bn(risky_debt),
            "high_risk_count": high_risk_count,
        }
    if intent == "credit_policy":
        risk_col        = _resolve_risk_score_col(latest, context="collection")
        high_risk_count = int((latest[risk_col] >= 70).sum()) if risk_col else 0
        high_risk_list  = get_high_risk_customer_list(latest, top_n=10)
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        print(f"[TRACE_RISK_MODE] mode=credit_policy high_risk_count={high_risk_count}", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=credit_policy high_risk_count=%d", high_risk_count)
        return {
            "high_risk_count": high_risk_count,
            "high_risk_list":  high_risk_list,
            "risky_debt":      risky_debt,
            "risky_debt_fmt":  _fmt_bn(risky_debt),
        }
    if intent == "low_risk":
        return {"low_risk_customers": get_low_risk_customer(latest)}
    if intent == "revenue_forecast":
        base = get_forecast_summary(df, latest)
        monthly_series = _get_monthly_revenue_series(df)
        logger.info(
            "[engine_facts] revenue_forecast: monthly_series_len=%d df_has_sales=%s df_has_month=%s question=%r",
            len(monthly_series),
            "total_sales" in df.columns,
            "month" in df.columns,
            question[:80],
        )
        print(
            f"[engine_facts] revenue_forecast monthly_series_len={len(monthly_series)} "
            f"last_period={monthly_series.index[-1] if len(monthly_series) > 0 else 'N/A'} "
            f"question={question[:80]!r}",
            flush=True,
        )
        if len(monthly_series) >= 3:
            last_period_ts = pd.Period(str(monthly_series.index[-1]), "M").to_timestamp()
            target_period  = parse_forecast_period(question, reference_date=last_period_ts)
            forecast_result = build_revenue_forecast(monthly_series, target_period)
            print(
                f"[engine_facts] target_period={target_period} "
                f"insufficient={forecast_result.get('insufficient', False)} "
                f"predicted={forecast_result.get('predicted_fmt', 'N/A')} "
                f"handler=engine:parse_forecast_period+build_revenue_forecast "
                f"source=app/services/copilot_llm_service.py",
                flush=True,
            )
            base["target_period"]   = target_period
            base["forecast_result"] = forecast_result
        else:
            print(
                f"[engine_facts] revenue_forecast insufficient_history len={len(monthly_series)} "
                f"falling_back_to=legacy_rolling_average",
                flush=True,
            )
        return {"forecast": base}
    if intent == "industry_risk":
        intel = _build_industry_groups(latest)
        source       = intel["source"]
        industry_col = intel["industry_col"]

        # Map shared service schema → copilot internal format and re-sort by risk
        groups: list[dict] = []
        for g in intel["groups"]:
            groups.append({
                "industry":      g["industry_name"],
                "n_customers":   g["customer_count"],
                "total_out":     g["total_outstanding"],
                "total_out_fmt": g["total_outstanding_fmt"],
                "risky_debt":    g["risky_outstanding"],
                "risky_debt_fmt": _fmt_bn(g["risky_outstanding"]),
                "high_warn":     g["high_risk_customer_count"],
                "avg_score":     g["avg_risk_score"],
                "overdue_ct":    g["overdue_customer_count"],
                "pct_portfolio": g["percentage_of_portfolio"],
            })

        # Sort: risky_debt desc → high_warn desc → avg_score desc
        groups.sort(key=lambda x: (-x["risky_debt"], -x["high_warn"], -x["avg_score"]))

        total_risky    = sum(g["risky_debt"] for g in groups)
        total_portfolio = sum(g["total_out"] for g in groups)
        has_risky_data = total_risky > 0
        top = groups[0] if groups else {}

        logger.info(
            "[TRACE_INDUSTRY_INTELLIGENCE] source=%s industry_col=%s n_groups=%d "
            "top_group=%s top_risky=%s has_risky_data=%s",
            source, industry_col, len(groups),
            top.get("industry", "N/A"), _fmt_bn(total_risky), has_risky_data,
        )
        print(
            f"[TRACE_INDUSTRY_INTELLIGENCE] source={source} industry_col={industry_col} "
            f"n_groups={len(groups)} top_group={top.get('industry','N/A')} "
            f"total_risky={_fmt_bn(total_risky)} has_risky_data={has_risky_data}",
            flush=True,
        )

        # Always include customer-level fallback data so the answer builder can
        # provide something useful even when no industry column exists.
        risk_col_ind = _resolve_risk_score_col(latest, context="collection")
        high_risk_count_ind = int((latest[risk_col_ind] >= 70).sum()) if risk_col_ind else 0
        high_risk_list_ind  = get_high_risk_customer_list(latest, top_n=5)
        risky_debt_ind = (
            float(latest.loc[latest[risk_col_ind] >= 70, "outstanding"].sum())
            if risk_col_ind and "outstanding" in latest.columns else (
                float(latest.loc[latest[risk_col_ind] >= 70, "collection_gap"].sum())
                if risk_col_ind and "collection_gap" in latest.columns else 0.0
            )
        )

        return {
            "source":            source,
            "industry_col":      industry_col,
            "groups":            groups,
            "total_risky":       total_risky,
            "total_risky_fmt":   _fmt_bn(total_risky),
            "total_portfolio":   total_portfolio,
            "has_risky_data":    has_risky_data,
            # customer-level fallback for when industry col is absent
            "high_risk_count":   high_risk_count_ind,
            "high_risk_list":    high_risk_list_ind,
            "risky_debt":        risky_debt_ind,
            "risky_debt_fmt":    _fmt_bn(risky_debt_ind),
        }

    if intent in ("debt", "receivable_analysis"):
        return {"debt": get_debt_summary(latest)}
    if intent == "alerts":
        return {"alerts": get_alert_summary(alerts)}
    if intent in ("tasks", "followup_analysis"):
        return {"tasks": get_task_summary(tasks)}
    if intent == "urgent_alerts":
        risk_col = _resolve_risk_score_col(latest, context="collection")
        high_risk_count = int((latest[risk_col] >= 70).sum()) if risk_col else 0
        risky_debt = (
            float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
            if risk_col and "outstanding" in latest.columns else 0.0
        )
        # Use materiality-ranked list — sorted by collection_priority, not raw score
        ranked = get_high_risk_customer_list(latest, top_n=5)
        alert_summary = get_alert_summary(alerts)
        task_summary  = get_task_summary(tasks)
        logger.info(
            "[TRACE_URGENT_ALERTS_V2_ACTIVE] source=_engine_compute_facts intent=urgent_alerts "
            "task_count=%d alert_count=%d high_risk_count=%d risky_debt=%s "
            "ranked_count=%d collection_priority_used=True",
            task_summary.get("pending_count", 0),
            alert_summary.get("open_count", 0),
            high_risk_count,
            _fmt_bn(risky_debt),
            len(ranked),
        )
        print(
            f"[TRACE_URGENT_ALERTS_V2_ACTIVE] source=_engine_compute_facts "
            f"high_risk_count={high_risk_count} ranked_count={len(ranked)} "
            f"collection_priority_used=True",
            flush=True,
        )
        return {
            "alerts":              alert_summary,
            "tasks":               task_summary,
            "high_risk_count":     high_risk_count,
            "risky_debt":          risky_debt,
            "risky_debt_fmt":      _fmt_bn(risky_debt),
            "top_risky_customers": ranked,
        }
    if intent == "expected_loss":
        exp  = get_expected_loss_summary(latest)
        contribs: list[dict] = []
        if "risk_probability" in latest.columns and "outstanding" in latest.columns:
            el       = latest["risk_probability"].fillna(0) * latest["outstanding"].fillna(0)
            total_el = float(el.sum())
            for idx in el.nlargest(3).index:
                row    = latest.loc[idx]
                el_val = float(el[idx])
                contribs.append({
                    "name":               _safe_name(row),
                    "expected_loss":      el_val,
                    "expected_loss_fmt":  _fmt_bn(el_val),
                    "pct_of_total":       round(el_val / total_el * 100, 1) if total_el > 0 else 0.0,
                    "risk_score": _safe_risk_score_from_dict(
                        {c: row.get(c) for c in ("risk_score_100", "collection_risk_score",
                                                   "behavioral_warning_score") if c in row.index}
                    ),
                })
        return {"expected_loss": exp, "contributors": contribs}
    # explanation — no data needed; store question for answer generation
    if intent == "explanation":
        return {"question": question}

    # workflow_help — no data needed; pass question so _build_workflow_help_answer can pick topic
    if intent == "workflow_help":
        return {"question": question}

    # general
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    return {
        "n_customers":           len(latest),
        "total_outstanding":     total_out,
        "total_outstanding_fmt": _fmt_bn(total_out),
        "risk_distribution":     get_risk_distribution(latest),
        "expected_loss":         get_expected_loss_summary(latest),
        "open_alerts":           get_alert_summary(alerts).get("open_count", 0),
    }


# ─── Shared risk/customer answer formatter ────────────────────────────────────
# Single source of truth — ALL paths (engine, fallback, LLM fallback) call here.
# Forbidden strings that must NOT appear in any active response builder:
#   "Tổng quan danh mục"  "điểm cảnh báo AI cao"  "Top 10 theo ưu tiên thu hồi"


def _format_highest_risky_debt_customer(customer: dict) -> dict:
    """
    Format a single answer for the customer with highest collection priority.

    Distinct from _format_single_top_customer (which uses raw risk_score ranking).
    This formatter emphasizes overdue severity, financial exposure, and collection
    priority — AI warning score is shown as supporting signal only.
    """
    name          = customer.get("customer_name", "Không xác định")
    debt_fmt      = customer.get("debt_fmt", "—")
    plabel        = customer.get("priority_label", "—")
    overdue       = customer.get("overdue_days", 0)
    score_display = customer.get("score_display", customer.get("score", 0))
    main_signal   = customer.get("main_signal", "—")
    raw_debt      = float(customer.get("debt", 0.0))

    overdue_line = (
        f"Quá hạn {overdue} ngày kể từ lần thanh toán cuối"
        if overdue > 0
        else "Chưa ghi nhận khoản quá hạn xác nhận"
    )

    # All recommendation text comes from collection_recommendation_engine — no hardcoded actions.
    _crec: dict | None = None
    try:
        from services.collection_recommendation_engine import generate_collection_recommendations as _gen_crec
        _crec = _gen_crec({
            "display_score":        score_display,
            "overdue_days":         overdue,
            "overdue_amount":       0.0,
            "outstanding":          raw_debt,
            "customer_type":        _detect_customer_type(name),
            "overdue_status":       "known_zero" if overdue == 0 else "estimated",
            "trend_severity":       "high" if score_display >= 85 else ("medium" if score_display >= 70 else "low"),
            "payment_deterioration": None,
        })
    except Exception as _exc:
        logger.debug("[TRACE_COPILOT_RECOMMENDATION_SOURCE] highest_risky_debt engine skip: %s", _exc)

    monitoring_only = _crec.get("monitoring_only", False) if _crec else False
    print(
        f"[TRACE_COPILOT_RECOMMENDATION_SOURCE] source=collection_recommendation_engine "
        f"monitoring_only={monitoring_only} customer={name} debt={raw_debt:.0f}",
        flush=True,
    )
    logger.info(
        "[TRACE_COPILOT_RECOMMENDATION_SOURCE] mode=highest_risky_debt monitoring_only=%s "
        "customer=%s debt=%.0f score=%d",
        monitoring_only, name, raw_debt, score_display,
    )

    lines: list[str] = [
        f"Khách hàng có dư nợ cần ưu tiên theo dõi nhất là: {name}",
        "",
        f"- Dư nợ khách hàng: {debt_fmt}",
        f"- Mức ưu tiên thu hồi: {plabel}",
        f"- Trạng thái quá hạn: {overdue_line}",
        f"- Điểm cảnh báo AI: {score_display}/100",
        f"- Lý do chính: {main_signal}",
        "",
    ]

    if monitoring_only:
        lines += [
            "Khách hàng hiện chưa phát sinh công nợ cần thu hồi.",
            "Chưa cần follow-up thu hồi công nợ ở thời điểm hiện tại.",
            "",
            "Theo dõi định kỳ:",
        ]
        for _act in (_crec.get("recommended_actions", []) if _crec else []):
            lines.append(f"- {_act}")
    else:
        lines.append("Khuyến nghị:")
        for _act in (_crec.get("recommended_actions", []) if _crec else []):
            lines.append(f"- {_act}")

    lines += [
        "",
        "Lưu ý: Đây là chỉ báo cảnh báo nội bộ, không phải đánh giá tín dụng.",
    ]

    items = [
        {"label": "KH ưu tiên thu hồi",  "value": name},
        {"label": "Mức ưu tiên",          "value": plabel},
        {"label": "Dư nợ",                "value": debt_fmt},
        {"label": "Điểm cảnh báo AI",     "value": f"{score_display}/100"},
        {"label": "Trạng thái quá hạn",   "value": overdue_line if overdue > 0 else "Chưa quá hạn"},
    ]

    return {
        "answer": "\n".join(lines),
        "items":  items,
        "has_action": True,
        "suggested_questions": [
            "Danh sách tất cả khách hàng rủi ro cao?",
            "Khách hàng nào có điểm rủi ro cao nhất?",
            "Gợi ý hành động thu hồi cụ thể cho khách hàng này?",
        ],
        "source": "engine:highest_risky_debt",
    }


# ── Customer-type detection and early-warning risk normalization ─────────────

_CUSTOMER_TYPE_KEYWORDS: dict[str, list[str]] = {
    "government": [
        "chính sách xã hội", "chính sách", "chính phủ", "nhà nước",
        "ủy ban nhân dân", "ubnd", "bộ ", "cục ", "sở ", "ban quản lý",
        "tổng cục", "trung ương", "công an", "quân đội", "kho bạc",
    ],
    "bank": [
        "ngân hàng", "nhtm", "nhnn", "vietcombank", "vietinbank", "bidv",
        "agribank", "vpbank", "techcombank", "mbbank", "acb", "sacombank",
        "hdbank", "tpbank", "ocb", "msb", "seabank",
    ],
    "state_owned": [
        "tổng công ty", "petrovietnam", "pvn", "vinacomin", "evn ",
        "vnpt", "viettel", "mobifone", "vinaphone", "vinashin", "vinalines",
        "tập đoàn điện lực", "nhà máy điện",
    ],
    "fdi": [
        "samsung", "lg electronics", "intel", "nike", "toyota", "honda",
        "ford", "coca-cola", "pepsi", "unilever", "heineken", "bosch",
        "fujitsu", "canon", "panasonic", "jabil", "foxconn", "posco",
    ],
    "sme": [
        "xây dựng", "xây lắp", "đầu tư xây dựng", "thi công",
    ],
}


def _detect_customer_type(name: str) -> str:
    """Classify customer category from name keywords for risk normalisation.

    Returns one of: 'government' | 'bank' | 'state_owned' | 'fdi' | 'sme' | 'enterprise'
    """
    n = (name or "").lower()
    for ctype, kws in _CUSTOMER_TYPE_KEYWORDS.items():
        for kw in kws:
            if kw in n:
                return ctype
    return "enterprise"


def _apply_customer_type_normalization(
    ew_score: float, customer_type: str
) -> tuple[float, str | None]:
    """Apply structural risk caps by customer category.

    Caps: government/state_owned <= 35, bank <= 40.
    Modifiers: fdi -12%, sme/construction +10%.
    Returns (adjusted_score, explanation_note).
    """
    explanation: str | None = None
    if customer_type in ("government", "state_owned"):
        ew_score = min(ew_score * 0.70, 35.0)
        explanation = (
            "Khách hàng thuộc nhóm tổ chức tài chính/chính phủ nên mức rủi ro "
            "được điều chỉnh giảm."
        )
    elif customer_type == "bank":
        ew_score = min(ew_score * 0.75, 40.0)
        explanation = (
            "Khách hàng thuộc nhóm tổ chức tài chính/chính phủ nên mức rủi ro "
            "được điều chỉnh giảm."
        )
    elif customer_type == "fdi":
        ew_score = ew_score * 0.88
        explanation = "Khách hàng FDI, mức rủi ro được điều chỉnh giảm nhẹ."
    elif customer_type == "sme":
        ew_score = min(ew_score * 1.10, 97.0)
    return round(ew_score, 1), explanation


def _customer_type_norm_note(customer_type: str) -> str | None:
    """Return explanation text for customer-type normalisation (no score mutation)."""
    if customer_type in ("government", "bank", "state_owned"):
        return (
            "Khách hàng thuộc nhóm tổ chức tài chính/chính phủ nên mức rủi ro "
            "được điều chỉnh giảm."
        )
    if customer_type == "fdi":
        return "Khách hàng FDI, mức rủi ro được điều chỉnh giảm nhẹ."
    return None


def _get_delay_scalar(row: "pd.Series") -> int:
    """Extract payment delay days from a single mart row (same logic as inner _get_delay)."""
    for col in ("aging_days_since_last_payment", "avg_delay_days", "days_overdue"):
        val = row.get(col)
        if val is not None and not pd.isna(val):
            v = int(float(val))
            if 0 < v < 9999:
                return v
    return 0


def _build_early_warning_facts(latest: pd.DataFrame) -> dict:
    """
    Identify the top early-warning customer.

    Flow:
      1. If trained ML model exists → use ML prediction (source="ml_model")
      2. Otherwise → rule-based heuristic fallback (source="rule_based")

    ML path returns calibrated XGBoost probability (0–100).
    Rule-based path returns a heuristic score (0–97), labeled "ước tính".

    Warning bands (both paths):
      High >= 80 (ML) / >= 65 (rule-based)
      Medium >= 50 (ML) / >= 45 (rule-based)
      Low   otherwise
    """
    if len(latest) == 0:
        return {"top_warning": None, "warning_list": [], "is_rule_based": True, "source": "rule_based"}

    # ── ML prediction path ────────────────────────────────────────────────────
    if _EW_ML_AVAILABLE and _ew_model_available():
        try:
            ml_results = _ew_predict(latest)
            if ml_results:
                top = ml_results[0]
                prob_pct      = float(top.get("probability_30d", 0.0))
                warning_band  = top.get("warning_band_vn", "Thấp")
                factors_raw   = top.get("top_contributing_factors", [])

                # Find matching mart row for additional details
                cid    = top.get("customer_id", "")
                cname  = top.get("customer_name", "")

                # Retrieve delay, outstanding from mart row
                mart_row = latest[latest["customer_name"].astype(str) == cname]
                if mart_row.empty and "customer_id" in latest.columns:
                    mart_row = latest[latest["customer_id"].astype(str) == cid]

                if not mart_row.empty:
                    mrow = mart_row.iloc[0]
                    delay_days  = int(_get_delay_scalar(mrow))
                    outstanding = float(pd.to_numeric(mrow.get("outstanding", 0), errors="coerce") or 0.0)
                    _base_col   = next((c for c in ("risk_score_100", "collection_risk_score",
                                                        "behavioral_warning_score")
                                         if c in mrow.index), None)
                    base_score  = int(pd.to_numeric(mrow.get(_base_col, 0) if _base_col else 0,
                                                    errors="coerce") or 0)
                    ctype       = _detect_customer_type(str(cname))
                else:
                    delay_days  = 0
                    outstanding = 0.0
                    base_score  = 0
                    ctype       = "enterprise"

                # Customer-type normalization (AFTER ML prediction, per Phase 8)
                prob_pct, norm_note = _apply_customer_type_normalization(prob_pct, ctype)
                if prob_pct >= 80:
                    warning_band = "Cao"
                elif prob_pct >= 50:
                    warning_band = "Trung bình"
                else:
                    warning_band = "Thấp"

                if norm_note:
                    print(
                        f"[TRACE_CUSTOMER_TYPE_NORMALIZATION] customer={cname} "
                        f"type={ctype} adjusted_score={prob_pct:.1f}",
                        flush=True,
                    )

                # Build signals from ML contributing factors + mart data
                signals: list[str] = list(factors_raw[:3])
                if delay_days > 0 and not any("trễ" in s.lower() or "delay" in s.lower() for s in signals):
                    signals.insert(0, f"Thời gian chậm thanh toán gần đây: {delay_days} ngày")
                signals = signals[:4]

                # Suggested actions — sourced from collection_recommendation_engine only.
                _ml_crec: dict | None = None
                try:
                    from services.collection_recommendation_engine import generate_collection_recommendations as _gen_crec
                    _ml_crec = _gen_crec({
                        "display_score":        base_score,
                        "overdue_days":         delay_days,
                        "overdue_amount":       0.0,
                        "outstanding":          outstanding,
                        "customer_type":        ctype,
                        "overdue_status":       "known_zero" if delay_days == 0 else "estimated",
                        "trend_severity":       "high" if base_score >= 85 else ("medium" if base_score >= 70 else "low"),
                        "payment_deterioration": None,
                    })
                except Exception as _exc:
                    logger.debug("[TRACE_COPILOT_RECOMMENDATION_SOURCE] ml_ew engine skip: %s", _exc)

                _ml_monitoring = _ml_crec.get("monitoring_only", False) if _ml_crec else False
                print(
                    f"[TRACE_COPILOT_RECOMMENDATION_SOURCE] source=collection_recommendation_engine "
                    f"monitoring_only={_ml_monitoring} customer={cname} debt={outstanding:.0f}",
                    flush=True,
                )
                actions: list[str] = (
                    _ml_crec.get("recommended_actions", [])
                    if _ml_crec
                    else ["Theo dõi lịch thanh toán định kỳ"]
                )

                # Enrich with rich factor objects for copilot explainability section
                rich_explain = {}
                try:
                    rich_explain = _ew_explain_customer(latest, cname or cid, n_top=3)
                except Exception:
                    pass
                rich_factors = rich_explain.get("top_contributing_factors", [])

                return {
                    "top_warning": {
                        "customer_name":                 cname,
                        "current_overdue_status":        delay_days,
                        "early_warning_score":           round(prob_pct, 1),
                        "warning_band":                  warning_band,
                        "days_since_last_payment":       delay_days,
                        "current_outstanding":           outstanding,
                        "current_outstanding_fmt":       _fmt_bn(outstanding),
                        "base_risk_score":               base_score,
                        "customer_type":                 ctype,
                        "normalization_note":            norm_note,
                        "signals":                       signals,
                        "suggested_preventive_actions":  actions,
                        "top_contributing_factors_rich": rich_factors,
                        "data_coverage":                 top.get("data_coverage"),
                        "monitoring_only":               _ml_monitoring,
                    },
                    "warning_list": [],
                    "is_rule_based": False,
                    "source": "ml_model",
                }
        except Exception as _exc:
            print(
                f"[TRACE_EARLY_WARNING_MODEL] ML prediction failed, "
                f"falling back to rule-based: {_exc}",
                flush=True,
            )
            logger.warning(
                "[TRACE_EARLY_WARNING_MODEL] ML failed, fallback: %s", _exc
            )

    # ── Rule-based fallback ───────────────────────────────────────────────────

    risk_col = _resolve_risk_score_col(latest, context="early_warning")
    out_col  = "outstanding"    if "outstanding"    in latest.columns else None
    prob_col = "risk_probability" if "risk_probability" in latest.columns else None

    def _get_delay(row) -> int:
        for col in ("aging_days_since_last_payment", "avg_delay_days", "days_overdue"):
            if col in row.index:
                val = row.get(col)
                if val is not None and not pd.isna(val):
                    v = int(val)
                    if 0 < v < 9999:
                        return v
        return 0

    work = latest.copy()
    work["_delay"]       = work.apply(_get_delay, axis=1)
    work["_outstanding"] = pd.to_numeric(work[out_col], errors="coerce").fillna(0.0) if out_col else 0.0
    work["_score"]       = pd.to_numeric(work[risk_col], errors="coerce").fillna(0.0) if risk_col else 0.0
    work["_prob"]        = pd.to_numeric(work[prob_col], errors="coerce").fillna(0.0) if prob_col else 0.0

    total_out  = float(work["_outstanding"].sum()) or 1.0
    median_out = float(work["_outstanding"].median()) or 1.0

    def _ew_score(row) -> float:
        score       = float(row["_score"])
        delay       = int(row["_delay"])
        outstanding = float(row["_outstanding"])
        prob        = float(row["_prob"])

        ew = score * 0.60

        # Payment delay: proxy for deteriorating payment behaviour
        if delay >= 30:
            ew += 25.0
        elif delay >= 15:
            ew += 15.0
        elif delay > 0:
            ew += 8.0

        # Debt concentration relative to portfolio median
        if outstanding >= median_out * 2:
            ew += 10.0
        elif outstanding >= median_out:
            ew += 5.0

        # Blend with model probability when available
        if prob > 0:
            ew = ew * 0.70 + prob * 100.0 * 0.30

        return min(ew, 97.0)

    work["_ew_score"] = work.apply(_ew_score, axis=1)

    # Customer-type normalization: cap scores for government/bank/state-owned entities
    cname_col = "customer_name" if "customer_name" in work.columns else None
    work["_ctype"] = (
        work[cname_col].apply(lambda n: _detect_customer_type(str(n) if n else ""))
        if cname_col
        else "enterprise"
    )
    work["_ew_score"] = work.apply(
        lambda r: _apply_customer_type_normalization(r["_ew_score"], r["_ctype"])[0],
        axis=1,
    )

    # Prefer customers with some AI signal (score >= 30); fall back to full set
    candidates = work[work["_score"] >= 30].copy()
    if candidates.empty:
        candidates = work.copy()

    candidates = candidates.sort_values("_ew_score", ascending=False)
    if candidates.empty:
        return {"top_warning": None, "warning_list": [], "is_rule_based": True, "source": "rule_based"}

    top = candidates.iloc[0]
    ew_score      = float(top["_ew_score"])
    delay_days    = int(top["_delay"])
    outstanding   = float(top["_outstanding"])
    base_score    = int(top["_score"])
    customer_type = str(top.get("_ctype", "enterprise"))
    norm_note     = _customer_type_norm_note(customer_type)

    if norm_note:
        print(
            f"[TRACE_CUSTOMER_TYPE_NORMALIZATION] "
            f"customer={_safe_name(top)} type={customer_type} "
            f"adjusted_score={ew_score:.1f}",
            flush=True,
        )
        logger.info(
            "[TRACE_CUSTOMER_TYPE_NORMALIZATION] customer=%s type=%s adjusted_score=%.1f",
            _safe_name(top),
            customer_type,
            ew_score,
        )

    if ew_score >= 65:
        warning_band = "Cao"
    elif ew_score >= 45:
        warning_band = "Trung bình"
    else:
        warning_band = "Thấp"

    # Build human-readable signals from available data (no hardcoded fabrications)
    signals: list[str] = []

    if delay_days > 0:
        signals.append(f"Thời gian chậm thanh toán gần đây: {delay_days} ngày")
    elif base_score >= 60:
        signals.append("Điểm rủi ro ở mức đáng chú ý trong khi chưa phát sinh quá hạn xác nhận")

    debt_ratio   = outstanding / total_out * 100 if total_out > 0 else 0.0
    conc_signal: str | None = None
    conc_label:  str        = ""

    if debt_ratio >= 15.0:
        conc_signal = f"Dư nợ chiếm tỷ trọng cao trong danh mục ({debt_ratio:.1f}%)"
        conc_label  = "cao"
    elif debt_ratio >= 5.0:
        conc_signal = f"Dư nợ ở mức đáng chú ý trong danh mục ({debt_ratio:.1f}%)"
        conc_label  = "đáng chú ý"
    # < 5% → no concentration warning (never describe near-zero share as "cao")

    print(
        f"[TRACE_CONCENTRATION_SIGNAL] ratio={debt_ratio:.1f} "
        f"signal_added={conc_signal is not None} label={conc_label or 'none'}",
        flush=True,
    )
    logger.info(
        "[TRACE_CONCENTRATION_SIGNAL] ratio=%.1f signal_added=%s label=%s",
        debt_ratio,
        conc_signal is not None,
        conc_label or "none",
    )

    if conc_signal:
        signals.append(conc_signal)

    if base_score >= 70:
        signals.append(f"Điểm cảnh báo AI: {base_score}/100 — mức cao")
    elif base_score >= 50:
        signals.append(f"Điểm cảnh báo AI: {base_score}/100 — đang tăng")

    # Limit to 4 signals to keep answer concise
    signals = signals[:4]

    # Suggested preventive actions — sourced from collection_recommendation_engine only.
    _rb_crec: dict | None = None
    try:
        from services.collection_recommendation_engine import generate_collection_recommendations as _gen_crec
        _rb_crec = _gen_crec({
            "display_score":        base_score,
            "overdue_days":         delay_days,
            "overdue_amount":       0.0,
            "outstanding":          outstanding,
            "customer_type":        customer_type,
            "overdue_status":       "known_zero" if delay_days == 0 else "estimated",
            "trend_severity":       "high" if base_score >= 85 else ("medium" if base_score >= 70 else "low"),
            "payment_deterioration": None,
        })
    except Exception as _exc:
        logger.debug("[TRACE_COPILOT_RECOMMENDATION_SOURCE] rule_based_ew engine skip: %s", _exc)

    _rb_monitoring = _rb_crec.get("monitoring_only", False) if _rb_crec else False
    print(
        f"[TRACE_COPILOT_RECOMMENDATION_SOURCE] source=collection_recommendation_engine "
        f"monitoring_only={_rb_monitoring} customer={_safe_name(top)} debt={outstanding:.0f}",
        flush=True,
    )
    actions: list[str] = (
        _rb_crec.get("recommended_actions", [])
        if _rb_crec
        else ["Theo dõi lịch thanh toán định kỳ"]
    )

    return {
        "top_warning": {
            "customer_name":           _safe_name(top),
            "current_overdue_status":  delay_days,
            "early_warning_score":     round(ew_score, 1),
            "warning_band":            warning_band,
            "days_since_last_payment": delay_days,
            "current_outstanding":     outstanding,
            "current_outstanding_fmt": _fmt_bn(outstanding),
            "base_risk_score":         base_score,
            "customer_type":           customer_type,
            "normalization_note":      norm_note,
            "signals":                 signals,
            "suggested_preventive_actions": actions,
            "monitoring_only":         _rb_monitoring,
        },
        "warning_list": [],
        "is_rule_based": True,
        "source": "rule_based",
    }


def _format_early_warning_answer(facts: dict) -> dict:
    """
    Format an early-warning (30-day horizon) answer in business-friendly Vietnamese.

    Structure:
      1. Current overdue status (factual, first)
      2. "Tuy nhiên, hệ thống phát hiện..." + 2–4 concrete signals
      3. Warning band + probability (ML: no qualifier | rule-based: "ước tính nội bộ")
      4. Recommended preventive actions

    source="ml_model"   → probability stated without "ước tính"
    source="rule_based" → probability labeled "ước tính nội bộ"

    [TRACE_EARLY_WARNING_30D] is emitted to stdout for every call.
    """
    is_ml    = facts.get("source") == "ml_model"
    src_tag  = "ml_model" if is_ml else "rule_based"
    print(
        f"[TRACE_EARLY_WARNING_30D] source=engine:early_warning_30d prediction_source={src_tag}",
        flush=True,
    )
    logger.info(
        "[TRACE_EARLY_WARNING_30D] source=engine:early_warning_30d prediction_source=%s", src_tag
    )

    top = facts.get("top_warning")
    if not top:
        return {
            "answer": (
                "Hệ thống chưa phát hiện tín hiệu cảnh báo sớm đặc biệt trong 30 ngày tới.\n\n"
                "Danh mục công nợ hiện tại chưa có khách hàng nào nằm ở vùng cảnh báo cao."
            ),
            "items": [],
            "has_action": False,
            "suggested_questions": [
                "Khách hàng nào có rủi ro cao nhất hiện tại?",
                "Tổng dư nợ quá hạn hiện tại là bao nhiêu?",
                "Cảnh báo nào đang cần xử lý?",
            ],
            "source": "engine:early_warning_30d",
        }

    name            = top.get("customer_name", "Khách hàng không xác định")
    overdue_days    = top.get("current_overdue_status", top.get("days_since_last_payment", 0)) or 0
    warning_band    = top.get("warning_band", "Chưa xác định")
    ew_score        = float(top.get("early_warning_score", top.get("probability_30d", 0.0)) or 0.0)
    outstanding_fmt = top.get("current_outstanding_fmt", "—")
    signals         = top.get("signals", [])
    actions         = top.get("suggested_preventive_actions", [])

    # 1. Current status line — factual first
    if overdue_days > 0:
        status_line = f"{name} hiện đang có khoản chậm thanh toán {overdue_days} ngày."
    else:
        status_line = f"{name} hiện chưa ghi nhận công nợ quá hạn."

    lines: list[str] = [status_line, ""]

    # 2. Signal block — "Tuy nhiên..." transition
    if signals:
        lines.append("Tuy nhiên, hệ thống phát hiện một số tín hiệu cần theo dõi:")
        for signal in signals:
            lines.append(f"- {signal}")
        lines.append("")

    # 2b. Explainability section — show top contributing factors without raw feature names
    top_factors_raw = top.get("top_contributing_factors_rich", [])
    if top_factors_raw:
        lines.append("Lý do cảnh báo chính:")
        for f in top_factors_raw[:3]:
            label = f.get("label_vi", "")
            pct   = f.get("contribution_pct", 0)
            direction = f.get("impact_direction", "increase")
            sign  = "+" if direction == "increase" else "-"
            if label:
                lines.append(f"- {sign}{pct:.0f}%  {label}")
        lines.append("")

    # 3. Warning assessment
    lines.append(f"Mức cảnh báo 30 ngày tới: {warning_band}")
    if is_ml:
        # ML model: state probability without hedging — it IS the model output
        lines.append(f"Xác suất phát sinh quá hạn trong 30 ngày tới: {ew_score:.0f}%")
    else:
        # Rule-based: always label as "ước tính nội bộ"
        lines.append(f"Xác suất phát sinh quá hạn ước tính: {ew_score:.0f}%")
    lines.append("")

    # 3b. Customer-type normalisation note (government/bank/FDI adjustments)
    norm_note = top.get("normalization_note")
    if norm_note:
        lines.append(norm_note)
        lines.append("")

    # 4. Recommended actions — sourced from collection_recommendation_engine via top dict.
    _ew_monitoring = top.get("monitoring_only", False)
    if _ew_monitoring:
        lines += [
            "Khách hàng hiện chưa phát sinh công nợ cần thu hồi.",
            "Chưa cần follow-up thu hồi công nợ ở thời điểm hiện tại.",
            "",
            "Theo dõi định kỳ:",
        ]
        for act in actions:
            lines.append(f"- {act}")
    elif actions:
        lines.append("Khuyến nghị:")
        for act in actions:
            lines.append(f"- {act}")

    # 5. Source disclosure note
    lines.append("")
    if is_ml:
        lines.append(
            "Lưu ý: Xác suất trên là đầu ra từ mô hình dự báo học máy (XGBoost) "
            "được huấn luyện trên dữ liệu lịch sử công nợ."
        )
    else:
        lines.append(
            "Lưu ý: Mức xác suất trên là ước tính nội bộ từ quy tắc cảnh báo, "
            "chưa phải đầu ra trực tiếp từ mô hình dự báo."
        )

    # 6. Data coverage disclaimer (when coverage is limited)
    coverage = top.get("data_coverage") or {}
    cov_months = int(coverage.get("available_months", 999))
    cov_label  = coverage.get("coverage_label", "")
    try:
        from services.data_coverage import build_coverage_disclaimer as _cov_disclaimer
        disclaimer = _cov_disclaimer(cov_months, cov_label)
    except ImportError:
        disclaimer = None
    if disclaimer:
        lines.append("")
        lines.append(disclaimer)

    overdue_display = f"{overdue_days} ngày" if overdue_days > 0 else "Chưa quá hạn"
    prob_label = "Xác suất dự báo (ML)" if is_ml else "Xác suất ước tính"
    items = [
        {"label": "Khách hàng cảnh báo sớm",    "value": name},
        {"label": "Mức cảnh báo 30 ngày tới",   "value": warning_band},
        {"label": prob_label,                    "value": f"{ew_score:.0f}%"},
        {"label": "Dư nợ hiện tại",              "value": outstanding_fmt},
        {"label": "Trạng thái thanh toán",       "value": overdue_display},
    ]

    return {
        "answer": "\n".join(lines),
        "items":  items,
        "has_action": True,
        "suggested_questions": [
            "Danh sách khách hàng rủi ro cao nhất hiện tại?",
            "Khách hàng này có lịch sử chậm thanh toán không?",
            "Cần xử lý cảnh báo nào ngay hôm nay?",
        ],
        "source": "engine:early_warning_30d",
    }


def _format_single_top_customer(
    top: dict,
    display_year: int,  # noqa: ARG001 — kept for signature symmetry
    role: str,
    source_path: str = "engine:risk",
) -> dict:
    """Format a single top-customer deep-dive answer."""
    score_display = top.get("score_display", _safe_risk_score_from_dict(top))
    label         = top.get("risk_label", "cao" if score_display >= 70 else "trung bình")
    overdue       = top.get("overdue_days", 0)
    ai_signal     = top.get("ai_signal_level", "Cao")
    breakdown     = top.get("risk_factors", {})
    drivers       = breakdown.get("main_drivers", [])
    factors       = breakdown.get("factors", [])
    debt_val      = top.get("total_debt", 0.0)
    fexposure     = _financial_exposure_label(debt_val)
    cp_score      = _collection_priority_score(score_display, overdue, debt_val, debt_val or 1.0)
    plabel        = _priority_label(cp_score)

    score_note   = "" if overdue > 0 else ", chưa có quá hạn xác nhận"
    overdue_line = (
        f"Quá hạn {overdue} ngày kể từ lần thanh toán cuối"
        if overdue > 0
        else "Chưa ghi nhận khoản quá hạn"
    )

    _cname    = top.get("customer_name", "Khách hàng không xác định")
    _debt_fmt = top.get("total_debt_fmt", "—")
    lines = [
        f"Khách hàng ưu tiên theo dõi: {_cname}",
        "",
        "Tóm tắt rủi ro:",
        f"- Ưu tiên thu hồi: {plabel}",
        f"- Dư nợ: {_debt_fmt}  |  Rủi ro tài chính: {fexposure}",
        f"- Trạng thái quá hạn: {overdue_line}",
        f"- Mức tín hiệu AI: {ai_signal}",
        f"- Điểm cảnh báo AI: {score_display}/100 ({label}{score_note})",
    ]

    if drivers:
        lines += ["", "Lý do cảnh báo:"]
        for d in drivers:
            lines.append(f"- {d}")

    if factors:
        lines += ["", "Phân tích yếu tố:"]
        for f in factors:
            level = f.get("level", _factor_level(f["score"]))
            lines.append(f"- {f['label']}: {level} — {f['detail']}")

    action = top.get("action_suggestion", "")
    if action:
        lines += ["", f"Đề xuất hành động: {action}"]

    # Recommendation block — sourced exclusively from collection_recommendation_engine.
    _crec = top.get("collection_recommendation")
    if _crec is None:
        try:
            from services.collection_recommendation_engine import generate_collection_recommendations as _gen_crec
            _crec = _gen_crec({
                "display_score":        score_display,
                "overdue_days":         overdue,
                "overdue_amount":       0.0,
                "outstanding":          debt_val,
                "customer_type":        _detect_customer_type(top.get("customer_name", "")),
                "overdue_status":       "known_zero" if overdue == 0 else "estimated",
                "trend_severity":       "high" if score_display >= 85 else ("medium" if score_display >= 70 else "low"),
                "payment_deterioration": any(
                    d in drivers
                    for d in ["Tần suất thanh toán chưa ổn định", "Xu hướng thu hồi cần theo dõi"]
                ),
            })
        except Exception as _exc:
            logger.debug("[TRACE_COPILOT_RECOMMENDATION_SOURCE] single_top engine skip: %s", _exc)

    _monitoring_only = _crec.get("monitoring_only", False) if _crec else False
    print(
        f"[TRACE_COPILOT_RECOMMENDATION_SOURCE] source=collection_recommendation_engine "
        f"monitoring_only={_monitoring_only} customer={top.get('customer_name', '')} "
        f"debt={debt_val:.0f}",
        flush=True,
    )
    logger.info(
        "[TRACE_COPILOT_RECOMMENDATION_SOURCE] mode=single_top monitoring_only=%s "
        "customer=%s debt=%.0f score=%d",
        _monitoring_only, top.get("customer_name", ""), debt_val, score_display,
    )

    if _monitoring_only:
        lines += [
            "",
            "Khách hàng hiện chưa phát sinh công nợ cần thu hồi.",
            "Chưa cần follow-up thu hồi công nợ ở thời điểm hiện tại.",
            "",
            "Theo dõi định kỳ:",
        ]
        for _act in (_crec.get("recommended_actions", []) if _crec else []):
            lines.append(f"- {_act}")
    elif _crec and _crec.get("recommended_actions"):
        lines += ["", "Khuyến nghị:"]
        for _act in _crec["recommended_actions"]:
            lines.append(f"- {_act}")

    lines += ["", "Lưu ý: Đây là chỉ báo cảnh báo nội bộ, không phải đánh giá tín dụng."]

    overdue_value = f"{overdue} ngày" if overdue > 0 else "Chưa ghi nhận"
    items = [
        {"label": "KH ưu tiên theo dõi",  "value": top.get("customer_name", "N/A")},
        {"label": "Ưu tiên thu hồi",       "value": plabel},
        {"label": "Dư nợ",                 "value": top.get("total_debt_fmt", "—")},
        {"label": "Rủi ro tài chính",      "value": fexposure},
        {"label": "Trạng thái quá hạn",    "value": overdue_value},
    ]

    return {
        "answer": "\n".join(lines),
        "items":  items,
        "has_action": True,
        "suggested_questions": [
            "Danh sách tất cả khách hàng rủi ro cao?",
            "Lịch sử thanh toán của khách hàng này thế nào?",
            "Gợi ý hành động thu hồi cụ thể cho khách hàng này?",
        ],
        "source": source_path,
    }


def _format_risk_customer_list(
    high_risk_count: int,
    high_risk_list: list,
    risk_groups: dict,
    risky_debt_fmt: str,
    role: str,
) -> dict:
    """Format a portfolio list of high-risk customers."""
    n_shown     = len(high_risk_list)
    n_remaining = high_risk_count - n_shown

    lines: list[str] = [
        f"Có {high_risk_count} khách hàng cần theo dõi, xếp theo mức độ ưu tiên thu hồi:",
        "",
    ]
    if risky_debt_fmt:
        lines.append(f"Tổng dư nợ nhóm cần chú ý: {risky_debt_fmt}")
        lines.append("")

    n_overdue  = risk_groups.get("n_overdue", 0)
    n_unstable = risk_groups.get("n_unstable", 0)
    n_conc     = risk_groups.get("n_concentrated", 0)
    group_bullets: list[str] = []
    if n_overdue > 0:
        group_bullets.append(f"• {n_overdue} KH có khoản quá hạn xác nhận — cần xử lý ngay")
    if n_unstable > 0:
        group_bullets.append(f"• {n_unstable} KH tín hiệu thanh toán chưa ổn định")
    if n_conc > 0:
        group_bullets.append(f"• {n_conc} KH dư nợ tập trung cao (>10% danh mục)")
    if group_bullets:
        lines.append("Phân nhóm:")
        lines += group_bullets
        lines.append("")

    lines.append("Danh sách theo ưu tiên:")
    lines.append("")

    for i, c in enumerate(high_risk_list, 1):
        score_note = "" if c["overdue_days"] > 0 else ", chưa quá hạn xác nhận"
        plabel     = c.get("priority_label", _priority_label(c.get("collection_priority", 0.0)))
        fexposure  = c.get("financial_exposure", _financial_exposure_label(c.get("debt", 0.0)))
        lines.append(f"{i}. {c['customer_name']}")
        lines.append(f"   - Ưu tiên theo dõi: {plabel}")
        lines.append(f"   - Dư nợ: {c['debt_fmt']}  |  Rủi ro tài chính: {fexposure}")
        lines.append(f"   - Điểm cảnh báo AI: {c['score_display']}/100 ({c['risk_label']}{score_note})")
        if c["overdue_days"] > 0:
            lines.append(f"   - Quá hạn: {c['overdue_days']} ngày")
        lines.append(f"   - Tín hiệu chính: {c['main_signal']}")
        lines.append("")

    if n_remaining > 0:
        lines.append(f"... và {n_remaining} khách hàng khác có điểm cảnh báo ≥70.")
        lines.append("")

    lines.append("Lưu ý: Đây là chỉ báo cảnh báo nội bộ, không phải đánh giá tín dụng.")

    items: list[dict] = [
        {"label": "KH cần theo dõi",     "value": str(high_risk_count)},
        {"label": "Có quá hạn xác nhận", "value": str(n_overdue)},
        {"label": "Tổng dư nợ nhóm",     "value": risky_debt_fmt or "—"},
    ]
    items += [
        {
            "label": c["customer_name"][:30],
            "value": f"{c.get('priority_label', '—')} | {c['debt_fmt']}",
        }
        for c in high_risk_list[:2]
    ]

    return {
        "answer": "\n".join(lines),
        "items":  items[:5],
        "has_action": True,
        "suggested_questions": [
            "Xuất danh sách này ra Excel?",
            "Xem chi tiết quá hạn thực của từng KH?",
            "Tạo follow-up cho top 3 KH ưu tiên cao nhất?",
            "Top KH có dư nợ lớn nhất là ai?",
        ],
        "source": "engine:risk_list",
    }


def format_risk_customer_answer(
    facts: dict,
    mode: str,
    display_year: int,
    role: str,
    intent: str = "risk_customer",
    source_path: str = "unknown",
) -> dict:
    """
    Single source of truth for all risk/customer answer formatting.

    Modes:
      single_top_customer  — question asks for THE one highest-risk customer.
                             Always shows top-1 deep-dive regardless of portfolio size.
      risk_customer_list   — question asks for a list of risky customers.
                             Shows list when high_risk_count > 3, else single.
    """
    print(
        f"[TRACE_SHARED_RISK_FORMATTER] mode={mode} intent={intent} source={source_path}",
        flush=True,
    )
    logger.info(
        "[TRACE_SHARED_RISK_FORMATTER] mode=%s intent=%s source=%s",
        mode, intent, source_path,
    )

    top             = facts.get("top_customer")
    high_risk_count = facts.get("high_risk_count", 0)
    high_risk_list  = facts.get("high_risk_list", [])
    risk_groups     = facts.get("risk_groups", {})
    risky_debt_fmt  = facts.get("risky_debt_fmt", "")

    if not top:
        print(
            f"[TRACE_COPILOT_ROUTE_RESTORED] format_risk_customer_answer: "
            f"top_customer=None mode={mode} intent={mode} fallback_used=True",
            flush=True,
        )
        if high_risk_list:
            return _format_risk_customer_list(
                high_risk_count, high_risk_list, risk_groups, risky_debt_fmt, role,
            )
        return {
            "answer": (
                "Hiện tại không xác định được khách hàng rủi ro cao nhất. "
                "Tất cả khách hàng trong danh mục có trạng thái công nợ bình thường "
                "hoặc chưa đủ dữ liệu thu hồi."
            ),
            "items": [], "has_action": False,
            "suggested_questions": _default_suggested(role),
            "source": "engine:risk:no_collection_data",
        }

    if mode == "single_top_customer":
        return _format_single_top_customer(top, display_year, role, source_path="engine:risk")

    # risk_customer_list: always show list regardless of count
    # Mode is determined by the question, not by portfolio size.
    if high_risk_list:
        return _format_risk_customer_list(
            high_risk_count, high_risk_list, risk_groups, risky_debt_fmt, role,
        )
    return _format_single_top_customer(top, display_year, role, source_path="engine:risk")


def format_risk_answer(
    facts: dict,
    mode: str,
    display_year: int = 0,
    role: str = "manager",
    source_path: str = "unknown",
) -> dict:
    """
    Single unified entry point for ALL risk answer formatting.
    All engine/fallback/local-mart paths must call this.

    Modes handled: industry_risk, credit_policy, urgent_alerts, risk_debt_amount,
    highest_risky_debt_customer, highest_risk_score_customer, risk_customer_list.
    """
    print(f"[TRACE_SHARED_RISK_FORMATTER] mode={mode} source={source_path}", flush=True)
    logger.info("[TRACE_SHARED_RISK_FORMATTER] mode=%s source=%s", mode, source_path)

    if mode == "highest_risky_debt_customer":
        customer = facts.get("top_priority_customer")
        if not customer:
            return {
                "answer": "Chưa đủ dữ liệu để xác định khách hàng cần ưu tiên thu hồi.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": source_path,
            }
        return _format_highest_risky_debt_customer(customer)

    if mode in ("highest_risk_score_customer", "single_top_customer"):
        top = facts.get("top_customer")
        if not top:
            high_risk_list  = facts.get("high_risk_list", [])
            high_risk_count = facts.get("high_risk_count", 0)
            risk_groups     = facts.get("risk_groups", {})
            risky_debt_fmt  = facts.get("risky_debt_fmt", "")
            print(
                f"[TRACE_COPILOT_ROUTE_RESTORED] mode={mode} top_customer=None "
                f"intent={mode} fallback_used=True high_risk_list={len(high_risk_list)}",
                flush=True,
            )
            logger.info(
                "[TRACE_COPILOT_ROUTE_RESTORED] mode=%s top_customer missing, "
                "trying high_risk_list (len=%d)", mode, len(high_risk_list),
            )
            if high_risk_list:
                return _format_risk_customer_list(
                    high_risk_count, high_risk_list, risk_groups, risky_debt_fmt, role,
                )
            return {
                "answer": (
                    "Hiện tại không xác định được khách hàng rủi ro cao nhất. "
                    "Tất cả khách hàng trong danh mục có trạng thái công nợ bình thường "
                    "hoặc chưa đủ dữ liệu thu hồi."
                ),
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": f"{source_path}:no_collection_data",
            }
        return _format_single_top_customer(top, display_year, role, source_path=source_path)

    if mode == "risk_debt_amount":
        risky_debt     = facts.get("risky_debt", 0.0)
        risky_debt_fmt = facts.get("risky_debt_fmt", _fmt_bn(risky_debt))
        high_risk_count = facts.get("high_risk_count", 0)
        lines = [
            f"Tổng dư nợ nhóm cần chú ý (điểm cảnh báo ≥ 70): {risky_debt_fmt}",
            f"Số khách hàng trong nhóm này: {high_risk_count}",
            "",
            "Lưu ý: Đây là tổng dư nợ của nhóm khách hàng có tín hiệu rủi ro cao, "
            "không bao gồm toàn bộ dư nợ danh mục.",
        ]
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": "Dư nợ nhóm cần chú ý", "value": risky_debt_fmt},
                {"label": "Số KH trong nhóm",     "value": str(high_risk_count)},
            ],
            "has_action": high_risk_count > 0,
            "suggested_questions": [
                "Danh sách khách hàng trong nhóm rủi ro cao?",
                "Khách hàng nào cần ưu tiên thu hồi nhất?",
                "Cảnh báo nào cần xử lý gấp?",
            ],
            "source": source_path,
        }

    if mode == "credit_policy":
        high_risk_list  = facts.get("high_risk_list", [])
        high_risk_count = facts.get("high_risk_count", 0)
        risky_debt_fmt  = facts.get("risky_debt_fmt", "—")
        lines = [
            f"Nhóm khách hàng nên xem xét hạn chế bán chịu: {high_risk_count} khách hàng có tín hiệu rủi ro cao.",
            "",
        ]
        if high_risk_list:
            lines.append("Danh sách ưu tiên hạn chế tín dụng:")
            lines.append("")
            for i, c in enumerate(high_risk_list[:5], 1):
                plabel = c.get("priority_label", "—")
                lines.append(f"{i}. {c['customer_name']}")
                lines.append(f"   - Mức rủi ro: {c.get('risk_label', '—')} ({c['score_display']}/100)")
                lines.append(f"   - Dư nợ: {c['debt_fmt']}  |  Ưu tiên: {plabel}")
                lines.append("")
        if risky_debt_fmt:
            lines.append(f"Tổng dư nợ nhóm này: {risky_debt_fmt}")
        lines.append("")
        lines.append("Khuyến nghị: Tạm dừng hoặc giảm hạn mức bán chịu cho nhóm này "
                     "cho đến khi công nợ được xử lý.")
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": "KH cần hạn chế tín dụng", "value": str(high_risk_count)},
                {"label": "Tổng dư nợ nhóm",         "value": risky_debt_fmt},
            ] + [
                {"label": c["customer_name"][:30], "value": c.get("priority_label", "—")}
                for c in high_risk_list[:3]
            ],
            "has_action": high_risk_count > 0,
            "suggested_questions": [
                "Chi tiết dư nợ từng khách hàng trong nhóm này?",
                "Khách hàng nào cần ưu tiên thu hồi nhất?",
                "Tổng dư nợ rủi ro hiện tại là bao nhiêu?",
            ],
            "source": source_path,
        }

    # Fallback to portfolio list formatter
    return format_risk_customer_answer(
        facts, mode="risk_customer_list",
        display_year=display_year, role=role,
        intent="risk_customer", source_path=source_path,
    )


# ─── Workflow guide definitions ──────────────────────────────────────────────

_WORKFLOW_GUIDES: dict[str, dict] = {
    "risk_customers": {
        "title": "Xem & quản lý khách hàng rủi ro",
        "description": "Theo dõi danh sách khách hàng có tín hiệu rủi ro cao và lên kế hoạch thu hồi.",
        "steps": [
            "Vào trang Khách hàng rủi ro qua menu hoặc nút bên dưới.",
            "Xem điểm rủi ro và dư nợ của từng khách hàng.",
            "Nhấn vào tên khách hàng để xem phân tích chi tiết và tín hiệu cảnh báo.",
            "Tạo task thu hồi cho khách hàng ưu tiên nhất.",
        ],
        "actions": [
            {"label": "Khách hàng rủi ro", "route": "/dashboard/risk-customers"},
            {"label": "AI Command Center", "route": "/dashboard/ai-command-center"},
        ],
        "related_questions": [
            "Khách hàng nào rủi ro cao nhất hiện tại?",
            "Tổng dư nợ nhóm rủi ro cao là bao nhiêu?",
            "Khách hàng nào cần ưu tiên thu hồi nhất?",
        ],
    },
    "revenue_forecast": {
        "title": "Xem dự báo doanh thu",
        "description": "Theo dõi xu hướng và dự báo doanh thu theo tháng/quý.",
        "steps": [
            "Vào trang Dự báo doanh thu qua menu hoặc nút bên dưới.",
            "Chọn kỳ xem: tháng tới, quý tới, hoặc toàn năm.",
            "So sánh doanh thu thực tế và dự báo AI theo biểu đồ.",
            "Xem các khách hàng ảnh hưởng nhiều nhất đến doanh thu.",
        ],
        "actions": [
            {"label": "Dự báo doanh thu", "route": "/dashboard/revenue-forecast"},
            {"label": "Dashboard chính", "route": "/dashboard/ai-command-center"},
        ],
        "related_questions": [
            "Doanh thu dự báo tháng tới là bao nhiêu?",
            "Khách hàng nào ảnh hưởng nhiều nhất đến doanh thu?",
            "Xu hướng doanh thu 3 tháng gần nhất như thế nào?",
        ],
    },
    "ar_aging": {
        "title": "Xem báo cáo công nợ (AR Aging)",
        "description": "Phân tích công nợ theo kỳ hạn: ≤30 ngày, 31–60 ngày, 61–90 ngày, >90 ngày.",
        "steps": [
            "Vào trang AR Aging qua menu hoặc nút bên dưới.",
            "Chọn kỳ báo cáo và lọc theo khách hàng hoặc ngành.",
            "Xem bảng phân bổ công nợ theo dải kỳ hạn.",
            "Xuất báo cáo Excel để chia sẻ hoặc lưu trữ.",
        ],
        "actions": [
            {"label": "AR Aging", "route": "/dashboard/ar-aging"},
            {"label": "Báo cáo", "route": "/dashboard/reports"},
        ],
        "related_questions": [
            "Tổng dư nợ quá hạn trên 90 ngày là bao nhiêu?",
            "Khách hàng nào quá hạn lâu nhất?",
            "Phân bổ công nợ theo kỳ hạn hiện tại như thế nào?",
        ],
    },
    "follow_up": {
        "title": "Tạo và quản lý task follow-up",
        "description": "Lên lịch nhắc nợ, giao việc cho nhóm thu hồi, theo dõi tiến độ.",
        "steps": [
            "Vào trang Follow-up qua menu hoặc nút bên dưới.",
            "Nhấn 'Tạo task' và điền thông tin: khách hàng, ưu tiên, hạn hoàn thành.",
            "Giao task cho nhân viên phụ trách.",
            "Theo dõi trạng thái task: Đang chờ / Đang xử lý / Hoàn thành.",
        ],
        "actions": [
            {"label": "Follow-up", "route": "/dashboard/follow-up"},
            {"label": "Khách hàng rủi ro", "route": "/dashboard/risk-customers"},
        ],
        "related_questions": [
            "Có bao nhiêu task chưa xử lý?",
            "Khách hàng nào cần liên hệ ngay hôm nay?",
            "Cách tạo 3 task thu hồi tự động từ AI?",
        ],
    },
    "reports": {
        "title": "Xuất và xem báo cáo",
        "description": "Tạo báo cáo tổng hợp, xuất CSV/Excel, chia sẻ với bộ phận liên quan.",
        "steps": [
            "Vào trang Báo cáo qua menu hoặc nút bên dưới.",
            "Chọn loại báo cáo: Tổng quan, Rủi ro, Công nợ, Doanh thu.",
            "Thiết lập bộ lọc: kỳ, khách hàng, ngành.",
            "Nhấn 'Xuất Excel' hoặc 'Xuất CSV' để tải về.",
        ],
        "actions": [
            {"label": "Báo cáo", "route": "/dashboard/reports"},
            {"label": "AR Aging", "route": "/dashboard/ar-aging"},
        ],
        "related_questions": [
            "Xuất báo cáo công nợ như thế nào?",
            "Báo cáo rủi ro tháng này có gì đáng chú ý?",
            "Có thể xuất danh sách khách hàng rủi ro ra Excel không?",
        ],
    },
    "general": {
        "title": "Hướng dẫn sử dụng FIAM Copilot",
        "description": "FIAM là hệ thống quản lý công nợ và rủi ro tài chính. Dưới đây là các tính năng chính.",
        "steps": [
            "Xem tổng quan danh mục tại AI Command Center.",
            "Theo dõi khách hàng rủi ro và ưu tiên thu hồi tại Risk Customers.",
            "Phân tích công nợ theo kỳ hạn tại AR Aging.",
            "Dự báo doanh thu và xu hướng tại Revenue Forecast.",
            "Tạo và theo dõi task thu hồi tại Follow-up.",
            "Xuất báo cáo tổng hợp tại Reports.",
        ],
        "actions": [
            {"label": "AI Command Center",  "route": "/dashboard/ai-command-center"},
            {"label": "Khách hàng rủi ro", "route": "/dashboard/risk-customers"},
            {"label": "AR Aging",           "route": "/dashboard/ar-aging"},
            {"label": "Dự báo doanh thu",  "route": "/dashboard/revenue-forecast"},
        ],
        "related_questions": [
            "Khách hàng nào rủi ro cao nhất?",
            "Tổng dư nợ hiện tại là bao nhiêu?",
            "Doanh thu dự báo tháng tới?",
            "Cảnh báo nào cần xử lý gấp?",
        ],
    },
}


def _detect_workflow_topic(question: str) -> str:
    """Return the most relevant workflow guide key for the question."""
    q = unicodedata.normalize("NFC", question).lower()
    if any(k in q for k in ("rủi ro", "risk", "nguy kịch", "điểm rủi ro", "khách hàng rủi ro")):
        return "risk_customers"
    if any(k in q for k in ("doanh thu", "revenue", "dự báo", "forecast", "dự phóng")):
        return "revenue_forecast"
    if any(k in q for k in ("công nợ", "ar aging", "aging", "quá hạn", "kỳ hạn", "debt")):
        return "ar_aging"
    if any(k in q for k in ("task", "follow", "nhắc nợ", "liên hệ", "giao việc", "follow-up")):
        return "follow_up"
    if any(k in q for k in ("báo cáo", "report", "xuất", "export", "excel", "csv")):
        return "reports"
    return "general"


def _build_workflow_help_answer(question: str, role: str) -> dict:
    """Return a structured workflow_help payload instead of plain text."""
    topic = _detect_workflow_topic(question)
    guide = _WORKFLOW_GUIDES[topic]

    print(
        f"[TRACE_WORKFLOW_HELP_CARD] topic={topic} "
        f"actions={[a['route'] for a in guide['actions']]}",
        flush=True,
    )
    logger.info(
        "[TRACE_WORKFLOW_HELP_CARD] topic=%s actions=%s",
        topic, [a["route"] for a in guide["actions"]],
    )

    return {
        "type": "workflow_help",
        "title": guide["title"],
        "description": guide["description"],
        "steps": guide["steps"],
        "actions": guide["actions"],
        "related_questions": guide["related_questions"],
        # Standard fields so existing response normalisation doesn't break
        "answer": guide["description"],
        "items": [],
        "has_action": False,
        "suggested_questions": guide["related_questions"],
        "source": "engine:workflow_help",
        "intent": "workflow_help",
    }


# ─── Engine: build deterministic answer from facts ───────────────────────────

def _engine_build_answer(intent: str, facts: dict, display_year: int, role: str) -> dict:
    """
    Tạo câu trả lời deterministic từ pre-computed facts.
    Templates business-friendly: context + trend + confidence + gợi ý.
    Không cần DataFrame, không cần LLM.
    """
    logger.info("[engine_answer] intent=%s facts_keys=%s", intent, list(facts.keys()))

    # ── highest_risky_debt_customer — #1 by collection priority, not raw score ─
    if intent == "highest_risky_debt_customer":
        print("[TRACE_RISK_MODE] mode=highest_risky_debt_customer", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=highest_risky_debt_customer")
        customer = facts.get("top_priority_customer")
        if not customer:
            return {
                "answer": (
                    "Chưa đủ dữ liệu để xác định khách hàng cần ưu tiên thu hồi. "
                    "Vui lòng cập nhật mart."
                ),
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:highest_risky_debt",
            }
        return _format_highest_risky_debt_customer(customer)

    # ── risk_debt_amount — return total risky debt only, no customer list ──────
    if intent == "risk_debt_amount":
        print("[TRACE_RISK_MODE] mode=risk_debt_amount", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=risk_debt_amount")
        return format_risk_answer(
            facts, mode="risk_debt_amount",
            display_year=display_year, role=role,
            source_path="engine:risk_debt_amount",
        )

    # ── credit_policy — groups to restrict credit sales ───────────────────────
    if intent == "credit_policy":
        print("[TRACE_RISK_MODE] mode=credit_policy", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=credit_policy")
        return format_risk_answer(
            facts, mode="credit_policy",
            display_year=display_year, role=role,
            source_path="engine:credit_policy",
        )

    # ── single_top_customer / highest_risk_score_customer — #1 by raw score ───
    if intent in ("single_top_customer", "highest_risk_score_customer"):
        return format_risk_customer_answer(
            facts, mode="single_top_customer",
            display_year=display_year, role=role,
            intent=intent, source_path="engine:risk",
        )

    # ── risk_customer — list when many, single when few ──────────────────────
    if intent == "risk_customer":
        high_risk_count = facts.get("high_risk_count", 0)
        logger.info(
            "[engine_answer] risk_customer high_risk_count=%d list_len=%d",
            high_risk_count, len(facts.get("high_risk_list", [])),
        )
        if high_risk_count > 2:
            return format_risk_customer_answer(
                facts, mode="risk_customer_list",
                display_year=display_year, role=role,
                intent=intent, source_path="engine:risk_list",
            )
        return format_risk_customer_answer(
            facts, mode="single_top_customer",
            display_year=display_year, role=role,
            intent=intent, source_path="engine:risk",
        )

    # ── industry_risk ─────────────────────────────────────────────────────────
    if intent == "industry_risk":
        source          = facts.get("source", "none")
        groups          = facts.get("groups", [])
        total_risky     = facts.get("total_risky", 0.0)
        total_risky_fmt = facts.get("total_risky_fmt", "N/A")
        has_risky_data  = facts.get("has_risky_data", False)

        if source == "none" or not groups:
            # Industry column absent — explain clearly and still provide customer-level data.
            high_risk_count = facts.get("high_risk_count", 0)
            high_risk_list  = facts.get("high_risk_list", [])
            risky_debt_fmt  = facts.get("risky_debt_fmt", "")
            lines = [
                "Dữ liệu hiện tại chưa có trường ngành/industry — "
                "không thể phân nhóm theo ngành.",
                "",
                "Tuy nhiên, theo dữ liệu rủi ro khách hàng hiện có:",
            ]
            if high_risk_count > 0:
                lines.append(f"• {high_risk_count} khách hàng có điểm cảnh báo ≥ 70")
                if risky_debt_fmt:
                    lines.append(f"• Tổng dư nợ nhóm này: {risky_debt_fmt}")
                if high_risk_list:
                    lines.append("")
                    lines.append("Khách hàng nổi bật cần theo dõi:")
                    for c in high_risk_list[:5]:
                        lines.append(
                            f"  - {c['customer_name']}: {c['score_display']}/100 "
                            f"| {c['debt_fmt']} | {c['main_signal']}"
                        )
            else:
                lines.append("• Không có khách hàng nào có điểm cảnh báo ≥ 70 trong dữ liệu hiện tại.")
            lines += [
                "",
                "Gợi ý: Thêm cột 'industry' hoặc 'segment' vào file dữ liệu để "
                "kích hoạt phân tích theo nhóm ngành.",
            ]
            items = [
                {"label": c["customer_name"][:30], "value": f"{c['score_display']}/100"}
                for c in high_risk_list[:5]
            ]
            return {
                "answer": "\n".join(lines),
                "items":  items,
                "has_action": high_risk_count > 0,
                "suggested_questions": [
                    "Khách hàng nào rủi ro cao nhất hiện tại?",
                    "Dư nợ rủi ro cao hiện tại là bao nhiêu?",
                    "Cảnh báo nào cần xử lý gấp?",
                ],
                "source": "engine:industry_risk:no_industry_col",
            }

        top      = groups[0]
        top_name = top["industry"]

        if has_risky_data:
            intro = (
                f"Nhóm ngành có dư nợ rủi ro cao nhất là: {top_name}"
            )
            risky_note = ""
        else:
            top_pct = top.get("pct_portfolio", 0.0)
            intro = (
                f"Nhóm {top_name} có dư nợ lớn nhất: {top['total_out_fmt']}, "
                f"chiếm {top_pct:.1f}% tổng công nợ danh mục."
            )
            risky_note = (
                "\n\nDữ liệu hiện tại phân nhóm theo tổng công nợ, "
                "chưa tách riêng rủi ro theo ngành."
            )

        lines: list[str] = [intro, "", "Top nhóm ngành cần theo dõi:", ""]
        items: list[dict] = []

        for i, g in enumerate(groups[:5]):
            ind        = g["industry"]
            n_warn     = g["high_warn"]
            avg_sc     = g["avg_score"]
            overdue_ct = g.get("overdue_ct", 0)

            if has_risky_data:
                debt_label = "Dư nợ rủi ro"
                debt_fmt   = g["risky_debt_fmt"]
                pct        = (g["risky_debt"] / total_risky * 100) if total_risky > 0 else 0.0
                pct_label  = "Tỷ trọng trong tổng dư nợ rủi ro"
            else:
                debt_label = "Tổng dư nợ"
                debt_fmt   = g["total_out_fmt"]
                pct        = g.get("pct_portfolio", 0.0)
                pct_label  = "Tỷ trọng danh mục"

            signals: list[str] = []
            if n_warn > 0:
                signals.append(f"{n_warn} KH điểm cảnh báo ≥ 70")
            if overdue_ct > 0:
                signals.append(f"{overdue_ct} KH xác nhận quá hạn")
            if avg_sc >= 60:
                signals.append(f"Điểm trung bình ngành {avg_sc:.0f}/100")
            signal_str = "; ".join(signals) if signals else "Cần theo dõi thêm"

            lines += [
                f"{i + 1}. {ind}",
                f"   • {debt_label}: {debt_fmt}",
                f"   • Số KH cần theo dõi: {n_warn}",
                f"   • {pct_label}: {pct:.1f}%",
                f"   • Tín hiệu chính: {signal_str}",
                "",
            ]
            items.append({"label": ind[:35], "value": debt_fmt})

        if has_risky_data:
            items.append({"label": "Tổng dư nợ rủi ro", "value": total_risky_fmt})

        if risky_note:
            lines.append(risky_note)

        return {
            "answer": "\n".join(lines),
            "items":  items[:5],
            "has_action": True,
            "suggested_questions": [
                f"Chi tiết khách hàng rủi ro trong ngành {top_name}?",
                "Ngành nào có tỷ lệ quá hạn cao nhất?",
                "Gợi ý hành động thu hồi cho ngành rủi ro nhất?",
            ],
            "source": "engine:industry_risk",
        }

    # ── low_risk ───────────────────────────────────────────────────────────────
    if intent == "low_risk":
        low = facts.get("low_risk_customers")
        if not low or not low.get("top_low_risk"):
            return {
                "answer": "Chưa đủ dữ liệu để xác định khách hàng rủi ro thấp nhất.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:low_risk",
            }
        rows = low["top_low_risk"]
        r1   = rows[0]
        lines = [
            f"Khách hàng rủi ro thấp nhất: {r1['customer_name']}",
            "", "Chỉ số chính:",
            f"- Điểm rủi ro: {r1['risk_score']}/100 (điểm càng thấp càng an toàn)",
            f"- Dư nợ: {r1['total_debt_fmt']}",
        ]
        if len(rows) > 1:
            lines += ["", f"Top {len(rows)} khách hàng an toàn nhất:"]
            for i, r in enumerate(rows):
                lines.append(f"- #{i+1} {r['customer_name']}: {r['risk_score']}/100  ·  {r['total_debt_fmt']}")
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": f"#{i+1} {r['customer_name']}", "value": f"Risk {r['risk_score']}/100"}
                for i, r in enumerate(rows)
            ],
            "has_action": False,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất hiện tại?",
                "Phân phối rủi ro toàn danh mục?",
                "Tổng dư nợ và expected loss?",
            ],
            "source": "engine:low_risk",
        }

    # ── forecast_revenue ───────────────────────────────────────────────────────
    if intent == "revenue_forecast":
        f              = facts.get("forecast", {})
        payment_rate   = f.get("payment_rate_pct", 0.0)
        forecast_result = f.get("forecast_result")
        target_period   = f.get("target_period")

        # ── Insufficient data path ────────────────────────────────────────────
        if forecast_result and forecast_result.get("insufficient"):
            logger.info("[engine_answer] template=revenue_forecast insufficient_data")
            return {
                "answer": "Chưa đủ dữ liệu lịch sử để dự báo đáng tin cậy.",
                "items": [], "has_action": False,
                "suggested_questions": [
                    "Tổng doanh thu hiện tại là bao nhiêu?",
                    "Khách hàng nào dư nợ lớn nhất?",
                ],
                "source": "engine:forecast:no_data",
            }

        # ── New structured forecast path ──────────────────────────────────────
        if forecast_result and not forecast_result.get("insufficient") and target_period:
            period_label      = target_period.get("label", "kỳ tới")
            predicted_fmt     = forecast_result.get("predicted_fmt", "N/A")
            confidence        = forecast_result.get("confidence", "Trung bình")
            months_used       = forecast_result.get("months_used", 0)
            months_ahead      = forecast_result.get("months_ahead", 1)
            data_range        = forecast_result.get("data_range", "")
            rolling3_fmt      = forecast_result.get("rolling3_avg_fmt", "N/A")
            trend_pct         = forecast_result.get("trend_pct_per_month", 0.0)
            trend_dir         = forecast_result.get("trend_direction", "stable")
            method            = forecast_result.get("method", "rolling average + linear trend")
            conf_rationale    = forecast_result.get("confidence_rationale", "")
            limitations       = forecast_result.get("limitations", [])
            seasonality_flag  = forecast_result.get("seasonality_applied", False)

            trend_str = ""
            if trend_dir == "up":
                trend_str = f"tăng +{trend_pct:.1f}%/tháng"
            elif trend_dir == "down":
                trend_str = f"giảm -{trend_pct:.1f}%/tháng"
            else:
                trend_str = "ổn định (< 1%/tháng)"

            lines = [f"Dự báo doanh thu {period_label}: ~{predicted_fmt}", ""]
            lines += [
                "Cơ sở dự báo:",
                f"• Dữ liệu sử dụng: {months_used} tháng ({data_range})",
                f"• Trung bình 3 tháng gần nhất: {rolling3_fmt}",
                f"• Xu hướng: {trend_str}",
                f"• Phương pháp: {method}",
            ]
            if seasonality_flag:
                lines.append("• Điều chỉnh mùa vụ: áp dụng (cùng tháng năm trước)")
            lines += [
                f"• Độ tin cậy: {confidence} — {conf_rationale}",
                "",
                f"Tỷ lệ thu tiền / doanh số: {payment_rate:.1f}%",
                "",
                "Giới hạn dự báo:",
            ]
            for lim in limitations:
                lines.append(f"• {lim}")
            if payment_rate < 70:
                lines.append(f"\n⚠ Tỷ lệ thu tiền {payment_rate:.0f}% còn thấp — đẩy mạnh thu hồi để đạt dự báo.")
            if f.get("trend_direction") == "down":
                lines.append("⚠ Doanh số đang có xu hướng giảm — rà soát kế hoạch kinh doanh.")

            _answer_text = "\n".join(lines)
            logger.info(
                "[engine_answer] template=revenue_forecast period=%s confidence=%s predicted=%s",
                period_label, confidence, predicted_fmt,
            )
            return {
                "answer": _answer_text,
                "items": [
                    {"label": f"Dự báo {period_label}",       "value": predicted_fmt},
                    {"label": "Trung bình 3 tháng gần nhất",  "value": rolling3_fmt},
                    {"label": "Xu hướng",                     "value": trend_str},
                    {"label": "Phương pháp",                  "value": method},
                    {"label": "Tỷ lệ thu tiền",               "value": f"{payment_rate:.1f}%"},
                    {"label": "Dư nợ hiện tại",               "value": f.get("total_outstanding_fmt", "N/A")},
                    {"label": "Độ tin cậy",                   "value": confidence},
                ],
                "has_action": f.get("total_outstanding", 0) > 0,
                "suggested_questions": [
                    "Dự báo doanh thu quý tới là bao nhiêu?",
                    "Khách hàng nào dư nợ lớn nhất?",
                    "Aging quá hạn hiện tại thế nào?",
                ],
                "source": "engine:forecast",
            }

        # ── Legacy fallback (no monthly series available) ─────────────────────
        months_data   = f.get("months_with_data", 0)
        predicted_val = f.get("predicted_next_month", 0.0)
        predicted_fmt = f.get("predicted_next_month_fmt", "N/A")
        basis         = f.get("prediction_basis", "")
        trend         = f.get("trend", {})
        chg           = trend.get("change", "")

        if predicted_val == 0.0 or months_data < 2:
            return {
                "answer": "Chưa đủ dữ liệu lịch sử để dự báo đáng tin cậy.",
                "items": [], "has_action": False,
                "suggested_questions": [
                    "Tổng doanh thu hiện tại là bao nhiêu?",
                    "Khách hàng nào dư nợ lớn nhất?",
                ],
                "source": "engine:forecast:no_data",
            }

        lines = [f"📈 Dự báo doanh thu tháng tới: ~{predicted_fmt}", ""]
        if basis:
            lines.append(f"Cơ sở dự báo: {basis}")
        lines.append(f"Tỷ lệ thu tiền / doanh số: {payment_rate:.1f}%")
        lines += [
            "", f"Độ tin cậy: {f.get('confidence', 'Trung bình')}",
            "", "Giới hạn dự báo:",
            f"- Dựa trên {months_data} tháng dữ liệu lịch sử.",
            "- Kết quả thực tế có thể chênh lệch nếu có thay đổi đột ngột.",
        ]
        logger.info(
            "[engine_answer] template=revenue_forecast(legacy) confidence=%s predicted=%s",
            f.get("confidence"), predicted_fmt,
        )
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": "Dự báo tháng tới",   "value": predicted_fmt},
                {"label": "So với tháng trước", "value": chg.replace("↑", "+").replace("↓", "") if chg else "—"},
                {"label": "Tỷ lệ thu tiền",      "value": f"{payment_rate:.1f}%"},
                {"label": "Dư nợ hiện tại",      "value": f.get("total_outstanding_fmt", "N/A")},
                {"label": "Độ tin cậy",          "value": f.get("confidence", "Trung bình")},
            ],
            "has_action": f.get("total_outstanding", 0) > 0,
            "suggested_questions": [
                "Tháng trước doanh thu thực tế là bao nhiêu?",
                "Khách hàng nào dư nợ lớn nhất?",
                "Aging quá hạn hiện tại thế nào?",
            ],
            "source": "engine:forecast",
        }

    # ── debt / receivable_analysis ─────────────────────────────────────────────
    if intent in ("debt", "receivable_analysis"):
        d         = facts.get("debt", {})
        aging     = d.get("aging", {})
        gt90      = aging.get("gt_90", 0)
        ov_amt    = aging.get("overdue_amount", 0.0)
        ov_pct    = d.get("overdue_pct", 0.0)
        biggest   = d.get("biggest_bucket", "")
        biggest_n = d.get("biggest_bucket_n", 0)

        lines = [
            f"Tổng dư nợ: {d.get('total_outstanding_fmt', 'N/A')}  ({d.get('n_customers', 0)} khách hàng)",
        ]
        if ov_amt > 0:
            lines.append(f"Nợ quá hạn: {_fmt_bn(ov_amt)}  ({ov_pct:.1f}% tổng dư nợ)")
        if aging:
            lines += ["", "Phân nhóm quá hạn:"]
            lines.append(f"- ≤30 ngày:   {aging.get('le_30', 0)} KH")
            lines.append(f"- 31–60 ngày: {aging.get('31_60', 0)} KH")
            lines.append(f"- 61–90 ngày: {aging.get('61_90', 0)} KH")
            lines.append(f"- >90 ngày:   {gt90} KH  ← ưu tiên thu hồi ngay")
        if gt90 > 0:
            lines += ["", f"Cảnh báo: {gt90} khách hàng quá hạn trên 90 ngày — nguy cơ khó thu hồi."]
        elif biggest and biggest_n > 0:
            lines += ["", f"Lưu ý: Nhóm {biggest} chiếm nhiều KH nhất ({biggest_n} KH)."]
        lines += ["", "Gợi ý: Xử lý nhóm >90 ngày trước, tiếp theo là 61–90 ngày."]
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": "Tổng dư nợ",    "value": d.get("total_outstanding_fmt", "N/A")},
                {"label": "Số khách hàng", "value": str(d.get("n_customers", 0))},
                {"label": "Tỷ lệ quá hạn", "value": f"{ov_pct:.1f}%"},
                {"label": ">90 ngày",      "value": f"{gt90} KH"},
                {"label": "61–90 ngày",    "value": f"{aging.get('61_90', 0)} KH"},
            ],
            "has_action": True,
            "suggested_questions": [
                "Aging quá hạn chi tiết?",
                "Khách hàng nào quá hạn trên 90 ngày?",
                "Cần thu hồi bao nhiêu trong tháng này?",
            ],
            "source": "engine:debt",
        }

    # ── urgent_alerts — aggregates risk banners + alerts + tasks ─────────────
    if intent == "urgent_alerts":
        alert_data      = facts.get("alerts", {})
        task_data       = facts.get("tasks", {})
        high_risk_count = facts.get("high_risk_count", 0)
        risky_debt_fmt  = facts.get("risky_debt_fmt", "N/A")
        risky_debt      = facts.get("risky_debt", 0.0)
        # top_risky_customers now contains materiality-ranked entries from get_high_risk_customer_list
        ranked          = facts.get("top_risky_customers", [])
        task_count      = task_data.get("pending_count", 0)
        alert_count     = alert_data.get("open_count", 0)

        logger.info(
            "[TRACE_URGENT_ALERTS_V2_ACTIVE] source=engine intent=urgent_alerts "
            "task_count=%d alert_count=%d high_risk_count=%d risky_debt=%s "
            "ranked_count=%d collection_priority_used=True",
            task_count, alert_count, high_risk_count, risky_debt_fmt, len(ranked),
        )
        print(
            f"[TRACE_URGENT_ALERTS_V2_ACTIVE] source=engine high_risk_count={high_risk_count} "
            f"ranked_count={len(ranked)} collection_priority_used=True",
            flush=True,
        )

        has_any = alert_count > 0 or high_risk_count > 0 or task_count > 0
        if not has_any:
            return {
                "answer": "Không có cảnh báo hoặc việc đang chờ xử lý. Hệ thống hoạt động bình thường.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:urgent_alerts",
            }

        lines: list[str] = ["Có 3 nhóm cảnh báo cần theo dõi:", ""]
        items: list[dict] = []

        lines.append(f"1. Dư nợ nhóm cần chú ý: {risky_debt_fmt}")
        items.append({"label": "Dư nợ cần chú ý", "value": risky_debt_fmt})

        lines.append(f"2. {high_risk_count} khách hàng có dấu hiệu cần theo dõi")
        items.append({"label": "KH cần theo dõi", "value": str(high_risk_count)})

        lines.append("3. Top khách hàng ưu tiên thu hồi theo mức độ ảnh hưởng tài chính")
        lines.append("")

        for c in ranked[:5]:
            lines.append(f"- {c['customer_name']}")
            lines.append(f"  Ưu tiên thu hồi: {c['priority_label']}")
            lines.append(f"  Dư nợ: {c['debt_fmt']}")
            lines.append(f"  Rủi ro tài chính: {c['financial_exposure']}")
            lines.append(f"  Lý do: {c['main_signal']}")
            lines.append("")
            items.append({"label": c["customer_name"][:35], "value": c["priority_label"]})

        if alert_count > 0:
            al_list = alert_data.get("alerts", [])
            lines.append(f"Ngoài ra: {alert_count} cảnh báo hệ thống đang mở")
            for al in al_list[:3]:
                lines.append(f"   - {al['title']}")
            items.append({"label": "Cảnh báo hệ thống", "value": str(alert_count)})

        if task_count > 0:
            task_list = task_data.get("tasks", [])
            lines.append(f"{task_count} việc đang chờ xử lý")
            for t in task_list[:3]:
                lines.append(f"   - {t['title']}")
            items.append({"label": "Việc chờ xử lý", "value": str(task_count)})

        return {
            "answer": "\n".join(lines),
            "items":  items[:5],
            "has_action": True,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất hiện tại?",
                "Dư nợ nhóm rủi ro chi tiết?",
                "Gợi ý hành động thu hồi cho top KH?",
            ],
            "source": "engine:urgent_alerts",
        }

    # ── alerts ─────────────────────────────────────────────────────────────────
    if intent == "alerts":
        a      = facts.get("alerts", {})
        n_open = a.get("open_count", 0)
        if n_open == 0:
            return {
                "answer": "Không có cảnh báo nào đang mở. Hệ thống hoạt động bình thường.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:alerts",
            }
        al_list      = a.get("alerts", [])
        has_critical = a.get("has_critical", False)
        critical_note = " (có cảnh báo nguy cấp)" if has_critical else ""
        lines = [f"Tình trạng cảnh báo: {n_open} đang mở{critical_note}", "", "Cảnh báo ưu tiên:"]
        for al in al_list[:3]:
            sev = al.get("severity", "")
            sev_str = f" [{sev}]" if sev and sev.lower() not in ("", "none", "nan") else ""
            lines.append(f"- {al['title']}{sev_str}")
        lines += ["", "Hành động đề xuất: Xem xét và xử lý các cảnh báo khẩn cấp trước khi kết thúc ngày."]
        items = [
            {"label": f"Cảnh báo {i+1}", "value": al["title"]}
            for i, al in enumerate(al_list[:3])
        ]
        items.append({"label": "Tổng đang mở", "value": str(n_open)})
        return {
            "answer": "\n".join(lines), "items": items[:5], "has_action": True,
            "suggested_questions": [
                "Cảnh báo nào nguy cấp nhất?",
                "Tạo task xử lý cảnh báo?",
                "Khách hàng nào liên quan đến cảnh báo?",
            ],
            "source": "engine:alerts",
        }

    # ── tasks / followup_analysis ─────────────────────────────────────────────
    if intent in ("tasks", "followup_analysis"):
        t         = facts.get("tasks", {})
        n_pending = t.get("pending_count", 0)
        if n_pending == 0:
            return {
                "answer": "Không có việc đang chờ xử lý.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:tasks",
            }
        task_list = t.get("tasks", [])
        lines = [f"Việc đang chờ xử lý: {n_pending} nhiệm vụ", "", "Danh sách ưu tiên:"]
        for task in task_list[:5]:
            priority = task.get("priority", "")
            state    = task.get("state", "")
            prio_str = f" [{priority}]" if priority else ""
            lines.append(f"- {task['title']}{prio_str}  ({state})")
        lines += ["", "Gợi ý: Xử lý các việc ưu tiên Cao trước, đặc biệt các KH quá hạn."]
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": task["title"][:40], "value": f"{task['priority']} | {task['state']}"}
                for task in task_list[:5]
            ],
            "has_action": True,
            "suggested_questions": [
                "Việc nào ưu tiên nhất?",
                "Cần tạo thêm task không?",
                "KH nào cần follow-up gấp?",
            ],
            "source": "engine:tasks",
        }

    # ── expected_loss ──────────────────────────────────────────────────────────
    if intent == "expected_loss":
        exp      = facts.get("expected_loss", {})
        contribs = facts.get("contributors", [])
        total_el = exp.get("expected_loss", 0.0)

        lines = [
            f"Tổng tổn thất kỳ vọng (Expected Loss): {exp.get('expected_loss_fmt', 'N/A')}",
            f"Khách hàng nguy kịch (≥85 điểm): {exp.get('critical_count', 0)}  ·  Rủi ro cao (≥70): {exp.get('high_risk_count', 0)}",
        ]
        if contribs:
            lines += ["", "Đóng góp lớn nhất:"]
            for i, c in enumerate(contribs[:3]):
                pct = c.get("pct_of_total", 0.0)
                lines.append(f"{i+1}. {c['name']}: {c['expected_loss_fmt']}  ({pct:.1f}% tổng)")
            top3_pct = sum(c.get("pct_of_total", 0.0) for c in contribs[:3])
            if top3_pct > 60:
                lines += ["", f"Rủi ro tập trung: Top 3 KH chiếm {top3_pct:.0f}% tổng expected loss — mức độ tập trung cao."]
            elif top3_pct > 40:
                lines += ["", f"Rủi ro tập trung: Top 3 KH chiếm {top3_pct:.0f}% tổng expected loss — mức trung bình."]
        lines += ["", "Gợi ý: Ưu tiên lập kế hoạch thu hồi cho các khách hàng đóng góp lớn nhất."]

        items: list[dict] = [{"label": "Expected Loss", "value": exp.get("expected_loss_fmt", "N/A")}]
        for c in contribs[:3]:
            items.append({"label": c["name"], "value": c["expected_loss_fmt"]})
        if exp.get("critical_count", 0) > 0:
            items.append({"label": "KH nguy kịch (≥85)", "value": str(exp.get("critical_count", 0))})
        return {
            "answer": "\n".join(lines), "items": items[:5], "has_action": total_el > 0,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất?",
                "Phân phối rủi ro toàn danh mục?",
                "Gợi ý hành động thu hồi cho top risk?",
            ],
            "source": "engine:expected_loss",
        }

    # ── early_warning_30d — predictive 30-day horizon answer ──────────────────
    if intent == "early_warning_30d":
        print("[TRACE_EARLY_WARNING_30D] building answer", flush=True)
        logger.info("[TRACE_EARLY_WARNING_30D] building answer")
        return _format_early_warning_answer(facts)

    # ── explanation — metric definition / comparison, no data required ─────────
    if intent == "explanation":
        print("[TRACE_EXPLANATION] building answer", flush=True)
        q_lower = facts.get("question", "").lower()
        if "collection_risk_score" in q_lower and "behavioral_warning_score" in q_lower:
            answer = (
                "collection_risk_score đo rủi ro thu hồi công nợ hiện tại: "
                "tính dựa trên dư nợ (outstanding), số ngày quá hạn, và lịch sử thanh toán. "
                "Khách hàng có outstanding = 0đ sẽ có collection_risk_score thấp (≤25) "
                "dù behavioral_warning_score có thể cao.\n\n"
                "behavioral_warning_score là tín hiệu cảnh báo hành vi sớm (early-warning): "
                "phản ánh thay đổi xu hướng thanh toán, không đồng nghĩa với rủi ro thu hồi hiện tại. "
                "Điểm này có thể cao ngay cả khi outstanding = 0đ.\n\n"
                "Lưu ý: behavioral_warning_score cao ≠ collection_risk_score cao. "
                "Không kết luận collection risk cao nếu outstanding = 0đ."
            )
        else:
            answer = (
                "Vui lòng hỏi cụ thể về chỉ số hoặc khái niệm bạn muốn tìm hiểu, "
                "ví dụ: 'collection_risk_score là gì?' hoặc 'giải thích behavioral_warning_score'."
            )
        return {
            "answer": answer,
            "items": [],
            "has_action": False,
            "suggested_questions": _default_suggested(role),
            "source": "engine:explanation",
        }

    # ── workflow_help — structured guide card, no data required ───────────────
    if intent == "workflow_help":
        question = facts.get("question", "")
        return _build_workflow_help_answer(question, role)

    # ── general ────────────────────────────────────────────────────────────────
    dist     = facts.get("risk_distribution", {})
    exp_loss = facts.get("expected_loss", {})
    n_high   = dist.get("high", 0) + dist.get("critical", 0)
    lines    = [
        f"Tổng quan danh mục năm {display_year}:",
        f"- Tổng dư nợ: {facts.get('total_outstanding_fmt', 'N/A')}  ({facts.get('n_customers', 0)} khách hàng)",
        f"- KH rủi ro cao (≥70 điểm): {n_high}",
        f"- KH nguy kịch (≥85 điểm): {dist.get('critical', 0)}",
        f"- Expected loss: {exp_loss.get('expected_loss_fmt', 'N/A')}",
    ]
    if facts.get("open_alerts", 0) > 0:
        lines.append(f"- Cảnh báo đang mở: {facts['open_alerts']}")
    return {
        "answer": "\n".join(lines),
        "items": [
            {"label": "Tổng dư nợ chưa thu",  "value": facts.get("total_outstanding_fmt", "N/A")},
            {"label": "Số khách hàng",         "value": str(facts.get("n_customers", 0))},
            {"label": "KH rủi ro cao (≥70)",   "value": str(n_high)},
            {"label": "KH nguy kịch (≥85)",    "value": str(dist.get("critical", 0))},
            {"label": "Expected loss",          "value": exp_loss.get("expected_loss_fmt", "N/A")},
        ],
        "has_action": n_high > 0,
        "suggested_questions": _default_suggested(role),
        "source": "engine:general",
    }


# ─── LLM context builder from pre-computed facts ─────────────────────────────

def _build_facts_context_for_llm(intent: str, facts: dict, display_year: int) -> str:
    """
    Build compact context string từ pre-computed facts để inject vào LLM.
    LLM CHỈ được diễn giải — không tự tính lại từ số liệu mới.
    """
    if intent in ("risk_customer", "single_top_customer", "highest_risk_score_customer",
                  "risk_debt_amount", "credit_policy"):
        top = facts.get("top_customer")
        if top:
            return build_risk_explanation_context(top, display_year)
        return f"[Năm {display_year}] Không đủ dữ liệu risk score."

    if intent == "low_risk":
        low = facts.get("low_risk_customers")
        if not low or not low.get("top_low_risk"):
            return f"[Năm {display_year}] Không đủ dữ liệu."
        rows = low["top_low_risk"]
        lines = [f"[FACTS — KH rủi ro thấp nhất, năm {display_year}]"]
        for i, r in enumerate(rows[:5]):
            lines.append(f"  {i+1}. {r['customer_name']}: {r['risk_score']}/100 | Nợ:{r['total_debt_fmt']}")
        lines.append("\nYÊU CẦU: Giải thích ngắn gọn tại sao các KH này có rủi ro thấp.")
        return "\n".join(lines)

    if intent == "revenue_forecast":
        f   = facts.get("forecast", {})
        fr  = f.get("forecast_result", {})
        tp  = f.get("target_period", {})
        trend = f.get("trend", {})
        period_label = tp.get("label", "tháng tới") if tp else "tháng tới"
        predicted = fr.get("predicted_fmt", f.get("predicted_next_month_fmt", "N/A")) if fr else f.get("predicted_next_month_fmt", "N/A")
        confidence = fr.get("confidence", f.get("confidence", "N/A")) if fr else f.get("confidence", "N/A")
        return (
            f"[Dự báo {period_label}] Dự báo: ~{predicted} | Tin cậy: {confidence} | "
            f"DS: {f.get('total_sales_fmt', 'N/A')} | "
            f"Thu: {f.get('total_payment_fmt', 'N/A')} | Nợ: {f.get('total_outstanding_fmt', 'N/A')} | "
            f"Xu hướng: {trend.get('change', 'N/A')}"
        )

    if intent == "industry_risk":
        source  = facts.get("source", "none")
        groups  = facts.get("groups", [])
        has_rsk = facts.get("has_risky_data", False)
        if source == "none" or not groups:
            return "[Ngành] Không có dữ liệu nhóm ngành."
        col     = facts.get("industry_col") or f"keyword_grouping"
        total   = facts.get("total_risky_fmt", "N/A") if has_rsk else "N/A (dùng tổng dư nợ)"
        lines   = [f"[Dư nợ theo ngành, nguồn={source}, cột={col}] Tổng rủi ro: {total}"]
        for g in groups[:5]:
            debt  = g["risky_debt_fmt"] if has_rsk else g["total_out_fmt"]
            lines.append(
                f"  - {g['industry']}: nợ={debt} "
                f"KH cảnh báo={g['high_warn']} điểm TB={g['avg_score']}"
            )
        return "\n".join(lines)

    if intent == "debt":
        d     = facts.get("debt", {})
        aging = d.get("aging", {})
        return (
            f"[Công nợ {display_year}] Tổng: {d.get('total_outstanding_fmt', 'N/A')} | "
            f"KH: {d.get('n_customers', 0)} | "
            f"≤30d:{aging.get('le_30',0)} 31-60d:{aging.get('31_60',0)} "
            f"61-90d:{aging.get('61_90',0)} >90d:{aging.get('gt_90',0)}"
        )

    if intent == "alerts":
        a  = facts.get("alerts", {})
        al = "\n".join(f"  - {al['title']}" for al in a.get("alerts", []))
        return f"[Cảnh báo] Đang mở: {a.get('open_count', 0)}\n{al}"

    if intent == "tasks":
        t  = facts.get("tasks", {})
        tl = "\n".join(f"  - {task['title']} [{task['priority']}]" for task in t.get("tasks", []))
        return f"[Tasks] Đang chờ: {t.get('pending_count', 0)}\n{tl}"

    # general
    dist     = facts.get("risk_distribution", {})
    exp_loss = facts.get("expected_loss", {})
    return (
        f"[Tóm tắt {display_year}] "
        f"Nợ: {facts.get('total_outstanding_fmt', 'N/A')} | KH: {facts.get('n_customers', 0)} | "
        f"Nguy kịch: {dist.get('critical', 0)} | Expected loss: {exp_loss.get('expected_loss_fmt', 'N/A')}"
    )


# ─── Public entry point ───────────────────────────────────────────────────────

def ask_copilot_llm(
    question: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
    alerts: Optional[list] = None,
    tasks:  Optional[list] = None,
    companies: Optional[list] = None,
    conversation_history: Optional[list] = None,
    raw_question: Optional[str] = None,
) -> dict:
    """
    Entry point duy nhất cho /copilot/ask-v2.

    Architecture: Deterministic engine first, optional LLM explanation second.

    Flow:
      1. detect_intent()
      2. _engine_compute_facts()       → structured facts (source of truth)
      3. _engine_build_answer()        → deterministic answer (always available)
      4. _is_analytical_question()     → decide if LLM needed
      5. (optional) LLM backend        → explanation/analysis only
      6. Merge: engine items + LLM answer (or engine answer)

    Args:
        question:     The question sent to the LLM — may be history-enriched for
                      true follow-up turns (carries prior context for LLM only).
        raw_question: The original typed question, never enriched with history.
                      Used exclusively for intent detection so that prior-turn
                      keywords cannot contaminate rule-engine routing.
                      Falls back to ``question`` when not provided (e.g. /ask-v2
                      stateless endpoint where no history enrichment is applied).

    Returns:
        {intent, facts, answer, items, has_action, suggested_questions,
         source ("engine" | "engine+llm"), llm_used (bool)}
    """
    import time
    t0 = time.time()

    n_co    = len(companies) if companies else 1
    q_lower = question.lower()

    # ── 1. Intent detection ──────────────────────────────────────────────────
    # CRITICAL: always run on the raw (un-enriched) question so that history
    # keywords from prior turns cannot contaminate the routing decision.
    _intent_question = raw_question if raw_question is not None else question
    intent = detect_intent(_intent_question)
    if raw_question is not None and raw_question != question:
        print(
            f"[TRACE_INTENT_DETECTION] used raw_question for routing "
            f"raw_intent={intent} raw_q={raw_question[:80]!r}",
            flush=True,
        )

    logger.info(
        "[copilot] mode=%s role=%s companies=%d intent=%s question=%r",
        COPILOT_MODE, role, n_co, intent, question[:80],
    )
    print(
        f"[copilot_start] intent={intent} mode={COPILOT_MODE} role={role} q={question[:80]!r}",
        flush=True,
    )
    if intent == "industry_risk":
        print("[TRACE_INDUSTRY_RISK_ACTIVE]", flush=True)
        logger.info("[TRACE_INDUSTRY_RISK_ACTIVE] question=%r", question[:120])
    if intent == "highest_risky_debt_customer":
        print("[TRACE_RISK_MODE] mode=highest_risky_debt_customer", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=highest_risky_debt_customer question=%r", question[:120])
    if intent in ("risk_debt_amount", "credit_policy"):
        print(f"[TRACE_RISK_MODE] mode={intent}", flush=True)
        logger.info("[TRACE_RISK_MODE] mode=%s question=%r", intent, question[:120])

    # ── 2. Engine: compute structured facts (always, source of truth) ────────
    facts = _engine_compute_facts(intent, df, latest, alerts, tasks, display_year, question=question)

    # ── 3. Engine: build deterministic answer ────────────────────────────────
    det = _engine_build_answer(intent, facts, display_year, role)
    det.update({"facts": facts, "llm_used": False, "intent": intent})

    # ── 4. Decide if LLM needed ──────────────────────────────────────────────
    # LLM chỉ gọi khi: câu phân tích/giải thích + intent "general" + mode khả dụng
    needs_llm = (
        (_is_analytical_question(question) or intent == "general")
        and COPILOT_MODE in ("ollama", "openai", "claude", "local")
    )

    if not needs_llm:
        elapsed_ms = round((time.time() - t0) * 1000)
        fallback_used = "no_collection_data" in det.get("source", "")
        logger.info(
            "[copilot] intent=%s selected_engine=%s llm_used=False total_duration_ms=%d",
            intent, det.get("source", "engine"), elapsed_ms,
        )
        print(
            f"[TRACE_COPILOT_ROUTE_RESTORED] intent={intent} fallback_used={fallback_used} "
            f"engine={det.get('source')} duration_ms={elapsed_ms}",
            flush=True,
        )
        if not det.get("suggested_questions"):
            det["suggested_questions"] = _default_suggested(role)
        _log_copilot_trace("TRACE_COPILOT_QUALITY", intent=intent, source=det.get("source", "engine"))
        return det

    # -- 5. LLM: explain/analyze using pre-computed facts as context
    ctx          = _build_facts_context_for_llm(intent, facts, display_year)
    sys_override = _EXPLANATION_SYSTEM_PROMPT if intent in ("risk_customer", "single_top_customer") else None

    llm_ok = False
    llm_r: dict = {}
    try:
        # -- 5a. Runtime LoRA switch - reads env at call time, never at import
        _fiam_enabled = os.getenv("FIAM_LORA_ENABLED", "false").lower() == "true"
        if _fiam_enabled:
            try:
                from services.fiam_lora_service import get_fiam_lora_service as _get_lora
                _lora_svc = _get_lora()
                if _lora_svc.is_available():
                    _t_lora = time.time()
                    try:
                        _raw = _lora_svc.ask(question, context=ctx)
                        _lora_ms = round((time.time() - _t_lora) * 1000)
                        _log_copilot_trace("TRACE_LORA_INFERENCE",
                                           model="fiam-lora", latency_ms=_lora_ms, success=True)
                        llm_r = _parse_llm_response(_raw)
                        llm_ok = True
                        _log_copilot_trace("TRACE_LORA_SWITCH",
                                           enabled=True, selected_source="lora", fallback=False)
                    except Exception as _inf_exc:
                        _lora_ms = round((time.time() - _t_lora) * 1000)
                        _log_copilot_trace("TRACE_LORA_INFERENCE",
                                           model="fiam-lora", latency_ms=_lora_ms, success=False,
                                           error_type=type(_inf_exc).__name__)
                        raise
                else:
                    _log_copilot_trace("TRACE_LORA_SWITCH",
                                       enabled=True, selected_source="base", fallback=True)
            except Exception as _lora_exc:
                logger.warning(
                    "[copilot] FIAM LoRA failed (%s: %s) -> base LLM fallback",
                    type(_lora_exc).__name__, _lora_exc,
                )
                if not llm_ok:
                    _log_copilot_trace("TRACE_LORA_SWITCH",
                                       enabled=True, selected_source="base", fallback=True,
                                       error_type=type(_lora_exc).__name__)
        else:
            _log_copilot_trace("TRACE_LORA_SWITCH", enabled=False, selected_source="base", fallback=False)
        # -- 5b. Base LLM backends (LoRA disabled or fell back)
        if not llm_ok:
            if COPILOT_MODE == "ollama":
                llm_r = _ask_ollama(question, ctx, role, intent=intent)
            elif COPILOT_MODE == "openai":
                llm_r = _ask_openai(question, ctx, role, system_prompt_override=sys_override)
            elif COPILOT_MODE == "claude":
                llm_r = _ask_claude(question, ctx, role, system_prompt_override=sys_override)
            elif COPILOT_MODE == "local":
                llm_r = _ask_local(question, ctx, role)
            else:
                raise ValueError(f"COPILOT_MODE không hợp lệ: '{COPILOT_MODE}'")
            llm_ok = True
    except Exception as exc:
        logger.error("[copilot] LLM failed (%s: %s) -> engine fallback", type(exc).__name__, exc)

    elapsed_ms = round((time.time() - t0) * 1000)

    # ── 6. Merge: engine facts/items + LLM answer (if available) ────────────
    if llm_ok:
        # Engine is source of truth for structured data — LLM only contributes the answer text
        llm_r["facts"]      = facts
        llm_r["items"]      = det["items"]        # always engine items, never LLM-chosen
        llm_r["has_action"] = det.get("has_action", llm_r.get("has_action", False))
        llm_r["llm_used"]   = True
        llm_r["intent"]     = intent
        llm_r["source"]     = "engine+llm"
        if not llm_r.get("suggested_questions"):
            llm_r["suggested_questions"] = _default_suggested(role)
        logger.info(
            "[copilot] intent=%s selected_engine=engine+llm llm_used=True total_duration_ms=%d answer_len=%d",
            intent, elapsed_ms, len(llm_r.get("answer", "")),
        )
        print(
            f"[copilot_done] intent={intent} engine=engine+llm llm_used=True duration_ms={elapsed_ms}",
            flush=True,
        )
        _log_copilot_trace("TRACE_COPILOT_QUALITY", intent=intent, source="engine+llm")
        return llm_r
    else:
        det["answer"] = "Dựa trên dữ liệu hệ thống. " + det.get("answer", "")
        if not det.get("suggested_questions"):
            det["suggested_questions"] = _default_suggested(role)
        logger.info(
            "[copilot] intent=%s selected_engine=%s llm_used=False(LLM_fail) total_duration_ms=%d",
            intent, det.get("source", "engine"), elapsed_ms,
        )
        print(
            f"[copilot_done] intent={intent} engine={det.get('source')} "
            f"llm_used=False(fail) duration_ms={elapsed_ms}",
            flush=True,
        )
        _guardrail = None
        if "no_collection_data" in det.get("source", ""):
            _guardrail = "no_data_fallback"
        elif needs_llm:
            _guardrail = "llm_failure_fallback"
        _log_copilot_trace("TRACE_COPILOT_QUALITY", intent=intent,
                           source=det.get("source", "engine"), guardrail_applied=_guardrail)
        return det
